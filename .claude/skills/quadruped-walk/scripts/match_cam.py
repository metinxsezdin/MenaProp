"""Render with a side camera matched to the reference clip (orthographic, pure side view, transparent background).

  blender --background --factory-startup --python match_cam.py -- in.blend out_dir calib.json [first last]

calib.json (see refmatch.py calib): width, height of the reference, pxm (reference pixels per model metre),
nose_px (pixel column of the nose, model x=+1), ground_py (pixel row of the ground, model z=0), scale (render scale, 0.5).
Without first/last it renders the current (rest) pose to out_dir/0001.png; with them, frames first..last to out_dir/0001.png ...

--parts: every body part in its own flat colour instead of one blue (head + neck yellow, trunk blue, tail purple, near
front leg orange, far front leg pink, near hind leg green, far hind leg light green), taken from the bone each vertex
follows. refmatch.py parts compares these with the reference part by part.

A calibration made by view_calib.py for another panel of a multi-view clip (front, three-quarter) has "az", "el", "ox",
"oy" instead: the camera is put there (still orthographic)."""
import bpy, sys, math, json
from mathutils import Vector, Matrix
a = sys.argv[sys.argv.index("--") + 1:]; PARTS = "--parts" in a; a = [x for x in a if x != "--parts"]
PART_COL = {"head": (1.0, 0.82, 0.0), "trunk": (0.35, 0.47, 0.78), "tail": (0.67, 0.31, 0.78), "arm_left": (0.90, 0.35, 0.16), "arm_right": (1.0, 0.63, 0.67),
            "leg_left": (0.16, 0.63, 0.27), "leg_right": (0.59, 0.86, 0.59)}
def part_of(bone):
    if bone == "head" or bone.startswith("neck"): return "head"
    if bone.startswith("tail"): return "tail"
    for p in ("arm_left", "arm_right", "leg_left", "leg_right"):
        if bone.startswith(p) and not bone.endswith("shoulder"): return p
    return "trunk"
src, out = a[0], a[1]; K = json.load(open(a[2])); pxm, nose_px, ground_py = float(K["pxm"]), float(K.get("nose_px", 0)), float(K.get("ground_py", 0))
RW, RH, SC = int(K.get("width", 2560)), int(K.get("height", 1440)), float(K.get("scale", 0.5))
bpy.ops.wm.open_mainfile(filepath=src)
lion = bpy.data.objects["Lion"]; rig = bpy.data.objects.get("LionRig"); scn = bpy.context.scene
for o in list(bpy.data.objects):
    if o not in (rig, lion): bpy.data.objects.remove(o)
mat = bpy.data.materials.new("m"); mat.diffuse_color = (0.15, 0.45, 1.0, 1); lion.data.materials.clear(); lion.data.materials.append(mat)
scn.render.engine = "BLENDER_WORKBENCH"; sh = scn.display.shading
sh.light = "STUDIO"; sh.color_type = "MATERIAL"; sh.show_shadows = False; sh.show_cavity = True
if PARTS:
    names = {g.index: g.name for g in lion.vertex_groups}; ca = lion.data.color_attributes.new("parts", "FLOAT_COLOR", "POINT")
    for v in lion.data.vertices:
        g = max(v.groups, key=lambda x: x.weight) if v.groups else None
        ca.data[v.index].color = PART_COL[part_of(names[g.group]) if g else "trunk"] + (1.0,)
    lion.data.color_attributes.active_color = ca
    sh.light = "FLAT"; sh.color_type = "VERTEX"; sh.show_cavity = False; scn.view_settings.view_transform = "Standard"
scn.render.film_transparent = True
scn.render.image_settings.file_format = "PNG"; scn.render.image_settings.color_mode = "RGBA"
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); scn.collection.objects.link(cam); scn.camera = cam
cam.data.type = "ORTHO"; cam.data.ortho_scale = RW / pxm
if "az" in K or "ox" in K:
    az, el = math.radians(K.get("az", 0.0)), math.radians(K.get("el", 0.0))
    d = Vector((math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), math.sin(el))); u = (Vector((0, 0, 1)) - d * d.z).normalized(); r = (-d).cross(u)
    ox = K["ox"] if "ox" in K else nose_px + pxm; oy = K["oy"] if "oy" in K else ground_py
    c = r * ((RW / 2 - ox) / pxm) + u * ((oy - RH / 2) / pxm)                 # the world point in the middle of the picture
    cam.matrix_world = Matrix.Translation(c + d * 10) @ Matrix((r, u, d)).transposed().to_4x4()
else:
    cam.location = (1.0 - (RW / 2 - nose_px) / pxm, 6, (ground_py - RH / 2) / pxm); cam.rotation_euler = (math.radians(90), 0, math.radians(180))
scn.render.resolution_x, scn.render.resolution_y = int(RW * SC), int(RH * SC)
if len(a) > 4:
    scn.frame_start, scn.frame_end = int(a[3]), int(a[4]); scn.render.filepath = out + "/"; bpy.ops.render.render(animation=True)
else:
    scn.render.filepath = out + "/0001.png"; bpy.ops.render.render(write_still=True)
print("MATCHCAM DONE")
