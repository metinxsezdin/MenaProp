"""Import a generated quadruped, normalise it, check it against the pose rules, measure where the joints go.

  blender --background --factory-startup --python inspect_mesh.py -- model.fbx out_dir [--level]

Normalised: Z up, facing +X, nose at x=+1, tail tip at x=-1 (2 units long), feet on z=0, left side = +Y, object "Lion".
Writes out_dir/mesh.blend, view_*.jpg (side, q, front, back, top, under) and head_*.jpg (front, top, left, right).
Prints lines starting with CHECK (pose rules) and PROF (outlines to place the joints from). LOOK at the pictures too:
numbers miss a turned head on a model whose paws are symmetric."""
import bpy, sys, math
from mathutils import Vector

src, out = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
if src.lower().endswith(".fbx"): bpy.ops.import_scene.fbx(filepath=src)
else: bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
bpy.ops.object.select_all(action="DESELECT")
for o in meshes: o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1: bpy.ops.object.join()
ob = bpy.context.view_layer.objects.active; ob.name = "Lion"
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
for o in list(bpy.data.objects):
    if o is not ob: bpy.data.objects.remove(o)
me = ob.data
# a .glb splits vertices along UV seams and hard edges: bone heat then finds no solution and weights nothing
# (build_rig.py stops). Weld them back; the UVs live on the face corners and stay as they are.
import bmesh
_bm = bmesh.new(); _bm.from_mesh(me); _n0 = len(_bm.verts)
bmesh.ops.remove_doubles(_bm, verts=_bm.verts, dist=1e-5); _bm.to_mesh(me); _bm.free()
if _n0 != len(me.vertices): print("CHECK welded %d split vertices (seams of a .glb)" % (_n0 - len(me.vertices)))
co = [v.co.copy() for v in me.vertices]
mn = Vector([min(c[i] for c in co) for i in range(3)]); mx = Vector([max(c[i] for c in co) for i in range(3)])
print("CHECK verts %d faces %d (quads %d, triangles %d)" % (len(co), len(me.polygons), sum(1 for p in me.polygons if len(p.vertices) == 4), sum(1 for p in me.polygons if len(p.vertices) == 3)))

# loose parts: more than one big part means more than one animal, or a base
adj = {}
for e in me.edges:
    a, b = e.vertices; adj.setdefault(a, []).append(b); adj.setdefault(b, []).append(a)
seen = set(); parts = []
for i in range(len(co)):
    if i in seen: continue
    stack = [i]; seen.add(i); n = 0
    while stack:
        a = stack.pop(); n += 1
        for b in adj.get(a, []):
            if b not in seen: seen.add(b); stack.append(b)
    parts.append(n)
parts.sort(reverse=True)
print("CHECK loose parts", parts[:8], "-> a second big part: LOOK at the pictures. It is either a second animal / a base (regenerate) or a bushy tail made as its own shell (fine)" if len(parts) > 1 and parts[1] > 0.2 * parts[0] else "-> one body, small loose bits are whiskers / mane tufts")

# normalise
size = mx - mn
if size.y > size.x:
    for v in me.vertices: v.co = Vector((v.co.y, -v.co.x, v.co.z))
    co = [v.co.copy() for v in me.vertices]
    mn = Vector([min(c[i] for c in co) for i in range(3)]); mx = Vector([max(c[i] for c in co) for i in range(3)])
s = 2.0 / (mx.x - mn.x)
for v in me.vertices: v.co = Vector(((v.co.x - (mn.x + mx.x) / 2) * s, (v.co.y - (mn.y + mx.y) / 2) * s, (v.co.z - mn.z) * s))
co = [v.co.copy() for v in me.vertices]
if max(c.z for c in co if c.x < -0.7) > max(c.z for c in co if c.x > 0.7):      # the head end is the tall end
    for v in me.vertices: v.co = Vector((-v.co.x, -v.co.y, v.co.z))
    co = [v.co.copy() for v in me.vertices]
