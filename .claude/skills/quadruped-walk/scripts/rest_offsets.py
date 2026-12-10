# offset of each tracked named point's vertex from its joint, in the rest pose, side view (model X forward, Z up)
import bpy, json, sys
q = json.load(open(sys.argv[sys.argv.index("--") + 1])); out = sys.argv[sys.argv.index("--") + 2]
arm = bpy.data.objects["LionRig"]; me = bpy.data.objects["Lion"]
res = {}
for p in q["points"]:
    n = p["name"]
    if n.startswith("s") and n[1:].isdigit(): continue
    b = arm.data.bones.get(n)
    if not b: continue
    v = me.matrix_world @ me.data.vertices[p["v"]].co; h = arm.matrix_world @ b.head_local
    res[n] = {"dx": v.x - h.x, "dz": v.z - h.z, "joint": [h.x, h.z]}
json.dump(res, open(out, "w"), indent=1); print("OFFS", {k: (round(v["dx"], 3), round(v["dz"], 3)) for k, v in res.items()})
