# Make a MenaProp release zip (2026-12-05).
#   powershell -ExecutionPolicy Bypass -File app\make_release.ps1            use the existing dist\MenaProp
#   powershell -ExecutionPolicy Bypass -File app\make_release.ps1 -Build     run app\build_exe.ps1 first
#   ... -ExeDir <folder>   take the exe folder from somewhere else (it must hold MenaProp.exe + _internal\)
#   ... -AllowStale        do not stop when the exe is older than the app sources it was built from
#   ... -PublishTo <folder> [-Notes "what is new"]   copy the zip there and write latest.json next to it: running apps
#                          that look at that folder (default <Prism project>\00_Pipeline\MenaProp) then show "vX is out"
# Output: dist\release\MenaProp-<VERSION>\ (staged folder) and dist\MenaProp-<VERSION>.zip.
# The zip holds what a teammate needs to run the app WITHOUT Python, in the layout MenaProp.cmd and the exe expect:
#   MenaProp-<VERSION>\MenaProp.cmd, install.ps1, run_prop.py, VERSION, README.md
#   MenaProp-<VERSION>\dist\MenaProp\MenaProp.exe + _internal\   (the exe walks up from its folder to run_prop.py)
#   MenaProp-<VERSION>\tripo\ substance\ designer\ (sbsar + sbs) prism\
# Never in the zip: .git, tests\, panel\, setup\, prompts\, app sources, __pycache__, *.pyc, build output, anything
# from %LOCALAPPDATA% (config, jobs, keys, tokens), any *.json holding a key.
# This script never publishes: it only prints the gh command you could run yourself.
param([switch]$Build, [string]$ExeDir = '', [switch]$AllowStale, [string]$PublishTo = '', [string]$Notes = '')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$version = (Get-Content (Join-Path $root 'VERSION') -Raw).Trim()
if ($version -notmatch '^[0-9]+\.[0-9]+\.[0-9]+') { throw "VERSION file looks wrong: '$version'" }
$name = "MenaProp-$version"
$distDir = Join-Path $root 'dist'
$stageParent = Join-Path $distDir 'release'
$stage = Join-Path $stageParent $name
$zip = Join-Path $distDir "$name.zip"
$marker = '.menaprop-release-stage'          # only folders carrying this file are ever cleaned by this script

function Say($t) { Write-Host "== $t" -ForegroundColor Cyan }
function Warn($t) { Write-Host "WARNING $t" -ForegroundColor Yellow; $script:warnings += $t }
$warnings = @()

# ---- 1. the exe folder
if ($Build) {
    Say 'Building the exe (app\build_exe.ps1)'
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'build_exe.ps1')
    if ($LASTEXITCODE -ne 0) { throw "build_exe.ps1 failed ($LASTEXITCODE)" }
}
if (-not $ExeDir) { $ExeDir = Join-Path $distDir 'MenaProp' }
$exe = Join-Path $ExeDir 'MenaProp.exe'
if (-not (Test-Path $exe) -or -not (Test-Path (Join-Path $ExeDir '_internal'))) {
    throw "No built app in $ExeDir (MenaProp.exe + _internal). Run with -Build, or build it with app\build_exe.ps1."
}
Say "Exe folder: $ExeDir"

# The exe carries the app AND run_prop.py / run_hidden.py (PyInstaller hidden imports): it must be built from the
# same sources that are shipped next to it. Stop when any of them is newer than the exe.
$exeTime = (Get-Item $exe).LastWriteTime
$bundled = @(Get-ChildItem (Join-Path $root 'app') -File -Include *.py, *.js, *.css, *.html -Recurse -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -notmatch '\\__pycache__\\' -and $_.Name -ne 'make_release.ps1' })
$bundled += Get-Item (Join-Path $root 'run_prop.py'), (Join-Path $root 'substance\run_hidden.py')
$newer = @($bundled | Where-Object { $_.LastWriteTime -gt $exeTime })
if ($newer) {
    $list = ($newer | ForEach-Object { $_.FullName.Substring($root.Length + 1) }) -join ', '
    $msg = "the exe ($($exeTime.ToString('yyyy-MM-dd HH:mm'))) is older than: $list. Rebuild with -Build."
    if ($AllowStale) { Warn $msg } else { throw "Stale exe: $msg (or pass -AllowStale to ship it anyway)" }
}

