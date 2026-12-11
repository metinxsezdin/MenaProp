# first-guess keys for the turn round on a branch (H3 turn s1, mirrored: faces left, turns away from the camera = yaw to -180).
# Read off the reference: when the body turns (yaw), the chest ahead of the pelvis, the head ahead of the chest ("look"), and the
# order the paws step in (near hand, far hand, near foot, far foot). Each paw steps from its rest place to the rest place of
# the rest pose turned 180 degrees and slid by SHIFT (where turn_points.py found the turned model overlaps the mask best).
import json, sys, numpy as np
DT = float(sys.argv[1]) if len(sys.argv) > 1 else 0.0; LEAD = float(sys.argv[2]) if len(sys.argv) > 2 else 4.0; OUT = sys.argv[3] if len(sys.argv) > 3 else "clip_turn.json"
SWAY = float(sys.argv[4]) if len(sys.argv) > 4 else 0.45; LOW = float(sys.argv[5]) if len(sys.argv) > 5 else 0.12   # mid-turn the body lies ACROSS the branch: the hips go this far to one side (the shoulders to the other) and the body this much lower, or the hands cannot reach the branch
F0, STEP = 16, 4                                   # reference frame of our frame 1, a key every 4 reference frames
SHIFT = -0.32; FRONT_X, HIND_X, FRONT_Y, HIND_Y, HIPS_X = 0.79, 0.11, 0.22, 0.15, -0.40
REF = list(range(16, 72, STEP))
def L(r, pts): return float(np.interp(r, [p[0] for p in pts], [p[1] for p in pts]))
YAW   = [(16, 0), (24, 0), (30, -15), (34, -40), (38, -70), (42, -100), (46, -128), (50, -152), (54, -170), (58, -180), (72, -180)]
CHEST = [(16, 0), (20, -5), (26, -20), (30, -45), (34, -75), (38, -105), (42, -132), (46, -155), (50, -172), (54, -180), (72, -180)]
LOOK  = [(16, 0), (20, -25), (24, -42), (36, -38), (42, -24), (48, -8), (52, 0), (72, 0)]
BODYX = [(16, 0.0), (28, 0.0), (58, HIPS_X * -1 + SHIFT - HIPS_X), (72, HIPS_X * -1 + SHIFT - HIPS_X)]
# where each paw stands and when it steps (reference frame, x of the toe tip, metres in towards / past the middle line, paw angle).
# The hands go in TWO steps: first in under the body beside the feet (the body is side-on then: in one step the hand had to
# be 1.2 m from its shoulder and missed by 55 cm), then out ahead on the new side. Each foot steps once.
FE, HE = -FRONT_X + SHIFT, -HIND_X + SHIFT
WAY = {"arm_left":  [(28, FRONT_X, 0.0, 0), (34, -0.15, FRONT_Y, 180), (41, -0.15, FRONT_Y, 180), (47, FE, 2 * FRONT_Y, 180)],
       "arm_right": [(32, FRONT_X, 0.0, 0), (38, -0.02, FRONT_Y, 180), (45, -0.02, FRONT_Y, 180), (51, FE, 2 * FRONT_Y, 180)],
       "leg_left":  [(42, HIND_X, 0.0, 0), (52, HE, 2 * HIND_Y, 180)],
       "leg_right": [(50, HIND_X, 0.0, 0), (60, HE, 2 * HIND_Y, 180)]}
def paw_at(limb, r):
    w = WAY[limb]
    if r <= w[0][0]: return w[0][1], w[0][2], w[0][3], 0.0
    for (r0, x0, i0, p0), (r1, x1, i1, p1) in zip(w, w[1:]):
        if r <= r1:
            if abs(x1 - x0) < 1e-6: return x1, i1, p1, 0.0
            u = (r - r0) / (r1 - r0); e = u * u * (3 - 2 * u); return x0 + (x1 - x0) * e, i0 + (i1 - i0) * e, p0 + (p1 - p0) * e, float(np.sin(np.pi * u))
    return w[-1][1], w[-1][2], w[-1][3], 0.0
keys = []
for r in REF:
    k = {"f": round(1 + (r - F0) * 30 / 24), "body": [round(L(r - DT, BODYX), 3), round(-LOW * np.sin(np.radians(abs(L(r - DT, YAW)))), 3), 0.0],
         "side": [round(SWAY * np.sin(np.radians(abs(L(r - DT, YAW)))), 3), round(L(r - DT, YAW), 1), 0.0, round(L(r - DT + LEAD, YAW), 1), 0.0], "look": round(L(r - DT, LOOK), 1),
         "tail_yaw": [round(L(r - DT - 6, YAW), 1), round((L(r - DT - 10, YAW) - L(r - DT - 6, YAW)) * 0.5, 1), round((L(r - DT - 14, YAW) - L(r - DT - 10, YAW)) * 0.5, 1), 0.0, 0.0]}
    for limb in WAY:
        x, inn, paw, up = paw_at(limb, r - DT)
        k[limb] = {"tip": [round(x, 3), round(0.11 * up, 3)], "in": round(inn, 3), "paw": round(paw, 1), "toes": round(paw, 1)}
    keys.append(k)
json.dump({"fps": 30, "action": "BranchTurn", "smooth": True, "keys": keys}, open(OUT, "w"), indent=0)
for k in keys: print(k["f"], k["body"], k["side"][1], k["side"][3], k["look"], {l: (k[l]["tip"], k[l]["paw"]) for l in ("arm_left", "leg_right")})
