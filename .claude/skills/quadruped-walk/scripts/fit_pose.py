"""Fit the key poses of a pose_clip.py clip to the reference silhouettes.

  blender --background --factory-startup --python fit_pose.py -- rig.blend clip.json calib.json out_clip.json
          [--legs] [--scap] [--lam 0.3] [--passes 3] [--first-free] [--fast 88,93,98] [--fixbody] [--only 61,71] [--eval]
          [--tracks 1.0]

For every key that has a "body", it moves the pelvis (x, z, pitch), the spine (a bend shared by the three bones and a
sag that turns the first and last against each other), the neck, the head, the tail (root angle + one curl for the
rest) and with --scap the shoulder blades, by small steps, and keeps whatever makes our outline overlap the reference
mask of that frame better (coordinate descent, three step sizes). With --legs it also fits the paws: a lifted paw may
move at most 5 cm and 20 degrees from where the clip put it, a paw within 6 cm of the ground is left alone (those are
the hand-read touch-down and lift-off paths), and a planted paw keeps its toes flat and only its pastern angle turns.

Each key is not fitted alone: every channel pays for leaving the straight line between its neighbouring keys
(--lam, 0 = off; --passes sweeps, because a key's price depends on its neighbours; --first-free runs the first sweep
without the price). Keys where the action really is that fast (--fast, the launch) pay a tenth. Without this the body
wanders 2-4 cm from key to key while the paws are planted, and neck, head and tail go back and forth wherever the
outline allows two trade-offs. A paw target the leg cannot reach costs overlap too, and so does turning the head away
from what the clip came in with (neck down + head up looks like neither moved).

--eval prints the overlap at each key and changes nothing. --fixbody keeps pelvis x / z / pitch as they are.

Tracked points: a camera's calib.json may have "tracks": "<tracks.json>" (track_points.py + track_run.py: spots on the
skin followed through the reference by a point tracker, each tied to one vertex of the mesh). Every try then also pays
--tracks (default 1.0) per metre that the posed mesh's vertices are, on average, away from their tracked pixels (each
point counts a fifth past 12 cm, so a track that slid onto another leg pulls the pose little, while a head that is
20 cm off is still pulled home). An outline says
where the animal's edge is but not which part is where inside it: neck down + head up fills the same outline as neither
moved, a tail in front of the body is invisible. A tracked spot on the muzzle or the tail says it directly. --tracks 0
turns it off; the FIT lines print the mean distance in cm either way.

Needs "masks" in calib.json (ref_masks.py). Our outline is made from the posed mesh's vertices at a quarter of the
reference's size, with no render, so one try takes a fraction of a second.

Why: reading twenty body poses off pictures by hand gave 0.63 overlap on the fox's pounce; a per-key search took it to
0.80 but left sinking paws and a wobbling body; the smoothing price and the paw rules took it to 0.82 and clean
(a second model's rework of this script, working from the first one's list of faults)."""
import bpy, sys, math, json, os
import numpy as np
from mathutils import Vector, Quaternion, Matrix

ARGS = sys.argv[sys.argv.index("--") + 1:]
rig_blend, CLIPP, K, OUT = ARGS[0], ARGS[1], json.load(open(ARGS[2])), ARGS[3]
CLIP = json.load(open(CLIPP))
ONLY = [int(x) for x in ARGS[ARGS.index("--only") + 1].split(",")] if "--only" in ARGS else None
LEGS = "--legs" in ARGS
def _opt(n, d): return type(d)(ARGS[ARGS.index(n) + 1]) if n in ARGS else d
LAM = _opt("--lam", 1.0)            # weight of the smoothness price (0 = the original per-key fit)
PASSES = _opt("--passes", 3)        # sweeps over the keys (each key's price depends on its neighbours)
FAST = [int(x) for x in _opt("--fast", "88,93,98,103").split(",")]   # keys where the action really is fast: 1/10 of the price
SCAP = "--scap" in ARGS             # also fit the shoulder blades (scap)
FIXBODY = "--fixbody" in ARGS       # keep body x / z / pitch as they are (fit only spine, neck, head, tail, scap)
TRW = _opt("--tracks", 1.0)         # price per metre of mean distance between tracked points and their vertices (0 = off)
bpy.ops.wm.open_mainfile(filepath=rig_blend)
rig = bpy.data.objects["LionRig"]; mesh = bpy.data.objects["Lion"]
if rig.animation_data: rig.animation_data.action = None
for pb in rig.pose.bones:
    pb.rotation_mode = "QUATERNION"; pb.rotation_quaternion = (1, 0, 0, 0); pb.location = (0, 0, 0)
