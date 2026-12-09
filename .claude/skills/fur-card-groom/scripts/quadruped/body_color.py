"""The body's colour from a textured copy of it (Tripo texture_model on the imported body), for the fur's colours.

  blender --background --factory-startup --python body_color.py -- export rig.blend body.glb
  blender --background --factory-startup --python body_color.py -- apply rig.blend textured.glb out_dir [--save]

export: the rig's mesh "Lion" in its rest pose, alone, as a GLB (Y up as glTF wants; Tripo imports it with
        skip_normalization, so it comes back where it was).
apply:  every vertex of "Lion" takes the texture colour of the closest point on the textured copy (its own UVs, whatever
        Tripo made of them), written as the colour attribute "albedo" (sRGB, unlit as the texture was asked). The copy is
        fitted onto the body first if Tripo moved or scaled it (bounding boxes). groom.py takes the cards' colours from
        "albedo" when it exists. Writes out_dir/body_colour.png (four views) and body_colour.json (fit, distances).
        --save writes the attribute into rig.blend."""
import bpy, sys, os, json
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

a = sys.argv[sys.argv.index("--") + 1:]
MODE = a[0]
bpy.ops.wm.open_mainfile(filepath=a[1])
ob = bpy.data.objects["Lion"]; rig = bpy.data.objects.get("LionRig")
if rig and rig.animation_data: rig.animation_data.action = None
if rig:
    for p in rig.pose.bones: p.location = (0, 0, 0); p.rotation_quaternion = (1, 0, 0, 0); p.rotation_euler = (0, 0, 0)
bpy.context.view_layer.update()
if MODE == "export":
    bpy.ops.object.select_all(action="DESELECT"); ob.select_set(True); bpy.context.view_layer.objects.active = ob
    keep = [m.show_viewport for m in ob.modifiers]
    for m in ob.modifiers: m.show_viewport = False                   # the rest pose, without the armature
    bpy.ops.export_scene.gltf(filepath=a[2], use_selection=True, export_format="GLB", export_apply=True, export_materials="NONE",
                              export_vertex_color="NONE", export_skins=False, export_animations=False)
    print("BODYCOLOR DONE exported", a[2], len(ob.data.vertices), "vertices"); sys.exit(0)

TEX, OUT = a[2], a[3]; SAVE = "--save" in a; os.makedirs(OUT, exist_ok=True)
M = np.array(ob.matrix_world); v = np.empty(len(ob.data.vertices) * 3); ob.data.vertices.foreach_get("co", v); v = v.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
before = set(bpy.data.objects)
bpy.ops.import_scene.gltf(filepath=TEX)
new = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
if not new: raise SystemExit("BODYCOLOR the textured file has no mesh")
tm = new[0]
if len(new) > 1:
    bpy.ops.object.select_all(action="DESELECT")
    for o in new: o.select_set(True)
    bpy.context.view_layer.objects.active = tm; bpy.ops.object.join()
