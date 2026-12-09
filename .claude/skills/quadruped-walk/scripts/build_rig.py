"""Quadruped rig builder: 29 bones (more with a neck in several pieces) from a joints JSON, automatic weights, then the weight clean-up that bone heat needs.

  blender --background --factory-startup --python build_rig.py -- mesh.blend joints.json out_dir name

mesh.blend comes from inspect_mesh.py (object "Lion": Z up, facing +X, nose at x=+1, tail tip at x=-1, feet on z=0).
Writes out_dir/name.blend plus name_bones_side/top.jpg (bones over the x-ray mesh) and name_pose_side/top.jpg (a test pose).
LOOK at those four pictures before animating: every joint must sit inside the limb, at the place the limb really bends.

joints.json: spine (5 x [x,z]: hips head, hips tail, spine_a/b/c tails), neck (2 x [x,z]: neck tail, head tail),
tail (6 x [x,z]), arm (6 x [x,y,z]: scapula top, shoulder, elbow, wrist, paw ball, toe tip), leg (5 x [x,y,z]: hip, knee, hock, ball, toe).

The neck. With only those two points it is ONE bone from the end of the spine (on the back line, at the withers) to the
skull: fine for a walk's nod, wrong for anything that lowers the head far. It then hinges at the top of the withers, so
the nape stretches like dough, the throat and the mane fold into the chest, and the head swings down and BACK under the
chest instead of reaching forward (the fox sniffing the ground: head 10-20 cm short of the reference in every camera).
A real neck is seven vertebrae that start deep between the shoulder blades and bend along their whole length. So for
any action beyond a walk give:
  "neck_base": [x, z]   where the neck leaves the trunk: on the neck's own centre line, about a third of the chest's
                        depth below the withers and a little in front of the shoulder blade's top
  "neck": [[x, z] mid-neck point(s) ..., skull base, nose end]   one extra point = two neck bones (neck, neck_b), two = three
The scripts share a "neck" angle equally between the neck bones, so clips and walk parameters stay as they are."""
import bpy, sys, math, json
from mathutils import Vector, Quaternion, kdtree

mesh_blend, jfile, out, name = sys.argv[sys.argv.index("--") + 1:][:4]
J = json.load(open(jfile))
bpy.ops.wm.open_mainfile(filepath=mesh_blend)
lion = bpy.data.objects["Lion"]; me = lion.data
B = {}
def chain(names, pts, parent):
    for i, n in enumerate(names):
        B[n] = (parent if i == 0 else names[i - 1], tuple(pts[i]), tuple(pts[i + 1]))
sp = [(p[0], 0.0, p[1]) for p in J["spine"]]
B["hips"] = (None, sp[0], sp[1])
chain(["spine_a", "spine_b", "spine_c"], sp[1:], "hips")
nk = [(p[0], 0.0, p[1]) for p in J["neck"]]; nb = J.get("neck_base")
chain(["neck"] + ["neck_" + "bcdef"[i] for i in range(len(nk) - 2)] + ["head"], [(nb[0], 0.0, nb[1]) if nb else sp[4]] + nk, "spine_c")
# "tail_helpers": 2 : the first tail bone is cut into three (tail_r1, tail_r2, tail_a). The clip scripts share the angle keyed
# for tail_a equally over them. A sitting animal's tail turns more than 100 degrees at its root; a thick tail that does it in
# one joint is pinched to nothing there whatever the weights.
tl = [(p[0], 0.0, p[1]) for p in J["tail"]]; nh = int(J.get("tail_helpers", 0)); TAILB = ["tail_r%d" % (i + 1) for i in range(nh)] + ["tail_a", "tail_b", "tail_c", "tail_d", "tail_e"]
chain(TAILB, [tuple(tl[0][k] + (tl[1][k] - tl[0][k]) * i / (nh + 1) for k in range(3)) for i in range(nh + 1)] + tl[1:], "hips")
for side, s in (("left", 1), ("right", -1)):
    chain([f"arm_{side}_shoulder", f"arm_{side}_a", f"arm_{side}_b", f"arm_{side}_c", f"arm_{side}_finger"], [(p[0], p[1] * s, p[2]) for p in J["arm"]], "spine_c")
    chain([f"leg_{side}_a", f"leg_{side}_b", f"leg_{side}_c", f"leg_{side}_d"], [(p[0], p[1] * s, p[2]) for p in J["leg"]], "hips")

arm = bpy.data.armatures.new("LionRig"); rig = bpy.data.objects.new("LionRig", arm)
bpy.context.scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
for n, (p, h, t) in B.items():
    e = arm.edit_bones.new(n); e.head = h; e.tail = t
