# line each hand up with its forearm (the rest hand is bent ~90 deg, so zero rotation is not straight). blender -b in.blend --python straight_wrists.py -- out.blend
import bpy, sys
from mathutils import Matrix
out = sys.argv[sys.argv.index("--") + 1]
s = bpy.context.scene; pb = bpy.data.objects["LionRig"].pose.bones
for f in range(s.frame_start, s.frame_end + 1):
    s.frame_set(f); bpy.context.view_layer.update()
    for n, fa in (("arm_left_c", "arm_left_b"), ("arm_right_c", "arm_right_b")):
        h = pb[n]; M = h.matrix.copy(); y = M.to_3x3().col[1].normalized(); t = pb[fa].matrix.to_3x3().col[1].normalized()
        R = y.rotation_difference(t).to_matrix().to_4x4(); h.matrix = Matrix.Translation(M.translation) @ R @ Matrix.Translation(-M.translation) @ M
        bpy.context.view_layer.update(); h.keyframe_insert("rotation_quaternion", frame=f)
bpy.ops.wm.save_as_mainfile(filepath=out)
