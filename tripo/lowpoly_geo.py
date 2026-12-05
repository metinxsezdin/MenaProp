# Geometry helpers for the low made from the high (used by prepare_pair.py, 2026-12-05).
#   decimate_low     spends the triangle budget: wire-like parts (chains, rods) get their own share
#   fix_slivers      turns the long edge of sliver triangles where the surface is flat enough
#   uv_charts        UV unwrap in few large islands, with a stretch limit
#   uv_report        island count, UV area used, stretch (written to pair.json)
# Measured on scales1 / compass1 (5000 triangles), see PIPELINE_NOTES.md 2026-12-05 "LOW-POLY GEOMETRY".
import math
import bpy, bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree


def only(obj):
    for o in bpy.data.objects:
        o.select_set(o is obj)
    bpy.context.view_layer.objects.active = obj


def tri_count(obj):
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


def vert_co(obj):
    a = np.empty(len(obj.data.vertices) * 3); obj.data.vertices.foreach_get("co", a)
    return a.reshape(-1, 3)


# ------------------------------------------------------------------------------------------------ decimation
def collapse(obj, target, group=""):
    """Collapse-decimate to `target` triangles. With a vertex group: only where its weight is 1 (weight 0 = the vertex
    is not touched), and `target` counts the triangles of that region."""
    only(obj)
    for attempt in range(3):                       # collapse can land a little above the target: correct once or twice
        total = tri_count(obj)
        have = group_tris(obj, group) if group else total
        if have <= target:
            break
        m = obj.modifiers.new("dec", "DECIMATE")
        m.decimate_type = "COLLAPSE"; m.use_collapse_triangulate = True
        m.ratio = (total - have + target * 0.98) / total
        if group:
            m.vertex_group = group; m.vertex_group_factor = 1.0
        bpy.ops.object.modifier_apply(modifier=m.name)


def group_tris(obj, group):
    """Triangles with at least two vertices in the group."""
    gi = obj.vertex_groups[group].index
    w = np.zeros(len(obj.data.vertices), dtype=bool)
    for v in obj.data.vertices:
        for g in v.groups:
            if g.group == gi and g.weight > 0.5:
                w[v.index] = True
    n = len(obj.data.polygons)
    vi = np.empty(n * 3, dtype=np.int64); obj.data.polygons.foreach_get("vertices", vi)
    return int((w[vi].reshape(n, 3).sum(1) >= 2).sum())


def wire_parts(proxy, diag, thin=0.02, ratio=1.1):
    """Per vertex of a mid-resolution copy: True on wire-like parts (thin in two directions: chains, rods, handles).
    1 thickness = distance to the opposite wall along the inward normal (a thin shell such as a bowl is thin too);
    2 surface area inside a ball of 3 thicknesses, over the ball's disc: a rod gives about 0.7, a shell about 2.
    Returns (mask, thickness, triangles the wire parts need: 8 per segment of 2.5 thicknesses)."""
    me = proxy.data
    bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.triangulate(bm, faces=bm.faces)
    tree = BVHTree.FromBMesh(bm); bm.free()
    co = vert_co(proxy)
    no = np.empty(len(co) * 3); me.vertices.foreach_get("normal", no); no = no.reshape(-1, 3)
    th = np.full(len(co), diag)
    for i in range(len(co)):
        n = Vector(no[i])
        hit = tree.ray_cast(Vector(co[i]) - n * (diag * 1e-4), -n, diag)
        if hit[0] is not None:
            th[i] = hit[3]
    ed = np.empty(len(me.edges) * 2, dtype=np.int64); me.edges.foreach_get("vertices", ed); ed = ed.reshape(-1, 2)

    def smooth(v, times):                           # the ray thickness is noisy on an engraved surface
        for _ in range(times):
            s = v.copy(); c = np.ones(len(v))
            np.add.at(s, ed[:, 0], v[ed[:, 1]]); np.add.at(s, ed[:, 1], v[ed[:, 0]])
            np.add.at(c, ed[:, 0], 1); np.add.at(c, ed[:, 1], 1)
            v = s / c
        return v

    th = smooth(th, 2)
    n = len(me.polygons)
    vi = np.empty(n * 3, dtype=np.int64); me.polygons.foreach_get("vertices", vi)
    ar = np.empty(n); me.polygons.foreach_get("area", ar)
    va = np.zeros(len(co)); np.add.at(va, vi, np.repeat(ar / 3, 3))
    kd = KDTree(len(co))
    for i, p in enumerate(co):
        kd.insert(p, i)
    kd.balance()
    wr = np.full(len(co), 2.0)
    for i in np.flatnonzero(th < thin * diag):
        r = max(3.0 * th[i], diag * 0.004)
        wr[i] = sum(va[j] for (_, j, _) in kd.find_range(co[i], r)) / (math.pi * r * r)
    mask = smooth(((th < thin * diag) & (wr < ratio)).astype(float), 3) > 0.5
    need = float((va[mask] / np.maximum(th[mask], diag * 1e-3) ** 2).sum()) * 8 / (2.5 * math.pi)
    return mask, th, need, float(va[mask].sum() / max(va.sum(), 1e-30))