for n, (p, h, t) in B.items():
    if p:
        e = arm.edit_bones[n]; e.parent = arm.edit_bones[p]
        e.use_connect = (Vector(arm.edit_bones[p].tail) - Vector(h)).length < 1e-4
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.select_all(action="DESELECT")
lion.select_set(True); rig.select_set(True); bpy.context.view_layer.objects.active = rig
bpy.ops.object.parent_set(type="ARMATURE_AUTO")
weighted = [v.index for v in me.vertices if v.groups]
print("RIG bones", len(B), "verts", len(me.vertices), "weighted by bone heat", len(weighted))
if weighted and len(weighted) < len(me.vertices):
    kd = kdtree.KDTree(len(weighted))
    for i in weighted: kd.insert(me.vertices[i].co, i)
    kd.balance()
    for v in me.vertices:
        if not v.groups:
            _, src, _ = kd.find(v.co)
            for g in me.vertices[src].groups: lion.vertex_groups[g.group].add([v.index], g.weight, "REPLACE")
def smooth(rep):
    bpy.context.view_layer.objects.active = lion
    bpy.ops.object.mode_set(mode="WEIGHT_PAINT")
    bpy.ops.object.vertex_group_smooth(group_select_mode="ALL", factor=0.5, repeat=rep)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4)
    bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)
smooth(3)

# --- clean-up: torso and mane belong to the spine, limb bones keep only the limb, no pulling across the midline
G = {g.name: g.index for g in lion.vertex_groups}; N = {i: n for n, i in G.items()}
def ss(v, a, b):
    t = min(1.0, max(0.0, (v - a) / (b - a))); return t * t * (3 - 2 * t)
ST, SH, EL = J["arm"][0], J["arm"][1], J["arm"][2]; HIP, KN = J["leg"][0], J["leg"][1]
new = []
for v in me.vertices:
    w = {N[g.group]: g.weight for g in v.groups}
    x, y, z = v.co; ay = abs(y); side = "left" if y > 0 else "right"; other = "right" if y > 0 else "left"
    def give(src, keep, to):
        if src in w and keep < 0.999:
            d = w[src] * (1 - keep); w[src] *= keep; w[to] = w.get(to, 0) + d
    if ay > 0.03:
        for n in list(w):
            if f"_{other}_" in n: give(n, 0.0, "spine_c" if n.startswith("arm") else "hips")
    k = 0.45 * ss(x, ST[0] - 0.17, ST[0] - 0.09) * (1 - ss(x, SH[0] - 0.03, SH[0] + 0.05)) * ss(z, SH[2] - 0.05, SH[2] + 0.03) * (1 - ss(z, ST[2], ST[2] + 0.08)) * ss(ay, 0.09, 0.15)
    give(f"arm_{side}_shoulder", k, "spine_c")
    # the upper arm keeps its skin up to most of the way to the shoulder. The band was fixed at 4-18 cm above the elbow,
    # which is nearly up to the shoulder on the fox (upper arm 0.21) and the lion (0.13), but on the monkey (0.46) gave the
    # top half of the arm's skin to the chest: the arm moved out of a frozen sleeve and a web opened under the armpit.
    # So the band grows with the upper arm (0.19 and 0.86 of it), never below the old values (fox and lion unchanged).
    UA = max(0.0, SH[2] - EL[2])
    k = (1 - ss(z, EL[2] + max(0.04, 0.19 * UA), EL[2] + max(0.18, 0.86 * UA))) * (1 - ss(x, SH[0] + 0.04, SH[0] + 0.11)) * ss(ay, 0.04, 0.09)
    give(f"arm_{side}_a", k, "spine_c")
    give(f"arm_{side}_b", 1 - ss(z, EL[2] + 0.02, EL[2] + 0.10), "spine_c")
    k = (1 - ss(z, HIP[2] - 0.06, HIP[2] + 0.06)) * (1 - ss(x, KN[0] + 0.07, KN[0] + 0.17)) * ss(ay, 0.03, 0.08)
    hx, hz, kx, kz = HIP[0], HIP[2], KN[0], KN[2]
    tt = max(0.0, min(1.0, ((x - hx) * (kx - hx) + (z - hz) * (kz - hz)) / ((kx - hx) ** 2 + (kz - hz) ** 2)))
    d = ((x - (hx + tt * (kx - hx))) ** 2 + (z - (hz + tt * (kz - hz))) ** 2) ** 0.5
    k *= 1 - ss(d, 0.11, 0.21) * ss(x, kx - 0.11, kx + 0.01)
    give(f"leg_{side}_a", k, "hips" if x < (hx + kx) / 2 else "spine_a")
    new.append(w)
