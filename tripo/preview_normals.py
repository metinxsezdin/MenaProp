# Preview several normal maps on one model, same camera and light (asset chat, 2026-12-05).
# blender -b --factory-startup --python preview_normals.py -- <model.fbx|glb> <out_dir> <normal1.png> [normal2.png ...]
# Clay material (no base colour) so only the normal map is judged. Normal maps are OpenGL (as exported for Unity).
import math, os, sys
import bpy
from mathutils import Vector
args = sys.argv[sys.argv.index("--") + 1:]
src, out, normals = args[0], args[1], args[2:]
bpy.ops.wm.read_factory_settings(use_empty=True)
(bpy.ops.import_scene.fbx if src.lower().endswith(".fbx") else bpy.ops.import_scene.gltf)(filepath=src)
sc = bpy.context.scene
meshes = [o for o in sc.objects if o.type == "MESH"]
pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
lo = Vector([min(p[i] for p in pts) for i in range(3)]); hi = Vector([max(p[i] for p in pts) for i in range(3)])
c = (lo + hi) / 2; size = hi - lo
mat = bpy.data.materials.new("clay"); mat.use_nodes = True
nt = mat.node_tree; bsdf = nt.nodes["Principled BSDF"]
bsdf.inputs["Base Color"].default_value = (0.62, 0.62, 0.64, 1); bsdf.inputs["Roughness"].default_value = 0.45
bsdf.inputs["Metallic"].default_value = 0.0
tex = nt.nodes.new("ShaderNodeTexImage"); nm = nt.nodes.new("ShaderNodeNormalMap")
nt.links.new(tex.outputs["Color"], nm.inputs["Color"]); nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
for o in meshes:
    o.data.materials.clear(); o.data.materials.append(mat)
    for p in o.data.polygons: p.use_smooth = True
world = bpy.data.worlds.new("w"); sc.world = world; world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.5, 0.52, 0.55, 1)
world.node_tree.nodes["Background"].inputs[1].default_value = 0.6
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")); sc.collection.objects.link(sun)
sun.data.energy = 3.0; sun.data.angle = math.radians(8)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = "ORTHO"
for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "CYCLES"):
    try:
        sc.render.engine = eng; break
    except TypeError:
        pass
if sc.render.engine == "CYCLES": sc.cycles.samples = 24
print("ENGINE", sc.render.engine, "size", tuple(round(v, 3) for v in size))
# the parts sheet faces the axis with the smallest extent
ax = min(range(3), key=lambda i: size[i])
d = Vector((0, 0, 0)); d[ax] = 1.0
if ax == 1: d[ax] = -1.0
def look(center, scale, name):
    cam.location = center + d * max(size) * 3
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Z" if ax != 2 else "Y").to_euler()
    cam.data.ortho_scale = scale
    sun.rotation_euler = (cam.rotation_euler.to_matrix() @ Vector((0.9, 0.7, 0.7)).normalized()).to_track_quat("Z", "Y").to_euler()
    sc.render.filepath = os.path.join(out, name); bpy.ops.render.render(write_still=True)
sc.render.resolution_x, sc.render.resolution_y = 900, 900
os.makedirs(out, exist_ok=True)
for n in [None] + normals:
    if n:
        tex.image = bpy.data.images.load(n); tex.image.colorspace_settings.name = "Non-Color"
        nm.inputs["Strength"].default_value = 1.0
        tag = os.path.splitext(os.path.basename(n))[0].split("FakeNormal_")[-1]
    else:
        nm.inputs["Strength"].default_value = 0.0; tag = "0_no_normal"
    look(c, max(size) * 1.05, "pv_%s_all.png" % tag)
    low = c.copy(); low.z = lo.z + size.z * 0.27
    look(low, max(size) * 0.42, "pv_%s_band.png" % tag)
print("DONE", out)
