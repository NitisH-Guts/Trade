---
name: studio-3d
description: >-
  3D Scenes. Builds a 3D shot in code and renders it to MP4: three.js through
  react-three-fiber, real physics from @react-three/rapier (things fall,
  bounce, collide, get knocked over, pile up), and film-style effects from
  @react-three/postprocessing (bloom and glow, depth of field, vignette,
  chromatic aberration, noise, glitch, ambient occlusion). Frames are rendered
  one by one on a fake clock, so the same scene always gives the same video,
  even on this machine's software GPU. Uses the pinned three.js,
  react-three-rapier and react-postprocessing in video-studio. Use when the
  user says "3D scene", "three.js", "physics", "make things fall / explode /
  collide", "rapier", "bloom", "glow", "depth of field", "post-processing",
  "render this R3F scene", or wants a 3D shot for a film. For Blender-made
  scenes use /studio-blender instead.
argument-hint: "[what the shot shows, how long]"
---

# studio-3d

Make a 3D shot as a React scene file, then render it to a video. Three tools from
`video-studio/repos/` work together here:

| Tool | Gives you |
|------|-----------|
| three.js (`mrdoob/three.js`) | the 3D engine: meshes, lights, materials, cameras. Its `examples/` and `docs/` folders are the reference. |
| react-three-rapier (`pmndrs/react-three-rapier`) | `<Physics>`, `<RigidBody>`, colliders, joints, forces |
| react-postprocessing (`pmndrs/react-postprocessing`) | `<EffectComposer>` with `<Bloom>`, `<DepthOfField>`, `<Vignette>`, `<ChromaticAberration>`, `<Noise>`, `<Glitch>`, `<N8AO>`… |

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

## Before anything

The renderer needs the rapier and postfx parts installed. A fresh session's setup script
does this; if the renderer says something is missing, run from the repo root:

```bash
bash video-studio/setup.sh rapier postfx
```

## 1. Write the scene

One `.jsx` file whose default export returns a `<Canvas>`. Start from
`${CLAUDE_SKILL_DIR}/example.jsx` (crates and glowing orbs falling onto a floor, with bloom
and a vignette). Keep the user's scenes in their own project folder, not inside this skill.

```jsx
import { Canvas } from '@react-three/fiber';
import { Physics, RigidBody } from '@react-three/rapier';
import { EffectComposer, Bloom } from '@react-three/postprocessing';
export default function Scene() {
  return (
    <Canvas shadows camera={{ position: [6, 5, 8], fov: 40 }}>
      ...
    </Canvas>
  );
}
```

Imports that work: `react`, `three` (and `three/examples/jsm/...` addons), `@react-three/fiber`,
`@react-three/drei`, `@react-three/rapier`, `@react-three/postprocessing`, `postprocessing`.
Images and `.glb` models imported from the scene file are bundled in.

Rules for scenes that render well:

- **Animate from the clock, never from `Math.random()` per frame.** Use `useFrame((state, dt) => ...)`
  and `state.clock.elapsedTime`. Random layouts must be fixed in a `useMemo` or computed from the index,
  so every render matches.
- **Physics starts when the scene first shows.** Frame 0 of the video is the scene's first
  visible frame, so objects begin where you placed them.
- **Glow needs `toneMapped={false}`** and an `emissiveIntensity` above 1 on the material, with
  `<Bloom luminanceThreshold={0.7} mipmapBlur />`.
- **Only the canvas is recorded.** Titles and captions go in the edit (HyperFrames, Remotion, ffmpeg)
 . (drei's `Text` fetches a font from a blocked CDN; avoid it.)
- **Moving camera:** set it in `useFrame` from `state.clock.elapsedTime`, for example
  `state.camera.position.set(8 * Math.sin(t / 4), 4, 8 * Math.cos(t / 4)); state.camera.lookAt(0, 0, 0)`.
- **A scene that loads something first** can set `window.__sceneReady = false` at the top of the file
  and `true` once ready; the renderer waits for it.

## 2. Check one still, then render

There is no GPU here: rendering is software (SwiftShader). Check a small still first, then
the video.

```bash
node ${CLAUDE_SKILL_DIR}/render3d.mjs --scene=scene.jsx --out=out/check.png --still=1.5 --width=960 --height=540
node ${CLAUDE_SKILL_DIR}/render3d.mjs --scene=scene.jsx --out=out/shot.mp4 --seconds=4
```

Open the PNG with your image-reading tool before rendering the full video. Options:
`--seconds` (default 4), `--fps` (30), `--width`/`--height` (1920×1080), `--still=T` (one PNG at T seconds),
`--keep-frames` (keep the PNG frames in `<out>.build/frames`). It prints `page errors:` if the
scene threw; fix those first.

Speed: about 0.45 s per frame at 1080p for a scene like the example (a 4-second shot takes about a
minute); heavy effects and many objects are slower. Run long renders in the background.

## 3. Check the video

Pull a strip of frames and look at it:

```bash
ffmpeg -loglevel error -y -i out/shot.mp4 -vf "select='not(mod(n\,30))',scale=480:-1,tile=4x1" -frames:v 1 out/strip.png
```

Things fall at real speed (a 5 m drop takes about one second). If they look too fast or slow,
check `gravity` and the object sizes (units are metres) before touching the renderer.

## Hand-off

The MP4 is a shot for a film: put it in a HyperFrames composition (`/hyperframes`), a Remotion
`<OffthreadVideo>`, or join it with ffmpeg. `/studio` explains how the tools combine.
