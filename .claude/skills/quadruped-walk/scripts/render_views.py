"""Render a walk from the side, three-quarter and top (workbench, fast) and report the action and each paw's travel.

  blender --background --factory-startup --python render_views.py -- walk.blend out_dir

Writes out_dir/frames_side, frames_q, frames_top as PNG. Join them with ffmpeg."""
import bpy, sys, math

src, out = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.open_mainfile(filepath=src)
rig = bpy.data.objects["LionRig"]; lion = bpy.data.objects["Lion"]
scn = bpy.context.scene; scn.render.fps = 30
act = rig.animation_data.action if rig.animation_data else None
n = int(act.frame_range[1]) if act else 1
scn.frame_start, scn.frame_end = 1, n
print("VIEWS action", act.name if act else None, "range", tuple(act.frame_range) if act else None, "fcurve keys on frame 1..n")
print("VIEWS constraints", sum(len(pb.constraints) for pb in rig.pose.bones), "objects", [o.name for o in bpy.data.objects], "verts", len(lion.data.vertices), "bones", len(rig.data.bones))
ENDS = {"LF": "arm_left_c", "RF": "arm_right_c", "LH": "leg_left_c", "RH": "leg_right_c"}
tr = {k: [] for k in ENDS}
for f in range(1, n + 1):
    scn.frame_set(f)
    for k, b in ENDS.items(): tr[k].append((rig.matrix_world @ rig.pose.bones[b].tail).copy())
for k, p in tr.items():
    zmin = min(v.z for v in p); zmax = max(v.z for v in p)
    planted = [i for i in range(n) if p[i].z < zmin + 0.012]
    # while planted the foot should move back at a constant speed: report speed spread and sideways drift
    vx = [p[i + 1].x - p[i].x for i in planted if i + 1 in planted]
    vy = [abs(p[i + 1].y - p[i].y) for i in planted if i + 1 in planted]
    lifted = [i + 1 for i in range(n) if p[i].z > zmin + 0.5 * (zmax - zmin)]
    print("VIEWS %s z %.3f..%.3f x %.3f..%.3f planted %d/%d frames, back speed/frame min %.4f max %.4f, side drift max %.4f, high frames %s" % (
        k, zmin, zmax, min(v.x for v in p), max(v.x for v in p), len(planted), n, min(vx) if vx else 0, max(vx) if vx else 0, max(vy) if vy else 0,
        " ".join(str(i) for i in lifted[:40])))
loop = max((tr[k][0] - tr[k][-1]).length for k in tr)
print("VIEWS first-vs-last frame foot distance (one frame step expected) %.4f" % loop)
for o in list(bpy.data.objects):
    if o not in (rig, lion): bpy.data.objects.remove(o)
mat = bpy.data.materials.new("lion"); mat.diffuse_color = (0.72, 0.55, 0.33, 1); lion.data.materials.clear(); lion.data.materials.append(mat)
bpy.ops.mesh.primitive_plane_add(size=30); g = bpy.context.object
gm = bpy.data.materials.new("g"); gm.diffuse_color = (0.25, 0.25, 0.27, 1); g.data.materials.append(gm)
scn.render.engine = "BLENDER_WORKBENCH"; sh = scn.display.shading
sh.light = "STUDIO"; sh.color_type = "MATERIAL"; sh.show_shadows = True; sh.show_cavity = True
scn.world = bpy.data.worlds.new("w"); scn.world.color = (0.05, 0.05, 0.06)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); scn.collection.objects.link(cam); scn.camera = cam
cam.data.type = "ORTHO"; cam.data.ortho_scale = 2.5
scn.render.resolution_x, scn.render.resolution_y = 960, 720; scn.render.image_settings.file_format = "PNG"
views = {"side": ((0, 6, 0.62), (math.radians(88), 0, math.radians(180))),
         "q": ((4.6, 4.6, 2.75), (math.radians(68), 0, math.radians(135))),
         "top": ((0, 0, 6), (0, 0, math.radians(180)))}
for k, (loc, rot) in views.items():
    cam.location = loc; cam.rotation_euler = rot
    scn.render.filepath = f"{out}/frames_{k}/"; bpy.ops.render.render(animation=True)
print("VIEWS DONE", n)
