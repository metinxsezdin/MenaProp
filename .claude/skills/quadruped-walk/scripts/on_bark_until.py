# DISMOUNT (on_bark run backwards in time: full until from_frame - nb, gone at from_frame). while gripping, turn each hand so the fingers point up the trunk (blend with the forearm) and the palm faces the trunk's axis.
# blender -b in.blend --python hands_on_bark.py -- out.blend axis_x axis_y from_frame [nb]
import bpy, sys
from mathutils import Vector, Matrix, Quaternion
a = sys.argv[sys.argv.index("--") + 1:]; out, ax, ay, f0 = a[0], float(a[1]), float(a[2]), int(a[3]); nb = int(a[4]) if len(a) > 4 else 6; LIMB = a[5] if len(a) > 5 else "arm"
rig = bpy.data.objects["LionRig"]; scn = bpy.context.scene; act = rig.animation_data.action
P = lambda n: rig.pose.bones[n]; W = lambda n: rig.matrix_world @ P(n).head
SIGN = {}
for f in range(int(act.frame_range[0]), int(act.frame_range[1]) + 1):
    w = min(1.0, max(0.0, (f0 - f) / nb)); w = w * w * (3 - 2 * w)
    if w <= 0: continue
    scn.frame_set(f)
    for side in ("left", "right"):
        hb = P("%s_%s_c" % (LIMB, side))
        wrist = W("%s_%s_c" % (LIMB, side)); fing = W(("%s_%s_finger" if LIMB == "arm" else "%s_%s_d") % (LIMB, side))
        d1 = W("%s_%s_f1_a" % (LIMB, side)); d4 = W("%s_%s_f4_a" % (LIMB, side))
        fd = (fing - wrist).normalized(); ac = (d4 - d1).normalized(); pn = fd.cross(ac).normalized()
        to_axis = Vector((ax - wrist.x, ay - wrist.y, 0)).normalized()
        if side not in SIGN: SIGN[side] = 1.0 if pn.dot(to_axis) >= 0 else -1.0   # chosen once: a per-frame choice flipped the paw 180 deg
        pn = pn * SIGN[side]
        fore = (wrist - W("%s_%s_b" % (LIMB, side))).normalized()
        fdT = (Vector((0, 0, 1)) * 0.6 + fore * 0.4); fdT = (fdT - to_axis * fdT.dot(to_axis)).normalized()   # up the bark, along it
        pnT = to_axis
        def frame(x, z): y = z.cross(x).normalized(); z2 = x.cross(y).normalized(); return Matrix((x, y, z2)).transposed()
        R = (frame(fdT, pnT) @ frame(fd, pn).inverted()).to_quaternion()
        R = Quaternion().slerp(R, w)
        Mw = rig.matrix_world @ hb.matrix; loc = Mw.to_translation()
        Mn = Matrix.Translation(loc) @ R.to_matrix().to_4x4() @ Matrix.Translation(-loc) @ Mw
        hb.matrix = rig.matrix_world.inverted() @ Mn
        bpy.context.view_layer.update()
        hb.keyframe_insert("rotation_quaternion", frame=f)
bpy.ops.wm.save_as_mainfile(filepath=out); print("HANDS on bark from", f0)
