# Finger / toe joints for the P2 monkey so hands and feet can wrap round a branch or trunk.
# Every finger and toe gets its own 3-bone chain (X_f1_a/b/c .. X_f4_a/b/c) under the old digit bone (arm_X_finger /
# leg_X_d, kept so old clips still bend the digits as before), and the thumb / big toe a 2-bone chain (X_f0_a/b) under the
# palm / sole bone (arm_X_c / leg_X_c). Centre lines come from the mesh: the four digits are found by clustering the tip
# vertices across the paw, the thumb by a straight fit to its vertices. Each vertex goes to the nearest centre line (so no
# sole or palm vertex is taken by a digit it is not part of), joints at 45 % and 75 % of each digit's own length.
# Works on every mesh that has the old groups (body, fur cards, fins).  blender -b file.blend --python add_digit_bones.py -- out.blend
import bpy, sys
import numpy as np
from mathutils import Vector
out = sys.argv[sys.argv.index("--") + 1:][0]
rig = bpy.data.objects["LionRig"]; body = bpy.data.objects["Lion"]
# left side, rest pose (m). root_x: where the digits leave the palm; tip_x: x beyond which only the 4 digits exist;
# thumb: vertices with y below thumb_y and x above thumb_x (left side) belong to the thumb / big toe.
PAWS = {"arm": dict(palm="arm_%s_c", dig="arm_%s_finger", root_x=0.715, tip_x=0.76, thumb_y=0.135, thumb_x=0.655),
        "leg": dict(palm="leg_%s_c", dig="leg_%s_d", root_x=-0.025, tip_x=0.02, thumb_y=0.138, thumb_x=-0.115)}
JOINTS = (0.45, 0.75); BAND = 0.08          # joint places along each digit (share of its length), smooth band (share)

def sm(t): t = min(1.0, max(0.0, t)); return t * t * (3 - 2 * t)
def kmeans1(v, k):
    c = np.quantile(v, np.linspace(0.1, 0.9, k))
    for _ in range(50):
        lab = np.argmin(np.abs(v[:, None] - c[None]), 1); c = np.array([v[lab == i].mean() for i in range(k)])
    return np.sort(c)

G0 = {g.name: g.index for g in body.vertex_groups}; MW = body.matrix_world
CO = np.array([tuple(MW @ v.co) for v in body.data.vertices])
def wsum(names):
    w = np.zeros(len(CO))
    for v in body.data.vertices:
        for g in v.groups:
            if body.vertex_groups[g.group].name in names: w[v.index] += g.weight
    return w

LINES = {}          # (kind, side) -> {"digits": [(root, j1, j2, tip)], "thumb": (base, mid, tip)}
for kind, P in PAWS.items():
    for side, sg in (("left", 1), ("right", -1)):
        w = wsum({P["palm"] % side, P["dig"] % side}); m = w > 0.3
        pts = CO[m]; y = pts[:, 1] * sg; x = pts[:, 0]
        fing = (x > P["tip_x"]); cy = kmeans1(y[fing], 4); edges = (cy[:-1] + cy[1:]) / 2
        digits = []
        for i in range(4):
            lo = -1e9 if i == 0 else edges[i - 1]; hi = 1e9 if i == 3 else edges[i]
            sel = (y >= lo) & (y < hi) & (x > P["root_x"] - 0.005) & ~((y < P["thumb_y"]) & (x > P["thumb_x"]) & (x < P["tip_x"]))
            q = pts[sel]; tipx = np.quantile(q[:, 0], 0.995); L = tipx - P["root_x"]
            def at(u):
                xx = P["root_x"] + u * L; s = q[np.abs(q[:, 0] - xx) < max(0.006, L * 0.06)]
                if len(s) < 3: s = q[np.argsort(np.abs(q[:, 0] - xx))[:12]]
                return Vector((xx, s[:, 1].mean(), s[:, 2].mean()))
            digits.append([at(0.0), at(JOINTS[0]), at(JOINTS[1]), at(0.97)])
        th = pts[(y < P["thumb_y"]) & (x > P["thumb_x"]) & (x < P["tip_x"] + 0.01)]
        c0 = th.mean(0); u, s_, vt = np.linalg.svd(th - c0); d = vt[0]
        pr = (th - c0) @ d
        if d[1] * sg > 0: d = -d; pr = -pr                # point the thumb away from the digits (towards lower |y|)
        base = Vector(c0 + d * np.quantile(pr, 0.02)); tip = Vector(c0 + d * np.quantile(pr, 0.99))
        LINES[(kind, side)] = {"digits": digits, "thumb": (base, base.lerp(tip, 0.5), tip)}
        print("LINES", kind, side, "digit tips", [round(dd[3].x, 3) for dd in digits], "thumb", [round(c, 3) for c in base], [round(c, 3) for c in tip])

