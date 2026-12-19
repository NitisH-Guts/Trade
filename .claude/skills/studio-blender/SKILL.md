---
name: studio-blender
description: >-
  Blender Scenes. Builds and renders 3D scenes in Blender: modelled sets,
  lighting, materials, keyframed animation and camera moves, rendered with
  Cycles (realistic), EEVEE (fast) or Workbench (preview) to PNG frames, an
  MP4 or a still. Two ways in: a headless Python script (always works, best
  for finished shots), or live control of a running Blender through the
  Blender MCP server (look at the scene, change it step by step). Uses the
  pinned mcp-for-blender in video-studio and the installed Blender 4.0. Use
  when the user says "Blender", "build a 3D set / room / landscape / harbour",
  "low-poly scene", "render in Cycles / EEVEE", "keyframe this", "camera fly
  through", "open this .blend", or wants a modelled 3D shot. For physics-heavy
  or effects-heavy web 3D use /studio-3d instead.
argument-hint: "[what the scene shows, how long, which engine]"
---

# studio-blender

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

This machine has Blender 4.0.2, no GPU and 4 CPU cores, and no screen: anything that opens
Blender's window runs under `xvfb-run` (a virtual display). If `blender` is missing, run
`bash video-studio/setup.sh system blender` from the repo root.

## Way 1: a headless script (finished shots)

Copy `${CLAUDE_SKILL_DIR}/template.py` into the user's project and edit its `build()`
function. It builds everything with `bpy.data` and `bmesh` (no UI operators), animates with
keyframes, and renders.

```bash
# a still at 1.5 s, to check the look (open it with your image-reading tool)
xvfb-run -a blender -b --factory-startup --python scene.py -- --out out/check --engine eevee --still 1.5 --res 960x540
# the shot: PNG frames out/shot_0001.png ..., then an MP4
xvfb-run -a blender -b --factory-startup --python scene.py -- --out out/shot --engine eevee --seconds 4
ffmpeg -loglevel error -y -framerate 30 -i out/shot_%04d.png -c:v libx264 -pix_fmt yuv420p -crf 18 out/shot.mp4
```

Options: `--engine cycles|eevee|workbench`, `--samples` (Cycles, default 16), `--seconds`, `--fps` (30),
`--res 1920x1080`, `--still T`, `--save scene.blend` (keep the file to reopen later).

Engines on this machine:

| Engine | Use for | Speed here |
|--------|---------|------------|
| `workbench` | layout and motion checks (grey, no materials) | under 1 s per frame |
| `eevee` | most shots: soft shadows, glow, quick | about 2 s per frame at 960×540 |
| `cycles` | realistic light and glass; keep samples low (10–32) | grows with samples and resolution |

Render long shots in the background, and check a still first. Cycles has **no denoiser** in this
build: leave `use_denoising` off (it errors), and use a few more samples instead.

Script rules (they keep scripts working in any Blender):

- Find shader nodes by type, never by name: `next(n for n in nodes if n.type == 'BSDF_PRINCIPLED')`.
- Material colours go on the node inputs (`Base Color`, `Emission Color`), not `material.diffuse_color`.
- Read engine names from `bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items`; don't hardcode them.
- Build with `bpy.data` and `bmesh`. `bpy.ops` operators that need a 3D view fail headless.

## Way 2: live control through MCP (exploring, step by step)

Start Blender on a virtual display. The add-on starts its server on port 9876 by itself:

```bash
xvfb-run -a -s "-screen 0 1280x800x24" blender &
```

- **If this session has the `mcp__blender__*` tools** (setup registers the `blender` MCP server; it
  shows up in the session after setup ran), use them: `get_scene_info`, `execute_blender_code`
  (any Python with the full `bpy` API), `look` (a quick render you can see), and `search_assets` /
  `import_asset` for Poly Haven models. Don't use the paid tools (`generate_3d`, `generate_image`,
  `generate_video`, `render_cloud`) unless the user asks: they cost the user money or credits.
- **If not**, call the same tools from the shell:

```bash
cd video-studio
repos/ahujasid/mcp-for-blender/.venv/bin/python blender_mcp_call.py               # list the tools
repos/ahujasid/mcp-for-blender/.venv/bin/python blender_mcp_call.py execute_blender_code '{"code": "import bpy; print(len(bpy.data.objects))"}'
```

When the scene looks right, save it (`bpy.ops.wm.save_as_mainfile(filepath=...)` through
`execute_blender_code`) and render it headless, as in Way 1:
`xvfb-run -a blender -b scene.blend -E BLENDER_EEVEE -o //out/shot_#### -a`.
Stop the Blender you started when you're done.

## Hand-off

The MP4 or PNG frames are a shot for a film: put them in HyperFrames (`/hyperframes`) or Remotion,
or join them with ffmpeg. `/studio` explains how the tools combine.
