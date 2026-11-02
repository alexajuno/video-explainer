"""The example chapter the model copies must pass the gates it is held to, on the drawing kit."""

import asyncio
import json
import tempfile
from pathlib import Path

from explainer.checks import check_code, check_content
from explainer.render import concat, probe
from explainer.scene_writer import PROMPTS, run_gates, trial_render

NARRATION = json.loads((PROMPTS / "example_narration.json").read_text())
CODE = (PROMPTS / "example_scene.py").read_text()


def test_example_passes_the_cheap_gates():
    assert check_content(NARRATION) == []
    assert check_code(CODE, len(NARRATION)) == []


def test_example_renders_with_no_layout_problem():
    assert asyncio.run(run_gates(NARRATION, CODE)) == (None, [])


KIT = '''
from manim import DOWN, UP, Arrow, FadeIn
from explainer.scenes.base import AMBER, GREEN, RED, NarratedScene, card, heading, table


class Explainer(NarratedScene):
    def construct(self):
        with self.beat(0):
            self.head = heading("The kit")
            closed = card("closed", GREEN).shift(UP * 1.5)
            opened = card("open", RED).next_to(closed, DOWN * 3)
            self.play(FadeIn(self.head), FadeIn(closed), FadeIn(opened))
            self.play(FadeIn(Arrow(closed.get_bottom(), opened.get_top())))
        with self.beat(1):
            grid = table([["result", "score"], ["ok", "0"], ["FAIL", "8"]]).to_edge(DOWN, buff=1)
            self.play(FadeIn(grid[0]), FadeIn(grid[1]), FadeIn(grid[2].set_color(AMBER)))
'''


def test_card_and_table_draw():
    narration = ["Two states with an arrow between them, " * 3, "And a table of results. " * 4]
    assert check_code(KIT, 2) == []
    assert asyncio.run(trial_render(narration, KIT)) == (None, [])


CROSSED = '''
from manim import LEFT, RIGHT, Arrow, FadeIn
from explainer.scenes.base import NarratedScene, card, text


class Explainer(NarratedScene):
    def construct(self):
        with self.beat(0):
            label = text("too many failures")
            self.play(FadeIn(label), FadeIn(card("a long state name", width=1)))
            self.play(FadeIn(Arrow(LEFT * 3, RIGHT * 3)))
'''


def test_a_line_through_text_is_caught_and_a_narrow_card_grows():
    narration = ["A label with an arrow drawn right through it, " * 3]
    gate, problems = asyncio.run(trial_render(narration, CROSSED))
    assert gate == "layout"
    assert any("Arrow is drawn through 'too many failures'" in p for p in problems)
    assert not any("RoundedRectangle" in p for p in problems)


def test_concat_keeps_both_chapters_and_marks_them():
    async def two_clips(work: Path) -> Path:
        from explainer.render import FFMPEG, run

        clips = []
        for n in (1, 2):
            clip = work / f"{n}.mp4"
            await run(
                *FFMPEG, "-f", "lavfi", "-i", "color=size=64x64:duration=1",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "1",
                "-c:v", "libx264", "-c:a", "aac", str(clip),
            )  # fmt: skip
            clips.append(clip)
        out = work / "video.mp4"
        await concat(clips, ["one", "two"], "test", out)
        return out

    with tempfile.TemporaryDirectory() as tmp:
        out = asyncio.run(two_clips(Path(tmp)))
        made = asyncio.run(probe(out))
        assert made.has_video and made.has_audio and abs(made.duration - 2) < 0.2
