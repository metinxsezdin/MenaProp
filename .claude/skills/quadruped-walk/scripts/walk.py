"""Author a quadruped walk cycle on a rig made by build_rig.py, bake it to plain FK keys, export FBX.

  blender --background --factory-startup --python walk.py -- rig.blend out_dir name [params.json]

Writes out_dir/name.blend and out_dir/name.fbx (action "Walk"), and prints how far the planted paws and the
wrist / hock targets are from where they should be (both must be 0.0000).

How a leg moves (all angles are read off a reference clip, see references/workflow.md):
- STANCE: the toe tip stays on its ground point and slides back at the treadmill speed. In the last part of the
  stance the paw rolls up onto the toe tips ("toe_up"): the ball of the paw leaves the ground before the toes do.
  The paw bone (metacarpus / metatarsus) has its own angle over the stance ("stance" keys).
- SWING: the wrist / hock travels a smooth path from where it was at lift-off to where it is at touch-down; the paw
  turns around it ("swing" keys) and the toes hang ("toes" keys). Never drive the paw ball and derive the wrist:
  the wrist then jerks every time the paw flips, and the front legs click.
Two-bone IK reaches the wrist / hock, a one-bone IK aims the paw at the ball; everything is baked and removed.

Angles are degrees about the sideways axis, positive = folded back, measured from the standing pose.
Keys are [phase 0..1, value] and are joined by a smooth spline (not ease-in-out per key: that stops and starts)."""
import bpy, sys, math, json
from mathutils import Vector, Quaternion

ARGS = sys.argv[sys.argv.index("--") + 1:]
rig_blend, out, NAME = ARGS[0], ARGS[1], ARGS[2]
P = {
    "fps": 30, "cycle_frames": 60, "cycles": 2,
    # ground travel per cycle. One value for all four feet is what a game needs (no sliding with root motion).
    # A reference clip may show different values front and back: matching it is a choice, say so.
    "speed_arm": 0.86, "speed_leg": 0.86,
    "duty_arm": 0.68, "duty_leg": 0.74,                       # share of the cycle a paw is on the ground
    # middle of each leg's swing as a share of the cycle. Lateral sequence: hind, then the front on the same side.
    "swing_mid": {"arm_left": 0.0, "leg_right": 0.30, "arm_right": 0.5, "leg_left": 0.82},
    "off_arm": -0.02, "off_leg": 0.0,                         # stance centre, metres ahead of the standing paw
    "fore": {"toe_up": 50, "toe_start": 0.72, "lift": 0.03, "lead": 0.8,
             "stance": [[0, -6], [0.4, 0], [0.75, 12], [1, 40]],
             "swing": [[0, 40], [0.15, 58], [0.3, 70], [0.42, 62], [0.55, 35], [0.7, 15], [0.85, 4], [1, -6]],
             "toes": [[0, 50], [0.15, 100], [0.3, 120], [0.42, 112], [0.55, 85], [0.7, 55], [0.85, 25], [1, 0]]},
    "hind": {"toe_up": 70, "toe_start": 0.70, "lift": 0.04, "lead": 1.0,
             "stance": [[0, -20], [0.3, -8], [0.5, 0], [0.8, 18], [1, 22]],
             "swing": [[0, 22], [0.15, 10], [0.35, -5], [0.65, -18], [1, -20]],
             "toes": [[0, 70], [0.2, 45], [0.5, 25], [0.8, 8], [1, 0]]},
    # body. Keep "drop" small: lowering the body folds the front legs and throws the elbows out behind.
    "drop": 0.014, "neck": 2.0, "head": -1.0, "nod": -2.5,
    # shoulder blade swing. More than ~5 degrees slides the whole shoulder forward with the reaching leg.
    "scap_amp": 4.0, "scap_off": 0.0,
    "pelvis_yaw": 5.0, "pelvis_roll": 3.5, "chest_yaw": 4.5, "chest_roll": 3.0,
    "tail_swing": 4.0, "tail_phase": 0.1, "tail_bounce": 0.5, "tail_static": -3.0, "tail_tip": 6.0,
}
if len(ARGS) > 3:
    for k, v in json.load(open(ARGS[3])).items():
        if isinstance(v, dict) and isinstance(P.get(k), dict): P[k].update(v)
        else: P[k] = v

