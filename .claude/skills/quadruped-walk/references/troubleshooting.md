# What went wrong on the lion and the fox, and what fixed it

Find the symptom (often in the user's own words), read the cause, apply the fix. The order is roughly the order the
problems were met. "Measured by" says how to confirm it instead of guessing.

## Model

| Symptom | Cause | Fix |
| --- | --- | --- |
| Tail tip stretches to a hind foot in every frame | Model generated with the tail against the leg: the mesh joins them. No weight edit helps | Regenerate in a neutral stand with the tail clear |
| One hind leg shorter, lifted in the rest pose | Model generated mid-stride | Regenerate. Straightening the leg in Blender and applying it as rest pose never fully worked |
| Two animals in one model | Text prompt | Keep the bigger loose part, or regenerate from an image |
| "The head is crooked" | Text-to-model, even with symmetry on. Paw symmetry checks still passed | Generate from an image with the head in line with the spine; look at the head close-ups |
| Mane and muzzle in shards | P2 at the default 5000 faces | `face_limit` 25000 |
| Hind paws 14 cm staggered | Pure side image whose prompt asked for the far legs to be offset | Use the slightly angled view, or the reference's first frame |
| Head turned in the model | Reference image had the body at three-quarter view and the animal looking at the camera | Head in profile, same direction as the chest |

## Rig and weights

| Symptom | Cause | Fix |
| --- | --- | --- |
| "There is a problem with the bones" and the mane swings with every step | Bone heat gave the whole mane and chest to the shoulder-blade and upper-arm bones | The clean-up in `build_rig.py` (torso and mane to the spine). Measured by colouring vertices by dominant bone |
| Leg hinges out of a frozen chest, hard crease at the elbow | That clean-up cut the upper arm too hard | `arm_masks`: shoulder and triceps muscle follows the upper arm, softly |
| "The shoulder comes too far forward" | Shoulder blade swung 14 degrees with the reaching leg (7 cm at the shoulder), and the upper-arm weights reached past the point of shoulder | `scap_amp` 4, `arm_front` -0.05 |
| Sharp spike behind the elbow | The point of the elbow stayed with the chest while the forearm turned | `elbow_tip` bound to the forearm with a wide soft radius |
| Forearm bone runs along the back edge of the leg | Elbow joint placed on the point of the elbow | Joint inside the leg, 4-5 cm ahead of the point |
| "The wrist does not fold" | Three-bone IK to the paw: the solver keeps the wrist nearly straight; only the toes were curled | Two-bone IK to the wrist, paw bone aimed separately, wrist angle keyed |
| Only the paw flips, low down (lion) | Wrist joint on top of the paw | Was moved to about 40 % of elbow height on the lion. Do not carry that number over: read the bend off a folded-leg frame of the reference (workflow 3) |
| "The front wrists are far too high, they belong right above the paw" (fox) | The lion's 40 % rule put the wrist at z 0.20; the reference bends at 0.12, just above the paw | Wrist joint where the reference's folded leg bends. Front-leg overlap of the walk 0.643 -> 0.664 |
| "The lower hind legs do not rotate right" | Hock joint 4 cm too high, and the hind leg was animated flat-footed | Hock on the rear-most point of the leg; hind stance and swing rewritten from the reference (see workflow 7) |
| Hind paw curls into a hook when the toes fold; only its tip turns | The paw-ball joint sat in the middle of the paw pad (5 cm ahead of the leg), so the toe bone held only the front half of the paw. Seen when the hind toes were let hang limp (fox) | Ball joint where the paw meets the leg: x at the leg column's middle (PROF H lines above the paw), z at the top of the paw (0.07 on the fox, not 0.035). The whole paw then turns as one piece. Hind overlap 0.686 -> 0.703, and the 1 cm sink after landing went away |
| "Our neck stretches" (like dough) when the head goes down; mane torn, head tucked under the chest | One neck bone hinged at the top of the withers. Seen on the fox sniffing the ground: 60 degrees on that one hinge. It was first blamed on the reference ("the generated fox stretches its neck") because no pose of that rig could reach the tracked head points - the rig was the reason | `neck_base` + mid-neck points in the joints JSON (workflow 3): three neck bones starting inside the neck's base. Tracked head points 12 -> 6 cm away, nape smooth |
| "There is a problem with the forearms": lower leg bends like a hose, no wrist | Wrist weights blended over 12 cm after the smoothing passes | `joint_blend` 0.03 in the joints JSON |
| Front legs hang straight while the reference folds them (crouch, leap) | Hand-read paw keys; the outline cannot see a folded leg in front of the chest, and `--legs` may move a paw only 5 cm | Tracked points + `fit_pose.py --legs --tracks 4`: a tracked leg follows its spots |
| Hidden far leg folds its wrist backwards after a `--legs --tracks` fit | It was fitted to spots seen only by the front camera, which shows height but not forward-back | Fixed in `fit_pose.py`: leg tracks count only from cameras that see forward-back; a hidden leg follows its mate |
| "The chest shrinks, the front legs go wrong" (sitting, lying, head down) | The breast was weighted to the neck bones; the forearm's weight reached the ribs; the upper arm was half as long as it should be | `chest_split`, `elbow_r` 0.13, shoulder joint up and forward (workflow.md, section 3). Rebuild every clip |
| Something is wrong with the belly and the tail: belly fur crumples, the tail kinks or comes off the rump | Blurred weights along the trunk, leg weight on the middle of the belly, tail bones above the tail's middle line | `trunk_split`, `tail_split`, `belly_free`, tail joints on the centre line (workflow.md, section 3); then `lay_tail.py` again for sit and lie |
| The tail's root is pinched or wrung when it sits or lies | 130-150 degrees in one joint; neighbouring keys turning opposite ways round | `tail_helpers` 2, root joint on the top line, `lay_tail.py` (workflow.md, section 3) |
| A crease in the flank above the thigh when it lies down | The blend from trunk to thigh is too narrow for a thigh turned level | `smooth_regions` at the hip: `repeat` 5 -> 25, and the hip joint 5 cm further forward in the pose. `spatial_smooth` there tore the tail's root. Walk and trot overlap did not change |
| Black hole at the shoulder when the front leg folds | `spatial_smooth` box reached down over the upper arm and mixed neck weights into it | Keep the box above the shoulder joint |
| "No, it is deformed - the skull must be rigid": the head bends, the ears lean and smear when head and neck turn against each other | Bone heat and every smoothing pass let the neck bones into the head: fox ears followed the head bone by only 46-76 %, the muzzle carried 2-7 % of neck. It only shows once something turns the head hard against the neck (a gaze at its own feet, a sit) | `build_rig.py` now makes everything on the head's side of the skull-base joint follow the head bone alone (`skull_rigid`, on by default; `skull_back`, `skull_blend`), fades over 10 cm behind it and averages the fur shells in that band by distance. Rebuild the rig and re-export the clips: the weights live in the FBX |
| A hole opens between the mane / ruff and the back when the neck bends | The mesh is separate shells pushed into each other; weight smoothing follows edges and never crosses between shells | `spatial_smooth` over the neck and mane (weights averaged by distance, across shells) |
| Skin stretched like a sheet from belly to knee | The mesh has a flank fold there; it stretches when the knee goes far back | Not a weight problem. Shorter hind stride lessens it; otherwise leave it and say so |
| Bone heat weights 0 vertices ("failed to find solution"), the script stops | The generated mesh has open edges / non-manifold parts (monkey body: 37 / 71); filling holes was not enough | Weight a watertight proxy (voxel remesh) and transfer the groups (workflow 3, primate.md) |
| "Shoulder problem": a web under the armpit, the chest dents when the arm moves (monkey) | The upper arm kept its skin only 18 cm above the elbow (a fox number), so the top half of a long upper arm belonged to the chest; the blade mask stopped at the fox's withers height, so the blade had no skin | Both now scale with the joints in `build_rig.py`; `arm_front` up for an arm whose front is ahead of the shoulder joint |
| "Fix the shoulder weights": chest creases when the arm reaches forward | The upper arm held a strip down the breastbone and a lobe on the ribs (seen only in a per-bone weight picture); the old clean-up skipped vertices within 3 cm of the middle line | `arm_limit` (workflow 3) |
| "The inside of the biceps looks strange", blotchy front of the shoulder | Arm swung out (`elbow_out`) and shoulder slid (`scap_slide`): the shared skin between arm and chest is a straight mix of two bones and stretches the mesh's fine detail. NOT weight jitter (smoothed, no change) and not normals (cleared, no change) | `shoulder_helper` (half-turning helper bone); the pole's twist of the upper arm is moved to the forearm by `walk.py` |
| Rig file saved under a bone's name | A loop variable named `name` overwrote the script's `name` argument | Fixed in `build_rig.py`; do not reuse argument names in loops |

## Animation

| Symptom | Cause | Fix |
| --- | --- | --- |
| Legs flung forward, floating | IK targets taken from `pose_bone.tail` (stale posed value) | Use `bone.tail_local` / `head_local` |
| A fitted clip looks mechanical although the overlap is high | Every body channel zigzags from key to key, all motion is in the side plane, both shoulder blades and all tail bones move as one | workflow.md, "The gallop", step 5 |
| The tail (or fur, an elbow) is under the ground in a sitting or lying pose | Angles set by eye; the ground plane hides it in every render | Print the lowest skin of each part; `lay_tail.py` for the tail |
| A forearm is under the ground in a landing or a play bow | The shoulder is lower than the upper arm is long, so IK puts the elbow under the floor (it shows after a change of the elbow joint) | Swing the shoulder blade back and lift the chest a little together: fox pounce scap +18, pitch -2 took 5.9 cm to 0.9 and the overlap from 0.851 to 0.839; lifting the chest alone (5 degrees) cost 0.08. Measure every frame |
| "Very stiff walk" | Only the legs moved | Pelvis and chest counter-rotation, separate bobs for each end, shoulder blade, head nod, travelling tail wave, 30 fps |
| "The head is too upright" then "make it look ahead again" | Lowering the neck also pitched the face down | Lower the neck, turn the head bone back up by about the same angle |
| Front paws through the ground after lowering the head | `spine_c` was pitched: the front legs hang from it | Never pitch `spine_c` for head carriage; use neck and head |
| Elbow thrown far out behind, shoulder lump | Body lowered too much, so the foreleg had to fold | `drop` about 0.014. (The reference does swing the elbow back at lift-off: that part is right) |
| Paw looks dragged, lands like a stick | Wrist moved at even speed; toes did not hang | `lead` 0.8 (the wrist reaches forward early), `toes` keys so the paw hangs limp mid-swing |
| "Our elbow goes too far back" at lift-off (monkey); tracked points said it was fine | IK without a pole bends in the side plane: the elbow goes straight back whenever the hanging hand's wrist comes near the shoulder; the wrist was also 24 cm behind the shoulder at lift-off | `elbow_out`; lift the hand earlier (`duty_arm` down, `off_arm` up so the landing stays). Print wrist-behind-shoulder per frame |
| "You moved the arm forward, not the shoulder" | `scap_amp` only turns the blade; the shoulder joint stays | `scap_slide` |
| "The arm stretches" | Arm straight through most of the stance and the shoulder joint travelling 27 cm | Print shoulder-to-wrist against arm length and the shoulder's travel; less slide needs a shorter stride |
| "The hind toes do not roll" (plantigrade foot) | Hind `toe_up` near the foot's stance end angle: the toes turned with the foot | `toe_up` near 0 so the toes stay flat while the heel rises |
| Arms half a cycle out of step with the reference, overlap still 0.79 | The outline cannot tell left from right; the generated monkey walked a lateral sequence, ours diagonal | Tracked points (`track_check.py`: near arm 26 cm off); match the footfall order the clip shows |
| Hind paw flat until it leaves | No roll onto the toes | `toe_up` 70 from `toe_start` 0.70 |
| "The front legs click" | Two causes: keys joined with ease-in-out (motion stops at every key), and the paw ball drove the wrist (the wrist jerked whenever the paw flipped). Measured with `pops.py`: 15, 3, 14, 4 degrees per frame | Smooth spline through the keys; drive the wrist / hock and derive the paw. After: 4, 6, 5, 5 |
| "The front legs click" again, on a faster cycle (fox, 40 frames) | Three things. The swing started and ended at zero speed while the planted paw slides at ground speed: a jolt at every lift-off and touch-down. The paw-flip keys were made for a 19-frame swing and turn 30 degrees a frame in an 11-frame one. And the stride was at the leg's full reach, where the elbow snaps straight | Swing leaves and meets the ground at the ground's speed (built into `walk.py`); gentler `swing` / `toes` keys for short swings; stride under full reach (shorter stride or a little more `drop`). Measured with `pops.py` |
| "The hind paws do not touch the ground" | The generated mesh had the hind paws 3 cm in the air in the REST pose (front paws on the ground). Measured with `pawheight.py`: 3 in every planted frame | `walk.py` plants each paw where its own skin meets the ground. Do not rotate the body level: that fixed the paws and dropped the body match from 0.91 to 0.83 |
| "The head does not stay like in the reference" | The head rode on the chest: it took the chest's bob (6 cm) plus a nod, while the reference keeps the head nearly still (3 cm) and at a different moment of the step. Measured with `refmatch.py head` | `head_z`, `head_bob`, `head_phase` in the params (the neck corrects each frame so the nose follows the reference's line), `nod` 0. After: nose height within 1 cm of the reference in every frame |
| "There is no wrist motion" although the wrist angle is keyed (fox) | The paw's fold was there (68 degrees mid-swing), but the wrist itself stayed 5-13 cm behind the reference in the first half of the swing, so the forearm leaned back with the paw and the leg read as one stiff stick. Also the landing leg kept a forward kink at the wrist where the reference lands on a straight leg. Measured by reading the wrist's position off close-up reference frames and printing ours from `joints2d.py` | `reach` 0.5 in the leg's params (the wrist does most of its forward travel early, then the paw unfolds under it; replaces `lead`), a quick fold right after lift-off (`swing` 42 -> 66 -> 68 in the first fifth), and the pastern in line with the forearm at landing (`swing` ends at -22, `stance` starts at -22). Front-leg overlap 0.610 -> 0.632. `reach` 0.65 and a stance that keeps the heel down to the end were both worse or out of reach |
| "Look, the wrist does not turn at all" (user drew the lines: reference = one bend at the wrist, then a straight paw; ours = a small bend at the wrist and a sharp one at the toes) | The `toes` keys were world angles close to the paw's own angle, so the toes kept their standing L-shape against the pastern (110 degrees all through the swing) and hung down: the eye reads the toe joint as the bend, not the wrist. Measured from the `joints2d.py` JSON: angle at the ball of the paw per frame | A lifted paw hangs limp: toes in line with the pastern. `toes` = the `swing` angle + the rest angle between the paw bone and the toe bone (fox: 73 degrees), back to 0 only at landing; `toe_up` 95 so the paw stands on its toe tips before it leaves. After: paw angle 171-180 for the whole swing, wrist bend 78 degrees, front legs 0.632 -> 0.641 |
| Hind paw floats flat and level through the swing | Same fault as the front paw: toes kept their standing angle. Also the hock rose 7-10 cm less than the reference early in the swing, and the lower leg reached forward less before landing | Limp toes (`toes` = `swing` + rest angle, up to 110), `lift` 0.11 with `lift_peak` 0.32, `swing` ending at -38 (lower leg well forward) and `stance` starting there. Ease the toes to under 30 by 0.86 of the swing or the toe tip dips 1-2 cm into the ground before landing (`pawheight.py`) |
| Overlap low on a first bake although the bones sit inside the reference limbs | The time offset is a frame off, or a touch-down was misread | `refmatch.py sync`, and list `paws` of the reference and of our render side by side |
| Trot looks high-stepping, stiff in the body | Walk values kept: 14 cm front paw lift, 1 cm body bob, body upright over the paws | Measure them on the clip: fox trot front lift 0.10, `bob_h` 0.027, `bob_c` 0.017, `body_x` 0.02 |
| Toes flip in one or two frames at lift-off on a faster gait (37 degrees a frame) | The toe-roll keys were made for the walk's longer stance | `toe_up` 70, `toe_start` 0.72, slower first `toes` keys: 25 degrees a frame, as a ramp |
| Kink in the paw's path near the ground | Hard clamp against the ground | Soft maximum instead |
| Paw slides 5 mm at full stretch | Leg cannot reach: body too high for the stride | Raise `drop` a little or shorten the stride; the miss line in `walk.py` must read 0.0000 |
| Wanted 40 % slower | - | `retime.py`, or a longer `cycle_frames` |

