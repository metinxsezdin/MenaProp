# MenaProp manual

A Windows desktop app that turns a concept image into a game-ready prop, and keeps the props of a Prism project in one
place. One object goes through these steps:

1. **Concept image**: dropped in, or picked from your Higgsfield projects.
2. **HD model**: one textured high-poly model from **Tripo** (HD v3.5) or, optionally, **Hunyuan 3D** (Tencent).
   Paid: this is the only step that spends credits.
3. **Low-poly in Blender**: made from the HD (decimated to the face budget, smoothed, Smart UV Project), with the HD's
   colour baked onto it.
4. **Substance Painter bakes** the HD onto the low (normal, AO, curvature, thickness, position, world normal). Painter
   runs hidden and is always closed afterwards.
5. **Substance Designer material**: a mask-based material (`designer/prop_material.sbsar`, rendered with `sbsrender`,
   no Designer window): non-metal parts keep their colour, metal gets silver, oxide in the recesses, polished edges.
6. **Unity URP maps**: `AlbedoTransparency`, `MetallicSmoothness`, `Normal` (1024 by default, 2048 optional), plus an
   FBX of the low.
7. **Prism**: on request, the prop is published to the team's Prism project as a new product version.
8. **Unity**: the Unity project imports that version with the Prism Unity package.

Built-in rules: the low-poly face limit is 500 to 50000 (5000 by default); the relief comes from the normal map.

## What the machine needs