# --- the shoulder is muscle that moves with the leg: give the triceps / shoulder mass on the side of the chest to the upper arm,
#     and the shoulder-blade area above it partly to the scapula, so the leg does not hinge out of a frozen chest
if J.get("arm_masks"):
    def d2(x, z, A, Bp):
        ax, az, bx, bz = A[0], A[2], Bp[0], Bp[2]
        t = max(0.0, min(1.0, ((x - ax) * (bx - ax) + (z - az) * (bz - az)) / ((bx - ax) ** 2 + (bz - az) ** 2)))
        return ((x - (ax + t * (bx - ax))) ** 2 + (z - (az + t * (bz - az))) ** 2) ** 0.5
    for v, w in zip(me.vertices, new):
        x, y, z = v.co; ay = abs(y); side = "left" if y > 0 else "right"
        soft = J.get('mask_soft')
        Ma = (0.7 if soft else 0.8) * ss(ay, 0.07 if soft else 0.09, 0.16 if soft else 0.15) * (1 - ss(d2(x, z, SH, EL), 0.03 if soft else 0.05, 0.24 if soft else 0.19)) * (1 - ss(x, SH[0] + J.get('arm_front', 0.03), SH[0] + J.get('arm_front', 0.03) + 0.07)) * ss(z, EL[2] - 0.06, EL[2])
        # the top of the shoulder-blade mask was a fixed height (0.86-0.93, the fox's withers); a taller animal (monkey: blade
        # top at 1.18) got no blade weight at all. It now follows the blade's top joint, never below the old values.
        Ms = 0.45 * ss(ay, 0.07, 0.13) * (1 - ss(d2(x, z, ST, SH), 0.05, 0.17)) * (1 - ss(z, max(0.86, ST[2] - 0.04), max(0.93, ST[2] + 0.03))) * (1 - ss(x, SH[0] - 0.02, SH[0] + 0.06))
        Mb = 0.0
        if J.get("elbow_tip"):       # the point of the elbow is part of the forearm bone (ulna): it must swing with the forearm
            et = J["elbow_tip"]; er = J.get('elbow_r', 0.13); Mb = J.get('elbow_w', 0.6) * ss(ay, 0.05, 0.10) * (1 - ss(((x - et[0]) ** 2 + (z - et[1]) ** 2) ** 0.5, 0.02, er))
        for bname, target in ((f"arm_{side}_a", Ma), (f"arm_{side}_shoulder", Ms), (f"arm_{side}_b", Mb)):
            cur = w.get(bname, 0.0)
            if target > cur + 1e-4:
                tot = sum(w.values()); cur_n = cur / tot if tot else 0.0
                k = (1 - target) / max(1e-6, 1 - cur_n)
                for n in list(w): w[n] = (w[n] / tot) * k if n != bname else 0.0
                w[bname] = target
for g in lion.vertex_groups: g.remove(range(len(me.vertices)))
for i, w in enumerate(new):
    for n, val in w.items():
        if val > 1e-4: lion.vertex_groups[n].add([i], val, "REPLACE")
smooth(2)
# --- extra smoothing only around the shoulder / elbow and the hip / knee, so the muscle mass blends instead of moving as a plate
for R in J.get("smooth_regions", []):
    bpy.context.view_layer.objects.active = lion
    for v in me.vertices: v.select = R["x"][0] < v.co.x < R["x"][1] and R["z"][0] < v.co.z < R["z"][1]
    for p_ in me.polygons: p_.select = False
    for e_ in me.edges: e_.select = False
    me.use_paint_mask_vertex = True
    bpy.ops.object.mode_set(mode="WEIGHT_PAINT")
    bpy.ops.object.vertex_group_smooth(group_select_mode="ALL", factor=0.5, repeat=R["repeat"])
    bpy.ops.object.mode_set(mode="OBJECT")
    me.use_paint_mask_vertex = False
if J.get("smooth_regions"):
    bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4)
    bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)
# --- "spatial_smooth": [{"x": [a, b], "z": [a, b], "r": 0.05, "repeat": 2}]: inside the box, every vertex takes the
#     average weights of ALL vertices within r metres of it, whichever piece of the mesh they belong to. A generated
#     mesh is often several shells pushed into each other (mane tufts over the neck, the ruff over the back). The
#     smoothing above runs along edges, so it never crosses from one shell to the one under it: bend the neck and the
#     ruff's edge lifts off the back and a hole opens. Averaging by distance makes overlapping shells move as one skin.
def spatial_avg(ids, r, repeat):
    kd = kdtree.KDTree(len(me.vertices))
    for v in me.vertices: kd.insert(v.co, v.index)
    kd.balance()
    near = {i: [(j, 1.0 - d / r) for _, j, d in kd.find_range(me.vertices[i].co, r)] for i in ids}
    for _ in range(repeat):
        W = [{g.group: g.weight for g in v.groups} for v in me.vertices]
        for i in ids:
            acc = {}; tot = 0.0
            for j, k in near[i]:
                tot += k
                for g, w in W[j].items(): acc[g] = acc.get(g, 0.0) + w * k
            for g in lion.vertex_groups: g.remove([i])
            for g, w in acc.items():
                if w / tot > 1e-4: lion.vertex_groups[g].add([i], w / tot, "REPLACE")
    bpy.context.view_layer.objects.active = lion
    bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4)
    bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)
