# Textured preview GLB of the finished low-poly for the app's 3D view (2026-12-05).
#   blender -b --factory-startup --python make_preview_glb.py -- <low.fbx> <out.glb> <albedo.png> <metal_rough.png> <normal.png>
# metal_rough.png is glTF style: G = roughness, B = metallic. Normal is OpenGL (glTF convention too).
# Images are embedded, so the GLB is the only file the viewer needs.
import os, sys
import bpy

src, out, albedo, mr, normal = sys.argv[sys.argv.index("--") + 1:][:5]
bpy.ops.wm.read_factory_settings(use_empty=True)
try:
    bpy.ops.wm.fbx_import(filepath=src)
except Exception:  # noqa: BLE001
    bpy.ops.import_scene.fbx(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
mat = bpy.data.materials.new("prop")
mat.use_nodes = True
nt = mat.node_tree
bsdf = nt.nodes["Principled BSDF"]


def tex(path, colour):
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = bpy.data.images.load(path)
    if not colour:
        n.image.colorspace_settings.name = "Non-Color"
    return n


ta, tmr, tn = tex(albedo, True), tex(mr, False), tex(normal, False)
nt.links.new(ta.outputs["Color"], bsdf.inputs["Base Color"])
sep = nt.nodes.new("ShaderNodeSeparateColor")
nt.links.new(tmr.outputs["Color"], sep.inputs["Color"])
nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
nm = nt.nodes.new("ShaderNodeNormalMap")
nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
for o in meshes:
    o.data.materials.clear()
    o.data.materials.append(mat)
    o.select_set(True)
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", use_selection=True, export_image_format="AUTO",
                          export_tangents=True, export_yup=True)
print("GLB", out, os.path.getsize(out))
