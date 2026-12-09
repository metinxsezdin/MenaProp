# The H3 leap copied as it is (onto the log, crouch, long leap, landing, run) from the tracked points, for pose_clip.py.
#   python leap_track.py out_clip.json [lag_far 2]
# Reference frames 41.75 -> 130.9 (24 fps) map to clip frames 1 -> 110 (30 fps, the run's 13.1 ref frames = 16 clip frames).
# Body: hips joint (x, z) and the hips -> chest and chest -> head directions from the tracked vertices. Near (left) limbs: tracked
# wrist and ankle, turned into tip targets with the paw and toes folded by how far the joint is off its local lowest point.
# Far (right) limbs: the near ones a few reference frames later. First and last 9 frames blend into the run clip, so the clip
# starts and ends on the run's frame 1.
import json, math, os, sys
import numpy as np
M = os.environ.get("LEAP_M", "m") + "/"   # the reference folder: tracks_side.json, pix2model.json, rest_verts.json, rest_vec.json
t = json.load(open(M + "tracks_side.json")); pm = json.load(open(M + "pix2model.json")); names = t["names"]; XY = np.array(t["xy"])
qv = json.load(open(M + "rest_verts.json")); rv = json.load(open(M + "rest_vec.json"))
RUN = json.load(open(os.environ.get("LEAP_RUN_CLIP", "../run/clip_run_p2.json")))["keys"]   # the run clip (gen_run.py) the leap starts and ends on
OUT = sys.argv[1]; LAG = float(sys.argv[2]) if len(sys.argv) > 2 else 2.0
LP_FLIGHT = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {"arm": [-15.0, -10.0], "leg": [115.0, 130.0]}
R0, R1, NREF = 41.75, 130.9, 13.1
# Time: the run part keeps the run's own rate (13.1 ref frames = 16 clip frames). H3 plays the leap itself slowed down (1.2 s in
# the air for a 0.7 m rise; a body falls that in ~0.76 s), so the flight (ref 72..100, ramping over 6 frames each side) is played
# WARP times faster, tuned a little so the clip still ends exactly on the run's frame 1 (a whole number of frames).
import os
WARP_WANT = float(os.environ.get("LEAP_WARP", "1.6"))
def _rate(r, k):
    a, b, c, d = [float(x) for x in os.environ.get("LEAP_WINDOW", "66,72,100,106").split(",")]
    w = 0.0 if r <= a or r >= d else (r - a) / (b - a) if r < b else 1.0 if r <= c else (d - r) / (d - c)
    w = w * w * (3 - 2 * w); return NREF / 16.0 * (1 + (k - 1) * w)
def _frames(k):
    r, n = R0, 0.0
    while r < R1: r += _rate(r, k) * 0.01; n += 0.01
    return n
NF = int(round(1 + _frames(WARP_WANT)))
lo, hi = 1.0, 3.0
for _ in range(40):                       # warp that makes R0 -> R1 take exactly NF - 1 clip frames
    mid = (lo + hi) / 2
    if _frames(mid) > NF - 1: lo = mid
    else: hi = mid
WARP = (lo + hi) / 2
_REF = [R0]
for f in range(1, 4 * (NF - 1) + 1):      # quarter-frame steps
    r = _REF[-1]; _REF.append(r + _rate(r, WARP) * 0.25)
print("LEAPTRACK frames", NF, "warp %.3f" % WARP)

MODEL = {n: np.c_[pm["ax"][0] * XY[:, i, 0] + pm["ax"][1], pm["az"][0] * XY[:, i, 1] + pm["az"][1]] for i, n in enumerate(names)}
# the tracker hops between limbs (an ankle that follows the hand): drop frames where a paw joint is further from the
# joint above it than the limb allows, and fill them in linearly from the good frames on both sides
for end, top, reach in (("leg_left_c", "leg_left_b", 0.55), ("arm_left_c", "arm_left_b", 0.62)):
    e, tp = MODEL[end], MODEL[top]; bad = np.linalg.norm(e - tp, axis=1) > reach
    good = np.where(~bad)[0]
    for j in (0, 1): e[bad, j] = np.interp(np.where(bad)[0], good, e[good, j])
    print("LEAPTRACK", end, "frames refilled:", int(bad.sum()), list(np.where(bad)[0][:30]))