for R in J.get("spatial_smooth", []):
    ids = [v.index for v in me.vertices if R["x"][0] < v.co.x < R["x"][1] and R["z"][0] < v.co.z < R["z"][1]]
    spatial_avg(ids, R["r"], R.get("repeat", 1))
    print("RIG spatial smooth", len(ids), "vertices, r", R["r"])
# --- "joint_blend": 0.03 (metres): the wrist and the hock bend at ONE place. After all the smoothing above the
#     forearm's weights fade into the paw bone's over 12 cm of a leg that is 4 cm thick, so a wrist folded 70 degrees
#     turns the whole lower leg into a curved hose. This re-splits forearm / paw-bone weight (and shank / hock-bone)
#     by the distance along the leg from the joint itself, over +- joint_blend. The total stays, so the blend into the
#     upper arm and into the toes is untouched.
if J.get("joint_blend"):
    h = float(J["joint_blend"])
    for side, sgn in (("left", 1), ("right", -1)):
        for limb, pts, (bi, ci) in (("arm", J["arm"], (2, 3)), ("leg", J["leg"], (1, 2))):
            up, jn, dn = (Vector((q[0], q[1] * sgn, q[2])) for q in (pts[bi], pts[ci], pts[ci + 1]))
            n = ((jn - up).normalized() + (dn - jn).normalized()).normalized()          # down the leg, halfway between the two bones
            gb, gc = lion.vertex_groups[f"{limb}_{side}_b"], lion.vertex_groups[f"{limb}_{side}_c"]
            for v in me.vertices:
                w = {g.group: g.weight for g in v.groups}; tot = w.get(gb.index, 0.0) + w.get(gc.index, 0.0)
                if tot < 0.05 or (v.co - jn).length > 0.25: continue
                t = ss((v.co - jn).dot(n), -h, h)
                gb.add([v.index], tot * (1 - t), "REPLACE"); gc.add([v.index], tot * t, "REPLACE")
    print("RIG joint blend", h)
# --- "elbow_blend": 0.05 (metres, optional): the same re-split for the upper arm / forearm at the elbow. Without it the two
#     bones' weights fade into each other over the whole smoothing distance; on the monkey (arm 0.9 long, elbow bent 90
#     degrees whenever a hand lifts) the elbow then turned into a soft hose with a spike behind. A wider band than the
#     wrist's, because the elbow has muscle round it. The point of the elbow ("elbow_tip") stays with the forearm.
if J.get("elbow_blend"):
    h = float(J["elbow_blend"]); et = J.get("elbow_tip"); er = J.get("elbow_r", 0.13)
    for side, sgn in (("left", 1), ("right", -1)):
        up, jn, dn = (Vector((q[0], q[1] * sgn, q[2])) for q in (J["arm"][1], J["arm"][2], J["arm"][3]))
        n = ((jn - up).normalized() + (dn - jn).normalized()).normalized()
        ga, gb = lion.vertex_groups[f"arm_{side}_a"], lion.vertex_groups[f"arm_{side}_b"]
        for v in me.vertices:
            w = {g.group: g.weight for g in v.groups}; tot = w.get(ga.index, 0.0) + w.get(gb.index, 0.0)
            if tot < 0.05 or (v.co - jn).length > 0.25 or v.co.y * sgn < 0.03: continue
            t = ss((v.co - jn).dot(n), -h, h)
            if et: t = max(t, ss(-(((v.co.x - et[0]) ** 2 + (v.co.z - et[1]) ** 2) ** 0.5), -er, -0.02))
            ga.add([v.index], tot * (1 - t), "REPLACE"); gb.add([v.index], tot * t, "REPLACE")
    print("RIG elbow blend", h)
