---
name: quadruped-walk
description: Take a four-legged animal or creature (lion, fox, wolf, horse, dragon on four legs...) from a generated mesh to a clean rig, a hand-keyed walk, trot, gallop or one-off action (pounce, sit, lie down) in Blender matched to a reference clip, and to a Unity runtime rig that follows a target, turns, pounces, sits and idles without sliding paws. Use this whenever the user asks to rig or animate a quadruped, wants locomotion for an animal in Blender or Unity, asks what pose a creature model must be generated in, wants an animation matched to a reference video, or complains about a creature ("stiff walk", "stiff turns", "weights are off", "the wrist does not fold", "the legs click", "the paws float / slide / drag", "the neck stretches", "the head bobs"). Also use it before generating any animal model with Tripo, because the pose rules decide whether the rig can work. Also for a monkey or other primate walking on all fours (palms flat, long arms; see references/primate.md). Not for props with moving parts (that is rig-prop) and not for two-legged humanoids.
---

# Quadruped: model, rig, walk cycle, match to a reference

This is the route that worked for the MenaProp lion (December 2026), with every mistake that was made on the way
turned into a check. The short version of what was learned:

- **The model decides everything.** A mesh generated mid-stride, with the tail against a leg, or with a turned head
  cannot be fixed in the rig. Generate it in a neutral stand; best of all, generate it from the first frame of the
  reference clip, so it has the reference's proportions.
- **Measure, do not eyeball.** Reading gait and overlap by eye was wrong three times (near and far legs swapped,
  "ahead" read as "behind"). The scripts here measure paw contacts, silhouette overlap and frame-to-frame jumps.
- **Draw our bones on the reference.** That one picture shows whether a fault is in the rig (joint off in every
  frame) or in the animation (off in some frames). It found the hock joint, the elbow joint and the hind-leg motion.
- **Show the user early and often.** Every real improvement came from the user looking at a video and naming one
  thing. Send a video after each change and say what was measured and what was not.

Everything runs headless: `blender --background --factory-startup --python <script> -- <args>`. The measuring script
`refmatch.py` is plain Python and needs Pillow and numpy. Use ffmpeg to split and join frames. Work in a scratch
folder outside the repository, never in the user's running app or their runs folder.

Read the reference file for the stage you are in; do not load them all up front.

| Stage | Read |
| --- | --- |
| Before generating a model, or judging one | `references/model.md` |
| Rigging, animating, matching (cycles, and one-off actions: jump, pounce, sit) | `references/workflow.md` |
| Unity: following, turning, foot lock, gaze, idle, sit | `references/workflow.md`, from "In Unity: corrections at run time" |
| Something looks wrong, or the user names a fault | `references/troubleshooting.md` |
| A primate on all fours (monkey, macaque): long arms, palms and soles flat, a shoulder that slides | `references/primate.md` |
| Judging whether a walk is right at all (gait, weight, overlap) | `references/animation-checklist.md` |

## Starter kit: the fox

A finished animal ships with the skill, so nobody starts from nothing (and nothing is paid for to try it):

