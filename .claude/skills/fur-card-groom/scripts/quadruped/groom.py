"""Hair-card fur on a RIGGED quadruped (quadruped-walk skill: mesh "Lion", armature "LionRig", facing +X, Z up, nose at
x = +1, tail tip at x = -1, feet on z = 0, left = +Y). The monkey's 02_groom.py placed regions by hand-measured
positions; here they come from the skin weights, so the same script works on any animal the skill rigged.

  blender --background --factory-startup --python groom.py -- rig.blend params.json out_dir version [--save]

Writes out_dir/renders/<version>_{q,side,front,back,head,rim,guides}.png and <version>_sheet.png, out_dir/<version>.json
(numbers), out_dir/fur_<version>.blend (the rig with the fur). --save also writes the fur into rig.blend itself.

What it makes (the technique of the blue monkey, M:/Menaworks/Transfer/Groom_Notes):
  - regions from the weights: head (head, ears), neck, trunk (hips, spine), belly / chest (trunk by normal), limbs,
    paws (the last two bones of each leg), tail
  - flow from the bones: trunk, neck and head fur runs tailward (against the bone), limbs and tail run toward their tip
    (with the bone), plus "droop" (downward on the sides); laid on the surface and smoothed
  - opaque cards (7 vertices, 5 triangles), rooted by Poisson spacing, walked along the surface, a third of them with a
    thin second blade, and wide pointed clumps where "puff" is high
  - normals: 60 % the smoothed body normal at the root, 40 % at the point (the soft single-volume look)
  - vertex colour RGB = fur colour (darker root, lighter tip), A = 0 at the root, 1 at the tip (back-light thinness)
  - every card follows the skin weights of its root, so it moves with the rig (Armature modifier on LionRig)
  - the body gets the root colour (gaps read as fur, not skin) and its own smoothed normals in "fur_n"

params.json (any key may be left out; lengths in the rig's units, the animal is 2 long):
  {"length": {"head": .05, "neck": .09, "trunk": .08, "belly": .06, "chest": .09, "limb": .04, "paw": .02, "tail": .12},
   "puff":   {"head": .5, "neck": .8, "trunk": .3, "belly": .3, "chest": .9, "limb": .1, "paw": 0, "tail": .9},
   "droop":  {"trunk": .45, "neck": .3, "tail": .2},
   "lift": .16,                      # how far a blade rises from the skin before it lies down (0.14-0.30 worked)
   "width": .34,                     # blade width / length (0.50 looked like leaves)
   "density": 1.0,                   # more = closer roots
   "color":  {"base": "#c8642a", "head": "#c8642a", "belly": "#efe6d8", "chest": "#f2ece2", "limb": "#3a2a22",
              "paw": "#2a201c", "tail": "#c0602a", "tail_tip": "#f4efe6", "back": "#b45a26"},
   "tail_tip": .25,                  # the last share of the tail that takes tail_tip
   "color_from": "body",             # "body" (default when the body has an "albedo" colour, body_color.py) or "regions"
   "color_over": {"paw": "#2a201c"}, # region colours laid over the body's colour (optional)
   "bare": [{"at": [x, y, z], "r": .04}],   # spheres with no fur (nose, eyes, pads); mirrored to the other side
   "bare_below": .015,               # no fur below this height (paw soles)
   "normal_body": .9, "root_dark": .9, "tip_light": 1.02, "jitter": .02,   # softness (monkey: .6 / .80 / 1.04 / .05)
   "tip_round": .5, "clump_gather": .3, "clump_width": .8,              # blunter tips, looser clumps (monkey: 0 / .62 / 1)
   "width_by": {"tail": .2}, "density_by": {"tail": 1.8},              # per region: a tail of thin, close blades reads soft
   "seed": 7}
"""
import bpy, sys, os, json, math
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

a = sys.argv[sys.argv.index("--") + 1:]
RIG, PARAMS, OUT, VER = a[:4]; SAVE = "--save" in a
P = json.load(open(PARAMS, encoding="utf-8")) if os.path.isfile(PARAMS) else {}
os.makedirs(os.path.join(OUT, "renders"), exist_ok=True)
rng = np.random.default_rng(int(P.get("seed", 7)))
bpy.ops.wm.open_mainfile(filepath=RIG)
body = bpy.data.objects["Lion"]; rig = bpy.data.objects["LionRig"]; me = body.data
for o in [o for o in bpy.data.objects if o.get("fur") or o.get("fur_src") or o.get("lod") is not None]:
    bpy.data.objects.remove(o)                                 # a groom made before is replaced: its full coat, LODs and guides