| Program | Why | Notes |
|---|---|---|
| Windows 10 / 11 | | the window uses Microsoft Edge WebView2 (part of Windows 11) |
| Blender | low-poly, colour bake, renders, Unity FBX | found automatically; **Install** on the setup screen gets Blender 5.2 (newest patch, the official portable zip, checked against blender.org's SHA-256) into `%LOCALAPPDATA%\PropPipeline\tools\` (about 400 MB, no administrator rights) |
| Substance 3D Painter | the bakes | found automatically; start it once by hand after installing |
| Substance 3D Designer (incl. `sbsrender`) | the material | expected in `C:\Program Files\Adobe\Adobe Substance 3D Designer\`; elsewhere: set `PROP_SBSRENDER` to `sbsrender.exe`. Without it the app falls back to a Painter material with a warning, and the Material tab cannot rebuild |
| ImageMagick | map packing, picture sheets | **Install** on the setup screen gets it (below); found on PATH or in `C:\Program Files\ImageMagick-*` |
| Claude Code, signed in with a claude.ai subscription | runs the Tripo step and every chat | the app removes API keys from its environment, so every Claude Code process uses the subscription. One chat at a time can spend API credits instead: save an Anthropic API key in Settings (the gear; kept DPAPI-encrypted for the Windows user, never sent back to the page, not reachable through the companion tunnel), then switch that chat with the **Max plan / API credits** button under its message box (or `/api on`, `/api off`). The Tripo, material and Unity steps always use the subscription |
| Git for Windows | Claude Code on Windows uses its Bash | |
| Prism 2.1.4.3 | the library and publishing | found in `C:\Program Files\Prism Pipeline\v*` (the old `C:\Program Files\Prism2` is only a fallback) |
| Unity with the Prism package (optional) | import and "Unity has vNNNN" status | `com.prism.unity` 0.3.0 (repo `prism_unity_plugin`, branch `prism-2.1.4.3`) |
| ZBrush 2024 or newer (optional) | quad low-poly candidates (ZRemesher), "Open in ZBrush" | found in `C:\Program Files\Maxon ZBrush <year>\`; elsewhere: Locate… on the setup screen or `PROP_ZBRUSH`. Its Python (`zbrush.commands`) came with 2024 |

Python is **not** needed by the installed app. It is needed only to run from source or to build.

## Getting it running

**Users** run `MenaProp-Setup-<version>.exe`. It shows a short intro, installs for the current Windows account
(`%LOCALAPPDATA%\Programs\MenaProp`, no administrator rights), adds the Start menu and desktop shortcuts and an
"Installed apps" entry (uninstall from there; objects and settings are kept), then opens MenaProp on the first-run
screen. Running a newer Setup updates the installation in place. The exe is not code-signed, so Windows SmartScreen
shows "unknown publisher" on other computers.

**From the repository** (development): `python -I app\server.py` opens the app in an Edge app window; `python
app\main.py` opens it in its own window (needs `pywebview`).

**Building Setup**: `powershell -ExecutionPolicy Bypass -File setupuild_setup.ps1`. It builds the app
(`appuild_exe.ps1`, into a build folder of its own), stages the program exactly as it is installed, and writes
`dist\MenaProp-Setup-<version>.exe` with its SHA256 and `dist\latest.json`. `-PublishTo <folder>` also copies both
there (the app's update check reads `latest.json` from the folder or https link in settings `update_source`).
Nothing is uploaded by the script. `latest.json` = `{version, file, sha256, notes, page}`.

**Automatic update** (0.25.2; built by Antigravity from a written task, reviewed and tested end to end): in the
installed app, a newer version in the update folder is installed by the app itself. Within its first 3 minutes after
starting, when nothing runs (no job, chat reply or export), it counts down "Updating to vX in 10 s… Not now"; otherwise
the "vX is out" chip opens "Update now / Open the folder". Updating = copy the Setup exe to
`%LOCALAPPDATA%\PropPipeline\downloads\`, check its SHA-256 against `latest.json` (nothing runs on a mismatch), start
`MenaProp-Setup-X.exe --auto-update <pid>` and close; the Setup waits for the app to end, installs without a window,
writes `app\update_result.json` and opens MenaProp again (also when the install failed: then the old version), which
shows "Updated to vX" once. Settings `auto_update: false` keeps only the chip. A failed version is not tried again in a
loop. Only a folder source (the shared drive); an https source still opens its page.

**What's new** (0.26.0): `app\whatsnew.json` (shipped inside the exe) lists each version's tips, newest first:
`{version, tips: [{title, text, target, how}]}`. After an update the app shows once the tips of the versions newer than
settings `whatsnew_seen` (a computer without it starts from 0.25.2) and up to its own version; Got it / Esc saves the
current version there. **Show me** closes the window and rings `target` (a CSS selector) with a short note, or shows
`how` (where to find it) when the target is not on the screen. The version number next to "Prop Studio" and What's new
in the settings menu open every version's tips again. **Each release adds its own entry** (a test checks that `VERSION` has
one).

## First run: the patch bay

The first start shows one screen: the six pipeline stages as modules and the tools on a shelf. A tool that is found
on the computer is patched to its stage with a cable. For one that is not, drag its plug into the socket or press
its button: **Sign in** (Claude), **Connect** (Tripo, Higgsfield, Unity), **Locate…** / **Get** (Blender, Painter,
Designer), **Install** (ImageMagick). Install downloads the newest `ImageMagick-<v>-Q16-HDRI-x64-dll.exe` from
ImageMagick's GitHub release, checks it against the SHA-256 GitHub lists and that Windows sees a valid ImageMagick
Studio LLC signature, and runs it silently; Windows asks once for permission (it installs for the whole computer). The
header shows how far it is or why it stopped; "No" on Windows' question, a failed check or no internet leaves Get (the
download page). winget is not used (Windows LTSC and some company PCs lack it). The app puts ImageMagick's folder on
its own PATH, so no restart is needed. When every required socket is lit: "Create your first object". "Skip for now" opens the app
anyway; the "Open setup" chip in the settings menu brings the screen back while something is missing.

Required: Blender, Substance 3D Painter (start it once after installing), Substance 3D Designer, ImageMagick, Claude
Code signed in with a claude.ai plan, and a model generator (Tripo through Claude Code, or a Hunyuan key).
Optional: Prism, Unity, Higgsfield. **Prism** is ready when Prism is installed *and* the team's project is picked:
"Pick project…" lists the projects Prism opened lately on this computer and the ones found on the drives
(`<drive>\<project>\00_Pipeline\pipeline.json`, also one folder deeper such as `G:\My Drive\<project>`; each drive
gets 8 s at most), or takes a folder typed / browsed (the project folder, its 00_Pipeline folder or its
pipeline.json). A new user has not opened the project in Prism yet, so the drive scan is what finds it.
**The library on a new computer**: the project list at the top of the library has Prism's recent projects (read from
Prism's own user folder: `PRISM_USER_PREFS`, else `<Documents>\Prism2`, with Documents found the way Windows and Prism
find it, so a Documents folder moved into OneDrive works), the selected project, and the projects found on the drives
(looked for in the background); each shows where it is. When the library is empty the panel says why: Prism is not on
this computer, or no project is picked yet.
**Prism updates** (`machine.prism_update_state`): the installed version is PrismCore.py's own (`v2.1.4.3`; the folder
keeps only `v2.1.4`), the newest is the file name Prism's "latest installer" link points to (read without downloading;
GitHub's newest release tag as the fallback), checked every 6 hours. A newer one shows as "Prism vX is out" in the
status menu and on the setup screen's Prism row, marked "not tried with MenaProp yet" when it is newer than the version
the app is made with (2.1.4.3). **Update Prism** downloads that official installer (about 350 MB), checks that Windows
sees a valid Prism Software GmbH signature (nothing runs otherwise), and opens it: the user goes through Prism's own
installer (close Prism, Unity and the 3D apps first; Windows asks once). Afterwards the version is read again.
**Higgsfield** "Connect" opens the sign-in page in the browser and also shows its link with **Copy**, for when no browser
came up; the link must be opened on this computer (it comes back to this app), and it works once. The checks are in `app/machine.py`; they write
`%LOCALAPPDATA%\PropPipeline\config.json` and put the job hook into Painter's startup folder.

**Without Prism** the app works on its own objects: the library shows only what was made here, and the object's main
button is **Export**: the Unity FBX, the three maps and the preview picture into `<folder you pick>\<name>\`.
With Prism, Export is in the object's "⋯" menu.

## Low-poly candidates and finals

The idea comes from the `naci_development` branch: look at several models at different face counts and pick one
before more work is spent, and mark what is approved.

- **Low-poly candidates…** (object menu) asks where the candidates come from. Each one is shown in the chat as a
  clay + wireframe picture of both sides; **Use this one** runs the free part of the pipeline again with it.
  - *From this object's HD model*: up to six face counts (500 to 50000; Tripo's own candidates 20000 at most), made with the pipeline's own geometry code
    (`tripo/candidates.py`). Free; a minute or two. A pick sets the object's face limit.
  - *ZBrush ZRemesher (quads)*: up to six face counts, clean quad topology made from the HD model by ZBrush out of
    sight (see "ZBrush" below). Free; about a minute per candidate. A pick makes that mesh the low-poly like a file.
  - *My own model files*: up to six `.glb` / `.fbx` files, for example what you generated and downloaded on the Tripo
    website. Free. A pick makes that file the low-poly: it is fitted onto the HD model, unwrapped if it has no UVs,
    and gets the HD's colour and bakes (`prepare_pair.py --outside-low`).
  - *Tripo's low-poly of the HD model*: one paid Tripo job per candidate, asked for again before it starts. Tripo's
    retopology when the object has an untextured model on Tripo (see the stop before the texture), otherwise Tripo's
    Smart Low Poly of the textured model. It is the same shape as the HD, so the bakes fit (compass test,
    2026-12-06: 1,497 triangles looked like the pipeline's own 2,940).
  - *Tripo Smart Mesh P1 / P2*: a new model from the concept image, one paid Tripo job per candidate (P2: quads,
    costs more). Clean topology, but it is a different shape than the HD, so the baked relief and colour smear where
    they differ (same test: clearly worse than the two above). The run warns when a picked low differs from the HD.
  - A paid batch that stopped half way: ask for the same kind and face counts again. The keys are the same, so tasks
    that already started on Tripo are picked up, not paid twice. A failed task is never started again by the app.
- **Final** (the star next to the object's name): approved. The low-poly FBX, the three Unity maps and the preview are
  copied to `<runs>\_final\<name>\`; the library gets a "Finals" filter and a gold star. Taking the mark off deletes
  nothing.
- From the same branch, taken as they are: the preview renders use Blender's interior HDRI (`tripo/preview_pbr.py`;
  `PREVIEW_HDRI`, `PREVIEW_STRENGTH`, `PREVIEW_KEY` change it), the candidate picture script and the prompts in
  `prompts/` (flatten sheet, Tripo-friendly clay redraw, dimensional parts).
- **The model first, then: which image to texture it from?** (every Tripo object since 2026-12-06; before, only with
  the "Approve the model before texture" switch, now gone. Not with four views.) The HD model is made without its
  texture (one paid job), the chat shows it next to the image the texture will come from, and waits:
  - **Texture it**: from the concept image (the default), or from the image chosen with
  - **Choose another image…**: the *source image's references* (when the object was started from a Higgsfield image:
    the images that one was generated from, with its prompt; read from Higgsfield once, free), *a Higgsfield image*
    (the Higgsfield picker, any project), or *a file*. "Back to the concept image" undoes the choice.
  - **Stop**: nothing more is spent. The untextured model stays on Tripo, which is what Tripo's retopology needs.
  The texture is a second paid job; the price is the same as one textured job (HD without texture 30 + texture 10 =
  40, reference prices). With another image than the concept, Tripo's texture alignment is "geometry" (the texture
  follows the shape) instead of "original_image" (the concept's framing). The chosen image is kept in
  `input/<name>_texture<n>.<ext>`.
- **Texture from another image…** (object menu, finished Tripo objects): the same picker; then a card asks before the
  paid Tripo re-texture (the shape stays).
- Tried on 2026-12-06 in a test app with a real Higgsfield image (12 references read and shown, one chosen, a project
  image chosen, a file chosen, the re-texture card); no Tripo texture job was run with another image yet.
- Tried for real on 2026-12-06 with one object: the stop before the texture, the texture, one retopology candidate and
  one Smart Mesh P1 candidate, each picked and run through Blender and Painter. Not tried yet: Smart Mesh P2, and
  Tripo's Smart Low Poly for an object that has only a textured model on Tripo (it stops without spending when Tripo
  gives no part list for the model).
- Not in the app: texturing a picked Smart Mesh on Tripo itself, nc's normal recipe and smart material (those are in
  his Painter scripts, which changed the same files as this branch).

## ZBrush

Optional (2026-12-06): ZBrush 2024 or newer, found by the setup check (config key `zbrush`; older configs look it up
once by themselves). ZBrush is run with its own command line, `ZBrush.exe -script <script.py> <job.json>`, and the
scripts in `zbrush/` use its Python (`zbrush.commands`). A ZBrush you opened yourself is never used: while one is
running, both ZBrush actions say "close ZBrush" and do nothing.

- **ZBrush ZRemesher candidates** (Low-poly candidates…): the HD goes to ZBrush as one OBJ (`zbrush/hd_to_obj.py`),
  and ZBrush runs on a hidden desktop like Painter (`substance/run_hidden.py --zbrush`, the same Job Object that
  closes it whatever happens, timeout with a screenshot). `zbrush/zb_remesh.py` first fuses the model with DynaMesh
  (resolution 256, 512 above 20000 faces): a Tripo HD is hundreds of separate pieces and ZRemesher gives every piece a
  minimum, so without it 5000 asked gave 39,556. Then ZRemesher per face count, with up to two corrected passes while
  it misses by more than 20 %. The result is one piece, quads, in the HD's place; it has no UVs, so the pipeline
  unwraps it. Measured on paidtest (995k-face HD): 2000 / 5000 asked -> 1,887 / 5,301 quads in 112 s; picked, fitted
  (95 % of points within 0.26 % of the model size), baked, 15 Painter checks passed.
- **Open in ZBrush** (Details tab, Edit by hand): the object's low (with its UVs) opens in a visible ZBrush, on the
  canvas in Edit mode (press F to frame it), with a **ZScript > MenaProp Save** button that writes
  `edit/<name>_low_zb.obj`. **Use edit** takes it back: with its UVs it is an edited low (colour baked from the HD),
  without UVs (after a ZRemesher or DynaMesh in ZBrush) it is fitted and unwrapped like a candidate. Reset goes back to
  the automatic low, as for Blender.
- Not yet: the patch bay has no ZBrush socket (the setup list has the row); the "charts" unwrapper handles triangles
  only, so a quad low without UVs is unwrapped with Smart UV Project (more islands); sculpting the HD itself in
  ZBrush (its colour texture would have to travel with it).
- Tried on 2026-12-06: candidates and their pick in a test app, "Use edit" with a low saved by ZBrush (UVs kept,
  version "Mesh edited in ZBrush"), the edit script itself in a hidden ZBrush (the low on the canvas in Edit mode,
  exported with all its UVs). Not tried: the visible "Open in ZBrush" click on a user's screen.

## Higgsfield prompt: kept, edited, made again (0.27.0)

An object made from a Higgsfield image keeps that image's source in its folder, `input/source/`: `prompt.txt`, the
reference images (`ref_<id>.<ext>`, up to 8), and in the record `hf_source` {model, params (aspect ratio, resolution,
quality, variant), refs (ids + files), made}. It is read once from Higgsfield (free) right after the object is made, or
the first time **Higgsfield prompt…** (the object's ⋯ menu) opens. No links are stored, only ids and files.

In that window the prompt can be edited; **Make the image** shows the price, asks once more, then makes one image on
Higgsfield with the same model, settings and references and the edited prompt (paid; counted in the object's costs).
Each image is kept as `input/source/made_<n>.<ext>` with `made_<n>_prompt.txt`. Under each: **Remake this object** (a
"Make a new HD model from the picture" card in the chat: this object's model is made again from it, paid Tripo) or
**New object…** (a new-object card, its own paid Tripo job). Nothing paid on Tripo starts without that card's OK.

**In the chat** (0.27.1): the object's Claude sees `higgsfield_source` in the app state (model, settings, prompt, the
last images made from edited prompts; read once at the first chat turn when it was not kept yet). Asked for a change
to the concept image, it answers with the action `hf_image` {prompt}: a card shows the new prompt and the Higgsfield
price (a newer card replaces an older pending one). Approve (asked once more) makes the image in the background; it
appears in the chat ("hfimage") with **Remake this object** / **New object…**, each again a paid Tripo card. Claude
never makes Higgsfield images itself (those tools stay blocked for it); a failure is said in the chat, never retried.

## Clean prop image (before Tripo)

**Crop…** (in the same bar): one object out of an image with several (three lamps side by side). On a plain background
the separate objects are found in the page itself (the background colour from the border, the pixels that differ from
it, grown a little so filigree stays one piece, then their connected parts) and offered as numbered boxes; any box can
also be dragged by hand. The cropped part (with a 6% margin) becomes the image Tripo gets, the full image is kept next to
it as the concept, "Back to the full image" undoes it, and the cut-out offer comes again for the cropped part. Free.

When the concept image has a scene behind it (its border is not one even colour), the New object page offers
**Make a clean image**: a Higgsfield image model redraws the object alone, whole and centered on plain white, with
the same shapes and colours (`prompts/clean_prop_prompt.txt`). The model is asked every time (default **Nano Banana
Pro**; GPT Image 2.6, Seedream 5.5, Nano Banana 2, FLUX.2 Pro), each shown with its Higgsfield credits (about 1.5-2),
and confirmed before anything is made. The original and the clean image are then shown side by side and you pick one.

**Looks and the prompt** (0.29.0): with a redraw model the bar also asks the look: **Clean, white background**
(`prompts/clean_prop_prompt.txt`) or **Clay render: grey, pink background** (`prompts/clay_render_prompt.txt`: matte
grey primer, soft even light, orthographic front view, flat #F2D4DC pink; the prompt the team used for Lantern_1).
**Prompt** opens the look's prompt to edit; the edit is kept for that look (settings `clean_prompts`) and **Reset to
the default** brings the file's text back. The last look is remembered on this computer. An object made from a redraw
keeps the redraw's Higgsfield job as its source (`higgsfield.id`), so **Higgsfield prompt…** and `hf_image` in its chat
work for it too (the original concept is the reference). The free BEN2 cut-out has no look or prompt.
The clean image goes to Tripo; the original stays as `input/<name>_concept.*`, and the cost is listed under the
object's paid jobs. Uses the app's Higgsfield connection, which may make only this (`higgsfield_mcp.WRITE`).
Tried on 2026-12-06 with the lotus ship (sea, sky, reflections and sparks gone, about 35 seconds). Results vary
between runs (one put a light grey background and completed the hull under the water line), which is why you pick.

**Flatten: parts sheet** (`prompts/flatten_prompt.txt`): a third look in the clean image bar that redraws the object as
a flat modular parts sheet on pure white (each main piece once, front-on or unrolled), which Tripo models more cleanly.
Its prompt needs a piece list at the end: **Find the pieces (Claude, free)** sends the image to Claude read-only
(`POST /api/clean {action: 'pieces'}`, no credits, about a minute) and writes the `Pieces of this object (exactly N): ...`
line under the base prompt, which stays editable; making a flatten sheet without that line asks first. A material
selector switches the prompt's material paragraph between **Oxidized silver** (default) and **Clay grey** (the matte
light grey primer and lighting of `prompts/clay_render_prompt.txt`, keeping the pure white background). Steps can be
chained (for example image → clay render → flatten): after **Use the clean image**, **Another step on this image…**
opens the bar again on the current result while keeping the very first original image as the concept. In **Higgsfield
prompt…**, **Clay render prompt** and **Flatten prompt** load those prompts into the box, and for flatten **Find the
pieces** runs the piece finder on the object's source image and appends the line.

**Cut out (BEN2, free)** comes first in that list and is the default; it is there also without Higgsfield. BEN2
(Background Erase Network 2, Prama LLC, MIT licence; `app/ben2.py`) finds the prop on this computer and cuts it out:
the pixels of the prop stay as they are (nothing is redrawn), it is cropped, centred on a square white canvas with a
small margin (at most 2048 px) and shown next to the original to pick, like the redraw. Free, no Higgsfield credits,
nothing recorded as paid. It runs on the graphics card through DirectML (the app bundles `onnxruntime-directml`
1.24.4): about 0.5 s per image on an RTX 3080 Ti after a 3-4 s model load on the first cut, the same mask as on the
processor. A computer whose graphics card DirectML cannot use does it on the processor instead (about 20 s on a Ryzen 5
5600). The bar says which was used and how long it took. An image where it finds no prop (less than 0.2 % of it) is
refused with a message, never cut at random.
- The model file `BEN2_Base.onnx` (212.6 MB, Hugging Face `PramaLLC/BEN2`) is looked for in the Prism project's
  `00_Pipeline/MenaProp/models/` (put one copy there for the team), then in `%LOCALAPPDATA%\PropPipeline\models\`.
  When it is in neither, the first "Cut it out" asks before downloading it there once (progress in the bar; its
  sha256 is checked, a half or wrong file is never used).
- It runs with onnxruntime(-directml) + numpy + Pillow (no PyTorch), bundled in MenaProp.exe (`app/build_exe.ps1`
  installs them in the build env; the plain `onnxruntime` is removed there, the two cannot be installed together). `MenaProp.exe --ben2 <image>
  <out.png>` makes one cut-out from the command line (a check; it writes `<out.png>.json` with the time and the box).
- Tried on 2026-12-06: real concepts (lotus ship, compass, lantern), the lotus pasted on a cluttered texture sheet (cut
  out cleanly), noise and a flat colour (refused), the packaged exe's `--ben2`, and the New object page in a test app
  (cut-out, "Use the clean image", the download question).

## Material: Claude decides, Painter (nc's method) or Designer sliders

New objects start with **Claude decides** (`app/material_agent.py`): before the Painter step Claude looks at the
concept image (for objects from own files: an image in the run folder's `input/`, else the last render) and writes a
material plan, kept on the object and shown in the Material tab with its reason:

- **smart**: one smart material from the Painter shelf, its base colours bound to the object. nc's **MenaProp
  Oxidized Silver** is the house look for silver-like metal.
- **layers**: its own Painter stack over the object's base colour (prop_fakebake `material_custom`): fills with a
  colour or the base colour itself, metallic, roughness, opacity and a smart mask, or shelf smart materials as layers.
  For gold, bronze, pearl, wood, leather, painted or mixed props.
- **designer**: the Substance Designer material with values Claude picks (e.g. silver with non-metal pearl parts).

Claude's plan is not used on its own: the run stops before Blender / Painter and the chat shows a card with the plan
(the layers, the reason) and **Use it**, **Naci's silver**, **Designer sliders**, **Decide again** and **Stop**.
After "Use it" the run goes on (free; Tripo is not asked again) and the approved plan is kept for later re-runs; a
new decision ("Decide again", "Claude decides" in the Material tab) asks again.
Claude may only use names from the shelf list (`substance/painter_shelf.json`, refreshed by every Painter run into
`%LOCALAPPDATA%\PropPipeline\app\painter_shelf.json`); anything unknown is left out, and an unusable plan falls back
to nc's smart material. **Decide again** asks once more. Smart masks follow wear (cavities, edges, dust), not parts:
a layer cannot pick "only the trim" yet.
Tried on 2026-12-06: a pearl ship got its own five layers (non-metal pearl, base colour detail, soft cavity shade, gold
edge sheen); the silver compass with a pearl dial got the Designer material (so the dial stays non-metal).

### Painter (nc's method) or Designer sliders

New objects get their material in Substance Painter with nc's method (branch `naci_development`): his smart
material **MenaProp Oxidized Silver**, with every base colour inside it bound to the object
(`prop_fakebake.material_oxidized_silver`). Painter looks for it as an `.spsm` file in the Prism project's
`00_Pipeline/MenaProp/smart_materials/` (shared drive) or in the package's `substance/smart_materials/`, then on
Painter's own shelf. Without it, his built-in oxidized silver layers are used; they do not carry the base colour's
painted detail (dial markings, letters), so getting his `.spsm` file matters.

The Material tab shows which one an object uses. **Designer sliders** switches to the Substance Designer material
(seconds per change, the 16 sliders); **Painter material** goes back (a full free run, a few minutes). The Painter run
also exports the mesh maps, so the switch is quick. Objects made before 2026-12-06 keep the Designer material.

### ID map

A Tripo model is one mesh with one texture, so Substance Painter's baked ID map is a single flat colour. In the
Material tab, **ID map** (`app/idmap.py`, `POST /api/jobs/<id>/idmap`, free, a few seconds) clusters the object's base
colour texture in CIE Lab space into 2–12 regions (default 5), cleans specks with a 3×3 majority filter, and assigns
each region (largest first) a fixed, well-separated ID colour. It writes `substance/<name>_id.png` and a 512 px 50%
overlay preview `substance/<name>_id_preview.jpg` (also shown in the Images tab). After baking, Painter imports the ID
PNG as the texture set's ID mesh map (`substance/prop_fakebake.py`), and Claude's material plan (`app/material_agent.py`)
sees the preview and regions so fill layers in `material_custom` can mask to a single region with `{"id_color": [r, g, b]}`
via Painter's Color Selection mask effect.

## Notes

- **On a prop**: the "Notes" tab in the right panel (Ctrl+Enter adds one). Notes can be ticked off, edited and removed;
  the tab shows how many are open. They travel with the object to the shared drive, and the object's Claude sees the
  open ones (it is told to keep them in mind, and answers "what is left to do" from them).
- **On the app**: "App notes" in the left panel, for bugs and ideas about MenaProp itself, each marked Bug / Idea /
  Note. With sharing on they are one list for the whole team (`app_notes.json` in the shared objects folder),
  otherwise on this computer. **Copy open notes** copies them as a list, for example to give them to Claude Code when
  working on the app.
- **Drafts, editing and chat shortcuts**: each note composer keeps an automatic draft in `localStorage` (text and
  kind) while you type, so closing the window, a list redraw or a restart never loses it; adding the note clears the
  draft. Editing a note opens a multi-line dialog (Ctrl+Enter saves, Escape / Cancel discards) where App notes can also
  change kind (Bug / Idea / Note). In any chat (an object's chat or the main chat), `/bug `, `/idea ` or `/note `
  followed by text adds straight to App notes without messaging Claude (from an object's chat, `(from <object name>)`
  is appended); all three also appear at the top of the `/` command menu.
- **A plan from the app notes** (0.28.0, `app/notes_plan.py`): the **Plan** tab of App notes. **Plan with Claude**
  gives Claude the open notes; it may read the app's files (README, app/) but edit, write, Bash, PowerShell and agents
  are blocked, so it changes and runs nothing; no credits, a few minutes, in the background. It answers with work
  items (title, what, why, bug/idea/note, small/medium/large, the notes each covers, questions for the team) and the
  notes it would not do, with the reason. Each item: **Approve** / **Skip** (Undo), and a **Comment** (what to change,
  answers to its questions). The plan is `app_plan.json` next to `app_notes.json` (on the project drive when sharing
  is on: the team decides together, and a Claude Code session working on MenaProp can read the approved items there).
  **Copy the approved plan** copies the approved items with comments, questions and their notes. **Plan again**
  replaces the plan and its decisions; a failed plan keeps the old one and shows why.

## Moving objects between folders

Drag an object (or a Prism asset) in the left panel onto a folder, or onto the project's name for the top level.
"+ Folder" next to the project's name makes a new, empty folder in the Prism project to drop onto. A notice says what
was moved and offers **Undo**. One move takes everything along, all or nothing (`app/moves.py`):

- **Prism**: the asset's folder in `03_Production/Assets` moves (Prism 2.1.4 has no move of its own; its product
  records and file names use the asset name, not its path, so a moved folder stays valid while the name is kept).
  Links to the asset from other entities in `00_Pipeline/Assetinfo/assetInfo.json` follow.
- **Unity** (the Unity project set in the app): `Assets/Prism/<path>` moves together with its `.meta` files, so every
  GUID and every scene / prefab reference stays; the import record in `ProjectSettings/PrismUnity/imports/` is renamed
  and points at the new place, so "update" keeps working; the asset definition's `entityPath` follows. The
  Addressables address (`addressableKey`) is kept as it was, so game code that loads the prop by address keeps
  working. These Unity changes still have to be committed to Git by the team.
- **The app**: the object's Prism path and history.
- Every step is written down; when one fails, the done ones are undone and nothing has moved. A check after the move
  reads the new places back. Refused: a move onto something that exists, an asset into itself, an object that is busy,
  a Prism project with a different folder layout.
- Tried on 2026-12-06 on copies of the test Prism project and of the Unity project's compass1 files (move, Prism read
  back with all versions, undo). Not tried: with the Unity editor open on the real project, on the shared drive.

## Claude decides, Gemini may do the long part

When Antigravity's command line is on the computer (`agy`, on PATH or in `%USERPROFILE%\.gemini\bin\agy.exe`), the
chats' Claude is told it may hand a long, mechanical piece of work to Gemini to save its own tokens: a long Blender /
Python script written from its exact specification, reading or summarising many files or logs, the same edit over many
files in the object's folder (`chat.gemini_rules`). Claude still decides and answers; it writes a task that stands on
its own, runs `agy -p "<task>" --model gemini-4-neon-medium --sandbox --print-timeout 600s --output-format text` (Neon medium: measured fastest with the fewest tokens) from the object's folder, checks
what Gemini did before using it, and says so in one line. Never handed to Gemini: anything paid (Tripo, Hunyuan,
Higgsfield), Prism publishing, deleting, keys, or anything outside the object's folder. Without `agy` nothing changes.

## Pictures in an object's chat: a revision or a variation from them

The paperclip in the composer (or Ctrl+V, or dropping a picture on the chat) sends a PNG / JPG / WebP with the message.
It is kept in the object's folder (`chat/images/<time>.<ext>`, shared with the object when it is in the cloud), shown in
the conversation, and the object's Claude is told where it is and reads it. From it Claude can propose, as a paid
card (nothing runs before Approve):
- **a revision** (`regenerate` with `params.image`): a new HD model of THIS object from the picture; the picture becomes
  its concept image (the earlier one stays in the folder, `image_history`), four views made from the earlier image are
  moved to `multiview_before_<time>/`, and the earlier result stays in the History;
- **a variation** (`new_object`): a new object of its own from the picture, next to this one (same Prism folder, same
  face limit, texture size and material choice), which then runs like any new object (its own model, texture question).

## Conversations (tabs) and what the chats know of each other

An object can have several conversations, as tabs above its chat ("Main" is the first; **+** adds one, a double-click
renames, × deletes one). Each has its own Claude memory (its own Claude Code session), so a "Glass" or "Rig" talk does
not mix with the material talk. One reply at a time per object (two answers could start two runs on the same object).
- What shows where: your messages and Claude's replies in their own conversation; pending confirmation cards (credits,
  Prism, texture, material) and the app's own messages (results, run notes, candidates) in every one. `/clear` clears
  only the conversation it is typed in.
- Every conversation is also written as text to `<run>/chat/<id>.md` (Main: `main.md`).
- The object's Claude is told, every turn, this object's other conversations (their last messages and their files)
  and the other objects (status, folder, material, parts, their conversations' last messages and files): it reads more
  when you refer to another tab or object ("like on compass1"); it changes only its own object.
- The main chat ("All objects") sees every conversation of every object (last messages + the files) and can send its
  message to a chosen conversation of an object (the agent card names it).
- Conversations travel with shared objects (the record and each conversation's Claude session).

## Changes by the object's Claude, separate parts and the version history

**Any change you ask the object's Claude for** (in the object's chat) is made by that Claude itself, in Blender, and
comes back into the app in one of two ways (`app/chat.py`, `app/server.py` `parts_act`):
- **A separate part** (`add_part` / `remove_part`, instant): a piece with its own material that is not baked: glass in
  a lantern, a light, a plain-coloured piece, anything the generated model does not have. Claude models it in the same
  space as the low (`<name>_low.fbx` imported), gives it its material (glass: Principled BSDF with Transmission) and
  exports only that piece as GLB; the app keeps it in `<run>/parts/<part>.glb` (+ `parts.json`, `app/parts.py`).
  - the 3D view shows it with the object (glass as real transparent glass);
  - the Unity FBX (Prism and "Export to a folder") takes it as its own mesh `<name>_<part>` with its own material slot
    `<name>_<part>_mat` (no maps; in Unity give a glass part a URP Lit material with Surface Type Transparent). It is
    not in the LODs or the collider.
- **A changed low-poly** (`use_mesh`, a few minutes): Claude changes a copy of the low (reshape, remove, close, fix) and
  the app runs it through the "Use edit" loop: colour bake, Painter bake, material and maps again, free. Not for new
  geometry the HD model does not have (it would get a wrong texture): that is a part.
- The History tab lists the parts with a Remove button.

**Version history** (History tab, `app/versions.py`): every change that finishes (a run, a material change, your edit
in Blender / Painter, a change the object's Claude made, a part) is kept as a version: the low, the three Unity maps,
the bake inputs (AO, curvature, base colour), the renders, `pair.json`, `summary.json`, the parts, and the material
values / engine / plan of that time. Files are kept **once, by their content**, in `<run>/versions/store/<sha1>.<ext>`;
a version (in `versions/index.json`) only lists which stored files it uses. So a change that leaves the low and the 4K
maps as they were (a glass part, a label) adds a few KB or 1-2 MB, a new material adds only its maps. The viewer GLB of
a version (about 30-45 MB at 4K) is a cache: only the 2 most recently viewed stay, the others are made again on View.
Histories from before 0.22.1 (a whole copy per version in `versions/vNNN/`) are moved into the store the first time the
History tab opens; doubles go, nothing else is lost. Before the first change of an older object, how it was is kept as v001. Each row:
picture, what changed, who (You / Claude / App), when, what it added (+ size); the footer shows what the whole history
takes. **View** shows it in the 3D view (its GLB is made on the first look, about 15 s; a bar says "Viewing vNNN · Back
to the latest"), **Bring back** makes it the result again (free, seconds; what it is now stays in the history), **Pin**
keeps it for good. The newest 15 and the pinned ones are kept; stored files no version uses any more are removed. The
full viewer's chip shows the version in use. Prism versions are separate: a version here becomes a Prism version only when it is sent to Prism.
**Compare** (on every version not in use) puts that version beside the one in use in the same 3D view (to the right, on
the same floor, same light, shadow and turntable); the bar says "Left: in use · right: vNNN" with "Stop comparing".

## Prism assets into MenaProp

An asset that is only in Prism (made elsewhere, or before MenaProp) shows **Bring into MenaProp…** for each product
whose latest version is a model (FBX, GLB, glTF, OBJ; `server.import_act`). Its file becomes a MenaProp object (mode
"own files"): by default it is the high and a new low-poly is made; "It is a game-ready low-poly already" uses it as
the low as it is (bake and material only). **Pieces…** first splits a model that holds several things side by side
(barks of a tree, a rock kit) with `tripo/split_pieces.py`: the loose parts, grouped where their boxes touch (a bark of
several shells stays one piece), at most 24 (the joining gap grows when there are more), each with a picture and its
own GLB in `%LOCALAPPDATA%\PropPipeline\app\imports\<id>\`; every picked piece becomes an object of its own, a new
asset beside the original (`Props/Trees/bark_kit` → `Props/Trees/bark_kit_01`). The whole model stays on the asset it
came from. No credits. The product's file path comes from the library tree (`file_path`; older trees: looked up under
`<project>/*/Assets/<asset>/Export/<product>/<version>/`).

## Material library, variations, texture budget, turntable

**Looks** (`app/looks.py`, Material tab with Designer sliders): "+ Save this look" keeps the object's applied Designer
values under a name (with a small picture) in `%LOCALAPPDATA%\PropPipeline\app\looks\`. A look keeps how the material
looks (metal, oxide, polished edges, roughness, tints), not the thresholds that find the non-metal parts
(`nonmetal_low/high`, `nonmetal_sat_low/high`): those depend on each object's colours. Clicking a look puts it into the
sliders (with the live preview); Apply uses it. Several objects at once: select them (Ctrl+click) → **Look…** in the
selection bar → each gets a material run with the look (seconds each, no credits; the earlier material stays in its
History). The object's Claude sees the saved looks too ("make it like the Nav silver").

**Variations…** (⋯ menu of a finished object; `app/variants.py`, server `variants_act`): new objects from this one,
each with another material: Clean, Worn, Dark (on top of the object's own values) or a saved look. The run folder is
copied under the new name (files and folders starting with the old name are renamed; paths and names inside
`pair.json`, `summary.json` and the material's records are rewritten); the history, chats, viewer shots, Prism output,
candidates and scratch work are not copied. Each variation is its own Prism asset beside the original
(`Props/Nav/compass1_worn`), then gets its material run (seconds, no credits). A copy takes as much disk as the
original's folder (the dialog says how much, typically 300-400 MB at 4K).

**Rename…** (⋯ menu of a finished or stopped object on this computer; `POST /api/jobs/<id>/rename`, `variants.rename_run`):
renames the object in place — its name in the app, its run folder, the files and folders inside that start with the old
name, and the paths and names inside its records (`pair.json`, `summary.json`, material records, the job record). Version
store blobs (`versions/store/`) are named by hash and stay as they are. An object never sent to Prism gets the new name
as the last part of its Prism asset path; an object already sent to Prism keeps its Prism asset and product names so
existing Unity links do not break. Refused while the object is busy, when its working files are on another computer, or
when a file in its folder is open in another program (nothing is changed if the folder cannot move).

**Texture budget** (full viewer → Stats): the texel density of the textured main mesh (pixels per metre: map size ×
√(UV area used / surface area)), the share of UV space used, and against a target (256 / 512 / 1024 / 2048 px/m,
512 by default, remembered) the map size that is enough, with **Make it 1K / 2K / 4K** (a re-run at that size: the
bake, the material and the maps again, a few minutes, no credits; `POST /api/jobs/<id>/texsize`).

**Turntable** (full viewer, top right): one full turn around the object on a plain background (the light or dark of the
view), without the grid, axes or size box, saved in the object's `shots/` folder: **GIF** (48 frames at 480 px wide,
looping, ImageMagick puts them together) or **Video** (WebM, the view's own size, 8 s, recorded by the window).

## Grunge (Designer material, 0.32.0)

Naci's smart material breaks the oxide up with a grunge noise (its Oxide_Cavities mask builder). The Designer material
does the same with a noise texture `run_prop.grunge_png` makes per prop (tileable fractal value noise, 1024 px,
`substance/_grunge_s<scale>_r<seed>.png`, made once and reused), the graph's fourth input (`input_3`): **grunge_amount**
breaks the oxide in the recesses into patches, **grunge_contrast** (soft clouds to sharp spots; run_prop turns it into
the noise levels `grunge_low` / `grunge_high`), **grunge_scale** (patch size), **grunge_seed** (another pattern),
**edge_wear** (chips in the polished edges), **dirt_amount** / **dirt_color** (light dirt over the surface, off by
default). The graph is rebuilt with `designer/build_prop_material.py` (Designer hidden, through its MCP).

## Archive and delete

**Archive** (object menu "Archive", the selection bar, or an asset page): the prop leaves the library here and is
omitted in Prism, through Prism's own omit list (`00_Pipeline/Configs/omits.json`, the same list Prism's right-click
"Omit" / "Restore" writes). Nothing is moved or deleted and Unity is not touched. The **Archived** filter chip shows
archived props (a search finds them too); "Take out of the archive" (or Undo in the notice) brings it back here and in
Prism. An asset omitted in Prism shows as archived here. A moved archived asset stays archived. Without a Prism project
the archive is kept in this computer's settings. (`app/archive.py`)

**Delete everywhere…** (object menu, selection bar, asset page) asks for the prop's name and then removes it from
Prism, Unity and the app. Prism has no delete for assets, so nothing of the team's work is erased (`app/deletes.py`):
- the Prism asset folder (all products and versions), Unity's `Assets/Prism/<path>` with its `.meta` and its import
  records, and the object's shared record go into one folder, `00_Pipeline/MenaProp/_deleted/<date>_<path>/`, with a
  `deleted.json` that lists where each part came from (move them back to restore). All or nothing: when one step
  fails, the done ones are undone.
- the object's working folder goes to the Windows Recycle Bin (`app/trash.py`; only folders in the app's runs folder
  on this computer's own disk; if Windows would erase it for good it asks first). If it cannot go, the notice says where
  it still is.
- the object leaves the app here, and the other computers drop it at their next sync (`deleted.json` in the shared
  objects folder lists deleted objects).
- Unity scenes that use the prop show it as missing; the Unity change still has to be committed to Git by the team.
- Refused while the object is running, chatting, exporting or importing to Unity.

"Remove from list" is still there: it only takes the object off this computer's list (files, Prism and Unity stay).

Tried on 2026-12-06 in a test app on a copy of the Prism project: archive (written to the copy's omit list), Archived
filter, Undo, and deleting a Prism-only asset into `_deleted`. The Recycle Bin call was tried on a temporary folder.
Not tried: deleting with the Unity editor open, on the shared drive, or on the real project.

## Rigging

No generator and no credits: Claude plans the bones by looking at pictures of the model, and two Blender scripts in
`rigging/` build them (`rigging/SKILL.md` is the full method).

- **Rig…** (object menu): say what should move ("the lid opens from the back edge", "the needle spins; add a Spin
  clip") or leave it empty. The object's own Claude does it, with the Fable model for that turn, and the chat shows a
  card with the bones, the clips and the check pictures. Asking for it in the object's chat works the same way.
- The result is `rig\<name>_rigged.fbx` in the object's folder (mesh + bones + clips, the three maps bound by
  name), next to `<name>_rig.blend` and `rig_spec.json`. The normal FBX and the maps are not touched; "Export to a
  folder" copies the rigged FBX along. In Unity: Rig tab, Animation Type "Generic".
- How a part is picked: its own connected piece of the mesh (clean), or a box / plane region of a fused mesh (it
  bends at the seam), or automatic weights along a chain of bones (things that bend). For props and simple chains,
  not character rigs.
- Outside the app the same method is the Claude Code skill `rig-prop` (`.claude/skills/rig-prop`).
- Tried on 2026-12-06 with the compass: needle and ring, two clips, read back from the FBX. Not tried: fused parts
  on a real prop, automatic weights, the import in Unity.

**Animation in the app (0.34.0).** `rig_build.py` also writes `rig\<name>_rigged.glb` (the same rig, one glTF animation
per clip; metal and roughness from `<name>_gltf_metalrough.png` when it is there).
- **Rig** in the 3D viewer's bar (or **Play in 3D** on the chat's rig card) shows the rigged model instead of the plain
  one; a clip bar under it: play / pause (Space in the full viewer), the clip, a scrub bar, the time, loop and speed
  (¼× to 2×). The choice is kept per object on this computer. The rigged model has no separate parts (glass...).
- **Turntable** (GIF or video) while a clip is chosen: the clip plays during the turn, so one recording shows every side
  and the movement.
- **Send to Prism**: "Rigged, with its clips" sends `rig\<name>_rigged.fbx` as it is (no LODs) instead of the plain FBX.
- **Clips…** on the rig card: a clip's length (its keys are spread over it), a reversed copy (Open → Close), remove,
  and undo of the last change. No Claude and no credits: `app/riganim.py` changes `rig_spec.json` (the old one is kept
  as `rig_spec.prev.json`) and Blender builds the rig again from it in a few seconds. New moves or poses: the chat.
- Tried on 2026-12-07 on a copy of the compass (swing from the ring, two clips): the GLB, the clip bar, scrubbing,
  the full viewer, a GIF turntable, retime and a reversed copy with the real Blender. Not tried: the rigged FBX in a
  real Prism publish and its import in Unity.

## Credits in the top bar

The pill next to the settings menu shows what is left (`app/credits.py`); click it for details. Read every minute and right
after each paid step.

- **Higgsfield**: live, from Higgsfield's own `balance` tool over the app's Higgsfield connection (setup screen).
- **Tripo, estimate** (`≈`): type the balance from Tripo's website once (**Type the balance…**). Every paid Tripo
  step the app makes is taken off it at a reference price (`credits.PRICES`; some are guesses, marked `?`). It does
  not see credits spent on the website or on another computer.
- **Tripo, live**: Tripo's official MCP has no balance tool, so **Connect live balance…** reads it the way Tripo's
  website does (`GET https://api.tripo3d.ai/v2/studio/user/profile/payment`, `data.wallet.total_credit`) with the
  website's sign-in cookie `ory_kratos_session`, which you copy from the browser (F12 → Application → Cookies) and
  paste once; it lasts about a month. It is kept encrypted for your Windows user in
  `%LOCALAPPDATA%\PropPipeline\app\tripo_auth.bin`, never in settings, job records, logs or the shared drive. Not an
  official API: if Tripo changes it the pill turns orange and the estimate takes over. Every live reading also
  becomes the estimate's new starting point.

## Objects and chats on several computers

Off by default, and **one object at a time**: every object shows a **cloud symbol** (in the library and in its
header). An outline cloud with an arrow = only on this computer; click it to put the object in the cloud (it also
turns the drive on: the settings menu's **Share on the project drive**). A filled cloud = in the cloud (pale when its
working files are on another computer); its tooltip says when it was last backed up. Objects that were on the drive
before 0.25.0 and objects made on other computers count as in the cloud. An object in the cloud is kept next to the
Prism project, in `00_Pipeline\MenaProp\objects\<object id>\` (settings `share_dir` picks another
folder): its record with the whole chat, the small results (concept, renders, preview model, low-poly FBX, the three
Unity maps) and Claude Code's own conversation file. Another computer with the switch on shows the same objects a few
seconds later, and Claude remembers the conversation there because its conversation file came along. When that file is
missing, the app starts a new Claude session and gives it the written conversation instead.

- Every object has one **home**: the computer with its working files (HD model, Painter project, bakes). On the other
  computers you can read and continue the chat, look at the result, send it to Prism and export it; the library marks
  such objects with a small screen. To change it elsewhere, use **Work on it here** in the object's menu: the files
  come from the object's **backup** on the drive and the asking computer becomes the home. One home at a time, so the
  files never fork.
- **What comes is your choice** (2026-12-08): the dialog first says how big it is, and nothing is copied before its
  **Bring it here** (a running copy has **Stop** in the header; the object then stays where it was). The object itself
  always comes (current result, HD model, bakes). Its **versions** are picked, each with a small picture, the newest one
  checked. The **Painter project** (200-300 MB) is off; **Open in Painter** brings it when it is needed. What is left
  stays in `full\` on the drive, later backups keep it there, and History has **Bring from the drive** for a version.
  Files that are here already or that versions share are copied once. Caches (Painter's `.assbin`, the 3D view's GLBs
  of old versions) are neither backed up nor brought.
- The small pictures are `versions\thumbs\<fp>.jpg` (160 px, 1-5 KB), always from the camera of the persp render: made
  when a version is kept, for older versions before the next backup or when another computer opens the dialog. A
  version with separate parts (glass) is rendered with them by Blender in the background.
- **Backup of the working files** (2026-12-06): the home computer mirrors the object's whole working folder (HD model,
  Painter project, bakes, history; not old attempts) into `<object id>\full\` after every change, never while a job or
  chat turn runs, one object at a time, at most every 2 minutes per object; only changed files are copied, and files
  removed at home go from the copy too. `backup.json` says when, from which computer and for which record. So the home
  computer does not have to be on for **Work on it here**, and the team's project drive always holds a full copy
  (about 300-400 MB per object at 4K). The object's header says "backed up 2 min ago" / "backing up to the drive…".
  An object without a backup yet: the home computer is asked to hand it over as before (it needs MenaProp open).
- No locking exists on a synced drive. One file per object, the newer record wins, and while one computer runs a job or
  a chat turn on an object the others refuse to chat on it ("in use on ...").
- "Remove from list" hides the object on this computer only; it stays on the drive for the others.
- Sign-ins, keys and the per-machine config never go to the drive. Everyone who can open the drive can read the chats.
- Logic: `app/shared.py`; tests: `tests/test_shared.py`.

## MenaProp as an MCP server (Claude Code and others)

Settings menu (the gear), **Claude and local model…**, **Connect** adds MenaProp to this user's Claude Code
(`claude mcp add --scope user menaprop`); sessions opened after that have its tools. **Copy the settings for other
programs** gives the JSON for Claude Desktop, Cursor and others. The server is `MenaProp-MCP.exe` (`app/mcp_server.py`,
standard library only): it talks MCP over stdin / stdout and turns every tool into calls to the running app's own local
API, with the same checks as the window; it opens MenaProp when it is closed.

- 33 tools: look (objects, pictures, versions, Prism library), make (new object, model / texture again, candidates,
  variations, rig), change (material, low-poly, parts, versions), send (Prism, Unity, a folder), stop, rename, delete,
  talk to the app's own chats, answer a card, and `menaprop_api` for everything else the window can do.
- **No limits** (the user's decision, 2026-12-08): paid steps, publishing and deleting run at once. The tools say so in
  their description and annotations, so the client's own permission settings decide whether it asks first.
- The app's own chats never get this server (`chat.mcp_denied`): there a paid step still waits for the user's OK.
- It is not reachable through the companion tunnel.
- It is an exe of its own because a client keeps it running for hours and Windows locks a running exe: an update moves
  it aside (`installed._drop_mcp`) and the client gets the new one the next time it starts the server.
- Tests: `tests/test_mcp.py`.

## Companion mode: the app from a phone, a tablet or another computer (0.30.0)

A PC where MenaProp is open can be used from a phone, a tablet or any browser over the internet, through a **Cloudflare
Tunnel** (`app/remote.py`). The app itself still listens on 127.0.0.1 only; Cloudflare's connector `cloudflared`, run
by the app, brings the requests for this PC's public name to it.

Set up once per PC (settings menu, **Companion…**):
1. In Cloudflare (a domain on Cloudflare, Zero Trust): Networks, Tunnels, a tunnel for this PC with a public hostname
   (e.g. `pc1.<domain>`) and the service `http://localhost:<port>` (the dialog shows the port); and an **Access
   application** for those hostnames with a policy for the team's e-mails.
2. In the dialog: the hostname, the tunnel's token (kept encrypted for the Windows user with DPAPI, given to cloudflared
   in its environment, never on a command line or in a file), **Install** cloudflared (Cloudflare's GitHub release,
   checked against the SHA-256 GitHub lists, into `PropPipeline/tools`), then **On**.

Three locks:
- **Cloudflare Access**: every request through the tunnel must carry Access's signed token
  (`Cf-Access-Jwt-Assertion`, RS256). The app checks its signature with the team's public keys
  (`https://<team>.cloudflareaccess.com/cdn-cgi/access/certs`, cached, fetched again for a new key), that it is for
  this Access application (its **AUD tag**), from the team's issuer and not expired. The team name and AUD tag are set
  in the dialog; without them the tunnel lets nothing in. A made-up or copied header does not work.
- **A paired device**: **Pair a device** on the PC shows a 6-digit code (5 minutes, 5 tries, once); typed on the device
  it gives that browser a random key in a Secure, HttpOnly cookie. Only the key's SHA-256 is kept
  (`companion_devices.json`, on the project drive when sharing is on, so one pairing works on every PC of the team).
  **Remove** locks a device out. The PC's own page token never works through the tunnel and never reaches the device.
- **Follow and approve only** (first version): the object list, chats (with pictures), approval cards (paid steps still
  wait for their OK there), App notes, results, thumbnails and the 3D view. New objects, setup, updates, deleting,
  renaming, folders, Prism forms and the companion settings answer 403.

**A new PC of the team** needs only its address and its tunnel token: the team's Access name and AUD tag are kept on
the project drive (`companion_team.json`, written by the PC that set them; names only, no keys or tokens) and filled in
by themselves, and the dialog suggests the next free address (`mp1` taken -> `mp2.<domain>`).

**The Android app** (`android/`, built by `android/build_apk.py` without Gradle; the signing key stays in
`%LOCALAPPDATA%\PropPipelinendroid`): the companion page in a WebView drawn under transparent bars, the navigation
bar hidden, the middle 200 dp of the side edges kept from the back gesture, Back closing what is open first
(`window.mpBack`), the keyboard height told to the page (`--kb-h`). It is served at `/MenaProp-Companion.apk` (the
drive copy first, else the one shipped with the setup) with its version at `/MenaProp-Companion.json`; from 1.4 the app
checks that file (every 6 hours, or long press Back, Check for update), downloads a newer APK through Access, checks its
SHA-256 and hands it to Android's installer (one confirmation; Android never lets a sideloaded app update silently).

**On a phone** (up to 820 px, body class `msheet`): the 3D view fills the screen under the top bar (the view selector,
full screen and an **i** button for the Images / Prism / Details / Notes / Log panel, which opens as a sheet of its own);
the chat is a sheet at the bottom with a drag handle (peek: the last message and the input; half; full; a tap on the
handle toggles, a flick snaps); the objects are a drawer from the left (the menu button or a swipe from the left edge).
The main chat and asset pages have no 3D, so their sheet is full. iPads in landscape keep the columns.

The open PCs are listed on the project drive (`companion_pcs.json`, every 5 minutes); the settings menu (the gear)
of a companion page has the PC it is on and the others to switch to. The page can be added to the home screen
(a web app manifest). Tests: `tests/test_new_tools.py` class Companion.

**Phone and iPad layout** (`body.remote` only; the desktop window is unchanged): on narrow screens (up to 820 px: phones
and iPad split view), the page shows one full-height column at a time with a fixed bottom tab bar (**Objects**, **Chat**
with a dot when the current object has a pending approval card, and **3D**), and respects iPhone safe areas (`viewport-fit=cover`). On iPad landscape (821 to
1099 px), Objects and Chat stay side by side and the **3D** button in the object's header opens the 3D panel as a
full-screen sheet with a Close button. Touch targets are at least 44 × 44 px, inputs use 16 px text so iOS does not zoom
on focus, hover-only actions and double-click-only controls are replaced with single-tap controls (tooltips are hidden),
and `visualViewport` keeps the chat composer in view above the on-screen keyboard.

## Local model (small jobs, free and offline)

Settings (the gear) > **Local model**: **Download** once (about 2.6 GB, into `%LOCALAPPDATA%\PropPipeline\llm\`), then
**Use it**. It is Qwen3.5-4B (Apache-2.0) run by llama.cpp's `llama-server` (MIT, the Vulkan build: NVIDIA, AMD and Intel
cards); both downloads are pinned and checked against their SHA-256 (`app/localllm.py`). It does three small jobs:

- names a **new conversation tab** after its first answer (a name you typed, or a rename, always wins);
- sorts a **new app note** into Bug / Idea / Note when you leave the kind as it was (a kind you click always wins);
- drafts the **Prism version note** in an empty Version note box (edit it before Send).

The chats stay on Claude. The server starts on the first job, listens on 127.0.0.1 only and stops after 5 minutes
without work. While **Blender or Substance Painter** runs it starts on the processor only, so it takes nothing from a
bake (about 8 s per answer there; under a second on the graphics card). Off, or without the files, nothing changes:
the tabs keep "Conversation 2", the notes keep the kind you set, the box stays empty. **Remove** deletes the files.

## The window

The frameless window resizes from all four edges and all four corners (disabled while maximised; minimum size 900 × 620,
where the top bar, columns and dialogs stay compact and scrollable).

**Left: the library.** It shows the Prism project: asset folders, assets, products and versions (read in the
background; about 10-20 s on the network drive, refreshed every 5 minutes, after a publish, and with the ↻ button).
An asset made with this app opens its object; other assets open an asset page with "New object for this asset".
Objects not in Prism yet appear with a dashed "new" badge.
- Search box, and filter chips: Approval (waiting for your approval), Unpublished, Changed (changed here after the last
  publish, shown as "v0001 ↑"), Error, Today (changed in the last 24 hours). A chip shows only when something matches.
- Grid / list toggle, ★ to pin, Pinned and Recent sections.
- Ctrl+click several objects: "Ask all…" (opens the master chat with their names) or "Send to Prism" (one publish
  per object after one confirmation).
- Drop an image on a folder to start a new object in that folder.

**Middle: the chat.**
- Every object has its own Claude conversation, with its concept image, progress, results and cards. Ask in plain
  words ("less oxide", "make it 3000 faces", "the depth is wrong"). Claude looks at the renders and answers, and the
  app runs what it proposes: free steps at once, paid steps and Prism publishing only after you approve a card.
- **All objects** (top left) is the master chat: it sees every object and can pass a message to an object's chat. It
  cannot approve anything.
- Under the message box: model (sonnet, opus, haiku, fable, Opus plan = Opus while planning and Sonnet to run, Default =
  the account's default; `/model` also takes a full name and the 1M context form, e.g. `sonnet[1m]`), effort, **Plan**
  (Claude plans, runs nothing) and **Max plan / API credits** (what this chat spends). A
  Stop button ends a reply. Slash commands: `/clear`, `/model`, `/effort`, `/plan`, `/usage`, `/help` are handled by
  the app; any other `/command` (skills, `/compact`, `/context`, your own) goes to Claude Code as typed.
- Object menu: "Run again without credits", "Continue where it stopped", "Cancel", "Remove from list" (files stay),
  "Send to Prism".

**Right: the panel**, with tabs:
- **3D**: the finished low-poly with its maps. Views Material, Base colour, Normal, Clay; Wireframe, Rotate,
  light/dark background, Centre.
- **Open full viewer** (or "3D" in the object's title bar) puts the model over the whole window; Esc goes back.
  - Top: the object (name, folder, how its material is made; the chip's menu switches Claude decides / Naci's silver /
    Designer sliders), view modes **Lit / Clay / Wire / UV** (a lettered checker: stretching, seams and mirrored
    islands show) **/ Normals**, a picture of the view (PNG with a transparent background, into the object's
    `shots/` folder), Send to Prism.
  - Left: rotate / move / zoom for the mouse, the size box (width, height, depth), the sun (drag on the view to move
    the light), floor grid, axes; the axis ball (click an axis to look along it); triangles, vertices, materials,
    maps and fps.
  - Right, **Material**: the GLB's materials, preview sliders (roughness, metallic, normal strength, reflections: the
    view only) and its maps (click one to see it on the model). "Ask for this look" sends the preview values to the
    object's chat; with the Designer material, Wear and Patina sliders are saved for real ("Save", seconds, free).
    **Light**: background (blurred render, light, dark), exposure, studio and key light, light angle and height.
    **Stats**: the model's numbers and the pipeline's (faces, high-poly, low-high gap, Painter checks).
  - Bottom: turntable (play, turn by hand, speed), cameras Front / Side / Back / ¾ / Top, and **Ask for a change**:
    a message to the object's chat. Alt + click on the model pins a spot first; the message then says where it is
    (top / bottom, left / right, front / back, the material and the point).
  - Preview changes (sliders, light) are dropped when you leave the viewer; nothing in the files changes.
