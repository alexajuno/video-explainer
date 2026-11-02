"""Makes an explainer video from a question or from documents.

    uv run python -m explainer.make post.md pr.md --out out/circuit-breaker
    uv run python -m explainer.make "How does a circuit breaker work?"

Each argument is a file to read, or, when no such file exists, text to explain. The steps:

    outline   a model plans the video as chapters               outline.json
    chapters  a model writes each chapter's scene, gates check   NN/scene.py, NN/narration.json
    voice     OpenAI speaks each line                            NN/lineK.mp3
    draw      Manim draws each chapter, ffmpeg lays the voice    NN/chapter.mp4
    join      the chapters become one video, with chapter marks  video.mp4

Every step keeps its files in the out folder and is skipped when they are there, so a run that
stopped goes on where it stopped, and deleting a chapter's folder makes that chapter again.
"""

import argparse
import asyncio
import json
import re
import sys
import time
from dataclasses import asdict
from pathlib import Path

from explainer.llm import Usage, make_llm
from explainer.outline import write_outline
from explainer.render import FFMPEG, concat, join, probe, render_scene, run
from explainer.scene_writer import ChapterNotWritten, sandbox_env, write_chapter
from explainer.voice import Speaker

PARALLEL = 3  # chapters written and drawn at once
SYNC_TOLERANCE = 1  # seconds a chapter may differ from the sum of its beats


def log(message: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {message}", flush=True)


def read_source(items: list[str]) -> str:
    parts = []
    for item in items:
        path = Path(item)
        parts.append(f"## {path.name}\n\n{path.read_text()}" if path.is_file() else item)
    return "\n\n".join(parts)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "video"


def cost(usage: list[Usage]) -> dict:
    return {
        "calls": len(usage),
        "tokens_out": sum(u.output_tokens for u in usage),
        "cost_usd": round(sum(u.cost_usd or 0 for u in usage), 4),
        "seconds": round(sum(u.seconds for u in usage), 1),
    }


async def outline_step(out: Path, source: str) -> dict:
    path = out / "outline.json"
    if path.exists():
        return json.loads(path.read_text())
    log("outline: asking the model")
    outlined = await write_outline(make_llm(), source)
    path.write_text(json.dumps(outlined.outline, indent=1, ensure_ascii=False))
    (out / "outline.cost.json").write_text(json.dumps(cost(outlined.usage)))
    titles = ", ".join(c["title"] for c in outlined.outline["chapters"])
    log(f"outline: {len(outlined.outline['chapters'])} chapters: {titles}")
    return outlined.outline


async def chapter_step(
    out: Path, outline: dict, index: int, source: str, speaker: Speaker, gate: asyncio.Semaphore
) -> Path:
    folder = out / f"{index + 1:02d}"
    folder.mkdir(exist_ok=True)
    video = folder / "chapter.mp4"
    if video.exists():
        return video
    name = f"chapter {index + 1} ({outline['chapters'][index]['title']})"
    async with gate:
        scene, narration_file = folder / "scene.py", folder / "narration.json"
        if not scene.exists():
            log(f"{name}: writing")
            try:
                chapter = await write_chapter(make_llm(), outline, index, source)
            except ChapterNotWritten as error:
                attempts = [asdict(a) for a in error.attempts]
                (folder / "failed.json").write_text(json.dumps(attempts, indent=1, default=str))
                raise
            narration_file.write_text(json.dumps(chapter.narration, indent=1, ensure_ascii=False))
            scene.write_text(chapter.code)
            used = [a.usage for a in chapter.attempts if a.usage]
            (folder / "cost.json").write_text(
                json.dumps({**cost(used), "attempts": len(chapter.attempts)})
            )
            log(f"{name}: written in {len(chapter.attempts)} attempt(s)")
        narration = json.loads(narration_file.read_text())

        lines, seconds = [], []
        for number, line in enumerate(narration, 1):
            path = folder / f"line{number}.mp3"
            if not path.exists():
                await speaker.speak(line, path)
            lines.append(path)
            seconds.append((await probe(path)).duration)

        log(f"{name}: drawing {sum(seconds):.0f} s")
        (folder / "home").mkdir(exist_ok=True)
        rendered = await render_scene(
            scene, "Explainer", seconds, folder / "render", env=sandbox_env(folder / "home")
        )
        await join(rendered.video, lines, rendered.beat_seconds, video)
        made = await probe(video)
        expected = sum(rendered.beat_seconds)
        if (
            not (made.has_video and made.has_audio)
            or abs(made.duration - expected) > SYNC_TOLERANCE
        ):
            video.unlink()
            raise RuntimeError(f"{name}: {made}, expected {expected:.1f} s with picture and sound")
        await save_frames(video, rendered.beat_seconds, folder)
        log(f"{name}: done, {made.duration:.0f} s")
        return video


async def save_frames(video: Path, beat_seconds: list[float], folder: Path) -> None:
    """The last picture of each beat, where all of the beat is on screen, to look over quickly."""
    end = 0.0
    for number, seconds in enumerate(beat_seconds, 1):
        end += seconds
        frame = folder / f"beat{number}.png"
        await run(
            *FFMPEG, "-ss", f"{end - 0.4:.3f}", "-i", str(video), "-frames:v", "1", str(frame)
        )


async def make(items: list[str], out: Path | None) -> Path:
    started = time.monotonic()
    source = read_source(items)
    out = out or Path("out") / slug(
        items[0] if not Path(items[0]).is_file() else Path(items[0]).stem
    )
    out.mkdir(parents=True, exist_ok=True)
    (out / "source.md").write_text(source)
    outline = await outline_step(out, source)
    speaker, gate = Speaker(), asyncio.Semaphore(PARALLEL)
    count = len(outline["chapters"])
    for index in range(count):
        (out / f"{index + 1:02d}").mkdir(exist_ok=True)
        (out / f"{index + 1:02d}" / "render").mkdir(exist_ok=True)
    results = await asyncio.gather(
        *(chapter_step(out, outline, i, source, speaker, gate) for i in range(count)),
        return_exceptions=True,
    )
    failed = [(i, r) for i, r in enumerate(results) if isinstance(r, BaseException)]
    for index, error in failed:
        log(f"chapter {index + 1} failed: {type(error).__name__}: {error}")
    if failed:
        raise SystemExit(f"{len(failed)} of {count} chapters failed; run again to retry them")
    video = out / "video.mp4"
    titles = [c["title"] for c in outline["chapters"]]
    await concat([r for r in results if isinstance(r, Path)], titles, outline["title"], video)
    length = (await probe(video)).duration
    log(f"video: {video}, {length / 60:.1f} min, made in {time.monotonic() - started:.0f} s")
    return video


def main() -> None:
    parser = argparse.ArgumentParser(description="Make an explainer video.")
    parser.add_argument("source", nargs="+", help="files to read, or text to explain")
    parser.add_argument("--out", type=Path, help="the folder for the video and its steps")
    args = parser.parse_args()
    try:
        asyncio.run(make(args.source, args.out))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
