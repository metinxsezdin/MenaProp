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
#           [--uv-method charts|smart] [--no-thin]
# Two separate Tripo generations never make a real high/low pair (compass1: rays 20x further than a decimated low,
# 4.5% of the low facing the other way), so the low is made FROM the high instead: decimate to the face budget,
# Smart UV Project, then bake the high's Tripo base colour onto the low's new UVs with Cycles. The low then sits on the
# high by construction (no alignment needed) and the colour lines up with the baked relief.
# Geometry of that low (lowpoly_geo.py, same day): wire-like parts (chains, rods) get their own share of the triangle
# budget (--no-thin = one plain collapse as before), sliver triangles are turned, and the UVs are a few large charts
# with a stretch limit instead of Smart UV Project's thousand crumbs (--uv-method smart = the old layout).
# pair.json "geometry" holds the numbers (islands, UV area used, stretch, slivers, wire triangles).
#
# EDITED LOW (manual fix loop, 2026-12-05): <high> <edit/<name>_low_edit.fbx> <out_dir> <name> --edited-low [--tex N]
# The user's own edit of the low the pipeline made (tripo/edit_low.py export). Its UVs are kept; the base colour is
# baked from the high onto them (its old texture belongs to the old UVs). It already sits in the high's space, so it is
# left where it is unless it is clearly off (low->high median above EDIT_ALIGN_PCT, e.g. moved as a whole): then it is
# fitted like a separate low, with "as is" as one of the candidates. --no-align keeps it in place in every case.
#
# OUTSIDE LOW (2026-12-06): <high> <candidates/c<n>.glb|fbx|obj> <out_dir> <name> --outside-low [--tex N]
# (.obj: a ZBrush ZRemesher candidate, quads, no UVs: unwrapped here)
# A low-poly that was not made from this high: a Tripo candidate (Smart Mesh, Tripo's retopology) or a file the user
# downloaded from the Tripo website. It is always fitted onto the high (it comes in its own space), keeps its UVs when
# it has them (otherwise it is unwrapped here), and gets the high's colour baked onto it like an edited low.
#
# FOLLOW (2026-12-08): [--follow <before.obj> <after.obj>]...  with an edited / outside low
# The low was sculpted (Nomad): before and after are the same mesh before and after the sculpt. The high moves with it:
# every high vertex takes the move of the nearest point on "before". Without this the bake projects the sculpted low
# onto the old shape. Several pairs are applied in order (one sculpt after another).
import json, math, os, sys
import bpy, bmesh
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

args = sys.argv[sys.argv.index("--") + 1:]
high_src, low_src, out, name = args[:4]
from_high = low_src == "FROM_HIGH"
do_align = "--no-align" not in args and not from_high
edited = "--edited-low" in args and not from_high
outside = "--outside-low" in args and not from_high and not edited
EDIT_ALIGN_PCT = 0.5        # median low->high, % of the high's diagonal; a low made from the high sits far below it
face_target = int(args[args.index("--faces") + 1]) if "--faces" in args else 5000
tex_size = int(args[args.index("--tex") + 1]) if "--tex" in args else 2048
uv_method = args[args.index("--uv-method") + 1] if "--uv-method" in args else "charts"
if uv_method not in ("charts", "smart"):
    raise SystemExit("PAIR ERROR --uv-method must be charts or smart")
thin_parts = "--no-thin" not in args
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lowpoly_geo as geo  # noqa: E402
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
    elif path.lower().endswith(".obj"):                # a ZBrush ZRemesher candidate (zbrush/)
        bpy.ops.wm.obj_import(filepath=path)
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


