# first-guess dismount keys: the mount fit run backwards, retimed to the reference (ref 105 on the trunk .. 146 crouched),
# the body raised by the tracked lumbar height while still on the trunk. fit_pose.py --tracks then matches it.
import json, copy, numpy as np
M = r"clip_mount_fit7.json"
mk = json.load(open(M))["keys"]; mf = [k["f"] for k in mk]
t = json.load(open("tracks_f.json")); c = json.load(open("calib_f.json")); pxm = c["pxm"]
i = t["names"].index("c_spine_lumbar"); lum = lambda f: (c["ground_py"] - np.mean([t["xy"][g][i][1] for g in range(f - 1, f + 2)])) / pxm
F0, F1 = 105, 146
MAP = [(105, 106), (125, 86), (129, 71), (137, 56), (141, 41), (146, 16)]
def mapf(f): return float(np.interp(f, [a for a, b in MAP], [b for a, b in MAP]))
def mount_key(g):                    # nearest mount key at or after g (keys hold whole limb dicts, no blending of them)
    j = int(np.argmin([abs(x - g) for x in mf])); return copy.deepcopy(mk[j])
keys = []
for f in list(range(F0, F1, 3)) + [F1]:
    k = mount_key(mapf(f)); dz = max(0.0, lum(f) - lum(127)) if f < 127 else 0.0
    k["body"][1] = round(k["body"][1] + dz, 4)
    for limb in ("arm", "leg", "arm_right", "leg_left", "leg_right", "arm_left"):
        if limb in k and k[limb]["tip"][1] > 0.02: k[limb]["tip"][1] = round(k[limb]["tip"][1] + dz, 4)
    k["f"] = round(1 + (f - F0) * 30 / 24); keys.append(k)
json.dump({"fps": 30, "action": "Dismount", "smooth": True, "keys": keys}, open("clip_dismount.json", "w"), indent=0)
for k in keys: print(k["f"], k["body"], k["arm"]["tip"], k["leg"]["tip"])
