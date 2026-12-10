# mount clip keys from the pan-free tracks (tracks_side_s.json): world X = (ox - px)/pxm, Z = (oy - py)/pxm
import json, math, sys
M = sys.argv[1] if len(sys.argv) > 1 else "."
c = json.load(open(M + "/calib_s.json")); t = json.load(open(M + "/tracks_side_s.json")); off = json.load(open(M + "/rest_offsets.json"))
names = t["names"]; xy = t["xy"]; pxm = c["pxm"]; ox = c["nose_px"] + pxm; oy = c["ground_py"]
F0, F1, STEP = 52, 152, 4
def J(f, n, smooth=2):
    i = names.index(n); pts = [xy[g][i] for g in range(max(0, f - smooth), min(len(xy), f + smooth + 1))]
    px = sum(p[0] for p in pts) / len(pts); py = sum(p[1] for p in pts) / len(pts)
    return [(ox - px) / pxm - off[n]["dx"], (oy - py) / pxm - off[n]["dz"]]
REST = {"hips": [-0.4, 1.03], "spine_c": [0.2, 1.1]}
rest_ang = math.degrees(math.atan2(REST["spine_c"][1] - REST["hips"][1], REST["spine_c"][0] - REST["hips"][0]))
HAND, FOOT = 0.29, 0.33
def ang(a, b): return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
keys = []
for f in range(F0, F1 + 1, STEP):
    k = {"f": round(1 + (f - F0) * 30 / 24)}
    H, C = J(f, "hips"), J(f, "spine_c")
    k["body"] = [round(H[0] - REST["hips"][0], 4), round(H[1] - REST["hips"][1], 4), round(-(ang(H, C) - rest_ang), 2)]
    W, E = J(f, "arm_left_c"), J(f, "arm_left_b"); A, K = J(f, "leg_left_c"), J(f, "leg_left_b")
    if f <= 72:   # hands on the ground
        k["arm"] = {"tip": [round(W[0] + HAND, 4), 0.0], "paw": 0, "toes": 0}
    elif f < 96:  # reaching: the hand carries on along the forearm
        d = [W[0] - E[0], W[1] - E[1]]; L = math.hypot(*d) or 1; th = math.degrees(math.atan2(d[1], d[0]))
        k["arm"] = {"tip": [round(W[0] + d[0] / L * HAND, 4), round(W[1] + d[1] / L * HAND, 4)], "paw": round(-(th + 0), 1), "toes": round(-(th + 0) + 8, 1)}
    else:         # holding the bark: fingers up the trunk
        k["arm"] = {"tip": [round(W[0] + 0.03, 4), round(W[1] + HAND, 4)], "paw": -85, "toes": -77}
    if f <= 100:  # feet planted
        k["leg"] = {"tip": [round(A[0] + FOOT, 4), 0.0], "paw": 0, "toes": 0}
    elif f < 112:  # lifted onto the trunk
        d = [A[0] - K[0], A[1] - K[1]]; L = math.hypot(*d) or 1; th = math.degrees(math.atan2(d[1], d[0]))
        k["leg"] = {"tip": [round(A[0] + d[0] / L * FOOT, 4), round(max(0.02, A[1] + d[1] / L * FOOT), 4)], "paw": round(-th, 1), "toes": round(-th + 9, 1)}
    else:         # soles on the bark, toes up
        k["leg"] = {"tip": [round(A[0] + 0.05, 4), round(A[1] + FOOT * 0.9, 4)], "paw": -80, "toes": -71}
    keys.append(k)
clip = {"fps": 30, "action": "Mount", "smooth": True, "keys": keys}
json.dump(clip, open(M + "/clip_mount.json", "w"), indent=0)
for k in keys[::3]: print(k["f"], "body", k["body"], "arm", k["arm"]["tip"], "leg", k["leg"]["tip"])