# ---- 2. what goes in (pipeline files: tracked or new-but-not-ignored, so git-ignored junk never ships)
$top = @('MenaProp.cmd', 'install.ps1', 'run_prop.py', 'VERSION', 'README.md')
$dirs = @('tripo', 'substance', 'designer', 'prism')
$skipName = '^(desktop\.ini|Thumbs\.db|\.DS_Store)$|\.pyc$'
$designerKeep = '^prop_material\.(sbsar|sbs)$'   # the material the app renders + its editable source; the build script needs the Designer MCP, not shipped
$files = @(); $dirty = @()
$git =Get-Command git -ErrorAction SilentlyContinue
if ($git -and (Test-Path (Join-Path $root '.git'))) {
    $files = @(& git -C $root ls-files --cached --others --exclude-standard -- @($top + $dirs) | Where-Object { $_ } |
        ForEach-Object { $_ -replace '/', '\' } | Where-Object { Test-Path (Join-Path $root $_) } | Sort-Object -Unique)
    $dirty = @(& git -C $root status --porcelain -- @($top + $dirs) | Where-Object { $_ } | ForEach-Object { $_.Substring(3) -replace '/', '\' })
} else {
    Warn 'git not found: taking the pipeline folders as they are on disk'
    $files = @($top | Where-Object { Test-Path (Join-Path $root $_) })
    foreach ($d in $dirs) {
        $files += Get-ChildItem (Join-Path $root $d) -File -Recurse | Where-Object { $_.FullName -notmatch '\\__pycache__\\' } |
            ForEach-Object { $_.FullName.Substring($root.Length + 1) }
    }
}
$files = @($files | Where-Object {
        $leaf = Split-Path $_ -Leaf
        ($leaf -notmatch $skipName) -and ($_ -notmatch '(^|\\)__pycache__\\') -and
        (-not ($_ -like 'designer\*') -or $leaf -match $designerKeep)
    })
$dirty = @($dirty | Where-Object { $files -contains $_ })
if ($dirty) { Warn ("shipping files with uncommitted changes (commit them first for a reproducible release): " + ($dirty -join ', ')) }
foreach ($t in $top) { if ($files -notcontains $t) { throw "missing in the repo: $t" } }
foreach ($need in 'designer\prop_material.sbsar', 'substance\run_job.ps1', 'substance\prop_job_hook.py', 'prism\publish_prism.py', 'prism\prism_tree.py', 'tripo\prepare_pair.py') {
    if ($files -notcontains $need) { throw "missing in the repo: $need" }
}

# ---- 3. stage
if (Test-Path $stage) {
    if (-not (Test-Path (Join-Path $stage $marker))) { throw "$stage exists and was not made by this script: move it away first." }
    Remove-Item $stage -Recurse -Force
}
New-Item -ItemType Directory -Force $stage | Out-Null
Set-Content -Path (Join-Path $stage $marker) -Value "staged by app\make_release.ps1 $(Get-Date -Format s)" -Encoding ASCII
foreach ($f in $files) {
    $dst = Join-Path $stage $f
    New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null
    Copy-Item (Join-Path $root $f) $dst
}
$exeDst = Join-Path $stage 'dist\MenaProp'
New-Item -ItemType Directory -Force $exeDst | Out-Null
Copy-Item (Join-Path $ExeDir '*') $exeDst -Recurse
Get-ChildItem $stage -Recurse -Force -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
Get-ChildItem $stage -Recurse -Force -File | Where-Object { $_.Name -match $skipName } | Remove-Item -Force

# ---- 4. checks
Say 'Checking the staged folder'
$bad = @()
# 4a. the exe finds the package folder with server.find_root's rule: up to 5 levels up from its own folder
$d = Split-Path (Join-Path $stage 'dist\MenaProp\MenaProp.exe'); $found = $null
for ($i = 0; $i -lt 5; $i++) {
    if (Test-Path (Join-Path $d 'run_prop.py')) { $found = $d; break }
    $d = Split-Path $d
}
if ($found -and ((Resolve-Path $found).Path -eq (Resolve-Path $stage).Path)) { "find_root  -> OK: the exe finds run_prop.py in the release folder ($i level(s) up)" }
else { $bad += "find_root: the exe would not find run_prop.py in the release folder (found: $found)" }
# 4b. what server.py / run_prop.py open by path from the package folder
foreach ($p in 'VERSION', 'install.ps1', 'designer\prop_material.sbsar', 'substance\run_job.ps1', 'substance\prop_job_hook.py',
    'prism\publish_prism.py', 'prism\prism_tree.py', 'tripo\prepare_pair.py', 'tripo\make_unity_fbx.py', 'tripo\make_preview_glb.py',
    'tripo\shots_lowpoly.py', 'tripo\preview_pbr.py', 'tripo\edit_low.py', 'dist\MenaProp\_internal') {
    if (-not (Test-Path (Join-Path $stage $p))) { $bad += "missing: $p" }
}
if ((Get-Content (Join-Path $stage 'VERSION') -Raw).Trim() -ne $version) { $bad += 'VERSION differs' }
# 4c. nothing that must not ship
$all = @(Get-ChildItem $stage -Recurse -Force -File)
$forbiddenPath = '(^|\\)(\.git|tests|panel|setup|prompts|build|__pycache__|attempts|jobs)(\\|$)'
foreach ($f in $all) {
    $rel = $f.FullName.Substring($stage.Length + 1)
    if ($rel -like 'dist\*' -and $rel -notlike 'dist\MenaProp\*') { $bad += "dist content other than the exe folder: $rel" }
    if ($rel -notlike 'dist\MenaProp\_internal\*' -and $rel -match $forbiddenPath) { $bad += "excluded folder shipped: $rel" }
    if ($f.Name -match '(\.key|\.pem|\.pyc|\.spp|\.glb|\.fbx)$|^\.env|^(config|settings|jobs|master|hunyuan|hf_client|instance|claude_info|prism_tree)\.json$|^hf_auth\.bin$|^audit\.log$') {
        $bad += "must not ship: $rel"
    }
}
# 4d. secrets: any JSON with a filled key/token field, and obvious key patterns in text files
$keyField = '"(api_?key|apikey|secret|token|access_token|refresh_token|password|client_secret|authorization)"\s*:\s*"[^"]+'
$keyText = 'sk-ant-[A-Za-z0-9_\-]{10,}|AKID[A-Za-z0-9]{13,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----'
foreach ($f in $all | Where-Object { $_.Extension -match '^\.(json|py|ps1|cmd|bat|sh|md|txt|ini|cfg|yml|yaml|toml|html|js)$' -and $_.Length -lt 5MB }) {
    $txt = [IO.File]::ReadAllText($f.FullName)
    $rel = $f.FullName.Substring($stage.Length + 1)
    if ($f.Extension -eq '.json' -and $txt -match $keyField) { $bad += "JSON with a key/token value: $rel" }
    if ($txt -match $keyText) { $bad += "text that looks like a secret: $rel" }
}
# 4e. nothing copied from this machine's app data
$lad = $env:LOCALAPPDATA
foreach ($f in $all | Where-Object { $_.Extension -match '^\.(json|txt|ini|cfg)$' }) {
    if ($lad -and ([IO.File]::ReadAllText($f.FullName)).IndexOf($lad, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
        $bad += "holds a path of this machine's %LOCALAPPDATA%: $($f.FullName.Substring($stage.Length + 1))"
    }
}
if ($bad) { $bad | ForEach-Object { Write-Host "FAIL $_" -ForegroundColor Red }; throw "Release check failed ($($bad.Count) problem(s)); nothing was zipped." }
"checks     -> OK ($($all.Count) files: layout, nothing excluded, no keys)"

# ---- 5. list
Say "Files in $name"
$all | Where-Object { $_.Name -ne $marker } | Sort-Object FullName | ForEach-Object {
    '{0,12:N0}  {1}' -f $_.Length, $_.FullName.Substring($stage.Length + 1)
}
$sum = ($all | Measure-Object Length -Sum).Sum
'{0,12:N0}  total ({1:N1} MB, {2} files)' -f $sum, ($sum / 1MB), ($all.Count - 1)

# ---- 6. zip (the marker stays out of the zip)
Say 'Zipping'
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
if (Test-Path $zip) { Remove-Item $zip -Force }       # this script's own earlier output
$z = [IO.Compression.ZipFile]::Open($zip, [IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($f in $all | Where-Object { $_.Name -ne $marker } | Sort-Object FullName) {
        $entry = $name + '/' + ($f.FullName.Substring($stage.Length + 1) -replace '\\', '/')
        [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($z, $f.FullName, $entry, [IO.Compression.CompressionLevel]::Optimal)
    }
} finally { $z.Dispose() }
$r = [IO.Compression.ZipFile]::OpenRead($zip)
try {
    $names = @($r.Entries | ForEach-Object FullName)
    foreach ($must in "$name/run_prop.py", "$name/MenaProp.cmd", "$name/dist/MenaProp/MenaProp.exe", "$name/designer/prop_material.sbsar") {
        if ($names -notcontains $must) { throw "zip check failed: $must missing" }
    }
} finally { $r.Dispose() }
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash
$zsize = (Get-Item $zip).Length
"zip        -> $zip"
"size       -> {0:N0} bytes ({1:N1} MB), {2} entries" -f $zsize, ($zsize / 1MB), $names.Count
"SHA256     -> $hash"
if ($warnings) { ''; "Warnings ($($warnings.Count)):"; $warnings | ForEach-Object { "  - $_" } }
if ($PublishTo) {
    New-Item -ItemType Directory -Force $PublishTo | Out-Null
    Copy-Item $zip (Join-Path $PublishTo "$name.zip") -Force
    $latest = [ordered]@{ version = $version; file = "$name.zip"; sha256 = $hash; notes = $Notes } | ConvertTo-Json
    [IO.File]::WriteAllText((Join-Path $PublishTo 'latest.json'), $latest, (New-Object Text.UTF8Encoding $false))
    "published  -> $PublishTo ($name.zip + latest.json)"
}
''
'Not published on GitHub. To publish it there yourself (after checking the zip):'
"  gh release create v$version `"$zip`" --draft --title `"MenaProp $version`" --notes `"SHA256 $hash`""
