# Speed of the body over the LeapLog clip and where its logs lie, from the tracked paws. -> leaplog_layout.json
import json, math, numpy as np
exec(open("leap_track.py").read().split("keys = []")[0].replace("OUT = sys.argv[1]", "OUT = None").replace("LAG = float(sys.argv[2]) if len(sys.argv) > 2 else 2.0", "LAG = 2.0"))
VRUN = 6.39; SPF = (16 / NREF) / 30.0                 # seconds of clip per reference frame
def vref(r):                                          # metres per reference frame the body travels (from planted paws on the log)
    run = VRUN * SPF
    pts = [(R0, run), (52, run), (60, 0.13), (72, 0.11), (104, 0.12), (112, 0.14), (120, run), (R1 + 1, run)]
    xs, ys = zip(*pts); return float(np.interp(r, xs, ys))
rs = np.arange(R0, R1 + 1e-6, 0.25); X = np.concatenate([[0.0], np.cumsum([vref(r) * 0.25 for r in rs[:-1]])])
def Xat(r): return float(np.interp(r, rs, X))
# contacts: wrist / ankle joints near the log top (0.63) or the lower landing spot (0.25-0.5), world x = body travel + joint x
big, low = [], []
for r in np.arange(54, 80, 0.5):
    for n in ("arm_left_c", "leg_left_c"):
        j = joint(n, r)
        if abs(j[1] - 0.63) < 0.07: big.append(Xat(r) + j[0])
for r in np.arange(100, 118, 0.5):
    for n in ("arm_left_c", "leg_left_c"):
        j = joint(n, r)
        if 0.22 < j[1] < 0.5: low.append(Xat(r) + j[0])
f_speed = [vref(ref_of(f)) * ref_rate(f) * 30.0 for f in range(1, NF + 1)]
# from the hand-over to the run cycle (leap_track LEAP_END) the paws are the run's: the body goes back to run speed with them
import os as _os
_E = [float(x) for x in _os.environ.get("LEAP_END", "%d,%d" % (NF - 8, NF)).split(",")]
for i in range(NF):
    f = i + 1
    if f >= _E[0]:
        u = min(1.0, (f - _E[0]) / (_E[1] - _E[0])); u = u * u * (3 - 2 * u); v0 = max(f_speed[int(_E[0]) - 1], float(_os.environ.get("LEAP_LAND_MIN", "5.0")))
        f_speed[i] = v0 + (VRUN - v0) * u
for i in range(int(_E[0]) - 8, NF):   # the landing brakes a little, it does not stall
    f_speed[i] = max(f_speed[i], float(_os.environ.get("LEAP_LAND_MIN", "5.0")))   # m per ref frame * ref frames per clip frame * clip frames per s
out = {"frames": NF, "speed": [round(v, 3) for v in f_speed],
       "big": {"from": round(min(big) - 0.25, 2), "to": round(max(big) + 0.35, 2), "top": 0.53},
       "low": {"from": round(min(low) - 0.25, 2), "to": round(max(low) + 0.3, 2), "top": 0.28},
       "travel": round(Xat(R1), 2)}
json.dump(out, open("leaplog_layout.json", "w"), indent=1); print({k: v for k, v in out.items() if k != "speed"}, "speed min %.2f max %.2f" % (min(f_speed), max(f_speed)))
