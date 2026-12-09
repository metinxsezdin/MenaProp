"""Four orthographic views of a rigged quadruped in its rest pose, for the groom references and for measuring.

  blender --background --factory-startup --python fur_sheet.py -- rig.blend out_dir [--size 1024] [--mesh Lion]

Writes out_dir/furry_sheet.png: a 2 by 2 grid of square panels with thin white lines, top-left FRONT (the animal looks
at the camera), top-right LEFT (its left side, nose to the left), bottom-left BACK, bottom-right RIGHT (nose to the
right); light grey backdrop, no shadows, the animal at one scale and one ground line in every panel. That is the layout
Tripo's multiview_to_model takes (front / left / back / right), so a furless version of it can become a new model.
Also out_dir/furry_<view>.png per panel and out_dir/sheet.json (camera centre and ortho scale, panel size) so that
shrink.py can project the mesh onto the same pixels. The colours are the mesh's own texture when it has one, else
grey clay."""
import bpy, sys, os, json, math
import numpy as np
from mathutils import Vector

a = sys.argv[sys.argv.index("--") + 1:]
RIG, OUT = a[:2]; S = int(a[a.index("--size") + 1]) if "--size" in a else 1024
MESH = a[a.index("--mesh") + 1] if "--mesh" in a else "Lion"
os.makedirs(OUT, exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=RIG)
ob = bpy.data.objects[MESH]; rig = bpy.data.objects.get("LionRig")
for o in list(bpy.data.objects):
    if o not in (ob, rig): o.hide_render = True
if rig:
    if rig.animation_data: rig.animation_data.action = None
    for p in rig.pose.bones: p.location = (0, 0, 0); p.rotation_quaternion = (1, 0, 0, 0); p.rotation_euler = (0, 0, 0)
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get(); em = ob.evaluated_get(dg).to_mesh()
P = np.array([ob.matrix_world @ v.co for v in em.vertices]); ob.evaluated_get(dg).to_mesh_clear()
lo, hi = P.min(0), P.max(0); ctr = (lo + hi) / 2; scale = float(max(hi - lo)) * 1.18
ground = float(lo[2])
s = bpy.context.scene; s.render.engine = "BLENDER_WORKBENCH"; sh = s.display.shading; sh.light = "STUDIO"
textured = any(n.type == "TEX_IMAGE" and n.image for m in ob.data.materials if m and m.use_nodes for n in m.node_tree.nodes)
sh.color_type = "TEXTURE" if textured else "SINGLE"; sh.single_color = (.62, .62, .62)
sh.show_cavity = True; sh.cavity_type = "BOTH"; sh.background_type = "VIEWPORT"; sh.background_color = (.86, .86, .86)
s.render.resolution_x = s.render.resolution_y = S; s.render.image_settings.file_format = "PNG"; s.render.image_settings.color_mode = "RGB"
s.view_settings.view_transform = "Standard"
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c")); s.collection.objects.link(cam); s.camera = cam
cam.data.type = "ORTHO"; cam.data.ortho_scale = scale; cam.data.clip_end = 100
# the ground sits low in every panel: the camera looks at a point a little above the ground, not at the centre
look = Vector((ctr[0], ctr[1], ground + .40 * scale))
VIEWS = {"front": (1, 0, 0), "left": (0, 1, 0), "back": (-1, 0, 0), "right": (0, -1, 0)}
tiles = {}
for n, d in VIEWS.items():
    dv = Vector(d); tgt = look.copy()
    if n in ("front", "back"): tgt.y = ctr[1]
    else: tgt.x = ctr[0]
    cam.location = tgt + dv * 10 * scale; cam.rotation_euler = (-dv).to_track_quat("-Z", "Y").to_euler()
    f = os.path.join(OUT, "furry_%s.png" % n); s.render.filepath = f; bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(f); px = np.empty(S * S * 4, np.float32); im.pixels.foreach_get(px); tiles[n] = px.reshape(S, S, 4); bpy.data.images.remove(im)
sheet = np.ones((2 * S, 2 * S, 4), np.float32)            # Blender's pixel rows start at the bottom
sheet[S:, :S] = tiles["front"]; sheet[S:, S:] = tiles["left"]; sheet[:S, :S] = tiles["back"]; sheet[:S, S:] = tiles["right"]
sheet[:, S - 2:S + 2] = 1; sheet[S - 2:S + 2, :] = 1
img = bpy.data.images.new("sheet", 2 * S, 2 * S); img.pixels.foreach_set(sheet.ravel()); img.filepath_raw = os.path.join(OUT, "furry_sheet.png")
img.file_format = "PNG"; img.save()
json.dump({"size": S, "scale": scale, "look": list(look), "centre": [float(x) for x in ctr], "views": VIEWS,
           "layout": {"front": [0, 0], "left": [0, 1], "back": [1, 0], "right": [1, 1]}, "textured": textured,
           "bbox": [[float(x) for x in lo], [float(x) for x in hi]]}, open(os.path.join(OUT, "sheet.json"), "w"), indent=1)
print("FURSHEET", os.path.join(OUT, "furry_sheet.png"), "panel", S, "scale", round(scale, 3), "textured", textured)
