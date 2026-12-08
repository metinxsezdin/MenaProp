"""Find clicks / pops: how many degrees each limb bone turns per frame over one cycle, and where that speed jumps.

  blender --background --factory-startup --python pops.py -- walk.blend [cycle_frames] [right]

The left legs by default; add "right" for the far side. Check both on anything that is not a symmetric cycle: on the
fox's pounce the worst flips (47-57 degrees a frame) were on the far side.

Read the per-frame lists: a smooth swing reads like 4 6 5 5 5 4 4; a click reads like 15 3 14 4. A single low value
between two equal ones at touch-down is a turning point, not a click."""
import bpy, sys, math
bpy.ops.wm.open_mainfile(filepath=sys.argv[sys.argv.index("--") + 1]); rig = bpy.data.objects["LionRig"]; scn = bpy.context.scene
SIDE = "right" if "right" in sys.argv[sys.argv.index("--") + 1:] else "left"
L = lambda n: n.replace("left", SIDE)
bones = [L(b) for b in ["arm_left_shoulder", "arm_left_a", "arm_left_b", "arm_left_c", "arm_left_finger", "leg_left_a", "leg_left_b", "leg_left_c", "leg_left_d"]]
A = [a for a in sys.argv[sys.argv.index("--") + 1:] if a != "right"]; N = int(A[1]) if len(A) > 1 else 60; dirs = {b: [] for b in bones}; rolls = {b: [] for b in bones}; elbow = []
for f in range(1, N + 2):
    scn.frame_set(f)
    for b in bones:
        pb = rig.pose.bones[b]; dirs[b].append((pb.tail - pb.head).normalized()); rolls[b].append(pb.matrix.to_3x3().col[0].copy())
    elbow.append(rig.pose.bones[L("arm_left_a")].tail.copy())
for b in bones:
    d = [math.degrees(dirs[b][i].angle(dirs[b][i + 1])) for i in range(N)]
    r = [math.degrees(rolls[b][i].angle(rolls[b][i + 1])) for i in range(N)]
    acc = [abs(d[i + 1] - d[i]) for i in range(N - 1)]
    k = max(range(N - 1), key=lambda i: acc[i]); kr = max(range(N), key=lambda i: r[i])
    print("POP %-18s max turn %.1f deg/frame at f%d | biggest change of speed %.1f at f%d (turn %.1f -> %.1f) | max twist-axis turn %.1f at f%d" % (b, max(d), d.index(max(d)) + 1, acc[k], k + 2, d[k], d[k + 1], r[kr], kr + 1))
ev = [(elbow[i + 1] - elbow[i]).length for i in range(N)]; ea = [abs(ev[i + 1] - ev[i]) for i in range(N - 1)]
k = max(range(N - 1), key=lambda i: ea[i]); print("POP elbow speed max %.4f m/frame at f%d; biggest speed jump %.4f at f%d" % (max(ev), ev.index(max(ev)) + 1, ea[k], k + 2))
print("POP %s turn per frame:" % L("arm_left_b"), " ".join("%.0f" % x for x in [math.degrees(dirs[L("arm_left_b")][i].angle(dirs[L("arm_left_b")][i + 1])) for i in range(N)]))
print("POP %s turn per frame:" % L("arm_left_a"), " ".join("%.0f" % x for x in [math.degrees(dirs[L("arm_left_a")][i].angle(dirs[L("arm_left_a")][i + 1])) for i in range(N)]))
print("POP %s turn per frame:" % L("arm_left_c"), " ".join("%.0f" % x for x in [math.degrees(dirs[L("arm_left_c")][i].angle(dirs[L("arm_left_c")][i + 1])) for i in range(N)]))
print("POP %s turn per frame:" % L("arm_left_finger"), " ".join("%.0f" % x for x in [math.degrees(dirs[L("arm_left_finger")][i].angle(dirs[L("arm_left_finger")][i + 1])) for i in range(N)]))
for b in (L("leg_left_a"), L("leg_left_b"), L("leg_left_c"), L("leg_left_d")):        # the hind leg clicks too
    print("POP %s turn per frame:" % b, " ".join("%.0f" % x for x in [math.degrees(dirs[b][i].angle(dirs[b][i + 1])) for i in range(N)]))
