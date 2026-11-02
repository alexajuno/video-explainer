"""A model writes one chapter's Manim scene and narration, and gates check it before anyone watches.

write_chapter asks for {narration, code}, runs the gates from the cheapest up and stops at the
first that fails, then asks again with the problems, up to MAX_ATTEMPTS times.

    shape    the reply fits the schema (checked by the LLM adapter)
    content  3 to 8 lines, each short, and a sensible length in all
    code     the code only imports and calls what a scene needs (checks.py)
    lint     pyflakes finds no undefined name, in milliseconds, before a render of seconds
    render   a trial render at low resolution runs without an exception
    layout   after each beat, no text past the safe margin and no text on text
"""

import asyncio
import json
import os
import re
import sys
import tempfile
import time
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from explainer.checks import check_code, check_content, count_words
from explainer.llm import LLM, ErrorKind, LLMError, Usage
from explainer.render import PROJECT_ROOT, render_scene

MAX_ATTEMPTS = 3
# The circuit-breaker video took 0.41 to 0.47 s a word with gpt-4o-mini-tts (0.31 with tts-1).
SECONDS_PER_WORD = 0.44
TRIAL = {"width": 480, "height": 270, "fps": 10, "timeout": 120}

PROMPTS = PROJECT_ROOT / "explainer" / "prompts"


class Gate(StrEnum):
    llm = "llm"  # the call itself failed: a timeout, or the provider
    shape = "shape"
    content = "content"
    code = "code"
    lint = "lint"
    render = "render"
    layout = "layout"


@dataclass
class Attempt:
    number: int
    failed_gate: Gate | None  # None when the attempt passed every gate
    problems: list[str]  # what failed; goes back to the model
    usage: Usage | None
    seconds: float


@dataclass
class Chapter:
    narration: list[str]
    code: str
    attempts: list[Attempt]


class ChapterNotWritten(Exception):
    def __init__(self, attempts: list[Attempt]) -> None:
        last = attempts[-1]
        super().__init__(
            f"no chapter passed after {len(attempts)} attempts; "
            f"the last failed at {last.failed_gate}: {'; '.join(last.problems)}"
        )
        self.attempts = attempts


SCHEMA = {
    "type": "object",
    "properties": {
        "narration": {"type": "array", "items": {"type": "string"}},
        "code": {"type": "string"},
    },
    "required": ["narration", "code"],
    "additionalProperties": False,
}


# The same on every call, so that the CLI's prompt cache can reuse it.
def build_system_prompt() -> str:
    example = json.dumps(
        {
            "narration": json.loads((PROMPTS / "example_narration.json").read_text()),
            "code": (PROMPTS / "example_scene.py").read_text(),
        },
        indent=1,
        ensure_ascii=False,
    )
    return (
        (PROMPTS / "scene_rules.md").read_text()
        + "\nBelow is a complete example reply, a one-chapter video on the pH scale. Follow its "
        "structure and style, not its topic. Reply with the JSON only.\n\n" + example
    )


SYSTEM_PROMPT = build_system_prompt()


def chapter_prompt(outline: dict, index: int, source: str) -> str:
    chapters = outline["chapters"]
    listed = "\n".join(
        f"{n}. {chapter['title']}: {chapter['goal']}" for n, chapter in enumerate(chapters, 1)
    )
    colors = "\n".join(f"- {c['idea']}: {c['color']}" for c in outline["colors"])
    this = chapters[index]
    points = "\n".join(f"- {point}" for point in this["points"])
    where = (
        "the first chapter: open on the video's title, large, as the example does"
        if index == 0
        else "the last chapter: end on the recap"
        if index == len(chapters) - 1
        else "a middle chapter: open on its heading"
    )
    return (
        f"The video: {outline['title']}\n\nIts chapters:\n{listed}\n\n"
        f"The colour of each idea, in every chapter:\n{colors}\n\n"
        f"Write chapter {index + 1} of {len(chapters)}, {where}.\n"
        f"Title: {this['title']}\nGoal: {this['goal']}\nWhat it says:\n{points}\n"
        f"What is drawn: {this['picture']}\n\n"
        f"The source, for its facts and numbers:\n<source>\n{source}\n</source>"
    )


