"""Pose-to-pose clip for a one-off action (jump, pounce, sit, lie down, turn of the head) on a rig made by build_rig.py.
walk.py makes cycles; this makes anything that does not repeat. Bakes to plain FK keys and exports FBX.

  blender --background --factory-startup --python pose_clip.py -- rig.blend out_dir name clip.json

clip.json:
  {"fps": 30, "action": "Pounce", "keys": [
     {"f": 1,  "body": [0.0, 0.0, 0],  "arm": {"tip": [0.55, 0.0], "paw": 0, "toes": 0}, "leg": {...}},
     {"f": 14, "body": [-0.05, -0.12, 8], "spine": [4, 2, -6], "neck": 10, "head": 5, "tail": [10, 5, 0, 0, 0]},
     ...]}

Every key gives only the channels it cares about; a channel is a smooth curve through the keys that mention it.
Two neighbouring keys with the same value hold still between them (a planted paw stays planted).

Channels (all in the side-view plane; x = forward in the world, the standing nose is at x = +1; z = up):
  body   [x, z, pitch]   the pelvis: metres moved from where it is at rest, and nose-down degrees
  spine  [a, b, c]       degrees nose-down for spine_a, spine_b, spine_c (negative = arch up / lift the chest)
  neck, head, scap       degrees nose-down (scap: both shoulder blades, positive = swung back)
  tail   [a, b, c, d, e] degrees, positive = raised
  arm / leg              both front / both hind paws; arm_left, arm_right, leg_left, leg_right for one side only:
      tip  [x, z]   where the toe tip is in the world: x as above, z = height above the ground (0 = standing on it)
      paw  degrees  the paw bone (wrist / hock to the ball of the paw), from standing, positive = folded back
      toes degrees  the toes in the world, from standing, positive = pointing down / back. A lifted paw hangs limp:
                    toes = paw + the rest angle between paw bone and toe bone (60-80)
Out of the side plane (optional; a clip without them stays flat and looks mechanical at speed):
  side   [sway, yaw, roll, chest_yaw, chest_roll]   metres to the left; degrees, yaw + = turned left, roll + = left side up.
                    Pelvis and chest against the world; spine, neck and head take up the difference, so the head stays level
  look   degrees   the head's yaw against the chest, + = left. Give it in a clip that TURNS ROUND (side yaw up to 180): without it
                    the neck and head undo the chest's yaw, which is right for a gait's wobble and leaves the head facing the old way in a turn
  scap_left, scap_right   one shoulder blade each (instead of scap)
  tail_yaw [a..e]   degrees to the left
  tail_rot [[x, y, z] x 5]  what lay_tail.py writes: each tail bone's whole turn as a rotation vector in degrees (rest axes);
                    a clip uses either this or tail + tail_yaw; keys that have the other kind are converted
  limb "in"         metres the paw is set towards the middle line, negative = outwards (a running animal's paws come in under it)
"smooth": true at the top of the clip: body, spine, neck, tail and the paws' travel run through their keys without stopping
at each peak (a cycle keyed at every reference frame stutters otherwise); heights and toes keep the no-overshoot curve.
Read the numbers off the reference with refmatch.py grid, which draws these same x and z on a frame.

Prints POSE lines: the rest values to start from, and for every limb how far the wrist / hock ended from where it was
asked to be (a leg that cannot reach: move the body or the paw, do not ignore it)."""
import bpy, sys, math, json
from mathutils import Vector, Quaternion, Matrix

ARGS = sys.argv[sys.argv.index("--") + 1:]
rig_blend, out, NAME, CLIP = ARGS[0], ARGS[1], ARGS[2], json.load(open(ARGS[3]))
bpy.ops.wm.open_mainfile(filepath=rig_blend)
rig = bpy.data.objects["LionRig"]; mesh = bpy.data.objects["Lion"]
NECK = sorted(b.name for b in rig.data.bones if b.name == "neck" or b.name.startswith("neck_"))
if rig.animation_data: rig.animation_data.action = None
for pb in rig.pose.bones:
    pb.rotation_mode = "QUATERNION"; pb.rotation_quaternion = (1, 0, 0, 0); pb.location = (0, 0, 0)