- **Images**: renders, the low-poly sheet, the concept, the maps (and the four views, when used).
- **Material**: sliders and colour pickers for the 15 material values (metal / non-metal thresholds, oxide, polish,
  roughness). Apply rebuilds the material in a few seconds, free.
  - **Preview while you slide** (Designer material): a moment after a slider stops, the real Substance Designer
    (`sbsrender`) makes the maps at 1024 px from the new values (about 1.5 s; 1.8 s from slider to screen measured on
    tex4k) and the 3D view shows them; "Preview · 1.4 s" says it is on. One render at a time; the newest values always
    get their turn. Nothing of the object changes (the maps go to `substance/material/preview/`): Apply still makes the
    real maps at full size for Unity and Prism. Undo or Defaults takes the preview off. The full viewer's Wear and
    Patina sliders preview the same way. Not for the Claude / Naci's silver materials (made in Painter).
- **Prism**: versions with comment, author and date, whether this object changed since the last publish, and which
  version the Unity project has.
- **Log**: warnings and the full log of the object.

**New object**: drop a concept image (PNG / JPG / WebP, up to 20 MB, the whole object) or "Pick from Higgsfield"; give
a name (letters, digits, `_`) and a Prism asset path (default `Props/<name>`). Settings: low face limit (500-50000),
high-poly detail (500k / 1M / 2M), texture 1024 / 2048, and **Four views first** (Tripo only: Tripo first draws front /
left / back / right views of the concept and builds the model from all four; better depth, one extra paid image job;
the model step of this path is not yet verified end to end). "Start with my own model files (no Tripo)" takes a
textured high-poly `.glb` / `.fbx` (and optionally a low) and spends nothing. The note under Start says what it costs.

