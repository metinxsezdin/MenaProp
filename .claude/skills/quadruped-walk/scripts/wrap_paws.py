# Hands and feet hug the trunk: after pose_clip has baked a climb (a walk on the trunk's surface, forward = up the trunk), turn
# each paw about the surface normal so its fingers / toes point round the trunk (inwards), tilt its sole towards the trunk's side,
# and curl the fingers / toes. The wrist / ankle stays where the clip put it.
#   blender -b climb.blend --python wrap_paws.py -- out.blend params.json
# params: {"arm": {"yaw": 60, "roll": 35, "curl": 45}, "leg": {"yaw": 75, "roll": 40, "curl": 50}, "air": 0.5}
#   yaw  degrees the paw turns inwards (left paw towards the right and back)
#   roll degrees the sole tilts towards the middle (the trunk curves away under a paw on its side)
#   curl degrees the fingers / toes bend round the bark; "air": share of all three kept while the paw is in the air
import bpy, sys, json, math
from mathutils import Matrix, Vector
a = sys.argv[sys.argv.index("--") + 1:]; out, P = a[0], json.load(open(a[1]))
s = bpy.context.scene; rig = bpy.data.objects["LionRig"]; pb = rig.pose.bones
LIMBS = {"arm_left": ("arm", "arm_left_c", "arm_left_finger", 1), "arm_right": ("arm", "arm_right_c", "arm_right_finger", -1),
         "leg_left": ("leg", "leg_left_c", "leg_left_d", 1), "leg_right": ("leg", "leg_right_c", "leg_right_d", -1)}
f0, f1 = int(s.frame_start), int(s.frame_end)
# the lowest each paw gets over the clip = on the bark
low = {}
for f in range(f0, f1 + 1):
    s.frame_set(f)
    for k, (_, paw, toe, _) in LIMBS.items():
        z = (rig.matrix_world @ pb[toe].tail).z; low[k] = min(low.get(k, 9), z)
Z = Vector((0, 0, 1))
for f in range(f0, f1 + 1):
    s.frame_set(f); bpy.context.view_layer.update()
    for k, (kind, paw, toe, side) in LIMBS.items():
        p = P[kind]; z = (rig.matrix_world @ pb[toe].tail).z
        on = max(0.0, min(1.0, 1.0 - (z - low[k]) / 0.12)); w = P.get("air", 0.5) + (1 - P.get("air", 0.5)) * on   # full on the bark
        b = pb[paw]; M = rig.matrix_world @ b.matrix; head = M.translation.copy()
        fwd = (M.to_3x3() @ Vector((0, 1, 0))).normalized()                    # the paw bone's own direction
        R = Matrix.Rotation(math.radians(-side * p["yaw"] * w), 4, Z)            # turn inwards about the surface normal
        R = Matrix.Rotation(math.radians(side * p["roll"] * w), 4, (R.to_3x3() @ fwd).normalized()) @ R   # sole towards the middle
        Mn = Matrix.Translation(head) @ R @ Matrix.Translation(-head) @ M
        b.matrix = rig.matrix_world.inverted() @ Mn; bpy.context.view_layer.update()
        b.keyframe_insert("rotation_quaternion", frame=f)
        t = pb[toe]; t.rotation_quaternion = t.rotation_quaternion @ Matrix.Rotation(math.radians(p["curl"] * w), 4, "X").to_quaternion()
        t.keyframe_insert("rotation_quaternion", frame=f)
bpy.ops.wm.save_as_mainfile(filepath=out); print("WRAP done", f0, f1)
