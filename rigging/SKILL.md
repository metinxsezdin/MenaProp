---
name: rig-prop
description: Rig a MenaProp object in Blender so its parts can move in Unity (lid, door, wheel, lever, needle, handle, a bending tail or strap), with optional animation clips. Use when the user asks to rig an object, add bones, make a part open / turn / swing, or wants a rigged or animated FBX. Claude plans the bones from pictures and Blender builds them; no Tripo and no credits.
---

# Rigging a MenaProp object

You plan the rig by looking; two Blender scripts in this folder do the mechanical work. Nothing here spends credits
and nothing touches the object's finished results: everything is written to a `rig/` folder inside the object's run
folder.

- `rig_inspect.py`: pictures of the model with its connected parts in colours, and their numbers and positions.
- `rig_build.py`: builds the armature and the weights from your spec, renders check pictures, exports the FBX.

Blender is the `blender` path in `%LOCALAPPDATA%\PropPipeline\config.json`. Always run it as
`"<blender>" --background --factory-startup --python <script> -- <arguments>`.

## What you need from the object

In the object's run folder (`<runs>/<name>_tripo/`): the low-poly `<name>_low.fbx` and the Unity maps
`substance/<name>_AlbedoTransparency.png`, `_MetallicSmoothness.png`, `_Normal.png`. If the low-poly is missing the
object has not finished: say so and stop.

## Steps

1. **Understand the request.** What should move, around what, how far? If the user did not say, decide from the
   object (a chest: the lid opens about its back edge; a compass: the needle spins about its pin) and say what you
   chose. One bone per part that moves on its own, plus a `root` bone that holds everything else.
2. **Inspect.** `rig_inspect.py -- <name>_low.fbx rig` writes `rig/inspect.json` and `rig/inspect_<view>.jpg`
   (front, back, right, left, top, persp). READ the pictures and the JSON. Positions are Blender world space: Z up,
   metres; front = seen from -Y, right = seen from +X. Which side is the model's own front differs per model, so
   trust the pictures, not the axis names.
3. **Decide how each moving part is picked.**
   - It is its own island (its own colour in the pictures): `{"bone": "lid", "islands": [3]}`. The best case.
   - It is fused into a bigger island: pick its vertices with a `box` (min / max corners) or a `plane` (a point and
     a normal; everything on the normal's side). `islands`, `box` and `plane` in one entry are combined (all must
     hold). The cut follows existing edges, so a fused part bends at the seam instead of separating cleanly: tell
     the user when that is the case. A clean split needs the part separated in the mesh ("Edit mesh in Blender" in
     the app).
   - The thing bends as a whole (rope, tail, strap, cloth): use `"bind": "auto"` with a chain of bones along it.
4. **Place the bones.** A bone's `head` is the pivot: the point the part turns about (the hinge line, the pin, the
   axle centre). Its `tail` gives the direction; point it along the part. Rotation in poses and clips is in the
   bone's own axes, XYZ degrees, with **Y running along the bone**: turning about Y spins the part around the
   bone's length (a wheel on an axle whose bone lies along the axle, a compass needle whose bone points out of the
   dial); turning about X or Z swings it (a lid whose bone runs from the hinge towards the front edge opens with X).
   The first bone in the list is the root; put it at the bottom centre pointing up.
5. **Write `rig/rig_spec.json`** (the format is at the top of `rig_build.py`). Paths are relative to the spec file.
   Include `maps` so the check pictures are textured and the FBX material is bound. Add one pose per moving part at
   its far position, and animation clips if the user asked for them (or if an obvious one helps: `Open`, `Spin`).
6. **Build.** `rig_build.py -- rig/rig_spec.json`. It prints `RIG WARNING ...` lines and `RIG DONE ...`, and writes
   `rig/<name>_rigged.fbx`, `rig/<name>_rig.blend`, `rig/rig_bones_a.jpg` / `_b.jpg` (the bones as coloured cones
   seen through the model), `rig/pose_<pose>_a.jpg` / `_b.jpg` and `rig/rig_report.json`.
7. **Look at every picture.** Check, and fix the spec and build again until all hold (a build takes seconds):
   - each bone sits where the part really pivots (bones picture);
   - in each pose the part moved the way the user meant, about the right point, in the right direction;
   - nothing that should stay still moved, and nothing was torn or left behind (stray triangles in the old place
     mean the region missed vertices; a stretched skin means the region took too much);
   - `rig_report.json`: no warnings, every non-root bone has vertices, `unweighted` is 0.
   A wrong direction is the usual mistake: change the sign or the axis of the rotation, or move the head.
8. **Report** in plain words: which parts move and how, which clips exist, what is not clean (fused parts, a guess
   you made) and where the files are. Never say it works without having looked at the pose pictures.

## Rules

- Do not change `<name>_low.fbx`, the maps or anything outside `rig/`. A rig never alters the mesh or its UVs.
- Keep bone names short, English, without spaces (`root`, `lid`, `wheel_fl`): Unity shows them as transforms.
- At most a handful of bones for a prop. If the user wants a full character rig (a biped with fingers), say that
  this skill is for props and simple chains, and that a character needs a proper auto-rigger.
- In Unity: the FBX imports as a skinned mesh with the bones as child transforms and the clips as animation clips
  (Rig tab: Animation Type "Generic"). The three maps are bound by name as with the normal export.
