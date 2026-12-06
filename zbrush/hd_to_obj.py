"""The object's HD model as one OBJ for ZBrush (2026-12-06).
    blender -b --factory-startup --python hd_to_obj.py -- <high.glb|fbx|obj> <out.obj> [--uv]
All meshes joined into one, transforms applied, no materials or normals (ZBrush rebuilds them). --uv keeps the UVs
(the low for "Open in ZBrush": its maps stay usable). Blender's OBJ export
and import use the same axes, so the ZRemesher result comes back to Blender in the HD's place (checked: same bounding
box). Prints "OBJ <faces>" when done."""
import sys

import bpy

src, dst = sys.argv[sys.argv.index('--') + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
low = src.lower()
if low.endswith('.fbx'):
    bpy.ops.import_scene.fbx(filepath=src)
elif low.endswith('.obj'):
    bpy.ops.wm.obj_import(filepath=src)
else:
    bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
if not meshes:
    raise SystemExit('OBJFAIL no mesh in %s' % src)
for o in bpy.context.scene.objects:
    o.select_set(o.type == 'MESH')
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1:
    bpy.ops.object.join()
obj = bpy.context.view_layer.objects.active
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
bpy.ops.wm.obj_export(filepath=dst, export_selected_objects=True, export_materials=False, export_uv='--uv' in sys.argv,
                      export_normals=False, apply_modifiers=True)
print('OBJ %d' % len(obj.data.polygons), flush=True)
