# MenaProp Oxidized Silver (Substance 3D Painter smart material)

File: `MenaProp Oxidized Silver.spsm` (Painter smart material, made in Painter 11, 5 Dec 2026).
It is not an SBSAR: it is a group of Painter layers saved as one smart material.

## Install

Copy the `.spsm` file to:
`Documents\Adobe\Adobe Substance 3D Painter\assets\smart-materials\`
Restart Painter (or refresh the Assets panel). It shows up as **MenaProp Oxidized Silver** under Smart materials.

## Use

1. Put the model's own base colour (the Tripo texture) at the bottom of the stack as a fill layer, with an anchor point
   on it named `basecolor_anchor`.
2. Bake the mesh maps first (AO, curvature, world-space normal, position, thickness). The masks read them.
3. Drag the smart material on top of the stack.
4. The layers that use the base colour must point to this model's base colour (the MenaProp pipeline does this by
   itself; by hand: check the references of `Height_from_BaseColor` and `Basecolor2`).

## The logic, simply

The model's own base colour is the most important input: the silver is laid over it, it never replaces it.
From the bottom up:

| Layer | What it does |
|---|---|
| Silver_Base (15%) | a thin coat of bright silver over the model's base colour (metallic 1, roughness 0.30) |
| Basecolor2 (70%) | the model's base colour again on top, so its painted detail stays readable through the silver |
| Oxide_Cavities (48%) | dark oxide in the hollows: mask builder (grunge, triplanar, level 0.22) + sharpen; low metal, rough 0.62 |
| Tarnish_Surface (35%) | a light dark-brown tarnish over the surface: mask editor (balance 0.5, contrast 0.49) |
| Polished_Edges (80%) | bright polished silver on raised edges: mask editor from curvature (balance 0.26, contrast 0.6) + sharpen; rough 0.16 |
| Height_from_BaseColor | relief from the base colour: height = base colour (Linear Dodge), masked by the base colour with Blur 0.5 |
| Height To Normal | turns that height into normal detail (depth 1.7 cm, intensity 10), on top of everything |

In one sentence: base colour, a little silver, base colour again for detail, dark oxide in the hollows, light tarnish
on the surface, polished highlights on the edges, and relief taken from the base colour itself.

## In the MenaProp pipeline

Every job looks for a smart material named exactly **MenaProp Oxidized Silver** on the Painter shelf and uses it.
To change the look for all future jobs: edit it in Painter and save it again under the same name.
If it is missing, the pipeline falls back to its built-in oxidized silver layers.