def trk(n, fr):
    f0 = int(math.floor(fr)); u = fr - f0; return (1 - u) * MODEL[n][f0] + u * MODEL[n][f0 + 1]
def joint(n, fr):          # bone head (x, z): tracked vertex minus its rest offset from the head
    off = np.array([qv[n][0] - rv[n]["h"][0], qv[n][2] - rv[n]["h"][2]]); return trk(n, fr) - off
def ang(v): return math.degrees(math.atan2(v[1], v[0]))
def rot(v, deg):           # pose_clip's rot_y in the x-z plane, + = folded back
    a = math.radians(deg); return np.array([v[0] * math.cos(a) + v[1] * math.sin(a), -v[0] * math.sin(a) + v[1] * math.cos(a)])
def rest2(b, e): return np.array([rv[b][e][0], rv[b][e][2]])
H0, C0, HD0 = rest2("hips", "h"), rest2("spine_c", "h"), rest2("head", "h")
PITCH0, HEAD0 = ang(C0 - H0), ang(HD0 - C0)
VA, TA = rest2("arm_left_c", "t") - rest2("arm_left_c", "h"), rest2("arm_left_finger", "t") - rest2("arm_left_finger", "h")
VL, TL = rest2("leg_left_c", "t") - rest2("leg_left_c", "h"), rest2("leg_left_d", "t") - rest2("leg_left_d", "h")
ZBASE = {"arm": rest2("arm_left_finger", "t")[1] + 0.023, "leg": rest2("leg_left_d", "t")[1] - 0.012}   # tip z of pose_clip's 0 (POSE rest FLOOR)

def ref_of(f):
    x = (f - 1) * 4.0; i = min(int(x), len(_REF) - 2); u = x - i; return _REF[i] * (1 - u) + _REF[i + 1] * u
def ref_rate(f): return _rate(ref_of(f), WARP)   # reference frames per clip frame here
def low(n, fr, w=5.0):
    return min(joint(n, fr + d)[1] for d in np.arange(-w, w + 0.01, 0.5) if 0 <= fr + d < 190)
FLIGHT = (70.0, 76.0, 96.0, 103.0)       # reference frames: the stretched leap (ramps in, holds, ramps out)
def flight_w(fr):
    a, b, c, d = FLIGHT
    w = (fr - a) / (b - a) if fr < b else 1.0 if fr <= c else (d - fr) / (d - c)
    w = min(max(w, 0.0), 1.0); return w * w * (3 - 2 * w)
def limb(kind, n, fr):
    j = joint(n, fr); air = min(max((j[1] - low(n, fr)) / 0.12, 0.0), 1.0); wf = flight_w(fr)
    if kind == "arm": paw, toes, v, tv = 25 * air, 40 * air, VA, TA
    else: paw, toes, v, tv = 55 * air, 65 * air, VL, TL
    # in the stretched leap the hands reach straight on (palm forward-down) and the feet trail along the leg line, toes back
    fl = LP_FLIGHT["arm"] if kind == "arm" else LP_FLIGHT["leg"]
    paw = paw * (1 - wf) + fl[0] * wf; toes = toes * (1 - wf) + fl[1] * wf
    tip = j + rot(v, paw) + rot(tv, toes)
    return [float(tip[0]), float(max(tip[1] - ZBASE[kind], 0.0))], float(paw), float(toes)

def run_key(f, end):
    k = (f - NF) % 16 if end else (f - 1) % 16
    return RUN[k]
