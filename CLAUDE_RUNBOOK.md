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
