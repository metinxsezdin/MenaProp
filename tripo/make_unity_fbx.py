# Unity-ready FBX of the finished low-poly for publishing to Prism (2026-12-05).
#   blender -b --factory-startup --python make_unity_fbx.py -- <low.fbx> <out.fbx> <name> <albedo.png> <metallic_smoothness.png> <normal.png> [--lods]
# One mesh named <name>, one material <name>_mat that references the maps by file name only (not embedded).
# --lods (or environment MENAPROP_LODS=1, for callers that cannot pass a flag): the FBX carries <name>_LOD0, _LOD1
# (50%), _LOD2 (25%) with the same UVs and the same material (Unity builds a LODGroup from the suffixes) and a convex
# collision mesh <name>_collider (several: _collider_01, ...) without a material. See make_lods.py. Default: one mesh.
# The maps are published next to the FBX in the Prism version folder; the Prism Unity package (com.prism.unity 0.3.0+)
# copies them to Assets/Prism/<asset>/<product>/Textures/ and binds them to the URP Lit material by name
# (_AlbedoTransparency, _MetallicSmoothness, _Normal).
import os, sys
import bpy

args = sys.argv[sys.argv.index("--") + 1:]
src, out, name, albedo, ms, normal = args[:6]
with_lods = "--lods" in args or os.environ.get("MENAPROP_LODS") == "1"
bpy.ops.wm.read_factory_settings(use_empty=True)
try:
    bpy.ops.wm.fbx_import(filepath=src)
except Exception:  # noqa: BLE001
    bpy.ops.import_scene.fbx(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if not meshes:
    raise SystemExit("ERROR no mesh in %s" % src)
for o in meshes:
    o.name = name if len(meshes) == 1 else "%s_%d" % (name, meshes.index(o))

mat = bpy.data.materials.new(name + "_mat")
mat.use_nodes = True
nt = mat.node_tree
bsdf = nt.nodes["Principled BSDF"]


def tex(path, colour):
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = bpy.data.images.load(path)
    if not colour:
        n.image.colorspace_settings.name = "Non-Color"
    return n


ta, tms, tn = tex(albedo, True), tex(ms, False), tex(normal, False)
nt.links.new(ta.outputs["Color"], bsdf.inputs["Base Color"])
sep = nt.nodes.new("ShaderNodeSeparateColor")                 # Unity MetallicSmoothness: R = metallic, A = smoothness
nt.links.new(tms.outputs["Color"], sep.inputs["Color"])
nt.links.new(sep.outputs["Red"], bsdf.inputs["Metallic"])
inv = nt.nodes.new("ShaderNodeMath")
inv.operation = "SUBTRACT"
inv.inputs[0].default_value = 1.0
nt.links.new(tms.outputs["Alpha"], inv.inputs[1])
nt.links.new(inv.outputs["Value"], bsdf.inputs["Roughness"])
nm = nt.nodes.new("ShaderNodeNormalMap")
nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
for o in meshes:
    o.data.materials.clear()
    o.data.materials.append(mat)
    o.select_set(True)

if with_lods:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import make_lods  # noqa: E402
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:                                         # LODs are made of one mesh
        bpy.ops.object.join()
    lods, colliders, report = make_lods.build(meshes[0], name)
    for o in bpy.data.objects:
        o.select_set(o in lods or o in colliders)
    print("LODS", [(e["name"], e["tris"]) for e in report["lods"]], "collider hulls", report["collider"]["hulls"])

bpy.ops.export_scene.fbx(filepath=out, use_selection=True, object_types={"MESH"}, path_mode="STRIP",
                         mesh_smooth_type="FACE", add_leaf_bones=False, bake_space_transform=False)
print("FBX", out, os.path.getsize(out))
print("DONE")
