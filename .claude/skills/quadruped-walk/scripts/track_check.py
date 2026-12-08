"""How far a baked clip is from the tracked points of its reference, part by part.

  blender --background --factory-startup clip.blend --python track_check.py -- calib.json first last
          [--phases 4] [--draw out.jpg 1,8,16,23] [--ref ref_frames_dir] [--dump out.json] [--either-side]

calib.json has "tracks" (track_points.py + track_run.py) and may list more cameras under "views". For frames first..last
of the clip it prints, per camera and body part (head + neck, trunk, tail, each leg), the median distance in cm between
each tracked spot and where the same vertex of our mesh is - over the whole range, and with --phases N split into N
equal stretches (for a cycle: N shares of the cycle, so "the near front leg is 9 cm off in the second quarter").

--draw: on the reference frames of those clip frames (--ref), every tracked spot as a blue dot with a red line to where
our mesh has it. One look says which way a part is off; the numbers only say how much.
--either-side: a leg spot counts as right if it is on that leg OR on the same place of the opposite leg. Use it for
a trot or a run. There the tracker cannot keep two identical legs apart: it stays on whichever paw is on the ground and
hops to the other leg every half cycle (fox trot: the "near hind paw" track was a sawtooth with half the cycle's
period). Without this the legs read 4-5 cm off and the drawing shows spots on one leg tied to our other leg.
--dump: both positions for every frame and point as JSON (metres in the camera's picture plane, x to the right).

An outline score cannot tell a folded leg from a straight one behind the other leg, or a head pulled back from a
neck bent down. These distances can, and they are in centimetres."""
import bpy, sys, json, math, os
import numpy as np
from mathutils import Vector
a = sys.argv[sys.argv.index("--") + 1:]
def opt(n, d=None): return a[a.index(n) + 1] if n in a else d
K0 = json.load(open(a[0])); F0, F1 = int(a[1]), int(a[2]); NPH = int(opt("--phases", 1))
mesh = bpy.data.objects["Lion"]; scn = bpy.context.scene; gname = {g.index: g.name for g in mesh.vertex_groups}
def part(b):
    if b == "head" or b.startswith("neck"): return "head"
    if b.startswith("tail"): return "tail"
    for p in ("arm_left", "arm_right", "leg_left", "leg_right"):
        if b.startswith(p) and not b.endswith("shoulder"): return p
    return "trunk"
V = []
for i, K in enumerate([K0] + [json.load(open(p)) for p in K0.get("views", [])]):
    if not K.get("tracks"): continue
    T = json.load(open(K["tracks"])); az, el = math.radians(K.get("az", 0.0)), math.radians(K.get("el", 0.0))
    d = Vector((math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), math.sin(el))); f = -d; u = (Vector((0, 0, 1)) - d * d.z).normalized(); r = f.cross(u)
    V.append(dict(K=K, name="camera %d (az %.0f)" % (i + 1, K.get("az", 0.0)), r=np.array(r), u=np.array(u), ox=K["ox"] if "ox" in K else K["nose_px"] + K["pxm"],
                  oy=K["oy"] if "oy" in K else K["ground_py"], vid=np.array(T["v"]), xy=np.array(T["xy"]), ok=np.array(T["ok"], bool), names=T["names"],
                  part=[part(gname[max(mesh.data.vertices[j].groups, key=lambda g: g.weight).group]) for j in T["v"]]))
if not V: sys.exit("TRACKCHECK no \"tracks\" in the calibration")
EITHER = "--either-side" in a
if EITHER:                                                 # every tracked leg vertex's twin on the other side (rest pose, y mirrored)
    from mathutils import kdtree
    kd = kdtree.KDTree(len(mesh.data.vertices))
    for v in mesh.data.vertices: kd.insert(v.co, v.index)
    kd.balance()
    for C in V: C["twin"] = np.array([kd.find(Vector((mesh.data.vertices[j].co.x, -mesh.data.vertices[j].co.y, mesh.data.vertices[j].co.z)))[1] for j in C["vid"]])
