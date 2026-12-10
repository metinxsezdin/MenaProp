# DISMOUNT: hands and feet hold the climb clip's approved grip from the first frame and let go over nb frames ending at
# hand_end / foot_end. blender -b dismount.blend --python grip_until.py -- climb.blend climb_frame out.blend hand_end foot_end [nb]
import bpy, sys, json
a = sys.argv[sys.argv.index("--") + 1:]; climb, cf, out, hf, ff = a[0], int(a[1]), a[2], int(a[3]), int(a[4]); nb = int(a[5]) if len(a) > 5 else 6
def wanted(n):
    for side in ("left", "right"):
        if n.startswith("arm_%s_" % side) and (n.endswith("_c") or "finger" in n or "_f" in n[len("arm_%s" % side):]): return "hand"
        if n.startswith("leg_%s_" % side) and (n.endswith("_c") or n.endswith("_d") or "_f" in n[len("leg_%s" % side):]): return "foot"
    return None
# read the grip from the climb clip
cur = bpy.context.scene
with bpy.data.libraries.load(climb) as (src, dst): dst.objects = ["LionRig"]
crig = dst.objects[0]; bpy.context.collection.objects.link(crig)
cur.frame_set(cf)
grip = {pb.name: tuple(pb.rotation_quaternion) for pb in crig.pose.bones if wanted(pb.name)}
bpy.data.objects.remove(crig)
rig = bpy.data.objects["LionRig"]; act = rig.animation_data.action
f0, f1 = int(act.frame_range[0]), int(act.frame_range[1])
from mathutils import Quaternion
for f in range(f0, f1 + 1):
    cur.frame_set(f)
    for pb in rig.pose.bones:
        k = wanted(pb.name)
        if not k: continue
        end = hf if k == "hand" else ff; w = min(1.0, max(0.0, (end - f) / nb)); w = w * w * (3 - 2 * w)
        if w <= 0: continue
        pb.rotation_mode = "QUATERNION"; q = Quaternion(pb.rotation_quaternion).slerp(Quaternion(grip[pb.name]), w)
        pb.rotation_quaternion = q; pb.keyframe_insert("rotation_quaternion", frame=f)
bpy.ops.wm.save_as_mainfile(filepath=out); print("GRIP", len(grip), "bones from", climb, "frame", cf, "-> hands from", hf, "feet from", ff)
