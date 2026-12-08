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

## 3. Joints JSON

Copy `assets/joints_lion_example.json` and move the points. Coordinates are model units (x forward, y left, z up).
One side only; the builder mirrors it.

| Key | Points | Where |
| --- | --- | --- |
| `spine` | 5 x [x, z] | hips head, hips tail, then the tails of spine_a, b, c. A few cm under the back line, not mid-body |
| `neck` | 2 x [x, z] | head base, nose-side end of the head |
| `tail` | 6 x [x, z] | along the tail's centre from root to tip |
| `arm` | 6 x [x, y, z] | shoulder-blade top, point of shoulder, elbow, wrist, paw ball, toe tip |
| `leg` | 5 x [x, y, z] | hip, knee, hock, paw ball, toe tip |

Where the joints really are (each of these was wrong once):

- **Elbow**: inside the leg, about 4-5 cm in front of the sharp point of the elbow, at the chest underline. Put on
  the point itself, the forearm bone runs along the back edge of the leg. Give the sharp point separately as
  `elbow_tip` so it is bound to the forearm.
- **Wrist**: about 40 % of the elbow's height. The bump low on the back of the leg is the pad below the wrist, not
  the wrist. Too low and only the paw flips instead of the leg folding.
- **Point of shoulder**: just in front of the leg, a little above the chest underline.
- **Paw ball** (front and hind): where the paw meets the leg, not the middle of the paw pad. x = the middle of the
  leg column just above the paw, z = the top of the paw (5-8 cm). The toe bone must carry the whole paw, because a
  lifted paw hangs from this joint as one piece.
- **Hock**: the rear-most point low on the hind leg, in the PROF H lines. On the lion 0.23, not 0.265: 4 cm too
  high made the paw bone too long and the whole hind leg miss the reference.
- **Knee**: front of the thigh where it meets the belly line.
- **Toes**: along the paw. If the paws turn out, so do the toe bones.

Weight options in the same file (leave them as in the example unless a picture says otherwise):
`arm_masks` (shoulder muscle follows the upper arm), `arm_front` (how far forward that reaches; -0.05 keeps it behind
the point of shoulder), `elbow_tip`, `elbow_r`, `elbow_w`, `mask_soft`, `smooth_regions`.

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
- Also put our render and the reference side by side at the same frames, zoomed on one leg pair. The user sees
  faults there that the overlap number hides (a sliding shoulder, a spiky elbow).

Change one thing at a time and keep it only if a number or a picture improves. Two plausible tweaks made the lion's
front legs worse (0.70 to 0.66) and were taken back.

## 9. Videos

```bash
PY S/refmatch.py overlay W/ref W/match W/calib.json W/ov 90 --joints W/j2d.json
ffmpeg -stream_loop 2 -framerate 30 -i W/ov/%04d.png -pix_fmt yuv420p overlay.mp4
B  S/render_views.py -- W/walk.blend W/solo
ffmpeg -framerate 30 -i W/solo/frames_side/%04d.png -framerate 30 -i W/solo/frames_q/%04d.png -filter_complex hstack -pix_fmt yuv420p walk.mp4
```

`retime.py` changes the speed of a finished clip. On Windows ffmpeg has no `-pattern_type glob`; use `%04d`.
