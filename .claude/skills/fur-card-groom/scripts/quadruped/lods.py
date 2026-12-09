"""Phone LODs of a rigged quadruped's fur (groom.py's "Fur"): the monkey's 03_optimize.py, for a coat that follows a rig.

  blender --background --factory-startup --python lods.py -- fur.blend out_dir version [--save rig.blend]

Every card is scored by how much of it can be seen (parallel rays from 40 directions); each card is compared with the
cards of its own neighbourhood and a removed card hands its weight to its neighbours, so thin-coated places (legs,
belly, tail) thin out evenly instead of going bald. The survivors are made wider and cheaper:
  LOD0  half the cards, 1.27 x wider, 3 triangles a card
  LOD1  a quarter,      1.75 x wider, 3 triangles
  LOD2  a fifth,        2.2 x wider,  1 triangle
Each LOD keeps the cards' colours, their transferred normals ("fur_n" + custom normals) and their skin weights, and is
parented to LionRig with an Armature modifier. They are named Fur_LOD0..2 and marked fur = 1, lod = n; the full coat
stays in the file, hidden, marked fur_src = 1 (the clips take the LODs, not it).

Writes out_dir/renders/<version>_{src,lod0,lod1,lod2}_{q,side,rim}.png, out_dir/renders/<version>_lods.png (rows: full,
LOD0, LOD1, LOD2) and out_dir/<version>_lods.json: per LOD cards, triangles and, per view, the silhouette overlap with
the full coat and the mean colour difference (of 255). --save writes the LODs into rig.blend (the clips' rig)."""
import bpy, sys, os, json, time, heapq
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