def decimate_low(low, target, diag, thin=True, say=print):
    """Collapse to the budget. Wire-like parts are collapsed as their own region with their own share of the budget:
    a plain collapse spends by surface error only, and a chain has almost no surface, so it came out as a jagged
    ribbon (scales1: 8% of the triangles). Region by region and not by weights: the modifier adds weight x edge length
    to the cost, which depends on the mesh density and cannot be steered to a triangle count; weight 0 simply locks."""
    info = {"wire_parts": False}
    if thin:
        proxy = low.copy(); proxy.data = low.data.copy()
        bpy.context.scene.collection.objects.link(proxy)
        collapse(proxy, 60000)                       # the measurement needs no more, and is seconds instead of minutes
        mask, th, need, share = wire_parts(proxy, diag)
        goal = int(min(2.0 * need, 0.25 * target))
        info.update(wire_area_pct=round(100 * share, 2), wire_tris_needed=int(need), wire_tris_goal=goal)
        # nothing wire-like (compass1: 0%): the plain collapse, exactly as before
        if share >= 0.01 and goal >= 0.03 * target:
            pc = vert_co(proxy)[mask]
            kd = KDTree(len(pc))
            for i, p in enumerate(pc):
                kd.insert(p, i)
            kd.balance()
            # a vertex of the full mesh is wire-like when a wire vertex of the copy is nearer than its own spacing
            reach = 2.0 * math.sqrt(float(np.mean([p.area for p in proxy.data.polygons])))
            co = vert_co(low)
            wire = np.fromiter((kd.find(p)[2] < reach for p in co), dtype=bool, count=len(co))
            gw = low.vertex_groups.new(name="wire"); gb = low.vertex_groups.new(name="body")
            gw.add([int(i) for i in np.flatnonzero(wire)], 1.0, "REPLACE")
            gb.add([int(i) for i in np.flatnonzero(~wire)], 1.0, "REPLACE")
            collapse(low, goal, "wire")
            collapse(low, target - group_tris(low, "wire"), "body")
            info.update(wire_parts=True, wire_tris=group_tris(low, "wire"))
            for g in list(low.vertex_groups):
                low.vertex_groups.remove(g)
            say("wire-like parts: %.1f%% of the surface, %d triangles kept for them (they need about %d)" % (
                100 * share, info["wire_tris"], need))
        bpy.data.objects.remove(proxy, do_unlink=True)
    if not info["wire_parts"]:
        collapse(low, target)
    return info


def sliver_faces(bm, limit=0.05):
    out = []
    for f in bm.faces:
        longest = max(e.calc_length() for e in f.edges)
        if longest <= 0 or 2 * f.calc_area() / longest / longest < limit:      # height under 5% of the longest edge
            out.append(f)
    return out


