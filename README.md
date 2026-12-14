# MenaProp

**Concept image in, game-ready prop out.** MenaProp is a Windows desktop app that runs a whole 3D prop pipeline
(Tripo, Blender, Substance Painter, Substance Designer, Unity, Prism) from one window, with a Claude conversation
for every object. Every tool runs headless in the background; the user looks at renders and says what to change.

Current version: 0.42.2 · Python (standard library server) + HTML/JS front end · 477 tests

![MenaProp main window: the object's conversation with its concept image, Claude's answer to a render review, the 3D viewer and the renders](docs/screenshots/main-window.jpg)

*One object: the concept image, a review of the render in the object's chat (the free material change runs at once, the paid
retexture waits for approval), the 3D viewer and the renders.*

| | |
| --- | --- |
| ![Full 3D viewer with material sliders and the Unity URP texture maps](docs/screenshots/3d-viewer.jpg) | ![First-run setup screen: pipeline stages and the tool shelf](docs/screenshots/setup-patch-bay.jpg) |
| Full viewer: Lit / Clay / Wire / UV / Normals, material sliders tried live, the 1K map set | First run: each pipeline stage and the tool it needs; missing tools are found, located or installed from here |

## What one object goes through

| Step | Tool | What happens |
| --- | --- | --- |
| 1. Concept | drop an image, or pick one from Higgsfield | optional clean-up: background removal, a clean prop image before modelling |
| 2. HD model | Tripo (HD v3.5) or Hunyuan 3D | one textured high-poly model; the only step that spends credits |
| 3. Low-poly | Blender (headless) | decimated to a face budget (500–50 000, 5 000 by default), smoothed, UVs, HD colour baked on |
| 4. Bakes | Substance Painter (hidden) | normal, AO, curvature, thickness, position, world normal; Painter is always closed afterwards |
| 5. Material | Substance Designer (`sbsrender`) | a mask-based procedural material: base colour kept, metal parts silver, oxide in recesses, polished edges, grunge |
| 6. Engine maps | Unity URP | AlbedoTransparency, MetallicSmoothness, Normal, plus an FBX of the low |
| 7. Publish | Prism Pipeline | a new product version in the team's Prism project |
| 8. Import | Unity + Prism package | the Unity project picks up that version |

Free steps run at once. Paid steps (model generation) and publishing wait for the user to approve a card.

## Highlights

- **A Claude chat per object.** Ask in plain words ("less oxide", "make it 3000 faces", "the depth is wrong"). Claude
  looks at the renders and the app runs what it proposes. A master chat sees every object and can pass messages
  between them.
- **MCP server.** `MenaProp-MCP.exe` exposes 33 tools (look, make, change, send to Prism or Unity, rig, delete), so
  Claude Code, Claude Desktop or Cursor can drive the whole pipeline. See [MCP server](docs/MANUAL.md#menaprop-as-an-mcp-server-claude-code-and-others).
- **Low-poly candidates.** Several low-polys at different face counts, shown as clay + wireframe renders; pick one
  before spending more work. Optional ZBrush ZRemesher quads.
- **Version history and parts.** Every change by an object's Claude is a version; parts can be split and edited
  separately.
- **Rigging.** Props with moving parts (lids, doors, wheels, levers) get bones and clips; characters get a rig, fur
  cards and animation clips. Agent skills for quadruped locomotion and fur grooming live in `.claude/skills/`.
- **Prism library.** Browses the team's Prism project, opens existing assets, publishes new versions, and shows what
  Unity has imported.
- **Companion mode.** The app can be used from a phone or tablet through a Cloudflare Tunnel protected by Cloudflare
  Access; the app itself listens on 127.0.0.1 only.
- **Installer and self-update.** `MenaProp-Setup-<version>.exe` installs per user without admin rights; the app finds,
  checks (SHA-256) and installs new versions by itself, and a first-run "patch bay" screen finds or installs every
  tool it needs.
- **Secrets stay local.** Tokens and keys are encrypted for the Windows user with DPAPI and never written into
  settings, job records, logs or the page.

## Requirements

Windows 10/11, Blender, Substance 3D Painter, Substance 3D Designer (with `sbsrender`), ImageMagick, and Claude Code
signed in with a claude.ai plan. Optional: Prism 2.1.4.3, Unity with the Prism package, ZBrush 2024+, Higgsfield.
The first-run screen finds or installs what it can.

## Running it

- **Users:** run `MenaProp-Setup-<version>.exe`.
- **From source:** `python -I app\server.py` (opens in an Edge app window) or `python app\main.py` (pywebview).
- **Build the installer:** `powershell -ExecutionPolicy Bypass -File setup\build_setup.ps1`.
- **Tests:** `python -m pytest tests`.

## Repository layout

| Folder | Contents |
| --- | --- |
| `app/` | local server, front end, chats, Tripo / Hunyuan / Higgsfield agents, MCP server, companion tunnel |
| `run_prop.py` | the Blender → Painter → Designer → Unity part of the pipeline |
| `designer/`, `substance/` | Substance Designer material and Painter smart materials |
| `prism/` | Prism publishing and library reading (runs in Prism's own Python) |
| `rigging/`, `zbrush/`, `tripo/` | rigging, ZBrush bridge, Tripo helpers |
| `setup/`, `android/` | installer build, Android companion app |
| `.claude/skills/` | agent skills: quadruped walk, fur groom, fur guide sheet, prop rigging |
| `tests/` | pytest suite |

## Documentation

The full manual (every screen, setting and pipeline rule) is in [docs/MANUAL.md](docs/MANUAL.md).
`PIPELINE_NOTES.md` records what the pipeline does now and the rules learned along the way.

## Credits

The first PropPipeline prototype (concept image → Tripo → Substance → Unity), the first installer and the early
panel came from [velocinaci](https://github.com/velocinaci) and [naciakpinar8-droid](https://github.com/naciakpinar8-droid).
The MenaProp app and its pipeline after that: Metin Sezdin ([menaworks.](https://menaworks.xyz)).