def lerp(a, b, w): return a * (1 - w) + b * w
keys = []
for f in range(1, NF + 1):
    fr = ref_of(f)
    hj, cj, hd = joint("hips", fr), joint("spine_c", fr), joint("head", fr)
    pitch = PITCH0 - ang(cj - hj); headtot = HEAD0 - ang(hd - cj) - 0  # nose-down degrees of the chest->head line, beyond the body's
    k = {"f": f, "body": [float(hj[0] - H0[0]), float(hj[1] - H0[1]), float(pitch)], "spine": [0.0, 0.0, 0.0],
         "neck": float(0.5 * (headtot - pitch)), "head": float(0.5 * (headtot - pitch))}
    for side, kind, n, lag in (("arm_left", "arm", "arm_left_c", 0.0), ("leg_left", "leg", "leg_left_c", 0.0), ("arm_right", "arm", "arm_left_c", LAG), ("leg_right", "leg", "leg_left_c", LAG)):
        tip, paw, toes = limb(kind, n, min(fr + lag, 188.0)); k[side] = {"tip": tip, "paw": paw, "toes": toes, "in": 0.03 if kind == "arm" else 0.0}
    # blend into the run at both ends
    w = 1.0
    END = [float(x) for x in os.environ.get("LEAP_END", "%d,%d" % (NF - 8, NF)).split(",")]   # clip frames: hand over to the run from here to here
    if f <= 9: w = (f - 1) / 8.0
    elif f >= END[0]: w = max(0.0, (END[1] - f) / (END[1] - END[0]))
    w = w * w * (3 - 2 * w)
    r = run_key(f, f >= END[0])
    k["body"] = [lerp(r["body"][i], k["body"][i], w) for i in range(3)]
    k["spine"] = [lerp(r["spine"][i], 0.0, w) for i in range(3)]
    k["neck"] = lerp(r["neck"], k["neck"], w); k["head"] = lerp(r["head"], k["head"], w)
    TF = [22.0, -4.0, -4.0, -2.0, 0.0]                                   # tail trailing straight back in the stretched leap
    wf = flight_w(fr); k["tail"] = [lerp(r["tail"][i], lerp(r["tail"][i] + (10.0 if i == 0 else 0.0), TF[i], wf), w) for i in range(5)]
    k["scap_left"] = lerp(r.get("scap_left", 0.0), 0.0, w); k["scap_right"] = lerp(r.get("scap_right", 0.0), 0.0, w)
    for side in ("arm_left", "arm_right", "leg_left", "leg_right"):
        a, b = r[side], k[side]
        k[side] = {"tip": [lerp(a["tip"][0], b["tip"][0], w), lerp(a["tip"][1], b["tip"][1], w)], "paw": lerp(a["paw"], b["paw"], w), "toes": lerp(a["toes"], b["toes"], w), "in": b["in"]}
    keys.append(k)
# light smoothing of the tracked channels (the tracker jitters a little); ends stay exact
def smooth(get, put):
    v = np.array([get(k) for k in keys]); s = v.copy()
    for i in range(2, len(v) - 2): s[i] = (v[i - 2] + 2 * v[i - 1] + 3 * v[i] + 2 * v[i + 1] + v[i + 2]) / 9.0
    for k, x in zip(keys, s): put(k, float(x))
for i in range(3): smooth(lambda k, i=i: k["body"][i], lambda k, x, i=i: k["body"].__setitem__(i, x))
for nm in ("neck", "head"): smooth(lambda k, nm=nm: k[nm], lambda k, x, nm=nm: k.__setitem__(nm, x))
for side in ("arm_left", "arm_right", "leg_left", "leg_right"):
    for ch in ("paw", "toes"): smooth(lambda k, s=side, c=ch: k[s][c], lambda k, x, s=side, c=ch: k[s].__setitem__(c, x))
    for j in (0, 1): smooth(lambda k, s=side, j=j: k[s]["tip"][j], lambda k, x, s=side, j=j: k[s]["tip"].__setitem__(j, x))
json.dump({"fps": 30, "action": "LeapLog", "keys": keys}, open(OUT, "w"), indent=0)