def fix_slivers(obj, diag):
    """Sliver triangles shade and bake badly. Where the two faces at a sliver's long edge are nearly in one plane
    (under 30 degrees) the edge is turned: the shape does not change (scales1 36 -> 25, compass1 144 -> 113, distances
    to the high unchanged). The rest lie along real creases and stay. Zero-area faces are dissolved."""
    bm = bmesh.new(); bm.from_mesh(obj.data)
    before = len(sliver_faces(bm))
    bmesh.ops.dissolve_degenerate(bm, dist=diag * 1e-6, edges=bm.edges)
    for _ in range(3):
        edges = set()
        for f in sliver_faces(bm):
            e = max(f.edges, key=lambda x: x.calc_length())
            if len(e.link_faces) == 2 and e.calc_face_angle(0.0) < math.radians(30):
                edges.add(e)
        if not edges:
            break
        bmesh.ops.beautify_fill(bm, faces=list({f for e in edges for f in e.link_faces}), edges=list(edges),
                                method="ANGLE")
    loose = [v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bmesh.ops.triangulate(bm, faces=bm.faces)
    after = len(sliver_faces(bm))
    open_edges = sum(1 for e in bm.edges if len(e.link_faces) != 2)
    bm.to_mesh(obj.data); bm.free()
    return {"slivers_before": before, "slivers": after, "non_manifold_edges": open_edges}


# ------------------------------------------------------------------------------------------------ UV
def tri_arrays(me):
    """(co[T,3,3], uv[T,3,2], vertex index[T,3]) of a triangle mesh."""
    n = len(me.polygons)
    vi = np.empty(n * 3, dtype=np.int64); me.polygons.foreach_get("vertices", vi)
    co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co)
    uv = np.empty(len(me.loops) * 2); me.uv_layers.active.data.foreach_get("uv", uv)
    return co.reshape(-1, 3)[vi].reshape(n, 3, 3), uv.reshape(n, 3, 2), vi.reshape(n, 3)


def face_neighbours(V):
    edges = {}
    for f in range(len(V)):
        for k in range(3):
            a, b = int(V[f, k]), int(V[f, (k + 1) % 3])
            edges.setdefault((a, b) if a < b else (b, a), []).append(f)
    adj = [[] for _ in range(len(V))]
    for pair in edges.values():
        if len(pair) == 2:
            adj[pair[0]].append(pair[1]); adj[pair[1]].append(pair[0])
    return adj


def connected(faces, adj, key):
    """Connected groups among `faces`; neighbours belong together when key[] is equal."""
    left = set(int(f) for f in faces)
    out = []
    while left:
        s = left.pop(); comp = [s]; stack = [s]
        while stack:
            x = stack.pop()
            for y in adj[x]:
                if y in left and key[y] == key[x]:
                    left.discard(y); comp.append(y); stack.append(y)
        out.append(comp)
    return out


def stretch(P, U):
    """Per triangle: (3D area, signed UV area, anisotropy = long/short axis of the 3D->UV map; 1 = undistorted)."""
    e1, e2 = P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]
    a3 = np.linalg.norm(np.cross(e1, e2), axis=1) / 2
    u1, u2 = U[:, 1] - U[:, 0], U[:, 2] - U[:, 0]
    sa = (u1[:, 0] * u2[:, 1] - u1[:, 1] * u2[:, 0]) / 2
    d = 2 * sa.copy(); d[np.abs(d) < 1e-20] = 1e-20
    ps = (e1 * u2[:, 1:2] - e2 * u1[:, 1:2]) / d[:, None]
    pt = (e2 * u1[:, 0:1] - e1 * u2[:, 0:1]) / d[:, None]
    a = (ps * ps).sum(1); b = (ps * pt).sum(1); c = (pt * pt).sum(1)
    t = np.sqrt(np.maximum((a - c) ** 2 + 4 * b * b, 0))
    g1 = np.sqrt(np.maximum((a + c + t) / 2, 1e-30)); g2 = np.sqrt(np.maximum((a + c - t) / 2, 1e-30))
    return a3, sa, np.minimum(g1 / g2, 1e6)


def weighted_quantile(v, w, q):
    o = np.argsort(v); c = np.cumsum(w[o]) / max(w.sum(), 1e-30)
    return float(v[o][min(int(np.searchsorted(c, q)), len(o) - 1)])