bpy.ops.wm.open_mainfile(filepath=rig_blend)
rig = bpy.data.objects["LionRig"]; mesh = bpy.data.objects["Lion"]
NECK = sorted(b.name for b in rig.data.bones if b.name == "neck" or b.name.startswith("neck_"))
if rig.animation_data: rig.animation_data.action = None
for pb in rig.pose.bones:
    pb.rotation_mode = "QUATERNION"; pb.rotation_quaternion = (1, 0, 0, 0); pb.location = (0, 0, 0)
scn = bpy.context.scene; scn.render.fps = P["fps"]
T = float(P["cycle_frames"]); N = int(P["cycle_frames"] * P["cycles"])
DUTY = {"arm": P["duty_arm"], "leg": P["duty_leg"]}; SPEED = {"arm": P["speed_arm"], "leg": P["speed_leg"]}
OFF = {"arm": P["off_arm"], "leg": P["off_leg"]}; SET = {"arm": P["fore"], "leg": P["hind"]}
SWING_MID = P["swing_mid"]
FOOT = {"arm_left": "arm_left_c", "arm_right": "arm_right_c", "leg_left": "leg_left_c", "leg_right": "leg_right_c"}
TOE = {"arm_left": "arm_left_finger", "arm_right": "arm_right_finger", "leg_left": "leg_left_d", "leg_right": "leg_right_d"}
C = lambda t, ph=0.0, k=1: math.cos(2 * math.pi * k * (t - ph))

def curve(keys, s):
    """Smooth curve through the keys (cubic Hermite, finite-difference tangents)."""
    ks = [(float(a), float(b)) for a, b in keys]
    if s <= ks[0][0]: return ks[0][1]
    if s >= ks[-1][0]: return ks[-1][1]
    n = len(ks)
    def tan(i):
        if i == 0: return (ks[1][1] - ks[0][1]) / (ks[1][0] - ks[0][0])
        if i == n - 1: return (ks[-1][1] - ks[-2][1]) / (ks[-1][0] - ks[-2][0])
        return (ks[i + 1][1] - ks[i - 1][1]) / (ks[i + 1][0] - ks[i - 1][0])
    for i in range(n - 1):
        (x0, y0), (x1, y1) = ks[i], ks[i + 1]
        if s <= x1:
            h = x1 - x0; u = (s - x0) / h; m0, m1 = tan(i) * h, tan(i + 1) * h
            return (2 * u ** 3 - 3 * u ** 2 + 1) * y0 + (u ** 3 - 2 * u ** 2 + u) * m0 + (-2 * u ** 3 + 3 * u ** 2) * y1 + (u ** 3 - u ** 2) * m1
    return ks[-1][1]
def rot_y(v, deg):
    a = math.radians(deg); return Vector((v.x * math.cos(a) + v.z * math.sin(a), v.y, -v.x * math.sin(a) + v.z * math.cos(a)))
def touchdown(limb): return SWING_MID[limb] + (1 - DUTY[limb[:3]]) / 2
def stance_mid(limb): return SWING_MID[limb] + 0.5
def phase(limb, t):
    """(swing progress s, None) or (None, stance progress p)"""
    d = DUTY[limb[:3]]; sw = 1 - d
    u = (t - (SWING_MID[limb] - sw / 2)) % 1.0
    return (u / sw, None) if u < sw else (None, (u - sw) / d)

# IK targets. Rest positions come from bone.head_local / tail_local, never from pose_bone.head / tail:
# those are the posed values and are stale here, which flings the legs forward.
ball = {}; joint = {}
for limb, bn in FOOT.items():
    pb = rig.pose.bones[bn]
    e = bpy.data.objects.new("ball_" + limb, None); scn.collection.objects.link(e); e.location = rig.matrix_world @ pb.bone.tail_local
    w = bpy.data.objects.new("joint_" + limb, None); scn.collection.objects.link(w); w.location = rig.matrix_world @ pb.bone.head_local
    ball[limb] = (e, e.location.copy()); joint[limb] = (w, w.location.copy())
    up = pb.parent
    c = up.constraints.new("IK"); c.target = w; c.chain_count = 2; c.iterations = 300
    for b in (up, up.parent): b.ik_stiffness_y = 0.9          # no twisting along the bone
    c2 = pb.constraints.new("IK"); c2.target = e; c2.chain_count = 1; c2.iterations = 100
