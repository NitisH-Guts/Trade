---
name: studio
description: >-
  Video Studio. The front desk for the thirteen video and animation tools in
  video-studio/: says which tool (and which skill) fits each shot, checks
  they are installed, and runs a whole film from plan to final MP4, combining
  tools: narration with ElevenLabs, music, beats from librosa, shots from
  Blender, Manim, 3D physics, pixel effects, Remotion or hand-painted
  character animation, then the edit in HyperFrames and a loudness-checked
  mix. Use when the user says "make a video / film / short / reel / promo /
  explainer", "use all the tools", "which tool should I use", "video
  studio", "what can you make videos with", "is the video studio
  installed", or asks for a film that mixes several kinds of shots.
argument-hint: "[topic, length, style]"
---

# studio

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives). The tools are
pinned in `video-studio/repos/` (see `video-studio/README.md`).

## Check the studio is installed

A new session's setup script installs everything. To check, or to install what is missing, from
the repo root:

```bash
bash video-studio/setup.sh            # everything (idempotent: quick when already installed)
bash video-studio/setup.sh manim      # or just the parts you need
```

Parts: `system lemo remotion manim pixelfx librosa shotcraft blender rapier reanimate hyperframes threejs animbase postfx`.

## Which tool, which skill

| The shot or job | Skill | Tool |
|-----------------|-------|------|
| A whole film in a named art style (watercolour, ukiyo-e, oil paint, 99 styles) | `/lemo-opuscar` | lemo-opuscar |
| Edit, titles, captions, transitions, the final assembly (HTML + GSAP) | `/hyperframes` (and `/hyperframes-cli`, `/hyperframes-registry`, `/media-use`) | HyperFrames |
| A video written in React (titles, data, templates) | `/remotion-best-practices`, `/remotion-create`, `/remotion-render`, `/remotion-captions` | Remotion |
| A product promo from a real web page | `/video-shotcraft` | video-shotcraft |
| Equations, graphs, diagrams, maps, explainers | `/studio-manim` | Manim |
| A modelled 3D set (room, harbour, landscape), Cycles or EEVEE | `/studio-blender` | Blender + mcp-for-blender |
| 3D with physics (falling, collisions) and effects (bloom, depth of field) | `/studio-3d` | three.js + react-three-rapier + react-postprocessing |
| Pixel-art effects (fire, magic, sparkles, impacts) | `/pixelfx` | pixelfx |
| Hand-painted character animation (Clawd) | `/studio-animbase` | ClaudeAnimationBase |
| Beats, tempo, cuts on the music | `/studio-librosa` | librosa |
| Copy an animation from a site or video into code | `/reanimate` | reanimate |
| Remake an existing video, a style episode, a slideshow, a Figma design | `/reverse-any-video`, `/style-sampling`, `/slideshow`, `/figma` | HyperFrames |
| Move a Remotion or other project into HyperFrames | `/remotion-to-hyperframes` | HyperFrames |

## This machine (read before rendering)

- **No GPU, 4 CPU cores.** Everything renders in software. Check a still first, render long
  things in the background, and keep films short (30–60 s) unless the user wants more.
- **Remotion** can't download its own browser here (remotion.media is blocked). In every Remotion
  project, add this line to `remotion.config.ts`:
  `Config.setBrowserExecutable("/opt/pw-browsers/chromium_headless_shell");`
  (or pass `--browser-executable=/opt/pw-browsers/chromium_headless_shell` to each command).
  `npx create-video@latest` installs the published Remotion; the pinned repo is the source and docs.
- **HyperFrames:** use the `hyperframes` command (`~/.local/bin/hyperframes`, the pinned build),
  not `npx hyperframes`, which fetches another version.
- **Chrome for any other tool:** `/opt/pw-browsers/chromium` (full) or
  `/opt/pw-browsers/chromium_headless_shell`.
- **lemo-opuscar** uses the pinned library through `LEMO_OPUSCAR_HOME` (set in `.claude/settings.json`).
- **pixelfx:** its skill says to clone the repo if there's no `tools/render.mjs` in the working
  directory. Don't clone: run its tools from `video-studio/repos/patch-gg/pixelfx`.
- **ElevenLabs** (voice, music, sound effects): the key is added by the network proxy for
  `api.elevenlabs.io`. Never write a key into a file.
- **Blocked hosts** include cdn.jsdelivr.net (pages that load libraries from it will fail; bundle
  them instead).

## Making a film with several tools

Use this order. Each step has a skill above.

1. **Plan.** Topic, length (30 s is a good default), look, the beats of the story, which tool makes
   each shot. Write the script lines (about 2.5 words per second of narration). If the user wants to
   approve a storyboard, stop and show it.
2. **Voice.** Put the lines in `lines.json` (`[{"id": "v1", "text": "..."}]`) and run
   `python3 ${CLAUDE_SKILL_DIR}/voice.py lines.json voices/`. It writes `voices/<id>.wav` and
   `voices/dur.json` (each line's length), which sets how long each shot must be.
3. **Music.** The user's track, or generate one (`/media-use`, or lemo-opuscar's music tier).
4. **Beats.** `/studio-librosa` on the music with `--snap` at your planned cut times, so cuts land on beats.
5. **Shots.** Render each shot with its tool, to the length the voice and beats set. Check a still of
   every shot before rendering it in full. Keep all files in the film's project folder (outside
   `video-studio/`).
6. **Edit.** Assemble in HyperFrames (`/hyperframes`): each shot as a clip at its beat time, voice
   clips with `data-duration`, captions, transitions, music. Run its check, then render.
7. **Mix and deliver.** Bring the loudness to about -16 LUFS and check it:

   ```bash
   ffmpeg -y -i film.mp4 -c:v copy -af loudnorm=I=-16:TP=-1.5:LRA=11 -ar 48000 film_final.mp4
   ffmpeg -i film_final.mp4 -af ebur128=peak=true -f null - 2>&1 | grep -A3 Summary
   ```

   Pull a strip of frames (`-vf "select='not(mod(n\,30))',scale=320:-1,tile=6x1"`) and look at it before
   handing over. Send the user the final file.

Demo or test films don't go into the repo; keep them in the project folder unless the user says otherwise.