def chart_stats(me, label, res=1024):
    """Per chart of the current unwrap: (faces, anisotropy p95, texel density spread p95 in stops, flipped share,
    share of its pixels covered twice = the chart folds over itself)."""
    P, U, _ = tri_arrays(me)
    a3, sa, aniso = stretch(P, U)
    dens = np.abs(sa) / np.maximum(a3, 1e-30)
    owner = np.full((res, res), -1, dtype=np.int64)
    twice, pixels = {}, {}
    up = U * res
    for t in range(len(U)):
        p0, p1, p2 = up[t]
        x0 = int(max(math.floor(min(p0[0], p1[0], p2[0])), 0)); x1 = int(min(math.ceil(max(p0[0], p1[0], p2[0])), res - 1))
        y0 = int(max(math.floor(min(p0[1], p1[1], p2[1])), 0)); y1 = int(min(math.ceil(max(p0[1], p1[1], p2[1])), res - 1))
        den = (p1[1] - p2[1]) * (p0[0] - p2[0]) + (p2[0] - p1[0]) * (p0[1] - p2[1])
        if x1 < x0 or y1 < y0 or abs(den) < 1e-12:
            continue
        xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        w0 = ((p1[1] - p2[1]) * (xs - p2[0]) + (p2[0] - p1[0]) * (ys - p2[1])) / den
        w1 = ((p2[1] - p0[1]) * (xs - p2[0]) + (p0[0] - p2[0]) * (ys - p2[1])) / den
        m = (w0 > 1e-6) & (w1 > 1e-6) & (w0 + w1 < 1 - 1e-6)
        sub = owner[y0:y1 + 1, x0:x1 + 1]
        c = int(label[t])
        hit = int((m & (sub == c)).sum())
        if hit:
            twice[c] = twice.get(c, 0) + hit
        pixels[c] = pixels.get(c, 0) + int(m.sum())
        sub[m] = c
    out = {}
    order = np.argsort(label, kind="stable")
    for idx in np.split(order, np.flatnonzero(np.diff(label[order])) + 1):
        c = int(label[idx[0]])
        w = a3[idx]; tot = w.sum()
        if tot <= 0:
            out[c] = (len(idx), 1.0, 0.0, 0.0, 0.0); continue
        mean = np.abs(sa[idx]).sum() / tot
        spread = np.abs(np.log2(np.maximum(dens[idx] / max(mean, 1e-30), 1e-9)))
        s = sa[idx]
        out[c] = (len(idx), weighted_quantile(aniso[idx], w, 0.95), weighted_quantile(spread, w, 0.95),
                  float(min(w[s > 0].sum(), w[s < 0].sum()) / tot), twice.get(c, 0) / max(pixels.get(c, 1), 1))
    return out


def split_chart(idx, nrm, a3, adj, cen):
    """Divide one chart where its normals differ most (a tube -> two half pipes along its length, a ball -> two
    halves). Returns {face: part number}."""
    idx = np.asarray(idx)
    n = nrm[idx]; w = a3[idx] / max(a3[idx].sum(), 1e-30)
    c = n - (n * w[:, None]).sum(0)
    axis = np.linalg.eigh((c * w[:, None]).T @ c)[1][:, -1]
    key = {int(f): int(s) for f, s in zip(idx, c @ axis > 0)}
    for _ in range(3):                               # majority vote: no ragged border between the two sides
        new = {}
        for f in key:
            nb = [key[y] for y in adj[f] if y in key]
            s = sum(nb)
            new[f] = key[f] if len(nb) < 2 or s * 2 == len(nb) else int(s * 2 > len(nb))
        key = new
    comps = sorted(connected(idx, adj, key), key=len, reverse=True)
    if len(comps) < 2:                               # the normals could not divide it: halve along its longest axis
        cc = cen[idx] - cen[idx].mean(0)
        axis = np.linalg.eigh(cc.T @ cc)[1][:, -1]
        key = {int(f): int(s) for f, s in zip(idx, cc @ axis > 0)}
        comps = sorted(connected(idx, adj, key), key=len, reverse=True)
    part = {}
    least = 3 if len(idx) >= 6 else 1
    big = [c_ for c_ in comps if len(c_) >= least] or comps[:1]
    for i, comp in enumerate(big):
        for f in comp:
            part[f] = i
    for comp in comps:                               # crumbs join the part next to them
        if comp[0] in part:
            continue
        near = next((part[y] for f in comp for y in adj[f] if y in part), None)
        if near is None:
            near = len(big); big.append(comp)
        for f in comp:
            part[f] = near
    return part


