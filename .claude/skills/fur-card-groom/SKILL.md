---
name: fur-card-groom
description: Build a real 3D fur groom on a furless character mesh from groom reference images - flow field, guide curves, opaque hair cards with normals transferred from the smooth body, subsurface rim, puffy clumps, Unity FBX and URP shader, all in background Blender. Use when the user has a 3D model plus fur / guide images and asks for groom, hair card, "tuy yap", "groom generate et", "guidelardan groom", "puffy yap", "siluet kabart", fluffy fur for Unity, or wants to continue the blue monkey groom. For painted 2D guide sheets use fur-guide-sheet instead.
---

# Fur card groom

**Two sets of scripts.** `scripts/monkey/` is the blue monkey's groom as it was made (regions placed by hand for that
mesh). `scripts/quadruped/` is the same technique for any animal the quadruped-walk skill rigged, and it is what MenaProp's
Character fur step runs (rigging/FUR.md tells the object's Claude what to do):

- `fur_sheet.py` four orthographic views of the rig (front, left, back, right): the input of the furless and guide pictures
- `shrink.py` the rigged body shrunk to a furless picture, measured per view (outline overlap before / after)
- `body_color.py` export the body for Tripo's texture, then take the textured copy's colours onto it ("albedo")
- `groom.py` the cards: regions and flow from the skin weights, look from a params JSON, colours from the body when it has
  them, every card skinned to its root, preview renders and a sheet
- `lods.py` phone LODs that stay skinned, with outline / colour measured against the full coat

In Unity the cards use `unity/FurCards.shader` (URP and Built-in; normals as imported, no shadows cast by the cards), and
quadruped-walk's scene builder and `QuadrupedFurLookdev` set it up. Measured on the fox (Unity 6000.6 URP, Linear): see
MenaProp's PIPELINE_NOTES.md, 2026-12-09 FUR.

### A soft coat (the red fox, 9 Dec 2026: what made it read soft, in order of effect)

The monkey's numbers give a crisp, "carved" coat. On the fox the user asked for softer three times; each step below was
measured against the one before in the same views. All are `groom.py` params (defaults are now the soft ones):

| Param | Monkey | Soft default | What it does |
| --- | --- | --- | --- |
| `normal_body` | .6 | .9 | share of the smoothed body normal at the root; the coat shades as one volume |
| `root_dark` / `tip_light` | .80 / 1.04 | .90 / 1.02 | root-to-tip shade; the monkey's contrast draws every card as a line |
| `jitter` | .05 | .02 | colour difference between neighbouring cards; more = speckled |
| `tip_round` | 0 | .5 | the last triangle shorter and wider: a blunt end, not a needle |
| `clump_gather`, `clump_width` | .62, 1 | .3, .8 | clumps whose tips meet read as star spikes |
| `lift` | .22 | .16 | blades lie closer; tips tuck under the next row |
| `width_by`, `density_by` | - | e.g. tail .18 / 2.0, chest .2 / 1.6, neck .22 / 1.4, head .24 / 2.2 | per region: thin, close blades instead of big clumps (with `puff` lowered there) |

- A tail or a ruff made of big `puff` clumps looks like a pile of leaves. Lower `puff` there (fox tail .9 -> .25, chest
  .7 -> .25) and give the region thin, close blades instead; the volume stays, the leaves go.
- Every step adds cards: the fox went from 15k to 23.5k cards (75k to 118k triangles). `lods.py` brings it back down.
- **Tips that fade** (`FurCards.shader`, keyword `_TIPFADE`, `_FadeStart` .55): past 55 % of a card (vertex alpha, root
  0, tip 1) pixels are dropped in a fixed screen pattern. The silhouette ends in wisps instead of points. Off it is the
  plain opaque shader; on, the pixel discard may cost on phones (not measured). The scene builder and the lookdev switch it
  on (`-nofade` on the lookdev to compare).
- **Behind the ears** the ear bones' weights reach onto the skull, and the ear's direction (up, toward its tip) pulled the
  fur there upward: the cards stood up and showed their dark roots. `groom.py` uses an ear's own direction only where its
  weight passes 50 %; below that the share runs back like the head's.
- **Sculpted tufts in the body** (Tripo makes fur tufts in the mesh): a thin one stands out through the coat (fox1: the
  cheek tufts, seen from behind). `groom.py` pulls them back first ("tuck": thinner than 2 cm by a ray straight in, or an
  open sheet the ray goes out of, and more than 6 mm outside the body smoothed 25 times; pulled back to 4 mm). Only on the
  head (`"tuck": {"bones": [...]}` for more): on the whole body it took 6 % of the body's outline and flattened the chest
  ruff, whose sculpted volume the coat needs. `"tuck": {"on": false}` leaves the body alone. The rig file gets the tucked
  body (with `--save`).
- **Never flip the normal on the back face**, anywhere the cards are drawn. Unity: the shader does not. A three.js
  viewer (MenaProp's 3D view): DoubleSide flips it by default and the coat looks like broken glass; patch
  `normal_fragment_begin` for meshes named `Fur*`.
- **Colours from the body**: when the body has a texture (Tripo `texture_model` on the imported body, unlit with
  `delight`), `body_color.py` writes it to the body as `albedo` and the cards take it (white chest, dark ear tips, without
  writing colours). Keep `albedo` out of the colour attributes the FBX carries: only `Col`, the root colour under the cards,
  must reach Unity, or the bright albedo shows between the cards as speckles.
- In Unity, the cards cast no shadow (they shadow each other into speckles), the subsurface colour is the tips' own colour
  lightened (never white or the monkey's blue), and a Gamma-space project must not convert the vertex colours.

Comes after `fur-guide-sheet`: that one paints the references, this one makes the 3D fur.

Input: furless mesh (GLB), the furry image (length, volume, colour), the guide image (flow, regions).
Output in `<job>/groom/`: versioned `.blend`, `.fbx`, `renders/<ver>_sheet.png`.

Worked example: `D:\menaworks\Nameless_Gate\monkey_groom_test\groom`, v04 (9 Dec 2026).

## The technique (from the Resting Relic wolf video)

https://x.com/RestingRelic/status/2130327542603174220

1. Fur is thousands of simple opaque shapes, spread by body region.
2. Vertex normals are projected from a smooth reference mesh, so the whole coat shades as one soft object. Without this it looks like broken glass.
3. Subsurface colouring: back light shows through thin fur at the silhouette.

## Steps

1. Look at all images. Note flow, long and short regions, bare areas, colours.
2. Copy `scripts/` into `<job>/groom/scripts`, create `<job>/groom/renders`.
3. `blender -b --factory-startup -P 01_prep.py -- <glb> <groom folder>`: decimates to 60k tris, renders six views (`prep_*.png`), saves `monkey_body_v01.blend`. Read the views and the bounding box.
4. Adapt `02_groom.py` to the mesh. **It is written for the monkey, not generic.** Change for a new character:
   - symmetry: midline straightening and mirror plane (monkey faces +X, up +Z, mirror on Y, length 1 unit)
   - region masks `head tail limb chest belly mane`, all by position
   - bare areas `face ear` and hands/feet; eye colour block
   - flow `D`, length `L`, `puff`, colours `C` and `skin`
   - object, material and file names; cameras
5. `sh run.sh <groom folder> vNN`, about 20 seconds. Always a new version; keep the previous script as `02_groom_vNN.py`.
6. Compare with the furry image side by side, fix, repeat. Show the failed versions too.
7. Open for the user: `blender <file>.blend -P open_view.py` in a new window. Never touch Blender windows the user has open.

## What worked and what did not

- Wide blades (width 0.50 x length) look like leaves (v01). 0.34 reads as fur (v02).
- Strong root-to-tip contrast looks noisy on short fur: 0.80 to 1.04. Clumps can take 0.60 to 1.10.
- Puffy is not more lift. Lift 0.5 to 0.7 with long clumps gives punk spikes (v03). Use `dome`: the blade rises first, then lies parallel to the body; clumps short and wide (v04).
- Walk each blade along the surface with closest-point steps, so it hugs the body.
- Make one half, mirror the cards and their normals.
- Vertex colour: RGB = sRGB fur colour, A = root 0 to tip 1 (thinness for the back light).
- Blender flips normals on back faces. The preview material therefore reads the `fur_n` attribute and does its own lighting; scene lights do nothing, the sun is the `SUN` node.
- Shade Smooth / Flat in Blender can destroy the transferred normals.

## Unity

- FBX import: Normals = Import (Calculate destroys the transfer), cameras and lights off.
- `unity/FurCards.shader`: URP, opaque, Cull Off, normals not flipped. **Never compiled or tested yet**, nor measured on a phone. Say so until it has been.
- Ask the master chat before opening any Unity project.
- The script reads the FBX back into Blender and prints the normal dot product; it should be about 1.

## Open items (monkey v04)

- colour brighter and more saturated than the reference
- cheek fur hides the ears from the front; a few strands cross them
- chest clumps look papery up close; pupils are crude
- body 60k + cards 60k tris: too heavy for phones, needs a low-poly body and LODs
- 74 non-manifold edges after mirroring; no rig or skin weights

## Phone version (`03_optimize.py`)

`blender -b --factory-startup -P 03_optimize.py -- <groom folder> <source ver> <new ver>`: fur only, writes LOD0-2, a fur-only FBX and a pixel comparison with the source. Monkey v04 to v06: 60,450 tris to 18,138 / 9,072 / 2,660.

- Rays from 40 directions count how visible each card is. Few cards are fully hidden (67 of 12,090), so the saving comes from thinning, wider survivors and 3 tris per card instead of 5.
- Compare each card with its own region and hand a removed card's weight to its neighbours. Ranking by visibility alone shaves legs, belly and tail bald (v05 LOD1 and LOD2).
- Symmetric halves are culled together. Scores are cached in `vis_<source ver>.npy`; delete it if the source changes.
- Cards are culled in the rest pose: check armpits and groin once there is a rig.
