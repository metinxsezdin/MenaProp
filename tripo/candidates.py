# Low-poly candidates for the pick step in the MenaProp app (2026-12-06).
#   blender -b --factory-startup --python candidates.py -- <high.glb|fbx> <out_dir> <faces,faces,...> [first number]
#   blender -b --factory-startup --python candidates.py -- FILES <out_dir> <first number> <model> [<model> ...]
#   blender -b --factory-startup --python candidates.py -- CLAY <out.jpg> <model>
# The idea is nc's (naci_development: several models at different face counts, picked from pictures before anything
# else runs). First form: the candidates are made from the object's own HD with the same geometry code the pipeline
# uses (lowpoly_geo.decimate_low + fix_slivers), so a picked candidate is what the pipeline will build; they cost
# nothing. FILES: models that already exist (made by Tripo, or downloaded from the Tripo website) are only drawn.
# CLAY: one picture of a model without its wireframe (the untextured HD the user approves before the texture).
# Writes <out_dir>/c<n>.jpg per candidate: the model in clay with its wireframe, both broad sides next to each other.
# Prints one line per candidate: CAND <n> <faces asked, 0 for a file> <triangles>
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"
sc.render.resolution_x = sc.render.resolution_y = 720
sc.render.image_settings.file_format = "JPEG"
sc.render.image_settings.quality = 88
sh = sc.display.shading
sh.light = "STUDIO"
sh.color_type = "MATERIAL"
sh.show_cavity = True
sh.cavity_type = "BOTH"
sh.background_type = "VIEWPORT"
sh.background_color = (0.93, 0.93, 0.92)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.type = "ORTHO"
clay = bpy.data.materials.new("clay")
clay.diffuse_color = (0.78, 0.77, 0.75, 1)
wire = bpy.data.materials.new("wire")
wire.diffuse_color = (0.10, 0.10, 0.10, 1)


def load(src):
    """One joined mesh object with its transforms applied."""
    before = set(bpy.data.objects)
    if src.lower().endswith(".fbx"):
        try:
            bpy.ops.wm.fbx_import(filepath=src)
        except Exception:  # noqa: BLE001  older Blender
            bpy.ops.import_scene.fbx(filepath=src)
    elif src.lower().endswith(".obj"):                 # a ZBrush ZRemesher candidate (zbrush/)
        bpy.ops.wm.obj_import(filepath=src)
    else:
        bpy.ops.import_scene.gltf(filepath=src)
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH"]
    if not meshes:
        for o in new:
            bpy.data.objects.remove(o, do_unlink=True)
        return None
    for o in bpy.data.objects:
        o.select_set(o in meshes)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    obj.parent = None
    obj.data.transform(obj.matrix_world)
    obj.matrix_world = Matrix.Identity(4)
    for o in [o for o in new if o is not obj and o.name in bpy.data.objects]:
        bpy.data.objects.remove(o, do_unlink=True)
    return obj


def frame(obj):
    """Point the camera at the object's broad side (its thinnest axis faces the camera), a little from the side and
    from above, with room for a second copy on the right (shot() puts the other side there: which side of a model is
    its front is not known). Returns (bounding-box diagonal, the offset of that copy, the camera's up axis, centre)."""
    co = [0.0] * (len(obj.data.vertices) * 3)        # the vertices themselves: bound_box is stale after data.transform
    obj.data.vertices.foreach_get("co", co)
    lo = Vector([min(co[i::3]) for i in range(3)])
    hi = Vector([max(co[i::3]) for i in range(3)])
    centre, size = (lo + hi) / 2, hi - lo
    diag = size.length or 1.0
    ax = min(range(3), key=lambda k: size[k])
    view = Vector((0.0, 0.0, 0.0))
    view[ax] = 1.0 if ax == 2 else -1.0
    view += Vector((0.35, 0.0, 0.3)) if ax == 1 else Vector((0.0, -0.35, 0.3)) if ax == 0 else Vector((0.3, -0.35, 0.0))
    cam.location = centre + view.normalized() * diag * 3
    cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()
    rot = cam.matrix_world.to_3x3()
    right, up = rot @ Vector((1.0, 0.0, 0.0)), rot @ Vector((0.0, 1.0, 0.0))
    step = max(size) * 1.25
    cam.location += right * (step / 2)
    cam.data.ortho_scale = step * 2
    cam.data.clip_end = diag * 10
    return diag, right * step, up, centre


def tris_of(obj):
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


def shot(obj, framed, path, wireframe=True, smooth=True):
    """One picture, 2:1: the object's broad side on the left, its other side on the right."""
    diag, offset, up, centre = framed
    obj.data.materials.clear()
    obj.data.materials.append(clay)
    obj.data.materials.append(wire)
    for p in obj.data.polygons:
        p.material_index = 0
        if smooth:
            p.use_smooth = True
    other = obj.copy()                             # same mesh, turned half a turn about the camera's up axis
    sc.collection.objects.link(other)
    other.matrix_world = (Matrix.Translation(centre + offset) @ Matrix.Rotation(3.141592653589793, 4, up)
                          @ Matrix.Translation(-centre) @ obj.matrix_world)
    for o in (obj, other) if wireframe else ():
        m = o.modifiers.new("wf", "WIREFRAME")
        m.thickness = diag * 0.0012
        m.use_replace = False
        m.use_even_offset = False              # even offset shoots long spikes out of sliver triangles
        m.material_offset = 1
    sc.render.resolution_x, sc.render.resolution_y = 1440, 720
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(other, do_unlink=True)


if argv[0] == "CLAY":
    obj = load(argv[2])
    if obj is None:
        raise SystemExit("CAND ERROR no mesh in the model")
    shot(obj, frame(obj), argv[1], wireframe=False, smooth=False)
    print("CLAY %d" % tris_of(obj), flush=True)
elif argv[0] == "FILES":
    out, first = argv[1], int(argv[2])
    os.makedirs(out, exist_ok=True)
    for i, src in enumerate(argv[3:]):
        n = first + i
        obj = load(src)
        if obj is None:
            print("CANDFAIL %d no mesh in the file" % n, flush=True)
            continue
        tris = tris_of(obj)
        shot(obj, frame(obj), os.path.join(out, "c%d.jpg" % n), smooth=False)
        print("CAND %d 0 %d" % (n, tris), flush=True)
        bpy.data.objects.remove(obj, do_unlink=True)
else:
    import lowpoly_geo as geo  # noqa: E402
    src, out = argv[0], argv[1]
    faces = [int(x) for x in argv[2].split(",") if x.strip()]
    first = int(argv[3]) if len(argv) > 3 else 1
    os.makedirs(out, exist_ok=True)
    high = load(src)
    if high is None:
        raise SystemExit("CAND ERROR no mesh in the HD model")
    framed = frame(high)
    diag = framed[0]
    high.hide_render = True
    for i, target in enumerate(faces):
        n = first + i
        low = high.copy()
        low.data = high.data.copy()
        low.name = low.data.name = "c%d" % n
        sc.collection.objects.link(low)
        low.hide_render = False
        low.data.materials.clear()
        bm = bmesh.new()
        bm.from_mesh(low.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=diag * 1e-5)
        bm.to_mesh(low.data)
        bm.free()
        geo.decimate_low(low, target, diag, thin=True, say=lambda *a: None)
        geo.fix_slivers(low, diag)
        tris = tris_of(low)
        shot(low, framed, os.path.join(out, "c%d.jpg" % n))
        print("CAND %d %d %d" % (n, target, tris), flush=True)
        bpy.data.objects.remove(low, do_unlink=True)
