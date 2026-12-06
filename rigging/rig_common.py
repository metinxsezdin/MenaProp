# Shared by rig_inspect.py and rig_build.py (2026-12-06): loading the model as one mesh, its connected parts
# ("islands", numbered the same way in both scripts), a camera, simple renders.
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

PALETTE = [("red", (0.85, 0.12, 0.10)), ("green", (0.15, 0.65, 0.20)), ("blue", (0.15, 0.30, 0.85)),
           ("yellow", (0.95, 0.85, 0.10)), ("orange", (0.95, 0.50, 0.08)), ("purple", (0.55, 0.20, 0.75)),
           ("cyan", (0.10, 0.75, 0.80)), ("magenta", (0.90, 0.15, 0.65)), ("lime", (0.60, 0.90, 0.15)),
           ("brown", (0.45, 0.28, 0.12)), ("pink", (0.98, 0.60, 0.70)), ("teal", (0.05, 0.45, 0.45)),
           ("navy", (0.08, 0.10, 0.40)), ("olive", (0.45, 0.45, 0.10)), ("white", (0.95, 0.95, 0.95)),
           ("black", (0.05, 0.05, 0.05))]
GREY = (0.55, 0.55, 0.55)
VIEWS = {"front": (0, -1, 0), "back": (0, 1, 0), "right": (1, 0, 0), "left": (-1, 0, 0), "top": (0, 0, 1),
         "persp": (0.7, -1, 0.55)}


def load(path):
    """Import a .fbx / .glb and return ONE mesh object with its transforms applied (Blender space: Z up, metres)."""
    before = set(bpy.data.objects)
    if path.lower().endswith(".fbx"):
        try:
            bpy.ops.wm.fbx_import(filepath=path)
        except Exception:  # noqa: BLE001  older Blender
            bpy.ops.import_scene.fbx(filepath=path)
    else:
        bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH"]
    if not meshes:
        raise SystemExit("RIG ERROR no mesh in %s" % path)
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


def bounds(obj, indices=None):
    vs = obj.data.vertices
    pts = [vs[i].co for i in indices] if indices is not None else [v.co for v in vs]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    return lo, hi


def islands(obj):
    """Connected parts of the mesh: [{'id', 'verts': [vertex indices], 'faces': [polygon indices], 'tris'}], the
    biggest first (by triangles, then by position, so the numbering is the same every time)."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    seen, out = set(), []
    for v in bm.verts:
        if v.index in seen:
            continue
        stack, vs = [v], []
        seen.add(v.index)
        while stack:
            x = stack.pop()
            vs.append(x.index)
            for e in x.link_edges:
                o = e.other_vert(x)
                if o.index not in seen:
                    seen.add(o.index)
                    stack.append(o)
        out.append(vs)
    owner = {}
    for n, vs in enumerate(out):
        for i in vs:
            owner[i] = n
    faces = [[] for _ in out]
    tris = [0] * len(out)
    for f in bm.faces:
        n = owner[f.verts[0].index]
        faces[n].append(f.index)
        tris[n] += len(f.verts) - 2
    bm.free()
    parts = []
    for n, vs in enumerate(out):
        lo, hi = bounds(obj, vs)
        parts.append({"verts": vs, "faces": faces[n], "tris": tris[n], "min": lo, "max": hi, "centre": (lo + hi) / 2})
    parts.sort(key=lambda p: (-p["tris"], round(p["centre"].z, 5), round(p["centre"].x, 5), round(p["centre"].y, 5)))
    for n, p in enumerate(parts):
        p["id"] = n
    return parts


def scene_setup(res=900):
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.render.resolution_x = sc.render.resolution_y = res
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.quality = 88
    sh = sc.display.shading
    sh.light = "STUDIO"
    sh.color_type = "MATERIAL"
    sh.show_cavity = True
    sh.cavity_type = "BOTH"
    sh.background_type = "VIEWPORT"
    sh.background_color = (0.93, 0.93, 0.92)
    cam = bpy.data.objects.new("rig_cam", bpy.data.cameras.new("rig_cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "ORTHO"
    return sc, cam


def aim(cam, lo, hi, view, margin=1.25):
    centre, size = (lo + hi) / 2, hi - lo
    diag = size.length or 1.0
    d = Vector(VIEWS[view] if isinstance(view, str) else view).normalized()
    cam.location = centre + d * diag * 3
    up = "Y" if abs(d.z) < 0.99 else "Y"
    cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", up).to_euler()
    cam.data.ortho_scale = diag * margin
    cam.data.clip_end = diag * 10
    return diag


def flat_material(name, rgb):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.diffuse_color = (rgb[0], rgb[1], rgb[2], 1.0)
    return m


def r3(v):
    return [round(float(x), 4) for x in v]


def deg(v):
    return [math.radians(float(x)) for x in v]
