# A separate part (app/parts.py) given as FBX / OBJ -> GLB with its material (2026-12-06).
#   blender -b --factory-startup --python part_to_glb.py -- <part.fbx|obj> <out.glb> <kind>
# Imported into an empty scene the same way the low is, so it keeps its place next to the object. FBX / OBJ do not carry
# glass well: kind "glass" gives every material of the part a clear glass (Transmission 1, Roughness 0.05, IOR 1.45,
# keeping its base colour), which glTF stores as KHR_materials_transmission. Other kinds keep their materials.
import os
import sys
import bpy

src, out, kind = sys.argv[sys.argv.index("--") + 1:][:3]
bpy.ops.wm.read_factory_settings(use_empty=True)
ext = os.path.splitext(src)[1].lower()
if ext == ".fbx":
    try:
        bpy.ops.wm.fbx_import(filepath=src)
    except Exception:  # noqa: BLE001
        bpy.ops.import_scene.fbx(filepath=src)
elif ext == ".obj":
    bpy.ops.wm.obj_import(filepath=src)
else:
    raise SystemExit("PART ERROR only .fbx or .obj")
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if not meshes:
    raise SystemExit("PART ERROR no mesh in the file")
for o in meshes:
    if not o.data.materials:
        o.data.materials.append(bpy.data.materials.new("part"))
    if kind == "glass":
        for m in o.data.materials:
            if not m:
                continue
            m.use_nodes = True
            b = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if not b:
                continue
            col = b.inputs["Base Color"].default_value
            if col[0] + col[1] + col[2] < 1.5:               # a dark colour is a wrong guess from FBX: clear glass
                b.inputs["Base Color"].default_value = (0.9, 0.95, 1.0, 1.0)
            b.inputs["Transmission Weight"].default_value = 1.0
            b.inputs["Roughness"].default_value = 0.05
            b.inputs["IOR"].default_value = 1.45
            b.inputs["Alpha"].default_value = 1.0
for o in bpy.context.scene.objects:
    o.select_set(o in meshes)
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", use_selection=True)
print("PART GLB", out, os.path.getsize(out))
