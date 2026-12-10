# leg targets read off the reference: the near (right) foot follows its tracked ankle - on the bark (toes up) until
# ref 133, on the ground from 137; the far (left) foot touches the ground first (ref 129, the mask's lowest point by
# the trunk), from 137 it stands a step ahead of the right one.
import json, numpy as np
t = json.load(open("tracks_f.json")); c = json.load(open("calib_f.json")); ox = c["nose_px"] + c["pxm"]; pxm = c["pxm"]
i = t["names"].index("c_leg_right_c")
def ank(r):
    g = [x for x in range(int(r) - 1, int(r) + 2)]
    return float(np.mean([(ox - t["xy"][x][i][0]) / pxm for x in g])), float(np.mean([(640 - t["xy"][x][i][1]) / pxm for x in g]))
FOOT = 0.33
k3 = json.load(open("clip_dismount_fit3.json"))
for k in k3["keys"]:
    r = 105 + (k["f"] - 1) * 24 / 30; ax, az = ank(r)
    if r <= 134:
        R = {"tip": [round(ax + 0.05, 3), round(az + FOOT * 0.9, 3)], "paw": -80, "toes": -71}
    else:
        R = {"tip": [round(min(0.12, ax + FOOT), 3), 0.0], "paw": 0, "toes": 0}
    if r < 128:
        L = {"tip": [round(R["tip"][0] + 0.02, 3), round(R["tip"][1] - 0.18, 3)], "paw": -80, "toes": -71}
    elif r < 131:
        L = {"tip": [0.05, 0.55], "paw": -40, "toes": -30}
    elif r <= 134:
        L = {"tip": [0.12, 0.0], "paw": 0, "toes": 0}
    else:
        L = {"tip": [round(min(0.12, R["tip"][0] + 0.08), 3), 0.0], "paw": 0, "toes": 0}
    k["leg"] = dict(R); k["leg_right"] = dict(R); k["leg_left"] = dict(L)
    print(k["f"], round(r), "R", R["tip"], "L", L["tip"])
json.dump(k3, open("clip_dismount_legs.json", "w"), indent=0)