a = sys.argv[sys.argv.index("--") + 1:]
SRC, OUT, VER = a[:3]; SAVE = a[a.index("--save") + 1] if "--save" in a else None
os.makedirs(os.path.join(OUT, "renders"), exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=SRC)
fo = bpy.data.objects["Fur"]; bo = bpy.data.objects["Lion"]; rig = bpy.data.objects["LionRig"]; fm = fo.data
for o in [o for o in bpy.data.objects if o.get("lod") is not None]: bpy.data.objects.remove(o)
if rig.animation_data: rig.animation_data.action = None
bpy.context.view_layer.update()
def get(m, n, w): x = np.empty(len(m) * w, np.float32); m.foreach_get(n, x); return x.reshape(-1, w)
V = get(fm.vertices, "co", 3).astype(float); C = get(fm.color_attributes["Col"].data, "color_srgb", 4); NN = get(fm.attributes["fur_n"].data, "vector", 3)
K = len(V) // 7; assert len(V) == K * 7 and len(fm.polygons) == K * 5, "Fur is not groom.py's 7-vertex cards"
V = V.reshape(K, 7, 3); C = C.reshape(K, 7, 4); NN = NN.reshape(K, 7, 3)
gnames = [g.name for g in fo.vertex_groups]; Wc = np.zeros((K, len(gnames)))
for vx in fm.vertices:                                          # every vertex of a card has its root's weights
    if vx.index % 7: continue
    for g in vx.groups: Wc[vx.index // 7, g.group] = g.weight
norm = lambda x: x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)
T = np.array([(0, 1, 3), (0, 3, 2), (2, 3, 5), (2, 5, 4), (4, 5, 6)])
bm = bo.data; bm.calc_loop_triangles(); bv = get(bm.vertices, "co", 3).astype(float) @ np.array(bo.matrix_world)[:3, :3].T + np.array(bo.matrix_world)[:3, 3]
bf = np.empty(len(bm.loop_triangles) * 3, np.int32); bm.loop_triangles.foreach_get("vertices", bf); bf = bf.reshape(-1, 3)
F = (T[None] + 7 * np.arange(K)[:, None, None]).reshape(-1, 3)
size = float((bv.max(0) - bv.min(0)).max())
cache = os.path.join(OUT, "vis_%s.npy" % VER)
if os.path.exists(cache) and len(np.load(cache)) == K: vis = np.load(cache)
else:
    t0 = time.time(); bvh = BVHTree.FromPolygons(np.r_[V.reshape(-1, 3), bv].tolist(), np.r_[F, bf + K * 7].tolist()); vis = np.zeros(K)
    i = np.arange(40); z = 1 - 1.45 * (i + .5) / 40; ph = i * 2.399963; D = np.stack([np.sqrt(1 - z * z) * np.cos(ph), np.sqrt(1 - z * z) * np.sin(ph), z], 1)
    step = size * .0035
    for d in D:
        a_ = norm(np.cross(d, [0, 0, 1.])); b_ = np.cross(d, a_); P_ = V.reshape(-1, 3); u, w = P_ @ a_, P_ @ b_
        for x in np.arange(u.min(), u.max(), step):
            for y in np.arange(w.min(), w.max(), step):
                h = bvh.ray_cast(Vector(a_ * x + b_ * y + d * size * 2), Vector(-d))[2]
                if h is not None and h < len(F): vis[h // 5] += 1
    np.save(cache, vis); print("LOD rays s", round(time.time() - t0))
ctr = V.mean(1); kd = KDTree(K); [kd.insert(x, i) for i, x in enumerate(ctr)]; kd.balance()
nb = [[j for _, j, _ in kd.find_n(x, 60)] for x in ctr]
w = (vis + .5) / np.array([vis[b].mean() + .5 for b in nb]) ** .9
alive = np.ones(K, bool); hq = [(w[i], i) for i in range(K)]; heapq.heapify(hq); order = []
while hq:
    a_, i = heapq.heappop(hq)
    if not alive[i] or a_ < w[i] - 1e-12: continue
    alive[i] = False; order.append(i); k = [j for j in nb[i][1:] if alive[j]][:4]
    for j in k: w[j] += a_ / len(k); heapq.heappush(hq, (w[j], j))
order = np.array(order); print("LOD cards", K, "never seen", int((vis == 0).sum()))
mat = fm.materials[0] if fm.materials else None

def build(name, lod, keepq, widen, tris):
    keep = np.sort(order[int(K * keepq):]); v = V[keep]; c = C[keep]; n = NN[keep]
    L_, R_ = [0, 2, 4], [1, 3, 5]; mid = (v[:, L_] + v[:, R_]) / 2; hw = (v[:, R_] - v[:, L_]) / 2 * widen
    if tris == 3:
        f = .35; m1 = mid[:, 1] * (1 - f) + mid[:, 2] * f; h1 = (hw[:, 1] * (1 - f) + hw[:, 2] * f) * 1.08; h0 = hw[:, 0]
        nv = np.stack([mid[:, 0] - h0, mid[:, 0] + h0, m1 - h1, m1 + h1, v[:, 6]], 1)
        cc = np.stack([c[:, 0], c[:, 1], c[:, 2] * (1 - f) + c[:, 4] * f, c[:, 3] * (1 - f) + c[:, 5] * f, c[:, 6]], 1)
        nn = np.stack([n[:, 0], n[:, 1], norm(n[:, 2] + n[:, 4]), norm(n[:, 3] + n[:, 5]), n[:, 6]], 1); t = [(0, 1, 3), (0, 3, 2), (2, 3, 4)]; us = [(0, 0), (1, 0), (0, .45), (1, .45), (.5, 1)]
    else:
        nv = np.stack([mid[:, 0] - hw[:, 1] * 1.15, mid[:, 0] + hw[:, 1] * 1.15, v[:, 6]], 1); cc = np.stack([c[:, 2], c[:, 3], c[:, 6]], 1)
        nn = np.stack([n[:, 0], n[:, 1], n[:, 6]], 1); t = [(0, 1, 2)]; us = [(0, 0), (1, 0), (.5, 1)]
    k, s_ = nv.shape[:2]; tt = (np.array(t)[None] + s_ * np.arange(k)[:, None, None]).reshape(-1, 3)
    P_ = nv.reshape(-1, 3); N_ = nn.reshape(-1, 3); Q = cc.reshape(-1, 4)
    me = bpy.data.meshes.new(name); me.from_pydata(P_.tolist(), [], tt.tolist()); o = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(o)
    ul = me.uv_layers.new(name="UVMap"); ul.data.foreach_set("uv", np.tile(np.array(us), (k, 1))[tt.ravel()].astype(np.float32).ravel())
    x = me.color_attributes.new("Col", "BYTE_COLOR", "POINT"); x.data.foreach_set("color_srgb", np.clip(Q, 0, 1).astype(np.float32).ravel()); me.color_attributes.active_color = x
    x = me.attributes.new("fur_n", "FLOAT_VECTOR", "POINT"); x.data.foreach_set("vector", N_.astype(np.float32).ravel())
    me.polygons.foreach_set("use_smooth", [True] * len(tt)); me.normals_split_custom_set_from_vertices(N_.tolist())
    if mat: me.materials.append(mat)
    groups = [o.vertex_groups.new(name=g) for g in gnames]
    for ci, card in enumerate(keep):
        idx = list(range(ci * s_, ci * s_ + s_))
        for gi_ in np.nonzero(Wc[card] > 1e-3)[0]: groups[gi_].add(idx, float(Wc[card, gi_]), "REPLACE")
    o.parent = rig; o.matrix_parent_inverse = rig.matrix_world.inverted(); m_ = o.modifiers.new("Armature", "ARMATURE"); m_.object = rig
    o["fur"] = 1; o["lod"] = lod
    print("LOD", name, "cards", k, "tris", len(tt)); return o, k, len(tt)

L0 = build("Fur_LOD0", 0, .50, 1.27, 3); L1 = build("Fur_LOD1", 1, .75, 1.75, 3); L2 = build("Fur_LOD2", 2, .80, 2.2, 1)
lods = [L0[0], L1[0], L2[0]]
s = bpy.context.scene; s.render.engine = "BLENDER_EEVEE"; s.view_settings.view_transform = "Standard"
s.render.image_settings.file_format = "PNG"; s.render.image_settings.color_mode = "RGBA"; s.render.resolution_x, s.render.resolution_y = 900, 675
s.world = bpy.data.worlds.new("w"); s.world.use_nodes = True; s.world.node_tree.nodes["Background"].inputs[0].default_value = (.80, .81, .84, 1)
cam = bpy.data.cameras.new("c"); cam.type = "ORTHO"; co = bpy.data.objects.new("c", cam); s.collection.objects.link(co); s.camera = co
for o in bpy.data.objects:
    if o.type == "CURVE": o.hide_render = True
sun = mat.node_tree.nodes.get("SUN") if mat else None
mid_ = (bv.min(0) + bv.max(0)) / 2
views = dict(q=((1, -.75, .3), 1.15, (.45, .55, .75)), side=((0, -1, 0), 1.1, (.45, .55, .75)), rim=((0, -1, .05), 1.1, (.2, 1, .45)))
def px(p):
    im = bpy.data.images.load(p); x = np.empty(im.size[0] * im.size[1] * 4, np.float32); im.pixels.foreach_get(x); r = x.reshape(im.size[1], im.size[0], 4)[..., :3].copy(); bpy.data.images.remove(im); return r
sets = [("src", fo)] + [("lod%d" % i, o) for i, o in enumerate(lods)]; rep = {"cards_full": K, "lods": []}
diff = {n: {} for n, _ in sets[1:]}; tiles = {}
for vn, (d, sc, sd) in views.items():
    if sun:
        q = norm(np.array(sd, float)); [setattr(sun.inputs[i], "default_value", float(q[i])) for i in range(3)]
    dv = Vector(d).normalized(); cam.ortho_scale = sc * size; co.location = Vector(mid_) + dv * size * 3; co.rotation_euler = dv.to_track_quat("Z", "Y").to_euler()
    base = None
    for n, o in sets:
        for _, x in sets: x.hide_render = x is not o
        p = os.path.join(OUT, "renders", "%s_%s_%s.png" % (VER, n, vn)); s.render.filepath = p; bpy.ops.render.render(write_still=True); a_ = px(p); tiles[(n, vn)] = a_
        if base is None: base = a_; mk = (abs(a_ - a_[0, 0]).max(2) > .02)
        else:
            m2 = abs(a_ - a_[0, 0]).max(2) > .02; un = mk | m2
            diff[n][vn] = {"overlap": round(float((mk & m2).sum() / un.sum()), 4), "colour_diff_255": round(float(abs(a_ - base)[un].mean() * 255), 2)}
for (n, o), (_, k, t) in zip(sets[1:], (L0, L1, L2)): rep["lods"].append({"name": o.name, "cards": int(k), "tris": int(t), "views": diff[n]})
rep["full_tris"] = len(F)
h, w_ = 675, 900; sheet = np.ones((h * 4, w_ * 3, 4), np.float32)
for r_, (n, _) in enumerate(sets):
    for c_, vn in enumerate(views):
        sheet[(3 - r_) * h:(4 - r_) * h, c_ * w_:(c_ + 1) * w_, :3] = tiles[(n, vn)]
img = bpy.data.images.new("lods", w_ * 3, h * 4); img.pixels.foreach_set(sheet.ravel()); img.filepath_raw = os.path.join(OUT, "renders", "%s_lods.png" % VER); img.file_format = "PNG"; img.save()
json.dump(rep, open(os.path.join(OUT, "%s_lods.json" % VER), "w"), indent=1)
bpy.data.objects.remove(co)
if sun:
    for i, x in enumerate(norm(np.array([.45, .55, .75]))): sun.inputs[i].default_value = float(x)
fo.hide_render = True; fo.hide_set(True); fo["fur"] = 0; fo["fur_src"] = 1
for o in lods: o.hide_render = o is not L0[0]
L1[0].hide_set(True); L2[0].hide_set(True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "fur_%s.blend" % VER), copy=True)
if SAVE: bpy.ops.wm.save_as_mainfile(filepath=SAVE)
print("LOD DONE", json.dumps(rep))
