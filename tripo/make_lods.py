# LODs + collision mesh of the finished low-poly, for Unity (2026-12-05).
#   blender -b --factory-startup --python make_lods.py -- <low.fbx> <out.fbx> <name>
#           [--ratios 0.5,0.25] [--hulls auto|N] [--hull-tris 64] [--seams free|lock] [--report out.json]
# Objects in the FBX:
#   <name>_LOD0            the low as it is
#   <name>_LOD1, _LOD2     collapse-decimated copies (about 50% / 25% of the triangles). They keep LOD0's UV layout and
#                          material, so the same textures work. Unity builds a LODGroup from the _LODn suffixes.
#   <name>_collider        convex hull, at most --hull-tris triangles, grown so that it still contains every vertex.
#                          A prop that one hull fits badly (a balance scale: hull 10x the volume) gets a few hulls
#                          instead: <name>_collider_01, _02, ... (k-means parts, one hull each). No material.
# --seams lock keeps every UV border vertex in place; measured worse (scales1: stops at 61% of the triangles and the
# texture drifts more, p95 1.9% against 0.7%, because the collapses are forced into the island interiors). Default free.
# Also a module: make_unity_fbx.py --lods calls build() so the published FBX carries the same objects.
# Why collapse and not un-subdivide / planar: the low is an irregular triangle mesh; collapse keeps the UVs by
# interpolating them, and the check below measures how far the texture moved on the surface.
import json, math, os, sys
import bpy, bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def say(*a):
    print("LODS", *a, flush=True)


def only(obj):
    for o in bpy.data.objects:
        o.select_set(o is obj)
    bpy.context.view_layer.objects.active = obj


def tri_count(obj):
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


def tri_data(me):
    """(co[T,3,3], uv[T,3,2]) of the mesh's triangles (uv is None without a UV layer)."""
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    vi = np.empty(n * 3, dtype=np.int64); me.loop_triangles.foreach_get("vertices", vi)
    li = np.empty(n * 3, dtype=np.int64); me.loop_triangles.foreach_get("loops", li)
    co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co)
    uv = None
    if me.uv_layers.active:
        uv = np.empty(len(me.loops) * 2); me.uv_layers.active.data.foreach_get("uv", uv)
        uv = uv.reshape(-1, 2)[li].reshape(n, 3, 2)
    return co.reshape(-1, 3)[vi].reshape(n, 3, 3), uv


def seam_verts(me):
    """Vertices on a UV island border (the UV differs between the faces around the vertex) or on an open edge."""
    uv = np.empty(len(me.loops) * 2); me.uv_layers.active.data.foreach_get("uv", uv); uv = uv.reshape(-1, 2)
    lv = np.empty(len(me.loops), dtype=np.int64); me.loops.foreach_get("vertex_index", lv)
    first = {}
    seam = set()
    for l, v in enumerate(lv):
        v = int(v)
        if v not in first:
            first[v] = uv[l]
        elif abs(uv[l] - first[v]).max() > 1e-5:
            seam.add(v)
    return seam


def make_lod(src, lod_name, ratio, seams="free"):
    o = src.copy(); o.data = src.data.copy(); o.name = o.data.name = lod_name
    for c in src.users_collection:
        c.objects.link(o)
    only(o)
    m = o.modifiers.new("lod", "DECIMATE")
    m.decimate_type = "COLLAPSE"; m.ratio = ratio; m.use_collapse_triangulate = True
    if seams == "lock" and o.data.uv_layers.active:
        # weight 0 = the vertex is not collapsed: island borders stay exactly where they are (less reduction possible)
        sv = seam_verts(o.data)
        vg = o.vertex_groups.new(name="lod_free")
        vg.add([i for i in range(len(o.data.vertices)) if i not in sv], 1.0, "REPLACE")
        m.vertex_group = vg.name
    bpy.ops.object.modifier_apply(modifier=m.name)
    for vg in list(o.vertex_groups):
        o.vertex_groups.remove(vg)
    return o


def uv_bounds(me):
    uv = np.empty(len(me.loops) * 2); me.uv_layers.active.data.foreach_get("uv", uv); uv = uv.reshape(-1, 2)
    return [round(float(v), 4) for v in (*uv.min(0), *uv.max(0))]


