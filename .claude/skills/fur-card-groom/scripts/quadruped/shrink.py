"""Shrink a rigged quadruped to its furless body, measured against a furless picture of it, so the fur cards can go on
without the coat getting twice as thick. The rig, the weights and the clips stay; only the skin moves inward.

  blender --background --factory-startup --python shrink.py -- rig.blend sheet_dir bare_sheet.png out_dir [--save] [--max 0.15]

sheet_dir is fur_sheet.py's output (furry_<view>.png, sheet.json); bare_sheet.png is the same 2 by 2 sheet with the fur
taken off (an image model, "same layout, same scale"). For every view the silhouettes are compared: where the furry
outline stands outside the furless one, the distance is how much coat there is. A vertex takes the distances of the
views in which it lies on the outline (weight (1 - |n.d|)^2), averaged, then smoothed over the mesh and capped, and the
vertex moves that far along its smoothed normal. Bare parts (paws, nose) measure about 0 and stay.

The two pictures do not line up perfectly (an image model moves things a few pixels): each bare panel is shifted so
that its paws (the lowest band of the outline, bare in both) sit where the furry paws are.

Writes out_dir/shrink.json (per view: overlap of the furry and of the shrunk outline with the furless one, the shift
used, the shrink range), out_dir/shrunk_<view>.png and out_dir/shrink_check.png (per view: furless picture with the
shrunk outline in red and the old one in blue). --save writes the shrunk mesh into rig.blend after keeping the old file
as rig_furry.blend next to it."""
import bpy, sys, os, json, shutil
import numpy as np
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view

a = sys.argv[sys.argv.index("--") + 1:]
RIG, SD, BARE, OUT = a[:4]; SAVE = "--save" in a; MAXS = float(a[a.index("--max") + 1]) if "--max" in a else .15
os.makedirs(OUT, exist_ok=True)
J = json.load(open(os.path.join(SD, "sheet.json"))); S = J["size"]
bpy.ops.wm.open_mainfile(filepath=RIG)
ob = bpy.data.objects["Lion"]; rig = bpy.data.objects.get("LionRig"); me = ob.data
HID = {o.name: o.hide_render for o in bpy.data.objects}
for o in list(bpy.data.objects):
    if o not in (ob, rig): o.hide_render = True
ACT = rig.animation_data.action if rig and rig.animation_data else None
if rig and rig.animation_data: rig.animation_data.action = None
bpy.context.view_layer.update()
norm = lambda x: x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)
MW = np.array(ob.matrix_world); MI = np.linalg.inv(MW)
v0 = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", v0); v0 = v0.reshape(-1, 3)
v = v0 @ MW[:3, :3].T + MW[:3, 3]; nv = len(v)
me.calc_loop_triangles(); F = np.empty(len(me.loop_triangles) * 3, int); me.loop_triangles.foreach_get("vertices", F); F = F.reshape(-1, 3)
E = np.empty(len(me.edges) * 2, int); me.edges.foreach_get("vertices", E); E = E.reshape(-1, 2); deg = np.bincount(E.ravel(), minlength=nv)[:, None]
def smooth(x, n, unit=False):
    for _ in range(n):
        b = np.zeros_like(x); np.add.at(b, E[:, 0], x[E[:, 1]]); np.add.at(b, E[:, 1], x[E[:, 0]]); x = .5 * x + .5 * b / np.maximum(deg, 1)
        if unit: x = norm(x)
    return x
def normals(p):
    fn = np.cross(p[F[:, 1]] - p[F[:, 0]], p[F[:, 2]] - p[F[:, 0]]); N = np.zeros((nv, 3))
    for k in range(3): np.add.at(N, F[:, k], fn)
    return norm(N)
SN = smooth(normals(v), 30, True)

def load(path, size=None):
    im = bpy.data.images.load(path)
    if size and tuple(im.size) != size: im.scale(*size)
    w, h = im.size; x = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(x); bpy.data.images.remove(im); return x.reshape(h, w, 4)[..., :3]
def mask(img):
    bg = np.median(np.r_[img[:8].reshape(-1, 3), img[-8:].reshape(-1, 3), img[:, :8].reshape(-1, 3), img[:, -8:].reshape(-1, 3)], 0)
    m = np.abs(img - bg).max(2) > .06
    m &= ~(img.min(2) > .97)                                   # the white lines between panels
    for _ in range(2): m = grow(m)                              # close small gaps, then back
    for _ in range(2): m = shrinkm(m)
    return m
def grow(m):
    o = m.copy(); o[1:] |= m[:-1]; o[:-1] |= m[1:]; o[:, 1:] |= m[:, :-1]; o[:, :-1] |= m[:, 1:]; return o
def shrinkm(m): return ~grow(~m)
def dist_out(m, cap=120):                                       # pixels outside m: steps of growth until covered
    d = np.full(m.shape, cap, np.float32); d[m] = 0; cur = m.copy()
    for k in range(1, cap):
        nxt = grow(cur)
        if k % 2 == 0: nxt |= np.roll(np.roll(cur, 1, 0), 1, 1) | np.roll(np.roll(cur, -1, 0), -1, 1)   # diagonal every second step
        new = nxt & ~cur; d[new] = k * (1.0 if k % 2 else 1.0); cur = nxt
        if cur.all(): break
    return d
def paws(m):                                                    # ground row and the paws' x centre
    rows = np.nonzero(m.any(1))[0]
    if not len(rows): return None
    g = rows.min(); h = rows.max() - g; band = m[g:g + max(3, int(.06 * h))]   # Blender rows start at the bottom
    cols = np.nonzero(band.any(0))[0]; return g, (cols.min() + cols.max()) / 2

