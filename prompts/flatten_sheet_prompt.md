# Flatten sheet prompt (Higgsfield), universal

For step 2 of the prop pipeline: concept image in, flat parts sheet out. Attach the concept image as the reference.
Written 2026-12-05 from the lantern runs (see ../PIPELINE_NOTES.md). Change only the two lines in [BRACKETS].

Why each rule is there:
- Strict front-on, no ellipses, no visible top faces: when a band was drawn as a ring in perspective, Tripo rebuilt a ring.
- Brightness = height, flat frontal light: Substance turns the base colour into height. Directional shading on a smooth
  surface became lumps in the normal map.
- Curved parts unrolled, repeated parts shown once: the prop budget is 5k faces in total; relief comes from the normal map
  and the flat modules are bent or revolved afterwards.

## Prompt CURRENT (v5, 2026-12-05): agnostic + always flat + always oxidized silver

nc's test: v4 without the flat line gave wrapped pieces (rings, domes, cylinder cages) in silver; the v3-style
UV-unwrap wording gave flat pieces. v5 = v4 with the unwrap block built in, not optional.

```
Flat UV-unwrap parts sheet of the object in the reference image.

Break the object down into its separate modular building pieces, the way it would be manufactured and assembled, and show each distinct piece once, isolated, next to the others. A piece that repeats on the object is shown only one time, as a single reusable module. Use the reference only for the design: keep the exact shapes, proportions and ornament of every piece, complete what the reference hides, and do not add, remove or redesign anything. Do not copy the reference's perspective or its ellipses. Leave out everything that is not a solid piece of the object (light, flame, glow, glass, liquid, background).

IMPORTANT, the pieces are NOT drawn as 3D objects. Think of a UV unwrap, a sewing pattern or an unfolded papercraft net: every surface of the object is cut along one seam, peeled off and pressed completely flat on a table, then photographed from exactly above. The sheet shows flat 2D shapes with shallow relief, like stamped metal plates.
- Nothing is wrapped, rolled, bent or curved in depth. No cylinders, no rings, no hoops, no bowls, no domes, no cones, no cages, no tubes.
- Anything that goes around the object becomes a straight flat rectangle: straight horizontal top and bottom edges, straight vertical ends, its pattern evenly sized and spaced from one end to the other.
- Anything dome-, lid- or cone-shaped becomes one flat sector, like a slice cut from sheet metal.
- Strictly orthographic and front-on: zero perspective, no ellipses, no visible top, bottom, inner or side faces, no thickness visible. Holes are pure white background.

Material: antique oxidized silver on every piece, always, whatever the reference shows. Satin grey silver on the raised surfaces, dark oxidized tarnish in every recess, groove and carved line, so the relief reads clearly. Painted look, matte: no mirror reflections, no specular highlights, no glare, no environment reflections. Flat even front lighting, no cast shadows, no drop shadows, no gradients across flat smooth areas.

Pure white background, pieces arranged in a tidy grid with wide white gaps between them, same scale for all pieces, nothing cropped. Square image, 1:1 aspect ratio. No text, no labels, no numbers, no arrows, no extra objects.
```

## Prompt (v4, superseded by v5, 2026-12-05) - nc: "sadece moduler ayri parcalar, Tripo'nun parca bolme toolu gibi, daha agnostik"

No object name, no part list, no part-type rules. Material is ALWAYS oxidized silver (nc 2026-12-05: "silver oxidized, her turlu"), not clay. Works like Tripo's Asset Extraction: one image in, its modular pieces out.

```
Modular parts extraction sheet of the object in the reference image.

Break the object down into its separate modular building pieces, the way it would be manufactured and assembled, and show each distinct piece once, isolated, next to the others. A piece that repeats on the object is shown only one time, as a single reusable module. Use the reference only for the design: keep the exact shapes, proportions and ornament of every piece, complete what the reference hides, and do not add, remove or redesign anything. Leave out everything that is not a solid piece of the object (light, flame, glow, glass, liquid, background).

Each piece is shown front-on in a clean orthographic view, complete, unbroken and not overlapping anything.

Material: antique oxidized silver on every piece, always, whatever the reference shows. Satin grey silver on the raised surfaces, dark oxidized tarnish in every recess, groove and carved line, so the relief reads clearly. Painted look, matte: no mirror reflections, no specular highlights, no glare, no environment reflections. Soft even front lighting, no cast shadows.

Pure white background, pieces arranged in a tidy grid with wide white gaps between them, same scale for all pieces, nothing cropped. Square image, 1:1 aspect ratio. No text, no labels, no numbers, no arrows, no extra objects.
```

Optional line, add after the "Each piece is shown..." sentence when the pieces must be flat (UV-unwrap logic):

```
Every piece is unwrapped completely flat, like a UV unwrap or an unfolded papercraft net pressed flat on a table: nothing wrapped, rolled or curved in depth, no cylinders, no rings, no cones; anything that goes around the object becomes a straight flat rectangle with straight edges and an evenly spaced pattern.
```