def texture_drift(lod, base, diag, n=6000, texels=1024):
    """Does the LOD0 texture still land on the same place? For points on the LOD surface: take the point's UV, find
    where that UV lies on LOD0, compare the two 3D positions. Returns the distance (% of the bbox diagonal: mean, p95)
    and the share of points whose UV is more than 2 texels outside every LOD0 UV triangle."""
    P, U = tri_data(lod.data)
    P0, U0 = tri_data(base.data)
    flat = [(float(u), float(v), 0.0) for t in U0 for (u, v) in t]
    tree = BVHTree.FromPolygons(flat, [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(len(U0))])
    area = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
    rng = np.random.default_rng(4)
    f = rng.choice(len(P), n, p=area / area.sum())
    a, b = rng.random(n), rng.random(n)
    m = a + b > 1; a[m] = 1 - a[m]; b[m] = 1 - b[m]
    p = P[f, 0] + (P[f, 1] - P[f, 0]) * a[:, None] + (P[f, 2] - P[f, 0]) * b[:, None]
    uv = U[f, 0] + (U[f, 1] - U[f, 0]) * a[:, None] + (U[f, 2] - U[f, 0]) * b[:, None]
    d = np.empty(n); off = 0
    for i in range(n):
        hit = tree.find_nearest(Vector((uv[i, 0], uv[i, 1], 0.0)))
        if hit[0] is None:
            d[i] = np.nan; off += 1; continue
        if hit[3] > 2.0 / texels:
            off += 1
        t = hit[2]
        q = np.array(hit[0])[:2]
        u0, u1, u2 = U0[t]
        den = (u1[1] - u2[1]) * (u0[0] - u2[0]) + (u2[0] - u1[0]) * (u0[1] - u2[1])
        if abs(den) < 1e-20:
            d[i] = np.nan; continue
        w0 = ((u1[1] - u2[1]) * (q[0] - u2[0]) + (u2[0] - u1[0]) * (q[1] - u2[1])) / den
        w1 = ((u2[1] - u0[1]) * (q[0] - u2[0]) + (u0[0] - u2[0]) * (q[1] - u2[1])) / den
        d[i] = np.linalg.norm(P0[t, 0] * w0 + P0[t, 1] * w1 + P0[t, 2] * (1 - w0 - w1) - p[i])
    d = d[np.isfinite(d)] / diag * 100
    return {"mean_pct": round(float(d.mean()), 3), "p95_pct": round(float(np.percentile(d, 95)), 3),
            "uv_outside_pct": round(100.0 * off / n, 2)}


# ---- collider
def hull_of(points):
    """(vertices, triangles, volume) of the convex hull."""
    bm = bmesh.new()
    for p in points:
        bm.verts.new(p)
    r = bmesh.ops.convex_hull(bm, input=bm.verts)
    drop = list({g for g in r["geom_interior"] + r["geom_unused"] if isinstance(g, bmesh.types.BMVert)})
    bmesh.ops.delete(bm, geom=drop, context="VERTS")
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.verts.index_update()
    v = np.array([x.co[:] for x in bm.verts])
    t = [[x.index for x in f.verts] for f in bm.faces]
    vol = bm.calc_volume()
    bm.free()
    return v, t, vol


def small_hull(points, max_tris):
    """Convex hull with at most max_tris triangles that still contains every point."""
    v, t, vol = hull_of(points)
    step = 0
    while len(t) > max_tris and step < 6:
        # collapse the hull, then take the hull of what is left: convex again, a little too small
        me = bpy.data.meshes.new("h"); me.from_pydata(v.tolist(), [], t)
        o = bpy.data.objects.new("h", me); bpy.context.scene.collection.objects.link(o)
        only(o)
        m = o.modifiers.new("d", "DECIMATE"); m.ratio = max_tris / len(t) * (0.95 - 0.1 * step)
        bpy.ops.object.modifier_apply(modifier=m.name)
        pts = [x.co[:] for x in o.data.vertices]
        bpy.data.objects.remove(o, do_unlink=True); bpy.data.meshes.remove(me)
        v, t, vol = hull_of(pts)
        step += 1
    if step:
        # grow it about its centre until every original point is inside again
        c = v.mean(0)
        tri = v[np.array(t)]
        n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
        if ((tri[:, 0] - c) * n).sum(1).mean() < 0:
            n = -n
        h = np.maximum(((tri[:, 0] - c) * n).sum(1), 1e-12)          # centre -> face plane
        far = ((np.asarray(points) - c) @ n.T).max(0)                  # centre -> furthest point along the normal
        s = max(1.0, float((far / h).max()))
        v = c + (v - c) * s
        vol *= s ** 3
    return v, t, vol


def kmeans(pts, k, it=25):
    cen = [pts[np.argmax(np.linalg.norm(pts - pts.mean(0), axis=1))]]
    for _ in range(k - 1):                                             # furthest-point start: the same every run
        d = np.min([np.linalg.norm(pts - c, axis=1) for c in cen], axis=0)
        cen.append(pts[np.argmax(d)])
    cen = np.array(cen)
    for _ in range(it):
        lab = np.argmin(((pts[:, None, :] - cen[None]) ** 2).sum(2), axis=1)
        new = np.array([pts[lab == i].mean(0) if (lab == i).any() else cen[i] for i in range(k)])
        if np.allclose(new, cen):
            break
        cen = new
    return lab