KEYS = sorted(CLIP["keys"], key=lambda k: k["f"])
FOOT = {"arm_left": "arm_left_c", "arm_right": "arm_right_c", "leg_left": "leg_left_c", "leg_right": "leg_right_c"}
TOE = {"arm_left": "arm_left_finger", "arm_right": "arm_right_finger", "leg_left": "leg_left_d", "leg_right": "leg_right_d"}

def rot_y(v, deg):
    a = math.radians(deg); return Vector((v.x * math.cos(a) + v.z * math.sin(a), v.y, -v.x * math.sin(a) + v.z * math.cos(a)))
def curve(ks, s):                                          # the same curve as pose_clip.py
    if s <= ks[0][0]: return ks[0][1]
    if s >= ks[-1][0]: return ks[-1][1]
    n = len(ks)
    def tan(i):
        if i == 0 or i == n - 1: return 0.0
        if abs(ks[i][1] - ks[i - 1][1]) < 1e-9 or abs(ks[i + 1][1] - ks[i][1]) < 1e-9: return 0.0
        if (ks[i][1] - ks[i - 1][1]) * (ks[i + 1][1] - ks[i][1]) < 0: return 0.0
        return (ks[i + 1][1] - ks[i - 1][1]) / (ks[i + 1][0] - ks[i - 1][0])
    for i in range(n - 1):
        (x0, y0), (x1, y1) = ks[i], ks[i + 1]
        if s <= x1:
            h = x1 - x0; u = (s - x0) / h; m0, m1 = tan(i) * h, tan(i + 1) * h
            return (2 * u ** 3 - 3 * u ** 2 + 1) * y0 + (u ** 3 - 2 * u ** 2 + u) * m0 + (-2 * u ** 3 + 3 * u ** 2) * y1 + (u ** 3 - u ** 2) * m1
    return ks[-1][1]
def channels():
    CH = {}
    def put(name, f, v): CH.setdefault(name, []).append((float(f), float(v)))
    for k in KEYS:
        f = k["f"]
        for grp, limbs in (("arm", ("arm_left", "arm_right")), ("leg", ("leg_left", "leg_right"))):
            for limb in limbs:
                d = dict(k.get(grp, {})); d.update(k.get(limb, {}))
                if "tip" in d: put(limb + ".x", f, d["tip"][0]); put(limb + ".z", f, d["tip"][1])
                if "in" in d: put(limb + ".in", f, d["in"])
                if "paw" in d: put(limb + ".paw", f, d["paw"])
                if "toes" in d: put(limb + ".toes", f, d["toes"])
        if "side" in k:                                    # pose_clip.py's out-of-plane channels: posed as keyed (a turn round), never fitted
            for nm, v in zip(("sway", "yaw", "roll", "chest_yaw", "chest_roll"), k["side"]): put(nm, f, v)
        if "look" in k: put("look", f, k["look"])
        if "tail_yaw" in k:
            for nm, v in zip("abcde", k["tail_yaw"]): put("tail_yaw_" + nm, f, v)
    return CH
CH = channels()
def val(name, f, default=0.0): return curve(CH[name], f) if name in CH else default

scn = bpy.context.scene
ball = {}; joint = {}
for limb, bn in FOOT.items():
    pb = rig.pose.bones[bn]
    e = bpy.data.objects.new("ball_" + limb, None); scn.collection.objects.link(e); e.location = rig.matrix_world @ pb.bone.tail_local
    w = bpy.data.objects.new("joint_" + limb, None); scn.collection.objects.link(w); w.location = rig.matrix_world @ pb.bone.head_local
    ball[limb] = (e, e.location.copy()); joint[limb] = (w, w.location.copy())
    up = pb.parent
    c = up.constraints.new("IK"); c.target = w; c.chain_count = 2; c.iterations = 300
    for b in (up, up.parent): b.ik_stiffness_y = 0.9
    c2 = pb.constraints.new("IK"); c2.target = e; c2.chain_count = 1; c2.iterations = 100
