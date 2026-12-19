# Video studio

Thirteen open-source video and animation tools, pinned to versions tested together, plus one script that installs everything in a fresh cloud session.

## In a new session

Tell Claude: **"run `bash video-studio/setup.sh`"**. It fetches the repos (git submodules) and installs all their dependencies. A full run takes about 5–10 minutes; to install only some parts, name them:

```bash
bash video-studio/setup.sh lemo manim
```

The parts are `system`, `lemo`, `remotion`, `manim`, `pixelfx`, `librosa`, `shotcraft`, `blender`, `rapier`, `reanimate`, `hyperframes`, `threejs`, `animbase` and `postfx`. `system` covers ffmpeg 7, LaTeX, Blender, xvfb, uv and bun; run it first if you choose parts.

The cloud environment's network must allow `johnvansickle.com`, `www.remotion.pro`, `huggingface.co`, `us.aws.cdn.hf.co` and `cdn.playwright.dev`. The **Trade** environment already does.

## What is here

| Folder in `repos/` | What it does | Check it works |
|---|---|---|
| `lemomo-ai/lemo-opuscar` | Styled short films (watercolor and more) with voice and music | its skill: "make a 30-second watercolor film" |
| `remotion-dev/remotion` | Videos written in React | `cd packages/core && bun run make` |
| `ManimCommunity/manim` | Math animations, with LaTeX | `uv run manim --version` |
| `patch-gg/pixelfx` | Pixel-art effects | `npm run check` |
| `librosa/librosa` | Audio analysis (beats, tempo, spectra) | `.venv/bin/python -c "import librosa"` (run outside the repo folder) |
| `Vincentwei1021/video-shotcraft` | Shot and storyboard toolkit | `npm test` |
| `ahujasid/mcp-for-blender` | Lets Claude drive Blender (MCP server) | see below |
| `pmndrs/react-three-rapier` | Physics for react-three-fiber 3D scenes | `corepack yarn build` |
| `NiazMorshed2007/reanimate` | Claude Code skill: records an animation from a site, video, gif or Lottie, rebuilds it in your code and compares frame by frame | `/reanimate the hero entrance on https://example.com, into components/Hero.tsx` |
| `heygen-com/hyperframes` | HeyGen's HTML-to-video framework: write HTML, CSS and GSAP, render deterministic MP4s; ships 9 agent skills | `hyperframes init demo --example blank --non-interactive`, then `hyperframes render` |
| `mrdoob/three.js` | The 3D library for the web (WebGL and WebGPU), built locally as `build/three.module.js` with all of `examples/jsm` addons | import `build/three.module.js` in a page; `npm run build` |
| `JohnHeibel/ClaudeAnimationBase` | Hand-painted character animation kit (Clawd) in p5.js + p5.brush, with an animation guide and a headless renderer | `CHROME_PATH=/opt/pw-browsers/chromium node render.mjs --sheet=0,1,2,3,4,5 --soft-gl --out=out/sheet.jpg` |
| `pmndrs/react-postprocessing` | Post-processing effects (bloom, depth of field, vignette, chromatic aberration, glitch, SSAO…) for react-three-fiber scenes | `<EffectComposer><Bloom mipmapBlur /></EffectComposer>` inside a `<Canvas>` |

## Notes

- **reanimate** is linked as a project skill (`.claude/skills/reanimate`), so `/reanimate` works in every Trade session once setup has run.
- **HyperFrames** ships 9 project skills (`/hyperframes`, `/hyperframes-cli`, `/hyperframes-registry`, `/media-use`, `/reverse-any-video`, `/remotion-to-hyperframes`, `/slideshow`, `/style-sampling`, `/figma`). The pinned CLI is the `hyperframes` command; skills that call `npx hyperframes` use HeyGen's published npm release instead. Setup turns usage telemetry off.
- **Voice:** ElevenLabs works through the session's connected key. The offline Kokoro voice is installed by the `lemo` part. Whisper (speech check) downloads its model on first use; keep `HF_HUB_DISABLE_XET=1` set.
- **Blender MCP:** Blender needs a display, so start it on a virtual one:
  `xvfb-run -a -s "-screen 0 1280x800x24" blender &`
  The setup registers the `blender` MCP server with Claude Code; its tools appear in the *next* session. Until then, call tools directly:
  `repos/ahujasid/mcp-for-blender/.venv/bin/python blender_mcp_call.py` (lists the tools), or
  `... blender_mcp_call.py execute_blender_code '{"code": "..."}'`.
- **Remotion:** `bun install` reports one failed package (`@electron/node-gyp`, a GitHub download the cloud proxy blocks). The script fetches it with git and patches it in, so this is expected.
- **three.js** unit tests (`npm run test-unit`) load QUnit from `cdn.jsdelivr.net`, which the Trade environment does not allow; the library itself needs nothing from the network. Run tests with `PUPPETEER_EXECUTABLE_PATH=/opt/pw-browsers/chromium`.
- **ClaudeAnimationBase:** ask Claude to read its `ANIMATION_GUIDE.md` first. There is no GPU here, so pass `--soft-gl` (about 7 s per frame with watercolour fills; ask for fewer fills to go faster) and set `CHROME_PATH=/opt/pw-browsers/chromium`.
- Installed files (`node_modules`, `.venv`, models) stay out of git. Each new session reinstalls them with the script.
