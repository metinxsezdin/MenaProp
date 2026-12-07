# Build a rig from a spec and export it for Unity (2026-12-06).
#   blender -b --factory-startup --python rig_build.py -- <spec.json>
# The spec is written by Claude after looking at rig_inspect.py's pictures (see SKILL.md). All positions are in the
# space inspect.json reports (Blender world, Z up, metres).
# {
#   "mesh": "<name>_low.fbx", "name": "<name>", "out_dir": "rig",
#   "maps": {"albedo": "...png", "metallic_smoothness": "...png", "normal": "...png"},        optional
#   "bones": [{"name": "root", "head": [x, y, z], "tail": [x, y, z]},
#             {"name": "lid", "parent": "root", "head": [...], "tail": [...], "roll": 0}],    the first bone is the root
#   "bind": "regions" | "auto",       regions: every vertex belongs to one bone (rigid parts); auto: Blender's
#                                     automatic weights from the bones (soft, bending things)
#   "regions": [{"bone": "lid", "islands": [2, 3]},                         connected parts by inspect.json number
#               {"bone": "lid", "box": {"min": [..], "max": [..]}},         vertices inside a box
#               {"bone": "lid", "plane": {"point": [..], "normal": [..]}}], vertices on the normal's side of a plane
#                                     later entries win; whatever no entry names stays on the root bone
#   "smooth": 0,                      regions only: blur the weights this many times across edges (soft joints)
#   "poses": [{"name": "open", "rot": {"lid": [-70, 0, 0]}, "loc": {"lid": [0, 0, 0]}}],   check pictures; rotation
#                                     is XYZ degrees in the bone's own axes (Y runs along the bone), loc in metres
#   "animations": [{"name": "Open", "fps": 30, "keys": [{"frame": 1, "rot": {"lid": [0, 0, 0]}},
#                                                        {"frame": 30, "rot": {"lid": [-70, 0, 0]}}]}]   optional clips
# }
# Writes into out_dir: <name>_rigged.fbx (mesh + armature + clips), <name>_rig.blend, rig_bones.jpg (the bones seen
# through the model), pose_<name>.jpg per pose, rig_report.json (vertices per bone, warnings, the files).
import json
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rig_common as rc  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:]
spec_path = os.path.abspath(argv[0])
with open(spec_path, encoding="utf-8") as f:
    spec = json.load(f)
base = os.path.dirname(spec_path)


def path(p):
    return p if os.path.isabs(p) else os.path.normpath(os.path.join(base, p))


def fail(msg):
    raise SystemExit("RIG ERROR " + msg)


name = spec.get("name") or "prop"
out = path(spec.get("out_dir") or ".")
os.makedirs(out, exist_ok=True)
bones = spec.get("bones") or []
if not bones:
    fail("the spec has no bones")
names = [b.get("name") for b in bones]
if len(set(names)) != len(names) or not all(isinstance(n, str) and n for n in names):
    fail("every bone needs its own name")
for b in bones:
    if b.get("parent") and b["parent"] not in names[:names.index(b["name"])]:
        fail("bone %s: its parent %r must be listed before it" % (b["name"], b.get("parent")))
    if (Vector(b["head"]) - Vector(b["tail"])).length < 1e-5:
        fail("bone %s has no length (head = tail)" % b["name"])
warnings = []

bpy.ops.wm.read_factory_settings(use_empty=True)
obj = rc.load(path(spec["mesh"]))
obj.name = obj.data.name = name
lo, hi = rc.bounds(obj)
diag = (hi - lo).length or 1.0
for b in bones:                                    # a bone far outside the model is almost always a wrong axis
    for end in ("head", "tail"):
        p = Vector(b[end])
        if any(p[i] < lo[i] - diag * 0.5 or p[i] > hi[i] + diag * 0.5 for i in range(3)):
            warnings.append("bone %s: its %s %s is far outside the model (%s .. %s)" % (b["name"], end, rc.r3(p), rc.r3(lo), rc.r3(hi)))

# ---- armature
arm_data = bpy.data.armatures.new(name + "_rig")
arm = bpy.data.objects.new(name + "_rig", arm_data)
bpy.context.scene.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode="EDIT")
for b in bones:
    eb = arm_data.edit_bones.new(b["name"])
    eb.head, eb.tail = Vector(b["head"]), Vector(b["tail"])
    eb.roll = math.radians(float(b.get("roll") or 0))
    if b.get("parent"):
        eb.parent = arm_data.edit_bones[b["parent"]]
        eb.use_connect = bool(b.get("connect"))
bpy.ops.object.mode_set(mode="OBJECT")