FLOOR = {}; _G = {g.name: g.index for g in mesh.vertex_groups}
for limb in FOOT:
    ids = (_G[FOOT[limb]], _G[TOE[limb]])
    zs = [v.co.z for v in mesh.data.vertices if v.co.z < 0.12 and sum(g.weight for g in v.groups if g.group in ids) > 0.5]
    FLOOR[limb] = min(zs) if zs else 0.0
TVEC = {limb: rig.matrix_world.to_3x3() @ (rig.pose.bones[TOE[limb]].bone.tail_local - rig.pose.bones[TOE[limb]].bone.head_local) for limb in FOOT}
TIP0 = {limb: ball[limb][1] + TVEC[limb] for limb in FOOT}
Y = (0, 1, 0)
def local_q(pb, deg, axis=Y): return Quaternion(pb.bone.matrix_local.to_3x3().inverted() @ Vector(axis), math.radians(deg))
TROOT = sorted(b.name for b in rig.data.bones if b.name.startswith("tail_r"))      # helper bones at the tail's root share tail_a's angle
def set_rot(name, deg, yaw=0.0, roll=0.0):
    for n in (TROOT + [name] if name == "tail_a" else [name]):
        pb = rig.pose.bones[n]; q = local_q(pb, deg / (len(TROOT) + 1) if name == "tail_a" else deg)
        if yaw or roll: q = local_q(pb, yaw, (0, 0, 1)) @ local_q(pb, roll, (1, 0, 0)) @ q      # as pose_clip.py: yaw, roll, then pitch
        pb.rotation_quaternion = q
hp = rig.pose.bones["hips"]; inv = hp.bone.matrix_local.to_3x3().inverted()
NECK = sorted(b.name for b in rig.data.bones if b.name == "neck" or b.name.startswith("neck_"))

# Cameras. The calibration given on the command line is the first; "views": [other calib.json, ...] in it adds more
# (a front or three-quarter panel of a multi-view reference clip, see view_calib.py). The score is the mean overlap
# over all of them. Each is orthographic: az = how far round from the left side towards the front (0 = side,
# 90 = front), el = how far above; (ox, oy) = where the world origin lands in the picture.
def camera(Kv):
    sc = 640.0 / Kv["width"]                               # work at 640 pixels wide whatever the clip's size
    az, el = math.radians(Kv.get("az", 0.0)), math.radians(Kv.get("el", 0.0))
    d = Vector((math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), math.sin(el))); f = -d
    u = (Vector((0, 0, 1)) - d * d.z).normalized(); r = f.cross(u)
    ox = Kv["ox"] if "ox" in Kv else Kv["nose_px"] + Kv["pxm"]; oy = Kv["oy"] if "oy" in Kv else Kv["ground_py"]
    return {"K": Kv, "sc": sc, "W": int(Kv["width"] * sc), "H": int(Kv["height"] * sc), "pxm": Kv["pxm"] * sc, "ox": ox * sc, "oy": oy * sc,
            "r": np.array(r, dtype=np.float32), "u": np.array(u, dtype=np.float32)}
VIEWS = [camera(K)] + [camera(json.load(open(p))) for p in K.get("views", [])]
for V in VIEWS:                                            # tracked points of this camera, if it has any
    if V["K"].get("tracks"):
        T = json.load(open(V["K"]["tracks"]))
        V["tr"] = {"v": np.array(T["v"], dtype=np.int64), "xy": np.array(T["xy"], dtype=np.float32) * V["sc"], "ok": np.array(T["ok"], dtype=bool)}
        gn = {g.index: g.name for g in mesh.vertex_groups}; lim = []
        for i in T["v"]:                                   # which leg a tracked vertex belongs to ("" = none): the bone it follows most
            b = gn[max(mesh.data.vertices[i].groups, key=lambda g: g.weight).group]
            lim.append(next((l for l in ("arm_left", "arm_right", "leg_left", "leg_right") if b.startswith(l) and not b.endswith("shoulder")), ""))
        V["tr"]["limb"] = np.array(lim)
