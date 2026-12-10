# Extend the mount clip by N frames that blend (in world space) from its last pose into a still pose of the climb clip,
# the climb rig placed on the trunk as Unity places it (clip +X -> up, clip +Z -> out from the trunk, root on the bark).
#   blender -b mount.blend --python extend_into_climb.py -- climb.blend out.blend out.fbx bark_x [N]
import bpy, sys, json, math
from mathutils import Matrix, Vector, Quaternion
a = sys.argv[sys.argv.index("--") + 1:]; climb, out_blend, out_fbx, bark_x = a[0], a[1], a[2], float(a[3]); N = int(a[4]) if len(a) > 4 else 15
TRIM = int(a[5]) if len(a) > 5 else 0; PACE = float(a[6]) if len(a) > 6 else 0.0; SPEED = float(a[7]) if len(a) > 7 else 1.29   # end the mount at TRIM; climb on at PACE during the blend
scn = bpy.context.scene; rig = bpy.data.objects["LionRig"]; act = rig.animation_data.action
F = TRIM if TRIM else int(act.frame_range[1])
with bpy.data.libraries.load(climb) as (src, dst): dst.objects = ["LionRig"]
crig = dst.objects[0]; scn.collection.objects.link(crig); crig.name = "ClimbRig"
crig.rotation_mode = "XYZ"; crig.rotation_euler = (0.0, math.radians(-90.0), 0.0)
cact = crig.animation_data.action; cf0, cf1 = int(cact.frame_range[0]), int(cact.frame_range[1])
names = [b.name for b in rig.pose.bones]                                   # parent-first order
def wm(r, n): return r.matrix_world @ r.pose.bones[n].matrix
def pos(r, n): return (r.matrix_world @ r.pose.bones[n].head)
# the mount's last pose
scn.frame_set(F)
last = {n: wm(rig, n).copy() for n in names}
hands = (pos(rig, "arm_left_c") + pos(rig, "arm_right_c")) / 2; hips = pos(rig, "hips"); feet = (pos(rig, "leg_left_c") + pos(rig, "leg_right_c")) / 2
# pick the climb frame: hands put where the mount's hands are (height), then the closest hips and feet
best = None
for cf in range(cf0, cf1):
    crig.location = (bark_x, 0.0, 0.0); scn.frame_set(cf)                   # the climb rig's frame follows the scene frame through its own action
    bpy.context.view_layer.update()
    ch = (pos(crig, "arm_left_c") + pos(crig, "arm_right_c")) / 2; h = hands.z - ch.z
    e = ((pos(crig, "hips") + Vector((0, 0, h))) - hips).length + ((pos(crig, "leg_left_c") + pos(crig, "leg_right_c")) / 2 + Vector((0, 0, h)) - feet).length
    if best is None or e < best[0]: best = (e, cf, h)
e, CF, H = best
crig.location = (bark_x, 0.0, H)
# the climb action must not follow the scene frame while we key the mount rig: read its pose at CF once
targets = []
for k in range(0, N + 1):
    cfk = CF + k * PACE; fi = int(math.floor(cfk)); sub = cfk - fi
    if fi >= cf1: fi -= (cf1 - cf0)                                      # the climb cycle wraps
    crig.location = (bark_x, 0.0, H + k * SPEED * PACE / 30.0)
    scn.frame_set(fi, subframe=sub); bpy.context.view_layer.update()
    targets.append({n: wm(crig, n).copy() for n in names if n in crig.pose.bones})
crig.animation_data.action = None
for k in range(1, N + 1):
    f = F + k; w = k / N; w = w * w * (3 - 2 * w); scn.frame_set(f)
    for n in names:
        target = targets[k]
        if n not in target: continue
        A, B = last[n], target[n]
        la, ra, sa = A.decompose(); lb, rb, sb = B.decompose()
        Mw = Matrix.LocRotScale(la.lerp(lb, w), ra.slerp(rb, w), sa.lerp(sb, w))
        pb = rig.pose.bones[n]; pb.matrix = rig.matrix_world.inverted() @ Mw
        bpy.context.view_layer.update()
        pb.keyframe_insert("location", frame=f); pb.keyframe_insert("rotation_quaternion", frame=f)
bpy.data.objects.remove(crig)
def _fcurves(act):
    if hasattr(act, "fcurves"): return list(act.fcurves)
    return [fc for L in act.layers for st in L.strips for cb in st.channelbags for fc in cb.fcurves]   # Blender 5: layered actions
for fc in _fcurves(act):                                                  # drop the old frames after the new end
    for kp in [kp for kp in fc.keyframe_points if kp.co.x > F + N + 0.5][::-1]: fc.keyframe_points.remove(kp)
act.frame_range = (act.frame_range[0], F + N); scn.frame_end = F + N
bpy.ops.wm.save_as_mainfile(filepath=out_blend)
bpy.ops.object.select_all(action="DESELECT"); rig.select_set(True); bpy.data.objects["Lion"].select_set(True)
bpy.ops.export_scene.fbx(filepath=out_fbx, use_selection=True, add_leaf_bones=False, object_types={"ARMATURE", "MESH"}, bake_anim=True, bake_anim_use_nla_strips=False, bake_anim_use_all_actions=False)
json.dump({"climb_frame": CF, "climb_time": (CF - cf0 + N * PACE) / 30.0, "root_height": H + N * SPEED * PACE / 30.0, "bark_x": bark_x, "frames": F + N, "hands_z": hands.z}, open(out_fbx + ".json", "w"), indent=1)
print("EXTEND climb frame %d (t %.3f s), root on the bark at %.3f m, error %.3f m, clip now %d frames" % (CF, (CF - cf0) / 30.0, H, e, F + N))