# a generated mesh often has a pair of paws hanging a few cm above z=0 in the rest pose. Plant each paw where its
# own skin touches the ground, not where the rest pose happens to leave it.
FLOOR = {}
_G = {g.name: g.index for g in mesh.vertex_groups}
for limb in FOOT:
    ids = (_G[FOOT[limb]], _G[TOE[limb]])
    zs = [v.co.z for v in mesh.data.vertices if v.co.z < 0.12 and sum(g.weight for g in v.groups if g.group in ids) > 0.5]
    FLOOR[limb] = min(zs) if zs else 0.0
print("WALK paws above the ground in the rest pose (m):", {k: round(v, 3) for k, v in FLOOR.items()})
TVEC = {limb: rig.matrix_world.to_3x3() @ (rig.pose.bones[TOE[limb]].bone.tail_local - rig.pose.bones[TOE[limb]].bone.head_local) for limb in FOOT}

Y, Z, X = (0, 1, 0), (0, 0, 1), (1, 0, 0)     # +Y: nose down / fold back.  +Z: turn left.  +X: left side up
def local_q(pb, axis_world, deg):
    return Quaternion(pb.bone.matrix_local.to_3x3().inverted() @ Vector(axis_world), math.radians(deg))
TROOT = sorted(b.name for b in rig.data.bones if b.name.startswith("tail_r"))      # helper bones at the tail's root (build_rig.py "tail_helpers")
def share_root(q, f=None):
    """tail_a's turn, shared equally over the helper bones and tail_a itself"""
    if not TROOT: return
    a = rig.pose.bones["tail_a"]; ra = a.bone.matrix_local.to_quaternion(); w = ra @ q @ ra.inverted(); w = Quaternion().slerp(w if w.w >= 0 else -w, 1.0 / (len(TROOT) + 1))
    for n in TROOT + ["tail_a"]:
        pb = rig.pose.bones[n]; r = pb.bone.matrix_local.to_quaternion(); pb.rotation_quaternion = r.inverted() @ w @ r
        if f is not None: pb.keyframe_insert("rotation_quaternion", frame=f)
def set_rot(name, f, *rots):
    pb = rig.pose.bones[name]; q = Quaternion()
    for axis, deg in rots: q = q @ local_q(pb, axis, deg)
    pb.rotation_quaternion = q; pb.keyframe_insert("rotation_quaternion", frame=f)
    if name == "tail_a": share_root(q, f)

