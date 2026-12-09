# The model: what it must look like, and how to get it

## Why this comes first

Three lions were generated before one could be animated. The first was mid-stride with its tail curled onto a hind
foot: the tail tip stretched to the foot in every frame and no weight edit fixed it, because the mesh itself joined
them (27 polygons bridged tail and leg). The second stood well but its head was turned and tilted, and its mane was
shards. Only the third, generated from a picture with the pose fixed, could be rigged cleanly.

## Pose rules (from Meshy's rigging check, Animal Rigger Pro, Autodesk, Tripo's own notes)

- Standing on all four legs. Not sitting, lying, crouching, leaping, or mid-stride.
- Left and right legs side by side at the same position; legs vertical under the body, with clear gaps between
  each other and from the belly.
- Head level, pointing straight ahead in line with the spine. Mouth closed.
- Tail away from the hind legs and off the ground. Hanging behind the body is fine; touching a leg is not.
- One animal. No base, pedestal or ground piece.
- A T-pose means nothing for a quadruped: the neutral stand is the bind pose.

Sources did not say whether the mouth should be open, how bent the legs should be, or whether the tail should be
straight back or hanging. What matters in practice is that nothing touches.

## How to generate it

Best: **image-to-model from the first frame of the reference clip** (the standing frame). The mesh then has the
reference's proportions, the rest pose overlaps the reference at about 0.92, and matching becomes measurable.

Also good, and the cleanest so far (fox, December 2026): **a four-view orthographic sheet, then multiview-to-model**.
One image with a 2 by 2 grid (left side, right side, front, back; clay-grey sculpt on a light backdrop), cut into
four images, given to Tripo `multiview_to_model` as left / right / front / back. The same sheet goes to the video
model as an image reference for the walk clip (MiniMax H3 in Higgsfield, 8 s, 16:9), so model and clip show the same
animal: rest-pose overlap 0.90 with no hand calibration. The fox's first walk matched at 0.84 after four
measured passes.

Otherwise: make a reference image first, then image-to-model. A text prompt alone gave a crooked head even with
symmetry on.

Tripo settings that worked: `family: smart_mesh`, `model_version: Nexus-v2.0-20260801` (P2), `quad` default,
`face_limit: 25000`, `symmetry: true`, `texture: false`. At the default 5000 faces the mane and face broke into
loose shards. Expect ~27,000 faces, about 10-20 % triangles, and thin whisker geometry.

View angle of the reference image:

| View | Result |
| --- | --- |
| Side and slightly from the front (~25 degrees), head in profile | Best: all four legs visible, paws symmetric |
| Pure side view | Head fine, but asking for the far legs to be "slightly offset so they show" made the hind paws 14 cm staggered |
| Three-quarter front with the animal looking at the camera | Head comes out turned. Do not use |

### Image prompt (worked; swap the animal and the mane sentence)

```text
3D character turnaround reference image of a single adult male lion with a full mane, standing perfectly still in a neutral rest pose, seen from the side and slightly from the front (about 25 degrees), camera at the lion's shoulder height. The lion is NOT looking at the camera: its head, nose and eyes point exactly in the same direction as its chest and spine, straight ahead, so the head is seen almost in profile, level, not turned, not tilted. Mouth closed, both ears upright. All four paws flat on the ground, the four legs straight and vertical under the body, front legs side by side, hind legs side by side, all four legs clearly visible and separated with gaps between them, not walking. The tail extends straight backward and slightly down behind the body, well away from the hind legs, not touching the legs or the ground. Clean smooth sculpted fur with clear solid forms, compact mane without loose flying strands. Plain flat light gray studio background, soft even lighting, no cast shadows, no ground plane, no props, entire animal including the tail tip in frame with margin, centered.
```

### Four-view sheet prompt (worked first try; swap the animal)