# paws off the ground in the rest pose: generated models often have one pair of paws a few cm in the air
# (the fox's hind paws were 3 cm up; it looked like an animation fault). Report it; rotate only on request,
# because rotating the body to fix short legs spoils the match with the reference.
import math as _m
fr = [c for c in co if c.x > 0.1 and c.z < min(c2.z for c2 in co if c2.x > 0.1) + 0.03]
hd = [c for c in co if -0.75 < c.x < 0.0 and abs(c.y) > 0.05 and c.z < min(c2.z for c2 in co if -0.75 < c2.x < 0.0 and abs(c2.y) > 0.05) + 0.03]
zf, zh = min(c.z for c in fr), min(c.z for c in hd); xf, xh = sum(c.x for c in fr) / len(fr), sum(c.x for c in hd) / len(hd)
ang = _m.atan2(zh - zf, xf - xh)
LEVEL = "--level" in sys.argv
print("CHECK paws at rest: front lowest z %.3f, hind lowest z %.3f (tilt %.2f degrees)%s" % (zf, zh, _m.degrees(ang), " -> levelled" if LEVEL else " -> walk.py plants every paw on the ground by itself; pass --level only if the whole body is visibly tilted against the reference"))
if LEVEL and abs(zh - zf) > 0.004:
    ca, sa = _m.cos(ang), _m.sin(ang)
    for v in me.vertices:
        x, z = v.co.x - xf, v.co.z - zf
        v.co = Vector((xf + x * ca - z * sa, v.co.y, zf + x * sa + z * ca))
    co = [v.co.copy() for v in me.vertices]; zmin = min(c.z for c in co); xmax = max(c.x for c in co)
    for v in me.vertices: v.co = Vector((v.co.x + 1.0 - xmax, v.co.y, v.co.z - zmin))
    co = [v.co.copy() for v in me.vertices]
    print("LEVEL %.6f %.4f %.4f %.4f %.4f" % (ang, xf, zf, 1.0 - xmax, -zmin))
me.update()
print("CHECK size x %.2f..%.2f  y %.2f..%.2f  z 0..%.2f" % (min(c.x for c in co), max(c.x for c in co), min(c.y for c in co), max(c.y for c in co), max(c.z for c in co)))

# paws on the ground
low = [c for c in co if c.z < 0.06]; cl = []
for c in low:
    for k in cl:
        if (Vector((k[0].x, k[0].y, 0)) - Vector((c.x, c.y, 0))).length < 0.22: k.append(c); break
    else: cl.append([c])
cl = [k for k in cl if len(k) > 15]
cen = sorted([(sum(c.x for c in k) / len(k), sum(c.y for c in k) / len(k)) for k in cl], reverse=True)
print("CHECK ground contacts %d (want 4):" % len(cen), " ".join("(x %.2f y %+.2f)" % c for c in cen))
if len(cen) == 4:
    f, h = sorted(cen[:2], key=lambda c: c[1]), sorted(cen[2:], key=lambda c: c[1])
    print("CHECK left/right paw offset: front dx %.3f, hind dx %.3f (want < 0.03: a staggered pair means a walking pose)" % (abs(f[0][0] - f[1][0]), abs(h[0][0] - h[1][0])))
# head straight?
tip = max(co, key=lambda c: c.x)
print("CHECK nose tip y %+.3f (want |y| < 0.03: more means the head is turned or tilted)" % tip.y)
for a in (0.6, 0.8):
    sl = [c for c in co if a <= c.x < a + 0.1 and c.z > 0.75]
    if sl: print("CHECK head slice x %.1f: y %+.3f..%+.3f, mean %+.3f (want symmetric, mean near 0)" % (a, min(c.y for c in sl), max(c.y for c in sl), sum(c.y for c in sl) / len(sl)))
