# Primates on all fours (monkey), and what differs from the fox

The route is the same as for any quadruped (model, inspect, joints, rig, walk, match). This file is what the first
monkey (Blue_Monkey, a macaque, December 2026) needed on top of it. The biped walk and the rise / drop between the two
are not done yet; see "Not done yet" at the end.

## Model

- A macaque stands palmigrade: palms and soles flat on the ground, fingers forward. `inspect_mesh.py` then reports
  9 ground contacts instead of 4; that is right for flat hands and feet.
- Use the furless body, not the raw generated mesh: Tripo HD gave 1 M triangles and `inspect_mesh.py` did not finish in
  6 minutes. The 60k body from the groom export (`Monkey_Body`) went through in seconds.

## Joints (`build_rig.py`)

Same bone names as the fox, so `walk.py`, `pose_clip.py`, the Unity scripts and MenaProp's character check work
unchanged: `arm` = shoulder-blade top, shoulder, elbow, wrist, knuckles (MCP), fingertip; `leg` = hip, knee, ankle,
ball (MTP), toe tip. The foot bone `leg_*_c` runs heel side to ball: plantigrade, not a hock.

Where the joints went on the monkey (model units, the body is 2 long with the tail):

| Joint | Monkey | Why |
| --- | --- | --- |
| Shoulder-blade top | `[0.34, 0.08, 1.18]` | On the back, not inside the chest |
| Shoulder | `[0.52, 0.20, 0.99]` | First guess 0.88 was low: the upper arm came out 0.35 long against a 0.45 forearm. A macaque's upper arm is at least as long as its forearm. The bones drawn on the reference (`joints2d.py` + `refmatch.py bones`) showed it low in every frame |
| Elbow | `[0.44, 0.21, 0.52]` | Between the point of the elbow (rear-most point of the arm, x 0.372 at z 0.51) and the crease in front; read off a slice of the arm, not by eye |
| `elbow_tip` | `[0.372, 0.51]`, `elbow_r` 0.07 | On the point itself |

Weight options the monkey needed (all optional; the fox and the lion are unchanged by them):

- `arm_front` 0.08 (the fox's -0.05 left the front half of the monkey's upper arm out of the shoulder mask).
- `elbow_blend` 0.05: upper arm / forearm split at the elbow, as `joint_blend` does at the wrist.
- `arm_limit` `{"y_in": [0.10, 0.16], "x_back": [0.22, 0.32], "z_free": 0.68, "smooth": 8, "free_r": 0.11}`.
- `shoulder_helper` `{"r": 0.26, "share": 0.5, "amount": 1.0}` (adds `arm_*_delt`, 34 bones).

Two fixed numbers inside `build_rig.py` were the fox's and are now scaled (same result on fox and lion): the band in
which the upper arm keeps its skin grows with the upper arm's length, and the shoulder-blade mask follows the blade's top
joint instead of the fox's withers height. Without these the monkey's upper arm left its top half to the chest and the
shoulder blade had no skin at all.

### Bone heat fails: weight a proxy and transfer

Bone heat weighted 0 of 30k vertices on the monkey body (37 open edges, 71 non-manifold; filling the holes was not
enough). What worked:

1. A watertight proxy: voxel remesh 0.007, decimate 0.35 (about 50k vertices), saved as the `mesh.blend` that
   `build_rig.py` reads.
2. `build_rig.py` on the proxy (every clean-up runs there).
3. Data Transfer of all vertex groups from proxy to the real body (`POLYINTERP_NEAREST`), limit 4, normalise, parent
   to the armature.
4. Weight smoothing on the real body only around the armpit and shoulder (12 passes, vertex-selection mask). The proxy
   closes the narrow gap between arm and chest, so the inside of the arm comes over with chest weight and jitter; on
   the real mesh arm and chest are separate surfaces again and the smoothing does not mix them.

These steps are scripts in the test folder, not yet in `scripts/`.

## The walk (`walk.py`)

Measured on a locally generated reference (H3, no own clip given as `--ref-video`) with BEN2 masks, `refmatch.py paws`
and Track-On-R points:

- Cycle 28 frames at 24 fps (1.17 s): `cycle_frames` 35 at 30 fps. Duty: hands about 0.5-0.6, feet 0.66.
- Footfall order: the generated monkey walked a LATERAL sequence (hind foot, then the hand on the same side 0.19 of
  a cycle later), although real macaques walk a diagonal one (limb phase about 0.7). The outline cannot tell the two
  apart: the overlap was 0.79 either way. The tracked points showed the near arm 26 cm off, half a cycle out. Match
  the reference, or generate a new one if the diagonal sequence is wanted.