# ---- skin
mode = spec.get("bind") or "regions"
verts = obj.data.vertices
if mode == "auto":
    for o in bpy.data.objects:
        o.select_set(o in (obj, arm))
    bpy.context.view_layer.objects.active = arm
    try:
        bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    except Exception as e:  # noqa: BLE001
        fail("automatic weights failed (%s); use bind=regions" % str(e)[:120])
    groups = {g.index: g.name for g in obj.vertex_groups}
    if not any(v.groups for v in verts):
        fail("automatic weights gave no weights (the mesh may have holes or loose parts); use bind=regions")
elif mode == "regions":
    owner = [names[0]] * len(verts)
    parts = None
    for n, r in enumerate(spec.get("regions") or []):
        if r.get("bone") not in names:
            fail("region %d names an unknown bone %r" % (n, r.get("bone")))
        picked = set()
        if "islands" in r:
            parts = parts or rc.islands(obj)
            for i in r["islands"]:
                if not isinstance(i, int) or not 0 <= i < len(parts):
                    fail("region %d: there is no island %r (the model has %d)" % (n, i, len(parts)))
                picked.update(parts[i]["verts"])
        if "box" in r:
            a, z = Vector(r["box"]["min"]), Vector(r["box"]["max"])
            inside = {v.index for v in verts if all(a[i] <= v.co[i] <= z[i] for i in range(3))}
            picked = picked & inside if "islands" in r else inside
        if "plane" in r:
            p0, nrm = Vector(r["plane"]["point"]), Vector(r["plane"]["normal"]).normalized()
            side = {v.index for v in verts if (v.co - p0).dot(nrm) >= 0}
            picked = picked & side if ("islands" in r or "box" in r) else side
        if not picked:
            warnings.append("region %d (bone %s) holds no vertices" % (n, r["bone"]))
        for i in picked:
            owner[i] = r["bone"]
    vg = {n: obj.vertex_groups.new(name=n) for n in names}
    by = {}
    for i, b in enumerate(owner):
        by.setdefault(b, []).append(i)
    for b, idx in by.items():
        vg[b].add(idx, 1.0, "REPLACE")
    mod = obj.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    obj.parent = arm
    smooth = int(spec.get("smooth") or 0)
    if smooth > 0:                                  # every vertex gets a share of its neighbours' bones
        import bmesh
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        w = [{owner[v.index]: 1.0} for v in bm.verts]
        for _ in range(min(smooth, 20)):
            nw = []
            for v in bm.verts:
                acc = dict(w[v.index])
                for e in v.link_edges:
                    for k, x in w[e.other_vert(v).index].items():
                        acc[k] = acc.get(k, 0.0) + x
                s = sum(acc.values())
                nw.append({k: x / s for k, x in acc.items()})
            w = nw
        bm.free()
        for g in vg.values():
            g.remove(range(len(verts)))
        for i, d in enumerate(w):
            for k, x in d.items():
                if x > 0.01:
                    vg[k].add([i], x, "REPLACE")
else:
    fail('bind must be "regions" or "auto"')

counts = {n: 0 for n in names}
unweighted = 0
gname = {g.index: g.name for g in obj.vertex_groups}
for v in verts:
    best = max(v.groups, key=lambda g: g.weight, default=None)
    if best is None or best.weight <= 0:
        unweighted += 1
    elif gname.get(best.group) in counts:
        counts[gname[best.group]] += 1
if unweighted:
    warnings.append("%d vertices follow no bone" % unweighted)
for n in names[1:]:
    if not counts[n]:
        warnings.append("bone %s moves no vertices" % n)

# ---- material (the Unity maps by file name, like make_unity_fbx.py)
maps = spec.get("maps") or {}
albedo = path(maps["albedo"]) if maps.get("albedo") else None
obj.data.materials.clear()
mat = bpy.data.materials.new(name + "_mat")
mat.use_nodes = True
nt = mat.node_tree
bsdf = nt.nodes["Principled BSDF"]


def tex(p, colour):
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = bpy.data.images.load(p)
    if not colour:
        n.image.colorspace_settings.name = "Non-Color"
    return n


if albedo and os.path.isfile(albedo):
    nt.links.new(tex(albedo, True).outputs["Color"], bsdf.inputs["Base Color"])