## In Unity

Details and numbers: `workflow.md`, "In Unity: corrections at run time".

| Symptom | Cause | Fix |
| --- | --- | --- |
| "The turns are stiff" | The body turned as one plank about its middle (chest against hips 7 degrees at most) | Shoulders steer, hips follow 0.35-0.5 s later, the back bends between them (`QuadrupedRig.bend`, `lean`, `tailLag`) |
| It swings round on four planted paws | The target moved while it crouched for the pounce and it squared up whatever the angle | It gives the pounce up (`giveUpAngle`) and walks after the target |
| The head goes under the chest when the target is behind | The gaze took the shortest way, through the ground | The gaze turns round the side, yaw and pitch limited apart |
| It circles a near target in a wide arc | A gait clip only goes straight: circle = speed / turning speed | Short quick steps in sharp turns (`sharpStride`, `sharpTempo`) |
| A paw drags round a sharp turn | Short steps lifted the paw 2.5 cm, under the height that counts as lifted, so the lock never opened | `stepLift`, `turnLead`, and the body waits for a paw at its limit (`TurnStrain`) |
| "The front paws are in the air while it sits" | The idle moved the paws with the chest; one dip in the pounce spoiled the learnt standing height | `BeginOverlay()` before anything is layered on; standing height = lowest of the last 2.5 s |
| "Is the head too far back?" (sitting) | The neck stood straight up, skull 14 cm behind the front paws | Neck 36 / head 6 in the sit clip: skull over the paws |
| Paws under or over the ground on hills | `groundMask` is empty, or the ground has no collider on that layer | Set it on the rig (and on the ball); the body then follows height and slope by itself |
| It slows to a crawl when the target moves aside during a run | The short-step turn for standing took over, or the target passed close by and it braked | Turn in an arc at speed (`runTurnSpeed`), no braking for a moving target (`movingTarget`) |
| A front paw drags 5-15 cm when the gallop drops back to the trot | The gaits were blended at a phase where one has the paw down and the other lifted | Begin the drop only where they agree (`gallopGateOut`; `paw_contacts.py` shows the phases, `GallopChangesAndTest` measures it) |
| It stalls when it breaks into the run | The change began at a phase where trot and lope put different paws down; the body's speed comes from the planted paws | `gallopGateIn` (0.30-0.45) |
| It speeds up or brakes all at once | The run came in at full pace, the wind-up counted while waiting for the gate, tempo and stride lagged the blend | Lope on short steps first (`lopeShort`), wind-up from when the lope is in, no smoothing during the blend, `gallopBrake` 10 |
| "Slow motion speeding up and slowing down" | Speed changed by the tempo, so the rhythm changed | Change the stride length, keep the cadence (`lopeSlow` 0.9) |
| The feet mix during a change of gait ("right, then suddenly left") | All four legs blended at one phase | Per-leg layers, each leg changes gait in its own swing (`legsInSwing`) |
| Galloping front paws slide on hills | The body's travel is smoothed and lags the paws while the speed keeps changing; the lag piles up in the locks | Smooth 0.12 s only while trot and run blend, 0.04 s otherwise |
| Everything looks like slow motion | The clips' cadence is about half a real animal's | `playbackSpeed` 1.3; scale change times with it |
| It drops from a full gallop into a trot as if braked by hand | The gaits differ four times in speed and only the blend eased it | Ease the tempo before the blend (`gallopSlow`, `gallopWindUp`, `gallopBrake`) |
| The tail is under the ground for a few frames while it sits or lies down | The clip's keys are clear of it, the frames between are not | Soft motion (`SpringChain` on the tail): it rests on the ground and is flattened there |
| No soft motion after Build chase scene | No ear bones in the FBX, or the FBX is not in `Assets/Fox` or `Assets/FoxChase` (no masks) | `add_ears.py` and build the clips again; move the FBX |
| `ref_masks.py` crawls (a frame every few seconds) | ComfyUI still holds the H3 models on the same GPU | `POST /free` to ComfyUI, or `h3_local.py --free` on the last run |
| A changed script default does nothing | The scene holds the old value | Build the scene again from the menu |
| Test pictures show a straight back and the same leg pose in every frame | The skin is not updated inside one stepped loop | `forceMatrixRecalculationPerRender = true` on the SkinnedMeshRenderer |