def retry_prompt(first: str, previous: dict | None, problems: list[str]) -> str:
    if not problems:
        return first
    parts = [
        first,
        "Your last chapter failed these checks:\n" + "\n".join(f"- {p}" for p in problems),
    ]
    if previous:
        parts.append("Your last reply was:\n" + json.dumps(previous, ensure_ascii=False))
    parts.append("Fix them and return the whole chapter again, as the same JSON.")
    return "\n\n".join(parts)


def sandbox_env(home: Path) -> dict[str, str]:
    """All that model-written code gets of this process's environment: no keys, no tokens."""
    return {"PATH": os.environ["PATH"], "HOME": str(home)}


def clean_traceback(error: Exception) -> str:
    """Manim prints tracebacks in boxes; this keeps the lines of code and the error."""
    message = re.sub(r"^.* exited with \d+: ", "", str(error))
    lines = (re.sub(r"[│╭╮╰╯─❱]", " ", line).strip() for line in message.splitlines())
    return "\n".join(" ".join(line.split()) for line in lines if line)


async def lint(scene: Path) -> list[str]:
    """Pyflakes through ruff. An unused import or variable is no reason to ask the model again."""
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "ruff", "check", "--select", "F", "--ignore", "F401,F841",
        "--output-format", "concise", "--no-cache", "--isolated", str(scene),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )  # fmt: skip
    stdout, _ = await process.communicate()
    found = re.findall(r"^.*?:(\d+):\d+: (.*)$", stdout.decode(), re.MULTILINE)
    return [f"line {line}: {message}" for line, message in found]


async def trial_render(narration: list[str], code: str) -> tuple[Gate | None, list[str]]:
    """Runs the scene at low resolution with estimated line lengths, so no voice is paid for."""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "home").mkdir()
        scene, layout = work / "scene.py", work / "layout.json"
        scene.write_text(code)
        if problems := await lint(scene):
            return Gate.lint, problems
        seconds = [count_words(line) * SECONDS_PER_WORD for line in narration]
        try:
            await render_scene(
                scene, "Explainer", seconds, work,
                env=sandbox_env(work / "home"), layout_file=layout, **TRIAL,
            )  # fmt: skip
        except Exception as error:  # noqa: BLE001 - the scene's exception, a timeout, or wrong beats
            return Gate.render, [f"the scene failed when rendered:\n{clean_traceback(error)}"]
        problems = json.loads(layout.read_text())
        return (Gate.layout, problems) if problems else (None, [])


async def run_gates(narration: list[str], code: str) -> tuple[Gate | None, list[str]]:
    for gate, problems in (
        (Gate.content, check_content(narration)),
        (Gate.code, check_code(code, len(narration))),
    ):
        if problems:
            return gate, problems
    return await trial_render(narration, code)


async def write_chapter(llm: LLM, outline: dict, index: int, source: str) -> Chapter:
    first = chapter_prompt(outline, index, source)
    attempts: list[Attempt] = []
    previous, problems = None, []
    for number in range(1, MAX_ATTEMPTS + 1):
        started = time.monotonic()
        try:
            reply = await llm.ask(SYSTEM_PROMPT, retry_prompt(first, previous, problems), SCHEMA)
        except LLMError as error:
            gate = Gate.shape if error.kind == ErrorKind.bad_output else Gate.llm
            problems, previous = [f"{error.kind}: {error}"], None
            attempts.append(
                Attempt(number, gate, problems, error.usage, time.monotonic() - started)
            )
            if error.kind == ErrorKind.provider:
                break  # a login or a limit does not mend between two calls
            continue
        narration, code = reply.data["narration"], reply.data["code"]
        gate, problems = await run_gates(narration, code)
        attempts.append(Attempt(number, gate, problems, reply.usage, time.monotonic() - started))
        if gate is None:
            return Chapter(narration, code, attempts)
        previous = reply.data
    raise ChapterNotWritten(attempts)
