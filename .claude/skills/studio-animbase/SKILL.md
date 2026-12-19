---
name: studio-animbase
description: >-
  Clawd Character Animation. Makes hand-painted 2D character animation with
  ClaudeAnimationBase: Clawd (Claude's crab mascot) with views, emotions,
  eyes, mouths, hats, emotes and dances, painted in p5.js + p5.brush with
  brush strokes, watercolour fills, boiling linework and brush-wipe
  transitions. Storyboards first, builds shot by shot, checks its own work
  with contact sheets and frame strips, and renders an MP4 (with music if
  given). Uses the pinned ClaudeAnimationBase in video-studio. Use when the
  user says "Clawd", "animate a character", "cartoon", "hand-drawn /
  hand-painted animation", "watercolour animation", "p5.js / p5.brush video",
  "ClaudeAnimationBase", or wants a short character piece or music video.
argument-hint: "[what Clawd does, how long]"
---

# studio-animbase

The kit lives in `video-studio/repos/JohnHeibel/ClaudeAnimationBase` (pinned). Its
`ANIMATION_GUIDE.md` holds the rules, the workflow and the full API.

## 1. Make a project copy (never edit the pinned repo)

New scenes go in the kit's `src/scenes/`, so work in a copy. Keep it in the user's project
folder, not in `video-studio/`. From the repo root:

```bash
KIT=$(git rev-parse --show-toplevel)/video-studio/repos/JohnHeibel/ClaudeAnimationBase
P=films/clawd-butterfly                    # the user's project folder
mkdir -p $P && tar -C $KIT --exclude=./node_modules --exclude=./out --exclude=./.git -cf - . | tar -C $P -xf -
ln -sfn $KIT/node_modules $P/node_modules  # share the installed packages
```

If `$KIT/node_modules` is missing, run `bash video-studio/setup.sh animbase` first.

## 2. Read the guide, then build

Read `$P/ANIMATION_GUIDE.md` in full before writing anything. It sets the rules: handmade,
alive, one piece, no text, transitions always, something happens in every scene. Follow its
workflow: storyboard first (show it to the user), then build shot by shot in `src/scenes/`,
set length and tempo in `src/config.js`, and check each shot before moving on.
`src/scenes/demo.js` is a complete 11-second example.

## 3. Render on this machine

There is no GPU, so every command needs `--soft-gl` and the machine's Chromium. Run them inside `$P`:

```bash
export CHROME_PATH=/opt/pw-browsers/chromium
node render.mjs --sheet=0.5,2,4,6 --soft-gl --out=out/check/a.jpg            # contact sheet of chosen times
node render.mjs --strip=2.0:2.5 --soft-gl --out=out/check/strip.jpg          # every frame in a stretch (motion)
node render.mjs --stills=3.2 --soft-gl --out=out/stills                      # full-size PNG
node render.mjs --clip --soft-gl --out=out/video.mp4                         # the whole video, straight to MP4
node render.mjs --clip --soft-gl --audio=assets/song.mp3 --out=out/video.mp4 # with music
```

Open the sheets and strips with your image-reading tool; they are how you see the work.

**Speed:** with the watercolour fills, about 10 seconds per frame here, so 1 second of video
(24 frames) takes about 4 minutes and an 11-second piece about 45 minutes. Extra `--workers` do
not help on this 4-core machine. So:

- Check with sheets and strips (a few frames each), and render the full clip once, in the background.
- For speed, ask the user whether to swap the watercolour fills for flat fills (the kit's README
  suggests this for machines without a GPU, as the fills are the slow part).
- To render part of the video, use `--clip --range=4:6`. `--encode` only works after `--frames`
  has rendered the whole video from the start.

## Hand-off

`out/video.mp4` stands alone or is one shot of a bigger film: put it in HyperFrames
(`/hyperframes`) or Remotion, or join it with ffmpeg. For music, `/studio-librosa` finds the beats
to time the action to. `/studio` explains how the tools combine.