def uv_charts(obj, max_aniso=1.6, max_spread=0.5, margin=0.004, merge_passes=20, small=0.03, say=print):
    """UV unwrap in few large islands, no manual seams.
    Smart UV Project cuts wherever the normal turns, and a decimated engraved mesh turns everywhere: scales1 1416
    islands (1222 of them under 5 faces), 16% of the texture used. Here instead:
      1 the whole mesh is one chart; it is unwrapped (minimum stretch) and measured
      2 a chart that stretches too much, flips or folds over itself is divided in two where its normals differ most;
        repeat until every chart is within the limit
      3 small charts try to join their neighbour with the longest common border; a join that breaks the limit is undone
      4 islands are scaled to one texel density and packed
    Limits: anisotropy p95 <= max_aniso and texel density spread p95 <= max_spread stops inside every chart (Smart UV
    on the same meshes: 1.49 / 0.37 overall)."""
    me = obj.data
    while me.uv_layers:
        me.uv_layers.remove(me.uv_layers[0])
    me.uv_layers.new(name="UVMap")
    P, _, V = tri_arrays(me)
    nrm = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    a3 = np.linalg.norm(nrm, axis=1) / 2
    nrm = nrm / np.maximum(np.linalg.norm(nrm, axis=1), 1e-30)[:, None]
    cen = P.mean(1)
    adj = face_neighbours(V)
    label = np.zeros(len(P), dtype=np.int64)
    for i, comp in enumerate(connected(range(len(P)), adj, label.copy())):
        label[comp] = i
    nxt = int(label.max()) + 1

    def edit():
        only(obj)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_mode(type="FACE")
        bpy.ops.mesh.reveal()
        bpy.ops.mesh.select_all(action="SELECT")

    def unwrap():
        bm = bmesh.new(); bm.from_mesh(me)
        for e in bm.edges:
            lf = e.link_faces
            e.seam = bool(len(lf) != 2 or label[lf[0].index] != label[lf[1].index])
        bm.to_mesh(me); bm.free()
        edit()
        bpy.ops.uv.unwrap(method="MINIMUM_STRETCH", fill_holes=True, correct_aspect=True, margin=0.001, iterations=20)
        bpy.ops.object.mode_set(mode="OBJECT")

    def bad(stats):
        return [c for c, (faces, an, spread, flip, fold) in stats.items()
                if (faces > 4 and (an > max_aniso or spread > max_spread or fold > 0.02)) or (faces > 1 and flip > 1e-4)]

    stuck = set()                                    # charts that could not be divided: left as they are
    for rnd in range(20):
        unwrap()
        todo = [c for c in bad(chart_stats(me, label)) if c not in stuck]
        if not todo:
            break
        for c in todo:
            part = split_chart(np.flatnonzero(label == c), nrm, a3, adj, cen)
            if max(part.values()) == 0:
                stuck.add(c)
            for f, p in part.items():
                if p > 0:
                    label[f] = nxt + p
            nxt += max(part.values()) + 1
    n_split = len(np.unique(label))

    co = vert_co(obj)
    refused = set()
    for ps in range(merge_passes):
        area = np.bincount(label, a3)
        border = {}
        for f in range(len(label)):
            cf = int(label[f])
            for y in adj[f]:
                cy = int(label[y])
                if cy != cf:
                    sh = [int(v) for v in V[f] if v in V[y]]
                    if len(sh) == 2:
                        border[(cf, cy)] = border.get((cf, cy), 0.0) + float(np.linalg.norm(co[sh[0]] - co[sh[1]]))
        before = label.copy()
        used, joins = set(), {}
        for c in sorted(set(int(x) for x in label), key=lambda k: area[k]):
            if c in used or area[c] > small * a3.sum():
                continue
            cands = [(ln, nb) for (x, nb), ln in border.items() if x == c and nb not in used and (c, nb) not in refused]
            if cands:
                nb = max(cands)[1]
                joins[c] = nb; used.add(c); used.add(nb)
        if not joins:
            break
        for c, nb in joins.items():
            label[label == c] = nb
        unwrap()
        broke = set(bad(chart_stats(me, label)))
        undone = 0
        for c, nb in joins.items():
            if nb in broke:
                label[before == c] = c; refused.add((c, nb)); undone += 1
        if undone:
            unwrap()
        if undone == len(joins):
            break
    # pack: Blender's packer does not always fill the square (compass1: a sixth of the width left empty with free
    # rotation), so a few settings are tried and the layout that uses the most texture is kept
    edit()
    bpy.ops.uv.average_islands_scale()
    bpy.ops.object.mode_set(mode="OBJECT")
    n_uv = len(me.loops) * 2
    start = np.empty(n_uv); me.uv_layers.active.data.foreach_get("uv", start)
    # a chart that came out mirrored as a whole (a few tiny ones do) is turned back: no mirrored texture
    u = start.reshape(-1, 3, 2)
    signed = ((u[:, 1, 0] - u[:, 0, 0]) * (u[:, 2, 1] - u[:, 0, 1]) - (u[:, 1, 1] - u[:, 0, 1]) * (u[:, 2, 0] - u[:, 0, 0]))
    for c in np.flatnonzero(np.bincount(label, signed) < 0):
        m = label == c
        u[m, :, 0] = 2 * u[m, :, 0].mean() - u[m, :, 0]
    best = None
    for rot, shape in (("ANY", "CONCAVE"), ("CARDINAL", "CONCAVE"), ("AXIS_ALIGNED", "CONCAVE")):
        me.uv_layers.active.data.foreach_set("uv", start)
        edit()
        bpy.ops.uv.pack_islands(rotate=True, rotate_method=rot, margin_method="FRACTION", margin=margin,
                                shape_method=shape)
        bpy.ops.object.mode_set(mode="OBJECT")
        got = np.empty(n_uv); me.uv_layers.active.data.foreach_get("uv", got)
        u = got.reshape(-1, 3, 2)
        used = float(np.abs((u[:, 1, 0] - u[:, 0, 0]) * (u[:, 2, 1] - u[:, 0, 1])
                            - (u[:, 1, 1] - u[:, 0, 1]) * (u[:, 2, 0] - u[:, 0, 0])).sum() / 2)
        if best is None or used > best[0]:
            best = (used, got, rot + " " + shape)
    me.uv_layers.active.data.foreach_set("uv", best[1])
    me.update()
    say("uv charts: %d after splitting, %d after joining the small ones; packed %s, %.0f%% of the texture" % (
        n_split, len(np.unique(label)), best[2], 100 * best[0]))


