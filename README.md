# MenaProp (PropPipeline) 0.3.0

Concept image in, game-ready prop textures out: flat parts sheet (Higgsfield) -> Tripo low-poly + texture ->
Substance 3D Painter (normal from base colour, baked maps, oxidized silver) -> Unity URP textures.
First working version, tested on one lantern.

## Install on a new computer

Open the control panel artifact (the owner shares its link) and press "Kurucuyu indir". The downloaded
`MenaProp-Kur.cmd` installs what is missing with winget (Git, Python, ImageMagick, Blender, Claude Code), downloads
this repository into `Documents\MenaProp`, connects Tripo, runs the one-time setup, puts a shortcut on the desktop and
opens the panel. It is safe to run again. Substance 3D Painter must be installed by hand (Adobe account).
The same file is in this repository as `setup/MenaProp-Kur.cmd`.

## Start

Double-click `MenaProp.cmd`. The first start runs a short setup on this machine (finds Substance Painter and Blender,
installs the Painter job hook, creates the inbox and runs folders); after that it only opens the local panel at
`http://127.0.0.1:8765`. Keep the window open while you use the panel.

The panel has two versions made from the same page (`panel/index.html`): the local one (this computer; a dropped image
is saved into the inbox by itself) and the claude.ai artifact (phone, any device), whose link the owner shares.

## How it runs

The panel is a job queue. Drop an image, choose "Flatten prompt'u yaz" or "Full proses", add it, then tell your
Claude Code session to process the panel ("paneli isle"). Claude follows `CLAUDE_RUNBOOK.md` and writes status, the
model picture and the render back to the panel. Tripo steps use your own Tripo account and credits (Tripo Studio MCP
connected in Claude Code).

## Needs

Windows, Python 3, Git for Windows, ImageMagick, Substance 3D Painter, Blender. Setup finds the installed versions once
and stores them in `%LOCALAPPDATA%\PropPipeline\config.json`; run `install.ps1` again to re-detect.

## Contents

| Path | What |
|---|---|
| `MenaProp.cmd` | launcher: one-time setup, then the local panel |
| `setup/MenaProp-Kur.cmd` | automatic installer for a new computer (also offered by the panel) |
| `install.ps1` | per-machine setup |
| `panel/` | the control panel page and its local server (127.0.0.1 only, token protected) |
| `prompts/flatten_sheet_prompt.md` | Higgsfield prompt for the flat parts sheet |
| `tripo/` | download + prepare a Tripo model, Blender helpers |
| `substance/` | unattended Painter runner (hidden desktop, always closed afterwards, read-back checks) and the fake-bake stages |
| `CLAUDE.md` | read by Claude Code when it starts in this folder; points it to the runbook |
| `CLAUDE_RUNBOOK.md` | what the Claude worker does for each panel job |

Built-in rules: 5000 faces is the total for a prop; relief comes from the normal map; Unity textures 1024 by default.