# --- "arm_limit" (optional): {"y_in": [0.10, 0.15], "x_back": [0.28, 0.36], "smooth": 6}. Keeps the upper arm's weight on
#     the arm: it fades out towards the middle of the chest (|y| below y_in) and behind the arm onto the ribs (x below
#     x_back); what it gives up goes to spine_c. Then the arm / chest and blade / chest shares are averaged with their
#     neighbours "smooth" times inside the shoulder region (the transfer from a heat proxy leaves ragged edges). On the
#     monkey the left upper arm held a strip down the breastbone and a lobe on the ribs: the chest creased when the arm
#     reached forward.
if J.get("arm_limit"):
    AL = J["arm_limit"]; yi, xb = AL.get("y_in", [0.10, 0.15]), AL.get("x_back", [0.28, 0.36]); SHx, SHz, ELz = J["arm"][1][0], J["arm"][1][2], J["arm"][2][2]
    gs = lion.vertex_groups["spine_c"]; nb = {}
    for e in me.edges:
        a_, b_ = e.vertices; nb.setdefault(a_, []).append(b_); nb.setdefault(b_, []).append(a_)
    region = [v.index for v in me.vertices if abs(v.co.x - SHx) < 0.45 and v.co.z > ELz - 0.02]
    moved = 0
    for side in ("left", "right"):
        sgn = 1 if side == "left" else -1
        ga, gsh = lion.vertex_groups[f"arm_{side}_a"], lion.vertex_groups[f"arm_{side}_shoulder"]
        def wt(g, i):
            try: return g.weight(i)
            except RuntimeError: return 0.0
        zf = AL.get("z_free", ELz + 0.1)                     # below this (the armpit) the arm hangs free: no limit there
        # ... and there it is ALL arm: trunk weight on the free part of the arm (within "free_r" of the upper-arm bone,
        # below the armpit) goes to the upper arm. On the monkey the inside of the biceps kept 10-15 % spine_c and was
        # pulled towards the chest whenever the arm moved.
        if AL.get("free_r"):
            Sh = Vector((J["arm"][1][0], J["arm"][1][1] * sgn, J["arm"][1][2])); El = Vector((J["arm"][2][0], J["arm"][2][1] * sgn, J["arm"][2][2]))
            TR = [lion.vertex_groups[n] for n in ("spine_c", "spine_b", "neck") if n in lion.vertex_groups]
            for i in region:
                v = me.vertices[i]
                if v.co.z >= zf or v.co.y * sgn <= 0: continue
                ab = El - Sh; tt = max(0.0, min(1.0, (v.co - Sh).dot(ab) / ab.length_squared))
                d = (v.co - (Sh + ab * tt)).length; f = 1 - ss(d, AL["free_r"] * 0.8, AL["free_r"])
                if f <= 0: continue
                f *= ss(zf - v.co.z, 0.0, 0.04)              # blend in over 4 cm below the armpit
                tw = sum(wt(g, i) for g in TR)
                if tw <= 1e-4: continue
                for g in TR: g.add([i], wt(g, i) * (1 - f), "REPLACE")
                ga.add([i], wt(ga, i) + tw * f, "REPLACE")
        for i in region:
            v = me.vertices[i]
            w = wt(ga, i)
            if w <= 0 or v.co.z < zf: continue
            # signed: a vertex just across the middle line (|y| < 3 cm is not cleaned above) loses this side's arm entirely
            keep = ss(v.co.y * sgn, yi[0], yi[1]) * ss(v.co.x, xb[0], xb[1])
            if keep < 0.999:
                ga.add([i], w * keep, "REPLACE"); gs.add([i], wt(gs, i) + w * (1 - keep), "REPLACE"); moved += 1
        for g in (ga, gsh):                                   # average each pair's split over the neighbours
            for _ in range(int(AL.get("smooth", 6))):
                share = {}
                for i in region:
                    if me.vertices[i].co.y * sgn <= 0: continue
                    t = wt(g, i) + wt(gs, i)
                    share[i] = (wt(g, i) / t, t) if t > 1e-4 else None
                for i, s in share.items():
                    if s is None: continue
                    ns = [share[j][0] for j in nb.get(i, []) if share.get(j)]
                    if not ns: continue
                    r = 0.5 * s[0] + 0.5 * sum(ns) / len(ns)
                    g.add([i], s[1] * r, "REPLACE"); gs.add([i], s[1] * (1 - r), "REPLACE")
    print("RIG arm_limit: %d vertices gave upper-arm weight back to the chest" % moved)
