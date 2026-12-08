"""Lay the tail along the ground in a sitting or lying clip, and curl it round to one side.

  blender --background --factory-startup --python lay_tail.py -- baked.blend clip_in.json clip_out.json [--curl 18] [--keys 18,26,32,38]

baked.blend is pose_clip.py's result for clip_in.json (it has the trunk's pose). For every key with a "body" (or only
--keys) the five tail angles are worked out so that the tail's middle line runs at the tail's own half thickness above the
ground: from the root down (or up) to it over two bones, then level. --curl: degrees to the left per bone; a key's own
"curl" (0..1) scales it, so that the tail comes round while the animal goes down. Bake clip_out.json again afterwards.

Why: the fox sat for days with its tail up to 27 cm under the ground. Renders with a ground plane simply hide the part
below it, and no check looked at the tail. The script prints the lowest skin of each tail bone, before and after."""
import bpy, sys, json, math
import numpy as np
from mathutils import Vector, Quaternion
a = sys.argv[sys.argv.index("--") + 1:]
def opt(n, d): return type(d)(a[a.index(n) + 1]) if n in a else d
CURL = opt("--curl", 18.0); ONLY = [int(x) for x in opt("--keys", "").split(",") if x]
bpy.ops.wm.open_mainfile(filepath=a[0]); C = json.load(open(a[1]))
mesh = bpy.data.objects["Lion"]; rig = bpy.data.objects["LionRig"]; scn = bpy.context.scene; T = ["tail_" + x for x in "abcde"]; M = rig.matrix_world
gi = {mesh.vertex_groups[t].index: t for t in T}; ids = {t: [] for t in T}; rad = {t: [] for t in T}
for v in mesh.data.vertices:
    g = max(v.groups, key=lambda g: g.weight)
    if g.group in gi:
        t = gi[g.group]; b = rig.data.bones[t]; ax = (b.tail_local - b.head_local).normalized(); d = v.co - b.head_local
        ids[t].append(v.index); rad[t].append((d - ax * d.dot(ax)).length)
R = {t: float(np.percentile(rad[t], 85)) for t in T}                              # half thickness, the fur tips aside
buf = np.empty(len(mesh.data.vertices) * 3, np.float32)
def lows():
    bpy.context.view_layer.update(); mesh.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.vertices.foreach_get("co", buf); z = buf.reshape(-1, 3)[:, 2]
    return [round(float(z[ids[t]].min()) * 100) for t in T]
def q(pb, ax, d): return Quaternion(pb.bone.matrix_local.to_3x3().inverted() @ Vector(ax), math.radians(d))
print("TAIL half thickness (m):", {t: round(v, 3) for t, v in R.items()})
for k in sorted(C["keys"], key=lambda k: k["f"]):
    cu = k.pop("curl", 1.0)
    if "body" not in k or (ONLY and k["f"] not in ONLY): continue
    scn.frame_set(k["f"]); before = lows(); act = rig.animation_data.action; rig.animation_data.action = None; up, yaw = [], []; prev = None
    for i, t in enumerate(T):
        pb = rig.pose.bones[t]; y = CURL * cu * (0.5 if i == 0 else 1.0); best = None
        bpy.context.view_layer.update(); z0 = (M @ pb.head).z; want = z0 + (R[t] - 0.02 - z0) * (0.6 if i == 0 else 1.0)
        for d in range(-60, 161, 2):
            pb.rotation_quaternion = q(pb, (0, 0, 1), y) @ q(pb, (0, 1, 0), d); bpy.context.view_layer.update(); e = M @ pb.tail; v = e - (M @ pb.head)
            if math.hypot(v.x, v.y) < 0.6 * v.length or (i == 0 and v.x > 0) or (prev and v.normalized().dot(prev) < 0.5): continue   # not steep, away from the body, never folded back on itself
            if best is None or abs(e.z - want) < best[0]: best = (abs(e.z - want), d)
        d = best[1]; pb.rotation_quaternion = q(pb, (0, 0, 1), y) @ q(pb, (0, 1, 0), d); bpy.context.view_layer.update(); prev = ((M @ pb.tail) - (M @ pb.head)).normalized(); up.append(d); yaw.append(round(y, 1))
    k["tail"], k["tail_yaw"] = up, yaw; print("TAIL f%d angles %s | lowest skin (cm) %s -> %s" % (k["f"], up, before, lows())); rig.animation_data.action = act
json.dump(C, open(a[2], "w"), indent=1)
