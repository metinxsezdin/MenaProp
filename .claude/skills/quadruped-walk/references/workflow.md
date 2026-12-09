# Workflow: rig, walk, match

`B` is Blender headless: `"<blender>" --background --factory-startup --python`. `S` is this skill's `scripts`
folder, `W` a scratch work folder, `PY` a Python with Pillow and numpy.

Contents: 1 reference frames, 2 inspect, 3 joints, 4 rig, 5 camera, 6 gait, 7 walk, 8 match loop, 9 videos.

## 1. Reference frames

```bash
ffmpeg -i ref.mp4 W/ref/%04d.png
```

Note the clip's frame rate and which frame is a clean stand (usually the first). If the animal faces right, flip the
clip (`-vf hflip`) so it faces left: the scripts assume the nose is on the left.

## 2. Inspect the model

```bash
B S/inspect_mesh.py -- model.fbx W
```

Pass every CHECK (see `model.md`), look at `W/view_*.jpg` and `W/head_*.jpg`. Keep the PROF lines for the next step.
A `.glb` comes with its vertices split along UV seams and hard edges; bone heat then finds no solution and `build_rig.py`
weights nothing (the fox exported to `.glb`: 0 of 26218 vertices, then a crash). `inspect_mesh.py` welds them back (a
`CHECK welded` line says how many; the fox: 153, then all 26065 weighted).

## 3. Joints JSON

Copy `assets/joints_lion_example.json` and move the points. Coordinates are model units (x forward, y left, z up).
One side only; the builder mirrors it.

| Key | Points | Where |
| --- | --- | --- |
| `spine` | 5 x [x, z] | hips head, hips tail, then the tails of spine_a, b, c. A few cm under the back line, not mid-body |
| `neck` | 2 or more x [x, z] | (mid-neck points,) head base, nose-side end of the head |
| `neck_base` | [x, z] | where the neck leaves the trunk (optional, see below) |
| `tail` | 6 x [x, z] | along the tail's centre from root to tip |
| `arm` | 6 x [x, y, z] | shoulder-blade top, point of shoulder, elbow, wrist, paw ball, toe tip |
| `leg` | 5 x [x, y, z] | hip, knee, hock, paw ball, toe tip |

Where the joints really are (each of these was wrong once):

- **Elbow**: inside the leg, about 4-5 cm in front of the sharp point of the elbow, at the chest underline. Put on
  the point itself, the forearm bone runs along the back edge of the leg. Give the sharp point separately as
  `elbow_tip` so it is bound to the forearm.
- **Wrist**: do not guess it from the standing leg, which is a straight column there. Find a reference frame where
  the front leg is folded (lifted in a walk, tucked in a jump) and see where it bends: measure the part that hangs
  below the bend against the forearm above it, and put the joint at that share of the standing leg. On the fox the
  bend is right above the paw (z 0.12 with the paw's top at 0.08 and the elbow at 0.50, about a quarter of the elbow's
  height); it had been put at 0.20 by the lion's rule of thumb ("40 % of the elbow's height") and the user saw it at
  once: "the wrists are far too high, they belong just above the paw". Moving it raised the front-leg overlap of the
  walk from 0.643 to 0.664 and of the trot from 0.560 to 0.570 with no other change. The lion's 0.40 was never
  checked this way; check it before reusing.
- **Point of shoulder**: just in front of the leg, a little above the chest underline.
- **Paw ball** (front and hind): where the paw meets the leg, not the middle of the paw pad. x = the middle of the
  leg column just above the paw, z = the top of the paw (5-8 cm). The toe bone must carry the whole paw, because a
  lifted paw hangs from this joint as one piece.
- **Hock**: the rear-most point low on the hind leg, in the PROF H lines. On the lion 0.23, not 0.265: 4 cm too
  high made the paw bone too long and the whole hind leg miss the reference.
- **Knee**: front of the thigh where it meets the belly line.
- **Toes**: along the paw. If the paws turn out, so do the toe bones.
- **Neck**: with two `neck` points and no `neck_base` it is one bone from the end of the spine, at the top of the
  withers, to the skull. That is enough for a walk's nod and wrong for anything that lowers the head: it hinges on
  the back line, the nape stretches like dough, mane and throat fold into the chest, and the head swings down and back
  under the chest instead of reaching forward. Give `neck_base` (on the neck's centre line where it leaves the trunk:
  a little in front of the shoulder-blade top and about a third of the chest's depth below the withers; fox
  `[0.42, 0.72]` with the withers at z 0.90) and one or two mid-neck points before the head base (fox: two, evenly
  spaced, three neck bones). The scripts share a "neck" angle equally between the bones, so clips and walk parameters
  do not change. Fox, same pounce clip refitted: nape no longer stretched, tracked head points 12 -> 6 cm from ours
  while sniffing, overlap 0.847 -> 0.853; walk 0.841 -> 0.846 and trot 0.827 -> 0.832 with their old parameters.

Weight options in the same file (leave them as in the example unless a picture says otherwise):
`arm_masks` (shoulder muscle follows the upper arm), `arm_front` (how far forward that reaches; -0.05 keeps it behind
the point of shoulder), `elbow_tip`, `elbow_r`, `elbow_w`, `mask_soft`, `smooth_regions`.

`spatial_smooth` (`[{"x": [0.18, 0.64], "z": [0.50, 1.15], "r": 0.05, "repeat": 2}]`): a generated mesh is often
several shells pushed into each other - mane tufts over the neck, a ruff lying on the back. Weight smoothing runs
along edges and never crosses from one shell to the one under it, so when the neck bends the ruff's edge lifts off and
a hole opens. Inside the box this gives every vertex the average weights of all vertices within `r` metres, whichever
shell they are on. Use it over the neck and mane of any furred animal, but keep the box ABOVE the shoulder joint: with
the box reaching down over the upper arm, the mane's neck weights leaked into the arm and a hole opened at the shoulder
when the leg folded (fox: box from z 0.50 -> hole, from z 0.60 -> none).

`skull_rigid` (on unless set to `false`): the skull is bone and must not bend. After all the smoothing the head's own
vertices carry neck weight (fox: ears 46-76 % head, the rest the last neck bone); the builder ends by giving everything
in front of the skull-base joint to the head bone alone, with a 10 cm fade behind it (`skull_blend`) whose fur shells
are averaged by distance so that the cheek tufts do not tear. Check with a hard pose: head 45 degrees down and 30 to
the side against a still neck - the ears must keep their shape.

`joint_blend` (`0.03`): the wrist and the hock bend at one place. After the smoothing passes the forearm's weights
fade into the paw bone's over 12 cm of a leg that is 4 cm thick, and a wrist folded 70 degrees turns the lower leg
into a curved hose. This re-splits the two bones' weight by distance from the joint itself, over +- that many metres.
Walk and trot scores do not change with it; any action that folds a leg needs it.

