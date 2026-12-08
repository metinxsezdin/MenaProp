"""Put a one-off action after a gait cycle in one clip: the animal trots (or walks) along, slows to a stop, then pounces.

  blender --background --factory-startup --python chain_clips.py -- cycle.blend action.blend out_dir name
          [--period 30] [--repeat 3] [--blend 18] [--speed auto] [--action-from 1] [--crossfade] [--last 30] [--lead-in 40]

cycle.blend: a walk.py result (the cycle is authored in place, the paws slide back under a still body).
action.blend: a pose_clip.py result on the SAME rig that starts in the standing pose.
Writes out_dir/name.blend and name.fbx:

  frames 1 .. period*repeat     the cycle, now travelling: the pelvis moves forward at the speed the planted paws had
                                been sliding back, so they stand still on the ground
  then --blend frames           the cycle keeps running while every bone eases over to the action's first pose: the
                                steps get shorter and die out. The pelvis moves by whatever keeps the planted paws still
  then the action               from --action-from, moved to where the animal has got to

--period: frames in one cycle, --repeat: how many cycles before the stop. (Not "--cycle": Blender's own Cycles add-on
swallows any option that starts like that.)
--crossfade: no stop. The action is already running while the cycle fades out (the blend covers the action's frames
--action-from .. --action-from + blend - 1), so the animal goes from the gait straight into the action. Start the
action where it gathers itself (the fox's pounce: the crouch, frame 86 of 238, not the standing and listening before
it) and keep the blend short (10-14 frames), or the gait's steps show through the crouch.
--last F: the cycle part ends on frame F of its last cycle instead of on the cycle's last frame. An action made to
take over from the gait mid-stride (a running take-off) starts from one particular moment of the cycle - which paws
are down, which are swinging - and must be joined there, or the paws jump.
--lead-in N: the neck and head start easing towards the action's first pose N frames before the cycle ends, instead
of in the blend. An animal about to pounce looks at the spot well before it gathers itself; when the action's first key
carries the head half-way down and the join is 3 frames, the gaze otherwise snaps to the ground in those 3 frames.
--speed auto measures the cycle's ground speed from its planted paws (metres per frame); give a number to override.

The script prints how far the planted paws slide in each part (the cycle: none by construction; the blend: what is
left when two planted paws disagree). For a game the
two clips stay separate and the engine blends them; this is for seeing the two together, or for a cutscene."""
import bpy, sys, math
import numpy as np
from mathutils import Vector, Quaternion
a = sys.argv[sys.argv.index("--") + 1:]
def opt(n, d): return type(d)(a[a.index(n) + 1]) if n in a else d
XF = "--crossfade" in a; a = [v for v in a if v != "--crossfade"]
cyc_blend, act_blend, out, NAME = a[:4]; CYC, NC, NB, A0 = opt("--period", 30), opt("--repeat", 3), opt("--blend", 18), opt("--action-from", 1)
bpy.ops.wm.open_mainfile(filepath=act_blend)
rig = bpy.data.objects["LionRig"]; mesh = bpy.data.objects["Lion"]; scn = bpy.context.scene; ad = rig.animation_data
actB = ad.action; NBF = int(actB.frame_range[1])
before = set(bpy.data.actions)
with bpy.data.libraries.load(cyc_blend, link=False) as (src, dst): dst.actions = list(src.actions)
actA = next(x for x in bpy.data.actions if x not in before)
def use(act):
    ad.action = act
    if hasattr(ad, "action_slot") and getattr(act, "slots", None): ad.action_slot = act.slots[0]
bones = [pb.name for pb in rig.pose.bones]
def sample(act, frames):
    use(act); S = {}
    for f in frames:
        scn.frame_set(f); S[f] = {n: (rig.pose.bones[n].location.copy(), rig.pose.bones[n].matrix_basis.to_quaternion()) for n in bones}
    return S
TOES = [n for n in ("arm_left_finger", "arm_right_finger", "leg_left_d", "leg_right_d") if n in bones]
def paws():
    """the ball of each paw (where the toes join it). A paw counts as planted while its ball is at its lowest: the toe
    TIP is no good for this, a limp paw swinging forward carries its tip a few mm above the ground at full speed."""
    return {n: (rig.matrix_world @ rig.pose.bones[n].head).copy() for n in TOES}
# ground speed of the cycle: how fast its planted paws slide back
use(actA); P = {}
for f in range(1, CYC + 2):
    scn.frame_set(f); P[f] = paws()
dxs = []
for n in TOES:
    zmin = min(P[f][n].z for f in range(1, CYC + 1))
    dxs += [P[f + 1][n].x - P[f][n].x for f in range(1, CYC + 1) if P[f][n].z < zmin + 0.004 and P[f + 1][n].z < zmin + 0.004]
