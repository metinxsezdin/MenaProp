# keep hand / foot digits out of a vertical cylinder trunk: a bone whose tail is inside is turned about its head until the tail
# sits on the bark (+pad). Chains from the root out. blender -b in.blend --python digits_out_of_bark.py -- out.blend cx cy r [pad]
import bpy, sys, math
from mathutils import Vector, Quaternion
a = sys.argv[sys.argv.index("--") + 1:]; out, cx, cy, R = a[0], float(a[1]), float(a[2]), float(a[3]); pad = float(a[4]) if len(a) > 4 else 0.01
rig = bpy.data.objects["LionRig"]; scn = bpy.context.scene; act = rig.animation_data.action; MW = rig.matrix_world
def depth(p): return R + pad - math.hypot(p.x - cx, p.y - cy)
order = []
for lim in ("arm", "leg"):
    for s in ("left", "right"):
        tip = "finger" if lim == "arm" else "d"
        order.append("%s_%s_%s" % (lim, s, tip))
        for k in range(0, 5):
            for seg in ("a", "b", "c"):
                n = "%s_%s_f%d_%s" % (lim, s, k, seg)
                if n in rig.pose.bones: order.append(n)
worst_before = worst_after = 0.0
for f in range(int(act.frame_range[0]), int(act.frame_range[1]) + 1):
    scn.frame_set(f)
    for n in order:
        pb = rig.pose.bones[n]; head = MW @ pb.head; tail = MW @ pb.tail; d = depth(tail)
        worst_before = max(worst_before, d)
        if d <= 0: continue
        # turn the bone about its head: the tail goes to the nearest bark point at the same distance from the head
        c = Vector((cx, cy, tail.z)); out_dir = (tail - c); out_dir.z = 0; out_dir.normalize()
        L = (tail - head).length
        best = None
        for step in range(1, 151):                                     # rotate toward the outward direction in 1 degree steps
            v = (tail - head).normalized(); axis = v.cross(out_dir)
            if axis.length < 1e-6: break
            q = Quaternion(axis.normalized(), math.radians(step)); t2 = head + (q @ v) * L
            if depth(t2) <= 0: best = q; break
        if best is None: continue
        Mw = MW @ pb.matrix; loc = Mw.to_translation(); from mathutils import Matrix
        pb.matrix = MW.inverted() @ (Matrix.Translation(loc) @ best.to_matrix().to_4x4() @ Matrix.Translation(-loc) @ Mw)
        bpy.context.view_layer.update(); pb.keyframe_insert("rotation_quaternion", frame=f)
    for n in order:
        worst_after = max(worst_after, depth(MW @ rig.pose.bones[n].tail))
bpy.ops.wm.save_as_mainfile(filepath=out)
print("DIGITS deepest inside the bark: before %.1f cm, after %.1f cm" % (worst_before * 100, worst_after * 100))