# "dir" (degrees, optional): the direction the animal travels in, on the ground; 0 = forward (as before), 180 = backwards,
# 90 = to its left, -90 = to its right. The planted paws slide the opposite way and the swing carries the paw along it.
# The paw still rolls about its sideways axis, so for a sidestep or a back-up keep toe_up and the stance / swing angles small.
DIRV = Vector((math.cos(math.radians(P.get("dir", 0.0))), math.sin(math.radians(P.get("dir", 0.0))), 0.0))
def foot_targets(limb, t):
    """-> (paw ball position, wrist / hock position, toe angle relative to the paw bone)"""
    kind = limb[:3]; H = SET[kind]; stride = SPEED[kind] * DUTY[kind]
    b0 = ball[limb][1] + Vector((OFF[kind], 0, -FLOOR[limb])); v = ball[limb][1] - joint[limb][1]; tv = TVEC[limb]
    def planted(p):
        tip = b0 + tv + DIRV * (stride / 2 - stride * p)
        tt = H["toe_up"] * max(0.0, (p - H["toe_start"]) / (1 - H["toe_start"])) ** 1.5
        return tip - rot_y(tv, tt), tt
    s, p = phase(limb, t)
    if p is not None:
        bpos, tt = planted(p); th = curve(H["stance"], p)
        return bpos, bpos - rot_y(v, th), tt - th
    (ba, _), (bb, _) = planted(1.0), planted(0.0)
    th = curve(H["swing"], s); tt = curve(H["toes"], s)
    ja = ba - rot_y(v, curve(H["swing"], 0.0)); jb = bb - rot_y(v, curve(H["swing"], 1.0))
    # forward travel: leaves the ground and comes back to it AT THE GROUND'S SPEED (Hermite with matched end slopes).
    # Starting or ending the swing at zero speed while the planted paw slides at full speed is a jolt at every
    # lift-off and touch-down - on a short cycle it reads as the legs clicking. "lead" < 1 moves the reach earlier.
    span = max(1e-6, (jb - ja).dot(DIRV)); k = H.get("reach")
    if k is None:
        u = s ** H.get("lead", 1.0)
        m0 = m1 = -stride * (1 - DUTY[kind]) / DUTY[kind] / span                   # stance speed in units of this swing
    else:
        # "reach" (0..0.8): the wrist does most of its forward travel in the first part of the swing, then the paw
        # unfolds under it. The end slopes are the wrist's OWN speed at the end and start of the stance (the paw is
        # rolling onto its toes then, so the wrist is not moving with the ground).
        def wrist_x(p): return (planted(p)[0] - rot_y(v, curve(H["stance"], p))).dot(DIRV)
        g = (1 - DUTY[kind]) / DUTY[kind] / span; d = 0.02
        m0 = (wrist_x(1.0) - wrist_x(1.0 - d)) / d * g / (1 + k); m1 = (wrist_x(d) - wrist_x(0.0)) / d * g / (1 - k)
        u = s + k * s * (1 - s)
    e = (u ** 3 - 2 * u ** 2 + u) * m0 + (-2 * u ** 3 + 3 * u ** 2) + (u ** 3 - u ** 2) * m1
    zmix = s * s * (3 - 2 * s)
    sl = s ** (math.log(0.5) / math.log(H.get("lift_peak", 0.5)))                   # "lift_peak": where in the swing the wrist is highest
    dj = jb - ja; along = dj.dot(DIRV); across = Vector((dj.x, dj.y, 0.0)) - DIRV * along
    jpos = ja + DIRV * (along * e) + across * zmix + Vector((0, 0, dj.z * zmix + H["lift"] * math.sin(math.pi * sl) ** 2))
    bpos = jpos + rot_y(v, th)
    lack = -min(bpos.z - 0.03, bpos.z + rot_y(tv, tt).z - 0.025) - FLOOR[limb]   # ball and toe tip must clear the ground
    up = 0.5 * (lack + math.sqrt(lack * lack + 0.0004)) * math.sin(math.pi * s) ** 0.5 if lack > -0.08 else 0.0   # soft, no kink
    return bpos + Vector((0, 0, up)), jpos + Vector((0, 0, up)), tt - th