```text
Orthographic character model sheet of ONE red fox, four views of the exact same fox arranged in a clean 2 by 2 grid with equal square cells and wide empty margins between them. Top-left cell: exact left side view, fox facing left. Top-right cell: exact right side view, fox facing right. Bottom-left cell: exact front view, fox facing the camera. Bottom-right cell: exact back view, fox seen from directly behind. Flat orthographic projection, no perspective, same scale and same ground line in every cell. The fox is an untextured matte medium-gray clay sculpt, 3D render, smooth clean sculpted forms, compact fur shapes with no loose flying strands. Neutral symmetric standing rest pose for rigging: all four paws flat on the ground, the four legs straight and vertical under the body, left and right legs side by side at the same position with clear gaps between all legs, not walking. Head level, pointing straight ahead in line with the spine, mouth closed, both ears upright. The bushy tail extends straight backward and slightly down behind the body, well away from the hind legs, not touching the legs or the ground. Plain flat very light gray studio background, soft even lighting, no cast shadows, no ground plane, no props, no text, no labels, no arrows, no grid lines. Each view fully inside its cell with margin, nothing cropped.
```

For the clip, give the sheet as `image_references` and start the video prompt with "Seamless looping walk cycle of
the gray clay <animal> from the reference model sheet, shown once, as a single <animal>, exact left side view".

### Reference clips on this computer: MiniMax H3 in ComfyUI (the default, no credits)

Once the animal is rigged, make every further reference clip locally:

1. `blender --background --factory-startup rig.blend --python scripts/sheet4.py -- start.png` renders the animal's own
   model as a four-view picture (side facing right, front, top with the head to the left, three-quarter), small and
   low in each panel so a jump stays inside.
2. `python scripts/h3_local.py start.png prompt.txt clip.mp4` sends it to a running ComfyUI. The picture is the
   reference `<Picture 1>` and is pinned as the first and the last frame, so the clip starts and ends in the rest pose
   and the four panels stay in sync. MiniMax H3 reference model (pruned int8) with the 4-step Turbo Fusion LoRA from
   `lightx2v/Minimax-H3-Turbo-Fusion`, the file in `pruned/` (`..._4step_v1.0_lite_r32_pruned_comfyui`, 819 MB);
   Euler, shift 12 / 3, 4 steps, 1280x704, 8 s at 24 fps.

Measured on an RTX 3080 Ti (12 GB), fox jump, same prompt and seed: 4-step Fusion about 5 minutes, 8-step 8,
first-last-frame model without a LoRA at 20 steps about 20 minutes; the 4-step and 8-step clips were nearly the same
motion. The LoRA outside `pruned/` does not fit the pruned model: ComfyUI logs `ERROR lora ... adaln_proj ... shape`
for 384 layers and still runs, so read the log. Write the action as a timeline (`[0s-1.5s] ...`); ask for what you
want to see, in the picture's words ("a large clear gap of empty background between the paws and the ground"). A jump
asked as "straight up" came out as rearing on the hind legs three times out of three (five of five, two prompts).

More that held for the local clips (fox, December 2026):

- **One view when the clip is for keys.** `scripts/side_render.py` renders the rest pose from the exact side at 1280x704:
  four times the pixels of a four-view panel, and the side is all the keys are read from. Use the four views only
  when the other angles are needed. A four-view panel used for keys must be flipped (the tools want the animal
  facing left) and enlarged x2.
- **Calibration is free** when the start picture is our own render: px per metre = image width / the camera's ortho
  width (four-view panel: 640 / 5.6, x2 after enlarging = 228.6), nose and ground row from the first mask. The rest
  pose then overlapped the first frame at 0.94 with no nudging.
- **A reference to match against must NOT be given our own clip** (user, December 2026): the model then copies our motion and matching against it proves nothing. Prompt and start picture only. The monkey's walk generated that way showed what ours had wrong (stride half as long, hands landing far ahead); the one made from our clip looked like ours.
- **`h3_local.py` frees the GPU when the clip is saved** (ComfyUI unloads its models). With the H3 models still in VRAM, BEN2 masks ran at a frame every ~10 s instead of 1.3 frames a second. `--keep-models` skips it for a batch of clips.
- **Our own clip as a motion reference** (only for a NEW motion, never for a reference to match against). `side_render.py clip.blend --frames 1 90` renders a baked clip from the side;
  ffmpeg it to 24 fps and give it with `h3_local.py --ref-video` (`<Video 1>`). "The gait between the trot of
  <Video 1> and the gallop of <Video 2>" shows the model this animal's own legs and proportions. Keep each reference
  SHORT: two or three cycles, 39 frames (1.6 s). With 6.6 s and 4.8 s references ComfyUI died at the first step
  ("CUDA error: an illegal memory access" in sage attention). Restarted without `--use-sage-attention`, every step
  took three times as long (163 s instead of 50). With the references cut to 39 frames and sage attention on again it
  ran: so the length was the cause, keep sage on. Two short references still double the time of a step (about
  100 s on an RTX 3080 Ti at 1280x704).