NV = len(mesh.data.vertices); buf = np.empty(NV * 3, dtype=np.float32)
FCUR = 1
HAS_TR = any("tr" in V for V in VIEWS)
def track_vec(limb=None, fore_aft=False):
    """for every tracked point of the current frame, in every camera: (our vertex - tracked spot) in metres, as one
    [n, 2] array; None without tracks. Call after outline() or posed(), which fill buf with the posed vertices.
    limb: only the points on that leg. fore_aft: only cameras that see forward-back movement (not a front view)."""
    co = buf.reshape(-1, 3); out = []
    for V in VIEWS:
        T = V.get("tr")
        if not T or (fore_aft and abs(float(V["r"][0])) < 0.4): continue
        Kv = V["K"]; ri = int(round(Kv.get("start", 0.0) + (FCUR - 1) * Kv.get("ref_fps", 24) / Kv.get("anim_fps", 30)))
        if not 0 <= ri < len(T["xy"]): continue
        ok = T["ok"][ri] & (T["limb"] == limb) if limb else T["ok"][ri]
        if not ok.any(): continue
        c = co[T["v"][ok]]; t = T["xy"][ri][ok]
        out.append(np.stack([V["ox"] + (c @ V["r"]) * V["pxm"] - t[:, 0], V["oy"] - (c @ V["u"]) * V["pxm"] - t[:, 1]], 1) / V["pxm"])
    return np.concatenate(out) if out else None
def track_dist(limb=None):
    """mean distance (m) between the tracked points and their vertices; past 12 cm a point counts a fifth"""
    r = track_vec(limb)
    if r is None: return None
    d = np.hypot(r[:, 0], r[:, 1]); return float((np.minimum(d, 0.12) + 0.2 * np.maximum(d - 0.12, 0.0)).mean())
def posed():
    """the posed vertices into buf, without drawing the outline"""
    bpy.context.view_layer.update()
    mesh.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.vertices.foreach_get("co", buf)
def outline():
    """our outline in every camera"""
    bpy.context.view_layer.update()
    ev = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get()); ev.data.vertices.foreach_get("co", buf)
    co = buf.reshape(-1, 3); out = []
    for V in VIEWS:
        px = np.clip((V["ox"] + (co @ V["r"]) * V["pxm"]).astype(int), 1, V["W"] - 2); py = np.clip((V["oy"] - (co @ V["u"]) * V["pxm"]).astype(int), 1, V["H"] - 2)
        m = np.zeros((V["H"], V["W"]), bool); m[py, px] = True
        out.append(grow(grow(m, 2), -1))                 # close the gaps between vertices: grow by 2, shrink by 1
    return out
def grow(m, r):
    """grow (r > 0) or shrink (r < 0) a mask by |r| pixels"""
    src = m if r > 0 else ~m; d = src.copy()
    for dy in range(-abs(r), abs(r) + 1):
        for dx in range(-abs(r), abs(r) + 1): d |= np.roll(np.roll(src, dy, 0), dx, 1)
    return d if r > 0 else ~d
def ref(f):
    """the reference mask of frame f in every camera"""
    out = []
    for V in VIEWS:
        Kv = V["K"]; ri = int(round(Kv.get("start", 0.0) + (f - 1) * Kv.get("ref_fps", 24) / Kv.get("anim_fps", 30)))
        im = bpy.data.images.load(os.path.join(Kv["masks"], "%04d.png" % (ri + 1)), check_existing=False)
        a = np.array(im.pixels[:], dtype=np.float32).reshape(im.size[1], im.size[0], -1)[::-1, :, 0]; bpy.data.images.remove(im)
        ys = (np.arange(V["H"]) / V["sc"]).astype(int).clip(0, a.shape[0] - 1); xs = (np.arange(V["W"]) / V["sc"]).astype(int).clip(0, a.shape[1] - 1)
        out.append(grow(a[ys][:, xs] > 0.5, 1))          # the same one-pixel growth our own outline ends up with
    return out