for f in range(1, N + 1):
    t = (f - 1) / T
    for limb in FOOT:
        bpos, jpos, toes = foot_targets(limb, t)
        ball[limb][0].location = bpos; joint[limb][0].location = jpos
        ball[limb][0].keyframe_insert("location", frame=f); joint[limb][0].keyframe_insert("location", frame=f)
        set_rot(TOE[limb], f, (Y, toes))
    # body: pelvis and shoulders counter-rotate a little, each end bobs with its own pair of legs
    yaw_p = -P["pelvis_yaw"] * C(t, touchdown("leg_left")); roll_p = -P["pelvis_roll"] * C(t, SWING_MID["leg_left"])
    # "bob_h" / "bob_c": how far the hips and the chest bob (metres), "bob_phase": where in the cycle the back is highest.
    # A walk bobs about 1 cm, timed by the legs; a trot bobs 2-3 cm at its own moment: measure it on the reference.
    z_h = -P["drop"] + P.get("bob_h", 0.011) * C(t, P.get("bob_phase", stance_mid("leg_left")), 2); y_h = 0.018 * C(t, stance_mid("leg_left"))
    yaw_s = -P["chest_yaw"] * C(t, touchdown("arm_left")); roll_s = P["chest_roll"] * C(t, stance_mid("arm_left"))
    # "drop_c" (optional): the chest sits this much lower than the hips. A primate walks on yielding forelimbs (the elbow
    # bends 30-40 degrees in the stance, Druelle et al. 2021 baboons); with the shoulder at full arm length the arm is straight
    # all through the stance and reads as stretched. The trunk then leans a few degrees nose-down, as measured on baboons.
    z_c = -P["drop"] - P.get("drop_c", 0.0) + P.get("bob_c", 0.013) * C(t, P.get("bob_phase", stance_mid("arm_left")), 2)
    span = (rig.pose.bones["spine_c"].bone.tail_local - rig.pose.bones["hips"].bone.head_local).length
    pitch = -math.degrees((z_c - z_h) / span)
    hp = rig.pose.bones["hips"]; inv = hp.bone.matrix_local.to_3x3().inverted()
    # "body_x": the body's place over the paws (metres forward). A trotting animal leans a few cm ahead of where it stands.
    hp.location = inv @ Vector((P.get("body_x", 0.0) + 0.005 * C(t, 0.1, 2), y_h, z_h)); hp.keyframe_insert("location", frame=f)
    set_rot("hips", f, (Z, yaw_p), (X, roll_p), (Y, pitch))
    set_rot("spine_a", f, (Z, -0.45 * yaw_p), (X, -0.5 * roll_p))
    set_rot("spine_b", f, (Z, -0.55 * yaw_p + 0.45 * yaw_s), (X, -0.5 * roll_p + 0.4 * roll_s), (Y, 1.0 * C(t, 0.2, 2)))
    # spine_c carries the front legs: do NOT pitch it to lower the head, the paws go through the ground
    set_rot("spine_c", f, (Z, 0.55 * yaw_s), (X, 0.6 * roll_s))
    for side in ("left", "right"):
        set_rot(f"arm_{side}_shoulder", f, (Y, P["scap_amp"] * C(t, touchdown(f"arm_{side}") + 0.5) + P["scap_off"]))
        # "scap_slide" (metres, optional): the shoulder blade also SLIDES along the ribs, forward as the arm reaches and back
        # as it pushes, carrying the shoulder joint with it (a primate's blade travels several cm; a rotation alone keeps
        # the joint in place and only the arm swings: "you moved the arm forward, not the shoulder"). Peaks at touch-down
        # plus "scap_slide_phase" (share of the cycle). The arm is not connected to the spine, so the joint moves freely.
        if P.get("scap_slide"):
            pb = rig.pose.bones[f"arm_{side}_shoulder"]
            fwd = P["scap_slide"] * -C(t, touchdown(f"arm_{side}") + 0.5 + P.get("scap_slide_phase", 0.0))
            pb.location = pb.bone.matrix_local.to_3x3().inverted() @ Vector((fwd, 0, 0.25 * abs(fwd))); pb.keyframe_insert("location", frame=f)
    nod = P["nod"] * C(t, touchdown("arm_left") + 0.10, 2)
    for nm in NECK:                                      # a neck in several bones shares the angles
        set_rot(nm, f, (Y, (P["neck"] + nod - 0.5 * pitch) / len(NECK)), (Z, -0.65 * yaw_s / len(NECK)), (X, -0.6 * roll_s / len(NECK)))
    set_rot("head", f, (Y, P["head"] - 0.7 * nod), (Z, -0.35 * yaw_s), (X, -0.4 * roll_s))
    for i, n in enumerate(["tail_a", "tail_b", "tail_c", "tail_d", "tail_e"]):
        lag = 0.09 * (i + 1)
        set_rot(n, f, (Z, (3 + 2.5 * i) * C(t, touchdown("leg_left") + 0.5 + lag) * (1.0 if i else 0.6)),
                (Y, (1.5 + 0.6 * i) * C(t, stance_mid("leg_left") + lag, 2) * P["tail_bounce"]
                    + P["tail_swing"] * (1.0 if i == 0 else 0.5 if i == 1 else 0.0) * C(t, P["tail_phase"] + 0.05 * i)
                    + (P["tail_static"] if i == 0 else P["tail_tip"] if i >= 3 else 0.0)))