## Reading the reference

| Mistake | What happened | Rule |
| --- | --- | --- |
| Judging a match from the half-transparent overlay | It looked close; the user said "look at the differences directly as red and green". The red / green picture showed at once a head tilted back, a back riding 4 cm above the reference's, and a pelvis 8 cm too high in the crouch | `refmatch.py diff` first, the overlay only for showing |
| Forcing a value the fit had not chosen | The diff suggested the head should tip further down; setting it by hand moved the ears to the wrong place and the overlap did not rise. The red at the nose was the reference's neck stretching, not our head angle | Check what a red patch is (a pose, or the reference growing) before correcting it |
| Near and far legs swapped | From a real video I read the gait a half cycle off; a second model read the hind legs swapped and produced a diagonal gait | Decide near/far from which leg covers the other, and from `paws` segment width |
| Overlay misread | I read "ours is ahead" from a half-transparent overlay, shifted the feet, and the overlap got worse | Do not tune from the overlay by eye. Use `paws` and `iou` |
| Far-leg phase off | Far paws enter the ground band late (perspective) | Check far-leg phase against the overlay; the lion's far hind moved 0.05 earlier |
| Chasing a non-rigid reference | A generated clip stretched the swinging leg ~30 % and ran front paws 18 % faster than hind | Match timing and shape; do not expect a rigid skeleton to overlap every frame |
| Tuning that made it worse | Two plausible tweaks dropped the front-leg overlap from 0.70 to 0.66 | One change at a time; keep only what measures or looks better |