# --- "shoulder_helper" (optional): {"r": 0.20, "share": 0.5, "amount": 0.8}. A helper bone per shoulder, arm_<side>_delt:
#     same head, direction and roll as the upper arm, child of the shoulder blade, turned "share" of the upper arm's turn by
#     a Copy Rotation constraint (the clip scripts bake it, so the FBX carries plain keys). Within "r" of the shoulder joint
#     the skin that is shared between upper arm and chest / blade gives "amount" of the shared part to the helper. The blend
#     zone then turns half way as a bone instead of being a straight mix of two bones, which collapses and creases: on the
#     monkey the front of the shoulder and the inside of the biceps went blotchy whenever the arm swung out.
HELP = {}
if J.get("shoulder_helper"):
    SHH = J["shoulder_helper"] if isinstance(J["shoulder_helper"], dict) else {}
    r_h, share_h, amt_h = SHH.get("r", 0.20), SHH.get("share", 0.5), SHH.get("amount", 0.8)
    bpy.context.view_layer.objects.active = rig; bpy.ops.object.mode_set(mode="EDIT")
    for side in ("left", "right"):
        ua = arm.edit_bones[f"arm_{side}_a"]; e = arm.edit_bones.new(f"arm_{side}_delt")
        e.head = ua.head.copy(); e.tail = ua.head + (ua.tail - ua.head) * 0.5; e.roll = ua.roll; e.parent = arm.edit_bones[f"arm_{side}_shoulder"]; e.use_connect = False
    bpy.ops.object.mode_set(mode="OBJECT")
    for side in ("left", "right"):
        c = rig.pose.bones[f"arm_{side}_delt"].constraints.new("COPY_ROTATION"); c.target = rig; c.subtarget = f"arm_{side}_a"
        c.target_space = c.owner_space = "LOCAL"; c.influence = share_h; c.name = "half_arm"
    nh = 0
    for side, sgn in (("left", 1), ("right", -1)):
        Sh = Vector((J["arm"][1][0], J["arm"][1][1] * sgn, J["arm"][1][2]))
        gd = lion.vertex_groups.new(name=f"arm_{side}_delt"); ga = lion.vertex_groups[f"arm_{side}_a"]
        GB = [lion.vertex_groups[n] for n in ("spine_c", f"arm_{side}_shoulder", "neck") if n in lion.vertex_groups]
        for v in me.vertices:
            if v.co.y * sgn <= 0: continue
            k = amt_h * (1 - ss((v.co - Sh).length, 0.6 * r_h, r_h))
            if k <= 0: continue
            w = {g.group: g.weight for g in v.groups}; wa = w.get(ga.index, 0.0); wb = sum(w.get(g.index, 0.0) for g in GB)
            t = 2 * min(wa, wb) * k                          # the shared part, taken equally from both sides
            if t < 1e-3: continue
            ga.add([v.index], wa - t / 2, "REPLACE")
            for g in GB:
                x = w.get(g.index, 0.0)
                if x > 0: g.add([v.index], x - (t / 2) * x / wb, "REPLACE")
            gd.add([v.index], t, "REPLACE"); nh += 1
    rig["delt_share"] = share_h
    print("RIG shoulder helper: %d vertices share the shoulder with arm_*_delt" % nh)
# --- "trunk_split": 0.09 and "tail_split": 0.05 (metres, half the blend at each joint): whatever weight a vertex has on the
#     trunk bones together (hips, spine_a, b, c) is shared out again by where it lies ALONG the body, and the same for the
#     five tail bones along the tail. Bone heat shares by distance to the bone, and the spine runs along the back: the belly,
#     far from every bone, got a mixture that began 10 cm too far back, and the rump went to the first spine bone although it
#     is pelvis - the tail hangs on the pelvis, so a tipped pelvis opened a gap at the tail's root. Now back and belly of one
#     cross-section turn together. The totals stay, so the blends into legs, neck and tail root are untouched.
def resplit(names, share):
    ids = [lion.vertex_groups[n].index for n in names]; cnt = 0
    for v in me.vertices:
        t = sum(g.weight for g in v.groups if g.group in ids)
        if t < 1e-4: continue
        cnt += 1
        for n, f in zip(names, share(v.co)):
            if f * t > 1e-4: lion.vertex_groups[n].add([v.index], f * t, "REPLACE")
            else: lion.vertex_groups[n].remove([v.index])
    return cnt
def ladder(s, joints, b):
    """shares of len(joints) + 1 bones in a row for a place s along them"""
    c = [1.0] + [ss(s, j - b, j + b) for j in joints] + [0.0]; return [c[i] - c[i + 1] for i in range(len(joints) + 1)]
# "belly_free": [0.03, 0.10, 0.48]: above the third value (height) the hind legs let go of the skin towards the middle line,
# fully at the first distance from it, not at all at the second. The smoothing at the hip spreads thigh and shin weight
# over the belly (fox: a fifth to two fifths on the middle line), and two legs then pull it apart or crumple it.
# Only ahead of the hip joint: behind it the same skin is the inside of the thigh, and letting go there dents it.
if J.get("belly_free"):
    y0, y1, zmin = J["belly_free"]; LG = {lion.vertex_groups[n].index for n in ("leg_left_a", "leg_right_a", "leg_left_b", "leg_right_b")}; cnt = 0
    for v in me.vertices:
        w = [(g.group, g.weight) for g in v.groups if g.group in LG and g.weight > 1e-5]
        if not w: continue
        free = (1 - ss(abs(v.co.y), y0, y1)) * ss(v.co.z, zmin - 0.03, zmin + 0.03) * ss(v.co.x, HIP[0] + 0.03, HIP[0] + 0.15)
        if free < 1e-3: continue
        cnt += 1; lion.vertex_groups["spine_a"].add([v.index], sum(x for _, x in w) * free, "ADD")
        for gi, x in w: lion.vertex_groups[gi].add([v.index], x * (1 - free), "REPLACE")
    print("RIG belly_free: %d vertices" % cnt)
