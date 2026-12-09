# Build MenaProp-Setup-<version>.exe (2026-12-05).   powershell -ExecutionPolicy Bypass -File setup\build_setup.ps1
# 1. builds the app (app\build_exe.ps1) into a build folder of its own, so a running dist\MenaProp is not disturbed
# 2. stages the program folder exactly as it is installed: MenaProp.exe, _internal\, run_prop.py, VERSION, tripo\,
#    substance\, designer\, prism\   (the exe finds the pipeline files next to itself)
# 3. zips it (payload.zip) and builds one self-contained Setup exe around it (setup\setup_main.py + setup.html)
# Output: dist\MenaProp-Setup-<version>.exe and its SHA256. Nothing is uploaded. The exe is not code-signed, so
# Windows SmartScreen shows "unknown publisher" on other computers until it is signed.
param([switch]$KeepApp,        # reuse the app built last time (only the Setup shell changed)
      [string]$PublishTo,     # a folder (e.g. the team's shared drive): the Setup exe and latest.json are copied there
      [string]$Notes = '')    # one line for latest.json, shown in the app next to "vX is out"
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$ver = (Get-Content (Join-Path $root 'VERSION') -Raw).Trim()
$work = Join-Path $env:LOCALAPPDATA 'PropPipeline\build\setup'
$appDist = Join-Path $work 'app'
$stage = Join-Path $work 'stage'
$py = Join-Path $env:LOCALAPPDATA 'PropPipeline\buildenv\Scripts\python.exe'
New-Item -ItemType Directory -Force $work | Out-Null

if (-not (Test-Path $py)) { throw "Build tools not found: $py" }
# preflight (setup\preflight.py): JavaScript syntax, whatsnew.json, VERSION, no BOM, the unit tests. Stops here on failure.
& $py (Join-Path $PSScriptRoot 'preflight.py')
if ($LASTEXITCODE -ne 0) { throw 'Preflight failed: nothing was built (see above)' }
# smoke (setup\smoke.py): the page in headless Edge on a scratch data folder; it must load without a script error and
# the settings menu, its dialog and What's new must open. Needs Edge and Node.js (puppeteer-core is fetched once by npm).
& $py (Join-Path $PSScriptRoot 'smoke.py')
if ($LASTEXITCODE -ne 0) { throw 'Smoke test failed: nothing was built (see above)' }
if (-not $KeepApp -or -not (Test-Path (Join-Path $appDist 'MenaProp\MenaProp.exe'))) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'app\build_exe.ps1') -DistPath $appDist
    if ($LASTEXITCODE -ne 0) { throw "build_exe.ps1 failed ($LASTEXITCODE)" }
}
# the page files in the built app must be the source's (an old app reused with -KeepApp is refused) and must parse
& $py (Join-Path $PSScriptRoot 'preflight.py') --packed (Join-Path $appDist 'MenaProp')
if ($LASTEXITCODE -ne 0) { throw 'The built app does not match the source: nothing was packed (build without -KeepApp)' }

if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Force $stage | Out-Null
Copy-Item (Join-Path $appDist 'MenaProp\*') $stage -Recurse
Copy-Item (Join-Path $root 'run_prop.py'), (Join-Path $root 'VERSION') $stage
foreach ($d in 'tripo', 'substance', 'designer', 'prism', 'rigging', 'zbrush') {
    New-Item -ItemType Directory -Force (Join-Path $stage $d) | Out-Null
    Get-ChildItem (Join-Path $root $d) -File | Where-Object { $_.Extension -in '.py', '.sbsar', '.md' -or $_.Name -eq 'painter_shelf.json' } |
        Copy-Item -Destination (Join-Path $stage $d)
}
# a character (app/character.py) runs the quadruped-walk skill's scripts: the scripts, the measured clips (assets\*.json),
# the Unity run-time scripts (assets\unity) and the notes the rig step reads; not the fox's reference videos and blends
$sk = Join-Path $root '.claude\skills\quadruped-walk'; $skd = Join-Path $stage '.claude\skills\quadruped-walk'
New-Item -ItemType Directory -Force (Join-Path $skd 'scripts'), (Join-Path $skd 'assets'), (Join-Path $skd 'references') | Out-Null
Copy-Item (Join-Path $sk 'SKILL.md') $skd
Get-ChildItem (Join-Path $sk 'scripts') -File -Filter *.py | Copy-Item -Destination (Join-Path $skd 'scripts')
Get-ChildItem (Join-Path $sk 'assets') -File -Filter *.json | Copy-Item -Destination (Join-Path $skd 'assets')
Copy-Item (Join-Path $sk 'assets\unity') (Join-Path $skd 'assets') -Recurse -Force
Get-ChildItem (Join-Path $sk 'references') -File -Filter *.md | Copy-Item -Destination (Join-Path $skd 'references')
# the fur step (fur-card-groom, scripts\quadruped): fur_sheet, shrink, groom, lods, body_color, and the FurCards shader
$fk = Join-Path $root '.claude\skills\fur-card-groom'; $fkd = Join-Path $stage '.claude\skills\fur-card-groom'
New-Item -ItemType Directory -Force (Join-Path $fkd 'scripts\quadruped'), (Join-Path $fkd 'unity') | Out-Null
Copy-Item (Join-Path $fk 'SKILL.md') $fkd
Get-ChildItem (Join-Path $fk 'scripts\quadruped') -File -Filter *.py | Copy-Item -Destination (Join-Path $fkd 'scripts\quadruped')
Copy-Item (Join-Path $fk 'unity\FurCards.shader') (Join-Path $fkd 'unity')
# the Android companion app (android/build_apk.py), served to phones at /MenaProp-Companion.apk
$apk = Join-Path $root 'dist\MenaProp-Companion.apk'
if (Test-Path $apk) {
    New-Item -ItemType Directory -Force (Join-Path $stage 'android') | Out-Null
    Copy-Item $apk (Join-Path $stage 'android')
    $apkInfo = Join-Path $root 'dist\MenaProp-Companion.json'
    if (Test-Path $apkInfo) { Copy-Item $apkInfo (Join-Path $stage 'android') }
}
# the prompts the app sends (clean prop image, ...)
New-Item -ItemType Directory -Force (Join-Path $stage 'prompts') | Out-Null
Get-ChildItem (Join-Path $root 'prompts') -File | Where-Object { $_.Extension -in '.txt', '.md' } |
    Copy-Item -Destination (Join-Path $stage 'prompts')