auto = -float(np.median(dxs)) if dxs else 0.0
V = auto if ("--speed" not in a or a[a.index("--speed") + 1] == "auto") else float(a[a.index("--speed") + 1])
SA = sample(actA, range(1, CYC + 1)); SB = sample(actB, range(A0, NBF + 1))
hips = rig.pose.bones["hips"]; inv = (rig.matrix_world.to_3x3() @ hips.bone.matrix_local.to_3x3()).inverted()
new = bpy.data.actions.new(NAME); use(new)
for pb in rig.pose.bones: pb.rotation_mode = "QUATERNION"
def ss(t): t = min(1.0, max(0.0, t)); return t * t * (3 - 2 * t)
LEAD = opt("--lead-in", 0); LEADB = [n for n in bones if n == "head" or n.startswith("neck")]
N1 = CYC * (NC - 1) + opt("--last", CYC); SKIP = NB if XF else 0; TOTAL = N1 + NB + (NBF - A0 + 1) - SKIP
def pose_at(f):
    """every bone's place and turn at clip frame f, with the animal still at the origin"""
    u = 0.0 if f <= N1 else (ss((f - N1) / float(NB + 1)) if f <= N1 + NB else 1.0)
    pa = SA[(f - 1) % CYC + 1] if u < 1.0 else None
    pb_ = SB[(A0 + (max(0, f - N1 - 1) if XF else 0)) if f <= N1 + NB else A0 + SKIP + (f - N1 - NB - 1)]
    if pa is None: return {n: (pb_[n][0].copy(), pb_[n][1].copy()) for n in bones}
    P_ = {n: (pa[n][0].copy(), pa[n][1].copy()) for n in bones} if u == 0.0 else {n: (pa[n][0].lerp(pb_[n][0], u), pa[n][1].slerp(pb_[n][1], u)) for n in bones}
    if LEAD and f > N1 - LEAD:                             # neck and head: already on their way since N1 - LEAD
        w = ((f - (N1 - LEAD)) / float(LEAD)) ** 2 if f <= N1 else 1.0; first = SB[A0]    # slow at first, fastest at the join: no pause before the action's own turn
        for n in LEADB: P_[n] = (P_[n][0], pa[n][1].slerp(first[n][1] if f <= N1 else pb_[n][1], w))
    return P_
def put(P_, x=0.0):
    for n in bones:
        b = rig.pose.bones[n]; b.location = P_[n][0] + (inv @ Vector((x, 0.0, 0.0)) if n == "hips" else Vector()); b.rotation_quaternion = P_[n][1]
# In the blend the travel is not a formula: the pelvis moves by exactly what keeps the paws that are on the ground
# where they are (the mean of them when more than one is down). A trot's planted pair is a diagonal that moves in
# step, so this holds both; easing the speed by the blend factor instead let them slide 5 cm a frame.
step = {}
if NB:
    R_ = {}
    for f in range(N1, N1 + NB + 2):
        put(pose_at(f)); bpy.context.view_layer.update(); R_[f] = paws()
    z0 = {n: min(R_[f][n].z for f in R_) for n in TOES}; last = V
    for f in range(N1, N1 + NB + 1):
        d = [R_[f + 1][n].x - R_[f][n].x for n in TOES if R_[f][n].z < z0[n] + 0.006 and R_[f + 1][n].z < z0[n] + 0.006]
        last = -sum(d) / len(d) if d else last * 0.8; step[f + 1] = last
x = 0.0; prev = {}; xs_ = {}
for f in range(1, TOTAL + 1):
    if 1 < f <= N1: x += V
    elif f > N1 and f in step: x += step[f]
    xs_[f] = x; P_ = pose_at(f)
    for n in bones:
        q = P_[n][1]
        if n in prev and prev[n].dot(q) < 0: q.negate()
        prev[n] = q.copy()
    put(P_, x)
    for n in bones:
        b = rig.pose.bones[n]; b.keyframe_insert("location", frame=f); b.keyframe_insert("rotation_quaternion", frame=f)
scn.frame_start, scn.frame_end = 1, TOTAL; scn.render.fps = 30
# how much the paws slide while they are on the ground, per part of the clip (cm per frame, worst paw)
Q = {}
for f in range(1, TOTAL + 1):
    scn.frame_set(f); Q[f] = paws()
def slide(f0, f1):
    w = 0.0; s = 0.0
    for n in TOES:
        z0 = min(Q[f][n].z for f in range(f0, f1 + 1)); t = 0.0           # the lowest this paw gets in this part = on the ground
        for f in range(f0, f1):
            if Q[f][n].z < z0 + 0.006 and Q[f + 1][n].z < z0 + 0.006: d = abs(Q[f + 1][n].x - Q[f][n].x); w = max(w, d); t += d
        s = max(s, t)
    return w * 100, s * 100
print("CHAIN %s: %d frames = %d of the cycle (%d x %d) + %d blending + %d more of the action | ground speed %.4f m/frame (measured %.4f) | travelled %.2f m" % (
    NAME, TOTAL, N1, NC, CYC, NB, NBF - A0 + 1 - SKIP, V, auto, x))
for lab, f0, f1 in (("cycle", 1, N1), ("blend", N1, N1 + NB + 1), ("action", N1 + NB + 1, TOTAL)):
    w, s = slide(f0, f1); print("CHAIN planted-paw slide in the %-6s: worst %.2f cm in one frame, worst paw %.1f cm in all" % (lab, w, s))
bpy.ops.wm.save_as_mainfile(filepath=out + "/" + NAME + ".blend")
bpy.ops.object.select_all(action="DESELECT"); mesh.select_set(True); rig.select_set(True)
bpy.ops.export_scene.fbx(filepath=out + "/" + NAME + ".fbx", use_selection=True, add_leaf_bones=False, object_types={"ARMATURE", "MESH"},
                         bake_anim=True, bake_anim_use_nla_strips=False, bake_anim_use_all_actions=False)
print("CHAIN DONE")