def make_colliders(src, name, hulls="auto", max_tris=64, max_hulls=4):
    co = np.empty(len(src.data.vertices) * 3); src.data.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    sets = {1: [small_hull(co, max_tris)]}
    kmax = max_hulls if hulls == "auto" else int(hulls)
    for k in range(2, kmax + 1):
        lab = kmeans(co, k)
        parts = [co[lab == i] for i in range(k) if (lab == i).sum() >= 4]
        sets[k] = [small_hull(p, max_tris) for p in parts]
    vol = {k: sum(h[2] for h in hs) for k, hs in sets.items()}
    bm = bmesh.new(); bm.from_mesh(src.data)
    closed = all(len(e.link_faces) == 2 for e in bm.edges)
    mesh_vol = abs(bm.calc_volume()) if closed else None
    bm.free()
    fill = mesh_vol / vol[1] if mesh_vol else None
    if hulls == "auto":
        # One hull when the prop fills it reasonably (compass1 43%) or several are not much tighter; a prop that is
        # mostly air inside its hull (scales1 9%) gets the fewest hulls that are nearly as tight as the most allowed.
        best = min(vol.values())
        if (fill is not None and fill >= 0.3) or best > 0.6 * vol[1]:
            k = 1
        else:
            k = min(k for k in vol if vol[k] <= 1.15 * best)
    else:
        k = kmax
    out = []
    for i, (v, t, _) in enumerate(sets[k]):
        nm = name + "_collider" if len(sets[k]) == 1 else "%s_collider_%02d" % (name, i + 1)
        me = bpy.data.meshes.new(nm); me.from_pydata(v.tolist(), [], t); me.update()
        o = bpy.data.objects.new(nm, me)
        for c in src.users_collection:
            c.objects.link(o)
        o.matrix_world = src.matrix_world.copy()                       # same space as the render meshes
        o.display_type = "WIRE"
        out.append(o)
    info = {"hulls": len(out), "tris": [tri_count(o) for o in out],
            "volume_by_hull_count": {str(k): round(v / vol[1], 3) for k, v in vol.items()},
            "mesh_fills_single_hull": round(fill, 3) if fill else None}
    return out, info


def build(src, name, ratios=(0.5, 0.25), hulls="auto", hull_tris=64, seams="free"):
    """src becomes <name>_LOD0; returns (render objects, collider objects, report)."""
    co = np.empty(len(src.data.vertices) * 3); src.data.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    diag = float(np.linalg.norm(co.max(0) - co.min(0)))
    src.name = src.data.name = name + "_LOD0"
    lods = [src]
    report = {"lods": [{"name": src.name, "tris": tri_count(src),
                        "uv_bounds": uv_bounds(src.data) if src.data.uv_layers.active else None}]}
    for i, r in enumerate(ratios):
        o = make_lod(src, "%s_LOD%d" % (name, i + 1), r, seams)
        e = {"name": o.name, "tris": tri_count(o), "ratio": round(tri_count(o) / max(tri_count(src), 1), 3)}
        if o.data.uv_layers.active:
            e["uv_bounds"] = uv_bounds(o.data)
            e["texture_drift"] = texture_drift(o, src, diag)
        report["lods"].append(e)
        lods.append(o)
        say(json.dumps(e))
    cols, info = make_colliders(src, name, hulls, hull_tris)
    report["collider"] = info
    say("collider", json.dumps(info))
    return lods, cols, report


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    src_path, out, name = args[:3]

    def opt(flag, default):
        return args[args.index(flag) + 1] if flag in args else default

    ratios = [float(x) for x in opt("--ratios", "0.5,0.25").split(",") if x]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        bpy.ops.wm.fbx_import(filepath=src_path)
    except Exception:  # noqa: BLE001
        bpy.ops.import_scene.fbx(filepath=src_path)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise SystemExit("LODS ERROR no mesh in %s" % src_path)
    only(meshes[0])
    if len(meshes) > 1:
        for o in meshes:
            o.select_set(True)
        bpy.ops.object.join()
    src = bpy.context.view_layer.objects.active
    lods, cols, report = build(src, name, ratios, opt("--hulls", "auto"), int(opt("--hull-tris", "64")),
                               opt("--seams", "free"))
    for o in bpy.data.objects:
        o.select_set(o in lods or o in cols)
    bpy.ops.export_scene.fbx(filepath=out, use_selection=True, object_types={"MESH"}, path_mode="STRIP",
                             mesh_smooth_type="FACE", add_leaf_bones=False, bake_space_transform=False)
    report["fbx"] = out
    rp = opt("--report", "")
    if rp:
        with open(rp, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
    say("FBX", out, os.path.getsize(out))
    print("DONE")


if __name__ == "__main__":
    main()
