# Silhouette + wireframe shots of a Tripo low-poly for the pick step (asset chat, 2026-12-04).
# blender --background --factory-startup --python shots_lowpoly.py -- <model.glb|fbx> <out_prefix>
import sys, math
import bpy, bmesh
from mathutils import Vector
src, prefix = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
if src.lower().endswith(".fbx"):
    bpy.ops.import_scene.fbx(filepath=src)
else:
    bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
tris = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in meshes)
pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
c = (lo + hi) / 2; size = hi - lo
print("STATS objects", len(meshes), "tris", tris, "size", tuple(round(v, 4) for v in size))
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"
sc.render.resolution_x = sc.render.resolution_y = 1024
sc.render.film_transparent = False
sh = sc.display.shading
sh.light = "STUDIO"; sh.color_type = "SINGLE"; sh.single_color = (0.75, 0.75, 0.75)
sh.show_cavity = True; sh.cavity_type = "BOTH"
sc.world = bpy.data.worlds.new("w"); sc.world.color = (1, 1, 1)
r = max(size) * 0.62
views = {"front": (Vector((0, -1, 0)), (math.radians(90), 0, 0)),
         "side": (Vector((1, 0, 0)), (math.radians(90), 0, math.radians(90))),
         "top": (Vector((0, 0, 1)), (0, 0, 0))}
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = "ORTHO"; cam.data.ortho_scale = r * 2
for wire in (False, True):
    sh.show_xray = False
    sc.display.shading.type = "SOLID"
    for o in meshes:
        o.show_wire = wire; o.show_all_edges = wire
    for n, (d, rot) in views.items():
        cam.location = c + d * max(size) * 3; cam.rotation_euler = rot
        if wire:
            # wireframe via Freestyle-free trick: workbench overlay is not rendered, so use a wireframe modifier copy
            pass
        sc.render.filepath = "%s_%s%s.png" % (prefix, n, "_wire" if wire else "")
        if not wire:
            bpy.ops.render.render(write_still=True)
    if not wire:
        # wireframe pass: add Wireframe modifiers, dark colour
        for o in meshes:
            m = o.modifiers.new("wf", "WIREFRAME"); m.thickness = max(size) * 0.0015; m.use_replace = False
        sh.single_color = (0.75, 0.75, 0.75); sh.color_type = "OBJECT"
        for o in meshes: o.color = (0.08, 0.08, 0.08, 1)
        mat = None
        for n, (d, rot) in views.items():
            cam.location = c + d * max(size) * 3; cam.rotation_euler = rot
            sc.render.filepath = "%s_%s_wire.png" % (prefix, n)
            bpy.ops.render.render(write_still=True)
        break
print("SHOTS", prefix)
