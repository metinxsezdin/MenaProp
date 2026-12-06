# Look at a model before rigging it (2026-12-06).
#   blender -b --factory-startup --python rig_inspect.py -- <model.fbx|glb> <out_dir>
# Writes <out_dir>/inspect.json: the bounding box (Blender world space, Z up, metres) and every connected
# part ("island") with its number, colour, triangle count, bounding box and centre; and inspect_<view>.jpg (front,
# back, right, left, top, persp) with the 16 biggest islands in their colours (the rest grey).
# The island numbers are what rig_build.py's "islands" regions use.
import json
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rig_common as rc  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:]
src, out = os.path.abspath(argv[0]), os.path.abspath(argv[1])      # Blender resolves a bare "rig" against the drive root
os.makedirs(out, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
obj = rc.load(src)
parts = rc.islands(obj)
lo, hi = rc.bounds(obj)
obj.data.materials.clear()
for n in range(min(len(parts), len(rc.PALETTE))):
    obj.data.materials.append(rc.flat_material("isl_%d" % n, rc.PALETTE[n][1]))
grey_slot = len(obj.data.materials)
obj.data.materials.append(rc.flat_material("isl_rest", rc.GREY))
polys = obj.data.polygons
for p in parts:
    slot = p["id"] if p["id"] < grey_slot else grey_slot
    for f in p["faces"]:
        polys[f].material_index = slot
sc, cam = rc.scene_setup()
pics = {}
for view in rc.VIEWS:
    rc.aim(cam, lo, hi, view)
    sc.render.filepath = os.path.join(out, "inspect_%s.jpg" % view)
    bpy.ops.render.render(write_still=True)
    pics[view] = "inspect_%s.jpg" % view
total = sum(p["tris"] for p in parts)
report = {
    "model": os.path.basename(src), "space": "Blender world space, Z up, metres. Which side is the front differs per model: look at the pictures (front = seen from -Y, right = seen from +X, top = seen from +Z)",
    "min": rc.r3(lo), "max": rc.r3(hi), "size": rc.r3(hi - lo), "tris": total, "vertices": len(obj.data.vertices),
    "island_count": len(parts),
    "islands": [{"id": p["id"], "colour": rc.PALETTE[p["id"]][0] if p["id"] < len(rc.PALETTE) else "grey",
                 "tris": p["tris"], "share_pct": round(100.0 * p["tris"] / max(total, 1), 1),
                 "min": rc.r3(p["min"]), "max": rc.r3(p["max"]), "centre": rc.r3(p["centre"])} for p in parts[:60]],
    "pictures": pics,
}
with open(os.path.join(out, "inspect.json"), "w", encoding="utf-8") as f:
    json.dump(report, f, indent=1)
print("RIG INSPECT islands %d tris %d size %s" % (len(parts), total, rc.r3(hi - lo)), flush=True)