# head: put the nose where the reference has it. The head otherwise rides every bob of the chest at full size;
# measured on the fox, ours moved 6 cm up and down where the reference moved 3, and at a different moment.
# "head_z" = mean nose height, "head_bob" = half the up-down travel, "head_phase" = share of the cycle at which the
# nose is highest (it bobs twice per cycle). The neck does the correcting.
if P.get("head_z") is not None:
    hb = rig.pose.bones["head"]; nk = rig.pose.bones["neck"]
    L = abs(hb.bone.tail_local.x - nk.bone.head_local.x)
    for _ in range(2):                                   # two passes: the correction is nearly linear
        for f in range(1, N + 1):
            scn.frame_set(f); t = (f - 1) / T
            z = (rig.matrix_world @ hb.tail).z
            want = P["head_z"] + P.get("head_bob", 0.0) * C(t, P.get("head_phase", 0.0), 2)
            d = math.degrees(math.atan2(z - want, L))
            for nm in NECK:
                nb = rig.pose.bones[nm]; nb.rotation_quaternion = nb.rotation_quaternion @ local_q(nb, Y, d / len(NECK)); nb.keyframe_insert("rotation_quaternion", frame=f)

# "elbow_out" (fore only, optional): [[u, degrees], ...], u = share of the cycle after the paw's touch-down. The two-bone
# IK has no pole, so it always bends the arm in the side plane and the elbow goes straight back whenever the wrist comes
# closer to the shoulder. A monkey's elbow turns OUT instead as the hand lifts and hangs (in a side view the forearm then
# looks short and the elbow stays under the shoulder): on our clip the elbow was 8-15 cm behind the reference's for six
# frames after every lift-off. This turns the bend plane about the shoulder-wrist line by that angle (0 = back, as
# without it, 90 = straight out); the wrist stays where it was. Without the key nothing changes.
poles = []
if P["fore"].get("elbow_out"):
    EO = P["fore"]["elbow_out"]
    for limb in ("arm_left", "arm_right"):
        sgn = 1 if limb.endswith("left") else -1
        pb_b = rig.pose.bones[FOOT[limb]].parent; pb_a = pb_b.parent
        ik = [k for k in pb_b.constraints if k.type == "IK"][0]
        pole = bpy.data.objects.new("pole_" + limb, None); scn.collection.objects.link(pole); poles.append(pole)
        def place(f, deg, key):
            scn.frame_set(f); bpy.context.view_layer.update()
            S = rig.matrix_world @ pb_a.head; W = joint[limb][0].matrix_world.translation.copy()
            a = (W - S).normalized(); back = Vector((-1, 0, 0)); b0 = (back - a * back.dot(a)).normalized()
            o0 = Vector((0, sgn, 0)); o0 = (o0 - a * o0.dot(a) - b0 * o0.dot(b0)).normalized()
            r = math.radians(deg); pole.location = (S + W) / 2 + (b0 * math.cos(r) + o0 * math.sin(r)) * 1.0
            if key: pole.keyframe_insert("location", frame=f)
        # calibrate on the frame where the arm is bent most: on a nearly straight arm the bend plane is undefined
        def reach(f):
            scn.frame_set(f); bpy.context.view_layer.update()
            return ((rig.matrix_world @ pb_a.head) - joint[limb][0].matrix_world.translation).length
        fc = min(range(1, N + 1), key=reach)
        scn.frame_set(fc); bpy.context.view_layer.update(); E0 = (rig.matrix_world @ pb_b.head).copy()
        place(fc, 0.0, False); ik.pole_target = pole; best = None
        for ang in (0.0, 90.0, -90.0, 180.0):                    # the pole angle depends on the bone's roll: pick the one
            ik.pole_angle = math.radians(ang); bpy.context.view_layer.update()   # that reproduces the no-pole elbow at 0
            d = ((rig.matrix_world @ pb_b.head) - E0).length
            if best is None or d < best[0]: best = (d, ang)
        ik.pole_angle = math.radians(best[1])
        print("WALK elbow_out %s: pole angle %d, elbow %.4f m from the no-pole solution at 0 degrees" % (limb, best[1], best[0]))
        for f in range(1, N + 1):
            u = ((f - 1) / T - touchdown(limb)) % 1.0
            place(f, curve(EO, u), True)

