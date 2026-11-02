"""An example chapter: how the pH scale works, in six beats, one per narration line."""

from manim import (
    DOWN,
    LEFT,
    ORIGIN,
    RIGHT,
    UP,
    Arrow,
    BraceBetweenPoints,
    Create,
    Dot,
    FadeIn,
    FadeOut,
    GrowFromEdge,
    LaggedStart,
    Line,
    RoundedRectangle,
    VGroup,
)
from manim.utils.rate_functions import ease_out_cubic

from explainer.scenes.base import (
    AMBER,
    BACKGROUND,
    BLUE,
    BODY_SIZE,
    CYAN,
    GREEN,
    HEADING_SIZE,
    LABEL_SIZE,
    MUTED,
    PANEL,
    RED,
    SAFE_MARGIN,
    TEXT,
    NarratedScene,
    text,
)

# The scale: a bar from pH 0 on the left to pH 14 on the right.
BAR_LEFT, BAR_RIGHT = -5.6, 5.6
BAR_Y, BAR_HEIGHT = -0.35, 0.55
BAR_TOP = BAR_Y + BAR_HEIGHT / 2
# Red to purple from pH 0 to 14. Manim paints a gradient from the end of the list to the start.
GRADIENT = ["#a855f7", "#3b82f6", "#22c55e", "#eab308", "#ef4444"]
REGION_Y = BAR_Y - 1.0  # the lines under the numbers that mark acidic, neutral and basic


def x_of(ph: float) -> float:
    return BAR_LEFT + ph / 14 * (BAR_RIGHT - BAR_LEFT)