if rig.animation_data:
    rig.animation_data.action = None
for pb in rig.pose.bones:
    pb.location = (0, 0, 0); pb.rotation_quaternion = (1, 0, 0, 0); pb.rotation_euler = (0, 0, 0); pb.scale = (1, 1, 1)
bpy.context.view_layer.update()

norm = lambda x: x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)
ss = lambda lo, hi, x: (lambda t: t * t * (3 - 2 * t))(np.clip((x - lo) / (hi - lo), 0, 1))
M = np.array(body.matrix_world)
v = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", v); v = v.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
nv = len(v)
me.calc_loop_triangles()
F = np.empty(len(me.loop_triangles) * 3, int); me.loop_triangles.foreach_get("vertices", F); F = F.reshape(-1, 3)
E = np.empty(len(me.edges) * 2, int); me.edges.foreach_get("vertices", E); E = E.reshape(-1, 2)
fn = np.cross(v[F[:, 1]] - v[F[:, 0]], v[F[:, 2]] - v[F[:, 0]]); N = np.zeros((nv, 3))
for k in range(3): np.add.at(N, F[:, k], fn)
N = norm(N); deg = np.bincount(E.ravel(), minlength=nv)[:, None]


def smooth(x, n, unit=False):
    for _ in range(n):
        b = np.zeros_like(x); np.add.at(b, E[:, 0], x[E[:, 1]]); np.add.at(b, E[:, 1], x[E[:, 0]])
        x = .5 * x + .5 * b / np.maximum(deg, 1)
        if unit: x = norm(x)
    return x


SN = smooth(N, 60, True)

# ---- tuck thin flaps of the body back in. Tripo sculpts fur tufts into the mesh; a thin one stands out through the
# cards (fox1: the cheek tufts, seen from behind). A flap is thinner than "thin" (a ray straight in, or no
# hit at all: an open sheet) and stands more than "above" outside the body smoothed 25 times; it is pulled back to "keep"
# above it. Only on the "bones" (default the head) and never the ears: the same on the whole body (fox1 v13/v14) flattened
# the chest ruff and thinned the tail, whose sculpted volume the coat needs.
TK = {"thin": .02, "above": .006, "keep": .004, "bones": ["head"]}; TK.update(P.get("tuck", {}))
TUCKED = 0
if TK.get("on", True):
    _bv = BVHTree.FromPolygons(v.tolist(), F.tolist()); th = np.full(nv, 9.)
    for i in range(nv):
        h_ = _bv.ray_cast(Vector(v[i] - N[i] * 1e-4), Vector(-N[i]), .2)
        if h_[0] is not None: th[i] = h_[3]
    _ear = np.zeros(nv); _in = np.zeros(nv); _tot = np.zeros(nv)
    for vx in me.vertices:
        for g in vx.groups:
            gn = body.vertex_groups[g.group].name; _tot[vx.index] += g.weight
            if gn.startswith("ear_"): _ear[vx.index] += g.weight
            if any(gn == b or gn.startswith(b + "_") for b in TK["bones"]): _in[vx.index] += g.weight
    _ear /= np.maximum(_tot, 1e-9); _in /= np.maximum(_tot, 1e-9)
    _vs = smooth(v.copy(), 25); _d = ((v - _vs) * SN).sum(1)
    # no hit going in = an open sheet (a sculpted tuft is often one): thin as well (fox1: the cheek tufts were all open)
    flap = (((th < TK["thin"]) | (th > 1)) & (_d > TK["above"]) & (_ear < .3) & (_in > .3)).astype(float)
    fl = np.clip(smooth(flap[:, None], 2)[:, 0] * 2, 0, 1) * (_ear < .3)   # a little around them too, so no step is left
    mv = SN * (np.maximum(_d - TK["keep"], 0) * fl)[:, None]
    if fl.any():
        v = v - mv; TUCKED = int((flap > 0).sum())
        loc = (v - M[:3, 3]) @ np.linalg.inv(M[:3, :3]).T; me.vertices.foreach_set("co", loc.ravel()); me.update()
        fn = np.cross(v[F[:, 1]] - v[F[:, 0]], v[F[:, 2]] - v[F[:, 0]]); N = np.zeros((nv, 3))
        for k in range(3): np.add.at(N, F[:, k], fn)
        N = norm(N); SN = smooth(N, 60, True)
