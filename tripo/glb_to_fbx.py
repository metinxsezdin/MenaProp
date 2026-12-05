# Tripo glb (meshopt) -> fbx for Substance Painter, uniform scale kept. blender -b --factory-startup --python glb_to_fbx.py -- in.glb out.fbx
import os, sys, bpy
src, dst = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
for o in bpy.context.scene.objects:
    if o.type == "MESH":
        o.name = os.path.splitext(os.path.basename(dst))[0]
bpy.ops.export_scene.fbx(filepath=dst, use_selection=False, object_types={"MESH"}, path_mode="STRIP",
                         mesh_smooth_type="FACE", add_leaf_bones=False, bake_space_transform=False)
print("FBX", dst)
