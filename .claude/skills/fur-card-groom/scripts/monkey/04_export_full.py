# usage: blender -b --factory-startup -P 04_export_full.py -- <blend> <fbx>   (body + fur LODs; does not save the blend)
import bpy,sys
b,p=sys.argv[sys.argv.index("--")+1:]; bpy.ops.wm.open_mainfile(filepath=b); bpy.ops.object.select_all(action="DESELECT")
for n in ("Monkey_Body","Monkey_Fur_LOD0","Monkey_Fur_LOD1","Monkey_Fur_LOD2"): o=bpy.data.objects[n]; o.hide_set(False); o.select_set(True)
src={o.name:len(o.data.polygons) for o in bpy.context.selected_objects}
bpy.ops.export_scene.fbx(filepath=p,use_selection=True,object_types={"MESH"},mesh_smooth_type="OFF",colors_type="SRGB",axis_forward="-Z",axis_up="Y",bake_anim=False,use_tspace=False,apply_scale_options="FBX_SCALE_ALL")
bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.fbx(filepath=p)
got={o.name:len(o.data.polygons) for o in bpy.data.objects if o.type=="MESH"}; print("FULL",got,"match",got==src,"custom normals",all(o.data.has_custom_normals for o in bpy.data.objects if o.type=="MESH"))
