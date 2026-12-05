# Synthetic high + low pair to test run_prop.py without Tripo credits (2026-12-05).
#   blender -b --factory-startup --python tests/make_test_pair.py -- <out_dir>
# high: bumpy, ribbed squashed sphere (~80k faces, glb, no texture) like a Tripo HD model
# low:  the same base shape at ~1300 faces with UVs + a base colour texture (glb and fbx), deliberately moved,
#       scaled and slightly rotated, the way two separate Tripo generations do not line up
import math, os, sys
import bpy
import numpy as np

out = sys.argv[sys.argv.index("--") + 1:][0]
os.makedirs(out, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)


def base(subdiv, name):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=subdiv, radius=1.0)
    o = bpy.context.active_object
    o.name = name
    o.scale = (1.0, 1.0, 0.7)
    bpy.ops.object.transform_apply(scale=True)
    return o


def only(o):
    for x in bpy.data.objects:
        x.select_set(x is o)
    bpy.context.view_layer.objects.active = o


# high
hi = base(6, "high")
tex = bpy.data.textures.new("bumps", "VORONOI"); tex.noise_scale = 0.18
d = hi.modifiers.new("d", "DISPLACE"); d.texture = tex; d.strength = 0.05; d.mid_level = 0.5
rib = bpy.data.textures.new("ribs", "WOOD"); rib.wood_type = "RINGS"; rib.noise_scale = 0.35
d2 = hi.modifiers.new("d2", "DISPLACE"); d2.texture = rib; d2.strength = 0.03
only(hi)
bpy.ops.object.modifier_apply(modifier="d"); bpy.ops.object.modifier_apply(modifier="d2")
bpy.ops.export_scene.gltf(filepath=os.path.join(out, "test_high.glb"), use_selection=True, export_materials="NONE")
# textured high, like a Tripo HD made with texture=true (for the low-from-high colour bake)
bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(island_margin=0.01); bpy.ops.object.mode_set(mode="OBJECT")
hn = 1024
yy, xx = np.mgrid[0:hn, 0:hn] / hn
stripes = ((np.floor(xx * 16) + np.floor(yy * 16)) % 2).astype(np.float32)
himg = bpy.data.images.new("high_basecolor", hn, hn)
himg.pixels.foreach_set(np.dstack([0.25 + 0.6 * stripes, 0.35 + 0.3 * stripes, 0.8 - 0.5 * stripes,
                                   np.ones_like(stripes)]).astype(np.float32).ravel())
himg.filepath_raw = os.path.join(out, "test_high_basecolor_src.png"); himg.file_format = "PNG"; himg.save()
hmat = bpy.data.materials.new("high_mat"); hmat.use_nodes = True
ht = hmat.node_tree.nodes.new("ShaderNodeTexImage"); ht.image = himg
hmat.node_tree.links.new(ht.outputs["Color"], hmat.node_tree.nodes["Principled BSDF"].inputs["Base Color"])
hi.data.materials.append(hmat)
bpy.ops.export_scene.gltf(filepath=os.path.join(out, "test_high_textured.glb"), use_selection=True)

# low
lo = base(3, "low")
only(lo)
bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(island_margin=0.02); bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.shade_smooth()
n = 1024
y, x = np.mgrid[0:n, 0:n] / n
img = bpy.data.images.new("low_basecolor", n, n)
r = 0.55 + 0.25 * np.sin(x * 40) * np.sin(y * 40)
px = np.dstack([r * 0.9, r * 0.88, r * 0.8, np.ones_like(r)]).astype(np.float32)
img.pixels.foreach_set(px.ravel())
img.filepath_raw = os.path.join(out, "test_low_basecolor_src.png"); img.file_format = "PNG"; img.save()
mat = bpy.data.materials.new("low_mat"); mat.use_nodes = True
t = mat.node_tree.nodes.new("ShaderNodeTexImage"); t.image = img
mat.node_tree.links.new(t.outputs["Color"], mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"])
lo.data.materials.append(mat)
lo.location = (0.4, -0.2, 0.15)
lo.rotation_euler = (math.radians(3), math.radians(-2), math.radians(4))
lo.scale = (1.6, 1.6, 1.6)
bpy.ops.export_scene.gltf(filepath=os.path.join(out, "test_low.glb"), use_selection=True)
bpy.ops.export_scene.fbx(filepath=os.path.join(out, "test_low.fbx"), use_selection=True, path_mode="COPY",
                         embed_textures=True, object_types={"MESH"})
print("TEST PAIR", out, "high faces", len(hi.data.polygons), "low faces", len(lo.data.polygons))
