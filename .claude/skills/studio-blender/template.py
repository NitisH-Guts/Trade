"""Blender scene template, run headless:

  blender -b --factory-startup --python template.py -- --out out/shot --engine cycles --samples 16 --seconds 3 [--still 1.5] [--res 1920x1080] [--save scene.blend]

Builds the scene in code (bpy.data, no UI), animates it with keyframes, and renders PNG frames
(<out>_0001.png ...) or one still (<out>.png). Edit build() for the user's shot.
"""
import bpy, sys, math, argparse
argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument('--out', default='out/shot'); ap.add_argument('--engine', default='cycles')
ap.add_argument('--samples', type=int, default=16); ap.add_argument('--seconds', type=float, default=3)
ap.add_argument('--fps', type=int, default=30); ap.add_argument('--res', default='1920x1080')
ap.add_argument('--still', type=float, default=None); ap.add_argument('--save', default='')
a = ap.parse_args(argv)

def mat(name, color, emit=0.0, rough=0.5):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')   # by type, never by name
    b.inputs['Base Color'].default_value = (*color, 1); b.inputs['Roughness'].default_value = rough
    if emit:
        b.inputs['Emission Color'].default_value = (*color, 1); b.inputs['Emission Strength'].default_value = emit
    return m

def build(scene):
    import bmesh
    def obj(name, mesh, loc, material):
        o = bpy.data.objects.new(name, mesh); o.location = loc; o.data.materials.append(material)
        scene.collection.objects.link(o); return o
    def cube(name, size, loc, material):
        me = bpy.data.meshes.new(name); bm = bmesh.new(); bmesh.ops.create_cube(bm, size=size); bm.to_mesh(me); bm.free()
        return obj(name, me, loc, material)
    def sphere(name, r, loc, material):
        me = bpy.data.meshes.new(name); bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=r); bm.to_mesh(me); bm.free()
        for p in me.polygons: p.use_smooth = True
        return obj(name, me, loc, material)
    ground = cube('Ground', 1, (0, 0, -0.5), mat('Ground', (0.18, 0.2, 0.26), rough=0.9)); ground.scale = (20, 20, 1)
    ball = sphere('Ball', 0.5, (-3, 0, 0.5), mat('Ball', (0.95, 0.45, 0.15), rough=0.3))
    for i, x in enumerate((-1, 1, 3)): cube(f'Box{i}', 1, (x, 1.5, 0.5), mat(f'Box{i}', (0.35, 0.55, 0.9)))
    # Animation: the ball rolls across and bounces (keyframes, in frames).
    f = lambda s: 1 + round(s * a.fps)
    for t, x, z in [(0, -3, 0.5), (1, 0, 1.6), (2, 3, 0.5), (3, 4, 0.5)]:
        ball.location = (x, 0, z); ball.keyframe_insert('location', frame=f(t))
    ball.rotation_euler = (0, 0, 0); ball.keyframe_insert('rotation_euler', frame=f(0))
    ball.rotation_euler = (0, math.radians(720), 0); ball.keyframe_insert('rotation_euler', frame=f(3))
    sun = bpy.data.lights.new('Sun', 'SUN'); sun.energy = 3; so = bpy.data.objects.new('Sun', sun)
    so.rotation_euler = (math.radians(50), 0, math.radians(30)); scene.collection.objects.link(so)
    cam = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera')); scene.collection.objects.link(cam)
    cam.location = (0, -10, 4); cam.rotation_euler = (math.radians(72), 0, 0); scene.camera = cam
    world = bpy.data.worlds.new('World'); world.use_nodes = True; scene.world = world
    bg = next(n for n in world.node_tree.nodes if n.type == 'BACKGROUND')
    bg.inputs['Color'].default_value = (0.55, 0.65, 0.8, 1); bg.inputs['Strength'].default_value = 0.6

scene = bpy.context.scene
for o in list(bpy.data.objects): bpy.data.objects.remove(o)              # start from an empty scene
build(scene)

engines = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items]
want = {'cycles': 'CYCLES', 'eevee': next((e for e in engines if 'EEVEE' in e), 'CYCLES'), 'workbench': 'BLENDER_WORKBENCH'}[a.engine]
scene.render.engine = want
if want == 'CYCLES':
    scene.cycles.device = 'CPU'; scene.cycles.samples = a.samples; scene.cycles.use_denoising = False   # this Blender build has no denoiser (OpenImageDenoise)
w, h = map(int, a.res.split('x')); scene.render.resolution_x, scene.render.resolution_y = w, h; scene.render.resolution_percentage = 100
scene.render.fps = a.fps; scene.frame_start = 1; scene.frame_end = max(1, round(a.seconds * a.fps))
scene.render.image_settings.file_format = 'PNG'
if a.save: bpy.ops.wm.save_as_mainfile(filepath=bpy.path.abspath(a.save))
if a.still is not None:
    scene.frame_set(1 + round(a.still * a.fps)); scene.render.filepath = a.out + '.png'
    bpy.ops.render.render(write_still=True)
else:
    scene.render.filepath = a.out + '_'; bpy.ops.render.render(animation=True)
print('engine', want, 'done')
