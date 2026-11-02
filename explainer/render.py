import asyncio
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

WIDTH, HEIGHT, FPS = 1280, 720, 30
FFMPEG = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
# Seconds for one Manim run. Manim took 11.5 s for a 53 s video on 2026-10-14, 0.22 s per second of
# video; a chapter is at most about 70 s, and a model's scene can draw far more than the demo's.
RENDER_TIMEOUT = 240

# How a scene gets its input and hands back its result. Manim reads no arguments of ours, so both
# are files, named in the environment of the Manim process (explainer/scenes/base.py reads them).
AUDIO_ENV = "EXPLAINER_AUDIO_SECONDS"  # JSON list: the length of each narration line
BEATS_ENV = "EXPLAINER_BEAT_SECONDS"  # JSON list: the real length of each beat, the scene writes it
# JSON list of layout problems (text past the margin or over other text). The scene writes it only
# when this variable names a file.
LAYOUT_ENV = "EXPLAINER_LAYOUT_REPORT"

PROJECT_ROOT = Path(__file__).resolve().parent.parent  # so a scene can import explainer


@dataclass
class Rendered:
    video: Path  # silent
    beat_seconds: list[float]


@dataclass
class Probe:
    duration: float
    has_video: bool
    has_audio: bool


async def run(*command: str, env: dict[str, str] | None = None) -> str:
    process = await asyncio.create_subprocess_exec(
        *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env
    )
    try:
        stdout, stderr = await process.communicate()
    except asyncio.CancelledError:
        process.kill()  # a job that timed out must not leave ffmpeg running
        raise
    if process.returncode != 0:
        tail = "\n".join(stderr.decode().splitlines()[-5:])
        raise RuntimeError(f"{command[0]} exited with {process.returncode}: {tail}")
    return stdout.decode()


async def render_scene(
    scene_file: Path,
    scene_name: str,
    audio_seconds: list[float],
    work: Path,
    *,
    width: int | None = None,
    height: int | None = None,
    fps: int | None = None,
    timeout: float | None = None,
    env: dict[str, str] | None = None,
    layout_file: Path | None = None,
) -> Rendered:
    """Renders one NarratedScene to a silent video, in a process of its own.

    Manim keeps its settings in a global config, and a scene is code that may not be ours, so it
    never runs in the server's process. `env` is the environment the process starts from, this
    process's own when it is None; a scene written by a model gets a minimal one. `layout_file`
    asks the scene to write its layout problems there. The size, the frame rate and the timeout
    are read when called (a test lowers WIDTH and the others), unless given.
    """
    audio_file, beats_file = work / "audio_seconds.json", work / "beat_seconds.json"
    audio_file.write_text(json.dumps(audio_seconds))
    env = {
        **(os.environ if env is None else env),
        "PYTHONPATH": str(PROJECT_ROOT),
        AUDIO_ENV: str(audio_file),
        BEATS_ENV: str(beats_file),
    }
    if layout_file is not None:
        env[LAYOUT_ENV] = str(layout_file)
    media = work / "media"
    command = [
        sys.executable, "-m", "manim", "render", str(scene_file), scene_name,
        "--resolution", f"{width or WIDTH},{height or HEIGHT}", "--fps", str(fps or FPS),
        "--media_dir", str(media), "--output_file", "silent.mp4",
        "--disable_caching", "--progress_bar", "none", "--verbosity", "WARNING",
    ]  # fmt: skip
    timeout = timeout or RENDER_TIMEOUT
    try:
        async with asyncio.timeout(timeout):
            await run(*command, env=env)
    except TimeoutError:
        raise RuntimeError(f"manim did not finish in {timeout} s") from None

    beat_seconds = json.loads(beats_file.read_text())
    if len(beat_seconds) != len(audio_seconds):
        raise RuntimeError(
            f"the scene made {len(beat_seconds)} beats for {len(audio_seconds)} narration lines"
        )
    return Rendered(next(media.rglob("silent.mp4")), beat_seconds)


async def join(video: Path, lines: list[Path], beat_seconds: list[float], out: Path) -> None:
    """Puts the voice on the silent video.

    The narration track is each line padded with silence to the length of its beat, joined in
    order, so that every line starts where its beat starts.
    """
    inputs = [arg for path in (video, *lines) for arg in ("-i", str(path))]
    pad = "aformat=sample_rates=48000:channel_layouts=mono,apad=whole_dur={:.6f}"
    padded = [f"[{n}:a]{pad.format(seconds)}[line{n}]" for n, seconds in enumerate(beat_seconds, 1)]
    names = "".join(f"[line{n}]" for n in range(1, len(lines) + 1))
    graph = ";".join([*padded, f"{names}concat=n={len(lines)}:v=0:a=1[track]"])
    # -c:v copy keeps Manim's picture as it is. +faststart puts the index first, so a browser can
    # start playing before the download ends.
    maps = ["-map", "0:v", "-map", "[track]"]
    codecs = ["-c:v", "copy", "-c:a", "aac", "-movflags", "+faststart"]
    await run(*FFMPEG, *inputs, "-filter_complex", graph, *maps, *codecs, str(out))


async def probe(path: Path) -> Probe:
    show = "format=duration:stream=codec_type"
    output = await run("ffprobe", "-v", "error", "-show_entries", show, "-of", "json", str(path))
    info = json.loads(output)
    kinds = {stream["codec_type"] for stream in info["streams"]}
    return Probe(float(info["format"]["duration"]), "video" in kinds, "audio" in kinds)


async def concat(chapters: list[Path], titles: list[str], title: str, out: Path) -> None:
    """Joins the chapter videos into one, with a chapter mark at the start of each.

    Every chapter is encoded the same way (Manim's h264, then aac from join), so the streams are
    copied, not encoded again.
    """
    work = out.parent
    listing = work / "chapters.txt"
    listing.write_text("".join(f"file '{path.resolve()}'\n" for path in chapters))
    marks, start = [";FFMETADATA1", f"title={title}"], 0
    for path, name in zip(chapters, titles):
        end = start + round((await probe(path)).duration * 1000)
        marks += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={start}", f"END={end}", f"title={name}"]
        start = end
    metadata = work / "chapters.meta"
    metadata.write_text("\n".join(marks) + "\n")
    await run(
        *FFMPEG, "-f", "concat", "-safe", "0", "-i", str(listing), "-i", str(metadata),
        "-map", "0", "-map_metadata", "1", "-map_chapters", "1",
        "-c", "copy", "-movflags", "+faststart", str(out),
    )  # fmt: skip