def follow(high, before_src, after_src):
    """Move the high with a sculpt of its low; returns the largest move of the low in % of the size."""
    b, a = import_model(before_src, "before"), import_model(after_src, "after")
    bv, av = verts(b), verts(a)
    if len(bv) != len(av):
        raise SystemExit("PAIR ERROR the sculpt's before and after meshes do not match")
    off = av - bv
    size = float(np.linalg.norm(bv.max(0) - bv.min(0))) or 1.0
    most = float(np.linalg.norm(off, axis=1).max()) / size * 100
    b.data.calc_loop_triangles()
    tris = np.empty(len(b.data.loop_triangles) * 3, np.int32)
    b.data.loop_triangles.foreach_get("vertices", tris)
    tris = tris.reshape(-1, 3)
    if most > 1e-4:
        tree = BVHTree.FromPolygons([Vector(v) for v in bv], tris.tolist())
        pts = verts(high)
        nor = np.empty(len(pts) * 3, np.float32)
        high.data.vertex_normals.foreach_get("vector", nor)
        nor = nor.reshape(-1, 3)
        hit, idx = np.empty((len(pts), 3)), np.empty(len(pts), np.int64)
        for i, p in enumerate(pts):
            v, n = Vector(p), Vector(nor[i])
            co, fn, k, d = tree.find_nearest(v)
            if fn.dot(n) < 0:                       # a thin part: the nearest face is on its other side
                same = [c for c in tree.find_nearest_range(v, max(d * 4, size * 0.02)) if c[1].dot(n) > 0.2]
                if same:
                    co, fn, k, d = min(same, key=lambda c: c[3])
            hit[i], idx[i] = co, k
        t = tris[idx]
        p0, e1, e2 = bv[t[:, 0]], bv[t[:, 1]] - bv[t[:, 0]], bv[t[:, 2]] - bv[t[:, 0]]
        w = hit - p0
        d11, d12, d22 = (e1 * e1).sum(1), (e1 * e2).sum(1), (e2 * e2).sum(1)
        dw1, dw2 = (w * e1).sum(1), (w * e2).sum(1)
        den = d11 * d22 - d12 * d12
        ok = den > 1e-20
        den = np.where(ok, den, 1.0)
        u = np.clip(np.where(ok, (d22 * dw1 - d12 * dw2) / den, 0), 0, 1)
        v = np.clip(np.where(ok, (d11 * dw2 - d12 * dw1) / den, 0), 0, 1)
        s = np.maximum(u + v, 1.0)
        u, v = u / s, v / s
        set_verts(high, pts + off[t[:, 0]] * (1 - u - v)[:, None] + off[t[:, 1]] * u[:, None] + off[t[:, 2]] * v[:, None])
    for o in (b, a):
        bpy.data.objects.remove(o, do_unlink=True)
    return round(most, 3)


def high_has_texture(obj):
    for slot in obj.material_slots:
        m = slot.material
        if m and m.node_tree and any(n.type == "TEX_IMAGE" and n.image for n in m.node_tree.nodes):
            return True
    return False


def make_low(high):
    """Low-poly copy of the high: weld, decimate to the face budget (triangles), smooth by angle, UV unwrap."""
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
    info = geo.decimate_low(low, face_target, diag, thin=thin_parts, say=say)
    info.update(geo.fix_slivers(low, diag))
    say("decimated to %d tris (target %d), slivers %d -> %d" % (
        faces_and_tris(low)[1], face_target, info["slivers_before"], info["slivers"]))
    only(low)
    try:
        bpy.ops.object.shade_smooth_by_angle(angle=math.radians(60))
    except Exception:                               # noqa: BLE001  older Blender
        bpy.ops.object.shade_smooth()
    info["uv_method"] = uv_method
    if uv_method == "charts":
        try:
            geo.uv_charts(low, say=say)
        except Exception as e:                      # noqa: BLE001  a run must not die on the UVs: the old way still works
            say("WARNING uv charts failed (%s): Smart UV Project used" % e)
            if bpy.context.object and bpy.context.object.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
            info["uv_method"] = "smart (charts failed)"
    if info["uv_method"] != "charts":
        geo.uv_smart(low)
    info["uv"] = geo.uv_report(low.data, diag)
    say("uv", json.dumps(info["uv"]))
    return low, info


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
report = {"diag": diag}
if from_high:
    textured = high_has_texture(high)
    if not textured:
        say("WARNING the high has no texture: the base colour will be flat grey")
    low, geometry = make_low(high)
    report["geometry"] = geometry
    basecolor = os.path.join(out, name + "_basecolor.png")
    bake_basecolor(high, low, basecolor)
else:
    low = import_model(low_src, "low")
