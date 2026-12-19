---
name: studio-manim
description: >-
  Math and Diagram Animation. Animates equations, graphs, charts, maps,
  diagrams, geometry and step-by-step explanations with Manim (the Community
  edition, the engine behind 3Blue1Brown-style videos), with real LaTeX for
  formulas. Renders MP4, a transparent MOV to lay over other footage, or a
  single PNG still. Uses the pinned Manim in video-studio. Use when the user
  says "manim", "animate this equation / formula / proof", "math video",
  "explain this visually", "animated graph / chart / diagram", "draw a route
  on a map", "3Blue1Brown style", "whiteboard explainer", or a film needs an
  explainer shot.
argument-hint: "[what to explain, how long]"
---

# studio-manim

Manim builds animations from Python: shapes, text, LaTeX, axes and graphs, moved with
`self.play(...)`. It uses the pinned Manim in `video-studio/repos/ManimCommunity/manim`, with its
own Python environment. LaTeX (texlive) is installed, so `MathTex` and `Tex` work.

## Before anything

From the repo root:

```bash
M=$(git rev-parse --show-toplevel)/video-studio/repos/ManimCommunity/manim/.venv/bin/manim
$M --version
```

If that fails, install it: `bash video-studio/setup.sh system manim`.

## 1. Write the scene

One Python file per shot, in the user's project folder. One `Scene` class per shot:

```python
from manim import *
config.background_color = "#f3e8d4"          # match the film's palette

class Euler(Scene):
    def construct(self):
        eq = MathTex(r"e^{i\pi} + 1 = 0", font_size=96).to_edge(UP)
        axes = Axes(x_range=[-3, 3], y_range=[-1.5, 1.5], x_length=8, y_length=3).to_edge(DOWN)
        curve = axes.plot(lambda x: np.sin(2 * x), color=YELLOW)
        self.play(Write(eq), run_time=1)
        self.play(Create(axes), Create(curve), run_time=1)
        self.wait(0.5)
```

Good habits:

- **Timing:** the shot's length is the sum of `run_time`s and `wait`s. Plan it to fit the cut
  (use `/studio-librosa` for beat times).
- **Numbers that count up:** `DecimalNumber` with `ValueTracker` and `add_updater`.
- **Follow a path:** `MoveAlongPath(dot, path)`, and `Create(path)` to draw it as it goes.
- **Random layouts:** use `np.random.default_rng(seed)` so each render matches.
- **Fonts:** `Text("...", font="DejaVu Sans")`. Only fonts installed on this machine work (`fc-list`).
- **3D:** `ThreeDScene` with `self.set_camera_orientation(phi=..., theta=...)` works, but renders slowly.

## 2. Render

Check at low quality, then render the final:

```bash
$M -ql -s -o check eq.py Euler            # one PNG still (the last frame): media/images/eq/check.png
$M -ql --fps 30 -o draft.mp4 eq.py Euler  # 480p draft
$M -qh --fps 30 -o euler.mp4 eq.py Euler  # 1080p final: media/videos/eq/1080p30/euler.mp4
$M -qh --fps 30 -t --format=mov -o euler_alpha eq.py Euler   # transparent background, to lay over video
```

Open the still with your image-reading tool before rendering the final. Quality flags:
`-ql` 480p, `-qm` 720p, `-qh` 1080p, `-qk` 4K. Output goes to `media/` next to the scene file.
A short 2D shot takes about 10 seconds at 480p, so render the final in the background if it is long.

## 3. Check it

```bash
ffprobe -v error -show_entries format=duration:stream=width,height -of compact media/videos/eq/1080p30/euler.mp4
```

Pull a strip of frames to look at the motion:

```bash
ffmpeg -loglevel error -y -i media/videos/eq/1080p30/euler.mp4 -vf "select='not(mod(n\,30))',scale=480:-1,tile=4x1" -frames:v 1 strip.png
```

## Reference

The docs and examples are in the repo: `video-studio/repos/ManimCommunity/manim/docs/source/`
(see `examples.rst` for many ready scenes).