def pose(f, p, k, legs=None):
    """p = [x, z, pitch, spine bend, neck, head, tail root, tail curl, spine sag, scap] (body x / z / pitch, neck, head and
    scap absolute; bend, sag, tail root and curl on top of the key's own spine / tail values)"""
    global FCUR
    FCUR = f
    for limb in FOOT:
        v = ball[limb][1] - joint[limb][1]; tv = TVEC[limb]; t0 = TIP0[limb]
        x, z, paw = val(limb + ".x", f, t0.x), val(limb + ".z", f, 0.0), val(limb + ".paw", f); toes = val(limb + ".toes", f)
        if legs and limb in legs:
            # a planted paw keeps its toes where they are (flat on the ground) and only the pastern turns; the
            # original turned the toes with the paw, which tipped planted paws onto their toe tips or sank them 2-8 cm.
            if z >= 0.03 or legs[limb][1] >= 0.03: toes += legs[limb][2] - paw
            x, z, paw = legs[limb]
        tip = Vector((x, t0.y - math.copysign(1.0, t0.y) * val(limb + ".in", f), t0.z - FLOOR[limb] + z)); b = tip - rot_y(tv, toes)
        ball[limb][0].location = b; joint[limb][0].location = b - rot_y(v, paw); set_rot(TOE[limb], toes - paw)
    yp, rp, yc, rc = val("yaw", f), val("roll", f), val("chest_yaw", f), val("chest_roll", f)      # 0 for a flat clip
    hp.location = inv @ Vector((p[0], val("sway", f), p[1])); set_rot("hips", p[2], yp, rp)
    sp = k.get("spine", [0, 0, 0]); tl = k.get("tail", [0, 0, 0, 0, 0])
    for nm, b, sg in zip(("spine_a", "spine_b", "spine_c"), sp, (1, 0, -1)): set_rot(nm, b + p[3] + sg * p[8], (yc - yp) / 3, (rc - rp) / 3)
    hy = val("look", f) if "look" in CH else -yc
    for nm in NECK: set_rot(nm, p[4] / len(NECK), 0.65 * hy / len(NECK), -0.65 * rc / len(NECK))           # a neck in several bones shares the angle
    set_rot("head", p[5], 0.35 * hy, -0.35 * rc)
    for i, nm in enumerate(("tail_a", "tail_b", "tail_c", "tail_d", "tail_e")): set_rot(nm, tl[i] + (p[6] if i == 0 else p[7]), val("tail_yaw_" + "abcde"[i], f) - (yp if i == 0 else 0.0), -rp if i == 0 else 0.0)
    for side in ("left", "right"): set_rot("arm_%s_shoulder" % side, p[9])
def score(R):
    O = outline()
    miss = sum(((rig.matrix_world @ rig.pose.bones[bn].head) - joint[limb][0].location).length for limb, bn in FOOT.items())
    td = track_dist() if TRW else None
    return float(np.mean([float((r & o).sum()) / max(1, (r | o).sum()) for r, o in zip(R, O)])) - 0.5 * miss - (TRW * td if td is not None else 0.0)
def overlap(R):
    """plain overlap and track distance of the pose that is set now, for the printed line"""
    O = outline(); td = track_dist()
    return float(np.mean([float((r & o).sum()) / max(1, (r | o).sum()) for r, o in zip(R, O)])), td

# a price on each channel leaving the straight line between its neighbouring keys (a second difference over
# the keys). Each key was fitted on its own before, so body, neck, head and tail went back and forth from key to key
# wherever the silhouette allowed two trade-offs. 0.01 * LAM per (deviation / SCALE)^2: a 2 cm body offset or a 6 degree
# neck offset from the neighbours' line costs as much as a point of overlap.
SCALE = {"body_x": 0.02, "body_z": 0.02, "body_pitch": 4.0, "spine_a": 5.0, "spine_b": 5.0, "spine_c": 5.0, "neck": 6.0, "head": 6.0,
         "tail_a": 8.0, "tail_b": 10.0, "tail_c": 10.0, "tail_d": 10.0, "tail_e": 10.0, "scap": 6.0}