bare_all = load(BARE, (2 * S, 2 * S))
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c")); bpy.context.scene.collection.objects.link(cam); bpy.context.scene.camera = cam
cam.data.type = "ORTHO"; cam.data.ortho_scale = J["scale"]; cam.data.clip_end = 100
sc = bpy.context.scene; sc.render.resolution_x = sc.render.resolution_y = S
px = J["scale"] / S
look = Vector(J["look"]); ctr = J["centre"]
views = {}
for n, d in J["views"].items():
    r, c = J["layout"][n]; rows = slice(S, 2 * S) if r == 0 else slice(0, S); cols = slice(0, S) if c == 0 else slice(S, 2 * S)
    furry = mask(load(os.path.join(SD, "furry_%s.png" % n))); bare = mask(bare_all[rows, cols].copy())
    pf, pb = paws(furry), paws(bare)
    dy, dx = (int(round(pf[0] - pb[0])), int(round(pf[1] - pb[1]))) if pf and pb else (0, 0)
    bare = np.roll(np.roll(bare, dy, 0), dx, 1)
    dv = Vector(d); tgt = look.copy()
    if n in ("front", "back"): tgt.y = ctr[1]
    else: tgt.x = ctr[0]
    cam.location = tgt + dv * 10 * J["scale"]; cam.rotation_euler = (-dv).to_track_quat("-Z", "Y").to_euler(); bpy.context.view_layer.update()
    uv = np.array([world_to_camera_view(sc, cam, Vector(p))[:2] for p in v])
    pix = np.clip((uv * S).astype(int), 0, S - 1)
    views[n] = dict(d=np.array(d, float), furry=furry, bare=bare, dist=dist_out(bare), pix=pix, shift=[dx, dy], cam=(cam.location.copy(), cam.rotation_euler.copy()))
    print("SHRINK view", n, "shift px", dx, dy, "furry px", int(furry.sum()), "bare px", int(bare.sum()))

num = np.zeros(nv); den = np.zeros(nv)
for n, V in views.items():
    w = (1 - np.abs(SN @ V["d"])) ** 2
    inside = V["furry"][V["pix"][:, 1], V["pix"][:, 0]]          # only where the model itself is drawn
    amt = V["dist"][V["pix"][:, 1], V["pix"][:, 0]] * px
    w = w * inside; num += w * amt; den += w
amount = np.where(den > .05, num / np.maximum(den, 1e-9), 0)
amount = np.clip(smooth(amount[:, None], 10)[:, 0], 0, MAXS)
vn = v - SN * amount[:, None]
lp = vn @ MI[:3, :3].T + MI[:3, 3]
me.vertices.foreach_set("co", lp.ravel()); me.update()

# check: render the shrunk outline in each view and compare with the furless one
s = bpy.context.scene; s.render.engine = "BLENDER_WORKBENCH"; s.display.shading.light = "FLAT"; s.display.shading.color_type = "SINGLE"
s.display.shading.single_color = (0, 0, 0); s.display.shading.background_type = "VIEWPORT"; s.display.shading.background_color = (1, 1, 1)
s.render.image_settings.file_format = "PNG"; s.render.image_settings.color_mode = "RGB"; s.view_settings.view_transform = "Standard"
rep = {"views": {}, "shrink": {"max": round(float(amount.max()), 4), "mean": round(float(amount.mean()), 4),
                               "p95": round(float(np.percentile(amount, 95)), 4), "moved_over_1cm": int((amount > .01).sum()), "vertices": nv}}
iou = lambda x, y: float((x & y).sum() / max(1, (x | y).sum()))
check = np.ones((2 * S, 2 * S, 3), np.float32)
for n, V in views.items():
    cam.location, cam.rotation_euler = V["cam"]; f = os.path.join(OUT, "shrunk_%s.png" % n); s.render.filepath = f; bpy.ops.render.render(write_still=True)
    sh = load(f).max(2) < .5
    rep["views"][n] = {"overlap_before": round(iou(V["furry"], V["bare"]), 4), "overlap_after": round(iou(sh, V["bare"]), 4), "shift_px": V["shift"]}
    r, c = J["layout"][n]; rows = slice(S, 2 * S) if r == 0 else slice(0, S); cols = slice(0, S) if c == 0 else slice(S, 2 * S)
    t = np.where(V["bare"][..., None], .72, .95) * np.ones(3)
    t[V["furry"] & ~grow(shrinkm(V["furry"]))] = (.1, .3, 1); t[sh & ~shrinkm(sh)] = (1, .1, .1)
    check[rows, cols] = t
im = bpy.data.images.new("chk", 2 * S, 2 * S); im.pixels.foreach_set(np.dstack([check, np.ones((2 * S, 2 * S))]).astype(np.float32).ravel())
im.filepath_raw = os.path.join(OUT, "shrink_check.png"); im.file_format = "PNG"; im.save()
json.dump(rep, open(os.path.join(OUT, "shrink.json"), "w"), indent=1)
bpy.data.objects.remove(cam)
if SAVE:
    keep = os.path.join(os.path.dirname(RIG), os.path.splitext(os.path.basename(RIG))[0] + "_furry.blend")
    if not os.path.exists(keep): shutil.copy2(RIG, keep)
    for o in bpy.data.objects: o.hide_render = HID.get(o.name, o.hide_render)
    if ACT: rig.animation_data.action = ACT
    bpy.ops.wm.save_as_mainfile(filepath=RIG)
print("SHRINK DONE", json.dumps(rep))