| Mask has a wide band under the paws | A soft shadow on the floor in the generated clip | `ref_masks.py` (BEN2). Fallback: `"shadow": 42`, `"fill": "small"` in the calibration |
| Overlap far lower than the pictures look | The mask, not the pose: check one reference mask by eye before tuning anything | Same |

| Paws under the ground or standing on their tips after `fit_pose.py --legs` | The fit turned the toes together with the pastern of a planted paw | Fixed in the script (planted toes stay flat). Always run `pawheight.py` on a fitted clip |
| Body, neck, head or tail go back and forth between keys | Each key was fitted on its own; the outline often allows two trade-offs | `--lam` (a price on leaving the line between the neighbouring keys), `--first-free`, several `--passes` |
| Elbow flips 50-80 degrees in one frame | No pole target on the leg IK; the wrist target passed close to the shoulder, or the fit added a paw entry on one key | Slower unfolding of the paw across that moment; delete fit-added paw entries; `pops.py` both sides |

## Things tried and set aside

- **MoCapAnything V2** (video to rotations for any skeleton): runs on Windows with 12 GB, but on our own rig the torso
  reared up and the steps were weak. One video and one rig only, so not a verdict on the tool.
- **Other models authoring the walk from the same brief** (Antigravity CLI, Orchestrator Argon and Neon High):
  each finished in 15-19 minutes with its own render-check rounds and obeyed the output rules. Argon's motion was
  the user's favourite once it read the gait correctly; neither folded the wrist. Useful as a second opinion and as
  a source of ideas, not as a replacement for the measuring loop.