BK = [k for k in KEYS if "body" in k]
def absvals(k, p=None):
    if p is None: p = [k["body"][0], k["body"][1], k["body"][2], 0, k.get("neck", 0.0), k.get("head", 0.0), 0, 0, 0, k.get("scap", 0.0)]
    sp = k.get("spine", [0, 0, 0]); tl = k.get("tail", [0, 0, 0, 0, 0])
    d = {"body_x": p[0], "body_z": p[1], "body_pitch": p[2], "neck": p[4], "head": p[5], "scap": p[9]}
    for nm, b, sg in zip(("spine_a", "spine_b", "spine_c"), sp, (1, 0, -1)): d[nm] = b + p[3] + sg * p[8]
    for i, nm in enumerate(("tail_a", "tail_b", "tail_c", "tail_d", "tail_e")): d[nm] = tl[i] + (p[6] if i == 0 else p[7])
    return d
def line_dev(j, cand=None):
    """per channel, how far key j is from the straight line between keys j-1 and j+1 (cand = {key index: values})"""
    if j <= 0 or j >= len(BK) - 1: return None
    g = lambda m: (cand or {}).get(m) or absvals(BK[m])
    a, b, c = BK[j - 1], BK[j], BK[j + 1]; u = (b["f"] - a["f"]) / float(c["f"] - a["f"])
    A, Bv, C = g(j - 1), g(j), g(j + 1)
    return {n: Bv[n] - (A[n] + u * (C[n] - A[n])) for n in SCALE}
def smooth_energy(i, d, lam):
    """the smoothness price of the whole clip that depends on key i (its own bend and its two neighbours'),
    with key i's values = d. 0.01 * lam per (deviation / SCALE)^2; launch keys (FAST) pay a tenth."""
    if lam == 0: return 0.0
    tot = 0.0
    for j in (i - 1, i, i + 1):
        dv = line_dev(j, {i: d})
        if dv is None: continue
        w = 0.1 if BK[j]["f"] in FAST else 1.0
        tot += 0.01 * lam * w * sum((dv[n] / SCALE[n]) ** 2 for n in SCALE)
    return tot
def leg_prior(limb, f, q, lam):
    """only for a PLANTED paw: its pastern angle against the straight line of its own neighbouring keys (a lifted paw
    follows an arc read off the reference; a price on its bend flattened the leap in a first try)"""
    if lam == 0 or q[1] >= 0.03: return 0.0
    ks = [kv for kv in CH.get(limb + ".paw", []) if abs(kv[0] - f) > 1e-6]
    lo = [kv for kv in ks if kv[0] < f]; hi = [kv for kv in ks if kv[0] > f]
    if not lo or not hi: return 0.0
    (x0, y0), (x1, y1) = lo[-1], hi[0]; pr = y0 + (f - x0) / (x1 - x0) * (y1 - y0)
    return 0.01 * lam * ((q[2] - pr) / 8.0) ** 2

LO = [-9, -9, -80, -20, -40, -30, -70, -25, -20, -35]; HI = [9, 9, 80, 20, 100, 50, 70, 25, 20, 15]      # neck up to 100: an animal sniffing the ground bends that far
def descend(p, steps, f, R, fn, lo=None, hi=None):
    best = fn(p)
    for scale in (1.0, 0.5, 0.25):
        for _ in range(5):
            moved = False
            for i in range(len(p)):
                for sgn in (1, -1):
                    for _n in range(6):
                        if steps[i] == 0: break
                        q = list(p); q[i] += sgn * steps[i] * scale
                        if lo and not (lo[i] <= q[i] <= hi[i]): break
                        s = fn(q)
                        if s > best + 1e-4: p, best, moved = q, s, True
                        else: break
            if not moved: break
    return p, best

