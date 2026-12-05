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

Double-click `MenaProp.cmd` (the desktop shortcut after installing). It opens Claude Code in this folder as the MenaProp
worker: on start it does the jobs waiting in the panel, and later it runs again when you type "işle" in its
window (it does not poll). The first start runs a short setup (finds Substance Painter and Blender, installs the
Painter job hook).

The control panel is the Prop Panel artifact on claude.ai (the owner shares its link). It works from a phone or a
computer. Each job runs on the computer of the person who added it: the panel records who added it, and every person's
own Claude takes only their own jobs, with their own Tripo account and credits.

## How it runs

Drop an image in the panel, choose "Flatten prompt'u yaz" or "Full proses", press "Sıraya ekle". The panel uploads the
image and adds the job. Your Claude does it when you open MenaProp or type "işle" in its window. Claude follows `CLAUDE_RUNBOOK.md` and writes status, the model picture and the render back to the panel.

## Needs

Windows, Python 3, Git for Windows, ImageMagick, Substance 3D Painter, Blender. Setup finds the installed versions once
and stores them in `%LOCALAPPDATA%\PropPipeline\config.json`; run `install.ps1` again to re-detect.

## Contents

| Path | What |
|---|---|
| `MenaProp.cmd` | opens Claude Code as the MenaProp worker (one-time setup on first start) |
| `setup/MenaProp-Kur.cmd` | automatic installer for a new computer (also offered by the panel) |
| `install.ps1` | per-machine setup |
| `panel/` | source of the Prop Panel artifact page, and the script that embeds the installer in it |
| `prompts/flatten_sheet_prompt.md` | Higgsfield prompt for the flat parts sheet |
| `tripo/` | download + prepare a Tripo model, Blender helpers |
| `substance/` | unattended Painter runner (hidden desktop, always closed afterwards, read-back checks) and the fake-bake stages |
| `CLAUDE.md` | read by Claude Code when it starts in this folder; points it to the runbook |
| `CLAUDE_RUNBOOK.md` | what the Claude worker does for each panel job |

Built-in rules: 5000 faces is the total for a prop; relief comes from the normal map; Unity textures 1024 by default.