## Credits and approvals

| Spends credits | Free |
|---|---|
| New object with Tripo: one paid job (two with "Four views first") | own model files |
| New object with Hunyuan 3D: one paid job | material changes (Material tab or chat) |
| Chat "new model" (regenerate) and "new texture" (retexture, Tripo only) | "Run again without credits" (new low, bake, material) |
| | Prism publishing (no credits, but it writes to the team's shared project) |
| | the chats (your claude.ai subscription) |

- Pressing **Start** on a Tripo / Hunyuan object is the approval for that job.
- Paid steps proposed in a chat appear as a card ("Spends Tripo credits") with **Approve** / **Cancel**, plus a second
  "Approve?" question. Prism publishing is a card too. Nothing paid runs from the master chat on its own.
- "Continue where it stopped": finished Tripo tasks are not charged again; a task that had not finished may start again
  (and cost again). A Hunyuan task already submitted is polled, not paid again (for about a day; Hunyuan keeps a task
  id for 24 hours).
- Through the MCP, Tripo has no free retries: every retry is a new paid job.
- The chats run Claude Code with all its tools and no permission prompts (the app cannot show them). Tripo's
  generating tools and Higgsfield's generating / publishing tools are blocked, and Claude is told never to spend
  credits another way. This is a tool block plus a rule, not a sandbox.

## Where things are

- `%LOCALAPPDATA%\PropPipeline\config.json`: this machine's Painter / Blender paths and the runs folder (edit the
  `runs` line to move it).