- **A second model on the same brief, working blind** (Opus 5.5 as a sub-agent, fox trot): same rig, clip, skill and
  starting params, no sight of the first attempt. Scored with one camera and one script, each at its best time
  offset, the two came out level (0.816 and 0.815 whole) with different strengths: one had the better legs, the
  other the better body (lean, bob, time offset) - and the user preferred the second by eye. Taking the body of one
  and the legs of the other gave 0.828. Worth doing when a result has stalled: it costs no credits, about 30 minutes,
  and it reviews the skill as well (it found that `calib` ignored the grey backdrop and that the time offset was
  never swept).
- **Asking a second model to fix a clip, with the list of faults** (Opus 5.5 on the fox's pounce): overlap 0.803 ->
  0.817, sinking paws and body wobble gone, the three end steps re-read, and the fitting script reworked (smoothing
  price, paw rules, shoulder blades). What made the difference was handing over the faults that overlap does not
  measure, each as something to measure before and after.
- **A reference clip in four panels** (side, front, top, three-quarter in a 2 by 2 grid, one MiniMax H3 generation):
  side, front and three-quarter came out frame-accurately in sync (motion correlation 0.93-0.98 at zero lag), the
  top-down panel was frozen. The scripts here still fit the side view only; the other panels are for reading how
  wide the legs go and how the spine and tail swing.
- **A pole target on the leg IK** (to stop elbow flips): the usual pole-angle formula twisted the hind legs sideways on
  this rig (front-view overlap 0.89 -> 0.80) and the flip was not an IK flip anyway but a paw path that zig-zagged.
  Removed again. If it is tried again, check the rest pose from the FRONT before anything else.
- **Tripo's own quadruped rig and its one "Walk" preset**: not tried on the final model. Worth one test now that the
  pose is right; it costs credits.

## Still open

- The lion's clip is in place (no root motion) and was not tried in Unity; the fox's clips were.
- The lion's mane, belly and loose skin move rigidly. The fox has soft motion in Unity, for one animal at a time.
- The point of the elbow is still sharper than in the reference.
- The fox has a walk, a trot and a mousing pounce. Run, turn, idle and sleep clips do not exist yet.
- Hip joint placement cannot be measured from the silhouette: moving the fox's hip 3.5 cm forward and down and the
  knee 5 cm forward (so that the shin is 13 % longer than the thigh, as in real foxes) changed no overlap number,
  because the hock is driven by IK. It only changes how the haunch deforms; judge it from pictures with the user.
