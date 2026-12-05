# Runbook for the Claude worker ("paneli isle" = process the panel)

All paths below are relative to the folder this file is in (the package folder, or the unlocked core in the
locked distribution). Machine settings: %LOCALAPPDATA%/PropPipeline/config.json
(inbox, runs, painter, blender, and for the owner: artifact_slug, artifact_url, doc_url).
Rules that always hold: 5000 faces is the total for a prop (never raise face_limit); parts are flat modules and the
relief comes from the normal map; show the model picture after every run; keep failed attempts; close Painter after a job.
Never write keys, tokens, signed URLs or e-mail addresses into files, job records or commit messages.

## Where jobs come from

The only queue is the Prop Panel artifact on claude.ai (its database: collection `jobs`, docs `meta/worker`, `meta/config`).
There is no local panel. The panel's link is in %LOCALAPPDATA%/PropPipeline/config.json as `artifact_url` (slug: the
`artifact_slug` field, or read it with `get_artifact` from the link). If it is missing, ask the user once for the panel
link and store both fields there. Never write the link into the repository.

You process the queue only when told: when the session starts (MenaProp shortcut) and when the user asks in the
window (a short word like "işle" is enough). Never poll on your own (nc, 2026-12-05). The panel cannot wake a local
Claude Code session, so a job added in the panel waits until then.

## Loop

1. `db_whoami` for your own user id. `db_query` collection `jobs` where status == "queued", oldest first. Take only jobs
   whose `owner` is your user id (or that have no owner, if the user agrees): every person runs jobs on their own
   computer with their own Tripo account and credits.
2. `db_write` merge `workers/<your user id>` {state: "working", lastSeen: <ms>, note} (the panel shows each person their
   own worker). Write it every time you process the queue, also when it is empty (state "idle"). For the job: status "working", step.
3. Input picture: `read_asset` with the job's `image` id (full size; `thumb` is only a preview). The client saves a copy
   under the session scratchpad `artifact-files/<slug>/<id>.<ext>`; copy that file into the run folder. Read it once.
4. Do the job (below). After each stage update `step`; append short lines to `log` (keep under 30).
5. Results: `upload_asset` the model sheet, render and maps from disk; write their ids into `results` {sheet, preview, maps}.
6. Finish: status "done" or "failed" (+ `error`), `stats.tris`, `credits`, `outDir`. `workers/<your user id>` back to idle.
7. Also send the model sheet and render to the user with SendUserFile.
db_write needs ifVersion for existing documents; send one db_write at a time. Never read the same image asset twice.

## Job kind "prompt"

Done by the panel itself (it asks Claude with the image and saves the finished job). If an old queued prompt job is
found anyway: open the input picture, write the prompt from `prompts/flatten_sheet_prompt.md` (current version) plus a
"Pieces of this object: ..." line into the job's `prompt` field. No credits, no Tripo.

## Job kind "run" (costs Tripo credits: ONE paid task, a textured HD v3.5 model)

The MenaProp app (app/) does all of this by itself now; this section is for doing it by hand.
CURRENT FLOW (2026-12-05, replaces the two-model steps below): one textured HD model from Tripo, the low is made
from it in Blender.
1. Upload the image; `tripo_image_to_model` family hd, v3.5-20261108, texture true, texture_quality standard,
   delight true, geometry_quality standard, face_limit = settings.highFaces (default 1000000); wait; get its model_url.
2. `python -I run_prop.py --name <name> --high-url "<HD model_url>" --face-limit <5000> --size-log2 <10|11>`
   (no low: Blender decimates the HD to the face budget, Smart UV Project, bakes the HD's colour onto it, then Painter
   bakes normal / AO / curvature from the HD).

OLD two-model flow (kept for reference; separate generations do not bake well):
Input: the concept image of the WHOLE object (no flattened parts sheet any more, 2026-12-05). Two Tripo models of the
same image are made and Painter bakes the high one onto the low one.
1. Tripo MCP: `tripo_create_image_upload_grant` -> curl PUT the file once; both models use the same image_key.
2. Start both (they may run at the same time):
   - HIGH: `tripo_image_to_model` family hd, model_version v3.5-20261108, texture false, geometry_quality standard,
     face_limit = settings.highFaces (default 1000000).
   - LOW: `tripo_image_to_model` family smart_mesh, model_version Nexus-v2.0-20260801, texture false, quad true,
     face_limit = settings.faceLimit (never above 5000: the rule is 5000 faces for the whole prop).
   Poll each with `tripo_get_model_task` until success.
3. Texture the LOW only: `tripo_texture_model` (source = the low's model id, same image_key, standard, delight false,
   texture_alignment original_image); poll. The high needs no texture: only its shape is baked.
4. `tripo_get_model_asset` for the HIGH model and for the TEXTURED low model -> their `model_url`s (glb or fbx; both work).
5. Everything else is ONE command (PowerShell tool; it blocks, usually 1-3 minutes):
   `python -I run_prop.py --name <name> --high-url "<high model_url>" --low-url "<textured low model_url>" --size-log2 <10|11>`
   It downloads both, aligns the low onto the high in Blender (bbox fit + ICP; the two generations never line up by
   themselves), makes the model picture, runs Painter hidden (setup, bake_high, material_oxidized_silver,
   export_unity; Painter is always closed afterwards), renders the preview and the maps sheet.
   Exit code 0 = every step and every Painter check passed. Read `<run folder>/summary.json` either way:
   `steps.align.after` (how far apart the models still are, % of the size; p95 above ~5% means bake misses),
   `steps.align.warnings`, `steps.painter`, `steps.results` (files to upload), `error`.
   If a Painter is already open, the job refuses to start: never close a Painter the user opened.
   Run folder: `<runs>/<name>_tripo/` (Painter files in `substance/`, model picture in `shots/<name>_sheet.jpg`).
6. Upload `shots/<name>_sheet.jpg` (sheet), `<name>_preview_persp.png` (preview) and `<name>_maps.jpg` (maps).
Idempotency keys: `<name>-<file>-<stage>-NN` (stages: high, low, texture); a new key only for a new intent.
Free test of steps 5-6 (no Tripo): `blender -b --factory-startup --python tests/make_test_pair.py -- <dir>`, then
`python -I run_prop.py --name test --high-file <dir>/test_high.glb --low-file <dir>/test_low.fbx --out <dir>/run`.
The old fake-normal chain (stages shape, normal, bake) still exists for single-model runs.