- Long strides: `speed` 1.45 per cycle, hands land as far forward as the nose.
- `body_x` -0.05: the tracked points put trunk, head and tail 5 cm behind ours; after it they sat 2-3 cm away.
- Hands lift off by bending at the wrist (the hand hangs, palm back) while the arm stays fairly straight: stance end
  60 degrees, swing keys from 60 through 95 back to 0, `toe_up` 40 for the fingers. Feet roll heel to toe: hind
  `toe_up` 4 (toes stay flat on the ground while the heel rises), toes curl in the swing.
- `elbow_out` and `scap_slide` (workflow.md, section 7) to keep the elbow under the shoulder and to bring the shoulder
  itself forward with the reach. The monkey: `elbow_out` 30 degrees around lift-off and 25 late in the swing,
  `scap_slide` 0.10, `duty_arm` 0.49, `off_arm` -0.10, `reach` 0.5 (0.8 overshot the wrist target by 3-5 cm).

### Terrestrial quadrupedalism: what the research says and what the monkey uses now

- Primates on the ground walk a diagonal-sequence, diagonal-couplet gait (DSDC): the hand on the same side lands about
  0.55-0.61 of a cycle after the hind foot (baboons, Druelle et al. 2021, J Exp Biol 224 jeb242587; lateral sequence only
  briefly). The generated reference walked a lateral sequence; the monkey now uses DSDC with limb phase 0.58 (touch-downs
  LH 0, RF 0.08, RH 0.5, LF 0.58) and follows the biology, not that clip.
- Large elbow yield: the elbow bends 40-50 degrees in the stance, 90 at the start of the swing. `drop_c` 0.04 with hand duty
  0.55 gives 37-46 in the stance and up to 99 in the swing (it was 14-26: a straight, "stretched" arm).
- Trunk on average a few degrees nose-down (about 3, swinging about 7); hind limbs carry more of the weight (Demes et al.
  1994). Long stance, low stride frequency (about 1.3 Hz), large limb excursions (Larson et al. 2001).
- Backwards and sideways walks (`dir`) on the same base: backwards reverses the touch-down phases (-td), sidesteps keep
  them. Unity, 4 s each with cross-fades: forward 4.85, back 2.71, left 1.85, right 1.78 units straight along the intended
  direction, planted slide 0.00 cm, no frame with nothing planted.
- Wild macaques walk on two legs only in short bouts (carrying, looking over something); long bipedal walking is trained
  (the Japanese performing monkeys of the bipedal studies). Rise, a few steps, drop is the natural use.

Still open on the walk: the shoulder joint travels 27 cm per cycle (blade slide plus swing); with less slide the hand
cannot reach where the reference lands it. At lift-off the wrist is still 16 cm behind the shoulder, so the elbow sits
further back than in the reference for a few frames.

## The run (bound), and turning while running

Made for the P2 monkey (December 2026) against a local H3 clip ("a bounding primate gallop, NOT a walk and NOT a trot",
the two hind feet push as a pair, stretched / gathered body, a moment with all four limbs in the air). What it measured:
cycle 0.55 s (13.1 frames at 24, found as the mask self-overlap peak), hands land 0.24 of a cycle apart, feet about 0.2,
duty about 0.3, planted paws going back 0.26 model units per reference frame. Our clip: 16 frames at 30 fps, 6.39 m/s.

- `scripts/gen_run.py params.json clip.json` writes a `pose_clip.py` clip in which every channel is a function of the cycle
  phase, keyed on every frame: frame N+1 equals frame 1 in value AND speed (no seam to fix afterwards). Planted paws move
  back at one exact speed; a swing is a Hermite curve whose end speeds are that same speed, so touch-down and lift-off have
  no kink. Paw and toe angles are smoothed cyclically (`angle_sigma` frames). Body, spine, neck, head, tail and shoulder blades
  are short Fourier series. `assets/primate/params_monkey_run.json` is the monkey's (`rest_tip` = the rig's `POSE rest` toe tips).
- Fit like this: guess the legs from `refmatch.py paws`, then `fit_pose.py --scap --tracks 4` (body only; tracked legs hop
  between near and far leg in a fast gait), then `scripts/fold_run.py` folds the fitted keys back into two harmonics, then
  search the leg numbers (touch-down phases, stance centre, duty, lift) on the leg overlap plus a price for reach misses,
  and fit the body once more. Overlap went 0.46 -> 0.63 whole, legs 0.19 / 0.15 -> 0.30 / 0.27, tracked points 10 -> 5.6 cm.
