"""Lay the tail along the ground in a sitting or lying clip, and curl it round to one side.

  blender --background --factory-startup --python lay_tail.py -- baked.blend clip_in.json clip_out.json [--wrap 45] [--curl 18] [--keys 18,26,32,38] [--from clip.json]

baked.blend is pose_clip.py's result for clip_in.json (it has the trunk's pose). For every key with a "body" (or only
--keys) the five tail angles are worked out so that the tail's middle line runs at the tail's own half thickness above the
ground: from the root down (or up) to it over two bones, then level. --wrap: which way the first bone points, degrees from
straight back towards the left; --curl: that much further per bone. A sitting animal wraps its tail round itself, and it
saves the root: straight back needs a turn of 130-150 degrees there, sideways about 100. A key's own
"curl" (0..1) scales both, so that the tail comes round while the animal goes down. Bake clip_out.json again afterwards.

Why: the fox sat for days with its tail up to 27 cm under the ground. Renders with a ground plane simply hide the part
below it, and no check looked at the tail. The script prints the lowest skin of each tail bone, before and after."""
import bpy, sys, json, math
import numpy as np
from mathutils import Vector, Quaternion
a = sys.argv[sys.argv.index("--") + 1:]
def opt(n, d): return type(d)(a[a.index(n) + 1]) if n in a else d
CURL = opt("--curl", 18.0); WRAP = opt("--wrap", 0.0); ONLY = [int(x) for x in opt("--keys", "").split(",") if x]
bpy.ops.wm.open_mainfile(filepath=a[0]); C = json.load(open(a[1]))
mesh = bpy.data.objects["Lion"]; rig = bpy.data.objects["LionRig"]; scn = bpy.context.scene; T = ["tail_" + x for x in "abcde"]; M = rig.matrix_world
TROOT = sorted(b.name for b in rig.data.bones if b.name.startswith("tail_r")); gi = {mesh.vertex_groups[t].index: t for t in T}; ids = {t: [] for t in T}; rad = {t: [] for t in T}
for v in mesh.data.vertices:
    g = max(v.groups, key=lambda g: g.weight)
    if g.group in gi:
        t = gi[g.group]; b = rig.data.bones[t]; ax = (b.tail_local - b.head_local).normalized(); d = v.co - b.head_local
        ids[t].append(v.index); rad[t].append((d - ax * d.dot(ax)).length)
R = {t: float(np.percentile(rad[t], 85)) for t in T}                              # half thickness, the fur tips aside
buf = np.empty(len(mesh.data.vertices) * 3, np.float32)
def lows():
    bpy.context.view_layer.update(); mesh.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.vertices.foreach_get("co", buf); z = buf.reshape(-1, 3)[:, 2]
    return [round(float(z[ids[t]].min()) * 100) for t in T]
def q(pb, ax, d): return Quaternion(pb.bone.matrix_local.to_3x3().inverted() @ Vector(ax), math.radians(d))
print("TAIL half thickness (m):", {t: round(v, 3) for t, v in R.items()})
BODY = opt("--body", 0.22)                                                       # half the width of rump and folded hind legs
# All bones are solved TOGETHER. Bone by bone each one took whatever turn suited it and the next had to undo it: 60 degree kinks.
# The price is the squared turn of every joint (so a big bend is spread over them, and twist costs too), skin under the ground,
# distance from the ground, and where the tip points.
CH = TROOT + T; NR = len(TROOT); seg = [np.array(rig.data.bones[n].tail_local - rig.data.bones[n].head_local) for n in CH]
RH = [min(0.12, R["tail_a"])] * NR + [R[t] - 0.02 for t in T]
def rv(w):                                                                       # rotation matrix of a rotation vector
    th = float(np.linalg.norm(w))
    if th < 1e-9: return np.eye(3)
    x, y, z = w / th; K_ = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]]); return np.eye(3) + math.sin(th) * K_ + (1 - math.cos(th)) * K_ @ K_
def place(F, h0, w):
    """w: one rotation vector per joint of the chain (the helpers and tail_a have the same one) -> ends of the bones"""
    A_, e, out_ = F.copy(), np.array(h0), []
    for n in range(len(CH)): A_ = A_ @ rv(w[max(0, n - NR)] if n > NR else w[0]); e = e + A_ @ seg[n]; out_.append(e)
    return np.array(out_), A_
