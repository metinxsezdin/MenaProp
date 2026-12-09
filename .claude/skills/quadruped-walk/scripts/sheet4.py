"""Four-view start picture for a generated reference clip, rendered from the animal's own model (no credits).

  blender --background --factory-startup rig.blend --python sheet4.py -- out.png [--size 1280x720]

A 2 by 2 grid with thin white lines: side view (animal facing right), front, top (head to the left), three-quarter
from above. Grey clay, light grey backdrop, rest pose. The animal is small and low in each panel, so a jump or a rear
stays inside it. Give it to h3_local.py as the reference / first and last frame; prompts then name the panels in
this order. Mesh `Lion`, armature `LionRig`, facing +X, Z up (as build_rig.py makes them)."""
import bpy, sys, math
import numpy as np
from mathutils import Vector

a = sys.argv[sys.argv.index("--") + 1:]
out = a[0]; W, H = (int(x) for x in (a[a.index("--size") + 1] if "--size" in a else "1280x720").split("x"))
s = bpy.context.scene; L = bpy.data.objects["Lion"]; rig = bpy.data.objects.get("LionRig")
for o in list(bpy.data.objects):
    if o not in (L, rig): bpy.data.objects.remove(o)
if rig:
    if rig.animation_data: rig.animation_data.action = None
    for p in rig.pose.bones: p.location = (0, 0, 0); p.rotation_quaternion = (1, 0, 0, 0); p.rotation_euler = (0, 0, 0)
k = bpy.data.materials.new("clay"); k.diffuse_color = (.62, .62, .62, 1); L.data.materials.clear(); L.data.materials.append(k)
s.render.engine = "BLENDER_WORKBENCH"; sh = s.display.shading; sh.light = "STUDIO"; sh.color_type = "MATERIAL"
sh.show_cavity = True; sh.cavity_type = "BOTH"; sh.background_type = "VIEWPORT"; sh.background_color = (.86, .86, .86)
pw, ph = W // 2, H // 2; s.render.resolution_x, s.render.resolution_y = pw, ph; s.render.image_settings.file_format = "PNG"
bpy.context.view_layer.update()
pts = [L.matrix_world @ Vector(c) for c in L.bound_box]
lo = Vector([min(p[i] for p in pts) for i in range(3)]); hi = Vector([max(p[i] for p in pts) for i in range(3)])
size = max(hi.x - lo.x, hi.z - lo.z); scale = 2.8 * size; cx = 0.5 * (lo.x + hi.x)
mid = Vector((cx, 0, lo.z + 0.38 * scale * ph / pw))          # ground about an eighth above the panel's bottom edge
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c")); s.collection.objects.link(cam); s.camera = cam
cam.data.type = "ORTHO"; cam.data.ortho_scale = scale; tiles = []
for n, d in (("side", (0, -1, 0)), ("front", (1, 0, 0)), ("top", (0, 0, 1)), ("q", (.75, -.7, .45))):
    d = Vector(d).normalized(); m = Vector((cx, 0, 0.5 * (lo.z + hi.z))) if n == "top" else mid
    cam.location = m + d * 10 * size
    cam.rotation_euler = (0, 0, math.pi) if n == "top" else (-d).to_track_quat("-Z", "Y").to_euler()
    s.render.filepath = out + "_" + n + ".png"; bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(s.render.filepath); px = np.array(img.pixels[:]).reshape(ph, pw, 4); tiles.append(px)
sheet = np.ones((H, W, 4)); sheet[ph:, :pw] = tiles[0]; sheet[ph:, pw:] = tiles[1]; sheet[:ph, :pw] = tiles[2]; sheet[:ph, pw:] = tiles[3]
sheet[:, pw - 2:pw + 2] = 1; sheet[ph - 2:ph + 2, :] = 1                     # Blender's pixels start at the bottom row
res = bpy.data.images.new("sheet", W, H); res.pixels = sheet.ravel().tolist(); res.filepath_raw = out; res.file_format = "PNG"; res.save()
print("SHEET", out, W, "x", H, "animal", round(size, 2), "m, panel width", round(scale, 2), "m")