follows = [args[i + 1:i + 3] for i, x in enumerate(args) if x == "--follow"] if edited or outside else []
if follows:
    report["follow_pct"] = [follow(high, b, a) for b, a in follows]
    hv = verts(high)
    lo_h, hi_h = hv.min(0), hv.max(0)
    report["diag"] = diag = float(np.linalg.norm(hi_h - lo_h))
    say("the high follows the sculpt: largest move %s%% of the size" % report["follow_pct"])

# ---- base colour from the low's material (glb: packed image; fbx: embedded or next to the file)
if edited and not (low.data.polygons and low.data.uv_layers):
    raise SystemExit("PAIR ERROR the edited low has %s" % ("no faces" if not low.data.polygons else "no UVs"))
if outside:
    if not low.data.polygons:
        raise SystemExit("PAIR ERROR the low model has no faces")
    low.data.materials.clear()
    if not low.data.uv_layers:
        say("the low has no UVs: unwrapping it")
        try:
            geo.uv_charts(low, say=say)
        except Exception as e:                      # noqa: BLE001  same fallback as make_low
            say("WARNING uv charts failed (%s): Smart UV Project used" % e)
            if bpy.context.object and bpy.context.object.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
            geo.uv_smart(low)
for slot in ([] if from_high or edited or outside else low.material_slots):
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
if not basecolor and not edited and not outside:  # the edited low gets its colour baked after the alignment
    say("WARNING no base colour texture found on the low model")

# ---- alignment
high_tree = bvh(high)
lv = verts(low)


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
                "max_pct": round(float(d.max()), 3), "p50_pct": round(float(np.median(d)), 3)}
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
if edited:
    # Exported from the low this script made, so it already sits on the high: a fit would undo the user's placement
    # and ICP pulls a deliberately changed part back. Fitted only when it is clearly off (moved / scaled as a whole).
    # The median says which: a local edit, however large, leaves most of the low on the high (median stays ~0.05%);
    # a moved low has every vertex off.
    lth = report["before"]["low_to_high"]["p50_pct"]
    do_align = do_align and lth > EDIT_ALIGN_PCT
    report["edited_low"] = {"low_to_high_p50_pct": lth, "limit_pct": EDIT_ALIGN_PCT, "aligned": do_align}
    say("edited low: low->high median %.3f%% (limit %.1f%%): %s" % (lth, EDIT_ALIGN_PCT, "fitting it" if do_align else "kept in place"))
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
    best = ("as_is", report["before"], lv, 0) if edited else None      # an edited low may already be best where it is
    tried = {"as_is": report["before"]} if edited else {}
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

if edited or outside:
    # the old texture belongs to the old UVs: bake the high's colour onto the user's UVs (after any fit)
    low.data.materials.clear()
    for p in low.data.polygons:
        p.material_index = 0
    basecolor = os.path.join(out, name + "_basecolor.png")
    bake_basecolor(high, low, basecolor)

# ---- export
def export_fbx(obj, path):
    for o in bpy.data.objects:
        o.select_set(o is obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.export_scene.fbx(filepath=path, use_selection=True, object_types={"MESH"}, path_mode="STRIP",
                             mesh_smooth_type="FACE", add_leaf_bones=False, bake_space_transform=False)


low_fbx = os.path.join(out, name + "_low.fbx")
high_fbx = os.path.join(out, name + "_high.fbx")
for p in ([] if edited else low.data.polygons):     # the user's own flat / smooth shading stays
    p.use_smooth = True
export_fbx(low, low_fbx)
export_fbx(high, high_fbx)
lf, lt = faces_and_tris(low)
hf, ht = faces_and_tris(high)
report.update({"low_fbx": low_fbx, "high_fbx": high_fbx, "basecolor": basecolor,
               "low_faces": lf, "low_tris": lt, "high_faces": hf, "high_tris": ht,
               "low_has_uv": bool(low.data.uv_layers), "low_from_high": from_high,
               "outside_low": outside,
               "high_textured": high_has_texture(high) if from_high or edited or outside else None})
with open(os.path.join(out, "pair.json"), "w", encoding="utf-8") as f:
    json.dump(report, f, indent=1)
say("DONE low %d faces / %d tris, high %d tris" % (lf, lt, ht))