print("FUR tucked", TUCKED, "flap vertices")
X, Y, Z = v.T

# ---- skin weights -> regions and flow
names = [g.name for g in body.vertex_groups]; gi = {n: i for i, n in enumerate(names)}
W = np.zeros((nv, len(names)))
for vx in me.vertices:
    for g in vx.groups:
        W[vx.index, g.group] = g.weight
W /= np.maximum(W.sum(1, keepdims=True), 1e-9)
def grp(pred): return W[:, [i for n, i in gi.items() if pred(n)]].sum(1) if any(pred(n) for n in gi) else np.zeros(nv)
head = grp(lambda n: n == "head" or n.startswith("ear_"))
neck = grp(lambda n: n.startswith("neck"))
trunk = grp(lambda n: n in ("hips", "spine_a", "spine_b", "spine_c"))
paw = grp(lambda n: n.endswith(("_c", "_d", "_finger")) and n.startswith(("arm_", "leg_")))
limb = grp(lambda n: n.startswith(("arm_", "leg_"))) - paw
tail = grp(lambda n: n.startswith("tail_"))
down = ss(.15, .7, -SN[:, 2]); fwd = ss(.1, .6, SN[:, 0])
belly = trunk * down; chest = (neck + grp(lambda n: n == "spine_c")) * fwd * (1 - down * .5)
back = np.clip(trunk - belly, 0, 1)
R = {"head": head, "neck": neck, "trunk": back, "belly": belly, "chest": chest, "limb": limb, "paw": paw, "tail": tail}
Rs = {k: smooth(x[:, None], 4)[:, 0] for k, x in R.items()}
tot = np.maximum(sum(Rs.values()), 1e-6)
Rn = {k: x / tot for k, x in Rs.items()}                       # shares that add up to 1 per vertex

rest = {b.name: (np.array(b.head_local), np.array(b.tail_local)) for b in rig.data.bones}
RM = np.array(rig.matrix_world)
D = np.zeros((nv, 3))
# an ear's weights reach onto the skull around its base: there the fur must run back like the head's, not up toward the ear
# tip (fox1: 733 vertices at 2-50 % ear weight; the cards stood up behind the ears and showed their dark roots). The ear's
# own direction takes over only where the ear weight passes 50 %; below that its share follows the head.
EARW = grp(lambda n: n.startswith("ear_")); EARF = ss(.5, .85, EARW)[:, None]
for n, i in gi.items():
    if n not in rest: continue
    h, t = rest[n]; d = norm((t - h) @ RM[:3, :3].T)
    if n in ("hips", "spine_a", "spine_b", "spine_c", "head") or n.startswith("neck"):
        d = -d                                                 # trunk, neck and head fur runs toward the tail
    if n.startswith("ear_") and "head" in rest:
        hh, ht = rest["head"]; dh = -norm((ht - hh) @ RM[:3, :3].T)
        D += W[:, i:i + 1] * (EARF * d + (1 - EARF) * dh); continue
    D += W[:, i:i + 1] * d
dr = P.get("droop", {}); drp = sum(Rn[k] * float(dr.get(k, dflt)) for k, dflt in (("trunk", .45), ("neck", .3), ("tail", .15), ("chest", .5), ("belly", .2), ("head", .25)))
D = norm(D) + (drp * (1 - abs(SN[:, 2])))[:, None] * np.array([0, 0, -1.])
D = norm(D - N * (D * N).sum(1, keepdims=True)); D = smooth(D, 12); D = norm(D - N * (D * N).sum(1, keepdims=True))

# ---- length, puff, colour, bare
LD = {"head": .045, "neck": .09, "trunk": .075, "belly": .06, "chest": .09, "limb": .04, "paw": .018, "tail": .12}
PD = {"head": .4, "neck": .7, "trunk": .3, "belly": .25, "chest": .8, "limb": .1, "paw": 0., "tail": .9}
LD.update(P.get("length", {})); PD.update(P.get("puff", {}))
L = sum(Rn[k] * float(LD[k]) for k in Rn); PUFF = np.clip(sum(Rn[k] * float(PD[k]) for k in Rn), 0, 1)
hexc = lambda s: np.array([int(s.lstrip("#")[i:i + 2], 16) / 255. for i in (0, 2, 4)])
CD = {"base": "#b8683a"}; CD.update(P.get("color", {}))
base = hexc(CD["base"]); C = np.tile(base, (nv, 1))
for k in ("head", "neck", "trunk", "belly", "chest", "limb", "paw", "tail"):
    key = "back" if k == "trunk" and "back" in CD else k
    if key in CD: C = C * (1 - Rn[k][:, None]) + hexc(CD[key]) * Rn[k][:, None]
