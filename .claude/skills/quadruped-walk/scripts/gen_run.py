# Periodic run (bound / gallop) clip for pose_clip.py: every channel is a function of the cycle phase, keyed at every frame,
# so frame N+1 equals frame 1 exactly in value AND in speed (no seam).  usage: python gen_run.py params.json out_clip.json
# Planted paws move back at one exact ground speed v; swing paths are Hermite curves whose end speed is also -v (no kink at
# touch-down / lift-off). Body channels are short Fourier series: [mean, a1, phase1, a2, phase2] (phases in cycles).
import json, math, sys
import numpy as np
P = json.load(open(sys.argv[1])); N = P["N"]; v = P["v"]          # cycle frames at 30 fps, ground speed (units / frame)
REST = {"arm": 0.790, "leg": 0.110}                                # rest toe tip x (pose_clip POSE line)

def four(c, p):
    m = c[0]
    for h in range(1, (len(c) - 1) // 2 + 1):
        m += c[2 * h - 1] * math.cos(2 * math.pi * h * (p - c[2 * h]))
    return m

def herm(u, y0, y1, m0, m1):
    return (2*u**3 - 3*u**2 + 1)*y0 + (u**3 - 2*u**2 + u)*m0 + (-2*u**3 + 3*u**2)*y1 + (u**3 - u**2)*m1

def pkeys(ks, u):
    """smooth (Catmull-Rom like, monotone-free) curve through [[u, val], ...] on [0, 1], flat at both ends"""
    xs = [k[0] for k in ks]; ys = [k[1] for k in ks]
    for i in range(len(ks) - 1):
        if u <= xs[i + 1] or i == len(ks) - 2:
            h = xs[i + 1] - xs[i]; t = min(max((u - xs[i]) / h, 0), 1)
            def tan(j):
                if j == 0 or j == len(ks) - 1: return 0.0
                return (ys[j + 1] - ys[j - 1]) / (xs[j + 1] - xs[j - 1])
            return herm(t, ys[i], ys[i + 1], tan(i) * h, tan(i + 1) * h)

def limb(L, p):
    g = "arm" if L["name"].startswith("arm") else "leg"; d = L["duty"]; Ls = v * N * d   # stance length
    xc = REST[g] + L["xc"]; s = (p - L["td"]) % 1.0                                 # 0 = touch-down
    if s < d:
        u = s / d; x = xc + Ls / 2 - Ls * u; z = -L.get("sink", 0.0)   # sink: the paw grips below the ground plane (round a trunk's side)
        paw = L["roll"] * max(0.0, (u - L["roll_start"]) / (1 - L["roll_start"])) ** 2 if u > L["roll_start"] else 0.0
        toes = L.get("toe_roll", 0.0) * paw / max(L["roll"], 1e-9)
    else:
        u = (s - d) / (1 - d); T = (1 - d) * N                                       # swing, T frames
        x = herm(u, xc - Ls / 2, xc + Ls / 2, -v * T, -v * T)
        uu = u ** L.get("skew", 1.0); z = -L.get("sink", 0.0) + L["lift"] * math.sin(math.pi * uu) ** 2
        paw = pkeys(L["paw_sw"], u); toes = pkeys(L["toes_sw"], u)
    return x, z, paw, toes

def tail_wave(p, i):
    c = P["tail"]; return c["base"][i] + c["amp"][i] * math.cos(2 * math.pi * (p - c["ph"] - c["lag"] * i))

SG = P.get("angle_sigma", 0.8)                                    # frames: cyclic smoothing of paw / toe angles only
def smooth_ang(L):
    M = 64; ph = np.arange(N * M) / (N * M); a = np.array([limb(L, q)[2:] for q in ph])
    k = np.arange(-int(3 * SG * M), int(3 * SG * M) + 1); w = np.exp(-0.5 * (k / (SG * M)) ** 2); w /= w.sum()
    out = np.zeros_like(a)
    for j in range(2):
        out[:, j] = np.real(np.fft.ifft(np.fft.fft(a[:, j]) * np.fft.fft(np.roll(np.pad(w, (0, N * M - len(w))), -(len(w) // 2)))))
    return out[::M]
ANG = {L["name"]: smooth_ang(L) for L in P["limbs"]}
keys = []
for f in range(1, N + 2):
    p = ((f - 1) / N) % 1.0; B = P["body"]
    k = {"f": f, "body": [four(B["x"], p), four(B["z"], p), four(B["pitch"], p)],
         "spine": [four(c, p) for c in B["spine_f"]] if "spine_f" in B else [four(B["spine"], p) * w for w in B.get("spine_w", [1, 1, 1])],
         "neck": four(B["neck"], p), "head": four(B["head"], p),
         "tail": [four(c, p) for c in P["tail_f"]] if "tail_f" in P else [tail_wave(p, i) for i in range(5)],
         "side": [four(B.get("sway", [0]), p), four(B.get("yaw", [0]), p), four(B.get("roll", [0]), p), four(B.get("cyaw", [0]), p), four(B.get("croll", [0]), p)]}
    for L in P["limbs"]:
        x, z, paw, toes = limb(L, p); paw, toes = ANG[L["name"]][(f - 1) % N]
        k[L["name"]] = {"tip": [x, z], "paw": paw, "toes": toes, "in": L.get("in", 0.0)}
    for side in ("left", "right"):
        if "scap" in B: k["scap_" + side] = four(B["scap"], p)
        elif "scap_" + side in B: k["scap_" + side] = four(B["scap_" + side], p)
    keys.append(k)
json.dump({"fps": 30, "action": P.get("action", "Run"), "keys": keys}, open(sys.argv[2], "w"), indent=0)
print("GEN N %d v %.4f u/f = %.2f u/s, stride %.3f" % (N, v, v * 30, v * N))
