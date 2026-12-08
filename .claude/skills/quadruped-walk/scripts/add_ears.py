"""Adds two bones per ear to a rig made by build_rig.py: blender -b --factory-startup --python add_ears.py -- in.blend out.blend"""
import bpy, sys
from mathutils import Vector
src, dst = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.open_mainfile(filepath=src)
rig = bpy.data.objects["LionRig"]; ob = bpy.data.objects["Lion"]; me = ob.data
BASE, MID, TIP = Vector((.685, .125, 1.17)), Vector((.705, .14, 1.25)), Vector((.73, .165, 1.34))
def ss(a, b, x): t = max(0., min(1., (x - a) / (b - a))); return t * t * (3 - 2 * t)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT"); eb = rig.data.edit_bones
for side, s in (("left", 1), ("right", -1)):
    f = lambda v: Vector((v.x, v.y * s, v.z))
    a = eb.new(f"ear_{side}_a"); a.head, a.tail, a.parent = f(BASE), f(MID), eb["head"]
    b = eb.new(f"ear_{side}_b"); b.head, b.tail, b.parent, b.use_connect = f(MID), f(TIP), a, True
bpy.ops.object.mode_set(mode="OBJECT")
NB = [[] for _ in me.vertices]
for e in me.edges: NB[e.vertices[0]].append(e.vertices[1]); NB[e.vertices[1]].append(e.vertices[0])
ax = TIP - BASE; L2 = ax.length_squared; head = ob.vertex_groups["head"]; n = {}
for side, s in (("left", 1), ("right", -1)):
    ga, gb = (ob.vertex_groups.new(name=f"ear_{side}_{k}") for k in "ab")
    # Everything above the crown (z 1.22) is ear, inner edge included; below it only the part away from the middle of the head.
    # Holding the inner edge with the skull made the ear crumple instead of tilting.
    W, T = {}, {}
    for v in me.vertices:
        p = ob.matrix_world @ v.co; y = p.y * s
        if y <= 0. or p.z < 1.1 or p.x < .5: continue
        T[v.index] = t = (Vector((p.x, y, p.z)) - BASE).dot(ax) / L2
        W[v.index] = ss(.0, .5, t) * max(ss(.04, .1, y), ss(1.21, 1.245, p.z))
    for _ in range(6):
        W = {i: .5 * w + .5 * sum(W.get(j, 0.) for j in NB[i]) / max(1, len(NB[i])) for i, w in W.items()}
    for v in me.vertices:
        w = W.get(v.index, 0.); t = T.get(v.index, 0.)
        if w <= .004: continue
        tip = ss(.4, .9, t)
        for g in list(v.groups): ob.vertex_groups[g.group].add([v.index], g.weight * (1 - w), "REPLACE")
        ga.add([v.index], w * (1 - tip), "REPLACE"); gb.add([v.index], w * tip, "REPLACE"); n[side] = n.get(side, 0) + 1
print("EARS verts", n, "bones", len(rig.data.bones), "worst weight sum error", max(abs(1 - sum(g.weight for g in v.groups)) for v in me.vertices), "max influences", max(sum(g.weight > 1e-3 for g in v.groups) for v in me.vertices))
bpy.ops.wm.save_as_mainfile(filepath=dst)