bpy.context.view_layer.objects.active = rig; bpy.ops.object.mode_set(mode="EDIT"); eb = rig.data.edit_bones
for (kind, side), Ld in LINES.items():
    P = PAWS[kind]; par_d = eb[P["dig"] % side]; par_p = eb[P["palm"] % side]; pre = "%s_%s_f" % (kind, side)
    for i, (r0, j1, j2, tp) in enumerate(Ld["digits"], 1):
        prev = par_d
        for nm, h, t in (("a", r0, j1), ("b", j1, j2), ("c", j2, tp)):
            n = "%s%d_%s" % (pre, i, nm); b = eb.get(n) or eb.new(n); b.head = h; b.tail = t; b.parent = prev; b.use_connect = nm != "a"; b.roll = par_d.roll; prev = b
    base, mid, tip = Ld["thumb"]; prev = par_p
    for nm, h, t in (("a", base, mid), ("b", mid, tip)):
        n = "%s0_%s" % (pre, nm); b = eb.get(n) or eb.new(n); b.head = h; b.tail = t; b.parent = prev; b.use_connect = nm == "b"; b.roll = par_p.roll; prev = b
bpy.ops.object.mode_set(mode="OBJECT")

def seg_param(p, chain):      # nearest point on a polyline: (distance, u in 0..len(chain)-1)
    best = (1e9, 0.0)
    for k in range(len(chain) - 1):
        a, b = chain[k], chain[k + 1]; ab = b - a; t = max(0.0, min(1.0, (p - a).dot(ab) / ab.length_squared))
        d = (a + ab * t - p).length
        if d < best[0]: best = (d, k + t)
    return best

for me in [o for o in bpy.data.objects if o.type == "MESH" and "arm_left_finger" in o.vertex_groups]:
    Mw = me.matrix_world
    for (kind, side), Ld in LINES.items():
        P = PAWS[kind]; pre = "%s_%s_f" % (kind, side); sg = 1 if side == "left" else -1
        palm, dig = P["palm"] % side, P["dig"] % side
        for n in [palm, dig] + ["%s%d_%s" % (pre, i, s) for i in range(1, 5) for s in "abc"] + ["%s0_%s" % (pre, s) for s in "ab"]:
            if n not in me.vertex_groups: me.vertex_groups.new(name=n)
        G = {g.name: g.index for g in me.vertex_groups}; ip, idg = G[palm], G[dig]
        chains = [[d[0] - (d[1] - d[0]) * 0.3, d[0], d[1], d[2], d[3]] for d in Ld["digits"]]     # a bit of palm before each root
        th = list(Ld["thumb"]); th = [th[0] - (th[1] - th[0]) * 0.6] + th
        moved = 0
        for v in me.data.vertices:
            w = {g.group: g.weight for g in v.groups}; tot = w.get(ip, 0) + w.get(idg, 0)
            if tot < 1e-4: continue
            p = Mw @ v.co
            cand = [(seg_param(p, c), i + 1) for i, c in enumerate(chains)] + [(seg_param(p, th), 0)]
            (dist, u), k = min(cand, key=lambda z: z[0][0])
            if dist > (0.035 if me.name == "Lion" else 0.06): continue
            if k == 0:   # thumb: palm -> a over u 0.6..1.0, a -> b around u 2.0
                ta = sm((u - 0.6) / 0.5); tb = sm((u - 2.0 + 0.15) / 0.3)
                me.vertex_groups[palm].add([v.index], tot * (1 - ta), "REPLACE"); me.vertex_groups[dig].add([v.index], 0.0, "REPLACE")
                me.vertex_groups["%s0_a" % pre].add([v.index], tot * ta * (1 - tb), "REPLACE"); me.vertex_groups["%s0_b" % pre].add([v.index], tot * ta * tb, "REPLACE")
            else:        # digit: u 1 = root, 2 = joint 1, 3 = joint 2, 4 = tip
                f = w.get(idg, 0)
                if f < 1e-4 or u < 0.7: continue
                a_ = sm((u - 1.0 + 0.15) / 0.3); b_ = sm((u - 2.0 + 0.15) / 0.3); c_ = sm((u - 3.0 + 0.15) / 0.3)
                me.vertex_groups[dig].add([v.index], f * (1 - a_), "REPLACE")
                me.vertex_groups["%s%d_a" % (pre, k)].add([v.index], f * a_ * (1 - b_), "REPLACE")
                me.vertex_groups["%s%d_b" % (pre, k)].add([v.index], f * b_ * (1 - c_), "REPLACE")
                me.vertex_groups["%s%d_c" % (pre, k)].add([v.index], f * c_, "REPLACE")
            moved += 1
        print("DIGITS", me.name, kind, side, moved)
bpy.ops.wm.save_as_mainfile(filepath=out)