- Every swing must start at the angle its stance ended with: toes jumping from 5 to 50 degrees at lift-off was the only
  seam the per-part acceleration test found. Clicks that stay at a contact when the loop start is shifted are motion, not
  the seam: here the elbow and knee snapping straight at full reach; a slightly shorter hind stance and more angle
  smoothing took the worst from 24 to 17 cm/frame2.
- Mirror clip for the other lead: the same params with left and right limb names swapped (`QuadRunR`).

Turning at speed (Demes et al. 2006 J Exp Biol 209:927 on lemurs and patas; Maeta et al. 2025 Front. Neurorobot. on gallop
turns; a 2026 model of speed-dependent turning): fast animals curve instead of pivoting, roll into the curve (the roll is what
makes the inside forelimb lead), and the outside limbs carry most of the load. `assets/primate/MonkeyRunTurn.cs` does this in
Unity: yaw rate at most ground speed / `minRadius` (2.6 m), lean 0.6 x atan(v w / g) up to 18 degrees, bend 0.12 per
degree/second, and the lead changes (QuadRun left lead <-> QuadRunR right lead) only in the flight (0.62-0.70 of the cycle).
In the chase test (ball swinging 80 degrees each way 14 m ahead): 4 lead changes, up to 64 deg/s, planted slide median 0,
90 % 1 cm.

Unity, what else the run needed in the chase (sandbox_primate, December 2026):
- Walk <-> run switches did not drag (into run 90 % 0.6 cm, into walk 0.2 cm, hands and feet): no footfall gate is needed. Measure
  a paw as planted against ITS OWN lowest height in the current gait (or read `QuadrupedRig.legs[i].planted`): a fixed 5 cm
  threshold, or one history shared by both gaits, counted swinging paws and reported 3-34 cm of "slide" that was not there.
- The follow camera's 0.6 s lag is 4 m behind at 6.4 m/s: drop it to 0.15 s while running. A batch film must move the camera
  with `SmoothDamp(..., dt)` itself: `QuadrupedFollowCam` uses `Time.deltaTime`, which means nothing outside Play mode.
