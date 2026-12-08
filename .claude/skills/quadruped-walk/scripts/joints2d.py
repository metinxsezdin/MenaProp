"""Export the limb joints of every frame as pixel positions in the matched-camera render, so refmatch.py can draw our bones on the reference.

  blender --background --factory-startup --python joints2d.py -- walk.blend calib.json out.json n_frames"""
import bpy, sys, json
a = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.open_mainfile(filepath=a[0]); rig = bpy.data.objects["LionRig"]; scn = bpy.context.scene
K = json.load(open(a[1])); SC = float(K.get("scale", 0.5)); PXM = K["pxm"] * SC; NOSE = K["nose_px"] * SC; GROUND = K["ground_py"] * SC
def px(v): return [round(NOSE + (1.0 - v.x) * PXM, 1), round(GROUND - v.z * PXM, 1)]
CH = {"leg_left": ["leg_left_a", "leg_left_b", "leg_left_c", "leg_left_d"], "leg_right": ["leg_right_a", "leg_right_b", "leg_right_c", "leg_right_d"],
      "arm_left": ["arm_left_shoulder", "arm_left_a", "arm_left_b", "arm_left_c", "arm_left_finger"],
      "arm_right": ["arm_right_shoulder", "arm_right_a", "arm_right_b", "arm_right_c", "arm_right_finger"]}
out = []
for f in range(1, int(a[3]) + 1):
    scn.frame_set(f); d = {}
    for k, bones in CH.items():
        pts = [px(rig.matrix_world @ rig.pose.bones[bones[0]].head)] + [px(rig.matrix_world @ rig.pose.bones[b].tail) for b in bones]
        d[k] = pts
    out.append(d)
json.dump(out, open(a[2], "w"))
print("J2D", len(out))