- `%LOCALAPPDATA%\PropPipeline\app\`: the app's own records: `jobs.json` (objects and chats), `master.json`,
  `settings.json` (Prism project, Unity project), `hunyuan.json` (your key), `hf_auth.bin` (Higgsfield sign-in,
  encrypted for your Windows account), caches. Never copy these to another person.
- Runs folder (default `Documents\MenaProp\runs\`): one folder per object, `<name>_tripo\`: `input\` (concept),
  `source\` (downloaded HD), `multiview\`, `shots\`, `substance\` (Painter project, bakes, Unity maps), renders,
  `<name>_preview.glb`, `summary.json`, `prism\`.
- Prism: `<asset>\Export\<product>\vNNNN\` with the FBX and the three maps. Every publish is a new version; nothing is
  overwritten. Default product name `<name>_model`.
- Never in the repository or in Setup: keys, tokens, sign-ins, `config.json`, job records, run outputs
  (`*.glb`, `*.fbx`, `*.spp`), `dist\`.

## Troubleshooting

- **"Tripo not added" / "sign-in needed"**: "Open setup" and press Connect on Tripo (it runs `claude mcp add --transport http --scope user tripo https://msapi.tripo3d.ai/mcp` and `claude mcp login tripo`).
- **"Claude Code missing"**: install Claude Code and sign in once by running `claude` in a command prompt.
- **"Painter missing" / "Blender missing"**: install it, start Painter once, then "Open setup" and "Check again".
- **"A Substance Painter is already open"**: the app never closes a Painter you opened. Save your work, close
  Painter, then "Continue where it stopped".
