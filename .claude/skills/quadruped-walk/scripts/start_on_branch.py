# start picture for a generated turn-round on a branch: our monkey standing on all fours on a level branch, grey clay on light
# grey, fixed orthographic side view. blender -b rest.blend --python start_on_branch.py -- out.png
import bpy, sys, math
from mathutils import Vector
a = sys.argv[sys.argv.index("--") + 1:]; out = a[0]
s = bpy.context.scene; L = bpy.data.objects["Lion"]; rig = bpy.data.objects["LionRig"]
for o in list(bpy.data.objects):
    if o not in (L, rig): bpy.data.objects.remove(o)
if rig.animation_data: rig.animation_data.action = None
for p in rig.pose.bones: p.location = (0, 0, 0); p.rotation_quaternion = (1, 0, 0, 0); p.rotation_euler = (0, 0, 0)
bpy.context.view_layer.update()
pts = [L.matrix_world @ Vector(c) for c in L.bound_box]; lo = Vector([min(p[i] for p in pts) for i in range(3)]); hi = Vector([max(p[i] for p in pts) for i in range(3)])
cx = 0.5 * (lo.x + hi.x); R = 0.17
clay = bpy.data.materials.new("clay"); clay.diffuse_color = (.62, .62, .62, 1); L.data.materials.clear(); L.data.materials.append(clay)
bark = bpy.data.materials.new("bark"); bark.diffuse_color = (.5, .5, .5, 1)
bpy.ops.mesh.primitive_cylinder_add(radius=R, depth=7.0, location=(cx, 0.0, lo.z - R), rotation=(0.0, math.radians(90.0), 0.0), vertices=48); bpy.context.object.data.materials.append(bark)
s.render.engine = "BLENDER_WORKBENCH"; sh = s.display.shading; sh.light = "STUDIO"; sh.color_type = "MATERIAL"
sh.show_cavity = True; sh.cavity_type = "BOTH"; sh.background_type = "VIEWPORT"; sh.background_color = (.86, .86, .86)
s.render.resolution_x, s.render.resolution_y = 1280, 704; s.render.image_settings.file_format = "PNG"
scale = 5.5
c = bpy.data.objects.new("c", bpy.data.cameras.new("c")); s.collection.objects.link(c); s.camera = c
c.data.type = "ORTHO"; c.data.ortho_scale = scale; c.data.sensor_fit = "HORIZONTAL"
c.location = Vector((cx, -40.0, lo.z + 0.55)); c.rotation_euler = Vector((0, 1, 0)).to_track_quat("-Z", "Y").to_euler()
s.render.filepath = out; bpy.ops.render.render(write_still=True)
print("START", out, "cx %.3f ground %.3f camz %.3f scale %.2f length %.2f height %.2f" % (cx, lo.z, lo.z + 0.55, scale, hi.x - lo.x, hi.z - lo.z))