## Prompt DETAILED (v3, 2026-12-05: flat like a UV unwrap, nothing wrapped; reference = nc's coloured concept render)

```
Flat UV-unwrap style parts sheet of the [OBJECT NAME] in the reference image, prepared for 3D modeling.

The reference is a coloured concept painting of the whole assembled object, seen slightly from above. Use it only as the design source: copy the exact shapes, proportions and ornament of each piece, and continue a pattern logically where the reference hides it behind the object. Do not copy the reference's perspective, its ellipses, its lighting, its colours, its glow or its outlines. Leave out everything that is not a solid built piece of the object: light, flame, candle, glow, smoke, glass panes, liquid, sparkles, background. Do not invent, add or redesign anything.

Take the object apart into its few distinct building pieces and lay them out separately on one sheet. [OPTIONAL PART LIST: 1. ..., 2. ..., 3. ...]

Think of a UV unwrap, a sewing pattern or an unfolded papercraft net: every curved surface of the object is cut along one seam, peeled off and pressed completely flat on a table, then photographed from exactly above. The result is a set of flat 2D shapes with relief, not 3D objects.
- Nothing is wrapped, rolled, bent or curved in depth. No cylinders, no rings, no hoops, no drums, no cones, no domes, no cages.
- Any surface that goes around the object (band, collar, rim, foot, wall, cage) becomes a straight flat RECTANGLE: its top and bottom edges are perfectly straight horizontal lines, its left and right ends are straight vertical cuts. The pattern on it keeps the same size and spacing from one end to the other, it does not squeeze, turn away or fade toward the ends.
- Any dome, lid, cone or roof becomes one flat triangular sector, like a slice cut out of sheet metal: flat, with straight side edges and no raised tip.
- Any frame or cage becomes one single flat panel, like a window frame lying on a table: straight vertical bars, no bars behind other bars.
- Any element that repeats is shown once: one panel, one sector, one full repeat of a pattern strip.
- Strictly orthographic and front-on, zero perspective, no foreshortening, no ellipses, no visible top, bottom or side faces, no thickness visible.
- Holes stay open: holes are pure white background.

Gems, pearls, glass, enamel and other inlays are removed from their settings: show the empty setting on the piece, and show one of each inlay on its own at the side of the sheet.

Render everything as an untextured light grey clay relief, one uniform matte material, no colour, no metal, no reflections, no specular highlights, no gloss.
Shade it like a height map with ambient occlusion: raised surfaces are light grey, recessed surfaces and grooves are darker, the deepest cavities are darkest. Flat even light from straight in front, no directional light, no cast shadows, no drop shadows, no gradients across flat smooth areas: a flat smooth surface must be one even grey tone from edge to edge. Crisp clean edges on the relief.

Layout: pure white background, pieces arranged in a tidy grid, wide empty white gaps between all pieces, nothing touching or overlapping, nothing cropped by the frame, every piece complete and unbroken, the same scale for all pieces, the sheet fills the frame. Square image, 1:1 aspect ratio.

No text, no labels, no numbers, no arrows, no dimension lines, no frame, no hands, no table surface, no background objects, no extra pieces that are not part of the object.
```

## Fix prompt (when a sheet has the right pieces but they are still wrapped)

Attach the sheet itself as the reference and use:

```
Redraw this parts sheet with the same pieces, the same ornament and the same layout, but unwrap every piece completely flat, like a UV unwrap or an unfolded papercraft net pressed flat on a table and seen from exactly above.
- The cage frame becomes one single flat window panel: straight vertical bars, one arch, nothing behind it.
- The fan-shaped dome piece becomes one flat triangular sector cut from sheet metal: no cone, no raised tip, straight side edges.
- The decorated band becomes a perfectly straight flat rectangle: straight horizontal top and bottom edges, straight vertical ends, the flowers and ovals all the same size and evenly spaced from end to end, nothing squeezed or turning away at the ends.
- The foot becomes a perfectly straight flat rectangle showing only its horizontal molding lines as parallel bands.
- The shell finial stays as it is.
No cylinders, no rings, no cones, no perspective, no ellipses, no visible top or side faces. Flat even front light, no gradients across smooth areas, same grey clay look, pure white background, no text. Square image, 1:1 aspect ratio: rearrange the pieces into a tidy grid to fit the square.
```

## Notes

- [OBJECT NAME]: e.g. "antique silver lantern". [OPTIONAL PART LIST]: leave it out first; add it when the model picks the
  wrong pieces. Example for the lantern: "1. top finial with scallop shell, 2. one dome wedge, 3. one window frame with
  its two pillars, 4. base band, 5. foot molding".
- If a strip still comes out as a ring, add at the end: "The band is a straight ruler-like bar, not a ring."
- If the sheet is too crowded, ask for fewer pieces or make two sheets.
- For the old silver look (dark cavities) instead of clay: replace the "Render everything..." paragraph's first sentence
  with "Render everything as matte old silver, no reflections, no specular highlights, no gloss." Keep the rest.
