"""What every narrated scene shares: the look, and the beats that keep picture and voice together.

This module is imported only by Manim's process (see render.py), never by the server.
"""

import json
import math
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from manim import (
    BOLD,
    RIGHT,
    UP,
    Animation,
    FadeIn,
    FadeOut,
    ManimColor,
    MarkupText,
    RoundedRectangle,
    Scene,
    Succession,
    Text,
    VGroup,
    VMobject,
    config,
)

from explainer.render import AUDIO_ENV, BEATS_ENV, LAYOUT_ENV

# The look. Colours are flat hex values; one accent colour stands for one idea.
BACKGROUND = "#0f172a"  # dark navy
TEXT = "#f1f5f9"  # off-white
MUTED = "#94a3b8"  # for what the eye should skip over
PANEL = "#1e293b"  # a card behind text
# Accent colours. Pick one per idea and keep it for that idea through the whole video.
RED = "#f87171"
GREEN = "#4ade80"
BLUE = "#818cf8"
CYAN = "#22d3ee"
AMBER = "#fbbf24"
YELLOW = "#fde047"
ORANGE = "#fb923c"
TEAL = "#2dd4bf"
PINK = "#f472b6"
# Has superscripts and subscripts (10⁻⁷, p₀), Greek letters, ×, ≈ and ≤. Manim falls back to
# another font without a warning when it is missing.
FONT = "Noto Sans"
SAFE_MARGIN = 0.5  # nothing is drawn closer than this to the frame edge, in Manim units

HEADING_SIZE = 40
BODY_SIZE = 32
LABEL_SIZE = 26

LEFT_EDGE = -RIGHT  # aligned_edge for a table cell

PAUSE = 0.3  # seconds of silence after each narration line


def text(
    content: str, size: int = BODY_SIZE, color: str = TEXT, bold: bool = False, **kwargs
) -> Text:
    weight = BOLD if bold else "NORMAL"
    return Text(content, font=FONT, font_size=size, color=color, weight=weight, **kwargs)


def heading(content: str) -> Text:
    """The heading zone: one line at the top of the frame."""
    return text(content, HEADING_SIZE, bold=True).to_edge(UP, buff=SAFE_MARGIN)


def card(
    content: str, color: str = TEXT, size: int = LABEL_SIZE, width: float | None = None
) -> VGroup:
    """A rounded box with text in it, for a part of a system, a state or a step. The text can hold
    a line break (\\n). The box is as wide as `width`, but never narrower than the text and a
    margin."""
    words = text(content, size, color)
    frame = RoundedRectangle(
        corner_radius=0.15,
        width=max(width or 0, words.width + 0.6),
        height=words.height + 0.5,
        stroke_color=color,
        stroke_width=3,
    ).set_fill(PANEL, opacity=1)
    return VGroup(frame, words.move_to(frame))


def table(rows: list[list[str]], size: int = LABEL_SIZE, gap: float = 0.6) -> VGroup:
    """Rows of text in aligned columns, the first row in MUTED as the header. Each row is a VGroup
    of its cells, so `table(...)[2]` is the third row, to show or colour on its own."""
    cells = [
        [text(cell, size, MUTED if r == 0 else TEXT) for cell in row] for r, row in enumerate(rows)
    ]
    widths = [max(row[c].width for row in cells) for c in range(len(cells[0]))]
    height = max(cell.height for row in cells for cell in row) + 0.25
    grid = VGroup()
    for r, row in enumerate(cells):
        line = VGroup()
        x = 0.0
        for c, cell in enumerate(row):
            cell.move_to([x, -r * height, 0], aligned_edge=LEFT_EDGE)
            line.add(cell)
            x += widths[c] + gap
        grid.add(line)
    return grid.move_to([0, 0, 0])


def box(t: Text | MarkupText) -> tuple[float, float, float, float]:
    """left, right, bottom and top of the text, in Manim units"""
    return t.get_left()[0], t.get_right()[0], t.get_bottom()[1], t.get_top()[1]


def where(t: Text | MarkupText) -> str:
    left, right, bottom, top = box(t)
    return f"'{t.original_text}' (x {left:.1f} to {right:.1f}, y {bottom:.1f} to {top:.1f})"