- **Download failed (HTTP 403 / 410)**: Tripo's links expire. "Continue where it stopped" reads a fresh link
  without paying again.
- **Material looks painted over / everything metal**: Designer (`sbsrender`) was not found and the Painter fallback
  was used (see the Log tab warning). Install Designer or set `PROP_SBSRENDER`.
- **Library empty or "Prism project not found"**: is the network drive connected? Pick the project again and press ↻.
- **"MenaProp folder not found (run_prop.py)"**: the exe was moved out of its folder. Run Setup again.
- **The app was closed during a job**: the job shows as failed; "Continue where it stopped".
- **Flat or squashed depth**: ask the chat for a new model with four views (paid).

## Folders

| Path | What |
|---|---|
| `app/` | the app: server, window, first-run screen, chats, Tripo / Hunyuan / Higgsfield clients, `build_exe.ps1` |
| `setup/` | MenaProp-Setup.exe: `setup_main.py`, `setup.html`, `build_setup.ps1` |
| `run_prop.py` | everything after the model generator: Blender, Painter, Designer material, renders, maps |
| `tripo/` | Blender scripts (low from high, Unity FBX, preview GLB, renders) |
| `substance/` | hidden Painter runner and the Painter job stages |
| `designer/` | the material: `prop_material.sbsar` (used) and `.sbs` (editable), `build_prop_material.py` |
| `prism/` | Prism publish and library reader (run with Prism's own Python) |
| `PIPELINE_NOTES.md` | what was learned on each run, newest first |
| `tests/` | synthetic test model pair (no credits) |
| `panel/`, `setup/MenaProp-Kur.cmd`, `prompts/`, `CLAUDE.md`, `CLAUDE_RUNBOOK.md` | the older Prop Panel workflow (see the runbook's Legacy section) |
