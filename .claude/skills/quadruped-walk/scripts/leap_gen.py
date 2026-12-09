# Running leap for the P2 monkey: one QuadRun cycle in which the hands do not land - the hind feet push, the body flies
# K frames stretched out (arms reaching, legs trailing), the near hand lands, and the run goes on. Starts and ends at run
# phase 0, so Unity can go QuadRun -> Leap -> QuadRun at the cycle's start with no slide.
#   python leap_gen.py run_params.json leap_params.json out_clip.json
import json, math, os, sys
import numpy as np
RUN = sys.argv[1]; LP = json.load(open(sys.argv[2])); OUT = sys.argv[3]
src = open(LP["gen_run"]).read().split("SG = P.get")[0]          # the run generator's functions (four, herm, pkeys, limb)
G = {"__name__": "gen"}; sys_argv = sys.argv; sys.argv = ["gen_run.py", RUN, OUT]; exec(src, G); sys.argv = sys_argv
P, N, four, herm, limb = G["P"], G["N"], G["four"], G["herm"], G["limb"]
L = {l["name"]: l for l in P["limbs"]}; B = P["body"]
K = LP["flight"]                         # frames from the last hind foot leaving to the near hand landing
F_LO = 1 + 0.22 * N                      # leg_left lifts (end of its stance in the run, phase .22)
F_L = F_LO + K                           # arm_right lands (run phase .06)
F_R = F_L + (0.25 - 0.06) * N            # back on the run at phase .25 (both hinds in the air there, near hand planted)
F_END = F_R + (1.0 - 0.25) * N           # run phase 1.0 = 0
NF = int(round(F_END)); print("LEAP frames", NF, "lift-off", round(F_LO, 1), "hand lands", round(F_L, 1), "run again", round(F_R, 1))

def run_at(name, p):
    x, z, paw, toes = limb(L[name], p % 1.0); return np.array([x, z, paw, toes])
def vel(name, p):
    e = 1e-3; return (run_at(name, p + e) - run_at(name, p - e)) / (2 * e) / N    # per frame
def bridge(name, f, f0, p0, f1, p1, lift, paw_mid, toes_mid, trail=0.0):
    """custom path from the run's state at phase p0 (frame f0) to its state at p1 (frame f1)"""
    s = (f - f0) / (f1 - f0); T = f1 - f0; a, b = run_at(name, p0), run_at(name, p1); va, vb = vel(name, p0), vel(name, p1)
    ts = LP.get("tangent", 0.3); x = herm(s, a[0], b[0], va[0] * T * ts, vb[0] * T * ts); z = herm(s, a[1], b[1], va[1] * T * ts, vb[1] * T * ts) + lift * math.sin(math.pi * s) ** 2
    w = math.sin(math.pi * s) ** 2
    if trail: x += trail * math.sin(math.pi * min(1.0, s * 1.5)) ** 2 * (1 - s)     # hind legs stretch back early in the flight
    paw = (1 - s) * a[2] + s * b[2]; toes = (1 - s) * a[3] + s * b[3]
    return np.array([x, max(z, 0.0), paw * (1 - w) + paw_mid * w, toes * (1 - w) + toes_mid * w])

A = LP["arm"]; H = LP["leg"]
def limb_at(name, f):
    if name == "arm_right":                                    # lands at F_L (run .06)
        return bridge(name, f, 1, 0.0, F_L, 0.06, A["lift"], A["paw"], A["toes"]) if f < F_L else run_at(name, 0.06 + (f - F_L) / N)
    if name == "arm_left":                                     # lands at F_L + .24 N (run .30)
        fl = F_L + 0.24 * N
        return bridge(name, f, 1, 0.0, fl, 0.30, A["lift"], A["paw"], A["toes"]) if f < fl else run_at(name, 0.30 + (f - fl) / N)
    if name == "leg_right":                                    # lifts at once (run 0), trails, back on the run at F_R
        return bridge(name, f, 1, 0.0, F_R, 0.25, H["lift"], H["paw"], H["toes"], H.get("trail", 0.0)) if f < F_R else run_at(name, 0.25 + (f - F_R) / N)
    if name == "leg_left":                                     # pushes to F_LO as in the run, then flies
        if f < F_LO: return run_at(name, (f - 1) / N)
        return bridge(name, f, F_LO, 0.22, F_R, 0.25, H["lift"], H["paw"], H["toes"], H.get("trail", 0.0)) if f < F_R else run_at(name, 0.25 + (f - F_R) / N)

def body_at(f):
    """run body, phase-warped over the leap, plus the flight: a ballistic rise, nose up then down, stretched spine"""
    if f >= F_R: p = 0.25 + (f - F_R) / N; s = None
    else: s = (f - 1) / (F_R - 1); p = 0.25 * s
    out = {k: four(B[k], p) for k in ("x", "z", "pitch", "neck", "head", "scap")}
    sp = [four(c, p) for c in B["spine_f"]]; tl = [four(c, p) for c in P["tail_f"]]
    if s is not None:
        u = min(max((f - F_LO + LP["rise_early"]) / (F_L - F_LO + LP["rise_early"]), 0.0), 1.0)    # flight 0..1
        bump = math.sin(math.pi * u)
        out["z"] += LP["height"] * bump
        out["pitch"] += LP["pitch"] * math.cos(math.pi * u) * bump ** 0.5 * -1      # nose up (-) at take-off, down (+) before landing
        out["head"] -= 0.6 * LP["pitch"] * math.cos(math.pi * u) * bump ** 0.5 * -1
        sp = [v + LP["stretch"] * bump for v in sp]
        tl[0] += LP["tail"] * bump
    return out, sp, tl

keys = []
for f in range(1, NF + 1):
    bo, sp, tl = body_at(float(f))
    k = {"f": f, "body": [bo["x"], bo["z"], bo["pitch"]], "spine": sp, "neck": bo["neck"], "head": bo["head"], "tail": tl,
         "scap_left": bo["scap"], "scap_right": bo["scap"]}
    for name in L:
        v = limb_at(name, float(f)); k[name] = {"tip": [float(v[0]), float(v[1])], "paw": float(v[2]), "toes": float(v[3]), "in": L[name].get("in", 0.0)}
    keys.append(k)
# smooth the angle channels a little (frames), keep tips exact
for name in L:
    for ch in ("paw", "toes"):
        a = np.array([k[name][ch] for k in keys]); w = np.array([1, 2, 1]) / 4.0
        b = a.copy(); b[1:-1] = np.convolve(a, w, "valid")
        for k, v in zip(keys, b): k[name][ch] = float(v)
json.dump({"fps": 30, "action": LP.get("action", "Leap"), "keys": keys}, open(OUT, "w"), indent=0)
