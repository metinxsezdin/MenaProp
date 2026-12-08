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
