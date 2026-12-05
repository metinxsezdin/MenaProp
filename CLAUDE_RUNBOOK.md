# Runbook for the Claude worker ("paneli isle")

Panel artifact slug: 4df2415a-a4fa-4b44-b31d-8051bf2953d3 (db + assets). Package root = this folder.
Read PIPELINE_NOTES.md first: it holds nc's rules (5k total, flat modules, show the model, keep failed attempts).

## Loop

1. `db_query` collection `jobs`, where status == "queued", orderBy createdAt. Read `meta/config` for the inbox and runs folders.
2. `db_write` merge `meta/worker` {state: "working", lastSeen: <ms>, note}. For the job: update status "working", step.
3. Do the job (below). After each stage update `step`; append short lines to `log` (keep under 30).
4. Upload result images with `upload_asset` (from disk), write their ids into `results` {sheet, preview, maps}.
5. Finish: status "done" or "failed" (+ `error`), `stats.tris`, `credits`, `outDir`. Set `meta/worker` back to idle.
6. Also send the model sheet and render to nc with SendUserFile, and add a row to PIPELINE_NOTES.md (Runs).
Never read image assets back with read_asset (base64 floods the context): the full-size file is in the inbox folder.
db_write needs ifVersion for existing documents; send one db_write at a time.

## Job kind "prompt"

Open `<inbox>/<file>` (the concept render), look at it, and write the filled prompt from
`prompts/flatten_sheet_prompt.md` (current version) into the job's `prompt` field. Add a part list only if the object
needs one. No credits, no Tripo.

## Job kind "run" (costs Tripo credits, about 45)

Run folder: `<runs>/<name>_tripo/`.
1. Tripo MCP: `tripo_create_image_upload_grant` -> curl PUT the file -> `tripo_image_to_model`
   (family smart_mesh, Nexus-v1.0-20260214, texture false, face_limit = settings.faceLimit, never above 5000).
2. Poll `tripo_get_model_task`; then `tripo_texture_model` (same image_key, standard, delight false, original_image); poll.
3. `tripo_get_model_asset` -> `sh tripo/prepare_model.sh "<model_url>" <run folder> <name>` (shots sheet = the model picture).
4. Write `<run folder>/substance/job.json`: mesh, basecolor, out_dir, name,
   stages [setup, shape, normal, bake, material_oxidized_silver, export_unity], shots [], size_log2 (10 or 11),
   work_size_log2 11, quit true. Depth: set PropJob height_depth from settings.depthCm (job key `height_depth`; add support if missing).
5. Start with the PowerShell tool: `substance/run_job.ps1 -Job <job.json>`. Wait for done.json (cap the wait, then check).
   A Painter left open by an earlier job with no unsaved work: close it. Never close nc's own Painter.
6. `sh tripo/blender.sh --background --factory-startup --python tripo/preview_pbr.py -- ...` for the render (always call
   Blender through blender.sh: it uses the Blender installed on this machine); build a maps sheet with ImageMagick.
Idempotency keys: `<name>-<file>-<stage>-NN`; a new key only for a new intent.
