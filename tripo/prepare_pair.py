# High + low model pair for the Painter high-to-low bake (2026-12-05).
#   blender -b --factory-startup --python prepare_pair.py -- <high.glb|fbx> <low.glb|fbx> <out_dir> <name> [--no-align]
# The two models come from separate Tripo generations of the same image (HD v3.5 = high, Smart Mesh P2 = low), so
# they do not overlap exactly. This script:
#   1 imports both (glb or fbx), joins each into one object and applies its transforms
#   2 moves the LOW onto the HIGH: bounding-box fit (centre + uniform scale), then rigid ICP (rotation + translation)
#      the low keeps its own UVs and texture; only its vertex positions move
#   3 measures how far apart they still are (low->high and high->low, % of the high's bbox diagonal)
#   4 writes <name>_low.fbx, <name>_high.fbx, <name>_basecolor.png (from the low's material) and pair.json
#
# LOW FROM HIGH (2026-12-05, the default flow now; pass FROM_HIGH as the low):
#   blender -b --factory-startup --python prepare_pair.py -- <high.glb|fbx> FROM_HIGH <out_dir> <name> [--faces 5000]
# Two separate Tripo generations never make a real high/low pair (compass1: rays 20x further than a decimated low,
# 4.5% of the low facing the other way), so the low is made FROM the high instead: decimate to the face budget,
# Smart UV Project, then bake the high's Tripo base colour onto the low's new UVs with Cycles. The low then sits on the
# high by construction (no alignment needed) and the colour lines up with the baked relief.
import json, math, os, sys
import bpy, bmesh
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

args = sys.argv[sys.argv.index("--") + 1:]
high_src, low_src, out, name = args[:4]
from_high = low_src == "FROM_HIGH"
do_align = "--no-align" not in args and not from_high
face_target = int(args[args.index("--faces") + 1]) if "--faces" in args else 5000
tex_size = int(args[args.index("--tex") + 1]) if "--tex" in args else 2048
os.makedirs(out, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)


def say(*a):
    print("PAIR", *a, flush=True)


def import_model(path, label):
    before = set(bpy.data.objects)
    if path.lower().endswith(".fbx"):
        try:
            bpy.ops.wm.fbx_import(filepath=path)       # Blender 4.5+ built-in importer
        except Exception:                               # noqa: BLE001
            bpy.ops.import_scene.fbx(filepath=path)
    else:
        bpy.ops.import_scene.gltf(filepath=path)
    meshes = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    if not meshes:
        raise SystemExit("PAIR ERROR no mesh in %s model" % label)
    for o in bpy.data.objects:
        o.select_set(False)
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    obj.parent = None
    obj.name = obj.data.name = "%s_%s" % (name, label)
    obj.data.transform(obj.matrix_world)                # bake the world transform into the vertices
    obj.matrix_world = Matrix.Identity(4)
    # drop the empties / armature nodes the importer made
    for o in [o for o in bpy.data.objects if o not in before and o is not obj]:
        bpy.data.objects.remove(o, do_unlink=True)
    return obj


def verts(obj):
    a = np.empty(len(obj.data.vertices) * 3, dtype=np.float64)
    obj.data.vertices.foreach_get("co", a)
    return a.reshape(-1, 3)


def set_verts(obj, a):
    obj.data.vertices.foreach_set("co", a.astype(np.float32).ravel())
    obj.data.update()