def pull(p, steps, f, k, fn, lo, hi):
    """Before the step-by-step search: move all channels together towards the tracked points (Gauss-Newton on the
    point distances, each channel's effect measured by nudging it). The search below changes one channel at a time
    and keeps what scores better, so it cannot find a pose that needs three channels to move at once - a head reaching
    forward to sniff is neck up + head down + chest lower, and each of those alone looks worse. A step is kept only if
    the whole score (outline, tracks, smoothness) is better with it."""
    act = [i for i in range(len(p)) if steps[i] > 0]; best = fn(p)
    for _ in range(6):
        pose(f, p, k); posed(); r0 = track_vec()
        if r0 is None or not act: break
        d0 = np.hypot(r0[:, 0], r0[:, 1]); w = np.where(d0 > 0.12, 0.3, 1.0)[:, None]; J = np.zeros((r0.size, len(act)))
        for c, i in enumerate(act):
            e = steps[i] * 0.25; q = list(p); q[i] += e; pose(f, q, k); posed(); J[:, c] = ((track_vec() - r0) * w).ravel() / e
        sc = np.array([steps[i] for i in act]); A = J * sc[None, :]                         # in units of each channel's own step
        dlt = np.linalg.solve(A.T @ A + 1e-3 * len(r0) * np.eye(len(act)), -A.T @ (r0 * w).ravel()) * sc
        for al in (1.0, 0.5, 0.25):
            q = list(p)
            for c, i in enumerate(act): q[i] = float(min(hi[i], max(lo[i], p[i] + al * dlt[c])))
            s = fn(q)
            if s > best + 1e-4: p, best = q, s; break
        else: break
    return [float(x) for x in p]

RC = {}
# neck and head keep the original's small price on leaving the values the clip came in with (this copy had
# dropped it: the fit then tipped the head 40 degrees nose-down in the dive to cover the reference's stretched nose,
# with the ears pointing forward - the wrong pose the skill warns about), and every lifted paw may move at most 5 cm and
# 20 degrees from where it came in (unbounded, one hind paw jumped 35 cm at one key and a front paw slid in along the
# ground). Lifted paws within 6 cm of the ground are hand-read touch-down / lift-off paths and are not moved at all.
H0 = {k["f"]: (k.get("neck", 0.0), k.get("head", 0.0)) for k in BK}
L0 = {}
for k in BK:
    for limb in FOOT: L0[(k["f"], limb)] = [val(limb + ".x", k["f"], TIP0[limb].x), val(limb + ".z", k["f"], 0.0), val(limb + ".paw", k["f"])]
