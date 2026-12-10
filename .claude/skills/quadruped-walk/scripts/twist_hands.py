# turn each hand about the trunk's long axis (clip +X) by deg, towards the middle for +deg. blender -b in.blend --python twist_hands.py -- out.blend deg
import bpy, sys, math
from mathutils import Matrix
a = sys.argv[sys.argv.index("--") + 1:]; out, deg = a[0], float(a[1])
s = bpy.context.scene; pb = bpy.data.objects["LionRig"].pose.bones
for f in range(s.frame_start, s.frame_end + 1):
    s.frame_set(f); bpy.context.view_layer.update()
    for n, side in (("arm_left_c", 1), ("arm_right_c", -1)):
        b = pb[n]; M = b.matrix.copy(); R = Matrix.Rotation(math.radians(side * deg), 4, "X")
        M2 = Matrix.Translation(M.translation) @ R @ Matrix.Translation(-M.translation) @ M; b.matrix = M2; bpy.context.view_layer.update()
        b.keyframe_insert("rotation_quaternion", frame=f)
bpy.ops.wm.save_as_mainfile(filepath=out)
