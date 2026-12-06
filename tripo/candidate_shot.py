# One picture per Tripo candidate for nc's pick step (asset chat, 2026-12-05).
# blender -b --factory-startup --python candidate_shot.py -- <model.glb|fbx> <out.png> [texture]
# 'texture': the solid half shows the model's own base colour texture (textured models after the pick).
# Orthographic, looking at the parts sheet's flat side (its thinnest axis), solid on the left, wireframe on the right.
# Prints "TRIS <n>" so the caller can write the count into the job.
import sys, math
import bpy
from mathutils import Vector
argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[:2]
use_tex = len(argv) > 2 and argv[2] == 'texture'
bpy.ops.wm.read_factory_settings(use_empty=True)
(bpy.ops.import_scene.fbx if src.lower().endswith(".fbx") else bpy.ops.import_scene.gltf)(filepath=src)
sc = bpy.context.scene
meshes = [o for o in sc.objects if o.type == "MESH"]
tris = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in meshes)
pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
lo = Vector([min(p[i] for p in pts) for i in range(3)]); hi = Vector([max(p[i] for p in pts) for i in range(3)])
c = (lo + hi) / 2; size = hi - lo
sc.render.engine = "BLENDER_WORKBENCH"
sc.render.resolution_x = sc.render.resolution_y = 900
sh = sc.display.shading
sh.light = "STUDIO"; sh.color_type = "TEXTURE" if use_tex else "SINGLE"; sh.single_color = (0.75, 0.75, 0.75)
sh.show_cavity = True; sh.cavity_type = "BOTH"
sc.world = bpy.data.worlds.new("w"); sc.world.color = (1, 1, 1)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = "ORTHO"; cam.data.ortho_scale = max(size) * 1.08
ax = min(range(3), key=lambda i: size[i])                 # the flat sheet faces its thinnest axis
d = Vector((0, 0, 0)); d[ax] = -1.0 if ax == 1 else 1.0
cam.location = c + d * max(size) * 3
if ax == 2:
    cam.rotation_euler = (0, 0, 0)                          # looking straight down, +Y up
else:
    cam.rotation_euler = (c - cam.location).to_track_quat("-Z", "Y").to_euler()   # world Z stays up
cam.data.clip_end = max(size) * 10
base = out[:-4] if out.lower().endswith(".png") else out
sc.render.filepath = base + "_solid.png"; bpy.ops.render.render(write_still=True)
grey = bpy.data.materials.new("grey"); grey.diffuse_color = (0.75, 0.75, 0.75, 1)
dark = bpy.data.materials.new("wire"); dark.diffuse_color = (0.05, 0.05, 0.05, 1)
for o in meshes:
    o.data.materials.clear(); o.data.materials.append(grey); o.data.materials.append(dark)
    for poly in o.data.polygons: poly.material_index = 0
    m = o.modifiers.new("wf", "WIREFRAME"); m.thickness = max(size) * 0.0010; m.use_replace = False; m.material_offset = 1
sh.color_type = "MATERIAL"
sc.render.filepath = base + "_wire.png"; bpy.ops.render.render(write_still=True)
print("TRIS", tris)