scn = bpy.context.scene; scn.render.fps = CLIP.get("fps", 30)
KEYS = sorted(CLIP["keys"], key=lambda k: k["f"]); N = int(KEYS[-1]["f"])
FOOT = {"arm_left": "arm_left_c", "arm_right": "arm_right_c", "leg_left": "leg_left_c", "leg_right": "leg_right_c"}
TOE = {"arm_left": "arm_left_finger", "arm_right": "arm_right_finger", "leg_left": "leg_left_d", "leg_right": "leg_right_d"}

def rot_y(v, deg):
    a = math.radians(deg); return Vector((v.x * math.cos(a) + v.z * math.sin(a), v.y, -v.x * math.sin(a) + v.z * math.cos(a)))
SMOOTH = bool(CLIP.get("smooth"))
def curve(ks, s, flow=False):
    """Smooth curve through (frame, value) keys. A key whose neighbour has the same value gets a flat tangent, so a
    held value stays exactly still instead of drifting towards the next different key."""
    if s <= ks[0][0]: return ks[0][1]
    if s >= ks[-1][0]: return ks[-1][1]
    n = len(ks)
    def tan(i):
        if i == 0 or i == n - 1: return 0.0
        if flow: return (ks[i + 1][1] - ks[i - 1][1]) / (ks[i + 1][0] - ks[i - 1][0])
        if abs(ks[i][1] - ks[i - 1][1]) < 1e-9 or abs(ks[i + 1][1] - ks[i][1]) < 1e-9: return 0.0
        if (ks[i][1] - ks[i - 1][1]) * (ks[i + 1][1] - ks[i][1]) < 0: return 0.0          # a peak or a dip: no overshoot
        return (ks[i + 1][1] - ks[i - 1][1]) / (ks[i + 1][0] - ks[i - 1][0])
    for i in range(n - 1):
        (x0, y0), (x1, y1) = ks[i], ks[i + 1]
        if s <= x1:
            h = x1 - x0; u = (s - x0) / h; m0, m1 = tan(i) * h, tan(i + 1) * h
            return (2 * u ** 3 - 3 * u ** 2 + 1) * y0 + (u ** 3 - 2 * u ** 2 + u) * m0 + (-2 * u ** 3 + 3 * u ** 2) * y1 + (u ** 3 - u ** 2) * m1
    return ks[-1][1]

if any("tail_rot" in k for k in KEYS):                              # a key with plain tail angles: the same turn written as a rotation vector
    for k in KEYS:
        if "tail" in k and "tail_rot" not in k:
            k["tail_rot"] = []
            for p_, y_ in zip(k.pop("tail"), k.pop("tail_yaw", [0] * 5)):
                ax_, an_ = (Quaternion((0, 0, 1), math.radians(y_)) @ Quaternion((0, 1, 0), math.radians(p_))).to_axis_angle(); k["tail_rot"].append([math.degrees(an_) * c_ for c_ in ax_])
# collect channels: name -> list of (frame, value)
CH = {}
def put(name, f, v): CH.setdefault(name, []).append((float(f), float(v)))
for k in KEYS:
    f = k["f"]
    if "body" in k:
        for nm, v in zip(("body_x", "body_z", "body_pitch"), k["body"]): put(nm, f, v)
    if "spine" in k:
        for nm, v in zip(("spine_a", "spine_b", "spine_c"), k["spine"]): put(nm, f, v)
    if "tail" in k:
        for nm, v in zip(("tail_a", "tail_b", "tail_c", "tail_d", "tail_e"), k["tail"]): put(nm, f, v)
    if "side" in k:
        for nm, v in zip(("sway", "yaw", "roll", "chest_yaw", "chest_roll"), k["side"]): put(nm, f, v)
    if "tail_rot" in k:
        for nm, v in zip("abcde", k["tail_rot"]):
            for ax, q_ in zip("xyz", v): put("tail_rot_%s%s" % (nm, ax), f, q_)
    if "tail_yaw" in k:
        for nm, v in zip("abcde", k["tail_yaw"]): put("tail_yaw_" + nm, f, v)
    for nm in ("neck", "head", "scap", "scap_left", "scap_right", "look"):
        if nm in k: put(nm, f, k[nm])
    for grp, limbs in (("arm", ("arm_left", "arm_right")), ("leg", ("leg_left", "leg_right"))):
        for limb in limbs:
            d = dict(k.get(grp, {})); d.update(k.get(limb, {}))
            if "tip" in d: put(limb + ".x", f, d["tip"][0]); put(limb + ".z", f, d["tip"][1])
            if "in" in d: put(limb + ".in", f, d["in"])
            if "paw" in d: put(limb + ".paw", f, d["paw"])
            if "toes" in d: put(limb + ".toes", f, d["toes"])
