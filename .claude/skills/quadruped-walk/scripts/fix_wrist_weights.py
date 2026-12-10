# Widen the forearm -> hand weight change at the wrist so a straight / bent wrist does not pinch.
# Vertices that hold arm_X_b or arm_X_c get their (b + c) share re-split by a smoothstep along the forearm axis, band +-BAND m
# around the wrist joint. Other groups' weights stay. blender -b file.blend --python fix_wrist_weights.py -- out.blend [band]
import bpy, sys
a = sys.argv[sys.argv.index("--") + 1:]; out = a[0]; BAND = float(a[1]) if len(a) > 1 else 0.05
rig = bpy.data.objects["LionRig"]; me = bpy.data.objects["Lion"]; G = {g.name: g.index for g in me.vertex_groups}
Mi = me.matrix_world
for side in ("left", "right"):
    fb, hc = "arm_%s_b" % side, "arm_%s_c" % side
    B = rig.data.bones[fb]; j = rig.matrix_world @ B.tail_local; ax = (rig.matrix_world.to_3x3() @ (B.tail_local - B.head_local)).normalized()
    ib, ic = G[fb], G[hc]; n = 0
    for v in me.data.vertices:
        w = {g.group: g.weight for g in v.groups}
        if ib not in w and ic not in w: continue
        tot = w.get(ib, 0) + w.get(ic, 0)
        if tot < 1e-4: continue
        t = (((Mi @ v.co) - j).dot(ax) + BAND) / (2 * BAND); t = min(1, max(0, t)); t = t * t * (3 - 2 * t)
        if w.get(ic, 0) > 0.9 * tot and t > 0.99: continue
        me.vertex_groups[fb].add([v.index], tot * (1 - t), "REPLACE"); me.vertex_groups[hc].add([v.index], tot * t, "REPLACE"); n += 1
    print("WRIST", side, n)
bpy.ops.wm.save_as_mainfile(filepath=out)
