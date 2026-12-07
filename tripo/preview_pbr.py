# PBR preview of a prop with its Unity textures (asset chat, 2026-12-05).
# blender -b --factory-startup --python preview_pbr.py -- <model.fbx|glb> <out_prefix> <albedo.png> <metallic_smoothness.png> <normal.png> [<part.glb> ...]
# Parts (glass, ...) keep their own material and do not move the camera. PREVIEW_SHOTS: front,persp; PREVIEW_SIZE: 1100.
# MetallicSmoothness: metallic in R, smoothness in A (Unity URP). Normal is OpenGL. Lit by Blender's bundled studio HDRI.
# This is a Blender EEVEE look, not Unity URP: use it to judge the material, not final lighting.
import math, os, sys
import bpy
from mathutils import Vector, Matrix
src, prefix, albedo, ms, normal = sys.argv[sys.argv.index("--") + 1:][:5]
bpy.ops.wm.read_factory_settings(use_empty=True)
(bpy.ops.import_scene.fbx if src.lower().endswith(".fbx") else bpy.ops.import_scene.gltf)(filepath=src)
sc = bpy.context.scene
meshes = [o for o in sc.objects if o.type == "MESH"]
pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
lo = Vector([min(p[i] for p in pts) for i in range(3)]); hi = Vector([max(p[i] for p in pts) for i in range(3)])
c = (lo + hi) / 2; size = hi - lo
mat = bpy.data.materials.new("pbr"); mat.use_nodes = True
nt = mat.node_tree; bsdf = nt.nodes["Principled BSDF"]
def tex(path, color):
    n = nt.nodes.new("ShaderNodeTexImage"); n.image = bpy.data.images.load(path)
    if not color: n.image.colorspace_settings.name = "Non-Color"
    return n
ta, tm, tn = tex(albedo, True), tex(ms, False), tex(normal, False)
nt.links.new(ta.outputs["Color"], bsdf.inputs["Base Color"])
sep = nt.nodes.new("ShaderNodeSeparateColor"); nt.links.new(tm.outputs["Color"], sep.inputs["Color"])
nt.links.new(sep.outputs["Red"], bsdf.inputs["Metallic"])
inv = nt.nodes.new("ShaderNodeMath"); inv.operation = "SUBTRACT"; inv.inputs[0].default_value = 1.0
nt.links.new(tm.outputs["Alpha"], inv.inputs[1]); nt.links.new(inv.outputs[0], bsdf.inputs["Roughness"])
nm = nt.nodes.new("ShaderNodeNormalMap"); nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
for o in meshes:
    o.data.materials.clear(); o.data.materials.append(mat)
    for p in o.data.polygons: p.use_smooth = True
for part in sys.argv[sys.argv.index("--") + 6:]:
    bpy.ops.import_scene.gltf(filepath=part)
world = bpy.data.worlds.new("w"); sc.world = world; world.use_nodes = True
wn = world.node_tree; env = wn.nodes.new("ShaderNodeTexEnvironment")
# Light: one of Blender's bundled HDRIs (PREVIEW_HDRI, default below) plus a soft key light, so silver reads like Painter's viewport.
hdr = os.path.join(bpy.utils.resource_path("LOCAL"), "datafiles", "studiolights", "world", os.environ.get("PREVIEW_HDRI", "interior") + ".exr")
env.image = bpy.data.images.load(hdr); wn.links.new(env.outputs["Color"], wn.nodes["Background"].inputs["Color"])
wn.nodes["Background"].inputs[1].default_value = float(os.environ.get("PREVIEW_STRENGTH", "1.0"))
key = float(os.environ.get("PREVIEW_KEY", "0"))
if key > 0:
    L = bpy.data.objects.new("key", bpy.data.lights.new("key", "AREA")); sc.collection.objects.link(L)
    L.data.energy = key * max(size) ** 2 * 40; L.data.size = max(size) * 1.5
    L.location = c + Vector((-1.0, -1.5, 1.2)) * max(size) * 1.5
    L.rotation_euler = (c - L.location).to_track_quat("-Z", "Y").to_euler()
for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "CYCLES"):
    try:
        sc.render.engine = eng; break
    except TypeError:
        pass
if sc.render.engine == "CYCLES": sc.cycles.samples = 32
sc.render.film_transparent = True
sc.render.resolution_x = sc.render.resolution_y = int(os.environ.get("PREVIEW_SIZE", "1100"))
shots = os.environ.get("PREVIEW_SHOTS", "front,persp").split(",")
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = "ORTHO"
ax = min(range(3), key=lambda i: size[i])            # the parts sheet faces its thinnest axis
d = Vector((0, 0, 0)); d[ax] = -1.0 if ax == 1 else 1.0
def shot(direction, center, scale, name):
    if name not in shots: return
    cam.location = center + direction.normalized() * max(size) * 3
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.ortho_scale = scale
    sc.render.filepath = "%s_%s.png" % (prefix, name); bpy.ops.render.render(write_still=True)
shot(d, c, max(size) * 1.08, "front")
shot(Matrix.Rotation(math.radians(35), 4, "Z") @ d + Vector((0, 0, 0.35)), c, max(size) * 1.25, "persp")
print("DONE", prefix)