def price(x, F, h0, az, tip):
    w = x.reshape(5, 3); e, A_ = place(F, h0, w); c = (NR + 1) * float(w[0] @ w[0]) + float((w[1:] ** 2).sum())
    for n in range(len(CH)): d = e[n][2] - RH[n]; c += (500.0 if d < 0 else 60.0 * (n >= NR)) * d * d
    for n in range(len(CH)):                                                     # the rump and the folded legs are in the way: round them, not through them
        d = min(e[n][0] - (h0[0] - 0.02 - 0.5 * RH[n] * (n >= NR)), BODY + RH[n] - abs(e[n][1]))
        if d > 0: c += 400.0 * d * d
    v = e[-1] - e[-2]; off = (math.atan2(v[1], -v[0]) - az + math.pi) % (2 * math.pi) - math.pi; return c + tip * off * off
# Every key goes on from the key before it (and pays a little for moving away from it). Solved afresh, two neighbours can turn
# the root opposite ways round to nearly the same pose, and between them the tail wrings itself. --from other_clip.json: the
# first key takes the last key's tail of that clip as it is (lying down starts where sitting down ended).
w0 = None; FROM = opt("--from", ""); given = None
if FROM: given = np.radians(np.array(max((k for k in json.load(open(FROM))["keys"] if "tail_rot" in k), key=lambda k: k["f"])["tail_rot"], float)); given[0] /= NR + 1; given = given.reshape(15)
for k in sorted(C["keys"], key=lambda k: k["f"]):
    cu = k.pop("curl", 1.0)
    if "body" not in k or (ONLY and k["f"] not in ONLY): continue
    scn.frame_set(k["f"]); before = lows(); act = rig.animation_data.action; rig.animation_data.action = None; bpy.context.view_layer.update()
    par = rig.pose.bones[CH[0]].parent; F = np.array((M @ par.matrix).to_3x3() @ par.bone.matrix_local.to_3x3().inverted()); h0 = np.array(M @ rig.pose.bones[CH[0]].head); az = math.radians((WRAP + 4 * CURL) * cu)
    best = None; cost = (lambda x: price(x, F, h0, az, 1.5)) if w0 is None else (lambda x, p_=w0: price(x, F, h0, az, 1.5) + 0.6 * float(((x - p_) ** 2).sum()))
    for st in [given] if given is not None else [w0] if w0 is not None else [np.concatenate([[0, math.radians(q_) / (NR + 1), 0], np.zeros(12)]) for q_ in (20, 70, 120)]:
        x = st.copy(); c = cost(x); step = 0.2 if given is None else 0.0
        while step > 0.002:                                                       # pattern search: 15 numbers, a few thousand cheap tries
            got = False
            for n in range(15):
                for sg in (1, -1):
                    y = x.copy(); y[n] += sg * step; cy = cost(y)
                    if cy < c - 1e-7: x, c, got = y, cy, True; break
            if not got: step *= 0.5
        if best is None or c < best[0]: best = (c, x)
    given = None; w0 = best[1]; w = w0.reshape(5, 3); rot = []
    for n, b in enumerate(CH):
        v = Vector(w[0] if n <= NR else w[n - NR]); qn = Quaternion(v.normalized(), v.length) if v.length > 1e-9 else Quaternion(); r = rig.data.bones[b].matrix_local.to_quaternion(); rig.pose.bones[b].rotation_quaternion = r.inverted() @ qn @ r
    for n in range(5): rot.append([round(math.degrees(v) * ((NR + 1) if n == 0 else 1), 1) for v in w[n]])
    k.pop("tail", None); k.pop("tail_yaw", None); k["tail_rot"] = rot
    print("TAIL f%d turn per joint (deg) %s | lowest skin (cm) %s -> %s" % (k["f"], [round(math.degrees(float(np.linalg.norm(v)))) for v in w], before, lows())); rig.animation_data.action = act
json.dump(C, open(a[2], "w"), indent=1)