if "tail_tip" in CD:                                           # the end of the tail, measured along it
    tx = X[tail > .5]; t0 = tx.min() if len(tx) else -1; t1 = tx.max() if len(tx) else -.4
    tt = float(P.get("tail_tip", .25)); tip = tail * (1 - ss(t0 + (t1 - t0) * tt * .6, t0 + (t1 - t0) * tt, X))
    C = C * (1 - tip[:, None]) + hexc(CD["tail_tip"]) * tip[:, None]
C = smooth(C, 6)
CFROM = "regions"
if "albedo" in me.color_attributes:
    # body_color.py writes the body's colour as a colour attribute; it is kept as a plain vector attribute instead, so that
    # the FBX (and Unity) get only "Col", the fur's root colour under the cards (a bright albedo there speckles the coat)
    _a = np.empty(nv * 4, np.float32); me.color_attributes["albedo"].data.foreach_get("color", _a)
    me.color_attributes.remove(me.color_attributes["albedo"])
    if "albedo" in me.attributes: me.attributes.remove(me.attributes["albedo"])
    _v = me.attributes.new("albedo", "FLOAT_VECTOR", "POINT"); _v.data.foreach_set("vector", _a.reshape(-1, 4)[:, :3].ravel())
if "albedo" in me.attributes and me.attributes["albedo"].data_type == "FLOAT_VECTOR" and P.get("color_from", "body") == "body":
    # the body's own colour (Tripo's unlit texture on this body), smoothed a little so single texels do not speckle the
    # coat; region colours stay only where the params name them on top ("color_over")
    alb = np.empty(nv * 3, np.float32); me.attributes["albedo"].data.foreach_get("vector", alb); alb = alb.reshape(-1, 3).astype(float)
    over = P.get("color_over", {})
    Cb = smooth(alb, 3)
    for k, hx in over.items():
        if k in Rn: Cb = Cb * (1 - Rn[k][:, None]) + hexc(hx) * Rn[k][:, None]
    C = Cb; CFROM = "body"
print("FUR colours from", CFROM)
bare = np.zeros(nv)
for s in P.get("bare", []):
    c = np.array(s["at"], float); r = float(s.get("r", .03))
    for sg in (1, -1):
        cc = c * [1, sg, 1]; bare = np.maximum(bare, 1 - ss(r * .7, r, np.linalg.norm(v - cc, axis=1)))
bare = np.maximum(bare, 1 - ss(float(P.get("bare_below", .015)), float(P.get("bare_below", .015)) + .02, Z))
bare = np.clip(smooth(bare[:, None], 3)[:, 0], 0, 1)
L = L * (1 - .8 * bare); L *= 1 + .15 * PUFF

# ---- roots: Poisson spacing over the whole surface (both sides: a rigged mesh is not exactly symmetric)
bvh = BVHTree.FromPolygons(v.tolist(), F.tolist())
tri = v[F]; area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1) / 2
n = int(min(400000, area.sum() * 60000 * float(P.get("density", 1.)))); fi = rng.choice(len(F), n, p=area / area.sum())
r = rng.random((n, 2)); sq = np.sqrt(r[:, 0]); B = np.stack([1 - sq, sq * (1 - r[:, 1]), sq * r[:, 1]], 1)
at = lambda x: (x[F[fi]] * (B[..., None] if x.ndim > 1 else B)).sum(1)
PP, PL, PB, PU, PC, PSN = at(v), at(L), at(bare), at(PUFF), at(C), norm(at(SN))
PW = (W[F[fi]] * B[..., None]).sum(1)                         # the skin weights at each root
dens = float(P.get("density", 1.))


