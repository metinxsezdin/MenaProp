# smooth the arm bones' rotations over a frame range (a Gaussian in time on the quaternions): a one-frame elbow flip while the hand
# is in the air becomes a turn over several frames. blender -b in.blend --python smooth_arms.py -- out.blend f0 f1 [sigma] [passes]
import bpy, sys, math
from mathutils import Quaternion
a = sys.argv[sys.argv.index("--") + 1:]; out, f0, f1 = a[0], int(a[1]), int(a[2]); sig = float(a[3]) if len(a) > 3 else 2.0; npass = int(a[4]) if len(a) > 4 else 2
rig = bpy.data.objects["LionRig"]; scn = bpy.context.scene
LIMB = a[5] if len(a) > 5 else "arm"
names = [b.name for b in rig.pose.bones if any(b.name.startswith("%s_%s_%s" % (LIMB, s, p)) for s in ("left", "right") for p in ("a", "b", "c", "d", "finger", "f"))]
R = 3 * int(math.ceil(sig))
for _ in range(npass):
    q = {}
    for f in range(f0 - R, f1 + R + 1):
        scn.frame_set(f); q[f] = {n: Quaternion(rig.pose.bones[n].rotation_quaternion) for n in names}
    for f in range(f0, f1 + 1):
        w_edge = min(1.0, (f - f0) / 3.0, (f1 - f) / 3.0)      # fade in / out at the range's ends
        for n in names:
            acc = None; wsum = 0.0
            for d in range(-R, R + 1):
                w = math.exp(-0.5 * (d / sig) ** 2); qq = q[f + d][n]
                if acc is not None and acc.dot(qq) < 0: qq = -qq
                acc = qq * w if acc is None else Quaternion((acc[0] + qq[0] * w, acc[1] + qq[1] * w, acc[2] + qq[2] * w, acc[3] + qq[3] * w)); wsum += w
            acc.normalize(); res = q[f][n].slerp(acc, max(0.0, w_edge))
            pb = rig.pose.bones[n]; pb.rotation_mode = "QUATERNION"; pb.rotation_quaternion = res; pb.keyframe_insert("rotation_quaternion", frame=f)
bpy.ops.wm.save_as_mainfile(filepath=out); print("SMOOTHED", len(names), "arm bones, frames", f0, "-", f1)