- `assets/fox/rig.blend` - the fox, mesh and 37-bone rig (three neck bones, two helper bones at the tail's root, rigid skull, two bones per ear from `scripts/add_ears.py`). `assets/fox/mesh.blend` is
  the mesh before rigging, `assets/joints_fox_example.json` the joints it was built from.
- `assets/fox/ref_walk.mp4`, `ref_trot.mp4`, `ref_pounce.mp4`, `ref_pounce_4cam.mp4`, `ref_gallop_4cam.mp4` - the reference clips its
  animations were matched against.
- The params and clip JSON files in `assets/` are the animations themselves. FBX files are not in the repository;
  one command builds all eight (walk, trot, lope, gallop, pounce from a stand, pounce out of the trot, sit, lie) in half a minute:

  `python scripts/build_fox_clips.py <out_dir> [--unity <UnityProject>]`

  With `--unity` it also copies the FBX and the run-time scripts into the project; then menu
  MenaProp > Quadruped > Build chase scene, and Play. `references/workflow.md` ("In Unity") says what the scripts do.
  Tail, ears, throat, cheeks and belly move by themselves there ("In Unity: soft motion"); a button in the Game view switches it off.

Use it to learn the route on something that works, to try a change to a script (rebuild, compare), or as the animal
when the user only wants the Unity side.

## The route

1. **Reference clip.** A side-view walk cycle, animal facing left, plain backdrop, walking in place. If there is
   none, write prompts for one (`references/model.md` has the image and video prompts). Split it into frames.
   Once a rig exists, further clips come from MiniMax H3 running locally in ComfyUI with the 4-step Turbo Fusion
   LoRA (`scripts/side_render.py` or `scripts/sheet4.py` for the start picture, then `scripts/h3_local.py`; no credits).
   A reference to match against is made from the picture and the prompt only: never give it our own clip as
   `--ref-video`, or it copies our motion and the match proves nothing.
2. **Model.** Generate from the clip's first (standing) frame with Tripo image-to-model: Smart Mesh P2
   (`Nexus-v2.0-20260801`), quad, `face_limit` 25000, `symmetry` true. Paid: only with the user's go-ahead, and
   never retry a paid step on your own.
3. **Inspect.** `inspect_mesh.py`. Every CHECK line must pass and the ten pictures must look right. If one fails,
   regenerate; do not rig a bad model.
4. **Joints.** Write a joints JSON from the PROF lines and the reference (`assets/joints_lion_example.json` is the
   lion's). `build_rig.py` builds 29 bones (31 with a three-piece neck), binds, and cleans the weights. Look at its four check pictures.
5. **Calibrate the camera.** `refmatch.py calib` on the standing frame, then `match_cam.py` for the rest pose and
   `refmatch.py iou` on that one frame. Above 0.90 means the camera and the model match the reference.
6. **Read the gait.** `refmatch.py paws` on the reference gives touch-down and lift-off frames and positions for
   each paw. From these come cycle length, duty, swing phases, stride and the stance offset.
7. **Walk.** `walk.py` with a params JSON. Planted-paw miss and target miss must both print 0.0000.
8. **Match and diagnose.** Silhouette overlap alone misses whole errors (a monkey's arms half a cycle out read 0.79
   either way): draw our bones on the reference and use tracked points (workflow, "Tracked points") before tuning.
    `match_cam.py` for the clip, then `refmatch.py iou` (one number per region),
   `refmatch.py sync` (time offset, on the first render), `joints2d.py` + `refmatch.py bones` (our bones on the
   reference), `pops.py` (clicks), `pawheight.py` (paws on
   the ground), `refmatch.py head` (head height against the reference). Change one thing, measure
   again, keep it only if the number or the picture improved.
9. **Show.** `refmatch.py overlay` + ffmpeg for the overlay video, `render_views.py` for our model alone. Send both.
10. **Deliver.** `walk.py` already wrote the FBX. Say plainly: in place (no root motion), how many cycles, whether
    front and hind speeds are equal, and that it has not been tried in Unity unless it has.
11. **Unity, if wanted.** Copy `assets/unity` and the FBX into a project (`build_fox_clips.py --unity` does it for the
    fox), build the chase scene from the menu, and run `QuadrupedDemoBuilder.BuildChaseAndTest` (and `GallopChangesAndTest` after touching the gaits) in batch mode on a COPY
    of the project: it prints paw slide, landing distance, turning and sitting. Film a change as well, the numbers do
    not show stiffness. A changed default in a script reaches a scene only when the scene is built again.

MenaProp runs this route as its Character workflow (`app/character.py`; the rig step's instructions are
`rigging/CHARACTER.md`): model, check, rig, the seven clips on the new rig with the fox's measured params, reference
clips from `sheet4.py` + `h3_local.py` (or Higgsfield), and Unity. It does not match a new animal to its own
reference clip (steps 5-8): the clips are the fox's, fitted to the new rig.

## What to tell the user, every time

- What was measured: overlap per region, paw slide, the biggest per-frame turn.
- What was only looked at, and what was not checked at all.
- What it cost (Tripo generations, Higgsfield images) and what is still wrong.
- One question about the next thing, not a list.

## Conventions the scripts share

- Mesh object `Lion`, armature `LionRig` (the names are historical; any quadruped uses them).
- Z up, facing +X, nose at x = +1, tail tip at x = -1, feet on z = 0, left side = +Y. Units are "body lengths / 2",
  so the thresholds in `build_rig.py` (a few centimetres here and there) hold for any animal of similar build.
- Bones: `hips` (root), `spine_a/b/c`, `neck`, `head`, `tail_a..e`,
  `arm_{left,right}_{shoulder,a,b,c,finger}` (shoulder blade, upper arm, forearm, paw, toes),
  `leg_{left,right}_{a,b,c,d}` (thigh, shin, paw, toes). Front legs hang from `spine_c`, hind legs and tail from `hips`.
- Angles in `walk.py` are degrees about the sideways axis, positive = folded back.
