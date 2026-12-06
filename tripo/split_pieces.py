# A model's separate pieces, to bring one (or a few) into MenaProp (2026-12-06): a Prism asset that holds several
# things side by side (barks of a tree, a kit of rocks) is split, and each piece gets a picture and its own GLB.
#   blender -b --factory-startup --python split_pieces.py -- <model.fbx|glb|gltf|obj> <out_dir> [--max 24]
# Pieces: the mesh's loose parts, grouped when their boxes touch or overlap (a bark made of several shells stays one
# piece; things that stand apart are separate). Too many pieces: the gap that joins them grows until at most --max.
# Writes <out_dir>/piece_NN.glb, piece_NN.jpg (a 3/4 picture, solid grey with the model's own colours where it has them)
# and whole.jpg. Prints "PIECE <n> <tris> <x> <y> <z>" per piece and "PIECES <count>", or "SPLITFAIL <reason>".
import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[0], argv[1]
MAX = int(argv[argv.index("--max") + 1]) if "--max" in argv else 24
os.makedirs(out, exist_ok=True)


def fail(why):
    print("SPLITFAIL", why, flush=True)
    sys.exit(0)


bpy.ops.wm.read_factory_settings(use_empty=True)
ext = os.path.splitext(src)[1].lower()
try:
    if ext == ".fbx":
        try:
            bpy.ops.wm.fbx_import(filepath=src)            # Blender 4.5+ built-in importer
        except Exception:  # noqa: BLE001
            bpy.ops.import_scene.fbx(filepath=src)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=src)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=src)
    else:
        fail("unknown model type %s" % ext)
except Exception as e:  # noqa: BLE001
    fail("Blender could not open the model: %s" % e)

meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if not meshes:
    fail("there is no mesh in the file")
for o in bpy.context.scene.objects:
    o.select_set(o in meshes)
bpy.context.view_layer.objects.active = meshes[0]
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
if len(meshes) > 1:
    bpy.ops.object.join()
whole = bpy.context.view_layer.objects.active
for o in [o for o in bpy.context.scene.objects if o.type != "MESH"]:
    bpy.data.objects.remove(o, do_unlink=True)

# loose parts
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.separate(type="LOOSE")
bpy.ops.object.mode_set(mode="OBJECT")
parts = [o for o in bpy.context.scene.objects if o.type == "MESH"]


def box(o):
    pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
    return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


boxes = [box(o) for o in parts]
lo = [min(b[0][i] for b in boxes) for i in range(3)]
hi = [max(b[1][i] for b in boxes) for i in range(3)]
diag = math.dist(lo, hi) or 1.0


def groups(gap):
    """Union-find over the parts whose boxes, grown by gap, touch."""
    up = list(range(len(parts)))

    def top(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    order = sorted(range(len(parts)), key=lambda i: boxes[i][0][0])
    for a_i, a in enumerate(order):
        (alo, ahi) = boxes[a]
        for b in order[a_i + 1:]:
            (blo, bhi) = boxes[b]
            if blo[0] > ahi[0] + gap:
                break
            if all(blo[k] <= ahi[k] + gap and alo[k] <= bhi[k] + gap for k in range(3)):
                up[top(a)] = top(b)
    g = {}
    for i in range(len(parts)):
        g.setdefault(top(i), []).append(i)
    return list(g.values())


gap = diag * 0.004
gs = groups(gap)
while len(gs) > MAX and gap < diag:
    gap *= 2
    gs = groups(gap)

pieces = []
for g in gs:
    objs = [parts[i] for i in g]
    for o in bpy.context.scene.objects:
        o.select_set(o in objs)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1:
        bpy.ops.object.join()
    pieces.append(bpy.context.view_layer.objects.active)


def tris(o):
    return sum(len(p.vertices) - 2 for p in o.data.polygons)


def centre(o):
    b = box(o)
    return [(b[0][i] + b[1][i]) / 2 for i in range(3)]


# left to right, then front to back (the order they stand in)
pieces.sort(key=lambda o: (round(centre(o)[0] / (diag * 0.05)), centre(o)[1]))

sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"
sc.render.resolution_x = sc.render.resolution_y = 360
sc.render.image_settings.file_format = "JPEG"
sh = sc.display.shading
has_tex = any(im.size[0] > 0 for im in bpy.data.images if im.type == "IMAGE")   # else Blender draws a missing one purple
sh.light = "STUDIO"; sh.color_type = "TEXTURE" if has_tex else "SINGLE"; sh.single_color = (0.72, 0.72, 0.72)
sh.show_cavity = True; sh.cavity_type = "BOTH"
sc.world = bpy.data.worlds.new("w"); sc.world.color = (0.96, 0.95, 0.94)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = "ORTHO"


def shoot(objs, path, res=360):
    for o in pieces:
        o.hide_render = o not in objs
    bs = [box(o) for o in objs]
    l = Vector([min(b[0][i] for b in bs) for i in range(3)]); h = Vector([max(b[1][i] for b in bs) for i in range(3)])
    c, size = (l + h) / 2, max(h - l) or 1.0
    d = Vector((0.6, -1.0, 0.55)).normalized()
    cam.location = c + d * size * 4
    cam.rotation_euler = (c - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.ortho_scale = size * 1.35
    sc.render.resolution_x = sc.render.resolution_y = res
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)


shoot(pieces, os.path.join(out, "whole.jpg"), 640)
for n, o in enumerate(pieces, 1):
    shoot([o], os.path.join(out, "piece_%02d.jpg" % n))
    for x in bpy.context.scene.objects:
        x.select_set(x is o)
    bpy.context.view_layer.objects.active = o
    bpy.ops.export_scene.gltf(filepath=os.path.join(out, "piece_%02d.glb" % n), export_format="GLB", use_selection=True)
    b = box(o)
    print("PIECE %d %d %.4f %.4f %.4f" % (n, tris(o), *(b[1][i] - b[0][i] for i in range(3))), flush=True)
print("PIECES %d" % len(pieces), flush=True)