buf = np.empty(len(mesh.data.vertices) * 3, dtype=np.float32); R = {}; dump = {}; draw = {}
want = [int(x) for x in a[a.index("--draw") + 2].split(",")] if "--draw" in a else []
for fr in range(F0, F1 + 1):
    scn.frame_set(fr); mesh.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.vertices.foreach_get("co", buf); co = buf.reshape(-1, 3)
    ph = min(NPH - 1, int((fr - F0) * NPH / float(F1 - F0 + 1)))
    for ci, C in enumerate(V):
        Kc = C["K"]; ri = int(round(Kc.get("start", 0.0) + (fr - 1) * Kc.get("ref_fps", 24) / Kc.get("anim_fps", 30)))
        if not 0 <= ri < len(C["xy"]): continue
        c = co[C["vid"]]; px = C["ox"] + (c @ C["r"]) * Kc["pxm"]; py = C["oy"] - (c @ C["u"]) * Kc["pxm"]
        dd = np.hypot(px - C["xy"][ri, :, 0], py - C["xy"][ri, :, 1]) / Kc["pxm"] * 100
        if EITHER:
            c2 = co[C["twin"]]; d2 = np.hypot(C["ox"] + (c2 @ C["r"]) * Kc["pxm"] - C["xy"][ri, :, 0], C["oy"] - (c2 @ C["u"]) * Kc["pxm"] - C["xy"][ri, :, 1]) / Kc["pxm"] * 100
            leg = np.array([("arm" in q or "leg" in q) for q in C["part"]]); use2 = leg & (d2 < dd)
            dd = np.where(use2, d2, dd); px = np.where(use2, C["ox"] + (c2 @ C["r"]) * Kc["pxm"], px); py = np.where(use2, C["oy"] - (c2 @ C["u"]) * Kc["pxm"], py)
        for j in range(len(dd)):
            if C["ok"][ri, j]: R.setdefault((ci, C["part"][j], ph), []).append(dd[j]); R.setdefault((ci, C["part"][j], -1), []).append(dd[j])
        if fr in want and ci == 0: draw[fr] = (ri, np.stack([px, py], 1), C["xy"][ri], C["ok"][ri])
        dump.setdefault(str(fr), []).append({"ref": ri, "ours": (np.stack([px - C["ox"], C["oy"] - py], 1) / Kc["pxm"]).round(4).tolist(),
                                             "track": (np.stack([C["xy"][ri, :, 0] - C["ox"], C["oy"] - C["xy"][ri, :, 1]], 1) / Kc["pxm"]).round(4).tolist(), "ok": C["ok"][ri].astype(int).tolist()})
for ci, C in enumerate(V):
    print("TRACKCHECK %s, frames %d-%d, median cm    all  %s" % (C["name"], F0, F1, " ".join("%6s" % ("p%d" % (i + 1)) for i in range(NPH)) if NPH > 1 else ""))
    for pt in ("head", "trunk", "tail", "arm_left", "arm_right", "leg_left", "leg_right"):
        g = lambda k: ("%6.1f" % np.median(R[(ci, pt, k)])) if (ci, pt, k) in R else "     -"
        print("TRACKCHECK   %-10s %s  %s" % (pt, g(-1), " ".join(g(i) for i in range(NPH)) if NPH > 1 else ""))
if opt("--dump"): json.dump({"names": V[0]["names"], "parts": V[0]["part"], "frames": dump}, open(opt("--dump"), "w"))
if want and opt("--ref"):
    im0 = None; tiles = []
    files = sorted(n for n in os.listdir(opt("--ref")) if n.lower().endswith(".png"))
    for fr in want:
        if fr not in draw: continue
        ri, ours, trk, ok = draw[fr]; im = bpy.data.images.load(os.path.join(opt("--ref"), files[ri]), check_existing=False)
        w, h = im.size; px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, -1)[::-1, :, :3].copy(); bpy.data.images.remove(im)
        def dot(x, y, r, col):
            x, y = int(round(x)), int(round(y)); px[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1] = col
        for (ox, oy), (tx, ty), k in zip(ours, trk, ok):
            if not k: continue
            n = int(max(abs(tx - ox), abs(ty - oy))) + 1
            for s in range(n + 1): dot(ox + (tx - ox) * s / n, oy + (ty - oy) * s / n, max(1, w // 1200), (0.9, 0.1, 0.1))
            dot(tx, ty, max(3, w // 320), (0.1, 0.25, 0.9))
        tiles.append(px)
    if tiles:
        sheet = np.concatenate(tiles, axis=1); out = bpy.data.images.new("sheet", sheet.shape[1], sheet.shape[0])
        rgba = np.concatenate([sheet[::-1], np.ones(sheet.shape[:2] + (1,), np.float32)], axis=2); out.pixels = rgba.ravel().tolist()
        out.filepath_raw = a[a.index("--draw") + 1]; out.file_format = "JPEG"; out.save()
        print("TRACKCHECK drawn", a[a.index("--draw") + 1])