if J.get("trunk_split"):
    jx = [arm.bones[n].head_local.x for n in ("spine_a", "spine_b", "spine_c")]
    print("RIG trunk_split: %d vertices" % resplit(["hips", "spine_a", "spine_b", "spine_c"], lambda p: ladder(p.x, jx, J["trunk_split"])))
if J.get("tail_split"):
    TB = TAILB; NT = len(TB); tp = [arm.bones[TB[0]].head_local.copy()] + [arm.bones[n].tail_local.copy() for n in TB]; ln = [0.0]
    for i in range(NT): ln.append(ln[-1] + (tp[i + 1] - tp[i]).length)
    def along(p):
        best = None
        for i in range(NT):
            d = tp[i + 1] - tp[i]; u = max(0.0, min(1.0, (p - tp[i]).dot(d) / d.length_squared)); e = (p - tp[i] - d * u).length
            if best is None or e < best[0]: best = (e, ln[i] + u * d.length)
        return best[1]
    print("RIG tail_split: %d vertices" % resplit(TB, lambda p: ladder(along(p), ln[1:NT], J["tail_split"])))

# --- "tail_root": [-0.06, 0.12] (metres along the first tail bone from its head): where the pelvis lets go of the tail. Every
#     vertex that has some tail weight gets its tail / pelvis shares from its place along the first bone, so that the whole
#     ring of the root turns together over that length instead of where bone heat happened to change over.
if J.get("tail_root"):
    r0, r1 = J["tail_root"]; b0 = arm.bones[TAILB[0]]; o = b0.head_local.copy(); ax = (b0.tail_local - o).normalized(); TI = {lion.vertex_groups[n].index: n for n in TAILB}; hi = lion.vertex_groups["hips"].index; cnt = 0
    for v in me.vertices:
        tw = {g.group: g.weight for g in v.groups if g.group in TI}; t = sum(tw.values()); h = next((g.weight for g in v.groups if g.group == hi), 0.0)
        if t < J.get("tail_root_min", 0.25): continue
        k = ss((v.co - o).dot(ax), r0, r1); tot = t + h; cnt += 1
        for gi, w in tw.items(): lion.vertex_groups[gi].add([v.index], w / t * tot * k, "REPLACE")
        lion.vertex_groups["hips"].add([v.index], tot * (1 - k), "REPLACE")
    print("RIG tail_root: %d vertices" % cnt)

# --- "chest_split": [-0.02, 0.18] (metres along the neck's first bone, from its base): the breast is ribcage, not neck.
#     Bone heat gives the whole ruff to the neck bones, down to between the front legs (fox: 80-87 % neck at z 0.62-0.74,
#     still 40 % at 0.42), so every nod and every lowered neck pulls the chest in between the legs: "the chest shrinks".
#     Below the first value the neck's and head's weight goes to the last spine bone, above the second it stays.
if J.get("chest_split") and nb:
    lo, hi = J["chest_split"]; n0 = arm.bones["neck"]; o = Vector(n0.head_local); ax = (Vector(n0.tail_local) - o).normalized()
    NK = {lion.vertex_groups[b.name].index for b in arm.bones if b.name == "head" or b.name == "neck" or b.name.startswith("neck_")}; gs = lion.vertex_groups["spine_c"]; cnt = 0
    for v in me.vertices:
        keep = ss((v.co - o).dot(ax), lo, hi); w = [(g.group, g.weight) for g in v.groups if g.group in NK and g.weight > 1e-5]
        if keep >= 1.0 or not w: continue
        moved = sum(x for _, x in w) * (1 - keep); cnt += 1
        for gi, x in w: lion.vertex_groups[gi].add([v.index], x * keep, "REPLACE")
        gs.add([v.index], moved, "ADD")
    print("RIG chest_split: %d vertices of the breast follow the ribcage" % cnt)

