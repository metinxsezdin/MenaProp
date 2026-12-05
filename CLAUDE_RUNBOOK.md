# Runbook for Claude in the MenaProp folder

All paths below are relative to the folder this file is in (the repository or an unpacked release).
Machine settings: %LOCALAPPDATA%/PropPipeline/config.json (runs, painter, blender; written by install.ps1).
Rules that always hold: 5000 faces is the total for a prop (never raise face_limit); the relief comes from the normal
map; show the model picture after every run; keep failed attempts; close Painter after a job; never close a Painter the
user opened. Never write keys, tokens, signed URLs or e-mail addresses into files, job records or commit messages.
PIPELINE_NOTES.md ("Rules learned", newest first) is the source of truth for what the pipeline does now.

## Current flow (2026-12-05): the MenaProp app

Jobs no longer arrive from a panel. The person works in the MenaProp app (MenaProp.cmd -> dist\MenaProp\MenaProp.exe,
or app/server.py from source; see README.md). The app does everything itself:
- the model step: Tripo through Claude Code run headless by the app (app/tripo_agent.py: one textured HD v3.5 model,
  or four views first and then the model), or Hunyuan 3D through its API (app/hunyuan3d.py);
- everything after it: run_prop.py (Blender low from the HD, Painter bakes, Designer material, Unity maps, renders);
- every object's chat and the master chat ("All objects"): Claude Code run headless by the app (app/chat.py), with
  paid actions and Prism publishing shown as confirmation cards;
- Prism publishing (prism/publish_prism.py) and the library (prism/prism_tree.py), run with Prism's own Python.
App records: %LOCALAPPDATA%/PropPipeline/app/ (jobs.json, master.json, settings.json). Do not edit them by hand while
the app is open. Outputs: <runs>/<name>_tripo/.

A Claude Code session opened in this folder is NOT a worker any more: there is no queue to process. CLAUDE.md still
describes the old worker; follow this file and PIPELINE_NOTES.md where they differ.

## Doing a run by hand (only when the app cannot be used)

Costs Tripo credits: ONE paid task, a textured HD v3.5 model. Through MCP there are no free retries: never retry a
paid step on your own.
1. Upload the concept image (`tripo_create_image_upload_grant`, then one curl PUT); `tripo_image_to_model` family hd,
   v3.5-20261108, texture true, texture_quality standard, delight true, geometry_quality standard,
   face_limit = high-poly detail (default 1000000); poll `tripo_get_model_task`; `tripo_get_model_asset` -> model_url.
   One idempotency key per intent: `<name>-<file>-<stage>-NN`.
2. `python -I run_prop.py --name <name> --high-url "<HD model_url>" --face-limit 5000 --size-log2 <10|11>`
   (PowerShell tool; it blocks for a few minutes). No low: Blender decimates the HD to the face budget, Smart UV
   Project, bakes the HD's colour onto it; Painter bakes the mesh maps from the HD; the Designer material
   (designer/prop_material.sbsar via sbsrender; Painter material as fallback) makes the Unity maps.
   Exit code 0 = every step and every Painter check passed. Read `<run folder>/summary.json` either way.
   If a Painter is already open, the job refuses to start.
3. Show the user `shots/<name>_sheet.jpg` (model picture), `<name>_preview_persp.png` (render) and `<name>_maps.jpg`.
Free test without Tripo: `blender -b --factory-startup --python tests/make_test_pair.py -- <dir>`, then
`python -I run_prop.py --name test --high-file <dir>/test_high.glb --out <dir>/run`.

---

## Legacy: Prop Panel

Everything below describes the OLD workflow (claude.ai "Prop Panel" artifact + a Claude Code worker, panel/ folder,
setup/MenaProp-Kur.cmd). The MenaProp app replaced it on 2026-12-05. Kept for reference only; do not start it unless
the user asks for exactly that.

### Where jobs came from

The queue was the Prop Panel artifact on claude.ai (its database: collection `jobs`, docs `meta/worker`, `meta/config`).
The panel's link was kept in %LOCALAPPDATA%/PropPipeline/config.json as `artifact_url` (slug: `artifact_slug`). Never
write the link into the repository.
The worker processed the queue only when told: when the session started (MenaProp shortcut) and when the user asked in
the window (a short word like "işle"). It never polled on its own (nc, 2026-12-05). The panel could not wake a local
Claude Code session.

### Loop

1. `db_whoami` for your own user id. `db_query` collection `jobs` where status == "queued", oldest first. Take only jobs
   whose `owner` is your user id (or that have no owner, if the user agrees): every person runs jobs on their own
   computer with their own Tripo account and credits.
2. `db_write` merge `workers/<your user id>` {state: "working", lastSeen: <ms>, note}. Write it every time you process
   the queue, also when it is empty (state "idle"). For the job: status "working", step.
3. Input picture: `read_asset` with the job's `image` id (full size; `thumb` is only a preview). The client saves a copy
   under the session scratchpad `artifact-files/<slug>/<id>.<ext>`; copy that file into the run folder. Read it once.
4. Do the job ("Doing a run by hand" above). After each stage update `step`; append short lines to `log` (under 30).
5. Results: `upload_asset` the model sheet, render and maps from disk; write their ids into `results` {sheet, preview, maps}.
6. Finish: status "done" or "failed" (+ `error`), `stats.tris`, `credits`, `outDir`. `workers/<your user id>` back to idle.
7. Also send the model sheet and render to the user with SendUserFile.
db_write needs ifVersion for existing documents; send one db_write at a time. Never read the same image asset twice.

### Job kind "prompt"

Done by the panel itself (it asks Claude with the image and saves the finished job). If an old queued prompt job is
found anyway: open the input picture, write the prompt from `prompts/flatten_sheet_prompt.md` (current version) plus a
"Pieces of this object: ..." line into the job's `prompt` field. No credits, no Tripo.

### Old two-model flow (replaced: separate generations do not bake well)

Two Tripo models of the same concept image; Painter baked the high one onto the low one.
1. Tripo MCP: `tripo_create_image_upload_grant` -> curl PUT the file once; both models use the same image_key.
2. HIGH: `tripo_image_to_model` family hd, model_version v3.5-20261108, texture false, geometry_quality standard,
   face_limit = highFaces (default 1000000). LOW: `tripo_image_to_model` family smart_mesh, model_version
   Nexus-v2.0-20260801, texture false, quad true, face_limit <= 5000. Poll each with `tripo_get_model_task`.
3. Texture the LOW only: `tripo_texture_model` (source = the low's model id, same image_key, standard, delight false,
   texture_alignment original_image); poll.
4. `tripo_get_model_asset` for the HIGH and the TEXTURED low -> their `model_url`s.
5. `python -I run_prop.py --name <name> --high-url "<high model_url>" --low-url "<textured low model_url>" --size-log2 <10|11>`
   aligns the low onto the high in Blender (bbox fit + ICP), then the same Painter / material / maps chain.
   `summary.json`: `steps.align.after` (p95 above ~5% of the size means bake misses), `steps.align.warnings`.
The old fake-normal chain (Painter stages shape, normal, bake) still exists for single-model runs.