# nc's smart material, when someone put the .spsm in the package (the shared drive copy is found at run time)
$spsm = Join-Path $root 'substance\smart_materials'
if (Get-ChildItem $spsm -Filter *.spsm -ErrorAction SilentlyContinue) {
    New-Item -ItemType Directory -Force (Join-Path $stage 'substance\smart_materials') | Out-Null
    Copy-Item (Join-Path $spsm '*.spsm') (Join-Path $stage 'substance\smart_materials')
}
foreach ($need in 'MenaProp.exe', 'MenaProp-MCP.exe', '_internal', 'run_prop.py', 'designer\prop_material.sbsar', 
                  'substance\prop_job_hook.py', 'substance\run_hidden.py', 'prism\publish_prism.py', 'tripo\prepare_pair.py', 'rigging\SKILL.md', 'rigging\rig_build.py', 'rigging\CHARACTER.md', 'rigging\FUR.md', '.claude\skills\fur-card-groom\scripts\quadruped\groom.py',
                  '.claude\skills\quadruped-walk\scripts\build_rig.py', '.claude\skills\quadruped-walk\assets\unity\QuadrupedRig.cs',
                  'zbrush\zb_remesh.py', 'zbrush\zb_edit.py', 'zbrush\hd_to_obj.py') {
    if (-not (Test-Path (Join-Path $stage $need))) { throw "The staged program is missing $need" }
}
# nothing personal may travel in the installer
$bad = Get-ChildItem $stage -Recurse -File | Where-Object { $_.Name -match '^(config|jobs|settings|hunyuan|master|instance)\.json$|hf_auth|\.env$' }
if ($bad) { throw "Machine or account files in the staged program: $($bad.FullName -join ', ')" }

$payload = Join-Path $work 'payload.zip'
if (Test-Path $payload) { Remove-Item $payload -Force }
& $py -c "import shutil,sys; shutil.make_archive(sys.argv[2][:-4], 'zip', sys.argv[1])" $stage $payload
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $payload)) { throw 'payload.zip was not made' }

$name = "MenaProp-Setup-$ver"
& $py -m PyInstaller --noconfirm --clean --onefile --windowed --name $name `
    --distpath (Join-Path $root 'dist') --workpath (Join-Path $work 'pyi') --specpath (Join-Path $work 'pyi') `
    --icon (Join-Path $root 'app\menaprop.ico') `
    --add-data "$payload;." --add-data "$(Join-Path $PSScriptRoot 'setup.html');." `
    --add-data "$(Join-Path $root 'app\winctl.js');." --add-data "$(Join-Path $root 'app\logos');logos" --add-data "$(Join-Path $root 'app\fonts');fonts" --add-data "$(Join-Path $root 'app\menaprop.ico');." --add-data "$(Join-Path $root 'VERSION');." `
    --paths (Join-Path $root 'app') --hidden-import installed --hidden-import winctl `
    (Join-Path $PSScriptRoot 'setup_main.py')
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed ($LASTEXITCODE)" }
$exe = Join-Path $root "dist\$name.exe"
$hash = (Get-FileHash $exe -Algorithm SHA256).Hash
"built $exe  ($([math]::Round((Get-Item $exe).Length / 1MB, 1)) MB)"
"SHA256 $hash"
# latest.json: what the running app reads to say "vX is out" (settings "update_source": a folder or an https link)
$latest = [ordered]@{ version = $ver; file = "$name.exe"; sha256 = $hash.ToLowerInvariant(); notes = $Notes; page = '' } | ConvertTo-Json
[IO.File]::WriteAllText((Join-Path $root 'dist\latest.json'), $latest, (New-Object Text.UTF8Encoding $false))
if ($PublishTo) {
    if (-not (Test-Path $PublishTo)) { throw "PublishTo folder not found: $PublishTo" }
    Copy-Item $exe $PublishTo -Force
    Copy-Item (Join-Path $root 'dist\latest.json') $PublishTo -Force
    if (Test-Path $apk) {                                          # the newest Android app and its version, for the phones
        Copy-Item $apk $PublishTo -Force
        $apkInfo = Join-Path $root 'dist\MenaProp-Companion.json'
        if (Test-Path $apkInfo) { Copy-Item $apkInfo $PublishTo -Force }
    }
    "published to $PublishTo"
}
