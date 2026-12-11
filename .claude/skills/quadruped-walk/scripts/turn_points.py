"""Pick points on the model's surface to follow through a reference clip with a point tracker (track_run.py).

  blender --background --factory-startup --python track_points.py -- rig.blend calib.json out_queries.json [--n 50] [--frame 0]

For one camera (calib.json: the side calibration, or a view_calib.py one with az / el / ox / oy) it takes the rest pose,
finds the vertices this camera really sees (nearest to it, and not on the outline's edge, where a tracker slides off
onto the backdrop), and writes for each chosen vertex its number and the pixel it falls on in the reference frame where
the animal stands in its rest pose (--frame, counted from 0; the frame the calibration was made on).

Chosen: one vertex next to every joint this camera sees (named after the bone, so the result can be read), then more
spread evenly over the visible surface until there are --n.

Why vertices and not joints: a tracker follows a spot on the skin. A joint sits inside the body, so from any camera
but the pure side view its picture is somewhere else than the skin spot in front of it. fit_pose.py compares the tracked
pixel with where that same vertex of the posed mesh lands, which is exact in every camera."""
import bpy, sys, json, math
import numpy as np
from mathutils import Vector
a = sys.argv[sys.argv.index("--") + 1:]
def opt(n, d): return type(d)(a[a.index(n) + 1]) if n in a else d
src, K, out = a[0], json.load(open(a[1])), a[2]; N = opt("--n", 50); FRAME = opt("--frame", 0)
bpy.ops.wm.open_mainfile(filepath=src)
rig = bpy.data.objects["LionRig"]; mesh = bpy.data.objects["Lion"]
if rig.animation_data: rig.animation_data.action = None
for pb in rig.pose.bones: pb.rotation_mode = "QUATERNION"; pb.rotation_quaternion = (1, 0, 0, 0); pb.location = (0, 0, 0)
# TURNED ROUND: the rest pose yawed 180 degrees, slid along x to where it overlaps the mask of --frame best
import os as _os
YAW = opt("--yaw", 180.0); rig.rotation_mode = "XYZ"; rig.rotation_euler = (0.0, 0.0, math.radians(YAW))
def _world():
    bpy.context.view_layer.update(); e = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get()); c = np.empty(len(mesh.data.vertices) * 3, dtype=np.float32); e.data.vertices.foreach_get("co", c)
    c = c.reshape(-1, 3); M = np.array(mesh.matrix_world, dtype=np.float32); return c @ M[:3, :3].T + M[:3, 3]
