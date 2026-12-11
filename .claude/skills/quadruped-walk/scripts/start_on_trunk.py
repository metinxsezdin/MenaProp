# start picture for a generated dismount: our monkey in the climb clip's grip pose on the left side of a trunk, ~1.3 m up,
# grey clay on light grey, wide fixed orthographic side view with the floor. blender -b climb.blend --python start_on_trunk.py -- out.png [frame] [height]
import bpy, sys, math
from mathutils import Vector
a = sys.argv[sys.argv.index("--") + 1:]; out = a[0]; fr = int(a[1]) if len(a) > 1 else 1; H = float(a[2]) if len(a) > 2 else 1.3
s = bpy.context.scene; L = bpy.data.objects["Lion"]; rig = bpy.data.objects["LionRig"]
for o in list(bpy.data.objects):
    if o not in (L, rig): bpy.data.objects.remove(o)
s.frame_set(fr)
R, CX = 0.31, 0.45                                                  # trunk radius and centre; the bark the monkey holds at CX - R
rig.rotation_mode = "XYZ"; rig.rotation_euler = (0.0, math.radians(-90.0), 0.0); rig.location = (CX - R, 0.0, H)   # clip forward -> up, back -> -X
clay = bpy.data.materials.new("clay"); clay.diffuse_color = (.62, .62, .62, 1); L.data.materials.clear(); L.data.materials.append(clay)
bark = bpy.data.materials.new("bark"); bark.diffuse_color = (.55, .55, .55, 1)
floor_m = bpy.data.materials.new("floor"); floor_m.diffuse_color = (.45, .45, .45, 1)
bpy.ops.mesh.primitive_cylinder_add(radius=R, depth=8.0, location=(CX, 0.0, 4.0), vertices=64); bpy.context.object.data.materials.append(bark)
BR = float(a[3]) if len(a) > 3 else 0.0                              # a level branch out of the trunk's left side, this high (0 = none)
if BR > 0:
    bpy.ops.mesh.primitive_cylinder_add(radius=0.17, depth=3.2, location=(CX - R - 1.6 + 0.1, 0.0, BR), rotation=(0.0, math.radians(90.0), 0.0), vertices=48); bpy.context.object.data.materials.append(bark)
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, -0.25)); fl = bpy.context.object; fl.scale = (40, 4, 0.5); fl.data.materials.append(floor_m)   # a slab: seen from the side it is a strip
s.render.engine = "BLENDER_WORKBENCH"; sh = s.display.shading; sh.light = "STUDIO"; sh.color_type = "MATERIAL"
sh.show_cavity = True; sh.cavity_type = "BOTH"; sh.background_type = "VIEWPORT"; sh.background_color = (.86, .86, .86)
s.render.resolution_x, s.render.resolution_y = 1280, 704; s.render.image_settings.file_format = "PNG"
scale = 9.0                                                         # metres across: the monkey ~ a quarter of the width
c_sensor = 'HORIZONTAL'
c = bpy.data.objects.new("c", bpy.data.cameras.new("c")); s.collection.objects.link(c); s.camera = c
c.data.type = "ORTHO"; c.data.ortho_scale = scale; c.data.sensor_fit = c_sensor
c.location = Vector((CX - 2.6, -40.0, 0.5 * scale * 704 / 1280 - 0.45)); c.rotation_euler = Vector((0, 1, 0)).to_track_quat("-Z", "Y").to_euler()
s.render.filepath = out; bpy.ops.render.render(write_still=True); print("START", out)
