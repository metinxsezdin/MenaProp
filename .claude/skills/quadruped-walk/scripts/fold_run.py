# Fold a fit_pose.py result over one cycle (gen_run.py clip) back into smooth periodic body channels.
# fold a fit_pose result (keys 1..N) into 2-harmonic Fourier coefficients: python fold_run.py params.json fit.json out_params.json [H=2]
import json, sys, numpy as np
P = json.load(open(sys.argv[1])); K = sorted(json.load(open(sys.argv[2]))["keys"], key=lambda k: k["f"]); H = int(sys.argv[4]) if len(sys.argv) > 4 else 2
N = P["N"]; K = [k for k in K if k["f"] <= N]; p = np.array([(k["f"] - 1) / N for k in K])
def fit(y):
    y = np.array(y); c = [float(y.mean())]
    for h in range(1, H + 1):
        a = 2 * np.mean(y * np.cos(2 * np.pi * h * p)); b = 2 * np.mean(y * np.sin(2 * np.pi * h * p))
        c += [float(np.hypot(a, b)), float(np.arctan2(b, a) / (2 * np.pi * h))]
    return [round(x, 4) for x in c]
B = P["body"]
for i, n in enumerate(("x", "z", "pitch")): B[n] = fit([k["body"][i] for k in K])
B["spine_f"] = [fit([k["spine"][i] for k in K]) for i in range(3)]
B["neck"] = fit([k["neck"] for k in K]); B["head"] = fit([k["head"] for k in K])
if "scap" in K[0]: B["scap"] = fit([k["scap"] for k in K]); B.pop("scap_left", None); B.pop("scap_right", None)
P["tail_f"] = [fit([k["tail"][i] for k in K]) for i in range(5)]
json.dump(P, open(sys.argv[3], "w"), indent=1); print("FOLD", {n: B[n] for n in ("x", "z", "pitch")})
