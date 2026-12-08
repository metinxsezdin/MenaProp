"""Lowest point of each paw's skin in every frame, in centimetres: a planted paw must read 0, not hover and not sink.

  blender --background --factory-startup --python pawheight.py -- walk.blend n_frames

Run it when the user says a paw does not touch the ground. On the fox the hind paws read 3 in EVERY planted frame:
the generated mesh had them 3 cm in the air in the rest pose. walk.py now plants each paw on its own skin."""
import bpy, sys
bpy.ops.wm.open_mainfile(filepath=sys.argv[sys.argv.index("--") + 1]); rig = bpy.data.objects["LionRig"]; ob = bpy.data.objects["Lion"]; scn = bpy.context.scene
N = int(sys.argv[sys.argv.index("--") + 2])
G = {g.name: g.index for g in ob.vertex_groups}
sets = {}
for limb, names in {"LF": ("arm_left_c", "arm_left_finger"), "LH": ("leg_left_c", "leg_left_d"), "RF": ("arm_right_c", "arm_right_finger"), "RH": ("leg_right_c", "leg_right_d")}.items():
    ids = [G[n] for n in names]
    sets[limb] = [v.index for v in ob.data.vertices if v.co.z < 0.09 and sum(g.weight for g in v.groups if g.group in ids) > 0.6]
out = {k: [] for k in sets}
for f in range(1, N + 1):
    scn.frame_set(f); dg = bpy.context.evaluated_depsgraph_get(); me = ob.evaluated_get(dg).data
    for k, ids in sets.items(): out[k].append(min(me.vertices[i].co.z for i in ids))
for k, v in out.items():
    print("PAWZ %s lowest z (cm) per frame:" % k, " ".join("%.0f" % (z * 100) for z in v))
