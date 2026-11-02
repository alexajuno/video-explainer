"""The first step: a model reads the source and plans the video as chapters.

A 60 s scene fits in one model call; a video of several minutes does not, so the model plans it
first, and each chapter is then written on its own (scene_writer.py) with this outline as its brief.
"""

from dataclasses import dataclass

from explainer.llm import LLM, LLMError, Usage
from explainer.render import PROJECT_ROOT

RULES = (PROJECT_ROOT / "explainer" / "prompts" / "outline_rules.md").read_text()
ACCENTS = ["RED", "GREEN", "BLUE", "CYAN", "AMBER", "YELLOW", "ORANGE", "TEAL", "PINK"]
MIN_CHAPTERS, MAX_CHAPTERS = 4, 9
ATTEMPTS = 2

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "colors": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "idea": {"type": "string"},
                    "color": {"type": "string", "enum": ACCENTS},
                },
                "required": ["idea", "color"],
                "additionalProperties": False,
            },
        },
        "chapters": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "goal": {"type": "string"},
                    "points": {"type": "array", "items": {"type": "string"}},
                    "picture": {"type": "string"},
                },
                "required": ["title", "goal", "points", "picture"],
                "additionalProperties": False,
            },
        },
        "left_out": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "colors", "chapters", "left_out"],
    "additionalProperties": False,
}


@dataclass
class Outlined:
    outline: dict
    usage: list[Usage]


def check_outline(outline: dict) -> list[str]:
    count = len(outline["chapters"])
    if not MIN_CHAPTERS <= count <= MAX_CHAPTERS:
        return [f"the outline has {count} chapters; it needs {MIN_CHAPTERS} to {MAX_CHAPTERS}"]
    return []


def source_prompt(source: str) -> str:
    return f"The source:\n\n<source>\n{source}\n</source>"


async def write_outline(llm: LLM, source: str) -> Outlined:
    used: list[Usage] = []
    prompt, problems = source_prompt(source), []
    for _ in range(ATTEMPTS):
        asked = prompt
        if problems:
            asked += "\n\nYour last outline failed these checks:\n- " + "\n- ".join(problems)
        try:
            reply = await llm.ask(RULES, asked, SCHEMA)
        except LLMError as error:
            if error.usage:
                used.append(error.usage)
            problems = [str(error)]
            continue
        used.append(reply.usage)
        problems = check_outline(reply.data)
        if not problems:
            return Outlined(reply.data, used)
    raise RuntimeError(f"no outline after {ATTEMPTS} attempts: {'; '.join(problems)}")
