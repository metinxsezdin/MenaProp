"""The animal from the exact side, grey clay on light grey, for a generated reference clip (no credits).

  blender --background --factory-startup rig_or_clip.blend --python side_render.py -- out.png
  blender --background --factory-startup clip.blend --python side_render.py -- out_dir --frames 1 90

One picture: the rest pose, a start picture for h3_local.py (a single view is four times the pixels of a four-view
panel and is what the keys are read from anyway). With --frames: the clip's frames as PNG, to turn into a motion
reference for h3_local.py --ref-video (ffmpeg to 24 fps; keep it short, 39 frames = 1.6 s, two or three cycles).
1280x704, orthographic, animal facing right, ground low in the frame. Mesh `Lion`, armature `LionRig`, facing +X."""
import bpy, sys
from mathutils import Vector

a = sys.argv[sys.argv.index("--") + 1:]; out = a[0]
s = bpy.context.scene; L = bpy.data.objects["Lion"]; rig = bpy.data.objects.get("LionRig")
for o in list(bpy.data.objects):
    if o not in (L, rig): bpy.data.objects.remove(o)
anim = "--frames" in a
if rig and not anim:
    if rig.animation_data: rig.animation_data.action = None
    for p in rig.pose.bones: p.location = (0, 0, 0); p.rotation_quaternion = (1, 0, 0, 0); p.rotation_euler = (0, 0, 0)
k = bpy.data.materials.new("clay"); k.diffuse_color = (.62, .62, .62, 1); L.data.materials.clear(); L.data.materials.append(k)
s.render.engine = "BLENDER_WORKBENCH"; sh = s.display.shading; sh.light = "STUDIO"; sh.color_type = "MATERIAL"
sh.show_cavity = True; sh.cavity_type = "BOTH"; sh.background_type = "VIEWPORT"; sh.background_color = (.86, .86, .86)
s.render.resolution_x, s.render.resolution_y = 1280, 704; s.render.image_settings.file_format = "PNG"
bpy.context.view_layer.update()
pts = [L.matrix_world @ Vector(c) for c in L.bound_box]
lo = Vector([min(p[i] for p in pts) for i in range(3)]); hi = Vector([max(p[i] for p in pts) for i in range(3)])
scale = 2.2 * max(hi.x - lo.x, hi.z - lo.z)                   # the fox (2.0 m nose to tail) got 4.4 m of width
c = bpy.data.objects.new("c", bpy.data.cameras.new("c")); s.collection.objects.link(c); s.camera = c
c.data.type = "ORTHO"; c.data.ortho_scale = scale
c.location = Vector((0.5 * (lo.x + hi.x), -20 * scale, lo.z + 0.42 * scale * 704 / 1280))   # ground about a tenth above the bottom
c.rotation_euler = Vector((0, 1, 0)).to_track_quat("-Z", "Y").to_euler()
if anim:
    i = a.index("--frames"); s.frame_start, s.frame_end = int(a[i + 1]), int(a[i + 2])
    s.render.filepath = out.rstrip("/\\") + "/"; bpy.ops.render.render(animation=True)
    print("SIDE", s.frame_end - s.frame_start + 1, "frames at", s.render.fps, "fps ->", out)
else:
    s.render.filepath = out; bpy.ops.render.render(write_still=True); print("SIDE", out)