_im = bpy.data.images.load(_os.path.join(K["masks"], "%04d.png" % (FRAME + 1))); _a = np.array(_im.pixels[:], dtype=np.float32).reshape(_im.size[1], _im.size[0], -1)[::-1, :, 0] > 0.5
_ox = K["nose_px"] + K["pxm"]; _oy = K["ground_py"]; _best = (-1, 0.0)
rig.location = (0, 0, 0); _c0 = _world()
for _i in range(-150, 151):
    _sh = _i * 0.01; _px = np.clip((_ox - (_c0[:, 0] + _sh) * K["pxm"]).astype(int) // 4, 0, _a.shape[1] // 4 - 1); _py = np.clip((_oy - _c0[:, 2] * K["pxm"]).astype(int) // 4, 0, _a.shape[0] // 4 - 1)
    _m = np.zeros((_a.shape[0] // 4, _a.shape[1] // 4), bool); _m[_py, _px] = True
    _r = _a[::4, ::4][:_m.shape[0], :_m.shape[1]]; _iou = (_m & _r).sum() / max(1, (_m | _r).sum())
    if _iou > _best[0]: _best = (_iou, _sh)
rig.location = (_best[1], 0, 0); print("TURNPOINTS yaw %.0f best shift %.2f m, coarse overlap %.2f" % (YAW, _best[1], _best[0]))
bpy.context.view_layer.update()
ev = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get()); nv = len(mesh.data.vertices)
co = np.empty(nv * 3, dtype=np.float32); ev.data.vertices.foreach_get("co", co); co = co.reshape(-1, 3); _Mw = np.array(mesh.matrix_world, dtype=np.float32); co = co @ _Mw[:3, :3].T + _Mw[:3, 3]
az, el = math.radians(K.get("az", 0.0)), math.radians(K.get("el", 0.0))                        # the camera of match_cam.py / fit_pose.py
d = Vector((math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), math.sin(el))); f = -d
u = (Vector((0, 0, 1)) - d * d.z).normalized(); r = f.cross(u)
ox = K["ox"] if "ox" in K else K["nose_px"] + K["pxm"]; oy = K["oy"] if "oy" in K else K["ground_py"]; pxm = K["pxm"]
R, U, D = (np.array(v, dtype=np.float32) for v in (r, u, d))
px = ox + (co @ R) * pxm; py = oy - (co @ U) * pxm; dep = co @ D                                # dep: larger = nearer the camera
C = 6; W, H = int(K["width"] // C) + 2, int(K["height"] // C) + 2                                # a coarse depth picture, 6-pixel cells
cx = np.clip((px / C).astype(int), 1, W - 2); cy = np.clip((py / C).astype(int), 1, H - 2)
zb = np.full((H, W), -1e9, dtype=np.float32); np.maximum.at(zb, (cy, cx), dep)
def spread(m, n, grow=True):                                                                     # grow / shrink a cell mask by n cells
    src = m if grow else ~m; o = src.copy()
    for dy in range(-n, n + 1):
        for dx in range(-n, n + 1): o |= np.roll(np.roll(src, dy, 0), dx, 1)
    return o if grow else ~o
near = zb.copy()
for dy in (-1, 0, 1):
    for dx in (-1, 0, 1): near = np.maximum(near, np.roll(np.roll(zb, dy, 0), dx, 1))
occ = spread(spread(zb > -1e8, 1), 1, False)                                                     # close the cells no vertex fell in (large flat faces)
inner = spread(occ, 2, False)                                                                    # two cells (12 pixels) inside the outline
seen = (dep >= near[cy, cx] - 0.04) & inner[cy, cx]
gname = {g.index: g.name for g in mesh.vertex_groups}; dom = [""] * nv
for v in mesh.data.vertices:
    if v.groups: dom[v.index] = gname[max(v.groups, key=lambda g: g.weight).group]
dom = np.array(dom); ids = np.nonzero(seen)[0]; pts = []; used = set()
for b in rig.data.bones:                                                                         # one vertex next to every joint the camera sees
    p = np.array(rig.matrix_world @ b.head_local, dtype=np.float32); jx, jy = ox + float(p @ R) * pxm, oy - float(p @ U) * pxm
    fam = {b.name} | ({b.parent.name} if b.parent else set())
    c = ids[np.isin(dom[ids], list(fam))]
    if not len(c): continue
    dist = np.hypot(px[c] - jx, py[c] - jy); i = int(c[np.argmin(dist)])
    if dist.min() > 0.06 * pxm or i in used: continue
    used.add(i); pts.append({"name": b.name, "v": i, "xy": [float(px[i]), float(py[i])]})
if len(ids) and len(pts) < N:                                                                    # then spread the rest evenly (farthest point first)
    P = co[ids]; far = np.full(len(ids), 1e9, dtype=np.float32)
    for q in pts: far = np.minimum(far, np.linalg.norm(P - co[q["v"]], axis=1))
    if not pts: far[:] = np.linalg.norm(P - P.mean(0), axis=1)
    while len(pts) < N:
        j = int(np.argmax(far)); i = int(ids[j])
        if far[j] < 0.02: break
        pts.append({"name": "s%d" % len(pts), "v": i, "xy": [float(px[i]), float(py[i])]}); far = np.minimum(far, np.linalg.norm(P - co[i], axis=1))
json.dump({"frame": FRAME, "width": K["width"], "height": K["height"], "points": pts}, open(out, "w"), indent=1)
print("TRACKPOINTS %d points (%d next to joints) of %d vertices this camera sees -> %s" % (len(pts), sum(1 for q in pts if not q["name"].startswith("s") or not q["name"][1:].isdigit()), len(ids), out))
