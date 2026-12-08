"""Render with a side camera matched to the reference clip (orthographic, pure side view, transparent background).

  blender --background --factory-startup --python match_cam.py -- in.blend out_dir calib.json [first last]

calib.json (see refmatch.py calib): width, height of the reference, pxm (reference pixels per model metre),
nose_px (pixel column of the nose, model x=+1), ground_py (pixel row of the ground, model z=0), scale (render scale, 0.5).
Without first/last it renders the current (rest) pose to out_dir/0001.png; with them, frames first..last to out_dir/0001.png ..."""
import bpy, sys, math, json
a = sys.argv[sys.argv.index("--") + 1:]
src, out = a[0], a[1]; K = json.load(open(a[2])); pxm, nose_px, ground_py = float(K["pxm"]), float(K["nose_px"]), float(K["ground_py"])
RW, RH, SC = int(K.get("width", 2560)), int(K.get("height", 1440)), float(K.get("scale", 0.5))
bpy.ops.wm.open_mainfile(filepath=src)
lion = bpy.data.objects["Lion"]; rig = bpy.data.objects.get("LionRig"); scn = bpy.context.scene
for o in list(bpy.data.objects):
    if o not in (rig, lion): bpy.data.objects.remove(o)
mat = bpy.data.materials.new("m"); mat.diffuse_color = (0.15, 0.45, 1.0, 1); lion.data.materials.clear(); lion.data.materials.append(mat)
scn.render.engine = "BLENDER_WORKBENCH"; sh = scn.display.shading
sh.light = "STUDIO"; sh.color_type = "MATERIAL"; sh.show_shadows = False; sh.show_cavity = True
scn.render.film_transparent = True
scn.render.image_settings.file_format = "PNG"; scn.render.image_settings.color_mode = "RGBA"
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); scn.collection.objects.link(cam); scn.camera = cam
cam.data.type = "ORTHO"; cam.data.ortho_scale = RW / pxm
cam.location = (1.0 - (RW / 2 - nose_px) / pxm, 6, (ground_py - RH / 2) / pxm); cam.rotation_euler = (math.radians(90), 0, math.radians(180))
scn.render.resolution_x, scn.render.resolution_y = int(RW * SC), int(RH * SC)
if len(a) > 4:
    scn.frame_start, scn.frame_end = int(a[3]), int(a[4]); scn.render.filepath = out + "/"; bpy.ops.render.render(animation=True)
else:
    scn.render.filepath = out + "/0001.png"; bpy.ops.render.render(write_still=True)
print("MATCHCAM DONE")
