import bpy, json, sys
a = sys.argv[sys.argv.index("--") + 1:]; t = json.load(open(a[0])); m = bpy.data.objects["Lion"]
g = {x.index: x.name for x in m.vertex_groups}; out = {}
for n, v in zip(t["names"], t["v"]):
    gs = m.data.vertices[v].groups; out[n] = g[max(gs, key=lambda q: q.weight).group] if gs else ""
json.dump(out, open(a[1], "w"), indent=0)