# --- the skull is bone: it must not bend. Bone heat and every smoothing pass above let the neck bones into it - on the
#     fox the ears followed the head bone by only 46-76 % (the rest was the last neck bone) and even the muzzle carried
#     2-7 % of neck. Whenever head and neck turned against each other (a gaze, a nod, a sit) the head itself bent and
#     the ears leaned ("no, it is deformed - the skull must be rigid"). Everything on the head's side of a plane through
#     the skull-base joint, square to the last neck bone, now follows the head bone alone; over "skull_blend" metres
#     behind that plane the old weights fade in. "skull_back" moves the plane back (the jaw's corner and the nape belong
#     to the skull). "skull_rigid": false turns it off.
if J.get("skull_rigid", True):
    hb = arm.bones["head"]; nbone = hb.parent
    jn = Vector(hb.head_local); nrm = (jn - Vector(nbone.head_local)).normalized()
    back, blend = float(J.get("skull_back", 0.02)), float(J.get("skull_blend", 0.10)); gh = lion.vertex_groups["head"]
    def harden():
        n = 0
        for v in me.vertices:
            sd = (v.co - jn).dot(nrm) + back                   # > 0: skull; -blend .. 0: fading into the neck
            if sd <= -blend: continue
            t = ss(sd, -blend, 0.0); w = {g.group: g.weight for g in v.groups}
            for gi, wt in w.items():
                if gi != gh.index: lion.vertex_groups[gi].add([v.index], wt * (1.0 - t), "REPLACE")
            gh.add([v.index], w.get(gh.index, 0.0) * (1.0 - t) + t, "REPLACE"); n += t >= 0.999
        bpy.context.view_layer.objects.active = lion
        bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)
        return n
    harden()
    # The fade-out band is fur in separate shells (cheek tufts, the mane's top): averaged by distance so that they turn
    # together, or a tuft half on the skull tears away from the one under it. Then the skull is made hard again.
    band = [v.index for v in me.vertices if -blend - 0.05 < (v.co - jn).dot(nrm) + back < 0.0]
    spatial_avg(band, 0.05, 2); cnt = harden()
    print("RIG skull rigid:", cnt, "vertices follow the head bone alone")
lr = 0; dom = {}; N = {g.index: g.name for g in lion.vertex_groups}      # groups added since (shoulder helper)
for v in me.vertices:
    ns = [N[g.group] for g in v.groups if g.weight > 0.05]
    if any("_left_" in n for n in ns) and any("_right_" in n for n in ns): lr += 1
    d = N[max(v.groups, key=lambda g: g.weight).group]; dom[d] = dom.get(d, 0) + 1
print("RIG unweighted", sum(1 for v in me.vertices if not v.groups), "shared left+right", lr)
print("RIG dominant", dict(sorted(dom.items())))

# --- check renders: bones over x-ray mesh (side, top) and a test pose
scn = bpy.context.scene
scn.render.engine = "BLENDER_WORKBENCH"; sh = scn.display.shading; sh.light = "STUDIO"; sh.show_cavity = True; sh.color_type = "MATERIAL"
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); scn.collection.objects.link(cam); scn.camera = cam
cam.data.type = "ORTHO"; scn.render.image_settings.file_format = "JPEG"
sticks = []
for n in B:
    pb = rig.pose.bones[n]; h = rig.matrix_world @ pb.head; t = rig.matrix_world @ pb.tail
    bpy.ops.mesh.primitive_cone_add(vertices=6, radius1=0.016, radius2=0.004, depth=(t - h).length, location=(h + t) / 2)
    o = bpy.context.object; o.rotation_euler = (t - h).to_track_quat("Z", "Y").to_euler()
    m = bpy.data.materials.new("s"); m.diffuse_color = (1, 0.15, 0.1, 1); o.data.materials.append(m); sticks.append(o)
VIEWS = {"side": ((0, 6, 0.6), (math.radians(90), 0, math.radians(180)), 2.3, (1600, 1050)), "top": ((0, 0, 6), (0, 0, math.radians(180)), 2.3, (1600, 700))}
def shot(tag, xray):
    sh.show_xray = xray; sh.xray_alpha = 0.3
    for k, (loc, rot, sc, res) in VIEWS.items():
        cam.location = loc; cam.rotation_euler = rot; cam.data.ortho_scale = sc
        scn.render.resolution_x, scn.render.resolution_y = res
        scn.render.filepath = f"{out}/{name}_{tag}_{k}.jpg"; bpy.ops.render.render(write_still=True)
shot("bones", True)
for o in sticks: bpy.data.objects.remove(o)
def swing(n, deg, axis=(0, 1, 0)):
    pb = rig.pose.bones[n]; pb.rotation_mode = "QUATERNION"
    pb.rotation_quaternion = Quaternion(pb.bone.matrix_local.to_3x3().inverted() @ Vector(axis), math.radians(deg))
for pb in rig.pose.bones: pb.rotation_mode = "QUATERNION"
for n, a in {"arm_left_a": -35, "arm_left_b": 50, "arm_left_c": 60, "arm_right_a": 25, "leg_right_a": 30, "leg_right_b": -35, "leg_right_c": 30,
             "leg_left_a": -25, "neck": 20, "head": 10, "tail_a": -20, "tail_c": -25, "spine_b": 5}.items(): swing(n, a)
bpy.context.view_layer.update(); shot("pose", False)
for pb in rig.pose.bones: pb.rotation_quaternion = (1, 0, 0, 0)
bpy.data.objects.remove(cam)
bpy.ops.wm.save_as_mainfile(filepath=f"{out}/{name}.blend")
print("RIG DONE")
