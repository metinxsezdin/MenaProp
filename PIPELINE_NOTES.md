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

- 2026-12-05 (Metin) APP 0.14.0 FOUR VIEWS FIRST (Tripo). New object > Settings > "Four views first", and the chat's
  regenerate action with "multiview": true. tripo_agent.multiview_prompt: upload the concept ->
  tripo_generate_multiview_images (front / left / back / right, 1024 px, about 25 s) -> each view is downloaded to
  <run>/multiview/<view>.jpeg and uploaded again (a generated image cannot be used for modelling directly) ->
  tripo_multiview_to_model (HD v3.5, textured) -> the usual flow. Two paid steps; views already on disk are not
  generated again. Why: one front image leaves the depth to a guess (scales test: Hunyuan squashed the pans; Tripo's
  side views of the same image show round pans and a thin post). The views appear in the Images tab. The views step
  was run once by hand (scales1); the full app flow with the model step has NOT been run yet.
- 2026-12-05 (Metin) APP 0.13.0 LIBRARY TOOLS. Search box + filter chips (Approval, Unpublished, Changed, Error,
  Today; a chip shows only when it has matches). "Changed" = drift: job.finished is later than the last Prism publish
  (job.prism.history[-1].t), shown as "v0001 ↑" and a warning in the new right-panel "Prism" tab. Version history:
  prism_tree.py returns every version with comment / author / date (history, newest first, max 30 per product).
  Unity status: the app reads <Unity project>/ProjectSettings/PrismUnity/imports/*.json (settings unity_project, set
  from the Prism tab) and shows "Unity has vNNNN"; the row badge appears only when Unity is behind Prism. Grid / list
  toggle, Pinned and Recent sections (localStorage), Ctrl+click picks several objects (bar: Ask all = master chat
  with the names prefilled, Send to Prism = one publish per object after one confirm), dropping an image on a folder
  starts a new object with that Prism asset path.
- 2026-12-05 (Metin) APP 0.12.0 PRISM LIBRARY. The left panel is the Prism project: prism/prism_tree.py (Prism's own
  Python, headless, read-only) returns the asset folders, assets, products, versions and previews; the server caches
  it (prism_tree.json, refreshed in the background every 5 min, after a publish, and with the refresh button; about
  10-20 s on the network drive). Assets are shown in their folders; an asset that has an object of this app shows the
  object (status, chat), others open an asset page (products, versions, "New object for this asset"). An object's
  asset is job.prism_asset (the "Prism asset" field of New object, default Props/<name>) or the path it was last
  published to; objects not in Prism yet appear on their path with a dashed "new" badge. The project is picked in
  the panel (Prism's recent projects) and is the same one publishing uses. Prism is found in
  Program Files\Prism Pipeline\v* first (2.1.4.3), then the old Prism2 folder.
- 2026-12-05 (Metin) APP 0.11.1 HIGGSFIELD (read-only, direct). app/higgsfield_mcp.py talks to Higgsfield's MCP server
  itself (https://mcp.higgsfield.ai/mcp, streamable HTTP JSON-RPC). Sign-in: OAuth 2.1 + PKCE; the app registers once
  as a public client (dynamic registration, hf_client.json), "Connect Higgsfield" opens Higgsfield's consent page in
  the user's browser, the redirect comes back to http://127.0.0.1:<port>/hf/callback. Tokens are DPAPI-encrypted in
  hf_auth.bin, never in the repo / jobs / logs. Only five read tools can be called (READ): list_workspaces,
  list_projects, list_folders, list_project_assets, show_generation_by_ids. New object > "Pick from Higgsfield":
  projects, folders (breadcrumb), generated images; the app serves thumbnails (/hf/<job id>, hf_cache) and downloads
  the picked image server-side (https, *.cloudfront.net). Pages are cached on disk (15 min; projects 30 min) and
  subfolders are read ahead. Disconnect deletes the tokens and the cache. The earlier Claude-Code-based reader
  (9-16 s per page) was removed on the user's request: connecting is the only way. In the chats Higgsfield is
  readable through the claude.ai connector, and every generating / uploading / publishing / deleting Higgsfield tool
  is in chat.PAID_TOOLS (blocked).
- 2026-12-05 (Metin) APP 0.8.0 CLAUDE CODE FEATURES IN THE CHATS (no terminal, the user's choice): per chat model
  (--model: sonnet/opus/haiku/fable or a full id), effort (--effort), plan mode (--permission-mode plan), a Stop button
  (kills the turn's process), the tool calls of each turn listed under the reply, and slash commands. /clear /model
  /effort /plan /cost /help are answered by the app (server.slash_local); every other /command (skills, /compact,
  /context, custom commands) goes to Claude Code as the raw prompt, without the app state and JSON schema. The slash
  menu is filled from Claude Code's init event (cached in claude_info.json). Not there: Claude Code's interactive-only
  parts (permission prompts, /config dialogs, @file picker, live text streaming).
- 2026-12-05 (Metin) APP 0.7.0 MASTER CHAT + FULL TOOLS. "Tüm objeler" is a master Claude conversation (master.json in
  %LOCALAPPDATA%\PropPipeline\app, run in the runs folder): its state lists every object with the tail of its chat, and
  its structured output has "delegations" [{object, message}] -> the message is posted in that object's chat as a user
  message (via='master'), the object's agent answers and may act, the answer is shown under the master's reply.
  Paid actions and Prism publishing still become confirmation cards in the object's chat; the master cannot approve.
  All chats now run Claude Code with every tool (--permission-mode bypassPermissions: commands, file edits, web, MCP,
  skills, subagents) because the app cannot show permission prompts; chat.PAID_TOOLS (Tripo's generating MCP tools)
  are --disallowedTools and chat.FULL_TOOLS_RULES forbids spending credits by another route. This is a prompt rule plus
  a tool block, not a sandbox.
- 2026-12-05 (Metin) HUNYUAN Hy3D 3.6 as a second model source (app/hunyuan3d.py, stdlib): Tencent Cloud Token Hub,
  POST https://tokenhub-intl.tencentcloudmaas.com/v1/api/3d/submit {model hy-3d-3.6, image_base64, face_count
  1000..2000000, enable_pbr, tex_res 2k/4k/8k, tex_fmt} -> /v1/api/3d/query {id} until status completed -> data[].url
  (glb) -> the same run_prop flow. Auth: Bearer API key, only in %LOCALAPPDATA%\PropPipeline\app\hunyuan.json (or
  HUNYUAN_API_KEY), never in the repo or job records. The task id is saved before waiting, so a restart polls instead
  of paying twice. New-object form shows "Model üretici" only when a key is present. Chat: regenerate = a new Hunyuan
  task; retexture is Tripo-only. The older API (hunyuan.intl.tencentcloudapi.com, SubmitHunyuanTo3DProJob, TC3 signing)
  only has models 3.0 / 3.1. NOT yet run with a real key.
- 2026-12-05 (Metin) PRISM PIPELINE: a finished prop is published to a Prism project as a new product version
  (prism/publish_prism.py, run with Prism's own Python, headless: PrismCore.create(prismArgs=["noUI"]) + changeProject).
  Layout from the project's own templates: <asset>/Export/<product>/vNNNN/<asset>_<product>_vNNNN.fbx + the three Unity
  maps, versioninfo.json with preferredFile = the FBX, master updated, entity preview set when the asset is new.
  Unity side: com.prism.unity 0.3.0 (prism_unity_plugin, branch prism-2.1.4.3) copies the version's textures to
  Assets/Prism/<asset>/<product>/Textures/ and binds them to URP Lit by name, so the FBX is plain (maps not embedded).
  Team Prism is 2.1.4.3, installed in C:\Program Files\Prism Pipeline\v2.1.4 (found automatically).
  Defaults: asset Props/<name>, product <name>_model; the project is chosen in the app (Prism's recent projects) and
  remembered. Every publish is a new version, nothing is overwritten. In the app: result card / menu "Prism'e gönder", or
  the chat action publish_prism (always a confirmation card: it writes to the team's shared project). A failed publish
  never marks the object failed. Checked end to end: compass1 v0001 -> Nameless_Gate -> prism_import in Unity (URP Lit
  with base, normal and metallic/smoothness maps).
- 2026-12-05 (Metin) APP 0.5.0 RIGHT PANEL TABS: 3D (view mode select, light/dark background, fit by both fields of
  view), Görseller (renders, low-poly sheet, concept, maps), Materyal (sliders + colour pickers for the 15 Designer
  values, grouped; Uygula = POST /api/jobs/<id>/material -> the same free set_material path as the chat; a draft is
  never rebuilt under the user's fingers), Kayıt (warnings + full log). /api/state carries material_params defaults.
- 2026-12-05 (Metin) CHAT-CENTRED APP UI: left the object list, middle the object's conversation (concept image, progress,
  result cards, confirmation cards, Prism cards all inside it), right an embedded 3D view + Unity maps + log. Every
  finished run adds a 'result' chat message; failures always add a note.
- 2026-12-05 (Metin) PER-OBJECT CLAUDE CHAT in the app (app/chat.py): every job has its own Claude Code conversation
  (claude -p --resume, run in the job's folder, Read(./**) only, structured output {reply, actions}). Actions:
  set_material (free, ~17 s: run_prop --material-only re-renders the Designer material with per-job values),
  rerun (free, full: faceLimit / sizeLog2), regenerate / retexture (PAID: shown as a confirmation card, run only after
  "Onayla"; every confirmed repeat gets a new idempotency key: -hdtex-NN / -retex-NN). The Designer graph now exposes
  15 parameters (colours via white uniform -> levels output-high, since colour inputs cannot be exposed through the
  MCP). Tested on compass1: Claude read the render, lowered oxide (free run done), proposed a paid retexture for the
  dial colour as a card (not approved). Gap it pointed out: no free parameter tints non-metal parts (dial colour comes
  only from the Tripo texture).

- 2026-12-05 (Metin) STANDALONE APP: dist\MenaProp\MenaProp.exe (app\build_exe.ps1, PyInstaller one-folder, ~25 MB)
  with its own window (pywebview on WebView2) and a 3D view (three.js 0.170.0 vendored in app\vendor, MIT; loads
  <name>_preview.glb that run_prop now writes: low + Unity maps, glTF metal/rough G=rough B=metal). Modes: material,
  base colour, normal, clay, wireframe, auto-rotate. The exe also runs the pipeline (MenaProp.exe --run-prop /
  --run-hidden), so a machine needs no Python; Painter, Blender, Designer, ImageMagick, Claude Code still must be
  installed. Pitfall: the exe is a windowed program, so PowerShell's '&' does not wait for it -> run_job.ps1 uses
  Start-Process -Wait (first try ran Painter in the background while the job went on). Tested end to end on compass1
  through the exe (Blender, Painter 15/15, Designer material, GLB). dist\ is not in git: build it per machine.

- 2026-12-05 (Metin) MATERIAL IN SUBSTANCE DESIGNER, from masks, replaces material_oxidized_silver (which painted over
  the Tripo colour and made everything metal). Painter only bakes now: stages setup, bake_high, export_meshmaps (AO,
  Curvature, Thickness, Position, WorldNormal, NormalGL at 2x the Unity size). designer/prop_material.sbs(.sbsar) was
  built through the Designer MCP (3d-skills-mcp, Designer hidden) by designer/build_prop_material.py: inputs basecolor /
  ao / curvature (sbsar identifiers input / input_1 / input_2, Designer names them by creation order), masks nonmetal
  (bright base colour), metal, cavity (dark AO max concave curvature), edges (convex curvature); outputs basecolor,
  roughness, metallic. run_prop renders it per prop with sbsrender (no Designer window, ~4 s) and packs the Unity maps.
  No Designer on a machine -> falls back to the Painter material with a warning. compass1: pearl dial stays non-metal,
  silver body, oxide only in recesses, polished raised edges. Values are first guesses (nonmetal 0.70-0.82 luminance,
  oxide 0.11/0.095/0.08, rough 0.30/0.22/0.68/0.14): tune in build_prop_material.py and rebuild.

- 2026-12-05 (Metin) LOW FROM HIGH, replaces HD + Smart Mesh P2. Why (measured on compass1 by casting the baker's rays
  in Blender): the aligned P2 low missed the HD on 4% of its surface, rays travelled 20x further than for a low decimated
  from the same HD (p95 2.0% vs 0.09% of the size), 4.5% of the low faced the other way (vs 0.5%): two generations are
  two different shapes, and the P2 texture did not line up with the HD relief either. Shrinkwrapping P2 onto the HD cut
  misses to 0.3% but folded faces (7.8% facing the other way): no fix.
  Now: Tripo makes ONE textured HD (texture true, delight true: AO comes from the bake now); prepare_pair.py FROM_HIGH
  decimates it to the face budget (triangles), smooth by angle 60, Smart UV Project 66, Cycles bakes the HD's base colour
  onto the low (2048 or 4096), then Painter bake_high. compass1 HD -> 4900 tris, gap p95 0.13%, compass rose, N/E/S/W and
  the frame engraving clean in the render, no jagged dial edge, no streaks (the streaks were bad bake, not material).
  Colour bake checked on a synthetic textured high (checker transfers) and on REAL data: compass1's HD textured by
  tripo_texture_model (delight true; app "Devam et" textures an old untextured HD instead of making a new one): flat
  renders of the HD with its texture and of the 4900-tri low with the baked colour look the same (pearl dial, rose,
  letters, pearl inserts). What still hides the colour in the final: material_oxidized_silver paints over it and sets
  metallic 1 everywhere (the pearl dial reads as metal). Material rules = nc's call.
  Weak spot: Smart UV Project on the decimated engraving makes many tiny UV islands (texel waste, seams); improve later.

- 2026-12-05 FIRST REAL RUN through the app (compass1, concept image of the whole compass): Tripo part done by headless
  Claude in ~2 min (HD v3.5 high 992k tris, P2 low 5147 faces / 8848 tris, texture 2K), Painter chain 21/21.
  Learned: (1) Tripo's file host returns 403 to Python urllib -> run_prop downloads with curl. (2) P2 made the flat compass
  twice as deep as HD (0.25 vs 0.11) -> uniform bbox fit left the front faces outside the ray distance (jagged dial edge,
  broken normal patches). prepare_pair now also tries a per-axis bbox fit and keeps the better one: mean gap 2.9% -> 1.3%,
  p95 3.8% -> 1.8%, normal map clean on the frame. (3) "Devam et" with stored model ids only re-reads the links (free).
  Open: material_oxidized_silver paints over the whole Tripo base colour (dial rose + mother-of-pearl lost) and draws
  vertical streaks on the flat dial; a few dark triangles remain on the dial's inner rim.

- 2026-12-05 (Metin) THE APP replaces the artifact panel + "işle" worker: MenaProp.cmd -> app/server.py (127.0.0.1, stdlib
  only, Edge --app window, per-launch token + Host check). Claude Code is embedded headless (`claude -p`, stream-json,
  --json-schema, --permission-mode dontAsk, allow-list = the Tripo tools + curl + sleep, own empty cwd so no CLAUDE.md)
  ONLY for the Tripo MCP calls; everything else is run_prop.py. Tested: "Kendi modellerim" job on the synthetic pair
  through the app API and window (done, results shown). NOT yet tested: a real Tripo job from the app (costs credits).

- 2026-12-05 (Metin) NEW FLOW, replaces the flattened parts sheet + fake normal: Tripo makes the same concept image twice,
  HD v3.5 (high, no texture) and Smart Mesh P2 (low, <=5000 faces, textured by tripo_texture_model), and Painter bakes the
  high onto the low (stage `bake_high`). Everything after Tripo is `run_prop.py` (one command). The two generations do not
  overlap by themselves: tripo/prepare_pair.py moves the low onto the high (bbox fit + rigid ICP) and measures what is left;
  the bake ray distance is set from that (p95 x 1.3, 1-10% of the bbox). Tested only on a synthetic pair
  (tests/make_test_pair.py, 30% offset -> 1.6% after alignment, 21/21 Painter checks, detail visible in the render).
  NOT yet tested on real Tripo models; HD v3.5 credit cost not known yet.
- 2026-12-05 Painter 12.2 in a legacy colour-managed project refuses EVERY uniform fill colour from Python
  (None / GenericColorSpace -> "non legacy color space", LegacyColorSpace -> "only GenericColorSpace allowed").
  prop_fakebake._set_color falls back to a 4x4 solid-colour PNG as the fill bitmap. 11.0.2 took the plain Color.
- 2026-12-05 prop_job_hook.py now takes the stage list / async stages / job mapping from prop_fakebake (STAGES,
  ASYNC_STAGES, job_from_dict), so a new stage only needs the repo; the installed hook copy rarely has to change.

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
