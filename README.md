# explainer

Narrated explainer videos, drawn with Manim, from a question or from documents such as a blog post.

It grew out of [chem-video-service](https://github.com/alexajuno/chem-video-service), which makes one 60 s video for three chemistry questions. This one takes any subject and makes a video of several minutes, in chapters:

```
source        a question, or files: a post, a PR description, notes
outline       a model plans 4 to 9 chapters, one idea each, and a colour per idea    outline.json
chapters      a model writes each chapter's Manim scene and narration, 3 at once     NN/scene.py
  gates       shape, word counts, code filter, lint, a trial render, the layout
voice         OpenAI gpt-4o-mini-tts, voice coral, one call per line                 NN/lineK.mp3
draw          Manim at 1280x720, 30 fps; ffmpeg lays each line on its beat           NN/chapter.mp4
join          the chapters, copied into one mp4 with a chapter mark each             video.mp4
```

## Make a video

You need `uv`, `ffmpeg`, the `claude` CLI logged in, the Noto Sans font, and Manim's build needs (a C compiler, `pkg-config`, Cairo and Pango headers). The voice reads `OPENAI_API_KEY`, or `pass dev/openai-personal-api-key` when it is unset.

```bash
uv sync
uv run python -m explainer.make post.md --out out/circuit-breaker
uv run python -m explainer.make "Why is the sky blue?"
```

Each argument is a file to read, or text to explain when no such file exists. The video is `out/<name>/video.mp4`; each chapter's folder also has `beatN.png`, the last picture of each beat, to look over quickly.

Every step keeps its files and is skipped when they are there. A run that stopped goes on where it stopped. To make one chapter again, delete its folder (`rm -r out/<name>/03`) and run the same command; to plan again, delete `outline.json` and the chapter folders.

| Variable | Default | What it is |
| --- | --- | --- |
| `EXPLAINER_MODEL` | `opus` | The model for the outline and the chapters. |
| `EXPLAINER_EFFORT` | `low` | `--effort` for the `claude` CLI. In the demo, low wrote scenes as good as the default for a seventh of the tokens. |
| `EXPLAINER_TIMEOUT` | `300` | Seconds for one model call. |
| `EXPLAINER_VOICE_MODEL` | `gpt-4o-mini-tts` | `tts-1` is the demo's older voice. |
| `EXPLAINER_VOICE` | `coral` | An OpenAI voice. |

The first video, from the blog post on tuning a circuit breaker (3,169 words), came out at 8 chapters and 9.9 minutes. It took 4.5 minutes to make, with 13 model calls costing $2.14 at list price (the `claude` CLI's figure), and 3 of the 8 chapters needed a second or third attempt. The voice speaks about 0.44 s a word, pauses included.

## The drawing kit

`explainer/scenes/base.py` is what every chapter builds on: `NarratedScene` keeps each beat as long as its line, `text()`, `heading()`, `card()` (a box with text, for a state or a part of a system), `table()`, and one palette. There is no LaTeX: formulas are Unicode text (p₀ = 5%, ln(95) ≈ 4.55). The model's rules are `explainer/prompts/scene_rules.md` and `outline_rules.md`, and its example chapter is the demo's pH scene.

## Test it

```bash
uv run pytest
```

The tests check that the example chapter and the kit pass the gates, with a real low-resolution render, and that chapters join with their marks. They call no model and no voice.

## Later

- A vision model that looks at each beat's picture, since the layout gate only measures text boxes and the lines drawn through them.
- LaTeX, for real formulas.
- A container with no network for the model's code: the code filter is not a sandbox.