def val(name, f, default=0.0): return curve(CH[name], f, SMOOTH and not name.endswith((".z", ".toes"))) if name in CH else default

# IK targets, as in walk.py: two-bone IK to the wrist / hock, one-bone IK aiming the paw at its ball
ball = {}; joint = {}
for limb, bn in FOOT.items():
    pb = rig.pose.bones[bn]
    e = bpy.data.objects.new("ball_" + limb, None); scn.collection.objects.link(e); e.location = rig.matrix_world @ pb.bone.tail_local
    w = bpy.data.objects.new("joint_" + limb, None); scn.collection.objects.link(w); w.location = rig.matrix_world @ pb.bone.head_local
    ball[limb] = (e, e.location.copy()); joint[limb] = (w, w.location.copy())
    up = pb.parent
    c = up.constraints.new("IK"); c.target = w; c.chain_count = 2; c.iterations = 300
    for b in (up, up.parent): b.ik_stiffness_y = 0.9
    c2 = pb.constraints.new("IK"); c2.target = e; c2.chain_count = 1; c2.iterations = 100
FLOOR = {}; _G = {g.name: g.index for g in mesh.vertex_groups}
for limb in FOOT:
    ids = (_G[FOOT[limb]], _G[TOE[limb]])
    zs = [v.co.z for v in mesh.data.vertices if v.co.z < 0.12 and sum(g.weight for g in v.groups if g.group in ids) > 0.5]
    FLOOR[limb] = min(zs) if zs else 0.0
TVEC = {limb: rig.matrix_world.to_3x3() @ (rig.pose.bones[TOE[limb]].bone.tail_local - rig.pose.bones[TOE[limb]].bone.head_local) for limb in FOOT}
TIP0 = {limb: ball[limb][1] + TVEC[limb] for limb in FOOT}                      # rest toe tip
hips0 = rig.matrix_world @ rig.pose.bones["hips"].bone.head_local
print("POSE rest: pelvis x %.3f z %.3f | toe tips: front x %.3f, hind x %.3f | paws hang %.3f / %.3f above the ground at rest" % (hips0.x, hips0.z, TIP0["arm_left"].x, TIP0["leg_left"].x, FLOOR["arm_left"], FLOOR["leg_left"]))
for limb in ("arm_left", "leg_left"):
    v = ball[limb][1] - joint[limb][1]; tv = TVEC[limb]
    print("POSE rest %s: paw bone %.3f long, toe bone %.3f long, angle between them %.0f degrees (limp paw: toes = paw + this)" % (limb[:3], v.length, tv.length, math.degrees(math.atan2(-v.z, v.x)) - math.degrees(math.atan2(-tv.z, tv.x))))

Y, Z, X = (0, 1, 0), (0, 0, 1), (1, 0, 0)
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
def set_rot(name, f, deg, yaw=0.0, roll=0.0):
    pb = rig.pose.bones[name]; pb.rotation_quaternion = local_q(pb, Z, yaw) @ local_q(pb, X, roll) @ local_q(pb, Y, deg); pb.keyframe_insert("rotation_quaternion", frame=f)
    if name == "tail_a": share_root(pb.rotation_quaternion.copy(), f)

def targets(limb, f):
    """-> (ball, wrist / hock, toe angle against the paw bone)"""
    v = ball[limb][1] - joint[limb][1]; tv = TVEC[limb]; t0 = TIP0[limb]
    tip = Vector((val(limb + ".x", f, t0.x), t0.y - math.copysign(1.0, t0.y) * val(limb + ".in", f), t0.z - FLOOR[limb] + val(limb + ".z", f, 0.0)))
    paw = val(limb + ".paw", f); toes = val(limb + ".toes", f)
    b = tip - rot_y(tv, toes)
    return b, b - rot_y(v, paw), toes - paw

