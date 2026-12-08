"""Change the speed of a baked walk: resample the pose at fractional frames and write new per-frame keys (also exports FBX).

  blender --background --factory-startup --python retime.py -- in.blend out.blend old_cycle_frames new_cycle_frames cycles action_name"""
import bpy, sys, math
a = sys.argv[sys.argv.index("--") + 1:]
src, dst, oc, nc, cyc, name = a[0], a[1], float(a[2]), int(a[3]), int(a[4]), a[5]
bpy.ops.wm.open_mainfile(filepath=src)
rig = bpy.data.objects["LionRig"]; scn = bpy.context.scene
N = nc * cyc; k = oc / nc
samples = []
for f in range(N):
    t = 1 + (f * k) % (oc * cyc)
    scn.frame_set(int(math.floor(t)), subframe=t - math.floor(t))
    samples.append({pb.name: (pb.location.copy(), pb.rotation_quaternion.copy()) for pb in rig.pose.bones})
old = rig.animation_data.action
act = bpy.data.actions.new(name); rig.animation_data.action = act
prev = {}
for f, smp in enumerate(samples, start=1):
    for pb in rig.pose.bones:
        loc, q = smp[pb.name]
        if pb.name in prev and prev[pb.name].dot(q) < 0: q = -q      # keep quaternions on one hemisphere
        prev[pb.name] = q.copy()
        pb.rotation_mode = "QUATERNION"; pb.rotation_quaternion = q; pb.keyframe_insert("rotation_quaternion", frame=f)
        if pb.name == "hips" or loc.length > 1e-6:
            pb.location = loc; pb.keyframe_insert("location", frame=f)
bpy.data.actions.remove(old)
scn.frame_start, scn.frame_end = 1, N; scn.render.fps = 30
bpy.ops.wm.save_as_mainfile(filepath=dst)
lion = bpy.data.objects["Lion"]
bpy.ops.object.select_all(action="DESELECT"); lion.select_set(True); rig.select_set(True)
bpy.ops.export_scene.fbx(filepath=dst.replace(".blend", ".fbx"), use_selection=True, add_leaf_bones=False, object_types={"ARMATURE", "MESH"},
                         bake_anim=True, bake_anim_use_nla_strips=False, bake_anim_use_all_actions=False)
print("RETIME frames", N, "cycle", nc, "seconds per cycle %.2f" % (nc / 30))