- A level: rolling ground 120 m across (the fox kit's `HillHeight` at twice the size), rocks as ground (a MeshCollider of the
  rock's own shape on the ground layer, tops under about 0.6 m: `groundRange` is one hip height) so hands and feet step on them,
  trees as scenery. On a rocky strip: walk 72 steps, 6 on rocks, slide at most 1.3 cm; run 32 steps, 4 on rocks, at most 6.2 cm;
  no toe under the surface. On the hills the planted slide is median 0, 90 % 2.7 cm, worst 15 cm.

Unity: set `QuadrupedRig.keepSpeedInAir` while running. Without it the body stood still for 6 frames a cycle and a paw
dragged 21 cm: the rig learns each paw's standing height from the last 2.5 s, and just after the walk no running paw
counted as down.

## Leaps: over a low log, and onto a big one (copied from the reference)

Two clips, both starting and ending exactly on the run's frame 1, so Unity goes run -> leap -> run at a run cycle's start
with nothing to blend away.

- **Running leap over a low log** (`scripts/leap_gen.py`, `assets/primate/params_monkey_leap.json`): one run cycle in which
  the hands do not land. The far hind foot pushes to its normal lift-off, then a flight of `flight` frames (0.5 s at 6.4 m/s,
  rise 0.4 m), arms reaching (bridge curves from the run's state at lift-off to its state after landing, tangents 0 or the
  paths overshoot by 60 cm), hind legs trailing back (`trail`), the near hand lands, the run goes on. Leap height from
  physics, not from the reference: the H3 reference stepped onto the log first and flew 1.2 s.
- **Log leap, as in the reference** (`scripts/leap_track.py`, `scripts/leaplog_layout.py`): run, onto a 0.53 m log lying
  along the way, crouch, long leap, land on its 0.28 m end, run on. Keys straight from the Track-On points (hips, chest, head,
  near wrist and ankle; the far limbs copy the near ones 2 reference frames later), turned into pose_clip tip targets.
  - The tracker hops between limbs (an ankle that follows the hand): drop every frame where a paw joint is further from the
    joint above it than the limb allows, and fill those in from the good frames.
  - In the stretched flight the generic "paw folds with height" rule made the hands droop and the feet hang: hands straight on,
    feet along the leg line, tail straight back for that stretch (`FLIGHT`).
  - The H3 leap plays slowed (1.2 s in the air for a 0.7 m rise). `LEAP_WARP` 2 over `LEAP_WINDOW` (from where the monkey has
    already slowed to after the landing; a window that starts inside the run speeds the run up to 11 m/s) -> 0.6 s.
  - After the landing the tracks are poor and the far side mirrors the near one, so the hind feet came down on the hands'
    spot ("the legs mix up"): `LEAP_END` hands over to the clean run cycle from the landing.
  - `leaplog_layout.py` writes the body speed per clip frame (m/s, from the planted paws on the log, warped, back to run speed
    with the hand-over, a landing floor) and where the log's parts lie -> `leaplog_layout_monkey.json`.

Unity (`assets/primate/MonkeyChaseDriver.cs`; layers: Obstacle 8 trunks gone round, Low 9 logs leapt, BigLog 10 the log leap's log):
- Leap: at a run cycle's start, a ground-following probe (a flat cast at hip height passes over a log lying downhill) finds a
  log 0.9-4.3 m ahead (the window must cover the 3.4 m a cycle travels, or a log falls between two chances).
- Log leap: the clip can only start at a cycle start, so the log must then lie exactly `leapLogFront` ahead. Scaling the
  approach's speed does NOT fix that (animation and body scale together, the distance per frame stays) and only reads as
  slow motion. What works: up to 25 m before the log, gain or lose up to 0.5 m/s on the run-up while the foot lock holds the
  planted paws (the steps stretch a little). Started 3.8 m from the log against 3.76 wanted.
- During the log leap the rig is OFF and the body moves by the speed table: the rig's own leg IK put the toes in place but
  re-bent elbows, knees and wrists, and the stretched leap read as a crouch. Ground-following is not needed: the log's ground
  is flat.
- Coming back the rig has no memory of where the paws stand: a 12 m/s jump, then 1.8-3.7 m/s for four frames, and locks on
  swinging paws. Hand-over: 0.6 s with the body at run speed moved by the driver and the foot lock off, then the rig again.
- **Test films lie unless the skin is recomputed.** Many `Camera.Render()` calls inside one editor command keep the skinned
  mesh at the pose of the first one (bones right, picture wrong). `SkinnedMeshRenderer.forceMatrixRecalculationPerRender = true`
  on every skinned mesh of the scene before filming. Measure from bones, look at films only with this on.

## Climbing a trunk (`gen_run.py` + `wrap_from_pose.py`)

The climb is a walk on the trunk's surface: forward = up the trunk, the ground plane = the bark, so `gen_run.py` / `pose_clip.py`
make it and Unity turns the monkey so `transform.up` is the trunk's normal (the rig then treats the bark as ground).
Params `assets/primate/params_climb.json` (N 32 @ 30 fps, 1.3 m/s, measured from the H3 reference's tracks).

- Measure first: from the tracks, hips ~0.85 m off the line the hands grip, chest leans ~7 deg in, wrist reaches up to 1 m
  above the chest, feet 0.3 m under the hips. Eyeballing the sheet gave a body hugging the bark; the user wanted the reference.
- `sink` (per limb, gen_run): the paw grips below the ground plane, round the trunk's side (0.18-0.2 m for a 0.3 m trunk).
- `in`: negative now spreads the paws out. pose_clip used to `copysign` the value, so a negative `in` still pulled the paws in
  and the feet crossed (left foot on the right side). Fixed; the fox clips' negative values were flipped so they stay the same.
- Head: in the wall frame "nose up" turns the head away from the bark; `neck`/`head` positive (~+20..28) makes it look at the trunk.
- Hands and feet: let the user pose one gripping frame by hand (`AYARLA_climb.blend`, the rig turned onto a trunk) and copy the
  paw orientations and finger / toe curl from it with `wrap_from_pose.py` (full while the paw is on the bark, 30 % in the air).
  Guessing the roll / yaw by numbers (`wrap_paws.py`) turned the wrists backwards. Then `twist_hands.py -45` (palms to the
  trunk) and line the hand up with the forearm ("bilekle paralel, düz"): the rest hand is bent 90 deg, so zero rotation is not straight.
- A straight wrist pinched the mesh: the forearm -> hand weight change was too narrow. `fix_wrist_weights.py` re-splits
  arm_X_b / arm_X_c over a +-5 cm smoothstep band at the wrist (done on rig_p2w.blend; old one kept as rig_p2w_before_wrist.blend).
- Check it with `wall_render.py` (back, quarter and side views on a cylinder); a side view alone hides crossed feet.
- Fingers and toes: one shared digit chain made spiral fingers. `add_digit_bones.py` adds a 3-bone chain per finger / toe
  (`{arm|leg}_{side}_f1..f4_a/b/c`) and a thumb / hallux (`_f0_a/b`); centre lines come from the mesh (k-means on the tips,
  PCA for the thumb) and each vertex goes to the nearest line (3.5 cm body, 6 cm fur). `straight_wrists.py` lines the hand up
  with the forearm. `make_climb_monkey.sh` runs the whole climb (gen_run, pose_clip, wrap_from_pose, twist -45, straight wrists, FBX).

### Climbing in Unity (`assets/primate/MonkeyTrunkGrip.cs`, `ClimbableTree.cs`)

- `ClimbableTree` on a tree prefab measures its trunk from the mesh: height slices, centre + radius per slice, tracked from a
  seed above the roots both ways. Sample the mesh's EDGES too: a plain cylinder or a low-poly trunk has vertices only at its
  ends, every middle slice was empty and the trunk line collapsed to one point (the monkey "jumped" 4 m up when it got on).
  The axis is averaged over +-4 slices and leans at most 45 deg: a root flare tipped the bottom slice almost flat.
- `MonkeyTrunkGrip` (after the pose): paws mapped in surface coordinates onto a trunk of any radius. Thin trunk: keep the
  paw's angle round the trunk (wraps). Thick trunk: keep about the clip's ARC (x1.2): keeping the angle on a 1.2 m trunk put
  the paws 3x further round and the arms were stretched to 2x their length (155 frames past full reach -> 22).
  Held paws lock in the world and slide 0.3 s away when they let go; air paws are mapped too (no blend between two far places);
  hold weight eases (SmoothDamp). These took the paw pops on the tree from 216 to 67 a film, worst 38 -> 16 cm.
- Read which way each palm faces from the skin's BIND POSES, never from the pose Init is called in: called on a walk frame
  it flipped the left hand.
- Forearm "jelly": `arm_*_twist` hangs from the upper arm and Blender aims it at the wrist with a Damped Track. Unity has no
  constraints and the clips do not key it, so half the forearm bent with the upper arm (112 deg off). `MonkeyTwistFix` aims
  it every frame, last (rest direction from the bind poses).

### The wild monkey (`assets/primate/MonkeyWild.cs`, `MonkeyBodyDynamics.cs`)

Not player-driven: rests in a tree, climbs down, wanders, stops, walks back and climbs up. Finds `ClimbableTree`s by itself.
- Walking: a NavMesh, baked at start around the tree from colliders if the level has none (agent climb 0.45 m: the glade
  bridge's stairs are 39 cm; 30 cm cut the bridge off). Move the body ALONG the path corners (a free-steered body was pushed
  back onto the mesh edge every frame and stuck at the roots). Ground height: cast down from just above the NavMesh, never
  from 3 m up (a low branch became "ground"). Water by name is not walkable. QuadrupedRig while walking (paws on rocks).
- `MonkeyBodyDynamics`: hip spring against acceleration, spine follow-through, steady head, step weight (each landing paw
  dips the hips and rolls hips / chest), verlet tail. Apply it before paws are placed; the TAIL last, after QuadrupedRig /
  grip (the rig lowered the body onto slopes after the tail was solved and dragged its base into the ground).
- Climbing down ends on the ground found at the trunk (not the trunk line's bottom, which runs on under the roots), with
  the tree's own colliders ignored (its root flare stopped the descent 3 m up).

### Getting on the trunk: a clip matched to the reference (`make_mount_keys.py` ... `extend_into_climb.py`)

The user rejected every Unity-side mount (a leap, a rise + grab, IK onto tracked targets): "matchlemiyo". What worked is the
one-off-action route of the workflow, with tracks:
1. H3 reference (`climb/ref/p_mount_leap.txt`): the model did not leap; it walked in, sat back, rose, put its hands on the bark
   at 1.83 m, feet up at 0.79 m, hung, climbed. Flip it to face left, BEN3 masks, `refmatch calib` (pxm by HEIGHT: 0.937 IoU).
2. The H3 camera PANS (~110 px). Measure the pan from the trunk's edge (and check it against the planted foot / holding hand),
   shift frames, masks and tracks by it (`ref_s`, `masks_s`, `tracks_side_s.json`). BEN3 kept the trunk in the masks: cut the
   columns the trunk fills in the top band (`masks_st`), or the overlap reads 0.26 for a good pose.
3. Track-On-R (60 points, 97 %). `rest_offsets.py`: tracked skin points sit < 5 cm from their joints here, so they are joints.
4. `make_mount_keys.py`: a key every 4 reference frames from the pan-free tracks (body x / z / pitch from hips -> chest; hands
   flat on the ground, along the forearm while reaching, up the bark while holding; feet planted, then on the bark).
5. `fit_pose.py --legs --scap --lam 0.3 --passes 2 --tracks 4 --first-free`: trunk 4.9 -> 1.9 cm, legs 4.1 -> 2.1, head
   9.2 -> 2.9, arm 7.5 -> 3.6, tail 7.3 -> 6.1 (track_check medians); overlap 0.68.
6. Hands / feet on the bark: `grip_from_climb.py` (the approved climb grip, paw + digits local to the limb, eased in over 14
   frames: 6 turned the hand 30 deg in a frame), `on_bark.py ... arm` / `... leg` (fingers / toes up the bark, palm / sole to the
   trunk's axis; choose the palm side ONCE per side, a per-frame choice flipped the foot 111 deg), `smooth_arms.py` (Gaussian
   on the limb rotations where the elbow flipped: the reach went through full extension, 32 deg in one frame -> 12),
   `digits_out_of_bark.py` (turn digits out of the cylinder; feet eased 8 cm out over 20 frames, at once it clicked 45 deg).
7. Render with the trunk (`render_clip.py` now keeps objects named `Trunk*` / `Ref*`). Put it where the masks say: the first
   guess was 30 cm too far and too thick and the user read the monkey as "far from the tree".
8. `extend_into_climb.py`: end the clip by blending (world space, in Blender) into the climb clip placed on the trunk as Unity
   places it (clip +X up, +Z out, root on the bark), picking the climb frame by hands, then hips and feet. With TRIM / PACE the
   hang is cut and the climb is already moving during the blend (the user: "beklemeden"). It writes the climb time and root
   height Unity continues from. Every Unity-side hand-over failed: the climb clip never has the hands 1 m above the hips.
9. Unity (`MonkeyWild`, MountStyle.Clip): walk to where the clip's first frame stands, play it with rig / grip / dynamics off,
   the clip's bark on the real bark; ease in from the CURRENT pose over 0.8 s (0.3 s snapped "oturup yukari bakma"); walking
   to the tree it looks up at the trunk from 4 m (QuadrupedRig gaze), so the clip's head-up is not a jump.

### Getting off the trunk: a dismount clip matched to the reference (`start_on_trunk.py` ... `grip_until.py`)

Same route as the mount, with what went wrong on the way:
1. The start picture decides the first frame. H3 pins the start image as frame 1: from the standing `start_side.png` it
   started on the ground and teleported onto the trunk (3 of 5 takes), or kept its feet on the floor; a prompt with "never
   go behind / never pan" did not help (the user: "kotu prompt veriyosun"). `start_on_trunk.py`: OUR monkey in the climb
   clip's grip pose on the left of a plain cylinder, 1.8 m up, grey clay, wide fixed orthographic view with a floor strip.
   Prompt (`climb/ref/p_dismount4.txt`): the motion step by step, positive sentences only. All 3 seeds climbed down in view.
   This is a picture, not a `--ref-video`: the rule against passing our own clip stands.
2. Because frame 1 IS that render, its camera is known exactly (9 m across, trunk centre and floor to the pixel): no
   calibration guess for the climbing part. The walk at the end never stands still, so `refmatch calib` there got 0.56.
3. Tracks: points picked on the walking rest pose (`track_points.py --frame <walk>`) are on the side the camera sees while
   walking and are hidden the whole climb (31 %). `climb_points.py` picks them on the climb pose of frame 1 in that known
   camera instead (90 %+ until the monkey turns at the bottom); merge both sets (`c_` / `w_` names) into one tracks file.
4. On the trunk the monkey faces the trunk the other way round from the mount, and at the bottom it turns 180 degrees
   to walk away: a side-view fit has x / z / pitch only. Mirror frames, masks and tracks so the climb matches the mount's
   frame (trunk centre +0.49, radius 0.31), and END the clip crouched at the trunk (ref 105 -> 146): the walk does the turn.
5. First guess `make_dismount_keys.py`: the mount fit run backwards and retimed, the body raised by the tracked lumbar.
   Then `fit_pose.py --legs --scap --lam 0.3 --passes 2 --tracks 8`. Overlap 0.41 -> 0.66; by hand from the reference:
   - legs (`legs_from_ref.py`): the near foot follows its tracked ankle (bark until it steps down, then the floor); the far
     leg keeps its knee up on the bark a few frames longer. Try both stepping orders and keep each leg from the better one.
   - arms: the mount's wrap-round hands (x 0.4 - 0.8, behind the trunk) read as an arm stuck out sideways; on the way down
     the near hand holds high on the bark face (x 0.22) and the far one lower, then both slide down the bark face.
   - final: overlap 0.73, trunk 2.6 cm, near arm 4 cm, near leg 5 cm, tracked points 5.3 cm. The head stays 10 cm off in
     every pose (the H3 head's shape); the far arm / leg tracks are unreliable (hidden behind the body).
6. Bake on `rig/rig_p2w.blend` (the P2 rig with digit bones), NOT `run/clips/rest.blend` (39 bones, no digits: the grip
   scripts failed on `arm_left_f1_a`). Same mesh, so the fit carries over.
7. Grip, the mount's scripts run backwards in time: `grip_until.py` (climb grip from frame 1, let go over 10 frames ending
   at the hands' / feet's release), `on_bark_until.py` (arm, then leg), `smooth_arms.py` 1-52 sigma 2.5 for arm AND leg
   (`paw_jerk.py` showed 0.34 m/frame^2 hand jumps where a key target moved a metre in 4 frames), `digits_out_of_bark.py`.
   Planted feet: toes at x <= -0.06, or they are inside the cylinder's foot (13.6 cm).
8. Unity (`MonkeyWild.dismountClip`, same trunk placement as the mount clip): on climbing down, the clip starts when the
   climb's hips come down to where the clip's frame 0 has them. Blend in and out in the WORLD (every bone under the hips
   + the hips' place): the climb's root is up the trunk and turned up it, the clip's root on the ground, so a local blend
   whirled the body. Never touch `LionRig` (no keys in any clip: a blended turn on it stayed and the monkey lay on the ground
   for the rest of the clip and the next mount). A frame where a clip is sampled only to measure is still drawn: put the
   pose back (a one-frame 1.8 m jump into the walk; a one-frame flash of the clip at the top of the climb-down).

### Clicks on the trunk (`PAWPOPS` in `MonkeyWildFilm`)

- At every change of state on the trunk (mount -> climb, climb -> rest, rest -> climb down) the grip reset or came on at
  once and the paws jumped to their new holds (1.1 m). `treeSwitchBlend` 0.5 s: the pose before the change eases into the
  new one in the world, and the grip weight comes on over the same time. Not when the monkey is first put on the tree.
- Mid-climb (28 cm, the hand reaching up): a paw that took hold while still sliding off its last hold jumped to the clip's
  path. It now takes hold where it is in the slide. A longer release slide alone did nothing; turning the locks off
  (`-nolock`) showed where it came from.
- After both: worst 9 cm climbing, 12 cm climbing down and resting, 16.5 cm at the dismount clip's end (hands landing).

### Out on a branch (`ClimbableTree` branches, `MonkeyWild` BranchLand / BranchWalk / BranchLeave, `turn_p2.fbx`)

The user rejected every hand-made move here too (four versions of stepping onto the branch, three of turning round on it:
"begenmedim", "hic gercekci degil", "cok garip") and took the reference-matched clips at once. Do not script a transition.
- **Branches from the mesh** (`ClimbableTree.FitBranches`): bark points further than the trunk's radius + 0.3 m from its line, in
  0.2 m cells; touching cells are one branch, its main axis (covariance) is its way out, slices along it give centre + radius;
  the longest run that is thick enough and under 45 degrees (slope over THREE slices: one noisy slice threw whole branches
  out) and starts within 1.6 m of the trunk. Following a branch outwards from an azimuth bin failed (the mean of a rising
  branch sits above it). Works on one of the left hero tree's branches; and on the right tree's big one (see the leaning-trunk note
  below); not yet the left tree's other branch.
- **Getting on = the DISMOUNT clip with the branch's top as its ground**, from 0.4 s into it: it climbs past the branch on its
  side (`SteerRoundBranches`: 55 degrees round, never up or down through a branch), comes back over it once its feet are
  clear, and when its hips are where the clip has them it steps down onto the branch holding the trunk, lets go, crouches.
  **Leaving = the MOUNT clip from the branch**, then on up to the rest spot. Place both clips on the BRANCH's own line where
  it meets the trunk's radius (from the trunk's axis the monkey landed beside the ridge: 64 cm).
- **Walking on it**: the walk clip + QuadrupedRig with its ground casts OFF (they found the limbs above and the hand reached
  1.2 m up); paw height from the branch line, each paw 60 % in towards the ridge and on the round top, never past the tip, all
  eased in; fingers and toes wrap (`MonkeyTrunkGrip.WrapPaw`, any cylinder); it stops 0.95 m short of the tip (the hands are
  0.6 m ahead of the root); standing still all four paws go down (the walk stops mid-step with an arm out). Elbows back and
  knees forward by a pole in the IK, arms never past 95 % - and take "outwards" from where the limb IS, not from its name:
  the model is mirrored in Unity and the joints were pushed inwards (limbs crossing, 51 frames).
- **Turning round = a clip fitted to an H3 reference** (`start_on_branch.py` start picture, `p_turn.txt`; all three seeds kept the
  camera still and turned on the spot, away from the camera, then on round: use the first half turn). The camera is the start
  render's, exact (rest overlap 0.93). Two track sets, before the turn (rest pose) and after (`turn_points.py`: the rest pose
  yawed 180, slid to where it overlaps the mask). `pose_clip.py` already had pelvis / chest yaw (`side`); `fit_pose.py` now
  poses it as keyed (plus limb `in`, `look`, `tail_yaw`) and fits the rest. `make_turn_keys.py`: yaw read off the frames,
  then its timing searched against the tracks (4 frames later was best); `look` = the head against the chest (without it the
  head undoes the chest's yaw and faces the old way); the tail's yaw 6 frames behind; hands in TWO steps (under the body,
  then out the new side: in one the hand was 1.2 m from its shoulder); mid-turn the body lies ACROSS the branch, so the hips
  go 0.45 m to one side and 0.12 m down or the hands cannot reach. Overlap 0.69, tracks 6.3 cm.
  In Unity: head back to the front before the clip starts (from a sideways look it whipped 16 degrees a frame), leave the clip
  where the turn ends and walk on at once (the user: "dondukten sonra duraklamasa"), and switch the hand-made pivot OFF when
  the clip is there (it ran while the clip waited: 68 degrees a frame, the root 1.1 m off).
- **A leaning or thick trunk** (the right hero tree): the trunk fit followed a root and then one flank (radius 0.2 on a 0.8 m
  trunk). Seed it at the NARROWEST slice between 25 % and 55 % of the height, fit a circle to each slice's points (least
  squares, two passes), and going up never let the radius grow. Pick the LONGEST walkable branch (a random pick took a short
  steep one it could never line up with). Where there is not enough trunk above the branch for the landing clip
  (`brWalkOn`: landing hips height within 1 m of the trunk top) it works round to the branch's side from the start of the climb
  and WALKS from the trunk onto the branch (`WalkOntoBranch`, a short world-space ease with a settle hold: walking through
  the ease jumped the paws 57 cm). That hand-over still pops one arm 35 cm and turns the head 17 degrees a frame.
  A comment added in the middle of a line swallowed the `Enter(...)` after it and the monkey hung on the trunk: put the
  comment at the END of the line.
- Tests: `MonkeyRefSideFilm -branch [-close]` (straight trunk + level branch, JERK / HEADTURN lines), `MonkeyWildFilm -nocrown
  -long -climbup [-right] [-branchalways] [-scenecam]` (the real tree, crowns hidden; right hero tree; a branch every climb; the level's own camera), `TreeProbe` (branches marked on the trees).

## Look at the shoulder up close

The overlap number and the tracked points both said the shoulder was fine while the user saw a web under the armpit,
a creased chest and a blotchy inner biceps. Render the shoulder close (side, three-quarter, and from the front-left
low, which shows the inside of the arm) at the frames where the arm is furthest forward and furthest back, and colour
each bone's weight on its own (a heat map per bone). Each fault above showed in one of those pictures first.

## Not done yet

Biped walk, rise and drop clips; Unity (`QuadrupedRig` counts a hand as planted when it is at its
lowest of the last 2.5 s, so a hand held up while standing would lock in the air; the helper bone `arm_*_delt` is
keyed in the clip and does not follow run-time corrections).
