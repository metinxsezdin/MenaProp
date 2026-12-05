# Runbook for the Claude worker ("paneli isle" = process the panel)

All paths below are relative to the folder this file is in (the package folder, or the unlocked core in the
locked distribution). Machine settings: %LOCALAPPDATA%/PropPipeline/config.json
(inbox, runs, painter, blender, and for the owner: artifact_slug, artifact_url, doc_url).
Rules that always hold: 5000 faces is the total for a prop (never raise face_limit); parts are flat modules and the
relief comes from the normal map; show the model picture after every run; keep failed attempts; close Painter after a job.
Never write keys, tokens, signed URLs or e-mail addresses into files, job records or commit messages.

## Two queues, kept the same

- LOCAL: `%LOCALAPPDATA%/PropPipeline/jobs/<id>.json` (one file per job; edit the JSON directly, write atomically),
  heartbeat `%LOCALAPPDATA%/PropPipeline/worker.json` {state, lastSeen (ms), note}. Folders: `config.json` there (inbox, runs).
  Picture fields (`thumb`, `results.sheet/preview/maps`) hold absolute file paths inside the inbox or runs folder.
- ARTIFACT (only if config.json has `artifact_slug`; skip it otherwise): db collection `jobs`, docs `meta/worker`, `meta/config`. Picture fields hold asset ids (`upload_asset`).
Every job must end up in both: when a job is picked up from one queue, create its twin in the other (same name, file,
settings, createdAt; add `twin: <other id>`), and write status / step / results / log to both at the end.

## Loop

1. Read queued jobs from both: list the local jobs folder; `db_query` collection `jobs` where status == "queued".
2. Mark the worker "working" in both places. For the job: status "working", step.
3. Do the job (below). After each stage update `step`; append short lines to `log` (keep under 30).
4. Results: local = file paths; artifact = `upload_asset` (from disk) and the returned ids.
5. Finish: status "done" or "failed" (+ `error`), `stats.tris`, `credits`, `outDir`, in both. Worker back to idle in both.
6. Also send the model sheet and render to the user with SendUserFile, and add a row to the owner's local run notes if this machine has them.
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
5. Start with the PowerShell tool: `substance/run_job.ps1 -Job <job.json>` (add `-TimeoutMin N` for big props, default 15).
   It BLOCKS until the job is finished and Painter is closed. Painter runs on a hidden desktop (never on the user's
   screen) inside a Windows Job Object: when the run ends for any reason, Painter and its child processes are killed.
   Exit code 0 = done.json ok and every read-back check passed; otherwise read done.json (`error`, `checks_failed`),
   checks.json, job_log.txt and, after a timeout, hung_<time>.png. `-Visible` shows Painter for debugging.
   If a Painter is already open, the job refuses to start: never close a Painter the user opened.
6. `sh tripo/blender.sh --background --factory-startup --python tripo/preview_pbr.py -- ...` for the render (always call
   Blender through blender.sh: it uses the Blender installed on this machine); build a maps sheet with ImageMagick.
Idempotency keys: `<name>-<file>-<stage>-NN`; a new key only for a new intent.
