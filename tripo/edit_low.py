# Manual fix loop, Blender side (2026-12-05): the user edits the finished low in Blender and the app takes it back.
#   blender -b --factory-startup --python edit_low.py -- make <low.fbx> <albedo.png|-> <out.blend>
#   blender -b --factory-startup <edit.blend> --python edit_low.py -- export <out.fbx>
# make:   the finished low (<run>/<name>_low.fbx) with its albedo as a packed texture, saved as the .blend the user opens.
#         Refuses to write over an existing file: the app makes it once and never overwrites the user's edit.
# export: every visible mesh of the saved .blend (modifiers applied) -> one FBX, written like prepare_pair.py writes the
#         low, so it lands in the same space as the high. Refused when there is no mesh, no face, or a mesh without UVs
#         (the bake and the maps need the UVs). Errors are printed as "EDIT ERROR <text>" and end with exit code 1.
import os
import sys

import bpy

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def say(*a):
    print("EDIT", *a, flush=True)


def fail(msg):
    print("EDIT ERROR " + msg, flush=True)
    sys.exit(1)


def import_fbx(path):
    try:
        bpy.ops.wm.fbx_import(filepath=path)       # Blender 4.5+ built-in importer
    except Exception:                               # noqa: BLE001
        bpy.ops.import_scene.fbx(filepath=path)


def make(low, albedo, out):
    if os.path.exists(out):
        fail("the edit file exists already; it is never overwritten: %s" % out)
    if not os.path.isfile(low):
        fail("the low model is missing: %s" % low)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import_fbx(low)
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    if not meshes:
        fail("no mesh in %s" % low)
    for o in [o for o in bpy.data.objects if o.type != "MESH"]:
        bpy.data.objects.remove(o, do_unlink=True)
    mat = bpy.data.materials.new("albedo")
    if mat.node_tree is None:                        # older Blender: nodes are off on a new material
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.6
    if albedo != "-" and os.path.isfile(albedo):
        img = bpy.data.images.load(albedo)
        img.pack()                                  # the run folder's maps move on the next run: keep it inside
        tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = img
        tex.location = (-400, 300)
        mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    for o in meshes:
        o.data.materials.clear()
        o.data.materials.append(mat)
        for p in o.data.polygons:
            p.material_index = 0
    # open with the texture visible (solid view, texture colour); the file's own UI is used when Blender opens it
    for scr in bpy.data.screens:
        if scr.name.startswith("Shading"):          # keeps its material preview
            continue
        for area in scr.areas:
            for sp in area.spaces:
                if sp.type == "VIEW_3D":
                    sp.shading.type = "SOLID"
                    sp.shading.color_type = "TEXTURE"
                    sp.clip_end = max(sp.clip_end, 1000.0)
    bpy.context.view_layer.objects.active = meshes[0]
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=out)
    say("made", out, "meshes", len(meshes), "faces", sum(len(o.data.polygons) for o in meshes))


def export(out):
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH" and o.visible_get()]
    if not meshes:
        fail("there is no visible mesh in the Blender file")
    dg = bpy.context.evaluated_depsgraph_get()
    faces = 0
    for o in meshes:
        if not o.data.uv_layers:
            fail("%s has no UVs: unwrap it in Blender (UV > Smart UV Project), save, then try again" % o.name)
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        n, uv = len(me.polygons), len(me.uv_layers)
        ev.to_mesh_clear()
        if n and not uv:
            fail("%s loses its UVs through a modifier" % o.name)
        faces += n
    if not faces:
        fail("the mesh is empty (no faces)")
    # one UV map per mesh, the one Blender renders with, under one name: prepare_pair joins the meshes by UV map name
    # (the file is not saved, so the user's .blend keeps all its UV maps)
    for me in {o.data for o in meshes}:
        keep = next((u for u in me.uv_layers if u.active_render), me.uv_layers[0]).name
        for u in [u for u in me.uv_layers if u.name != keep]:
            me.uv_layers.remove(u)
        me.uv_layers[0].name = "UVMap"
    for o in bpy.data.objects:
        o.select_set(o in meshes)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.export_scene.fbx(filepath=out, use_selection=True, object_types={"MESH"}, path_mode="STRIP",
                             mesh_smooth_type="FACE", add_leaf_bones=False, bake_space_transform=False,
                             use_mesh_modifiers=True)
    say("exported", out, "meshes", len(meshes), "faces", faces)


if args[:1] == ["make"] and len(args) == 4:
    make(args[1], args[2], args[3])
elif args[:1] == ["export"] and len(args) == 2:
    export(args[1])
else:
    fail("usage: make <low.fbx> <albedo.png|-> <out.blend>  |  export <out.fbx>")