dg = bpy.context.evaluated_depsgraph_get(); te = tm.evaluated_get(dg).to_mesh(); te.calc_loop_triangles()
TW = np.array(tm.matrix_world)
tv = np.array([v_.co[:] for v_ in te.vertices]) @ TW[:3, :3].T + TW[:3, 3]
# fit the copy onto the body by bounding boxes (only if it moved or was scaled)
lo, hi, tlo, thi = v.min(0), v.max(0), tv.min(0), tv.max(0)
sc = float(np.median((hi - lo) / np.maximum(thi - tlo, 1e-9))); off = (lo + hi) / 2 - ((tlo + thi) / 2) * sc
fit = abs(sc - 1) > .01 or np.abs(off).max() > .01 * float((hi - lo).max())
if fit: tv = tv * sc + off
tris = np.array([t.vertices[:] for t in te.loop_triangles]); tl = np.array([t.loops[:] for t in te.loop_triangles])
uvl = te.uv_layers.active
if not uvl: raise SystemExit("BODYCOLOR the textured file has no UVs")
UV = np.empty(len(te.loops) * 2); uvl.data.foreach_get("uv", UV); UV = UV.reshape(-1, 2)
img = None
for m in tm.data.materials:
    if m and m.use_nodes:
        for n in m.node_tree.nodes:
            if n.type == "BSDF_PRINCIPLED":
                link = n.inputs["Base Color"].links
                if link and link[0].from_node.type == "TEX_IMAGE": img = link[0].from_node.image
        if not img: img = next((n.image for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
if not img: raise SystemExit("BODYCOLOR the textured file has no colour texture")
iw, ih = img.size; px = np.empty(iw * ih * 4, np.float32); img.pixels.foreach_get(px); px = px.reshape(ih, iw, 4)
bvh = BVHTree.FromPolygons(tv.tolist(), tris.tolist())
col = np.zeros((len(v), 4), np.float32); dist = np.zeros(len(v))
for i, p in enumerate(v):
    h = bvh.find_nearest(Vector(p))
    if h[0] is None: continue
    t = h[2]; A, B, C = tv[tris[t]]; q = np.array(h[0]); dist[i] = h[3]
    v0, v1, v2 = B - A, C - A, q - A; d00, d01, d11, d20, d21 = v0 @ v0, v0 @ v1, v1 @ v1, v2 @ v0, v2 @ v1
    den = max(d00 * d11 - d01 * d01, 1e-12); bb = (d11 * d20 - d01 * d21) / den; cc = (d00 * d21 - d01 * d20) / den; aa = 1 - bb - cc
    uv = UV[tl[t]].T @ np.array([aa, bb, cc]); x = int((uv[0] % 1) * (iw - 1)); y = int((uv[1] % 1) * (ih - 1))
    col[i] = px[y, x]
col[:, 3] = 1
me = ob.data
if "albedo" in me.color_attributes: me.color_attributes.remove(me.color_attributes["albedo"])
at = me.color_attributes.new("albedo", "FLOAT_COLOR", "POINT"); at.data.foreach_set("color", col.ravel())   # sRGB values as the texture holds them
bpy.data.objects.remove(tm)
size = float((hi - lo).max())
rep = {"vertices": len(v), "fitted": bool(fit), "scale": round(sc, 4), "distance_mean_pct": round(float(dist.mean() / size * 100), 3),
       "distance_p95_pct": round(float(np.percentile(dist, 95) / size * 100), 3), "texture": [iw, ih], "mean_colour": [round(float(x), 3) for x in col[:, :3].mean(0)]}
# check picture: the body in its new colours, four views
s = bpy.context.scene; s.render.engine = "BLENDER_WORKBENCH"; sh = s.display.shading; sh.light = "FLAT"; sh.color_type = "VERTEX"
me.color_attributes.active_color = at; sh.background_type = "VIEWPORT"; sh.background_color = (.86, .86, .86)
s.render.resolution_x = s.render.resolution_y = 700; s.render.image_settings.file_format = "PNG"; s.view_settings.view_transform = "Standard"
HID = {o.name: o.hide_render for o in bpy.data.objects}
for o in bpy.data.objects:
    if o is not ob and o is not rig: o.hide_render = True
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c")); s.collection.objects.link(cam); s.camera = cam; cam.data.type = "ORTHO"; cam.data.ortho_scale = size * 1.15
ctr = Vector((lo + hi) / 2); tiles = []
for d in ((0, -1, 0), (1, 0, 0), (0, 1, 0), (-1, .3, .6)):
    dv = Vector(d).normalized(); cam.location = ctr + dv * size * 4; cam.rotation_euler = (-dv).to_track_quat("-Z", "Y").to_euler()
    f = os.path.join(OUT, "_bc.png"); s.render.filepath = f; bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(f); x = np.empty(700 * 700 * 4, np.float32); im.pixels.foreach_get(x); tiles.append(x.reshape(700, 700, 4)); bpy.data.images.remove(im)
sheet = np.ones((1400, 1400, 4), np.float32); sheet[700:, :700] = tiles[0]; sheet[700:, 700:] = tiles[1]; sheet[:700, :700] = tiles[2]; sheet[:700, 700:] = tiles[3]
im = bpy.data.images.new("bc", 1400, 1400); im.pixels.foreach_set(sheet.ravel()); im.filepath_raw = os.path.join(OUT, "body_colour.png"); im.file_format = "PNG"; im.save()
bpy.data.objects.remove(cam)
for o in bpy.data.objects: o.hide_render = HID.get(o.name, o.hide_render)
json.dump(rep, open(os.path.join(OUT, "body_colour.json"), "w"), indent=1)
if SAVE: bpy.ops.wm.save_as_mainfile(filepath=a[1])
print("BODYCOLOR DONE", json.dumps(rep))