if maps.get("metallic_smoothness") and os.path.isfile(path(maps["metallic_smoothness"])):
    tms = tex(path(maps["metallic_smoothness"]), False)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(tms.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Red"], bsdf.inputs["Metallic"])
    inv = nt.nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.inputs[0].default_value = 1.0
    nt.links.new(tms.outputs["Alpha"], inv.inputs[1])
    nt.links.new(inv.outputs["Value"], bsdf.inputs["Roughness"])
if maps.get("normal") and os.path.isfile(path(maps["normal"])):
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(tex(path(maps["normal"]), False).outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
obj.data.materials.append(mat)
for p in obj.data.polygons:
    p.material_index = 0

# ---- pictures
sc, cam = rc.scene_setup()
sh = sc.display.shading
pb = arm.pose.bones
for b in pb:
    b.rotation_mode = "XYZ"


def set_pose(rot=None, loc=None):
    for b in pb:
        b.rotation_euler = (0, 0, 0)
        b.location = (0, 0, 0)
    for k, v in (rot or {}).items():
        if k not in pb:
            fail("a pose names an unknown bone %r" % k)
        pb[k].rotation_euler = rc.deg(v)
    for k, v in (loc or {}).items():
        if k not in pb:
            fail("a pose names an unknown bone %r" % k)
        pb[k].location = Vector(v)
    bpy.context.view_layer.update()


def posed_bounds():
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    pts = [ev.matrix_world @ v.co for v in me.vertices]
    a = Vector([min(p[i] for p in pts) for i in range(3)])
    z = Vector([max(p[i] for p in pts) for i in range(3)])
    ev.to_mesh_clear()
    return a, z


size = hi - lo
thin = min(range(3), key=lambda k: size[k])
main_view = Vector((0.0, 0.0, 0.0))
main_view[thin] = 1.0 if thin == 2 else -1.0       # the broad side, a little from the side and from above
main_view += Vector((0.45, 0.0, 0.35)) if thin == 1 else Vector((0.0, -0.45, 0.35)) if thin == 0 else Vector((0.35, -0.45, 0.0))
views = [("a", main_view), ("b", Vector((-main_view.x, -main_view.y, main_view.z)))]
pictures = {}

# the bones as coloured sticks seen through the model
sticks = []
for n, b in enumerate(bones):
    h, t = Vector(b["head"]), Vector(b["tail"])
    me = bpy.data.meshes.new("stick")
    length = (t - h).length
    bpy.ops.mesh.primitive_cone_add(vertices=8, radius1=diag * 0.02, radius2=diag * 0.004, depth=length)
    s = bpy.context.active_object
    s.location = (h + t) / 2
    s.rotation_euler = (t - h).to_track_quat("Z", "Y").to_euler()
    s.data.materials.append(rc.flat_material("bone_%d" % n, rc.PALETTE[n % len(rc.PALETTE)][1]))
    sticks.append(s)
    bpy.data.meshes.remove(me)
ghost = rc.flat_material("ghost", (0.8, 0.8, 0.8))
obj.data.materials.append(ghost)
for p in obj.data.polygons:
    p.material_index = 1
sh.show_xray = True
sh.xray_alpha = 0.35
set_pose()
for tag, v in views:
    rc.aim(cam, lo, hi, v, 1.35)
    sc.render.filepath = os.path.join(out, "rig_bones_%s.jpg" % tag)
    bpy.ops.render.render(write_still=True)
    pictures["bones_" + tag] = "rig_bones_%s.jpg" % tag
sh.show_xray = False
for s in sticks:
    bpy.data.objects.remove(s, do_unlink=True)
for p in obj.data.polygons:
    p.material_index = 0
obj.data.materials.pop(index=1)
if albedo and os.path.isfile(albedo):
    sh.color_type = "TEXTURE"
else:
    mat.diffuse_color = (0.78, 0.77, 0.75, 1)

poses = spec.get("poses") or []
for ps in poses:
    pn = "".join(c if c.isalnum() or c in "_-" else "_" for c in str(ps.get("name") or "pose"))[:40]
    set_pose(ps.get("rot"), ps.get("loc"))
    a, z = posed_bounds()
    a, z = Vector([min(a[i], lo[i]) for i in range(3)]), Vector([max(z[i], hi[i]) for i in range(3)])
    for tag, v in views:
        rc.aim(cam, a, z, v, 1.25)
        sc.render.filepath = os.path.join(out, "pose_%s_%s.jpg" % (pn, tag))
        bpy.ops.render.render(write_still=True)
        pictures["pose_%s_%s" % (pn, tag)] = "pose_%s_%s.jpg" % (pn, tag)
set_pose()

# ---- animation clips (one action per clip, each on its own NLA track so the FBX carries them as separate takes)
clips = []
for an in spec.get("animations") or []:
    an_name = str(an.get("name") or "Clip")[:60]
    keys = sorted(an.get("keys") or [], key=lambda k: k.get("frame", 1))
    if len(keys) < 2:
        warnings.append("animation %s needs at least two keys" % an_name)
        continue
    if not arm.animation_data:
        arm.animation_data_create()
    act = bpy.data.actions.new(an_name)
    arm.animation_data.action = act
    moved = sorted({b for k in keys for b in list((k.get("rot") or {}).keys()) + list((k.get("loc") or {}).keys())})
    for k in keys:
        set_pose(k.get("rot"), k.get("loc"))
        for b in moved:
            if b not in pb:
                fail("animation %s names an unknown bone %r" % (an_name, b))
            pb[b].keyframe_insert("rotation_euler", frame=int(k.get("frame", 1)))
            pb[b].keyframe_insert("location", frame=int(k.get("frame", 1)))
    arm.animation_data.action = None
    tr = arm.animation_data.nla_tracks.new()
    tr.name = an_name
    strip = tr.strips.new(an_name, int(keys[0].get("frame", 1)), act)
    strip.name = an_name
    clips.append({"name": an_name, "frames": [int(keys[0].get("frame", 1)), int(keys[-1].get("frame", 1))], "bones": moved})
    sc.render.fps = int(an.get("fps") or 30)
set_pose()

# ---- files
blend = os.path.join(out, name + "_rig.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend)
fbx = os.path.join(out, name + "_rigged.fbx")
for o in bpy.data.objects:
    o.select_set(o in (obj, arm))
bpy.context.view_layer.objects.active = arm
bpy.ops.export_scene.fbx(filepath=fbx, use_selection=True, object_types={"ARMATURE", "MESH"}, path_mode="STRIP",
                         mesh_smooth_type="FACE", add_leaf_bones=False, bake_space_transform=False,
                         use_armature_deform_only=True, bake_anim=bool(clips), bake_anim_use_nla_strips=True,
                         bake_anim_use_all_actions=False, bake_anim_use_all_bones=True, bake_anim_simplify_factor=0.0)
# the same rig as a GLB (2026-12-07) for MenaProp's 3D view, which plays the clips (three.js reads GLB, not FBX);
# one glTF animation per NLA track, i.e. per clip. A failure here is a warning: the FBX is what Unity uses.
glb = os.path.join(out, name + "_rigged.glb")
# glTF wants metal in B and roughness in G; Unity's MetallicSmoothness has metal in R and smoothness in A. For the GLB
# the material reads the map the app already made for its own preview (<name>_gltf_metalrough.png, run_prop.py) when it
# is next to the maps; else metal and roughness come from the Unity map through the nodes above (Blender converts them).
ms = path(maps["metallic_smoothness"]) if maps.get("metallic_smoothness") else None
gmr = os.path.join(os.path.dirname(ms), name + "_gltf_metalrough.png") if ms else None
if gmr and os.path.isfile(gmr):
    for n in [n for n in nt.nodes if n.type in ("SEPARATE_COLOR", "MATH")] + [
            n for n in nt.nodes if n.type == "TEX_IMAGE" and n.image and os.path.normcase(bpy.path.abspath(n.image.filepath)) == os.path.normcase(ms)]:
        nt.nodes.remove(n)
    t = tex(gmr, False)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(t.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
try:
    bpy.ops.export_scene.gltf(filepath=glb, use_selection=True, export_format="GLB", export_apply=False,
                              export_animations=bool(clips), export_animation_mode="NLA_TRACKS",
                              export_force_sampling=True, export_skins=True, export_def_bones=True)
except Exception as e:  # noqa: BLE001
    warnings.append("the GLB for the 3D view was not made (%s)" % str(e)[:160])
    glb = None
report = {"name": name, "bind": mode, "bones": [{"name": b["name"], "parent": b.get("parent"), "vertices": counts[b["name"]]} for b in bones],
          "vertices": len(verts), "tris": sum(len(p.vertices) - 2 for p in obj.data.polygons), "unweighted": unweighted,
          "clips": clips, "warnings": warnings, "fbx": os.path.basename(fbx), "blend": os.path.basename(blend),
          "glb": os.path.basename(glb) if glb and os.path.isfile(glb) else None, "fps": sc.render.fps,
          "pictures": pictures, "spec": os.path.basename(spec_path)}
with open(os.path.join(out, "rig_report.json"), "w", encoding="utf-8") as f:
    json.dump(report, f, indent=1)
for w in warnings:
    print("RIG WARNING " + w, flush=True)
print("RIG DONE %d bones, %d clips, %s (%d bytes)" % (len(bones), len(clips), os.path.basename(fbx), os.path.getsize(fbx)), flush=True)
