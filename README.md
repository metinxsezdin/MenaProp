# MenaProp 0.14.0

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

Built-in rules: 5000 faces is the total for a prop; the relief comes from the normal map.

## What the machine needs

| Program | Why | Notes |
|---|---|---|
| Windows 10 / 11 | | the window uses Microsoft Edge WebView2 (part of Windows 11) |
| Blender | low-poly, colour bake, renders, Unity FBX | found automatically |
| Substance 3D Painter | the bakes | found automatically; start it once by hand after installing |
| Substance 3D Designer (incl. `sbsrender`) | the material | expected in `C:\Program Files\Adobe\Adobe Substance 3D Designer\`; elsewhere: set `PROP_SBSRENDER` to `sbsrender.exe`. Without it the app falls back to a Painter material with a warning, and the Material tab cannot rebuild |
| ImageMagick | map packing, picture sheets | `magick` must work in a command prompt |
| Claude Code, signed in with a claude.ai subscription | runs the Tripo step and every chat | the app removes API keys from its environment, so the chats always use the subscription, never the API |
| Git for Windows | Claude Code on Windows uses its Bash | |
| Prism 2.1.4.3 | the library and publishing | found in `C:\Program Files\Prism Pipeline\v*` (the old `C:\Program Files\Prism2` is only a fallback) |
| Unity with the Prism package (optional) | import and "Unity has vNNNN" status | `com.prism.unity` 0.3.0 (repo `prism_unity_plugin`, branch `prism-2.1.4.3`) |

Python is **not** needed when you run `MenaProp.exe`. It is needed only to run from source or to build the exe.

## Getting it running

**With Setup** (the way for everyone outside the team): run `MenaProp-Setup-<version>.exe`. It installs for the
current Windows account (`%LOCALAPPDATA%\Programs\MenaProp`, no administrator rights), adds the Start menu and desktop
shortcuts and an "Installed apps" entry (uninstall from there), then opens MenaProp on the first-run screen:
a patch bay: the six pipeline stages as modules and the tools on a shelf. A tool found on the computer is
patched to its stage with a cable; for one that is not, drag its plug into the socket (or press its button) to sign
in, connect or locate it. When every required socket is lit: "Create your first object". Running a newer Setup updates the installation; objects
and settings are kept. Build it with `powershell -ExecutionPolicy Bypass -File setupuild_setup.ps1`
(output `dist\MenaProp-Setup-<version>.exe`, not code-signed). The checklist can be opened again any time with the
"Open setup" chip at the bottom left (shown when something is missing).

**From a release zip** (no Python): unpack `MenaProp-<version>.zip` anywhere and keep the folder as it is: the exe in
`dist\MenaProp\` finds the pipeline files (`run_prop.py`, `tripo\`, `substance\`, `designer\`, `prism\`) by looking
in the folders above it. Double-click `MenaProp.cmd`.

**From the repository**: build the exe once per machine (`dist\` is not in git), then double-click `MenaProp.cmd`:

```
powershell -ExecutionPolicy Bypass -File app\build_exe.ps1
```

Without a built exe, `MenaProp.cmd` runs the app from source with Python.

**Making a release zip** (for the person who builds): `powershell -ExecutionPolicy Bypass -File app\make_release.ps1 -Build`.
It builds, stages `dist\release\MenaProp-<version>\`, checks the layout and that no keys or machine files are inside,
and writes `dist\MenaProp-<version>.zip` with its SHA256. It never uploads anything; it prints a `gh release create`
command you can run yourself. Without `-Build` it uses the existing `dist\MenaProp` and stops if that exe is older
than the app sources.

## First-run setup

1. **Machine setup** (automatic): the first start finds Painter, Blender and Designer (`app/machine.py`), writes
   `%LOCALAPPDATA%\PropPipeline\config.json` (program paths and the runs folder, default `Documents\MenaProp\runs`)
   and copies the job hook into Painter's `python\startup` folder (it does nothing unless the app starts Painter).
   After installing a new Painter or Blender: "Check again" on the setup screen (`install.ps1` is the old way).
2. **Tripo** in Claude Code (once, in a command prompt; sign in with your own Tripo account):
   ```
   claude mcp add --transport http --scope user tripo https://msapi.tripo3d.ai/mcp
   claude mcp login tripo
   ```
   The app shows a red "Tripo not added" / "Tripo: sign-in needed" chip at the bottom left when this is missing; click
   it to check again. Tripo's sign-in lapses after 30 days without use: run `claude mcp login tripo` again.
3. **Hunyuan 3D** (optional): create `%LOCALAPPDATA%\PropPipeline\app\hunyuan.json` with your Tencent Cloud Token Hub
   key: `{"api_key": "<your key>", "model": "hy-3d-3.6", "tex_res": "4k"}`. Only then does New object show
   "Model generator". Not yet verified with a real key.
4. **Higgsfield** (optional): New object > "Pick from Higgsfield" > "Connect Higgsfield". Higgsfield's consent page
   opens in your browser; after you approve, the app can list your projects, folders and images (read-only).
   "Disconnect" removes the sign-in from this computer.
5. **Prism project**: pick it in the drop-down above the library (it lists Prism's recent projects). Publishing uses the
   same project.
6. **Unity project** (optional): in the right panel's Prism tab, "Unity project: ... Change", give the folder that holds
   `Assets` and `ProjectSettings`.

## The window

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
- Under the message box: model (sonnet, opus, haiku, fable), effort, and **Plan** (Claude plans, runs nothing). A
  Stop button ends a reply. Slash commands: `/clear`, `/model`, `/effort`, `/plan`, `/usage`, `/help` are handled by
  the app; any other `/command` (skills, `/compact`, `/context`, your own) goes to Claude Code as typed.
- Object menu: "Run again without credits", "Continue where it stopped", "Cancel", "Remove from list" (files stay),
  "Send to Prism".

**Right: the panel**, with tabs:
- **3D**: the finished low-poly with its maps. Views Material, Base colour, Normal, Clay; Wireframe, Rotate,
  light/dark background, Centre. "Enlarge" makes the panel big.
- **Images**: renders, the low-poly sheet, the concept, the maps (and the four views, when used).
- **Material**: sliders and colour pickers for the 15 material values (metal / non-metal thresholds, oxide, polish,
  roughness). Apply rebuilds the material in a few seconds, free.
- **Prism**: versions with comment, author and date, whether this object changed since the last publish, and which
  version the Unity project has.
- **Log**: warnings and the full log of the object.

**New object**: drop a concept image (PNG / JPG / WebP, up to 20 MB, the whole object) or "Pick from Higgsfield"; give
a name (letters, digits, `_`) and a Prism asset path (default `Props/<name>`). Settings: low face limit (500-5000),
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
- Never in the repository or the release zip: keys, tokens, sign-ins, `config.json`, job records, run outputs
  (`*.glb`, `*.fbx`, `*.spp`), `dist\`.

## Troubleshooting

- **"Tripo not added" / "sign-in needed"**: run the two `claude mcp` commands above, then click the chip.
- **"Claude Code missing"**: install Claude Code and sign in once by running `claude` in a command prompt.
- **"Painter missing" / "Blender missing"**: install it, start it once, then run `install.ps1` again.
- **"A Substance Painter is already open"**: the app never closes a Painter you opened. Save your work, close
  Painter, then "Continue where it stopped".
- **Download failed (HTTP 403 / 410)**: Tripo's links expire. "Continue where it stopped" reads a fresh link
  without paying again.
- **Material looks painted over / everything metal**: Designer (`sbsrender`) was not found and the Painter fallback
  was used (see the Log tab warning). Install Designer or set `PROP_SBSRENDER`.
- **Library empty or "Prism project not found"**: is the network drive connected? Pick the project again and press ↻.
- **"MenaProp folder not found (run_prop.py)"**: the exe was moved out of its folder. Keep `dist\MenaProp\` inside
  the unpacked release (or repo) folder.
- **The app was closed during a job**: the job shows as failed; "Continue where it stopped".
- **Flat or squashed depth**: ask the chat for a new model with four views (paid).

## Folders

| Path | What |
|---|---|
| `MenaProp.cmd` | starts the app (runs `install.ps1` on the first start) |
| `app/` | the app: server, window, chats, Tripo / Hunyuan / Higgsfield clients, `build_exe.ps1`, `make_release.ps1` |
| `run_prop.py` | everything after the model generator: Blender, Painter, Designer material, renders, maps |
| `tripo/` | Blender scripts (low from high, Unity FBX, preview GLB, renders) |
| `substance/` | hidden Painter runner and the Painter job stages |
| `designer/` | the material: `prop_material.sbsar` (used) and `.sbs` (editable), `build_prop_material.py` |
| `prism/` | Prism publish and library reader (run with Prism's own Python) |
| `install.ps1` | per-machine setup |
| `PIPELINE_NOTES.md` | what was learned on each run, newest first |
| `tests/` | synthetic test model pair (no credits) |
| `panel/`, `setup/`, `prompts/`, `CLAUDE.md`, `CLAUDE_RUNBOOK.md` | the older Prop Panel workflow (see the runbook's Legacy section) |