scn.frame_start, scn.frame_end = 1, N
bpy.ops.object.select_all(action="DESELECT"); rig.select_set(True); bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="POSE"); bpy.ops.pose.select_all(action="SELECT")
bpy.ops.nla.bake(frame_start=1, frame_end=N, only_selected=True, visual_keying=True, clear_constraints=True, use_current_action=True, bake_types={"POSE"})
bpy.ops.object.mode_set(mode="OBJECT")
for e, _ in list(ball.values()) + list(joint.values()): bpy.data.objects.remove(e)
for e in poles: bpy.data.objects.remove(e)
# A pole that turns the bend plane also turns the upper arm about its own length (monkey: up to 43 degrees). The shoulder's
# skin is shared with the chest, so that twist shears it ("the inside of the biceps looks strange"). Take the twist off the
# upper arm and hand it to the forearm (which turns along its length anyway): the arm points the same way, the wrist stays.
if poles:
    import mathutils
    for f in range(1, N + 1):
        scn.frame_set(f); bpy.context.view_layer.update()
        for limb in ("arm_left", "arm_right"):
            pb_b = rig.pose.bones[FOOT[limb]].parent; pb_a = pb_b.parent
            Mb = pb_b.matrix.copy()                                         # forearm in armature space, to restore
            q = pb_a.rotation_quaternion.copy(); swing, tw = q.to_swing_twist("Y")
            pb_a.rotation_quaternion = swing; bpy.context.view_layer.update()
            pb_b.matrix = Mb; bpy.context.view_layer.update()
            pb_a.keyframe_insert("rotation_quaternion", frame=f); pb_b.keyframe_insert("rotation_quaternion", frame=f)
            hd = rig.pose.bones.get(limb + "_delt")                          # build_rig.py "shoulder_helper": half the upper arm's turn
            if hd: hd.rotation_quaternion = Quaternion().slerp(pb_a.rotation_quaternion, rig.get("delt_share", 0.5)); hd.keyframe_insert("rotation_quaternion", frame=f)
    print("WALK elbow_out: upper-arm twist moved to the forearm")
rig.animation_data.action.name = "Walk"

miss_b = miss_j = 0.0
for f in range(1, N + 1):
    scn.frame_set(f); t = (f - 1) / T
    for limb, bn in FOOT.items():
        pb = rig.pose.bones[bn]; bpos, jpos, _ = foot_targets(limb, t)
        miss_j = max(miss_j, ((rig.matrix_world @ pb.head) - jpos).length)
        if phase(limb, t)[1] is not None: miss_b = max(miss_b, ((rig.matrix_world @ pb.tail) - bpos).length)
print("WALK frames %d cycle %d | planted paw miss %.4f m, wrist/hock target miss %.4f m (both should be 0.0000: if not, the leg cannot reach - shorten the stride, raise 'drop', or check the joints)" % (N, int(T), miss_b, miss_j))
bpy.ops.wm.save_as_mainfile(filepath=out + "/" + NAME + ".blend")
bpy.ops.object.select_all(action="DESELECT"); mesh.select_set(True); rig.select_set(True)
for _o in bpy.data.objects:                 # fur cards (fur-card-groom lods.py): Fur_LOD0..2 go with the clip
    if _o.get("fur") and _o.get("lod") is not None: _o.hide_set(False); _o.select_set(True)
bpy.ops.export_scene.fbx(filepath=out + "/" + NAME + ".fbx", use_selection=True, add_leaf_bones=False, object_types={"ARMATURE", "MESH"},
                         bake_anim=True, bake_anim_use_nla_strips=False, bake_anim_use_all_actions=False)
print("WALK DONE")
