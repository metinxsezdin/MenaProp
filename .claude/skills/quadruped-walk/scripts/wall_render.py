# Render a "walk on the surface" clip turned onto a vertical trunk: forward -> up. usage: blender -b clip.blend --python wall_render.py -- out_dir first last
import bpy, sys, math
from mathutils import Vector
a = sys.argv[sys.argv.index("--") + 1:]; out, f0, f1 = a[0], int(a[1]), int(a[2])
s = bpy.context.scene; rig = bpy.data.objects["LionRig"]; L = bpy.data.objects["Lion"]
for o in list(bpy.data.objects):
    if o not in (L, rig): bpy.data.objects.remove(o)
rig.rotation_mode = "XYZ"; rig.rotation_euler = (0, -math.pi / 2, 0)          # forward (+X) -> up (+Z); body up (+Z) -> -X; surface at x = 0
bpy.ops.mesh.primitive_cylinder_add(radius=0.3, depth=8, location=(0.3, 0, 1.0)); tr = bpy.context.active_object
k = bpy.data.materials.new("clay"); k.diffuse_color = (.62, .62, .62, 1); L.data.materials.clear(); L.data.materials.append(k)
t = bpy.data.materials.new("bark"); t.diffuse_color = (.45, .4, .35, 1); tr.data.materials.append(t)
s.render.engine = "BLENDER_WORKBENCH"; sh = s.display.shading; sh.light = "STUDIO"; sh.color_type = "MATERIAL"; sh.background_type = "VIEWPORT"; sh.background_color = (.86, .86, .86)
s.render.resolution_x, s.render.resolution_y = 704, 1024; s.render.image_settings.file_format = "PNG"
c = bpy.data.objects.new("c", bpy.data.cameras.new("c")); s.collection.objects.link(c); s.camera = c; c.data.type = "ORTHO"; c.data.ortho_scale = 3.2
view = a[3] if len(a) > 3 else "side"
if view == "back": c.location = (-6, 0, 0.9); c.rotation_euler = (math.pi / 2, 0, -math.pi / 2)      # behind the monkey, the trunk beyond it
elif view == "q": c.location = (-4.2, -4.2, 1.2); c.rotation_euler = (math.radians(85), 0, -math.pi / 4)
else: c.location = (-0.6, -6, 0.9); c.rotation_euler = (math.pi / 2, 0, 0)
for f in range(f0, f1 + 1):
    s.frame_set(f); s.render.filepath = "%s/%04d.png" % (out, f); bpy.ops.render.render(write_still=True)
