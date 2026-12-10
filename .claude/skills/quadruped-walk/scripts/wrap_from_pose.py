# Paws take their orientation (and finger / toe curl) from a hand-made pose while they grip the bark, blending back to the
# clip's own orientation in the air. The wrist / ankle position stays the clip's.
#   blender -b climb.blend --python wrap_from_pose.py -- out.blend pose.blend pose_frame [air_share]
import bpy, sys
a = sys.argv[sys.argv.index("--") + 1:]; out, src, sf = a[0], a[1], int(a[2]); air = float(a[3]) if len(a) > 3 else 0.3
s = bpy.context.scene; rig = bpy.data.objects["LionRig"]; pb = rig.pose.bones
PAWS = {"arm_left_c": "arm_left_finger", "arm_right_c": "arm_right_finger", "leg_left_c": "leg_left_d", "leg_right_c": "leg_right_d"}
with bpy.data.libraries.load(src) as (fi, to): to.objects = ["LionRig"]
R2 = to.objects[0]; s.collection.objects.link(R2); R2.animation_data_create()
s.frame_set(sf); bpy.context.view_layer.update()
want = {}
for p, t in PAWS.items():
    want[p] = (R2.matrix_world.inverted() @ R2.matrix_world @ R2.pose.bones[p].matrix).to_quaternion(); want[t] = R2.pose.bones[t].rotation_quaternion.copy()
bpy.data.objects.remove(R2)
f0, f1 = s.frame_start, s.frame_end; low = {}
for f in range(f0, f1 + 1):
    s.frame_set(f)
    for p, t in PAWS.items(): low[p] = min(low.get(p, 9), (pb[t].tail).z)
for f in range(f0, f1 + 1):
    s.frame_set(f); bpy.context.view_layer.update()
    for p, t in PAWS.items():
        on = max(0.0, min(1.0, 1.0 - (pb[t].tail.z - low[p]) / 0.12)); w = air + (1 - air) * on
        b = pb[p]; M = b.matrix.copy(); q = M.to_quaternion().slerp(want[p], w)
        M2 = q.to_matrix().to_4x4(); M2.translation = M.translation; b.matrix = M2; bpy.context.view_layer.update()
        b.keyframe_insert("rotation_quaternion", frame=f)
        pb[t].rotation_quaternion = pb[t].rotation_quaternion.slerp(want[t], w); pb[t].keyframe_insert("rotation_quaternion", frame=f)
bpy.ops.wm.save_as_mainfile(filepath=out); print("WRAPPOSE done")
