"""Render a clip in which the animal travels (a jump, a pounce) from the side and three-quarter, with the camera
wide enough for the whole action. render_views.py is for cycles in place and would lose the animal.

  blender --background --factory-startup --python render_clip.py -- clip.blend out_dir

Writes out_dir/frames_side and frames_q as PNG (1280 x 720). Join them with ffmpeg."""
import bpy, sys, math
src, out = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.open_mainfile(filepath=src)
rig = bpy.data.objects["LionRig"]; lion = bpy.data.objects["Lion"]
scn = bpy.context.scene; scn.render.fps = 30
act = rig.animation_data.action; n = int(act.frame_range[1]); scn.frame_start, scn.frame_end = 1, n
xs = []; zs = []
for f in range(1, n + 1, 4):                               # where the action goes: the pelvis and the head over time
    scn.frame_set(f)
    for b in ("hips", "head", "tail_e"):
        p = rig.matrix_world @ rig.pose.bones[b].tail; xs.append(p.x); zs.append(p.z)
cx = (min(xs) + max(xs)) / 2; span = max(max(xs) - min(xs) + 1.2, (max(zs) + 0.5) * 16 / 9)
for o in list(bpy.data.objects):
    if o not in (rig, lion): bpy.data.objects.remove(o)
mat = bpy.data.materials.new("m"); mat.diffuse_color = (0.72, 0.55, 0.33, 1); lion.data.materials.clear(); lion.data.materials.append(mat)
bpy.ops.mesh.primitive_plane_add(size=60); g = bpy.context.object
gm = bpy.data.materials.new("g"); gm.diffuse_color = (0.25, 0.25, 0.27, 1); g.data.materials.append(gm)
scn.render.engine = "BLENDER_WORKBENCH"; sh = scn.display.shading
sh.light = "STUDIO"; sh.color_type = "MATERIAL"; sh.show_shadows = True; sh.show_cavity = True
scn.world = bpy.data.worlds.new("w"); scn.world.color = (0.05, 0.05, 0.06)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); scn.collection.objects.link(cam); scn.camera = cam
cam.data.type = "ORTHO"; cam.data.ortho_scale = span
scn.render.resolution_x, scn.render.resolution_y = 1280, 720; scn.render.image_settings.file_format = "PNG"
zc = span * 9 / 16 / 2 - 0.25
views = {"side": ((cx, 8, zc), (math.radians(90), 0, math.radians(180))),
         "q": ((cx + 6.0, 6.0, zc + 3.0), (math.radians(68), 0, math.radians(135)))}
for k, (loc, rot) in views.items():
    cam.location = loc; cam.rotation_euler = rot
    scn.render.filepath = f"{out}/frames_{k}/"; bpy.ops.render.render(animation=True)
print("CLIP VIEWS DONE", n, "frames, camera", round(span, 2), "wide")
