# Prop pipeline: run notes (asset chat)

nc: "bunu 100 kere yapacağız". Every run adds what was learned here. Short, dated, newest first in each section.

## Flow (current)

1. Higgsfield concept image (nc).
1b. nc gives the concept image + the object's name -> I write the filled flatten prompt (prompts/flatten_sheet_prompt.md
   as the base, part list written by looking at the image) -> nc generates the sheet in Higgsfield.
2. Tripo image gen, template "Asset Extraction": exploded / modular parts sheet (nc in browser; not in Tripo MCP).
   Prompt pattern: see "Prompts" below.
3. Tripo MCP: upload sheet -> `tripo_image_to_model` (Smart Mesh) -> `tripo_texture_model` (image = same sheet, delight off).
4. `sh Tools/props/tripo/prepare_model.sh <model_url> <out_dir> <name>`: download, extract base colour, glb -> fbx, shots sheet.
5. Substance Painter unattended: `Tools/props/substance/run_job.ps1 -Job job.json` + startup hook `prop_job_hook.py`
   running `prop_fakebake.py` stages: setup, shape, normal, bake, material_oxidized_silver (or surface), export_unity.
   Preview: `Tools/props/tripo/preview_pbr.py` (Blender EEVEE + studio HDRI, not Unity).
6. Unity URP export (AlbedoTransparency, MetallicSmoothness, Normal; 1024 default).

## Rules learned

- 2026-12-05 (nc) "Flatten" must answer at once inside the artifact: the panel's "Flatten prompt'u yaz" asks Claude from the
  page (sample capability, with the image) for the parts line, shows the v5 prompt + parts with a Copy button and saves it
  to history. Uses the viewer's own Claude usage, no Tripo credits, no local Claude. Only "Full proses" goes to the worker.

- 2026-12-05 (nc) NO LOCAL PANEL, NO "paneli isle". The panel is only the claude.ai artifact. "Sıraya ekle" uploads the full
  image (asset `image`) + preview (`thumb`), stores the job with `owner` = the user's id, and wakes Claude with
  comments.sendToClaude. Each job runs on the computer of the person who added it (their own Claude only takes jobs
  whose owner is them; Tripo credits are theirs). MenaProp.cmd opens Claude Code as the worker with `/loop 3m` as a
  fallback. read_asset saves the image into the session scratchpad (artifact-files/<slug>/<id>.<ext>), so the worker
  gets the full file without any shared folder. TESTED 5 Dec: the comment wake does NOT work for local Claude Code
  (artifact watch/wake is for cloud sessions only; canSendToClaude was not available, no thread was posted). Removed it:
  the worker polls with /loop; heartbeat in workers/<user id>.
- 2026-12-05 (nc) NO POLLING: "söylediğimizde yapsın, hep kontrol etmesine gerek yok". The worker processes the queue when
  MenaProp.cmd starts it and when the user types a short word ("işle") in its window. No /loop.

