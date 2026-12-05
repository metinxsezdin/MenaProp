# PropPipeline setup: run ONCE per machine (it also runs by itself the first time a job starts).
# Finds the Substance 3D Painter and Blender installed on this machine, writes them to a small per-machine config,
# and puts the unattended-job hook into Painter's startup folder. After that nothing is searched again.
#   Config:  %LOCALAPPDATA%\PropPipeline\config.json   (per machine, not inside the package folder, which may be synced)
#   Re-run this file after installing a new Painter or Blender, or to switch version:
#       powershell -ExecutionPolicy Bypass -File install.ps1
#   Force a specific exe: set env PROP_PAINTER / PROP_BLENDER before running it.
# The hook does nothing unless Painter is started by substance\run_job.ps1, so normal Painter use is untouched.

function Find-Painter {
    if ($env:PROP_PAINTER -and (Test-Path $env:PROP_PAINTER)) { return $env:PROP_PAINTER }
    $c = @()
    foreach ($k in 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*') {
        Get-ItemProperty $k -ErrorAction SilentlyContinue |
            Where-Object { $_.DisplayName -match 'Substance 3D Painter' -and $_.InstallLocation } |
            ForEach-Object { $c += Get-ChildItem $_.InstallLocation -Filter '*Substance 3D Painter*.exe' -ErrorAction SilentlyContinue | ForEach-Object FullName }
    }
    $roots = @("$env:ProgramFiles\Adobe", "$env:ProgramFiles\Allegorithmic", "${env:ProgramFiles(x86)}\Steam\steamapps\common", 'D:\SteamLibrary\steamapps\common')
    foreach ($r in $roots) {
        Get-ChildItem $r -Directory -Filter '*Substance 3D Painter*' -ErrorAction SilentlyContinue |
            ForEach-Object { $c += Get-ChildItem $_.FullName -Filter '*Substance 3D Painter*.exe' -ErrorAction SilentlyContinue | ForEach-Object FullName }
    }
    $c | Where-Object { $_ -and (Test-Path $_) } | Select-Object -Unique |
        Sort-Object { try { [version](((Get-Item $_).VersionInfo.ProductVersion -split '[^0-9.]')[0]) } catch { [version]'0.0' } } -Descending |
        Select-Object -First 1
}

function Find-Blender {
    if ($env:PROP_BLENDER -and (Test-Path $env:PROP_BLENDER)) { return $env:PROP_BLENDER }
    $b = Get-ChildItem "$env:ProgramFiles\Blender Foundation" -Directory -Filter 'Blender*' -ErrorAction SilentlyContinue |
        Sort-Object { try { [version](($_.Name -replace '[^0-9.]', '')) } catch { [version]'0.0' } } -Descending |
        ForEach-Object { Join-Path $_.FullName 'blender.exe' } | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $b) { $b = @("${env:ProgramFiles(x86)}\Steam\steamapps\common\Blender\blender.exe", 'D:\SteamLibrary\steamapps\common\Blender\blender.exe') | Where-Object { Test-Path $_ } | Select-Object -First 1 }
    if (-not $b) { $g = Get-Command blender -ErrorAction SilentlyContinue; if ($g) { $b = $g.Source } }
    $b
}

$painter = Find-Painter
$blender = Find-Blender
$startup = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Adobe\Adobe Substance 3D Painter\python\startup'
$cfgDir = Join-Path $env:LOCALAPPDATA 'PropPipeline'
New-Item -ItemType Directory -Force $cfgDir | Out-Null
$fwd = { param($p) if ($p) { $p.Replace('\', '/') } else { '' } }
# Working folders: keep what an earlier setup (or the user) chose; otherwise Documents\MenaProp.
$old = $null
$cfgPath = Join-Path $cfgDir 'config.json'
if (Test-Path $cfgPath) { try { $old = Get-Content $cfgPath -Raw | ConvertFrom-Json } catch { $old = $null } }
$base = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'MenaProp'
$inbox = if ($old -and $old.inbox) { $old.inbox } else { Join-Path $base 'inbox' }
$runs = if ($old -and $old.runs) { $old.runs } else { Join-Path $base 'runs' }
New-Item -ItemType Directory -Force $inbox, $runs | Out-Null
$cfg = [ordered]@{
    inbox           = (& $fwd $inbox)
    runs            = (& $fwd $runs)
    painter         = (& $fwd $painter)
    painter_version = $(if ($painter) { (Get-Item $painter).VersionInfo.ProductVersion } else { '' })
    blender         = (& $fwd $blender)
    startup         = (& $fwd $startup)
    package         = (& $fwd $PSScriptRoot)
    machine         = $env:COMPUTERNAME
    written         = (Get-Date -Format 'yyyy-MM-dd HH:mm')
}
foreach ($k in 'artifact_slug', 'artifact_url', 'doc_url', 'repo_url') { if ($old -and $old.$k) { $cfg[$k] = $old.$k } }   # optional, set by hand
[IO.File]::WriteAllText((Join-Path $cfgDir 'config.json'), ($cfg | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))

"PropPipeline setup on $env:COMPUTERNAME"
if ($painter) { "Painter  -> $painter  (version $($cfg.painter_version))" } else { 'Painter  -> MISSING (install it, or set PROP_PAINTER, then run this again)' }
if ($blender) { "Blender  -> $blender" } else { 'Blender  -> MISSING (install it, or set PROP_BLENDER, then run this again)' }
if (Test-Path $startup) {
    Copy-Item (Join-Path $PSScriptRoot 'substance\prop_job_hook.py') $startup -Force
    "Hook     -> $startup\prop_job_hook.py"
} else { "Hook     -> NOT installed: $startup not found (start Painter once, then run this again)" }
$git = @("$env:ProgramFiles\Git\bin\sh.exe", "$env:ProgramFiles\Git\usr\bin\sh.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($git -or (Get-Command sh -ErrorAction SilentlyContinue)) { 'sh       -> OK (Git Bash)' } else { 'sh       -> MISSING (install Git for Windows)' }
foreach ($c in @('magick', 'python', 'curl')) { if (Get-Command $c -ErrorAction SilentlyContinue) { "{0,-8} -> OK" -f $c } else { "{0,-8} -> MISSING" -f $c } }
"Inbox    -> $inbox"
"Runs     -> $runs"
"Config   -> $cfgDir\config.json   (edit the inbox / runs lines there to use other folders)"