def poisson(rad):
    cell = float(np.max(rad)) * 1.01; grid = {}; keep = []
    for i in range(n):
        if PB[i] > .5: continue
        q = PP[i]; k = tuple((q // cell).astype(int)); hit = False
        for x in (-1, 0, 1):
            for y in (-1, 0, 1):
                for z in (-1, 0, 1):
                    for j in grid.get((k[0] + x, k[1] + y, k[2] + z), ()):
                        if ((PP[j] - q) ** 2).sum() < rad[i] ** 2: hit = True; break
                    if hit: break
                if hit: break
            if hit: break
        if not hit: grid.setdefault(k, []).append(i); keep.append(i)
    return keep


def near(q):
    h = bvh.find_nearest(Vector(q)); f = F[h[2]]; t = np.array(h[0])
    d = 1 / np.maximum(np.linalg.norm(v[f] - t, axis=1), 1e-5); d /= d.sum(); return t, f, d


def spine(root, length, ang, lift, seg, dome=0.):
    cur = root; pts = []
    for k in range(seg + 1):
        t, f, d = near(cur); nn = norm(d @ N[f]); dd = d @ D[f]; dd = norm(dd - nn * (dd @ nn)); sd = np.cross(nn, dd)
        dd = dd * math.cos(ang) + sd * math.sin(ang); sd = np.cross(nn, dd); u = k / seg
        pts.append((t + nn * (length * (lift * u ** 1.3) + dome * (1 - (1 - u) ** 2.4) - .003 * (k == 0)), nn, sd, norm(d @ SN[f])))
        cur = t + dd * length / seg
    return pts


V = []; NN = []; CC = []; TT = []; UV = []; OWN = []
SOFT_N = float(P.get("normal_body", .9))        # share of the smoothed body normal at the root (monkey: .6); more = softer
ROOT, TIP = float(P.get("root_dark", .9)), float(P.get("tip_light", 1.02))   # root-to-tip shade (monkey .80 / 1.04: noisy)
JIT = float(P.get("jitter", .02))                 # colour difference between neighbouring cards (monkey .05: speckled)
TIPR = float(P.get("tip_round", .5))              # 0 = a long needle tip (monkey); 1 = a short, wide, blunt end
GATHER = float(P.get("clump_gather", .3))         # how far a clump's blades lean together at the tips (monkey .62: star spikes)
CLW = float(P.get("clump_width", .8))             # clump blade width against the monkey's
def blade(ri, root, length, width, ang, lift, col, sm, dome=0., prof=(.75, 1., .62, 0.), lo=None, hi=None):
    lo = ROOT if lo is None else lo; hi = TIP if hi is None else hi
    sp = spine(root, length, ang, lift, 3, dome); b = len(V)
    if TIPR > 0:          # the tip comes back toward the last pair, which widens: a blunt end instead of a needle
        q2, q3 = sp[2][0], sp[3][0]; sp[3] = (q3 + (q2 - q3) * .6 * TIPR,) + sp[3][1:]
        prof = (prof[0], prof[1], prof[2] + (1 - prof[2]) * .5 * TIPR, 0.)
    for k, (q, nn, sd, sn) in enumerate(sp):
        u = k / 3; hw = width * prof[k] / 2; cl = np.clip(col * (lo + (hi - lo) * u), 0, 1); nrm = norm(SOFT_N * sm + (1 - SOFT_N) * sn)
        for e in ((-1, 1) if k < 3 else (0,)):
            V.append(q + sd * hw * e - nn * hw * .35 * abs(e)); NN.append(nrm); CC.append((*cl, u)); UV.append((e * .5 + .5, u)); OWN.append(ri)
    for k in range(2):
        x = b + 2 * k; TT.extend([(x, x + 1, x + 3), (x, x + 3, x + 2)])
    TT.append((b + 4, b + 5, b + 6))


WID = float(P.get("width", .34)); LIFT = float(P.get("lift", .16))
WB = P.get("width_by", {}); DB = P.get("density_by", {})          # per region: blade width, root closeness (e.g. a soft tail)
PWID = at(sum(Rn[k] * float(WB.get(k, WID)) for k in Rn)); PDEN = at(sum(Rn[k] * float(DB.get(k, 1.)) for k in Rn))
keep = poisson(np.clip(PL * .25, .011, .022) * (1 + .25 * PU) / np.sqrt(dens * PDEN)); print("FUR roots", len(keep))
for i in keep:
    l = PL[i] * rng.uniform(.8, 1.2); col = PC[i] * rng.uniform(1 - JIT, 1 + JIT); lf = LIFT * rng.uniform(.65, 1.35); dm = .03 * PU[i] * l / .07
    blade(i, PP[i], l * 1.1, l * PWID[i], rng.normal(0, .12), lf, col, PSN[i], dm)
    if rng.random() < .30: blade(i, PP[i], l * 1.25, l * PWID[i] / 2, rng.choice([-1, 1]) * rng.uniform(.2, .38), lf * 1.15, col * 1.05, PSN[i], dm)
big = [i for i in poisson((.047 - .009 * PU) / math.sqrt(dens)) if PU[i] > .36]; print("FUR clumps", len(big))
for i in big:
    l = PL[i] * (1.1 + .4 * PU[i]) * rng.uniform(.85, 1.15); Wd = l * .62; a0 = rng.normal(0, .14); lf = LIFT * rng.uniform(.4, .9)
    dm = .048 * PU[i] * rng.uniform(.88, 1.12) * l / .07
    _, nn0, sd0, _ = spine(PP[i], l, a0, 0, 1)[0]; col = PC[i] * rng.uniform(1 - 1.5 * JIT, 1 + 1.5 * JIT)
    for off in (-.5, 0, .5):
        o_ = off * Wd; k = 1 - .40 * abs(off)
        blade(i, PP[i] + sd0 * o_, l * k, l * (.40 if off else .52) * CLW * PWID[i] / WID, a0 - math.atan2(o_ * GATHER, l * k), lf * (1 if off else 1.2),
              col * (1.0 if off else 1.04), PSN[i], dm * (1 if off else 1.06), (.8, 1., .80, 0.), ROOT - .1, TIP + .03)
V = np.array(V); NN = np.array(NN); CC = np.array(CC); TT = np.array(TT); UV = np.array(UV); OWN = np.array(OWN)
fm = bpy.data.meshes.new("Fur"); fm.from_pydata(V.tolist(), [], TT.tolist()); fo = bpy.data.objects.new("Fur", fm)
bpy.context.scene.collection.objects.link(fo); fo["fur"] = 1
print("FUR cards", len(V) // 7, "tris", len(TT), "verts", len(V))
ul = fm.uv_layers.new(name="UVMap"); ul.data.foreach_set("uv", UV[TT.ravel()].ravel())


def vcol(m, c):
    if "Col" in m.color_attributes: m.color_attributes.remove(m.color_attributes["Col"])     # "albedo" (the body's colour) stays
    x = m.color_attributes.new("Col", "BYTE_COLOR", "POINT"); x.data.foreach_set("color_srgb", np.clip(c, 0, 1).astype(np.float32).ravel())
    m.color_attributes.active_color = x


def vecattr(m, name, x):
    if name in m.attributes: m.attributes.remove(m.attributes[name])
    y = m.attributes.new(name, "FLOAT_VECTOR", "POINT"); y.data.foreach_set("vector", x.astype(np.float32).ravel())


vcol(fm, CC); vecattr(fm, "fur_n", NN); fm.polygons.foreach_set("use_smooth", [True] * len(TT)); fm.normals_split_custom_set_from_vertices(NN.tolist())
# skin: every vertex of a card takes the weights of its root
groups = [fo.vertex_groups.new(name=n_) for n_ in names]
order = np.argsort(OWN, kind="stable"); starts = np.r_[0, np.nonzero(np.diff(OWN[order]))[0] + 1, len(OWN)]
for a_, b_ in zip(starts[:-1], starts[1:]):
    idx = order[a_:b_].tolist(); w = PW[OWN[order[a_]]]
    for gidx in np.nonzero(w > 1e-3)[0]:
        groups[gidx].add(idx, float(w[gidx]), "REPLACE")
fo.parent = rig; fo.matrix_parent_inverse = rig.matrix_world.inverted()
mod = fo.modifiers.new("Armature", "ARMATURE"); mod.object = rig
BC = C * .80; skin = np.tile(np.array(P.get("skin", [.28, .22, .2])), (nv, 1)); BC = BC * (1 - bare[:, None]) + skin * bare[:, None]
vcol(me, np.c_[BC, np.zeros(nv)]); BN = norm(SN * (1 - bare[:, None]) + N * bare[:, None]); vecattr(me, "fur_n", BN)

# ---- guides (coloured like the guide sheet) for the check pictures
gk = poisson(np.full(n, .038 / math.sqrt(dens)))
pal = dict(head=(1, .4, 0), neck=(1, .9, 0), trunk=(0, .8, 1), belly=(0, .9, .1), limb=(.9, 0, .9), tail=(.9, 0, .05))
gc = bpy.data.curves.new("FurGuides", "CURVE"); gc.dimensions = "3D"; gc.bevel_depth = .0018
mats = {k: bpy.data.materials.new("guide_" + k) for k in pal}
for k, x in pal.items(): mats[k].diffuse_color = (*x, 1); gc.materials.append(mats[k])
RR = np.stack([at(Rn["head"]), at(Rn["neck"] + Rn["chest"]), at(Rn["trunk"]), at(Rn["belly"]), at(Rn["limb"] + Rn["paw"]), at(Rn["tail"])], 1)
for i in gk:
    sp = [s[0] for s in spine(PP[i], PL[i] * 1.1, 0, .35, 4)]; s = gc.splines.new("POLY"); s.points.add(4)
    s.points.foreach_set("co", np.array([(*q, 1) for q in sp]).ravel()); s.material_index = int(RR[i].argmax())
go = bpy.data.objects.new("FurGuides", gc); bpy.context.scene.collection.objects.link(go); go["fur"] = 1; go.hide_render = True
print("FUR guides", len(gk))

# ---- preview material: the Unity shader's maths (wrap diffuse + back light through thin tips), emission in EEVEE
mt = bpy.data.materials.new("Fur_Preview"); mt.use_nodes = True; nt = mt.node_tree; nt.nodes.clear(); nd = nt.nodes.new; lk = nt.links.new
A = nd("ShaderNodeAttribute"); A.attribute_name = "Col"; NA = nd("ShaderNodeAttribute"); NA.attribute_name = "fur_n"; G = nd("ShaderNodeNewGeometry")
sun = nd("ShaderNodeCombineXYZ"); sun.name = "SUN"
def vm(op, x, y=None):
    q = nd("ShaderNodeVectorMath"); q.operation = op
    for i, z in enumerate((x, y)):
        if z is None: continue
        if isinstance(z, tuple): q.inputs[i].default_value = z
        else: lk(z, q.inputs[i])
    return q.outputs["Value" if op == "DOT_PRODUCT" else "Vector"]
def mm(op, x, y=0, cl=False):
    q = nd("ShaderNodeMath"); q.operation = op; q.use_clamp = cl
    for i, z in enumerate((x, y)):
        if isinstance(z, (int, float)): q.inputs[i].default_value = z
        else: lk(z, q.inputs[i])
    return q.outputs[0]
def sc(vec, f):
    q = nd("ShaderNodeVectorMath"); q.operation = "SCALE"
    if isinstance(vec, tuple): q.inputs[0].default_value = vec
    else: lk(vec, q.inputs[0])
    lk(f, q.inputs["Scale"]); return q.outputs[0]
nl = vm("DOT_PRODUCT", NA.outputs["Vector"], sun.outputs[0]); dif = mm("DIVIDE", mm("ADD", nl, .35), 1.35, True)
sz = nd("ShaderNodeSeparateXYZ"); lk(NA.outputs["Vector"], sz.inputs[0]); up = mm("ADD", mm("MULTIPLY", sz.outputs[2], .5), .5)
amb = vm("ADD", sc((.26, .28, .32), up), (.20, .19, .22)); lit = vm("ADD", amb, sc((.86, .80, .74), dif))
nv_ = vm("DOT_PRODUCT", NA.outputs["Vector"], G.outputs["Incoming"]); rim = mm("POWER", mm("SUBTRACT", 1, mm("ABSOLUTE", nv_), True), 2.5)
bk = mm("POWER", mm("MULTIPLY", vm("DOT_PRODUCT", G.outputs["Incoming"], sun.outputs[0]), -1, True), 2.0)
sss = mm("MULTIPLY", mm("MULTIPLY", rim, mm("ADD", mm("MULTIPLY", bk, 2.6), .12)), A.outputs["Alpha"])
ssc = tuple(np.clip(np.array(P.get("subsurface", list(np.clip(base * 1.5 + .15, 0, 1)))), 0, 1))
fin = vm("ADD", vm("MULTIPLY", A.outputs["Color"], lit), sc(ssc, sss))
em = nd("ShaderNodeEmission"); lk(fin, em.inputs[0]); om = nd("ShaderNodeOutputMaterial"); lk(em.outputs[0], om.inputs[0])
fm.materials.append(mt)
body_mats = [m for m in me.materials]
me.materials.clear(); me.materials.append(mt)

# ---- renders
s = bpy.context.scene; s.render.engine = "BLENDER_EEVEE"; s.view_settings.view_transform = "Standard"
s.render.image_settings.file_format = "PNG"; s.render.image_settings.color_mode = "RGBA"
s.render.resolution_x, s.render.resolution_y = 1200, 900
wd = bpy.data.worlds.new("w"); s.world = wd; wd.use_nodes = True; wd.node_tree.nodes["Background"].inputs[0].default_value = (.80, .81, .84, 1)
cam = bpy.data.cameras.new("c"); cam.type = "ORTHO"; co = bpy.data.objects.new("c", cam); s.collection.objects.link(co); s.camera = co
lo, hi = v.min(0), v.max(0); mid = (lo + hi) / 2; size = float((hi - lo).max())
def shot(name, dr, scale, tgt=None, sd=(.45, .55, .75)):
    q = norm(np.array(sd, float)); [setattr(sun.inputs[i], "default_value", float(q[i])) for i in range(3)]
    dv = Vector(dr).normalized(); cam.ortho_scale = scale; co.location = Vector(tgt if tgt is not None else mid) + dv * 6
    co.rotation_euler = dv.to_track_quat("Z", "Y").to_euler(); s.render.filepath = os.path.join(OUT, "renders", "%s_%s.png" % (VER, name))
    bpy.ops.render.render(write_still=True)
hd = v[head > .5].mean(0) if (head > .5).any() else mid
shot("q", (1, -.75, .3), size * 1.15); shot("side", (0, -1, 0), size * 1.1); shot("front", (1, 0, 0), size * .95); shot("back", (-1, 0, .25), size * .95, sd=(-.5, .5, .75))
shot("head", (1, -.7, .15), size * .35, hd); shot("rim", (0, -1, .05), size * 1.1, sd=(.2, 1, .45))
shot("nape", (-1, -.25, .55), size * .3, hd, sd=(-.3, .6, .75))      # behind the ears: where the ear flow meets the head
fo.hide_render = True; go.hide_render = False; s.render.engine = "BLENDER_WORKBENCH"; s.display.shading.color_type = "MATERIAL"; mt.diffuse_color = (.35, .35, .37, 1)
shot("guides", (1, -.75, .3), size * 1.15)
go.hide_render = True; fo.hide_render = False; bpy.data.objects.remove(co); s.render.engine = "BLENDER_EEVEE"
for i, x in enumerate(norm(np.array([.45, .55, .75]))): sun.inputs[i].default_value = float(x)

# ---- one sheet of the pictures (numpy, no ImageMagick)
def load(p):
    im = bpy.data.images.load(p); w, h = im.size; x = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(x); bpy.data.images.remove(im)
    return x.reshape(h, w, 4)
tiles = [load(os.path.join(OUT, "renders", "%s_%s.png" % (VER, k))) for k in ("q", "side", "front", "back", "head", "rim", "guides", "nape")]
h, w = tiles[0].shape[:2]; sheet = np.ones((h * 4, w * 2, 4), np.float32)
for i, t in enumerate(tiles):
    r, c = 3 - i // 2, i % 2; sheet[r * h:(r + 1) * h, c * w:(c + 1) * w] = t
img = bpy.data.images.new("sheet", w * 2, h * 4); img.pixels.foreach_set(sheet.ravel()); img.filepath_raw = os.path.join(OUT, "renders", "%s_sheet.png" % VER)
img.file_format = "PNG"; img.save()

# ---- save: the rig with the fur (the body keeps its own materials for the clips; the preview material stays on the fur)
me.materials.clear()
for m in body_mats: me.materials.append(m)
go.hide_set(True)
rep = {"version": VER, "cards": len(V) // 7, "tris": int(len(TT)), "roots": len(keep), "clumps": len(big), "guides": len(gk),
       "bare_vertices": int((bare > .5).sum()), "body_vertices": nv, "tucked": TUCKED,
       "length_range": [round(float(L.min()), 4), round(float(L.max()), 4)],
       "regions": {k: int((Rn[k] > .5).sum()) for k in Rn}, "colours_from": CFROM, "params": P}
json.dump(rep, open(os.path.join(OUT, "%s.json" % VER), "w"), indent=1)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "fur_%s.blend" % VER), copy=True)
if SAVE:
    bpy.ops.wm.save_as_mainfile(filepath=RIG)
print("FUR DONE", json.dumps({k: rep[k] for k in ("cards", "tris", "roots", "clumps", "regions")}))