- 2026-12-05 TRIPO MCP BILLING (official MCP Guide, read from nc's PDF capture): MCP spends the Studio subscription credits from
  the same pool as the web app, same per-task cost. FREE TRIALS AND FREE RETRIES DO NOT APPLY THROUGH MCP; a retry is a new job
  at full price. Every step is its own job and charge (model + texture = 2 charges), so go step by step and check each result.
  MCP results do NOT appear in the Studio web asset library: download right away (links expire). Authorization lapses after
  30 days of no use (re-login: claude mcp login tripo). Not in MCP: segmentation by part name (granularity only), standard
  remesh (smart low-poly is available), Agentic Canvas workflows. Our account: individual Max plan.
- 2026-12-05 Tripo MAX plan (nc's screenshot of the plan page): 25,000 credits/month shared by Studio and MCP; 100 concurrent
  tasks (Basic 1, Pro 10) -> 4 candidate models can run in parallel through MCP; web-only perks that do NOT carry to MCP:
  unlimited free retries, batch of up to 30 models, unlimited AI image generation (Nano Banana, GPT Image, Midjourney: use it
  for the parts sheet), 8K textures unlimited; private models + commercial use; Team plan has NO MCP. Price shown: EUR 33/month
  billed yearly. Rough capacity: full run ~45 cr -> ~550 props/month; 4 candidates + 1 texture ~150 cr -> ~165 props/month.
  To test once Max is active (no credits): can MCP list/get models that were generated in the web app?
  Also: model storage Free 10 / paid unlimited (our current account looks Free: ~6 models made on 5 Dec); exports Free 15 per
  month and H2.5 only, Max unlimited + batch export (we download model_url directly, so the export quota does not hit us today).

- 2026-12-05 Painter now runs HIDDEN and is always closed: substance/run_hidden.py (called by run_job.ps1) starts it on
  its own Windows desktop inside a Job Object with KILL_ON_JOB_CLOSE. Tested: normal job (closed itself, 0 processes
  left), forced 15 s timeout (killed, hung_<time>.png saved, done.json says timeout), runner killed hard mid-job
  (Windows closed Painter + QtWebEngineProcess within 3 s). Screen capture during the run showed no Painter window.
  NOT verified: that PrintWindow captures the 3D viewport content (the timeout shot was taken while Painter was loading).
- 2026-12-05 Read-back checks after every Painter step (prop_fakebake._check -> checks.json, summary in done.json):
  base colour source, anchor, normal depth, height source, fake-normal file size, normal mesh map, bake status + 6 maps,
  material colours (compared in sRGB: Painter returns linear) and masks, Unity files (size, alpha in MetallicSmoothness),
  saved .spp. First run: 23/23 passed. Event callbacks are kept alive (Painter holds them weakly).

- 2026-12-05 A teammate runs Windows Enterprise LTSC: no winget. The installer now falls back to direct downloads: it reads
  the official installer URL + SHA-256 from Microsoft's winget-pkgs manifests on GitHub, downloads from the vendor, checks
  the hash, installs silently (inno / burn / msi / portable). Verified here in test mode only (plans for all 5 programs,
  one real download + hash check); NOT yet run on an LTSC machine.

- 2026-12-05 (nc) New users install with the AUTOMATIC INSTALLER: setup/MenaProp-Kur.cmd (winget installs, clone, Tripo MCP,
  setup, desktop shortcut). The panel offers it as MenaProp-Kur.zip. After editing the .cmd run
  `python panel/embed_installer.py` from Tools/props to re-embed it in panel/index.html, then republish the artifact.
  All user-facing instructions must be written so that the least technical person on the team can follow them.

- 2026-12-05 (nc) ACCESS MODEL, simplified: the key-file lock was more than needed ("o kadar manyak onlem lazim degildi").
  Access = having the claude.ai artifact link (nc shares it). GitHub repo stays PRIVATE and is NOT deleted or force-pushed;
  people who use it install it themselves. The plain packaged version stays on the Drive folder.
  The locked variant (key file + core.bin) is parked in D:/menaworks/MenaProp_locked, not pushed.
  The artifact link is treated like a key: never write it into the repo.

- 2026-12-05 (nc) SECURITY: MenaProp ships LOCKED. Repo D:/menaworks/MenaProp holds only the launcher + encrypted core.bin;
  the key file (%LOCALAPPDATA%/PropPipeline/menaprop.key) is never committed, printed or sent. After changing sources here:
  bump VERSION, `python menaprop.py pack <this folder>`, commit in the repo (the pre-commit guard must pass), ask nc before pushing.
  Never test the guard with a real commit: use `sh .githooks/pre-commit` on staged files.

- 2026-12-05 (nc) The panel has TWO versions from one page: local (MenaProp.cmd -> panel/local_server.py, 127.0.0.1) and the
  claude.ai artifact (phone). The worker reads both queues and mirrors jobs between them (CLAUDE_RUNBOOK.md).

- 2026-12-05 (nc) The pipeline uses the Substance Painter and Blender installed on the machine it runs on: no fixed
  versions or paths. nc: "bir kere baksa yeter, ilk acilista kucuk setup": install.ps1 detects ONCE and writes
  %LOCALAPPDATA%/PropPipeline/config.json; run_job.ps1 and tripo/blender.sh only read it (auto-setup if missing).

- 2026-12-05 (nc) Side requests during a run (e.g. "give me the prompt") are answered at once or by a parallel agent;
  the main run is never paused for them.

- 2026-12-05 (nc) DESIGN INTENT: 5k faces is the TOTAL for the prop (about 1000 per part). All relief comes from the
  normal map. That is why every part is requested FLATTENED in the exploded sheet: simple flat low-poly modules +
  fake normal from the base colour; nc bends/revolves the modules afterwards. A part that Tripo rebuilds as a ring
  or with real 3D relief is a miss, even if it looks more detailed (run 2).

- 2026-12-05 (nc) Smart Mesh face_limit = 5000 MAX. Run 2 used 20000 against this; do not repeat. If 5k loses
  detail, split the sheet into per-part images.
- 2026-12-05 (nc) Every run report shows the model (send the shots sheet). Close Painter after each run (`quit: true`).

- 2026-12-05 Normal strength: nc found the first normal exaggerated. Cause = Height To Normal filter defaults
  (Height_Depth__cm_ 16, Surface_Size__cm_ 300, switch_world_unit 1). The real knob is `Height_Depth__cm_`;
  `intensity` and the fill's Height opacity do almost nothing in that mode. Without the filter the normal is too soft.
  Script default now 4 (pending nc's pick between 2 and 4). Tune with stage `normal_variants` + `tripo/preview_normals.py`.
- 2026-12-05 run_job.ps1 must be started from the PowerShell tool (bash -> powershell hits the execution policy).

- 2026-12-05 Launch Painter with its own folder as working dir (run_job.ps1 does): from Tools/props/substance Painter
  finds the repo copy of prop_job_hook.py first and silently skips the installed startup hook.
- 2026-12-05 "No module named PySide2" in Painter = the megascan_link plugin, harmless; not our hook.
- 2026-12-05 project.create returns before texture sets exist: build layers after event.ProjectEditionEntered.
- 2026-12-05 Painter 11.0.2 baker common keys include LowAsHigh, OutputSize (logged each run).

- 2026-12-04 Export ONLY the normal first (nc did the compass from a single normal); the other maps are baked from it.
- 2026-12-04 Bakers = nc's compass settings: World space normal, ID, AO, Curvature (Generate from Normal Map), Position,
  Thickness. Off: Normal (it is the imported one), Height, Bent normals, Opacity.
- 2026-12-04 If a Painter I launched is open and holds no work, close it myself.
- 2026-12-04 Delight off on Tripo texture: the dark silver cavities are our fake AO.
- 2026-12-05 face_limit 20000 on the whole sheet fixes most of it (run2: wedge and band relief present).
- 2026-12-04 Smart Mesh on a whole parts sheet = too few faces per part (5000 default over 5 parts). Per-part images
  and face_limit up to 20000 next time. Flattened strips come back as rings; dome wedge was lost.
- 2026-12-04 Tripo MCP: one call = one model (no batch of 4); Basic plan = 1 concurrent task.

## Prompts

- 2026-12-05 (nc) Parts sheet material is ALWAYS oxidized silver (dark tarnish in recesses, matte, no specular), not clay.
  Current prompt = v5 in `prompts/flatten_sheet_prompt.md` (v4 without the unwrap block gave wrapped rings/domes: failed).

- 2026-12-05 (nc) The reference given to the flatten prompt is ALWAYS a coloured concept render of the whole object
  (slightly from above, with glass/candle/glow), like test_lantern1.png. The prompt (v3) tells the model to ignore
  its perspective, lighting, colour and non-solid elements.

- UNIVERSAL flatten sheet prompt for Higgsfield: `prompts/flatten_sheet_prompt.md` (2026-12-05, untested yet).

- Exploded modular sheet (lantern, liked by nc 2026-12-04): parts listed one by one with their view
  (finial front, dome wedge TOP view as one triangle, body module front, base band and foot FLATTENED strips, gem at the side);
  parts 1-3 clay + dark AO, flattened parts silver colour but no specular; no candle/flame/glass/labels.

## Runs

| Date | Asset | Steps | Result | Credits (ref.) |
|---|---|---|---|---|
| 2026-12-04 | lantern1 (`automation_test/lantern1_tripo/`) | Smart Mesh P1 whole sheet, texture 2K | 4730 tris, little detail; band relief OK in texture | ~45 |
| 2026-12-04 | lantern1 Substance | first unattended fake-bake run | hook failed at start; diagnostics added | 0 |
| 2026-12-05 | lantern1 Substance (`lantern1_tripo/substance/`) | setup, shape, normal, bake, surface, export_unity | whole chain OK in ~40 s; normal shows band relief; shots taken in bake mode, framing off | 0 |

| 2026-12-05 | lantern1 normal tuning (`lantern1_tripo/substance_normal_tune/`, earlier rounds in `attempts/`) | 4 rounds of `normal_variants` | r1: filter on/off = too strong / too soft; r2: `intensity` no effect (wrong knob); r3: opacity no effect; r4: Height_Depth 8/4/2/1/0.5 works | 0 |
| 2026-12-05 | lantern1 Substance rerun (`lantern1_tripo/substance/`, first run in `attempts/`) | full chain, Height_Depth 4, levels neutral | OK in ~35 s; normal no longer exaggerated (preview `lantern1_normal_depth4_preview.jpg`); nc to confirm 4 vs 2 | 0 |
| 2026-12-05 | lantern1_run2 (`automation_test/lantern1_run2_tripo/`), image test_v1_exploded_lantern1.png | Smart Mesh P1 face_limit 20000, texture 2K, full Substance chain (depth 4) | 18030 tris; dome wedge, band flowers + gems, columns all in geometry; chain OK ~35 s; normal adds shell/flower detail but lumpy on smooth parts | ~45 |
| 2026-12-05 | lantern1 oxidized silver (`lantern1_tripo/substance/`) | full chain with stage `material_oxidized_silver` (Silver_Base + Dirt Cavities + Oxydation + Edges Strong smart masks), Unity files now asset-named | chain OK ~30 s; masks follow the baked maps; first look too dark / oxide too heavy, values untuned (`lantern1_oxidized_silver_preview.jpg`) | 0 |
| 2026-12-05 | lantern1_run3 (`automation_test/lantern1_run3_tripo/`), image test_v4_exploded_lantern1.png (flat clay sheet) | Smart Mesh P1 face_limit 5000, texture 2K, full chain with oxidized silver | 4700 tris, FLAT modules (depth = 1/5 of width): frame panel, band strip, dome sector, finial, gems. Band relief comes from the normal. Dome filigree scrolls LOST (solid fan with ribs, not in the texture either). Chain OK | ~45 |
| 2026-12-05 | Higgsfield sheet with prompt v4 (silver, no unwrap line) | nc generated 4 images | wrapped pieces again (rings, domes, cylinder cages): prompt failed, replaced by v5 | 0 |

## Later (noted, not scheduled)

- 2026-12-05 (nc, optional, future): Substance Designer offline tools (sbsrender) to render maps from an SBSAR without
  opening Painter, if the oxidized silver is kept as an SBSAR. Seen in the teammate's 3d-skills-mcp repo (designer-offline).

- 2026-12-05 (nc): the Tripo MCP may become our own custom one later. We also want an option to generate models AND
  images LOCALLY (no cloud). Keep the Tripo steps behind one place in the runbook so the backend can be swapped.
- 2026-12-05 (nc): look at https://github.com/metinxsezdin/3d-skills-mcp (teammate's repo) for anything useful;
  a separate agent reviews it, findings go here.
  5 Dec, reviewed read-only by a background agent (clone with nc's sign-in; nothing installed or run). Findings, as read from the files:
  - It is a set of three MCP adapters (Python, forks of the public dcc-mcp adapters, alpha): Substance 3D PAINTER, Substance 3D DESIGNER, SpeedTree.
    No Tripo, no local model/image generation, no Blender/Maya/Unity, no retopology or UV code.
  - Painter MCP covers our Painter step except the normal-from-base-colour trick: project, bake_mesh_maps (waits on Painter's bake event),
    fill/paint layers, smart material, masks incl. smart masks, generators, export preset + export, camera, and a tool that runs a Python file
    inside Painter (that one could carry our fake-bake code). No filter / levels / anchor tools.
  - Worth copying without installing anything: packages/painter/docs/live-painter-findings.md (API pitfalls: setting active_channels resets
    a layer's sources; event callbacks are weak references; get_active_stack can raise on a hidden desktop), read-back-after-every-change,
    export verification (files exist, PNG size matches), and tools/hidden_painter.py (Painter on a hidden desktop + viewport screenshots:
    fixes our open "shots" problem and keeps windows off the screen).
  - Designer offline tools can render an SBSAR to maps with no Painter (needs the Substance command-line tools).
  - Risks / unknowns: the real server is the external package dcc-mcp-core (bind address, auth, telemetry not visible in this repo);
    execute_materialized_script is not a sandbox; its installer writes a loader into Painter's python/startup (same folder as our hook, so
    every Painter start would also start the MCP server); findings were made on Painter 12.2 / Windows 11, we run 11.0.2 / Windows 10.
  - Suggested order: 1) adopt the findings + patterns in our hook, 2) try hidden_painter.py around our unattended run,
    3) trial the Painter MCP on a throwaway profile only after reading dcc-mcp-core and with nc's OK.
  Local clone for reference: scratchpad review_3d_skills/repo (temporary).

- 2026-12-05 (nc, "ileriye not, simdilik ignore"): export textures at 4K from Substance and downscale afterwards;
  later the downscale should be one click in the panel artifact.
| 2026-12-05 | panel dry run (`trial_lantern`, prompt job) | fresh clone of the GitHub repo, local panel, image dropped + job queued through the panel API, worker steps done by following CLAUDE_RUNBOOK.md literally | worked: job queued -> working -> done, prompt shown in the panel with a copy button. Not tested: a full run queued from the panel, a fresh Claude Code session as the worker, the artifact queue | 0 |

## Open problems

- Run 3: openwork (dome filigree) is lost at 5k; Tripo fills the sector and its texture drops the scrolls. Needs alpha
  cutout from the sheet, or the sector as its own model/texture.
- Clay sheets give a very light, low-contrast base colour, so the fake height is weak; silver sheet with dark recesses should be better.

- Oxidized silver first pass: oxide covers too much and the Blender preview is dark; tune mask levels and colours with nc.

- Exploded sheets v1/v2 draw the band and foot as rings in perspective (top ellipse visible), so Tripo rebuilds rings.
  The image prompt must force straight flat plaques, seen exactly front-on.
- Idea to test: flat parts need no Tripo 3D at all (cut the silhouette from the image, planar UV = the image itself,
  no UV seams, no credits). Ask nc before building.

- Fake normal is lumpy on smooth surfaces (foot ring, columns): baked shading in the base colour turns into height. Try a high-pass on the height or a mask.
- preview_normals.py: view comes out rotated 90 deg when the sheet faces X.

- UV seam visible on the band in the fake normal (height levels differ across Tripo's UV islands); worse with more blur.

- Shots: switch back to painting mode before grabbing; ortho framing uses bbox radius in cm (wrong scale) - fix.
- Painter 11.0.2 here; nc's screenshots show 12.2 with a "DCC MCP" menu (other PC?).
- Shot script labels: "front" is really side.
- Tripo MCP has no template image generation (Asset Extraction).
- Later: Tripo Canvas "Modular Asset Generation" template.