def bvh(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    t = BVHTree.FromBMesh(bm)
    bm.free()
    return t


def sample(a, n, seed):
    if len(a) <= n:
        return a
    return a[np.random.default_rng(seed).choice(len(a), n, replace=False)]


def dists(points, tree):
    d = np.empty(len(points))
    near = np.empty((len(points), 3))
    for i, p in enumerate(points):
        hit = tree.find_nearest(Vector(p))
        if hit[0] is None:
            near[i] = p; d[i] = np.inf
        else:
            near[i] = hit[0]; d[i] = hit[3]
    return d, near


def rigid(src, dst):
    """Rotation + translation that moves src onto dst (Kabsch), as a 4x4 numpy matrix."""
    ms, md = src.mean(0), dst.mean(0)
    u, _, vt = np.linalg.svd((dst - md).T @ (src - ms))
    d = np.eye(3)
    if np.linalg.det(u) * np.linalg.det(vt) < 0:
        d[2, 2] = -1
    r = u @ d @ vt
    m = np.eye(4); m[:3, :3] = r; m[:3, 3] = md - r @ ms
    return m


def apply(m, a):
    return a @ m[:3, :3].T + m[:3, 3]


def faces_and_tris(obj):
    p = obj.data.polygons
    return len(p), sum(len(f.vertices) - 2 for f in p)


def only(obj, *more):
    for o in bpy.data.objects:
        o.select_set(o is obj or o in more)
    bpy.context.view_layer.objects.active = obj


def high_has_texture(obj):
    for slot in obj.material_slots:
        m = slot.material
        if m and m.node_tree and any(n.type == "TEX_IMAGE" and n.image for n in m.node_tree.nodes):
            return True
    return False


def make_low(high):
    """Low-poly copy of the high: weld, decimate to the face budget (triangles), smooth by angle, Smart UV Project."""
    low = high.copy()
    low.data = high.data.copy()
    low.name = low.data.name = "%s_low" % name
    bpy.context.scene.collection.objects.link(low)
    low.data.materials.clear()
    bm = bmesh.new(); bm.from_mesh(low.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=diag * 1e-5)
    bm.to_mesh(low.data); bm.free()
    while low.data.uv_layers:
        low.data.uv_layers.remove(low.data.uv_layers[0])
    only(low)
    for attempt in range(3):                       # collapse can land a little above the target: correct once or twice
        tris = faces_and_tris(low)[1]
        if tris <= face_target:
            break
        m = low.modifiers.new("dec", "DECIMATE")
        m.decimate_type = "COLLAPSE"; m.ratio = face_target / tris * 0.98; m.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier=m.name)
    say("decimated to %d tris (target %d)" % (faces_and_tris(low)[1], face_target))
    try:
        bpy.ops.object.shade_smooth_by_angle(angle=math.radians(60))
    except Exception:                               # noqa: BLE001  older Blender
        bpy.ops.object.shade_smooth()
    low.data.uv_layers.new(name="UVMap")
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.004, area_weight=0.0, correct_aspect=True)
    bpy.ops.object.mode_set(mode="OBJECT")
    return low


def bake_basecolor(high, low, path):
    """High's base colour -> low's UVs (Cycles, selected to active, colour only, no lighting)."""
    img = bpy.data.images.new(name + "_basecolor", tex_size, tex_size, alpha=False)
    mat = bpy.data.materials.new(name + "_low")
    mat.use_nodes = True
    nt = mat.node_tree
    tex = nt.nodes.new("ShaderNodeTexImage"); tex.image = img
    for n in nt.nodes:
        n.select = False
    tex.select = True; nt.nodes.active = tex
    nt.links.new(tex.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
    low.data.materials.append(mat)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 1
    sc.render.bake.margin = 16
    only(low, high)
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, use_selected_to_active=True,
                        cage_extrusion=diag * 0.01, max_ray_distance=diag * 0.03, margin=16, use_clear=True)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    say("basecolor baked from the high", path, tuple(img.size))


high = import_model(high_src, "high")
hv = verts(high)
lo_h, hi_h = hv.min(0), hv.max(0)
diag = float(np.linalg.norm(hi_h - lo_h))
say("high verts", len(hv), "bbox", np.round(hi_h - lo_h, 4).tolist(), "diag", round(diag, 4))
basecolor = ""
if from_high:
    textured = high_has_texture(high)
    if not textured:
        say("WARNING the high has no texture: the base colour will be flat grey")
    low = make_low(high)
    basecolor = os.path.join(out, name + "_basecolor.png")
    bake_basecolor(high, low, basecolor)
else:
    low = import_model(low_src, "low")

# ---- base colour from the low's material (glb: packed image; fbx: embedded or next to the file)
for slot in ([] if from_high else low.material_slots):
    m = slot.material
    if not (m and m.node_tree):
        continue
    for n in m.node_tree.nodes:
        if n.type == "TEX_IMAGE" and n.image and any(l.to_socket.name == "Base Color" for l in n.outputs["Color"].links):
            img = n.image
            basecolor = os.path.join(out, name + "_basecolor.png")
            img.filepath_raw = basecolor
            img.file_format = "PNG"
            img.save()
            say("basecolor", basecolor, tuple(img.size))
            break
    if basecolor:
        break
if not basecolor:
    say("WARNING no base colour texture found on the low model")

# ---- alignment
high_tree = bvh(high)
lv = verts(low)
report = {"diag": diag}


