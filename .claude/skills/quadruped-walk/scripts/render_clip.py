"""Render a clip in which the animal travels (a jump, a pounce) from the side and three-quarter, with the camera
wide enough for the whole action. render_views.py is for cycles in place and would lose the animal.

  blender --background --factory-startup --python render_clip.py -- clip.blend out_dir [--follow 4.5]

Writes out_dir/frames_side and frames_q as PNG (1280 x 720). Join them with ffmpeg.

--follow W: for a clip that travels a long way (a gait followed by an action, chain_clips.py): the camera is W metres
wide and moves along with the animal (smoothly, so the steps do not shake it), and the ground gets cross stripes every
half metre, without which a followed animal looks as if it were running in place."""
import bpy, sys, math
_a = sys.argv[sys.argv.index("--") + 1:]; src, out = _a[:2]; FOLLOW = float(_a[_a.index("--follow") + 1]) if "--follow" in _a else 0.0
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
hx = []
if FOLLOW:
    span = FOLLOW
    for f in range(1, n + 1):
        scn.frame_set(f); hx.append((rig.matrix_world @ rig.pose.bones["hips"].head).x + 0.45)
    hx = [sum(hx[max(0, i - 12):i + 13]) / len(hx[max(0, i - 12):i + 13]) for i in range(n)]      # the camera glides, the body bobs
for o in list(bpy.data.objects):
    if o not in (rig, lion) and not o.name.startswith(("Ref", "Trunk")): bpy.data.objects.remove(o)   # keep a reference trunk (TrunkRef) for climbing clips
mat = bpy.data.materials.new("m"); mat.diffuse_color = (0.72, 0.55, 0.33, 1); lion.data.materials.clear(); lion.data.materials.append(mat)
bpy.ops.mesh.primitive_plane_add(size=60); g = bpy.context.object
gm = bpy.data.materials.new("g"); gm.diffuse_color = (0.25, 0.25, 0.27, 1); g.data.materials.append(gm)
if FOLLOW:
    sm = bpy.data.materials.new("s"); sm.diffuse_color = (0.33, 0.33, 0.36, 1)
    for i in range(int(min(xs)) * 2 - 8, int(max(xs)) * 2 + 9):
        bpy.ops.mesh.primitive_plane_add(size=1, location=(i * 0.5, 0, 0.002)); s_ = bpy.context.object; s_.scale = (0.05, 8, 1); s_.data.materials.append(sm)
scn.render.engine = "BLENDER_WORKBENCH"; sh = scn.display.shading
sh.light = "STUDIO"; sh.color_type = "MATERIAL"; sh.show_shadows = True; sh.show_cavity = True
scn.world = bpy.data.worlds.new("w"); scn.world.color = (0.05, 0.05, 0.06)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); scn.collection.objects.link(cam); scn.camera = cam
cam.data.type = "ORTHO"; cam.data.ortho_scale = span
scn.render.resolution_x, scn.render.resolution_y = 1280, 720; scn.render.image_settings.file_format = "PNG"
zc = span * 9 / 16 / 2 - 0.25
# followed from the side, the camera looks down 7 degrees so that the ground and its stripes show at all
views = {"side": ((cx, 8, zc + (1.0 if FOLLOW else 0.0)), (math.radians(83 if FOLLOW else 90), 0, math.radians(180))),
         "q": ((cx + 6.0, 6.0, zc + 3.0), (math.radians(68), 0, math.radians(135)))}
for k, (loc, rot) in views.items():
    cam.animation_data_clear(); cam.location = loc; cam.rotation_euler = rot
    if FOLLOW:
        for f in range(1, n + 1):
            cam.location = (loc[0] - cx + hx[f - 1], loc[1], loc[2]); cam.keyframe_insert("location", frame=f)
    scn.render.filepath = f"{out}/frames_{k}/"; bpy.ops.render.render(animation=True)
print("CLIP VIEWS DONE", n, "frames, camera", round(span, 2), "wide")