- **Measure the gait before keying.** "Canter on the spot" (four views) gave a gallop with a level back: hind, hind,
  front, front, then 3 frames in the air, the planted paws going back 0.25 m a frame (6 m/s), a stride every 0.5 s,
  the same as our gallop. Only `refmatch.py paws` on the calibrated side panel showed it. A stricter prompt (single
  side view, every beat spelled out, "the two hind paws never land together") gave a stride every 0.6 s; read its
  footfalls the same way before using it. "Slow motion, half speed" gave neither a slower stride nor a clearer one.
- **A slow gallop, not a canter.** The single-view prompt that spelled out the three beats gave (measured, rest pose
  0.97 on frame 1): hind paws one frame apart, front paws three frames apart, then the air; a stride every 15 frames
  (0.63 s), planted paws back 0.17 m a frame (4 m/s). The gallop's order at two thirds of its speed. Usable as a step
  in speed between trot (1.2 m/s in the game) and gallop (5.7), not as a bridge between their footfalls.
- **Free the card before masks.** ComfyUI keeps the H3 models on the GPU after a job (11 of 12 GB). BEN2 on the same
  card then made a mask every few seconds; after `POST /free` (`h3_local.py` does it by default now) 1.5 a second, a 192-frame
  clip in about two minutes.
- **Frame-to-frame artefacts.** Legs on the same side merge and paws smear for a frame or two in fast strides; follow
  each leg by its speed when keying, as with the gallop.
- **The server can fall over**: a dead ComfyUI drops every queued job and the waiting `h3_local.py` exits with a
  connection error. Start it again and queue the jobs again; nothing is saved halfway.

### Walk-cycle video prompt (image-to-video, start frame = the side image)

```text
Seamless looping walk cycle of the lion, side view, animation reference. The lion walks in place on the spot, centered, never travelling across the frame. Slow relaxed four-beat walk cycle: left hind, left front, right hind, right front, evenly spaced, constant speed. Contact, down, passing and up poses clearly readable on every leg. Each front paw folds back at the wrist as it lifts, passes low, then opens and plants softly. Shoulder blades rise and sink alternately, spine sways side to side, hips roll. Head low at back level, steady, facing the walking direction, never turning to the camera. Tail hangs and sways slowly. Locked static frame, camera fixed, exact side view perpendicular to the body, no zoom, no pan, no cut. Plain light gray background unchanged, no ground, no shadows, no dust. The last frame matches the first frame so the cycle loops perfectly.
```

Negative field (write the thing itself, not "no ..."):
`camera movement, zoom, pan, cut, walking out of frame, head turning to camera, running, trotting, jumping, stopping, sitting, roaring, extra legs, missing legs, merged legs, morphing, second animal, dust, grass, ground texture, shadow, motion blur, text, watermark`

A generated clip is not rigid: in the lion's reference the swinging foreleg grew about 30 % longer in some frames,
and the front paws slid back 18 % faster than the hind paws. Treat it as a guide to timing and shape, not as metric
truth.

## Judging a model: `inspect_mesh.py`

Every CHECK line must pass:

| Check | Pass |
| --- | --- |
| loose parts | one big part; small bits (whiskers, mane tufts) are fine |
| ground contacts | exactly 4 |
| left/right paw offset | under 0.03 for front and hind |
| nose tip y | under 0.03 from the midline |
| head slices | symmetric, mean near 0 |
| tail lowest point | above 0.10 |

Then look at the pictures, the head close-ups above all. Paw symmetry passed on the lion whose head was crooked;
the user saw it in one glance.

If a check fails, regenerate (with the user's go-ahead for the credit). The only repair that is worth doing in
Blender is deleting a second animal or a base.
