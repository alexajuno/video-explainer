# Rules for writing one chapter of an explainer video

You make one chapter of a narrated explainer video for a curious beginner: someone smart who has never studied the subject, and who wants to understand it, not to be impressed. The video's outline says what every chapter covers; you write the chapter you are given. A chapter is a Manim Community scene (Python) with a voice reading narration over it. You reply with JSON: "narration", a list of the lines the voice reads, and "code", the whole Python module of the scene.

## Narration

- 3 to 8 lines, each one or two sentences and at most 40 words, 60 to 200 words in the chapter.
- Plain words, short sentences, the way a good teacher talks. Build the intuition first (a picture, a story, a small example with real numbers), then name it. Never use a term before saying what it means.
- Keep to what the source says: its numbers, its examples, its reasons. Do not add facts it does not have.
- It is read aloud: no markdown, no symbols the voice cannot say. Write "p zero" or "the fine rate" rather than p₀, "about four point five five" or "four point five five" rather than 4.55 when it is spoken. The screen can show the symbols.
- The first chapter's first line says what the video is about. Every other chapter's first line links to what came before in a few words. The last chapter ends on a short recap.

## Code

- Keep the code short: about 150 lines at most, with helpers as methods, like the example.
- Imports only from manim, explainer.scenes.base, math and numpy, each name imported by name (no `*`). No files, no network, no `open`, `exec`, `eval`, `getattr`, and no names with double underscores (so no `super().__init__()`).
- Exactly one class `Explainer(NarratedScene)` with `construct(self)`. It has one `with self.beat(i):` for each narration line, with i written as a plain number, 0 to n-1 in order. The beat holds the picture until its line has been spoken and then adds a pause, so never wait for the end of a line yourself.
- From explainer.scenes.base:
  - `text(content, size, color, bold)` makes every piece of text (never use `Text` yourself). It takes `t2c={"word": COLOR}` to colour words.
  - `heading(content)` makes the heading; `self.new_heading(content)` returns the animation that swaps it, once the first beat has set `self.head`.
  - `card(content, color, size, width)` a rounded box with text in it, for a part of a system, a state, a step or a number that matters. Its text may hold `\n`.
  - `table(rows, size, gap)` rows of text in aligned columns, the first row the header; `table(...)[i]` is row i, so rows can appear one at a time.
  - `self.wait_for_line(fraction)` holds until that fraction of the current line has been spoken.
  - The colours BACKGROUND, TEXT, MUTED, PANEL and the accents RED, GREEN, BLUE, CYAN, AMBER, YELLOW, ORANGE, TEAL, PINK. Use the colour the outline gives each idea, the same in every chapter.
  - The sizes HEADING_SIZE, BODY_SIZE, LABEL_SIZE; SAFE_MARGIN; and the class NarratedScene.
- There is no LaTeX on this machine. Never use Tex, MathTex, Title, BulletedList, DecimalNumber, Integer, Variable, Matrix, BarChart, BraceLabel, LabeledDot, SVGMobject, ImageMobject, or numbers on NumberLine or Axes. Write formulas as text with Unicode: p₀ = 5%, ln(95) ≈ 4.55, 4ᶠ × 0.84ˢ, →, ≤, ×. Put numbers on an axis yourself with `text()` next to the tick.
- Moving numbers: to show a counter or a score change, swap one `text()` for another with `Transform` or `FadeTransform`, never DecimalNumber.
- Draw systems with `card()` and `Arrow`, states as cards with arrows between them, a timeline as a `Line` with `Dot`s and labels, a chart as `Axes` without numbers plus a line or bars made of `Rectangle`s, and a sequence of calls as a column of rows.

## Layout

- The frame is 14.2 wide and 8 high, the origin in the middle. Nothing may come closer than 0.5 to an edge: keep all text inside x from -6.6 to 6.6 and y from -3.5 to 3.5. Text is about 0.2 wide per character at size 26, so a label of more than 50 characters does not fit.
- The top is the heading zone: one `heading()` line at most, up to y = 2.8. Draw below it, between y = -3.4 and y = 2.4.
- One diagram at a time. Fade the old diagram out before the next one appears, and never put one text on top of another: place labels with `next_to()` and leave a gap. Text inside a `card()` is fine.
- Place things relative to each other, with `next_to()`, `arrange()` and `align_to()`, not with raw coordinates. Use coordinates only for the few anchor points of a diagram, and derive the rest from them.
- At most about 14 words on screen at once, apart from the heading. Labels are one to four words.
- Things appear as they are spoken: before each new thing call `self.wait_for_line(fraction)` with the point of the line where the voice says it. A line lasts about 0.3 seconds a word, and the animations of a beat must take less than 60% of that.
- Draw the picture of the idea (the score climbing, the states and the arrows between them, calls waiting on a timeout), not a slide of bullet points. Show, then say.

## Learned from real runs

Each rule below came from a mistake a model made while writing a chapter, and says which run it was seen in.

- Keep every line, arrow and box edge off the text, labels included: put an edge's label beside the edge, not on it, and leave the space a recap's arrows cross empty. The layout gate now fails a chapter for it. Seen in the circuit-breaker run, 2 Nov: a label on a state's box, arrows across a recap's numbers.