hp = rig.pose.bones["hips"]; inv = hp.bone.matrix_local.to_3x3().inverted()
for f in range(1, N + 1):
    for limb in FOOT:
        b, j, toes = targets(limb, f)
        ball[limb][0].location = b; joint[limb][0].location = j
        ball[limb][0].keyframe_insert("location", frame=f); joint[limb][0].keyframe_insert("location", frame=f)
        set_rot(TOE[limb], f, toes)
    hp.location = inv @ Vector((val("body_x", f), val("sway", f), val("body_z", f))); hp.keyframe_insert("location", frame=f)
    yp, rp, yc, rc = val("yaw", f), val("roll", f), val("chest_yaw", f), val("chest_roll", f)
    set_rot("hips", f, val("body_pitch", f), yp, rp)
    for nm in ("spine_a", "spine_b", "spine_c"): set_rot(nm, f, val(nm, f), (yc - yp) / 3, (rc - rp) / 3)
    hy = val("look", f) if "look" in CH else -yc             # "look": the head's yaw against the CHEST (a turn round: it looks where it goes). Without it the head undoes the chest's yaw (a gait's wobble)
    for nm in NECK: set_rot(nm, f, val("neck", f) / len(NECK), 0.65 * hy / len(NECK), -0.65 * rc / len(NECK))   # a neck in several bones shares the angle
    set_rot("head", f, val("head", f), 0.35 * hy, -0.35 * rc)
    if "tail_rot_ax" in CH:
        for nm in "abcde":
            v = Vector([val("tail_rot_%s%s" % (nm, c_), f) for c_ in "xyz"]); pb = rig.pose.bones["tail_" + nm]; r_ = pb.bone.matrix_local.to_quaternion()
            chn = TROOT + ["tail_a"] if nm == "a" else ["tail_" + nm]; q_ = Quaternion(v.normalized(), math.radians(v.length / len(chn))) if v.length > 1e-6 else Quaternion()
            for b_ in chn: pb = rig.pose.bones[b_]; r_ = pb.bone.matrix_local.to_quaternion(); pb.rotation_quaternion = r_.inverted() @ q_ @ r_; pb.keyframe_insert("rotation_quaternion", frame=f)
    else:
      for nm in "abcde": set_rot("tail_" + nm, f, val("tail_" + nm, f), val("tail_yaw_" + nm, f) - (yp if nm == "a" else 0.0), -rp if nm == "a" else 0.0)
    for side in ("left", "right"): set_rot("arm_%s_shoulder" % side, f, val("scap_" + side, f, val("scap", f)))

scn.frame_start, scn.frame_end = 1, N
bpy.ops.object.select_all(action="DESELECT"); rig.select_set(True); bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="POSE"); bpy.ops.pose.select_all(action="SELECT")
bpy.ops.nla.bake(frame_start=1, frame_end=N, only_selected=True, visual_keying=True, clear_constraints=True, use_current_action=True, bake_types={"POSE"})
bpy.ops.object.mode_set(mode="OBJECT")
for e, _ in list(ball.values()) + list(joint.values()): bpy.data.objects.remove(e)
rig.animation_data.action.name = CLIP.get("action", "Clip")

worst = {limb: (0.0, 0) for limb in FOOT}
for f in range(1, N + 1):
    scn.frame_set(f)
    for limb, bn in FOOT.items():
        d = ((rig.matrix_world @ rig.pose.bones[bn].head) - targets(limb, f)[1]).length
        if d > worst[limb][0]: worst[limb] = (d, f)
print("POSE frames %d | wrist / hock missed its target by (m, at frame): %s" % (N, "  ".join("%s %.3f f%d" % (k, v[0], v[1]) for k, v in worst.items())))
print("POSE a miss above ~0.01 means the leg could not reach in that frame: bring the paw closer to the body or move the body")
bpy.ops.wm.save_as_mainfile(filepath=out + "/" + NAME + ".blend")
bpy.ops.object.select_all(action="DESELECT"); mesh.select_set(True); rig.select_set(True)
for _o in bpy.data.objects:                 # fur cards (fur-card-groom lods.py): Fur_LOD0..2 go with the clip
    if _o.get("fur") and _o.get("lod") is not None: _o.hide_set(False); _o.select_set(True)
bpy.ops.export_scene.fbx(filepath=out + "/" + NAME + ".fbx", use_selection=True, add_leaf_bones=False, object_types={"ARMATURE", "MESH"},
                         bake_anim=True, bake_anim_use_nla_strips=False, bake_anim_use_all_actions=False)
print("POSE DONE")
