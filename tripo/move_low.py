# The object's low with a sculpt's vertex positions (Nomad, 2026-12-08).
#   blender -b --factory-startup --python move_low.py -- <low.fbx> <before.obj> <after.obj> <out.fbx>
# before.obj: that low as it was sent to the sculpting app (zbrush/hd_to_obj.py --uv); after.obj: the same faces in the
# same order with the sculpted positions (app/nomad.py match). Only the vertices move: UVs, shading, sharp edges and the
# material of the low stay, so its maps still fit (an OBJ as the low would come in flat shaded).
# Prints "MOVED <vertices that moved> <largest move, % of the size>" or "MOVE ERROR <why>".
import os
import sys

import bpy
import numpy as np

low_src, before_src, after_src, out = sys.argv[sys.argv.index("--") + 1:][:4]
bpy.ops.wm.read_factory_settings(use_empty=True)


def load(path):
    had = set(bpy.data.objects)
    if path.lower().endswith(".fbx"):
        try:
            bpy.ops.wm.fbx_import(filepath=path)
        except Exception:                               # noqa: BLE001  older Blender
            bpy.ops.import_scene.fbx(filepath=path)
    else:
        bpy.ops.wm.obj_import(filepath=path)
    meshes = [o for o in bpy.data.objects if o not in had and o.type == "MESH"]
    if len(meshes) != 1:
        raise SystemExit("MOVE ERROR %d meshes in %s" % (len(meshes), os.path.basename(path)))
    o = meshes[0]
    o.parent = None
    m = o.matrix_world.copy()
    o.data.transform(m)
    o.matrix_world.identity()
    return o


def verts(o):
    a = np.empty(len(o.data.vertices) * 3, np.float32)
    o.data.vertices.foreach_get("co", a)
    return a.reshape(-1, 3).astype(np.float64)


low, before, after = load(low_src), load(before_src), load(after_src)
lv, bv, av = verts(low), verts(before), verts(after)
size = float(np.linalg.norm(lv.max(0) - lv.min(0))) or 1.0
if not (len(lv) == len(bv) == len(av)):
    raise SystemExit("MOVE ERROR the vertex counts differ (%d, %d, %d)" % (len(lv), len(bv), len(av)))
if np.abs(lv - bv).max() > size * 1e-3:
    raise SystemExit("MOVE ERROR the low is not the one that was sent")
off = av - bv
low.data.vertices.foreach_set("co", (lv + off).astype(np.float32).ravel())
low.data.update()
for o in (before, after):
    bpy.data.objects.remove(o, do_unlink=True)
for o in bpy.data.objects:
    o.select_set(o is low)
bpy.context.view_layer.objects.active = low
bpy.ops.export_scene.fbx(filepath=out, use_selection=True, object_types={"MESH"}, path_mode="STRIP",
                         mesh_smooth_type="FACE", add_leaf_bones=False, bake_space_transform=False)
far = np.linalg.norm(off, axis=1)
print("MOVED %d %.3f" % (int((far > size * 1e-5).sum()), far.max() / size * 100), flush=True)