For a long arm that swings wide (primates; `references/primate.md` has the monkey's values). All optional, and a rig
built without them is the same as before:

- `elbow_blend` (`0.05`): the same re-split at the elbow, between upper arm and forearm. `elbow_tip` stays with the
  forearm. Without it the bent elbow went soft with a spike behind.
- `arm_limit` (`{"y_in": [a, b], "x_back": [a, b], "z_free": z, "smooth": n, "free_r": r}`): above the armpit (`z_free`)
  the upper arm's weight fades out towards the middle of the chest (`y_in`, signed, so a vertex just across the middle
  line loses this side's arm) and behind the arm onto the ribs (`x_back`); below it, within `free_r` of the upper-arm
  bone, the arm hangs free and all trunk weight there goes to the upper arm. Then the arm / chest and blade / chest shares
  are averaged with their neighbours `smooth` times around the shoulder. The monkey's left upper arm held a strip down
  the breastbone and a lobe on the ribs: the chest creased whenever the arm reached forward. Too close a `x_back` cuts
  into the back of the arm itself and leaves a step there.
- `shoulder_helper` (`{"r": 0.26, "share": 0.5, "amount": 1.0}`): a helper bone `arm_<side>_delt` per shoulder, with the
  upper arm's head, direction and roll, child of the shoulder blade, turning `share` of the upper arm's turn (a Copy
  Rotation constraint that `walk.py` and `pose_clip.py` bake into keys). Within `r` of the shoulder joint, `amount` of
  the skin shared between upper arm and chest / blade moves to it, so the blend zone turns half way as a bone instead of
  being a straight mix of two bones. The monkey's front shoulder and inner biceps went blotchy whenever the arm swung out;
  with the helper much less. Unity: the helper is keyed in the clip and does not follow run-time IK corrections.

Two numbers that were fixed for the fox now scale with the joints (fox and lion give the same weights as before): the
band in which the upper arm keeps its skin (4-18 cm above the elbow, now at least 0.19-0.86 of the upper arm's length;
the monkey's upper arm is 0.46 and lost its top half to the chest), and the top of the shoulder-blade mask (z 0.86-0.93,
now following the blade's top joint; the monkey's blade at 1.18 had no skin at all).

**Look at the weights, one bone at a time.** A picture coloured by dominant bone hides a 15 % share. Colour each bone's
weight on its own (shoulder blade, upper arm, `spine_c`) in side, front and top views; the strip on the breastbone and
the lobe on the ribs were obvious only there.

**When bone heat weights nothing** (a generated mesh with open edges or non-manifold parts: "Bone Heat Weighting:
failed to find solution", 0 vertices weighted), weight a watertight proxy (voxel remesh, decimate) with `build_rig.py`
and transfer the vertex groups to the real mesh (Data Transfer, nearest face interpolated), then smooth the weights on
the real mesh around the armpit: the proxy closes narrow gaps like the armpit, so the inside of the arm arrives with
chest weight. `references/primate.md` has the numbers.

- **The upper arm is about as long as the forearm** in a dog or a fox (general anatomy, not measured here). The fox's was
  0.17 against 0.38 for months: the elbow was nearly right (the corner behind the leg, at the height of the chest's
  underside; the joint sits 3 cm in front of that corner) but the SHOULDER was 5 cm too low and too far back. Standing and
  walking hide it. A folded leg shows it: the elbow cannot get where it belongs and the skin crumples. Put the shoulder in
  the bulge at the front edge of the shoulder muscle (fox 0.52, 0.685; elbow 0.365, 0.475; upper arm 0.26).
- `chest_split` `[-0.26, 0.24]`: the breast belongs to the ribcage. Bone heat gave the ruff to the neck bones right down to
  between the legs, so a lowered head pulled the chest in ("the chest shrinks"). A narrow split (-0.02, 0.18) makes a crease
  across the ruff when it sits; wide is right. Colour the weights by bone and LOOK: both faults were obvious in one picture.

- `trunk_split` 0.09, `tail_split` 0.05, `belly_free` `[0.03, 0.10, 0.48]`: the last clean-up. Bone heat shares weight by distance,
  and the spine runs along the back, so the belly got a blurred mixture, the rump hung on the first spine bone instead of the
  pelvis and the tail was blotches of three bones. The splits share the trunk's and the tail's weight out again by the place
  ALONG the body; `belly_free` takes thigh and shin weight off the middle of the belly, ahead of the hip joint only.
- Run the tail's bones through the MIDDLE of the tail. The fox's lay 5-8 cm above it (read off the top line): slice the tail
  square to its own line, take the middle of each slice, repeat. A bone off the middle swings the tail instead of bending it.

- `tail_helpers` 2, and the tail's root joint at the TOP line of the rump (fox `[-0.42, 0.84]`;
  in the side view, where the tail leaves the back). A sitting animal's tail turns well over 100 degrees at its root. In one joint, in
  the middle of a tail 30 cm thick, the skin is pinched to a stalk whatever the weights are; three joints 8 cm apart hold it.
  The clip scripts share `tail_a`'s angle over `tail_r1`, `tail_r2` and `tail_a`, so clips need no change.
- `lay_tail.py` solves all tail bones together, spreads the turn, keeps out of the ground and the rump, and makes each key go on
  from the last one (`--from` for a clip that starts where another ended). Look at the frames BETWEEN the keys as well.

## 4. Build the rig

```bash
B S/build_rig.py -- W/mesh.blend W/joints.json W rig
```

Look at `rig_bones_side.jpg`, `rig_bones_top.jpg` (bones over the x-ray mesh) and `rig_pose_side.jpg` (a test pose).
"unweighted" must be 0.

What the builder does after Blender's automatic weights, and why:

- Fills vertices bone heat skipped (loose whiskers, tufts) from the nearest weighted vertex.
- Takes the mane and chest away from the shoulder-blade and upper-arm bones and gives them to the spine. Bone heat
  hands the whole mane to the nearest bone, and it then swings with every step.
- Stops a left limb pulling the right side.
- Gives the shoulder and triceps muscle on the side of the chest back to the upper arm, softly. Cutting the upper
  arm too hard makes the leg hinge out of a frozen chest.
- Binds the point of the elbow to the forearm, or it stays behind as a spike.
- Smooths only around shoulder / elbow and hip / knee.

## 5. Calibrate the camera

```bash
PY S/refmatch.py calib W/ref <stand_frame> W/calib.json --mesh-height <z size from inspect>   # add --diff on a mid-grey backdrop
B  S/match_cam.py -- W/rig.blend W/rest W/calib.json
PY S/refmatch.py iou W/ref W/rest W/calib.json 1
```

`calib` writes `start` = 0; if the stand frame is not the first, set `start` to it for this check. Set `ref_fps` to
the clip's frame rate. Above 0.90: go on. Below: nudge `pxm`, `nose_px`, `ground_py` in `calib.json`.

If the model was NOT generated from the reference, proportions differ: align on the legs (midpoint of the paws), not
on the nose, and expect head and tail not to overlap.

On a mid-grey backdrop the lit parts of the animal are brighter than the backdrop and the plain "darker than" mask
loses half the body: `--diff` (it writes `"mode": "diff"`, `"dark": 10` into the calibration) counts anything that
differs and fills the holes. A light backdrop needs neither.

**Masks.** If BEN2 is on the machine (MenaProp's cut-out feature installs it), run `ref_masks.py` once and put
`"masks"` in the calibration: it gives the outline itself, with no shadow, no holes and whole paws, at any backdrop.
The thresholds above are the fallback, and each of them costs something (a sliver under the paws, an eaten toe).
BEN3 (`ref_masks.py --ben3 <folder with ben3.py and ben3.pth>`, Hugging Face PramaLLC/BEN3, 464 MB; a Python with torch and
transformers) gives the same outline (0.987 overlap with BEN2 on the monkey's rise clip) about seven times faster: 192 frames
in 49 s with both passes, against BEN2's 1.4 frames a second. Download it only with the user's go-ahead.

## 6. Read the gait from the reference

```bash
PY S/refmatch.py paws W/ref W/calib.json <first> <last> 2
```

Each bracket is a paw on the ground, in model x. Follow each one through the frames:

- appears = touch-down, disappears = lift-off;
- **cycle** = frames between two touch-downs of the same paw;
- **duty** = planted frames / cycle (lion: front 0.68, hind 0.74);
- **swing_mid** per leg = middle of its air time, as a share of the cycle, with the near front leg as 0;
- **speed** = how far a planted paw moves per frame x cycle; **stride** = speed x duty;
- **off** = centre of the planted travel minus the standing paw position.

Near paws are reliable. Far paws show late and narrow because of perspective: check their phase against the overlay
(the lion's far hind had to move 0.05 earlier than measured). Which paw is near: the wider segment, and in the
picture the leg that covers the other.

Set `start` in `calib.json` to the reference frame where the near front leg is mid-swing; that is our frame 1.

A paw that appears exactly where and when another one disappears is a hind paw stepping into the front paw's print
(the fox did this): read it as two paws, not as one very long stance.

Expect a lateral sequence in walking cats: hind lands, the front on the same side lands about 0.2 of a cycle later.

Do not trust one reading of `paws`. After the first bake run `paws` on OUR matched render too and list the two side
by side, frame by frame: a wrong touch-down shows at once as a segment that exists in one column and not the other.
(On the fox's trot a narrow segment left by a front paw lifting off was read as the hind paw landing, two frames
early; the side-by-side list showed it.)

### Other gaits: the trot

Same tools, different numbers. In a trot the diagonal pairs move together (near front with far hind). Which is near:
crop two or three frames where the legs cross and see which leg covers the other; segment width did not tell on the
fox's trot clip. From the silhouette alone a trot and a pace (same-side pairs) look identical, so this check decides
the gait. The fox's trot: cycle 0.98 s, duty 0.60 front and 0.62 hind, the hind paw lands two frames after its
diagonal front paw, body 1-2 cm lower than in the walk and 2 cm further forward over the paws, back bobbing 2-3 cm
twice a cycle, tail carried higher. `assets/params_fox_trot_reference_match.json` is the set that matched.

### The gallop: keyed frame by frame

`walk.py` cannot make it: a gallop gathers and stretches the whole body once a cycle and its four paws land at uneven
times. It is a `pose_clip.py` clip (`assets/clip_fox_gallop.json`), three cycles long so that the middle one loops.

1. **The reference.** Ask for it hard. "Gallop in place" gave a fast trot with a flat back (MiniMax H3, unusable). What
   worked (Kling 4.0, 720p, 8 s): "sprinting at full gallop like a greyhound, NOT a trot, the two hind legs push as a pair,
   the two front legs reach as a pair", and both airborne poses described (gathered, back round / stretched, back hollow).
   LOOK at the clip before using it. Its four panels were not in step with each other: only the side view was used.
2. **Scale without a standing frame.** Match the head of an already calibrated clip of the same animal over scale and
   turn (`cv2.matchTemplate`): nine frames agreed within 3 %. The ground row is the lowest row of the masks.
3. **The cycle.** The shift at which the side masks overlap themselves best: 13 frames at 24 fps (0.54 s). Footfalls:
   far hind, near hind, near front, far front (a rotary gallop), then all gathered in the air. Planted paws go back
   0.235 a frame = 5.6 m/s.
4. **Keys.** One key per reference frame, 3 clip frames apart (72 fps), toe tip / paw / toes of all four legs read off
   the grid, planted paws on an exact constant speed. Identical legs swap in a generated clip where they cross: follow
   each leg by its speed, not by its shade. Then `fit_pose.py --scap` for the body, only the middle cycle (`--only`), copied to the
   other two. fit_pose numbers mask files from 0001: files from 0000 fit every pose to the next frame. Side overlap 0.81.
5. **Make it natural.** Straight from the fit it looks mechanical. What helped (overlap 0.80, head jerk 18 times less):
   keep only the first two waves of every body channel over the cycle; `"smooth": true`; pelvis and chest yaw and roll
   about the middle of the trunk (`"side"`, 3-4 degrees, set by eye); each shoulder blade with its own leg; every tail
   bone the wave of the one before it 0.05 of a cycle later; front paws 3.5 cm in towards the middle line, hind paws
   passing outside them when gathered.

A canter between trot and gallop was tried as a reference first (see `model.md`, "More that held for the local
clips"): the first clip was a level-back gallop with the gallop's footfalls and speed, and would not have bridged the
trot and the gallop. The gate on the drop from the gallop (below, "changing between gaits at the right moment") had
already removed most of the slide a canter was meant to fix.

### The lope: the gallop retimed, then fitted

A lope (an easy, level-backed run between trot and gallop) from MiniMax H3, single side view ("the easy rocking lope of
a fox, wolf or dog"): a stride every 15 frames at 24 fps, planted paws back 3.8 m/s, hind, hind, front, front, a short
time in the air. No true three-beat canter came out of six tries; see `model.md`.

1. **Start from the gallop, not from nothing.** Same order of footfalls, nearly the same cycle (0.63 against 0.54 s): the
   middle gallop cycle resampled to 15 keys, toe travel x0.77 about the standing toe (the slower ground speed over the
   longer cycle), lifts x0.8, spine, pitch, neck and head swing halved about their mean. Overlap 0.68 (body 0.78).
2. **Phase**: try `start` a few frames each way; the best was where the clip's first key is a hind paw landing.
3. **fit_pose --legs --scap on the middle cycle**, copied to the other two: 0.79 (body 0.89), but the legs stayed at 0.40.
   The fit does not move planted paws, so a wrong footfall time stays wrong.
4. **Each leg's timing**: `paw_contacts.py` on the bake against `refmatch.py paws` on the reference. The fronts landed
   0.06-0.1 of a cycle late; each leg was taken from the gallop at its own phase shift (front -0.1 / -0.07, hind +0.05 /
   -0.05; the sign that makes it land EARLIER is the one that samples the gallop later: the first try had it backwards
   and lost 0.01), then fitted again: 0.825 (front legs 0.56, hind 0.46, body 0.90). Gallop 0.81, trot 0.83.
5. **A paw that touches twice.** `paw_contacts.py` showed the left front down, up and down again within 0.07 of a cycle:
   the key before the planted stretch was 1.3 cm up. Flat on the first and last planted key, it lands once.

In Unity it is step 2 of the `Gait` blend tree and the gallop moves to 3 (`canLope`, set by the scene builder when a
`*lope*` FBX is there). The run breaks into the lope and opens into the gallop over `gallopWindUp`, and comes back
through the lope near the target; the speed now changes by the clips, so the gallop's slowed tempo (`gallopSlow`) is not
used. Without a lope clip everything is as before.

What the user saw in the first lope build, and what fixed each (test copy, measured with probes that step the chase by
hand; check that the scene really has the clip: a `quadruped_animal.txt` next to Assets makes the builder take the
FBX from that folder only, and a copied project brought another session's animal with it, so the first "lope" tests
ran without a lope):

- **"It stalls when it breaks into the run"**: the body's speed is read from the planted paws, and begun anywhere the
  trot and the lope disagreed which paws are down: 1.2 -> 0.5 m/s for a few frames in 11 of 12 starts. The rise waits
  for a window too (`gallopGateIn` 0.30-0.45; anything from 0.20 to 0.55 had no dip at all).
- **"It suddenly speeds up"** (6.3 m/s2): three causes. The lope came in at its full pace; the wind-up counted from the
  DECISION, so it was half done when the lope came in after waiting for its gate (it now counts once the lope is in);
  and the tempo and stride followed the blend 0.2 s late (no smoothing while the gaits blend).
- **"Slow motion speeding up and slowing down"**: changing the speed by the tempo (0.35 -> 1) changes the rhythm. An
  animal changes its speed by its stride length and its gait, not its cadence: the lope starts on short steps
  (`lopeShort` 0.45, by the `Stride` blend with the standing pose) at nearly its own rhythm (`lopeSlow` 0.9) and
  lengthens them over the first half of `gallopWindUp`, then opens into the gallop. The builder sets `gallopWindUp` 2 s
  and `gallopBrake` 10 hip heights with the lope. Hardest change of speed 6.3 -> 3.4 m/s2 up, 9.5 -> 5 down.
- **"The feet mix: it steps right, then suddenly left"**: trot and lope put different paws down at any phase, so in a
  blend a paw lands and lifts again within 0.12 s (49 times in 30 changes). Cut points from the contact tables and a
  mirrored lope did not help (76-94, the tables and Unity's cut disagree). What did: **each leg changes gait in its own
  swing.** The builder adds one synced layer per leg, masked to that leg's bones, with its own gait tree on
  `Gait_<leg>`; `QuadrupedChaseDriver.legsInSwing` moves a leg's value only while `rig.legs[k].planted` is false
  (`legGaitRate`). Body, head and tail change at once. 49 -> 11 (rise 1, drop 10), with 0.1 s changes. Left: one drop
  in 15 drags a paw 5-6 cm.
- **"Everything looks like slow motion"**: the cadences came from generated references and are about half a real fox's
  (walk 0.75, trot 1.35, gallop 1.85 strides a second against about 1.5, 2.5 and 3). `playbackSpeed` (Animator.speed,
  default 1.3, every clip) fixes it with no slide, because the body follows the paws. Every change time and the leg
  rate are scaled by it, or the changes cover more of a cycle and the feet mix again (13 -> 29).
- **Galloping front paws slid on the hills (13 cm a frame at 1.3)**: every slide had the lock at its limit (`maxPull`). Off
  one at a time: body tilt on the slope, nothing; a bigger limit, 9 cm; the travel smoothing (0.12 s), 4.8 cm. The body's
  travel lagged the paws, and on hills, where the speed keeps changing, the lag piled up in the locks. The smoothing was
  there for the jitter while two gaits blend (up to 2.4 m/s between two frames, all of it with the run weight between
  0.02 and 0.98), so it is now 0.12 s only then and 0.04 s otherwise (`travelSmoothBlend`, `travelSmooth`): hills worst
  7.0 cm, speed jumps over 0.6 m/s 6 in 50 s (21 with 0.04 everywhere), gallop drops 1.4 cm. Counting every frame a leg
  was still changing as blending gave the slides back (11.9 cm). Making the body catch up with the paws' pull instead
  did not cut the slides and threw the pounces off (16-30 cm).

In Unity it is the third step of the `Gait` blend tree (0 walk, 1 trot, 2 gallop; 3 with a lope at 2). The driver gallops beyond 10 hip
heights when the target is nearly ahead. Half trot and half gallop is neither, so the change is short (0.2 s), and the
TEMPO does the easing: it winds up from 0.55 in a second and slows to it again near the target. Without that the speed
fell from 5.6 to 1.6 m/s at once. Left: single planted paws slide up to 4.7 cm in about 10 frames of a change (60 fps).

"When I move the ball it slows down, it has to turn while running": the sharp-turn mode (short steps on the spot) is for
standing and walking, but any target far enough to the side switched it on, and the speed fell from 5.5 to 0.6 m/s. A
running animal keeps its speed and swings round in an arc of speed / turning speed (`runTurnSpeed` 110 degrees a second,
lean to 20 degrees, tempo 0.85 in the sharpest part); it slows only for a target inside that circle. And a target that is
still moving is not caught, however near it passes: no braking until it has been still for a quarter of a second
(`movingTarget`). Ball thrown 70 degrees aside or behind it in a full gallop: never under 4.2 m/s.

## 7. Author the walk

```bash
B S/walk.py -- W/rig.blend W walk W/params.json
```

`params.json` overrides the defaults at the top of `walk.py` (the lion's). `assets/params_lion_reference_match.json`
is the set that matched the lion's reference. Both misses must print 0.0000; if not, the leg cannot reach: shorten the
stride or check the joints.

How each leg is driven, and why it is built this way:

- **Stance.** The toe tip sits on its ground point. Near the end the paw rolls onto the toe tips (`toe_up`,
  `toe_start`): the ball of the paw leaves the ground before the toes. The paw bone's own angle runs through
  `stance` keys. Hind leg: lands with the hock low and behind the paw (negative angle), ends with the hock above
  the toes.
- **Swing.** The wrist / hock travels a smooth path; the paw turns around it (`swing` keys) and the toes hang
  (`toes` keys). Its forward travel leaves and meets the ground at the ground's speed; `lead` below 1 reaches earlier.
  The `toes` keys are the toes' angle in the world, not against the paw. A lifted paw hangs limp, so for most of the
  swing `toes` = `swing` + the rest angle between paw bone and toe bone (60-80 degrees; measure it on the rig). If the
  toes keep their standing angle, the bend the eye sees is at the toes and the user says the wrist does not turn.
  Better than `lead`: `reach` (0 to 0.8, the fox uses 0.5). The wrist then does most of its forward travel in the first
  part of the swing and the paw unfolds under it, and the swing starts and ends at the wrist's own speed (the paw is
  rolling over its toes at lift-off, so the wrist is not moving with the ground). Without it the forearm leans back
  with the paw and the user sees "no wrist motion" however far the paw is folded. `lift_peak` (default 0.5) moves the
  highest point of the wrist earlier or later.
  A short swing (a fast cycle) needs gentler keys than a long one: the same keys turn the paw twice as fast. Front: folds back hard just after lift-off, hangs limp by mid-swing, opens before landing. Hind:
  the paw leads, hock stays low.
- **Keys are joined by a smooth spline.** Ease-in-out per key stops the motion at every key.
- **Body.** Small pelvis and chest yaw / roll against each other, each end bobs with its own legs, head steady.
  "Steady" is measured, not assumed: see `head` in step 8.
  Keep `drop` small and `scap_amp` at about 4 degrees.

- **Body height and lean are measured too**: `drop` (how much lower than standing), `bob_h` / `bob_c` (how far the
  hips and the chest bob), `bob_phase` (where in the cycle the back is highest) and `body_x` (how far forward the body
  sits over the paws). Read the reference's back line and nose position against ours; the walk's defaults (1 cm bob,
  no lean) are wrong for a trot.
- **A shorter stance needs a gentler toe roll.** `toe_up` / `toe_start` made for a walk flip the toes at 37 degrees a
  frame on a trot's stance. Lower `toe_up` (95 -> 70) and start earlier (`toe_start` 0.8 -> 0.72) until `pops.py`
  shows a ramp, not a spike.

- **Yielding forelimbs** (`drop_c`, optional): the chest sits this much lower than the hips. Primates walk on bent
  elbows (baboons: 130-140 degrees at the elbow in the stance, Druelle et al. 2021); with the shoulder at full arm
  length the arm is straight through the stance and the user sees a stretched arm. Measure the elbow bend per frame
  (angle between upper arm and forearm): the monkey went from 14-26 degrees in the stance to 37-46 with `drop_c` 0.04.
- **Backwards and sideways** (`dir`, degrees, optional): the direction of travel on the ground, 0 = forward (unchanged),
  180 = backwards, 90 = to the animal's left, -90 = to its right. Planted paws slide the opposite way and the swing carries
  the paw along it. The paw still rolls about its sideways axis: for a back-up or a sidestep keep `toe_up` and the
  stance / swing angles small; for backwards reverse the footfall order (`swing_mid` -> 1 - `swing_mid`), turn off
  `elbow_out` and give `scap_slide` the other sign. Monkey (Unity, `QuadrupedRig` with foot lock and root from paws, 4 s each
  with 0.3 s cross-fades): forward 4.8, back 2.6, left 1.8, right 1.7 units travelled straight along the intended
  direction; planted slide 0.00 cm median, worst 0.54 cm at a cross-fade. A back-up with hand duty 0.49 had 11 frames with
  no paw down (the body stops there); 0.62 / 0.68 brought it to 3.
- **The elbow's direction** (`fore.elbow_out`, optional): `[[u, degrees], ...]`, u = share of the cycle after the
  hand's touch-down. The two-bone IK has no pole, so it bends the arm in the side plane and the elbow goes straight back
  whenever the wrist comes close to the shoulder (a hand that hangs at lift-off). With the key a pole turns the bend plane
  about the shoulder-wrist line (0 = back as before, 90 = straight out); the wrist stays put. The pole's angle is
  calibrated on the most bent frame. Because turning the bend plane also turns the upper arm about its own length (43
  degrees on the monkey, which sheared the shoulder's skin), `walk.py` takes that twist off the upper arm after the bake
  and hands it to the forearm. The monkey: 30 degrees round lift-off, 25 late in the swing.
- **The shoulder blade slides** (`scap_slide`, metres, optional; `scap_slide_phase`): `scap_amp` only turns the blade,
  so the shoulder joint stays where it is and only the arm swings ("you moved the arm forward, not the shoulder"). With
  it the blade moves forward (and a little up) as the arm reaches and back as it pushes, carrying the shoulder joint.
  It needs the blade to have skin (`build_rig.py` blade mask) and moves the shoulder skin a long way: 0.10 on the monkey
  gave 27 cm of shoulder travel per cycle; less and the hand could not reach where the reference lands it.
- **A plantigrade foot rolls heel to toe**: the toes stay flat while the heel rises, so the hind `toe_up` (the toes'
  angle in the world at the end of the stance) must be near 0, not near the foot's own `stance` end angle. On the monkey
  `toe_up` 35 against a stance end of 45 left the toes in line with the foot: the whole foot tipped as one piece and the
  user saw no toe roll. `toe_up` 4 with `toe_start` 0.6, toes curling in the swing.
- **Measure an arm, do not only look at it**: print, per frame, shoulder-to-wrist distance against the arm's length
  (a straight arm everywhere reads as stretched), the shoulder joint's travel, and how far behind the shoulder the wrist
  is at lift-off (the elbow goes back by about that much).

Equal `speed_arm` and `speed_leg` is the default because a game with root motion needs it. A reference may show them
different; matching that is a choice to state.

## 8. The match loop

```bash
B  S/match_cam.py -- W/walk.blend W/match W/calib.json 1 90
PY S/refmatch.py iou W/ref W/match W/calib.json 90 --tiles W/worst.jpg
B  S/joints2d.py -- W/walk.blend W/calib.json W/j2d.json 90
PY S/refmatch.py bones W/ref W/j2d.json W/calib.json W/bones_hind.jpg hind 0 10 20 30 40 50
PY S/refmatch.py bones W/ref W/j2d.json W/calib.json W/bones_front.jpg front 0 10 20 30 40 50
PY S/refmatch.py sync W/ref W/match W/calib.json 60          # on the FIRST render: best start / ref_fps
B  S/pops.py -- W/walk.blend 60
B  S/pawheight.py -- W/walk.blend 60
PY S/refmatch.py head W/ref W/match W/calib.json 80
```

- `iou` prints overlap for the whole animal, front legs, hind legs + tail, body + head. The lion ended at
  0.86 / 0.68 / 0.63 / 0.94, from a first try of 0.79 whole. Thin legs punish a 5 cm offset, so 0.65-0.70 on the
  legs is close.
- `bones` is the picture to look at. A joint off in every frame: move the joint and rebuild the rig. Off in some
  frames: change the keys for that phase.
- `pawheight` lists each paw's lowest point per frame in cm: planted frames must read 0.
- `head` lists nose and ear height per frame for the reference and for ours. The overlap number hardly sees the
  head. If the heights differ, set `head_z` (the reference's mean nose height), `head_bob` (half its range) and
  `head_phase` (where in the cycle the nose is highest; two bobs a cycle) in the params: `walk.py` then turns the
  neck each frame so the nose follows that line, whatever the chest does underneath. Set `nod` to 0 with it. The fox's
  nose bobbed 6 cm against the reference's 3 and at another moment; after this it stayed within 1 cm in every frame.
- `sync` sweeps the time offset. The paws reading gets `start` to within a frame or two, and one frame off cost the
  fox's trot 2.4 points of whole-animal overlap (0.792 -> 0.816 with nothing else changed). A generated clip does not
  repeat evenly either: the best `ref_fps` may differ by half a frame per second from one part of the clip to another.
- `pops` lists degrees turned per frame. Smooth: `4 6 5 5 5 4`. Click: `15 3 14 4`.
- Compare where the wrist IS, not only how far it is folded: read the wrist's position off three or four close-up
  reference frames after lift-off and print ours for the same frames from the `joints2d.py` JSON.
- `refmatch.py diff` is the picture to read first: RED where the reference is and we are not, GREEN where we are and
  the reference is not, grey where both are. A half-transparent overlay hides exactly these (blue on grey reads as
  "about the same"). Red at one end and green at the other = shifted; red all round = the reference is bigger there
  (a generated animal stretches its tail, neck and legs when it leaps, and a rig cannot follow); a green band along
  the back with a red one along the belly = the spine should sag. It also prints the size and place of each.
- Also put our render and the reference side by side at the same frames, zoomed on one leg pair. The user sees
  faults there that the overlap number hides (a sliding shoulder, a spiky elbow).

Change one thing at a time and keep it only if a number or a picture improves. Two plausible tweaks made the lion's
front legs worse (0.70 to 0.66) and were taken back.

## One-off actions: jump, pounce, sit, lie down

`walk.py` only makes cycles. Anything that does not repeat is keyed pose to pose with `pose_clip.py` and then fitted
to the reference automatically. The fox's mousing pounce (stand, listen, sink back, leap, dive, pin, stand up) went
from a first hand-read 0.63 overlap to 0.79 this way in one afternoon.

```bash
BP S/ref_masks.py W/ref W/masks                       # BEN2 cut-outs, once (BP = a Python with onnxruntime, see the script)
PY S/refmatch.py calib W/ref <stand_frame> W/calib.json --mesh-height <z>     # then add "masks": "W/masks" to calib.json
PY S/refmatch.py grid  W/ref W/calib.json W/grid.jpg 30 44 56 64              # key frames with world x / z drawn on them
B  S/pose_clip.py -- W/rig.blend W pounce W/clip.json
B  S/fit_pose.py  -- W/rig.blend W/clip.json W/calib.json W/clip_fit.json --legs --scap --lam 0.3 --first-free
B  S/pose_clip.py -- W/rig.blend W pounce W/clip_fit.json
B  S/match_cam.py -- W/pounce.blend W/match W/calib.json 1 <frames>
PY S/refmatch.py iou W/ref W/match W/calib.json <frames>
B  S/render_clip.py -- W/pounce.blend W/solo          # side and three-quarter, camera wide enough for the travel
```

1. **Prompt the clip** as one continuous action with a standing start, the animal small in the frame (a quarter of
   the width) so the whole arc stays in view, and say where it starts and lands. Set `start` in the calibration to a
   frame where it still stands.
2. **Pick 20 or so key frames**: every pose change, and every paw touch-down and lift-off. Read off the grid picture
   only what is exact and small in number: where each toe tip is (x, z), how the paw is angled, and roughly where the
   pelvis is. Write them as a table (`assets/clip_fox_pounce_reference_match.json` is the fox's).
3. **Let `fit_pose.py` do the body.** It moves pelvis, spine, neck, head and tail (and with `--legs` the lifted
   paws, and the angle of the planted ones) at each key until our outline overlaps the reference's, with a price on paws the leg cannot reach and on
   the head flipping from key to key. 22 keys take 40 seconds.
4. Bake, measure, look at `refmatch.py diff --frames <the keys>`. `pose_clip.py` prints how far each wrist / hock ended from its
   target: above a centimetre the leg could not reach and the pose is not what was fitted.

5. **Then check what overlap cannot see**, on both sides of the animal: `pawheight.py` (planted paws at 0, none
   below the ground), `pops.py` and `pops.py ... right` (no single-frame flips outside the launch; the worst ones on
   the fox were on the far side), the toe tips of planted paws not sliding, and the pelvis and chest not wandering
   while paws are planted. The first fitted pounce scored 0.80 with paws 6-8 cm under the ground for a hundred frames
   and a body wobbling 4 cm between keys; nobody had measured either.
6. Rules that came out of fixing it:
   - A planted paw keeps its toes flat; only the pastern angle is fitted.
   - Do not copy the reference's contact point at push-off: a real paw rolls, a rigid toe then slides. Keep the toe tip
     where it is and lift the paw a little earlier.
   - Keep a lifted paw on ONE smooth path through a fast move. Letting the fit nudge it 5 cm one way at one key and
     5 cm the other way at the next whipped the upper arm round 55-70 degrees in a frame; putting the paw back on the
     path read off the frames brought that to 20.
   - The leg IK has no pole target: the elbow flips when the wrist target comes close to the shoulder (a paw unfolding
     90 degrees in 3 frames while travelling 50 cm). Spread that unfolding over more frames, and remove paw entries
     the fit added at keys where the clip had none.
   - Read the steps before and after the action as carefully as the action: the fox's rise had three small steps
     (near front, near hind, far front), not the one first read by eye.

### More than one camera

A side view says nothing about how wide the legs go or how the spine and tail swing. Ask the video model for one clip
split into a 2 by 2 grid of fixed orthographic cameras showing the same action (side, front, three-quarter worked on
MiniMax H3 and were in sync to the frame; the top-down panel came out frozen - check each panel with the motion-energy
correlation before using it). Then:

```bash
# cut each panel into its own frame folder (paint over the grid lines), BEN2 masks for each
PY S/refmatch.py calib ...                                   # the side panel, as always
B  S/view_calib.py -- W/rig.blend W/masks_front 0 W/calib_front.json --az 90 --el 0
B  S/view_calib.py -- W/rig.blend W/masks_q     0 W/calib_q.json     --az 45 --el 20
# in the side calibration: "views": ["W/calib_front.json", "W/calib_q.json"]
B  S/fit_pose.py -- W/rig.blend W/clip.json W/calib_side.json W/clip_fit.json --scap --lam 0.3 --passes 2
B  S/match_cam.py -- W/clip.blend W/m_front W/calib_front.json 1 <frames>      # any camera renders the same way
```

`view_calib.py` finds each camera's angle, scale and place from the standing frame (fox: front 0.95, three-quarter
0.91 overlap; the three scales agreed within 4 %). `fit_pose.py` then scores every pose in all cameras at once. The
fox's four-view pounce: side 0.63 -> 0.81, front 0.85 -> 0.89, three-quarter 0.72 -> 0.83.

### Part by part

`match_cam.py ... --parts` renders each body part in its own colour (from the bone each vertex follows);
`refmatch.py parts` gives every reference pixel the part of the nearest pixel of ours and scores each part alone.
One low part among high ones is the part to fix: on the fox the trunk was 0.91 and the head 0.72 (0.42 while it
sniffed the ground - the neck limit in the fit was too tight). The whole-animal number had hidden it.

A generated animal stretches when it leaps (the fox's body was a fifth longer in the dive, its tail longer still): a
rigid rig will be short at the nose and the tail tip in those frames. That is the clip, not the fit.

### Tracked points

An outline says where the animal's edge is, not which part is where inside it. A point tracker follows spots on the
skin through the reference; `fit_pose.py` then also pays for every spot its own vertex is away from.

```bash
# per camera: choose visible vertices in the rest pose, follow them through the clip
B  S/track_points.py -- W/rig.blend W/calib_side.json W/queries_side.json --n 50
PY S/track_run.py W/ref_side W/queries_side.json W/tracks_side.json --repo <track_on> --ckpt <checkpoint>       --config <track_on>/config/test_dinov2.yaml --masks W/masks_side
# in that camera's calib.json: "tracks": "W/tracks_side.json"   (each camera its own)
B  S/fit_pose.py -- W/rig.blend W/clip.json W/calib_side.json W/clip_fit.json --scap --legs --lam 0.3 --passes 2 --tracks 4
```

With `--legs`, a leg that has tracked spots on it (from a camera that sees it swing forward and back, so not a front
view) is fitted to those spots and may go far from where the clip put it: 25 cm and 70 degrees when lifted. A hidden
leg that came in moving together with its tracked mate keeps following it. Fox pounce: the front legs had been
hand-read as hanging straight through the crouch and the leap; the tracks showed them folding and reaching, 8-10 cm
from ours at the wrist. After the fit: near front leg 10 -> 6 cm in the crouch, 7 -> 4 in the leap, three-camera
overlap 0.853 -> 0.857, no paw under the ground.

The tracker is Track-On (`track_run.py` says where to get it and what it needs). Both were run on the fox: Track-On2
(DINOv2, no permission needed) and Track-On-R (needs the user's access to a gated DINOv3 backbone on Hugging Face).
They agree within about 1 cm on most points; Track-On-R jitters a little less and is clearly better on the legs seen
from the front and three-quarter cameras (front legs there: 10 cm -> 3 cm from our clip, i.e. Track-On2's leg tracks
were the ones that were off). Use Track-On-R when the access is there. It is a one-time setup of about 200 MB; ask before downloading.

What it gave on the fox's three-camera pounce (50 points per camera):
- The points held: 97 % of point-frames counted in the side view, 76 % three-quarter, 60 % front (in the front view
  half the body is hidden behind the head). At the rest frame they sit 0.1-3 cm from their vertices, and they come back
  to 1-4 cm when the fox stands again.
- `--tracks 1` changed nothing: one centimetre of mean distance is then worth one point of overlap, and a head that
  is 10 cm off is 6 of 150 points. `--tracks 4` moved the trunk and tail onto their spots (side view: trunk 4.9 ->
  2.5 cm while listening and 6.8 -> 3.6 cm in the leap, tail 6.8 -> 3.3 and 13 -> 9 cm) and the overlap went up a
  little with it (mean of three cameras 0.841 -> 0.847).
- The residuals are the useful part even where the fit cannot follow. `FIT ... tracks N cm` per key, and a picture of
  tracked spot against own vertex, showed in one look what the outline numbers never did: while sniffing, the
  reference's head is 10-20 cm further forward than the rig's, in all three cameras (and it stayed: 10 -> 12 cm). No pose of pelvis, spine, neck
  and head closed it (the tracks alone, at fifty times the weight, landed in the same place). That is the sign that the
  RIG is wrong there, not the fit and not the clip: the neck was one bone hinged at the withers. With a three-bone
  neck from a proper base (workflow 3) the same fit brought the head points to 6 cm.
- A track on a part the camera loses (hind legs behind the body in the front view during the leap) wanders 40-70 cm
  and still reports itself visible. Past 12 cm a point pulls only a fifth as hard, which is what keeps these harmless;
  read the per-part residuals before trusting a camera.

- Check any tracked clip with `track_check.py` (part-by-part distances in cm, `--draw` for the picture). **A trot or a
  run fools the tracker on the legs**: two identical legs cross twice a cycle, and the tracker stays on whichever paw
  is on the ground and hops to the other leg every half cycle (the fox's "near hind paw" track was a sawtooth with
  half the cycle's period). Head, trunk and tail tracks stay good (fox trot: 2.0, 1.7, 4.0 cm). For legs in a fast
  gait use `--either-side` to read them, and do not feed them to a fit as they are.
- `track_run.py` shrinks frames wider than `--max-width` (1280) for the tracker: a 2560-wide clip does not fit on a
  12 GB card otherwise, and the tracker works at 512 pixels inside anyway.

### A gait, then an action

```bash
B S/chain_clips.py -- W/trot.blend W/pounce.blend W/out trot_pounce --period 30 --repeat 3 --blend 24
B S/render_clip.py -- W/out/trot_pounce.blend W/out/r --follow 4.5
```

`chain_clips.py` makes one clip of a cycle and a one-off action on the same rig: the cycle travelling (the pelvis moves
at the speed the planted paws were sliding back, measured from the cycle itself), a blend in which the steps die out
while the pelvis moves by exactly what keeps the planted paws still, then the action where the animal has got to. Fox,
trot then pounce: 352 frames, 3.8 m travelled, no slide in the trot (0.01 cm), 2 cm in the worst frame of the stop.
Easing the speed by the blend factor instead slid the paws 5 cm a frame. `render_clip.py --follow` moves the camera
with the animal and stripes the ground, without which it looks like running in place. For a game keep the clips
separate and let the engine blend them; this is for seeing them together.

`--crossfade` skips the stop: the action already runs while the gait fades out. It joins the clips without paw slide,
but it cannot make an action authored from a standing start right for a moving one. Fox, trot straight into the
pounce: joined in the crouch (`--action-from 92 --blend 8`) the body dips as it should but runs 13 cm BACKWARDS first,
because the standing crouch rocks back onto the hind legs; joined at the launch (`--action-from 98 --blend 8`) nothing
goes backwards but there is no dip either, the trot just hops. A running take-off needs its own keys (body still going
forward over the planted hind paws while it sinks); print the pelvis' speed through the join to see which you have.

**A running take-off** (fox: `assets/clip_fox_running_takeoff.json`, trot frame 26 -> launch in 18 frames). What made
it work, after two tries that still ran backwards:
- The standing launch pose has the hind paws 25 cm AHEAD of the hips. From a gait the body cannot get there by moving;
  the hind paws have to: one after the other they swing forward and plant under the body (a gather, as in a bound),
  while the front paws take one short step and then lift.
- The body's x is a straight line at the gait's own speed up to the launch key, so it never slows below the gait. Its
  height sinks over the same frames and is lowest when the second hind paw has just landed.
- The first key is the gait's own pose at the take-over frame, read from the baked cycle (pelvis place, each toe tip,
  pastern and toe angles) and moved to where the action needs it. Pick the frame by which paws are down: here a diagonal
  pair has just landed, so the other two are free to swing into the gather. Every planted paw keeps the x it has there.
- Join with `--last <that frame - 1> --crossfade --blend 3 --lead-in 55`. The lead-in is for the head: "the gaze
  should slide to the ground, but it snaps there all at once" - the head had gone from level to 75 degrees nose-down
  inside the 16 frames of the gather (5.5 degrees a frame). With the lead-in the neck and head start down during the
  last cycle of the gait, slowly at first, and the take-off's own neck keys carry on from where that ends: 9 -> 37
  degrees over 48 frames, then on to 75, never more than 3.6 a frame. Space the neck keys so the head's angle in the
  world rises evenly; the spine's arch in the crouch adds to it.
Fox: pelvis 3.4-3.6 cm a frame through the gather (trot 3.6), 2.9 at the lowest point, 6.0 in the leap; hips 80 -> 59 cm
-> launch; planted paws slide 0.2 cm at the join.

### In Unity: corrections at run time

The FBX clips are plain FK. `assets/unity/QuadrupedRig.cs` is what a control rig would add on top of them in the
engine, as one component on the model's root (import the FBX as Generic; the bones are found by this skill's names):

- **Foot lock**: a paw the clip has on the ground stays where it landed, by two-bone IK on that leg (the paw bone keeps
  the turn the clip gave it - the same split the clips were authored with). So paws do not slide while two clips blend,
  or while code moves the body at a speed that is not the clip's.
- **Ground**: with a layer mask set, paws are raycast onto uneven ground and the pelvis comes down by what the lowest
  paw needs.
- **Gaze**: neck bones and head turn towards `lookTarget` at no more than `lookSpeed` degrees a second, so the gaze
  slides there. This replaces baking "looks at the ground before the pounce" into a clip.

- **Travel** (`rootFromPaws`): the object moves by exactly what keeps the planted paws still. A gait made in place then
  travels at its own speed with no speed number anywhere, and a crossfade into a clip that starts somewhere else (the
  running take-off starts 0.9 m behind the origin) carries the body there instead of dragging the paws. No root-motion
  import settings are needed. With no paw down the object stands still (a leap carries its travel in the clip) unless
  `keepSpeedInAir` is set.

`assets/unity/Editor/QuadrupedDemoBuilder.cs` (menu MenaProp / Quadruped / Build demo scene, or
`-executeMethod QuadrupedDemoBuilder.BuildAndTest`) builds a scene from an FBX named `*trot*` and one named `*pounce*`:
an Animator with a looping Trot (one cycle cut from the take: first frame + 30, so the loop is exact) and the Pounce,
joined by a transition with exit time at the take-over frame; `QuadrupedDemoDriver` puts a mouse on the ground where the
pounce will come down, the gaze slides to it, the animal pounces, trots on. Fox, 24 s stepped by hand in batch mode:
three pounces, front paws 8-9 cm from the mouse, planted paws slide 0.00 cm, pelvis 3-4 cm a frame through the gather
and 6 in the leap. Screenshots from the scene camera were looked at. Known: in one take-off of three the pelvis
stood back 2 cm for a single frame; the scene was never run in Play mode by a person.

A second scene (Build chase scene; FBX named `*walk*` and `*pounce_stand*`): the player moves a ball
(`QuadrupedBall`: left mouse button in the Game view, or arrow keys), the animal walks after it, turning at up to 45
degrees a second, and pounces on it when it has caught up (`QuadrupedChaseDriver`). The pounce is the standing one,
entered at the end of its listening; while the animal is in the air the driver adds up to 0.6 hip heights of travel so
that it comes down ON the ball - in the air no paw can slide. Stepped in batch with the ball put in three places:
three pounces, paws 3-6 cm from the ball; where the clip alone lands (1.15 hip heights ahead) was measured at
touch-down, not at the end of the clip, where the animal has stepped back. Turning while paws are planted is what the
foot lock is for, up to a point: a lock that would have to pull a paw more than a third of the leg's length now gives
and the paw drags (2-3 cm a frame at worst); dropping the lock instead made the paw jump 24 cm in one frame.
Far from the ball it trots, near it it walks: walk and trot sit in one 1D blend tree driven by a float `Gait`
that the driver eases (never switches) by distance. This works because both cycles start with the same front paw and
their hind paws are 5 % of a cycle apart, so the tree's time-matching keeps the steps together; check the `swing_mid`
phases of two gaits before blending them. While two gaits blend, which paw counts as down flickers and the raw travel
speed jitters, so the driver sets `travelSmoothing` (0.12 s) while moving and 0 for the pounce. Fox: 0.7 m/s walking to
1.5 m/s trotting in about 1.5 s, never more than 0.15 m/s of change between two frames. The trot is played 1.35 times
faster here: at its matched rate it is only a sixth faster than the walk, which does not read as running.
"On near turns it turns far too wide": a gait clip only goes straight, so the turning circle is speed / turning
speed - 0.9 m at a walk and 45 degrees a second, and a ball nearer than that was circled. For a target at a sharp
angle (25 to 80 degrees off the nose) the driver now shortens the steps to a third (`Stride`: the gait blended with a
held standing pose of the same length, so the rhythm stays), quickens them (trot rhythm) and turns at 95 degrees a
second: a circle of about 0.3 m. Quick short steps are the point - each planted paw is held where it is while the body
turns over it, and a long stance would have to drag it. Fox, ball put 2.2-2.6 hip heights away beside and behind it:
on it in 1.6-2.0 s having moved one hip height; worst paw drag 2.3 cm in a frame.
Without a reference clip (all in this scene):
- **Idle** (`QuadrupedIdle`, no clip): breathing, weight shifting from side to side, a swaying tail, and a head that
  glances away and back, tips to one side and holds it, and shakes now and then. The body part runs before the rig (the
  pelvis shifts, the foot lock holds the paws: 0.00 cm), the head part after the rig's gaze through `afterGaze`, or the
  gaze cancels it. There are no ear bones in this skeleton.
- **Backing away**: the walk played backwards by a state speed parameter (`Dir`); the travel follows by itself because
  the planted paws now move forward under the body. Used when the ball is under the chest, too close to pounce on.
- **Sit** (`assets/clip_fox_sit.json`, FBX named `*sit*`): authored from the joints' geometry, checked by eye. The
  rump goes onto the hocks (hip joint from z 0.75 to 0.20, hind pasterns flat on the ground: paw angle -84), the front
  paws go back in two steps each. Getting up is the same clip backwards. What was wrong on the way:
  "the shoulders come forward" - a flat back tipped 40 degrees pushes chest and shoulders out over the front legs. A
  sitting animal's back is ROUND: pelvis 68 degrees nose-up, spine bent back 10 / 10 / 8, so the chest is at 40 and the
  shoulders sit 10 cm further back, over the paws. And the pelvis has to go DOWN ahead of its tipping: tipping first
  lifted the shoulders 7 cm and neither front paw reached the ground.
  "Is the head too far back?" - yes: with the trunk tipped up, a neck key that only cancels the tip (neck 4, head 32)
  stands the neck straight up, skull base 14 cm BEHIND the front paws. A sitting fox carries its skull over its front
  paws: bring the neck forward and take the turn out of the head (neck 36, head 6 - skull base at x 0.01, paws 0.02).
  Measure it: skull base x against the front paws' ball x at the seated frame.
"The turns are stiff": the body turned as one plank about its middle (chest against hips: 7 degrees at most).
A quadruped turns head first, then shoulders, then hips, with the back bent between them. What the literature gives:
slow turns are made by bending the body, faster ones by pushing and stepping sideways (Molkov et al. 2026, a model of
mouse walking, PMC12871115); steer the SHOULDERS only and share the difference to the hips evenly over the spine (Coros
et al. 2011, simulated dog). No source gave degrees for a fox; the numbers here were set by eye.
- `QuadrupedChaseDriver` turns the shoulders to the target with an eased rate; the hips follow 0.35-0.5 s behind; the
  difference is `QuadrupedRig.bend` (up to 38 degrees over three spine bones). The front legs go with the chest, and the
  travel is read in the chest's own frame, or the sweep of a turning chest pushes the body sideways.
- `lean` tips the body into the turn by speed x turning rate / g (9 degrees at most), `tailLag` lets the tail trail.
- The gaze goes round the SIDE. The shortest way to a target behind is through the ground: the head went under the chest.
- The worst stiffness was not in the walk: a ball pulled away while the fox crouched for its pounce made it swing round
  at 60 degrees a second on four planted paws. It now gives up the pounce (`giveUpAngle`) and walks after the ball.
Filming this in batch mode: set `forceMatrixRecalculationPerRender` on the SkinnedMeshRenderer. Without it every picture
of a stepped loop shows the skin of an earlier frame on a root that moves, and a bent back or a turned head is invisible.
**Uneven ground** (`groundMask` on the rig and the ball; menu "Build hills scene"; `BuildHillsAndTest`). Putting only the
paws on the surface was not enough: the body stayed at its flat height and planted paws ended up to 54 cm under a hill.
- The body takes its height and its slope from rays under two fixed places of the trunk, never under the paws: those
  swing, and the body would nod with every step. It tips about its own height, not about the ground.
- The pelvis drops by what the deepest PLANTED paw needs beyond that slope; the sole lies along the surface while down.
- The wrist target is worked out from the paw's final turn. Moving the wrist by the ball's error is wrong as soon as
  anything tips the body; with it the paws also stand still in the idle (0.29 cm -> 0.00).
Fox on hills with slopes to 20 degrees: planted paws -0.4 to +2.5 cm from the ground (2-98 %), body 1.3 degrees off the
slope. Open: a planted paw slides 1.6 cm in the worst frame, and seated on a slope the rump is 7 cm lower than on the
flat. Not tried: steps, stairs, slopes over 20 degrees.
- **Lie down** (`assets/clip_fox_lie.json`, FBX named `*_lie*`): from the seated pose, so it needs no clip of its own for
  the way down or up. The hind paws do not move; the hip joint stays where it is (z 0.20 -> 0.25) while the pelvis tips from
  -68 to 0 and the chest comes down; the front paws walk forward in two steps each until the forearms lie on the ground.
  Check the lowest skin of every part, not the bones. The driver lies down after `lieAfter` seconds of sitting; when the
  target moves it plays the lie backwards, then the sit backwards from its last frame (2.2 s from lying to walking).
- **The tail** of both was laid with `scripts/lay_tail.py`. In the first sit it was up to 27 cm UNDER the ground and nobody
  saw it: a ground plane hides what is below it. Now 9 cm at its root while seated, 2 cm lying.
"The front paws are in the air while it sits": two faults behind one symptom.
- Anything layered on the Animator's pose (the idle's breath tips the chest one degree) moves the paws with it - 1.5 cm
  up and down at the front paws. The overlay now calls `QuadrupedRig.BeginOverlay()` first; the rig then knows where
  the clip itself has every paw and puts it back there, planted or not. Seated: ball height 3.5 cm after the Animator,
  2.6-5.3 after the idle, 3.5 after the rig.
- The foot lock was not holding those paws at all, because a paw's standing height was "the lowest its ball ever got"
  and the pounce's landing tips the paw 0.8 cm under the ground; after that standing counted as lifted, for good. It is
  now the lowest of the last 2.5 seconds. (Letting the value creep up instead made paws count as down a centimetre
  early at the end of every swing and lock while still travelling: 2.9 cm slides in the trot.)
A locked paw dragged round a sharp turn (5 cm in the worst frame, sliding for 38 frames on end). Log each paw's height,
lock and pull per frame before guessing; three causes showed, each with its own cure (worst frame now 0.5 cm):
- Steps blended down to 0.3 of the stride are also lifted 0.3 as high: 2.5 cm, under the 3.2 cm that counts as lifted, so
  the lock never opened. `stepLift` raises the paws again (the driver goes to 2.5 as the stride shrinks).
- A paw landed where the clip has it and the body then turned away from it for the whole stance. `turnLead` carries a
  swinging paw on to where the body will be half a stance later, so the pull is split to both sides.
- Setting off from a stand, the body turned at full speed while the last paw still waited for its first step. The
  driver asks `TurnStrain()` and slows the turn until that paw has stepped, and a sharp set-off starts on quick steps.
"When it sits its neck stretches": the gaze. Seated over the ball, the ball is at its feet, 55 degrees below the
head; the gaze turned the head all the way there and gave three quarters of the turn to the neck bones (each bone took
an equal share of what was left). Now the neck bones take `neckShare` (0.35) of a gaze turn together and the head the
rest, and the driver limits the turn to 30 degrees while it stands or sits over the target (70 while moving). Neck
bones 11 / 23 / 34 degrees off the clip before, 3 / 6 / 9 after.
An editor that is already open can be asked to build this scene by putting a file `build_chase.flag` next to Assets.
The builders take the first FBX anywhere under Assets whose name has the word (walk, trot, ...). A project with more than
one animal needs `quadruped_animal.txt` next to Assets, one line such as `Assets/fox1`: the builders then look only in that
folder. MenaProp writes it when it puts a character into a project. `quadruped_scale.txt` next to Assets (one number,
e.g. `1.7`) makes the animal that many times bigger in the chase scene. Every distance, speed and threshold of the rig
and the driver is in hip heights, so nothing else needs changing; only the ball's arrow-key speed is in metres and the
builder scales it. Measured with the fox at x1.7 (hip 80 -> 135 cm): the same pounces, slides and gait changes in hip
heights, top run speed 2.7 -> 4.6 m/s, paws land 8 cm from the ball instead of 5.

`assets/unity/Editor/QuadrupedRigTest.cs` checks it in batch mode
(`Unity.exe -batchmode -nographics -projectPath <p> -executeMethod QuadrupedRigTest.Run -quit`). Fox trot in Unity
6000.6, body moved at 70 % of the clip's ground speed: planted paws slide 1.12 cm a frame without the component, 0.00
with it, bone lengths unchanged; the gaze reaches a ground target 58 degrees away in a second at the set 2 degrees a
frame and stays within 1 degree. Two things learnt on the way: the fox faces Unity's -X after import (the component
does not care, it reads the facing from hips to head); and an FBX with one take stands in that take's FIRST FRAME by
default, not in the rest pose, so a paw's standing height must be learnt from the clips (the lowest its ball gets),
not read at start-up. Not tested: uneven ground (the raycast path), and nothing was looked at in the editor's view.

### In Unity: changing between gaits at the right moment

`scripts/paw_contacts.py` reads, from a baked clip, where in its cycle each paw comes down and lifts. The fox's walk and
trot have the same order (LF .08/.10, RH .28/.27, RF .58/.60, LH .78/.77): blended at the same phase they agree and
change without a slide. The gallop has another (LH .00, LF .36, RF .51, RH .92) and only 26-31 % of the cycle on the
ground; at every phase offset two paws on average are down in one gait and up in the other, so no cut of the clip
fixes it. What does: the change begins only at a phase where they agree. `QuadrupedChaseDriver.gallopGateOut`
(0.70-0.85) holds the drop from the gallop to the trot until the cycle is there; the tempo already slows at the
decision, so nothing waits that matters. `gallopGateIn` is open (breaking into the gallop dragged nothing anywhere).

Measured with `QuadrupedDemoBuilder.GallopChangesAndTest` (straight run, 16 changes each way): dragged per drop 4.2 cm
median and up to 15 cm without the gate, 1.4 and 2.1 with it; the same within 2.2 cm for any window from 0.66-0.81 to
0.72-0.87. A shorter drop (0.1 s) dragged nothing in one window and 50 cm in the next: too fragile for a game where
the tempo changes. The chase test's worst slide went 2.0 -> 1.0 cm, the hills' 9.7 -> 7.7 cm.

### In Unity: soft motion (tail, ears, throat, cheeks, belly)

`assets/unity/SecondaryMotion`, made by Naci on the fox. The chase and hills scene builders put it on when the rig has ear bones;
MenaProp > Quadruped > Add soft motion to the fox in the scene does it by hand.

- Rig: `blender --background --factory-startup --python add_ears.py -- rig.blend out.blend [ears.json]` adds `ear_left_a/b`, `ear_right_a/b`.
  Without `ears.json` the ears are the fox's; another animal gives its left ear's `base`, `mid` and `tip` (`{"none": true}`
  for no upright ears). What counts as ear is measured from the base (the fox's thresholds moved with it; the fox gives the
  same 1055 / 1056 vertices either way). Clips need no change, they are built again on the new rig.
- `SpringChain`: springs on the tail's five bones and on each ear, on top of the animated pose (it runs after `QuadrupedIdle` and
  `QuadrupedRig`). The tail rests on the ground. `tail_r1` and `tail_r2` stay animated.
- `SoftSpots`: one spring each for throat, cheeks and belly, no bones; the shader moves the masked skin.
- `SquishLit.shader` flattens the tail where it lies on the ground. It has a part for URP and one for the Built-in pipeline.
- `SoftMaskPostprocessor` writes the masks into FBX files in `Assets/Fox` and `Assets/FoxChase` only. Its soft areas and the
  centres are the fox's, in model space.
- `SoftMotionSetup` makes the settings in `Assets/QuadrupedDemo/Soft` once and keeps them afterwards (tune them there). The tail's
  thickness is measured from the mesh at every build: it depends on where the bones run, and numbers from another rig float the tail or sink it.

Measured in a stepped chase (gallop, pounce, sit, lie): lowest tail skin 6.3 cm under the ground without it, 0.2 cm above with it; on
the hills 6.3 cm and 1.2 cm under (the ground under the tail counts as one plane). Paws and landings do not change.
Limits: one animal at a time (the shader data is global), one flat colour (the shader reads no texture), no phone or GPU timing.

## 9. Videos

```bash
PY S/refmatch.py overlay W/ref W/match W/calib.json W/ov 90 --joints W/j2d.json
ffmpeg -stream_loop 2 -framerate 30 -i W/ov/%04d.png -pix_fmt yuv420p overlay.mp4
B  S/render_views.py -- W/walk.blend W/solo
ffmpeg -framerate 30 -i W/solo/frames_side/%04d.png -framerate 30 -i W/solo/frames_q/%04d.png -filter_complex hstack -pix_fmt yuv420p walk.mp4
```

`retime.py` changes the speed of a finished clip. On Windows ffmpeg has no `-pattern_type glob`; use `%04d`.