def uv_smart(obj, angle=66, margin=0.004):
    """The old way (Smart UV Project): many tiny islands on a decimated mesh. Kept for comparison (--uv-method smart)."""
    me = obj.data
    while me.uv_layers:
        me.uv_layers.remove(me.uv_layers[0])
    me.uv_layers.new(name="UVMap")
    only(obj)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(angle), island_margin=margin, area_weight=0.0, correct_aspect=True)
    bpy.ops.object.mode_set(mode="OBJECT")


def uv_report(me, diag):
    """What the UV layout is worth: islands, texture area used, stretch, seam length."""
    P, U, V = tri_arrays(me)
    n = len(P)
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a

    edges = {}
    for f in range(n):
        for k in range(3):
            a, b = int(V[f, k]), int(V[f, (k + 1) % 3])
            ua, ub = U[f, k], U[f, (k + 1) % 3]
            edges.setdefault((a, b) if a < b else (b, a), []).append((f, ua, ub) if a < b else (f, ub, ua))
    seam = 0.0
    for (a, b), lst in edges.items():
        if len(lst) == 2 and abs(lst[0][1] - lst[1][1]).max() < 1e-6 and abs(lst[0][2] - lst[1][2]).max() < 1e-6:
            parent[find(lst[0][0])] = find(lst[1][0])
        else:
            f, k = lst[0][0], [int(x) for x in V[lst[0][0]]].index(a)
            seam += float(np.linalg.norm(P[f, k] - P[f, [int(x) for x in V[f]].index(b)]))
    isl = np.unique([find(f) for f in range(n)], return_inverse=True)[1]
    a3, sa, aniso = stretch(P, U)
    ok = a3 > 1e-14
    w = a3[ok]
    dens = np.abs(sa[ok]) / a3[ok]
    spread = np.abs(np.log2(np.maximum(dens / (np.abs(sa[ok]).sum() / w.sum()), 1e-9)))
    faces = np.bincount(isl)
    tiny = faces <= 4
    return {"islands": int(isl.max()) + 1,
            "uv_area_used": round(float(np.abs(sa).sum()), 4),
            "islands_under_5_faces": int(tiny.sum()),
            "surface_in_those_pct": round(100.0 * float(np.bincount(isl, a3)[tiny].sum() / a3.sum()), 2),
            "aniso_mean": round(float((np.minimum(aniso[ok], 20.0) * w).sum() / w.sum()), 3),   # capped: a few
            # near-zero UV faces would carry the mean alone
            "aniso_p95": round(weighted_quantile(aniso[ok], w, 0.95), 3),
            "density_spread_mean": round(float((spread * w).sum() / w.sum()), 3),
            "density_spread_p95": round(weighted_quantile(spread, w, 0.95), 3),
            "flipped_faces": int(min((sa[ok] > 0).sum(), (sa[ok] < 0).sum())),
            "seam_length_diags": round(seam / diag, 1)}
