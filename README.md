# MenaProp (PropPipeline) 0.3.0

Concept image in, game-ready prop textures out: Tripo makes one textured HD v3.5 model -> Blender makes the low-poly
from it (decimate to the face budget, UV, colour bake) -> Substance 3D Painter bakes the HD onto the low (normal, AO,
curvature), oxidized silver -> Unity URP textures. Everything runs from the MenaProp app.

## Install on a new computer

Open the control panel artifact (the owner shares its link) and press "Kurucuyu indir". The downloaded
`MenaProp-Kur.cmd` installs what is missing with winget (Git, Python, ImageMagick, Blender, Claude Code), downloads
this repository into `Documents\MenaProp`, connects Tripo, runs the one-time setup, puts a shortcut on the desktop and
opens the panel. It is safe to run again. Substance 3D Painter must be installed by hand (Adobe account).
The same file is in this repository as `setup/MenaProp-Kur.cmd`.

## Start

Double-click `MenaProp.cmd` (the desktop shortcut after installing). It opens the MenaProp app window; keep the small
console window open while you use it. The first start runs a short setup (finds Substance Painter and Blender,
installs the Painter job hook).

## How it runs

Drop the concept image of the whole object in the app, give it a name, press "Başlat". The app runs the job on this
computer, one job at a time, and shows each step, the model picture, the render and the Unity maps:
1. Tripo (paid, one task): Claude Code runs headless inside the app and does only the Tripo MCP calls (upload, one
   textured HD v3.5 model), with your own Tripo account and credits. Tripo Studio credits can only be used through
   the web app or the MCP, which is why Claude Code is embedded.
2. Free: `run_prop.py` downloads the HD, makes the low from it in Blender, bakes in Substance Painter (hidden, always
   closed), renders. "Kendi modellerim" runs step 2 with your own high file (and optionally a low). "Kredisiz tekrar"
   re-runs step 2 of a finished job with the model it already downloaded. "Devam et" continues a failed job; finished Tripo tasks are not
charged again (same idempotency keys). Outputs: `<runs>/<name>_tripo/`.

The older claude.ai Prop Panel artifact + Claude worker flow (`panel/`, `CLAUDE_RUNBOOK.md`) still exists but the app
replaces it.

## Needs

Windows, Python 3, Git for Windows, ImageMagick, Substance 3D Painter, Blender. Setup finds the installed versions once
and stores them in `%LOCALAPPDATA%\PropPipeline\config.json`; run `install.ps1` again to re-detect.

## Contents

| Path | What |
|---|---|
| `MenaProp.cmd` | opens the MenaProp app (one-time setup on first start) |
| `app/` | the app: local server (`server.py`), its window (`index.html`), the Tripo step through headless Claude Code (`tripo_agent.py`) |
| `setup/MenaProp-Kur.cmd` | automatic installer for a new computer (also offered by the panel) |
| `install.ps1` | per-machine setup |
| `designer/` | the prop material (Substance Designer, mask based): `prop_material.sbs` / `.sbsar` and `build_prop_material.py` that builds it through the Designer MCP |
| `run_prop.py` | everything after the Tripo steps in one command: align high + low, Painter bake, render, maps |
| `tests/make_test_pair.py` | synthetic high + low pair to test `run_prop.py` without Tripo credits |
| `panel/` | source of the Prop Panel artifact page, and the script that embeds the installer in it |
| `prompts/flatten_sheet_prompt.md` | Higgsfield prompt for the flat parts sheet |
| `tripo/` | download + prepare a Tripo model, Blender helpers |
| `substance/` | unattended Painter runner (hidden desktop, always closed afterwards, read-back checks) and the fake-bake stages |
| `CLAUDE.md` | read by Claude Code when it starts in this folder; points it to the runbook |
| `CLAUDE_RUNBOOK.md` | what the Claude worker does for each panel job |

Built-in rules: 5000 faces is the total for a prop; relief comes from the normal map; Unity textures 1024 by default.