# tail free of the legs?
hind_x = min(c[0] for c in cen) if cen else -0.4
tail = [c for c in co if c.x < hind_x - 0.2 and abs(c.y) < 0.08]
print("CHECK tail lowest point z %.2f (want > 0.10: on the ground or against a leg it fuses and stretches)" % (min(c.z for c in tail) if tail else -1))

# outlines for placing joints
print("PROF front leg, one side (y > 0.05): z, rear x, front x  -> elbow where the leg meets the chest, wrist at ~40 % of that height")
fx = max(c[0] for c in cen) if cen else 0.5
z = 0.0
while z < 0.63:
    sl = [c for c in co if z <= c.z < z + 0.03 and c.y > 0.05 and fx - 0.35 < c.x < fx + 0.25]
    if sl: print("PROF F z %.2f  %.3f %.3f | y %.2f..%.2f" % (z, min(c.x for c in sl), max(c.x for c in sl), min(c.y for c in sl), max(c.y for c in sl)))
    z += 0.03
print("PROF hind leg, one side: z, rear x, front x  -> hock = rear-most point low on the leg, knee = front of the thigh at the belly line")
z = 0.0
while z < 0.75:
    sl = [c for c in co if z <= c.z < z + 0.03 and c.y > 0.05 and hind_x - 0.3 < c.x < hind_x + 0.45]
    if sl: print("PROF H z %.2f  %.3f %.3f | y %.2f..%.2f" % (z, min(c.x for c in sl), max(c.x for c in sl), min(c.y for c in sl), max(c.y for c in sl)))
    z += 0.03
print("PROF midline (|y| < 0.05): x, z bottom, z top  -> spine a few cm under the back, tail along its centre")
x = -1.0
while x < 1.0:
    sl = [c for c in co if x <= c.x < x + 0.1 and abs(c.y) < 0.05]
    if sl: print("PROF M x %+.1f  %.2f %.2f" % (x, min(c.z for c in sl), max(c.z for c in sl)))
    x += 0.1

mat = bpy.data.materials.new("m"); mat.diffuse_color = (0.72, 0.55, 0.33, 1); me.materials.clear(); me.materials.append(mat)
scn = bpy.context.scene; scn.render.engine = "BLENDER_WORKBENCH"; sh = scn.display.shading
sh.light = "STUDIO"; sh.color_type = "MATERIAL"; sh.show_cavity = True; sh.show_shadows = False
scn.world = bpy.data.worlds.new("w"); scn.world.color = (0.05, 0.05, 0.06)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); scn.collection.objects.link(cam); scn.camera = cam
cam.data.type = "ORTHO"; scn.render.image_settings.file_format = "JPEG"
R = math.radians
views = {"view_side": ((0, 6, 0.8), (R(90), 0, R(180)), 2.6), "view_front": ((6, 0, 0.8), (R(90), 0, R(90)), 2.6), "view_back": ((-6, 0, 0.8), (R(90), 0, R(-90)), 2.6),
         "view_top": ((0, 0, 6), (0, 0, R(180)), 2.6), "view_under": ((0, 0, -6), (R(180), 0, 0), 2.6), "view_q": ((4.2, 4.2, 2.6), (R(66), 0, R(135)), 2.6),
         "head_front": ((6, 0, 1.0), (R(90), 0, R(90)), 1.1), "head_top": ((0.65, 0, 6), (0, 0, R(-90)), 1.1),
         "head_left": ((0.65, 6, 1.0), (R(90), 0, R(180)), 1.1), "head_right": ((0.65, -6, 1.0), (R(90), 0, 0), 1.1)}
for k, (loc, rot, sc) in views.items():
    cam.location = loc; cam.rotation_euler = rot; cam.data.ortho_scale = sc
    scn.render.resolution_x, scn.render.resolution_y = (900, 700) if k.startswith("view") else (700, 700)
    scn.render.filepath = f"{out}/{k}.jpg"; bpy.ops.render.render(write_still=True)
bpy.data.objects.remove(cam)
bpy.ops.wm.save_as_mainfile(filepath=out + "/mesh.blend")
print("INSPECT DONE")
