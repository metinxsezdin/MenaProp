"""When each paw is on the ground, through one cycle of a baked clip. Use it before blending two gaits.

  blender --background --factory-startup clip.blend --python paw_contacts.py -- first_frame frames [out.json]

first_frame and frames as Unity cuts the clip (fox: walk 0 40, trot 0 30, gallop 45 39). Prints and writes, per paw
(LF RF LH RH), the phases (0..1) where it comes down and lifts, the share of the cycle it stands (duty), and how fast
it moves back under the body while it stands (= the clip's ground speed). Two gaits blended at the same phase drag a
paw wherever one has it down and the other lifted; QuadrupedChaseDriver.gallopGateOut is where the fox's trot and
gallop agree best. A paw counts as down within 1.2 cm of its lowest point."""
import bpy, sys, json
a = sys.argv[sys.argv.index("--") + 1:]; f0, n = int(a[0]), int(a[1]); s = bpy.context.scene; r = bpy.data.objects["LionRig"]
paws = {k: v for k, v in {"LF": "arm_left_finger", "RF": "arm_right_finger", "LH": "leg_left_d", "RH": "leg_right_d"}.items() if v in r.pose.bones}
H = {k: [] for k in paws}; X = {k: [] for k in paws}; root = []
for i in range(n + 1):
    s.frame_set(s.frame_start + f0 + i)
    for k, b in paws.items():
        p = r.matrix_world @ r.pose.bones[b].tail; H[k].append(p.z); X[k].append(p.x)
    root.append((r.matrix_world @ r.pose.bones["hips"].head).x)
out = {"fps": s.render.fps, "first_frame": f0, "frames": n, "paws": {}}
for k in paws:
    lo = min(H[k]); down = [h < lo + 0.012 for h in H[k][:n]]
    ev = [("down" if down[i] else "up", round(i / n, 3)) for i in range(n) if down[i] != down[i - 1]]
    v = [(X[k][i + 1] - X[k][i] - (root[i + 1] - root[i])) * s.render.fps for i in range(n) if down[i] and down[(i + 1) % n]]
    out["paws"][k] = {"events": ev, "duty": round(sum(down) / n, 2), "ground_speed": round(-sum(v) / max(1, len(v)), 2)}
print("CONTACTS", json.dumps(out))
if len(a) > 2: json.dump(out, open(a[2], "w"), indent=1)