class Explainer(NarratedScene):
    def construct(self) -> None:
        with self.beat(0):
            self.question()
        with self.beat(1):
            self.scale()
        with self.beat(2):
            self.what_it_measures()
        with self.beat(3):
            self.examples()
        with self.beat(4):
            self.factor_of_ten()
        with self.beat(5):
            self.recap()

    def question(self) -> None:
        self.head = text("How does the pH scale work?", 54, bold=True)
        self.rule = Line(LEFT * 3, RIGHT * 3, stroke_width=8).next_to(self.head, DOWN, buff=0.4)
        self.rule.set_color(GRADIENT)
        self.play(FadeIn(self.head, shift=UP * 0.3), run_time=1.0)
        self.play(Create(self.rule), run_time=1.0)

    def scale(self) -> None:
        self.bar = RoundedRectangle(
            corner_radius=0.12, width=BAR_RIGHT - BAR_LEFT, height=BAR_HEIGHT, stroke_width=0
        )
        self.bar.set_fill(GRADIENT, opacity=1).move_to([0, BAR_Y, 0])
        # The title becomes the heading: it moves to the top and shrinks to the heading's size.
        self.play(
            self.head.animate.scale(HEADING_SIZE / 54).to_edge(UP, buff=SAFE_MARGIN),
            FadeOut(self.rule),
            GrowFromEdge(self.bar, LEFT),
            run_time=1.2,
        )

        self.numbers = [
            text(str(ph), LABEL_SIZE, MUTED).move_to([x_of(ph), BAR_Y - BAR_HEIGHT / 2 - 0.35, 0])
            for ph in range(15)
        ]
        shown = (FadeIn(number, shift=UP * 0.15) for number in self.numbers)
        self.play(LaggedStart(*shown, lag_ratio=0.12), run_time=1.5)

    def what_it_measures(self) -> None:
        self.play(self.new_heading("pH counts hydrogen ions (H⁺)"))

        self.wait_for_line(0.4)
        y = BAR_TOP + 1.0
        arrow = Arrow([x_of(6.5), y, 0], [x_of(0.5), y, 0], buff=0, color=CYAN, stroke_width=6)
        caption = text("more H⁺, stronger acid", LABEL_SIZE, CYAN).next_to(arrow, UP, buff=0.15)
        self.more_ions = VGroup(arrow, caption)
        self.play(FadeIn(self.more_ions, shift=LEFT * 0.4), run_time=1.0)

        # start and end pH of the line, its name, its colour, and when the voice says it
        regions = [
            (0, 6.6, "Acidic", RED, 0.7),
            (6.7, 7.3, "Neutral", GREEN, 0.8),
            (7.4, 14, "Basic", BLUE, 0.9),
        ]
        self.regions = VGroup()
        for start, end, name, color, fraction in regions:
            line = Line([x_of(start), REGION_Y, 0], [x_of(end), REGION_Y, 0], stroke_width=6)
            line.set_color(color)
            label = text(name, LABEL_SIZE, color).next_to(line, DOWN, buff=0.15)
            region = VGroup(line, label)
            self.regions.add(region)
            self.wait_for_line(fraction)
            self.play(FadeIn(region, shift=UP * 0.15), run_time=0.8)

    def examples(self) -> None:
        # The arrow leaves: the markers need the room above the bar.
        self.play(self.new_heading("Examples"), FadeOut(self.more_ions))

        # name, pH, height of the label above the bar, the edge of the label on its stem, and when
        # the voice says it
        examples = [
            ("Lemon juice", 2, 1.0, ORIGIN, 0.22),
            ("Coffee", 5, 1.0, ORIGIN, 0.36),
            ("Pure water", 7, 1.7, RIGHT, 0.53),
            ("Baking soda", 8, 1.7, LEFT, 0.65),
            ("Bleach", 13, 1.0, ORIGIN, 0.82),
        ]
        self.markers = VGroup()
        for name, ph, height, edge, fraction in examples:
            x, top = x_of(ph), BAR_TOP + height
            dot = Dot([x, BAR_TOP, 0], radius=0.14, color=TEXT).set_stroke(BACKGROUND, 3)
            stem = Line([x, BAR_TOP, 0], [x, top, 0], stroke_width=2, color=MUTED)
            label = text(name, LABEL_SIZE).next_to([x, top, 0], UP, buff=0.1, aligned_edge=edge)
            marker = VGroup(stem, dot, label)
            self.markers.add(marker)
            self.wait_for_line(fraction)
            self.play(FadeIn(marker, shift=DOWN * 0.5, rate_func=ease_out_cubic), run_time=0.8)

    def factor_of_ten(self) -> None:
        # The markers leave: the brackets need the room above the bar.
        self.play(self.new_heading("Each step is ten times more H⁺"), FadeOut(self.markers))
        self.play(self.regions.animate.set_opacity(0.35), run_time=0.5)

        self.wait_for_line(0.3)
        self.play(*(self.numbers[ph].animate.set_color(AMBER) for ph in (3, 4)), run_time=0.5)
        one_step = self.bracket(3, 4, BAR_TOP, "×10")
        self.play(FadeIn(one_step, shift=DOWN * 0.2), run_time=0.8)

        self.wait_for_line(0.72)
        self.play(self.numbers[2].animate.set_color(AMBER), run_time=0.5)
        two_steps = self.bracket(2, 4, one_step.get_top()[1] + 0.1, "×100")
        self.play(FadeIn(two_steps, shift=DOWN * 0.2), run_time=0.8)
        self.brackets = VGroup(one_step, two_steps)

    def bracket(self, low: int, high: int, y: float, label: str) -> VGroup:
        brace = BraceBetweenPoints([x_of(low), y, 0], [x_of(high), y, 0], UP, color=AMBER)
        words = text(label, BODY_SIZE, AMBER, bold=True).next_to(brace, UP, buff=0.1)
        return VGroup(brace, words)

    def recap(self) -> None:
        diagram = VGroup(self.bar, *self.numbers, self.regions, self.brackets)
        self.play(self.new_heading("Recap"), FadeOut(diagram))

        # what the card says, the words to colour in it, and when the voice says it
        regions = {"acidic": RED, "neutral": GREEN, "basic": BLUE}
        rows = [
            ("Below 7 acidic, 7 neutral, above 7 basic", regions, 0.08),
            ("Lower pH, more H⁺", {"H⁺": CYAN}, 0.5),
            ("Each step: ×10", {"×10": AMBER}, 0.66),
        ]
        cards = VGroup()
        for content, colors, _ in rows:
            words = text(content, BODY_SIZE, t2c=colors)
            card = RoundedRectangle(corner_radius=0.15, width=10, height=1.1, stroke_width=0)
            card.set_fill(PANEL, opacity=1)
            cards.add(VGroup(card, words.move_to(card)))
        cards.arrange(DOWN, buff=0.45).move_to([0, -0.2, 0])
        for card, (_, _, fraction) in zip(cards, rows):
            self.wait_for_line(fraction)
            self.play(FadeIn(card, shift=UP * 0.2), run_time=0.8)
