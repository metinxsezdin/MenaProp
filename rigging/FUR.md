# Fur on a MenaProp character (hair cards)

The app sent you here from the fur step of a character: a rigged four-legged animal. The message gave you the exact
paths: the groom script, Blender, the rig, the three pictures (furry, furless, guides), where to write the params and the
groom output. Nothing here spends credits. Change only the params file and the groom folder; the rig file is written by
the script's last run (`--save`), never by hand.

The script is `groom.py` of the fur-card-groom skill. Its docstring lists every param. The regions, the flow and the
skinning come from the rig by themselves; your job is the look: length, puff, droop, colours, bare spots.

## Steps

1. **Look** at the furry picture (length, volume, where it is long or short), the guide picture (flow, regions) and the
   furless picture (how much of the silhouette is fur).
2. **Write the params JSON.** Units: the animal is 2 long, its feet on z = 0, nose at x = +1. Start from these numbers
   for a fox-sized coat and change them to what you see:
   - `length`: head .045, neck .09, trunk .075, belly .06, chest .09, limb .04, paw .018, tail .12
   - `puff` (0..1): where the coat stands out as volume (a ruff, a brush tail)
   - `color`: the animal's real colours by region, as `#rrggbb` (sRGB); the furry picture may be grey clay, then use what
     the animal really looks like (the app gave its name)
   - when the body has its own colours (the app's "Colour the body on Tripo", attribute `albedo`), the cards take them by
     themselves (`color_from` is `body`): leave `color` out, and use `color_over` only for a region that must differ
     (e.g. paws a shade darker); check the body colour picture the app shows
   - `bare`: spheres on the nose and the eyes at least (`[x, y, z]` of the left side, `r`); read the positions off the
     check pictures
3. **Run** `"<blender>" --background --factory-startup --python <groom.py> -- <rig> <params> <groom folder> v01`
   (about a minute). It prints `FUR DONE` with the card count. Use a new version name for every run (`v02`, `v03` ...).
4. **Look at `renders/<version>_sheet.png`** next to the furry picture. Fix in the params and run again, at most four
   times. What was learnt on the blue monkey:
   - blades as wide as half their length look like leaves; 0.34 reads as fur (`width`)
   - "puffy" is not more lift: a high `lift` gives punk spikes; volume comes from `puff` (short wide clumps)
   - the defaults are now soft (the fox, 9 Dec 2026): tips blunt, clumps loose, normals mostly the body's. If the user
     wants softer still, lower `puff` where clumps look like leaves (a brush tail, a ruff) and give that region thin, close
     blades with `width_by` / `density_by` (fox: tail .18 / 2.0, chest .2 / 1.6, neck .22 / 1.4, head .24 / 2.2); the
     fur-card-groom SKILL.md table ("A soft coat") lists every param
   - too much colour difference between root and tip looks noisy on short fur
   - the flow must follow the guide picture; if a region runs the wrong way, say so (it comes from the bones)
5. **Finish** with the best params and `--save` added to the command, so the fur goes into the rig file.
6. **Answer** in plain words, in the user's language: what you set and why, what still differs from the picture, and
   that the phone LODs and the clips come after the user's OK.

## Rules

- Never rename `Lion`, `LionRig` or the object `Fur`: the LOD step, the clips and Unity find them by these names.
- Never start the LODs, the clips or Unity from here.
- If the pictures and the model do not belong together (another animal, another pose), say so and stop.