def measure(lv_now, tag):
    low_s = sample(lv_now, 6000, 1)
    d_lh, _ = dists(low_s, high_tree)
    set_verts(low, lv_now)
    low_tree = bvh(low)
    d_hl, _ = dists(sample(hv, 20000, 2), low_tree)
    r = {}
    for k, d in (("low_to_high", d_lh), ("high_to_low", d_hl)):
        d = d[np.isfinite(d)] / diag * 100.0
        r[k] = {"mean_pct": round(float(d.mean()), 3), "p95_pct": round(float(np.percentile(d, 95)), 3),
                "max_pct": round(float(d.max()), 3)}
    say(tag, json.dumps(r))
    return r


def icp(lv_in):
    """Rigid ICP of the low's vertices against the high surface; returns (moved vertices, iterations)."""
    pts = sample(lv_in, 5000, 3)
    total = np.eye(4)
    prev = None
    for it in range(40):
        d, near = dists(pts, high_tree)
        keep = d <= np.percentile(d, 90)               # ignore the worst 10% (parts that exist only in one model)
        m = rigid(pts[keep], near[keep])
        pts = apply(m, pts)
        total = m @ total
        err = float(d[keep].mean())
        if prev is not None and abs(prev - err) < diag * 1e-6:
            break
        prev = err
    return apply(total, lv_in), it + 1


def score(r):
    return r["low_to_high"]["mean_pct"] + r["high_to_low"]["mean_pct"]


report["before"] = measure(lv, "before")
if do_align:
    # Bounding-box fit, two ways (Tripo normalises each model on its own, and Smart Mesh often makes a flat object
    # thicker than HD does: compass1, 2026-12-05, low 0.25 vs high 0.11 deep):
    #   uniform:  same centre, same largest size (keeps the low's proportions)
    #   per_axis: same centre, same size on every axis (the low takes the high's proportions; HD is the truer shape)
    # each followed by rigid ICP; the one with the smallest distance in both directions wins.
    l0, l1 = lv.min(0), lv.max(0)
    c_low, c_high = (l0 + l1) / 2, (lo_h + hi_h) / 2
    size_low, size_high = np.maximum(l1 - l0, 1e-9), hi_h - lo_h
    fits = {"uniform": (lv - c_low) * float(size_high.max() / size_low.max()) + c_high,
            "per_axis": (lv - c_low) * (size_high / size_low) + c_high}
    best = None
    tried = {}
    for name_fit, start in fits.items():
        moved, iters = icp(start)
        for tag, cand in ((name_fit, start), (name_fit + "+icp", moved)):
            r = measure(cand, tag)
            tried[tag] = r
            if best is None or score(r) < score(best[1]):
                best = (tag, r, cand, iters)
    lv = best[2]
    report.update(after=best[1], fit=best[0], fits_tried={k: round(score(v), 3) for k, v in tried.items()},
                  icp={"iterations": best[3], "used": best[0].endswith("+icp")},
                  scale_per_axis=[round(float(v), 4) for v in size_high / size_low])
    say("chosen fit", best[0], json.dumps(report["fits_tried"]))
    set_verts(low, lv)
else:
    report["after"] = report["before"]

# ---- export
def export_fbx(obj, path):
    for o in bpy.data.objects:
        o.select_set(o is obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.export_scene.fbx(filepath=path, use_selection=True, object_types={"MESH"}, path_mode="STRIP",
                             mesh_smooth_type="FACE", add_leaf_bones=False, bake_space_transform=False)


low_fbx = os.path.join(out, name + "_low.fbx")
high_fbx = os.path.join(out, name + "_high.fbx")
for p in low.data.polygons:
    p.use_smooth = True
export_fbx(low, low_fbx)
export_fbx(high, high_fbx)
lf, lt = faces_and_tris(low)
hf, ht = faces_and_tris(high)
report.update({"low_fbx": low_fbx, "high_fbx": high_fbx, "basecolor": basecolor,
               "low_faces": lf, "low_tris": lt, "high_faces": hf, "high_tris": ht,
               "low_has_uv": bool(low.data.uv_layers), "low_from_high": from_high,
               "high_textured": high_has_texture(high) if from_high else None})
with open(os.path.join(out, "pair.json"), "w", encoding="utf-8") as f:
    json.dump(report, f, indent=1)
say("DONE low %d faces / %d tris, high %d tris" % (lf, lt, ht))
