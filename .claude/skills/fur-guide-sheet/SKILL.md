---
name: fur-guide-sheet
description: Turn an image of a stylized furry character (single view or multi-view character sheet) into two groom reference images - first the same character with all fur removed (bare body), then that body with sparse XGen-style fur guide strands drawn on it, coloured by region. Use when the user gives a furry character or animal image and asks for XGen guides, strand guides, groom guides, fur flow, a furless / bald / "tuysuz" body, "tuyleri kaldir", "guide ciz", or a groom reference sheet.
---

# Fur guide sheet

Input: one image of a stylized furry character. A character sheet (several views in one image) is the best input; a single view also works.

Output, always in this order:

1. `<name>_body.png`: same character, same views, no fur
2. `<name>_guides.png`: the body from step 1 with fur guide strands on it

Never draw guides straight onto the furry image. The guides must root on the skin, so the body has to exist first.

## 0. Read the input

Look at the image yourself and note these; they fill the `{...}` slots in the prompts:

- `{CHARACTER}`: species and type, e.g. "long-tailed macaque"
- `{VIEWS}`: the views and where they sit, e.g. "four views: large 45 degree view on the left half, side view top right, front and back views bottom right". For one view: "single view"
- `{BARE}`: areas already without fur, e.g. "face, ears, palms and soles"
- `{FLOW}`: fur direction per region, read from the image, root to tip
- `{LONG}` / `{SHORT}`: where the fur is long and where it is short
- `{REGIONS}`: one flat colour per region (default palette below)
- Clothing or props: keep them in both steps if they are in the input, and say so in the prompt. Never add any.

If no image file or attachment is available, ask for it. Do not invent the character.

## Generating or prompt only

Image generation costs credits.

- The user asks for the images ("uret", "generate", "run it"): generate with the connected image tool (e.g. Higgsfield), using a model that edits a supplied image and keeps the rest unchanged. Check the cost first and state it.
- Otherwise: give the two filled-in prompts and say which image to attach to each. Do not generate.

Keep the input's aspect ratio and use the highest practical resolution; thin strands break up at low resolution.

## 1. Remove the fur

Attach: the furry image.

```text
Use the attached image as the exact base. Keep the same {CHARACTER}, same pose, {VIEWS}, same layout, same scale, same camera angles, same lighting and background. Remove all the fur completely and reveal only the body underneath: a clean, smooth, furless body sculpt with natural, correct anatomy for this animal. The body is slimmer than the furry silhouette, because the fur volume is gone: thinner neck, limbs and tail, clear cheeks and jaw, soft readable muscle and bone forms at the shoulders, elbows, ribcage, hips and knees. Keep the original stylization and head-to-body proportions. These parts stay exactly the same: eyes, {BARE}. Joints, hands and feet stay in the same position. Surface is smooth matte medium-gray clay, no fur, no hair, no stubble, no fur texture, no wrinkled skin, no wounds. Nothing added. Identical body in all views. No text, no labels, nothing cropped.
```

Check before step 2, by looking at the result:

- no fur left (cheeks, chest and tail tip are the usual leftovers)
- the silhouette really got thinner, not just the furry shape smoothed over
- pose, view count, layout and scale match the input
- the body agrees between views; the tail has the same length

If one fails, redo step 1 with a sentence that names the problem. Each redo costs again, so tell the user. A wrong body makes step 2 useless.

## 2. Draw the strand guides

Attach in this order: image 1 = the body from step 1, image 2 = the original furry image.

```text
Image 1 is the furless {CHARACTER} body, image 2 is the same character with fur. Keep image 1 exactly the same: same body, pose, {VIEWS}, layout, scale, lighting and background. On top of the gray body, draw XGen-style fur grooming guides that describe the fur of image 2: sparse, evenly spaced, thin, clean, single guide curves, each rooted on the skin and rising slightly off the surface, then bending along the fur direction. Match the fur flow and length of image 2: {FLOW}. Longer guides on {LONG}; short guides on {SHORT}. No guides on {BARE}. Guides never cross each other, neighboring guides flow smoothly in similar directions, left and right sides of the body are symmetrical. Color the guides by region in flat bright colors: {REGIONS}. The same region has the same color in every view. The gray body stays clearly visible between the guides. Not dense fur, no fur clumps, no arrows, no text, no labels, nothing cropped.
```

Default `{REGIONS}`: head and cheeks orange, neck and chest yellow, back and sides cyan, belly green, limbs magenta, tail red. Drop regions the character does not have.

Check:

- the body is unchanged from step 1
- strands are separate curves, not dense fur, and start on the skin
- direction and length match the furry image
- bare areas are empty
- region colours match between views

## Example: macaque character sheet

- `{CHARACTER}`: long-tailed macaque
- `{VIEWS}`: same four views (large 45 degree view on the left half; side view top right; front and back views bottom right)
- `{BARE}`: face, ears, palms and soles
- `{FLOW}`: from the brow back over the head, outward and down on the cheeks, down the neck, backward along the back, down and backward on the sides and belly, down the limbs toward the hands and feet, along the tail toward its tip
- `{LONG}`: the cheeks, shoulders, chest and back
- `{SHORT}`: the lower limbs, hands, feet and around the face
- `{REGIONS}`: default palette

This is a starting point. If the actual image shows different flow or lengths, follow the image.

## Hand over

Show furry input, body and guides together, and name any check that failed. Save next to the input image; never overwrite the input or an earlier result (add `_v02`, `_v03`).

Say plainly what the result is: a painted groom reference (flow, length, regions). It is not XGen data. Real guide curves are made in Maya on the 3D mesh. Use the body image, not the furry one, to model the 3D body.
