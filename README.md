# PropPipeline v0.1.2 (2026-12-05)

Concept image in, game-ready prop textures out: Higgsfield parts sheet -> Tripo low-poly + texture -> Substance Painter
fake bake (normal from base colour, baked maps, oxidized silver) -> Unity URP textures. Built in the asset chat for
Nameless Gate. Status: first working version, tested on one lantern; see PIPELINE_NOTES.md for what is still wrong.

- Control panel (queue jobs, see results): https://claude.ai/artifact/AdFyq3egW7pzBY7gHhf36z
- Documentation (workflow, rules, history): https://claude.ai/artifact/6PCPD6ygcLEpNGwrAHCxTc

## How it runs

The panel only queues jobs. A Claude Code session with the Tripo MCP connected is the worker: tell it "paneli isle"
(process the panel) and it follows CLAUDE_RUNBOOK.md. Nothing here runs by itself.

1. Save the image in the inbox folder (shown in the panel) and drop the same file on the panel.
2. Pick "Flatten prompt" (concept render in, Higgsfield prompt out) or "Full proses" (flat parts sheet in, textures out).
3. Tell Claude Code to process the panel. Status, model shots and renders come back to the panel.

## Setup (once per machine)

    powershell -ExecutionPolicy Bypass -File install.ps1

A small one-time setup: it finds the Substance 3D Painter and Blender installed on this machine (newest version of
each), writes their paths to `%LOCALAPPDATA%\PropPipeline\config.json`, and copies the job hook into Painter's startup
folder. After that the pipeline just reads the config; nothing is searched again. If you never run it, it runs by
itself the first time a job starts.

- No version or path is fixed in the scripts: each machine uses its own programs.
- Run it again after installing a new Painter or Blender, or to switch version.
- To force a specific exe, set env `PROP_PAINTER` / `PROP_BLENDER` first, then run it.
- The config is per machine and lives outside this folder, so the package can sit on a shared or synced drive.
- `substance/run_job.ps1 -Job --where` and `sh tripo/blender.sh --where` print what this machine uses.

Also needed: Git for Windows (sh, curl), ImageMagick, Python. Tested with Painter 11.0.2 and Blender 5.2; each run logs
the Painter version and the baker parameter names, so a different version shows what changed.
The hook does nothing unless Painter is started by `substance/run_job.ps1`.
Tripo: the Tripo Studio MCP must be connected in Claude Code
(`claude mcp add --transport http --scope user tripo https://msapi.tripo3d.ai/mcp`, then log in).

## Contents

| Path | What |
|---|---|
| `prompts/flatten_sheet_prompt.md` | Higgsfield prompt for the flat parts sheet (current = v5) |
| `tripo/blender.sh` | runs the Blender installed on this machine (all Blender calls go through it) |
| `tripo/prepare_model.sh` | download a Tripo model, extract base colour, glb -> fbx, model shots |
| `tripo/preview_pbr.py`, `preview_normals.py`, `shots_lowpoly.py`, `glb_to_fbx.py` | Blender headless helpers |
| `substance/run_job.ps1` | start Painter on a job.json; keeps earlier outputs in `attempts/` |
| `substance/prop_job_hook.py` | Painter startup hook that runs the job unattended |
| `substance/prop_fakebake.py` | the Painter stages: setup, shape, normal, normal_variants, bake, material_oxidized_silver, surface, export_unity |
| `panel/index.html` | source of the control panel artifact |
| `CLAUDE_RUNBOOK.md` | what the Claude worker does for each panel job |
| `PIPELINE_NOTES.md` | rules learned, every run (failed ones too), open problems |

## Rules that are built in

- 5000 faces is the total for a prop. Relief comes from the normal map; parts are flat modules that are bent or revolved later.
- Parts sheet material is always oxidized silver, matte.
- Unity textures: 1024 by default, 2048 for hero props.
- Tripo steps cost credits (about 45 per full run, reference value).

Development copy: `D:\menaworks\sea_case\Tools\props`. This folder is the released copy; re-copy after changes and bump VERSION.