EVAL = "--eval" in ARGS; LAM0 = "--first-free" in ARGS     # --first-free: pass 1 without the price (the plain fit), then smooth
if EVAL: PASSES = 1
for ps in range(PASSES):
    lam = 0.0 if (LAM0 and ps == 0) else LAM
    tot0 = tot1 = iou1 = trk = 0.0; n = ntrk = 0
    for i, k in enumerate(BK):
        if ONLY and k["f"] not in ONLY: continue
        f = k["f"]
        if f not in RC: RC[f] = ref(f)
        R = RC[f]
        p0 = [k["body"][0], k["body"][1], k["body"][2], 0.0, k.get("neck", 0.0), k.get("head", 0.0), 0.0, 0.0, 0.0, k.get("scap", 0.0)]
        def fn(p): pose(f, p, k); return score(R) - smooth_energy(i, absvals(k, p), lam) - 0.0005 * abs(p[5] - H0[f][1]) - 0.0002 * abs(p[4] - H0[f][0])
        st = [0.04, 0.04, 6.0, 4.0, 8.0, 6.0, 10.0, 6.0, 4.0, 6.0 if SCAP else 0.0]
        if FIXBODY: st[0] = st[1] = st[2] = 0.0
        if EVAL: st = [0.0] * 10
        s0 = fn(p0)
        if HAS_TR and TRW and not EVAL: p0 = pull(p0, st, f, k, fn, LO, HI)
        p, s1 = descend(p0, st, f, R, fn, LO, HI)
        d = absvals(k, p)
        k["body"] = [round(p[0], 3), round(p[1], 3), round(p[2], 1)]
        k["spine"] = [round(d[nm], 1) for nm in ("spine_a", "spine_b", "spine_c")]; k["neck"] = round(p[4], 1); k["head"] = round(p[5], 1)
        k["tail"] = [round(d[nm], 1) for nm in ("tail_a", "tail_b", "tail_c", "tail_d", "tail_e")]
        if SCAP: k["scap"] = round(p[9], 1)
        msg = ""
        if LEGS and not EVAL:
            pbody = [p[0], p[1], p[2], 0.0, p[4], p[5], 0.0, 0.0, 0.0, p[9]]
            pose(f, pbody, k); base = score(R); done = set()
            for limb in sorted(FOOT, key=lambda l: "left" not in l):   # the near (left) legs first, so a hidden right leg can follow its mate
                z = val(limb + ".z", f, 0.0)
                L = [val(limb + ".x", f, TIP0[limb].x), z, val(limb + ".paw", f)]
                # A leg with tracked spots on it is fitted to THEM (a quarter of --tracks per metre of that leg's own
                # mean distance, which outweighs the outline) and may go far from where the clip put it: 25 cm and
                # 70 degrees when lifted, 45 degrees of pastern when planted. Without spots the old tight limits stay,
                # because the outline alone cannot tell a folded leg from a straight one behind the other leg.
                # The spots must come from a camera that sees the leg swing forward and back: a front view shows only
                # how high the wrist is, and a leg fitted to that folded its wrist backwards (fox, far front leg).
                FCUR = f; pose(f, pbody, k); posed(); tv_ = track_vec(limb, True) if (HAS_TR and TRW) else None; wide = tv_ is not None and len(tv_) >= 2
                pair = limb.replace("left", "RIGHT").replace("right", "left").replace("RIGHT", "right")
                if not wide and pair in done and L0[(f, limb)] == L0[(f, pair)]:   # the hidden leg of a pair that came in moving together: keep it with its mate
                    k[limb] = dict(k[pair]); msg += (" %s" if "legs moved" in msg else " | legs moved: %s") % (limb + "=" + pair); CH = channels(); continue
                def fl(q, limb=limb, wide=wide):
                    pose(f, pbody, k, {limb: q}); s_ = score(R) - leg_prior(limb, f, q, lam)
                    return s_ - (0.25 * TRW * track_dist(limb) if wide else 0.0)
                if 0.03 <= z < 0.06 and not wide: continue
                l0 = L0[(f, limb)]; m_, a_ = (0.25, 70) if wide else (0.05, 20); ap_ = 45 if wide else 25
                lo_ = [l0[0] - m_, max(0.02, l0[1] - m_), l0[2] - a_] if z >= 0.03 else [l0[0], 0.0, l0[2] - ap_]
                hi_ = [l0[0] + m_, l0[1] + m_, l0[2] + a_] if z >= 0.03 else [l0[0], 0.0, l0[2] + ap_]
                q, s2 = descend(L, [0.0, 0.0, 10.0] if z < 0.03 else [0.04, 0.04, 10.0], f, R, fl, lo_, hi_)
                if s2 > fl(L) + 1e-4 and max(abs(q[j] - L[j]) for j in range(3)) > 1e-6:
                    dd = dict(k.get(limb[:3], {})); dd.update(k.get(limb, {}))
                    old_toes = dd.get("toes", val(limb + ".toes", f))
                    dd["toes"] = round(old_toes + (q[2] - L[2] if z >= 0.03 else 0.0), 1)
                    dd["tip"] = [round(q[0], 3), round(q[1], 3)]; dd["paw"] = round(q[2], 1)
                    k[limb] = dd; done.add(limb); msg += (" %s" if "legs moved" in msg else " | legs moved: %s") % limb
                    CH = channels()
            pose(f, pbody, k); iou, td = overlap(R)
        else:
            pose(f, p, k); iou, td = overlap(R)
        if td is not None: msg = " | tracks %.1f cm" % (td * 100) + msg; trk += td; ntrk += 1
        print("FIT pass %d f%-4d score %.3f -> %.3f overlap %.3f | body %s spine %s neck %s head %s tail %s scap %s%s" % (ps + 1, f, s0, s1, iou, k["body"], k["spine"], k["neck"], k["head"], k["tail"], k.get("scap", 0), msg))
        tot0 += s0; tot1 += s1; iou1 += iou; n += 1
    print("FIT pass %d: %d keys, mean score %.3f -> %.3f, mean overlap at the keys %.3f%s" % (ps + 1, n, tot0 / max(1, n), tot1 / max(1, n), iou1 / max(1, n), (", tracked points %.1f cm away" % (trk / ntrk * 100)) if ntrk else ""))
if not EVAL: json.dump(CLIP, open(OUT, "w"), indent=1)
print("FIT written", OUT)