class NarratedScene(Scene):
    """A video made of beats. One beat is one narration line and the animations shown during it.

    The beat lengths follow the audio, which is only known once the voice has spoken, so the scene
    reads the length of each line from a file and writes the length each beat really took.

        with self.beat(0):
            self.play(FadeIn(title))
    """

    def setup(self) -> None:
        self.camera.background_color = ManimColor(BACKGROUND)
        self.audio_seconds: list[float] = json.loads(Path(os.environ[AUDIO_ENV]).read_text())
        self.beat_seconds: list[float] = []
        self.layout_problems: list[str] = []
        self._beat_index = 0
        self._beat_start = 0.0

    def new_heading(self, content: str) -> Animation:
        """Replaces `self.head`: the old heading fades out, then the new one fades in."""
        old, self.head = self.head, heading(content)
        fade_in = FadeIn(self.head, shift=UP * 0.15, run_time=0.7)
        return Succession(FadeOut(old, run_time=0.5), fade_in)

    def tear_down(self) -> None:
        Path(os.environ[BEATS_ENV]).write_text(json.dumps(self.beat_seconds))
        if LAYOUT_ENV in os.environ:
            Path(os.environ[LAYOUT_ENV]).write_text(json.dumps(self.layout_problems))

    @contextmanager
    def beat(self, index: int) -> Iterator[None]:
        """On exit, holds the picture until the line and a pause have played, then records it."""
        self._beat_index, self._beat_start = index, self.time
        yield
        self.hold_until(self._beat_start + self.audio_seconds[index] + PAUSE)
        self.beat_seconds.append(self.time - self._beat_start)
        if LAYOUT_ENV in os.environ:
            self.check_layout(index)

    def check_layout(self, index: int) -> None:
        """Notes the text that reaches past the safe margin, sits on other text, or has a line
        drawn through it (an arrow, an edge, a box too small for it), as the beat ends. It
        compares the boxes of the text with points along each line, not the picture."""
        texts = [
            m
            for m in self.get_mobject_family_members()
            if isinstance(m, Text | MarkupText) and m.get_fill_opacity() > 0
        ]
        boxes = [box(t) for t in texts]
        x_limit = config.frame_x_radius - SAFE_MARGIN
        y_limit = config.frame_y_radius - SAFE_MARGIN
        slack = 0.01  # the heading sits exactly on the margin
        problems = []
        for t, (left, right, bottom, top) in zip(texts, boxes):
            past = {
                "left": -x_limit - left,
                "right": right - x_limit,
                "bottom": -y_limit - bottom,
                "top": top - y_limit,
            }
            sides = [f"{side} by {by:.2f}" for side, by in past.items() if by > slack]
            if sides:
                problems.append(f"{where(t)} reaches past the safe margin: {', '.join(sides)}")
        for i, (a_left, a_right, a_bottom, a_top) in enumerate(boxes):
            for j in range(i + 1, len(texts)):
                b_left, b_right, b_bottom, b_top = boxes[j]
                wide = min(a_right, b_right) - max(a_left, b_left)
                high = min(a_top, b_top) - max(a_bottom, b_bottom)
                if wide > slack and high > slack:
                    problems.append(f"{where(texts[i])} overlaps {where(texts[j])}")
        problems += self.lines_through_text(texts, boxes)
        shown = problems[:6]  # a broken scene can have hundreds
        if len(problems) > len(shown):
            shown.append(f"and {len(problems) - len(shown)} more")
        self.layout_problems += [f"beat {index}: {problem}" for problem in shown]

    def lines_through_text(
        self, texts: list[Text | MarkupText], boxes: list[tuple[float, float, float, float]]
    ) -> list[str]:
        glyphs = {id(part) for t in texts for part in t.get_family()}
        inset = 0.04  # a line that only grazes the text's box is fine
        problems = []
        for m in self.get_mobject_family_members():
            if (
                id(m) in glyphs
                or not isinstance(m, VMobject)
                or len(m.points) == 0
                or m.get_stroke_width() == 0
                or m.get_stroke_opacity() == 0
            ):
                continue
            points = [m.point_from_proportion(k / 48) for k in range(49)]
            for t, (left, right, bottom, top) in zip(texts, boxes):
                if any(
                    left + inset < x < right - inset and bottom + inset < y < top - inset
                    for x, y, _ in points
                ):
                    problems.append(f"a {type(m).__name__} is drawn through {where(t)}")
        return problems

    def wait_for_line(self, fraction: float) -> None:
        """Inside a beat: holds the picture until `fraction` of the line has played, so that an
        animation lands near the words it shows."""
        self.hold_until(self._beat_start + fraction * self.audio_seconds[self._beat_index])

    def hold_until(self, time: float) -> None:
        shortfall = time - self.time
        if shortfall > 0:
            # Manim writes int(seconds * fps) frames: ask for the frames needed plus half a frame.
            frames = math.ceil(shortfall * config.frame_rate)
            self.wait((frames + 0.5) / config.frame_rate)
