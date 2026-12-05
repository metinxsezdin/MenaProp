# Start Substance Painter on a prop job (see prop_job_hook.py).
#   run_job.ps1 -Job D:\path\job.json     run the job
#   run_job.ps1 -Job --where              only print which Painter this machine uses
# Painter comes from the per-machine config written once by ..\install.ps1
# (%LOCALAPPDATA%\PropPipeline\config.json). If the config is missing, or its exe is gone, setup runs by itself once.
param([Parameter(Mandatory = $true)][string]$Job)

$cfgFile = Join-Path $env:LOCALAPPDATA 'PropPipeline\config.json'
function Read-Painter { if (Test-Path $cfgFile) { (Get-Content $cfgFile -Raw | ConvertFrom-Json).painter } }
$exe = Read-Painter
if (-not $exe -or -not (Test-Path $exe)) {
    & (Join-Path $PSScriptRoot '..\install.ps1') | Out-Host      # first run on this machine: small one-time setup
    $exe = Read-Painter
}
if (-not $exe -or -not (Test-Path $exe)) { throw 'No Substance 3D Painter found on this machine (install it, or set PROP_PAINTER, then run install.ps1).' }
if ($Job -eq '--where') { $exe; (Get-Item $exe).VersionInfo.ProductVersion; return }

if (Get-Process | Where-Object { $_.ProcessName -match 'Substance 3D Painter' }) { throw 'Painter is already running; close it first.' }
$env:PROP_JOB = (Resolve-Path $Job).Path
$env:PROP_TOOLS = $PSScriptRoot          # the hook imports prop_fakebake.py from this folder
# Keep every attempt (nc wants to see failed ones too): move the previous run's outputs into attempts/<timestamp>/.
$out = Split-Path $env:PROP_JOB
$prev = Get-ChildItem $out -File | Where-Object { $_.Name -ne 'job.json' }
if ($prev) {
    $dst = Join-Path $out ('attempts\' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
    New-Item -ItemType Directory -Force $dst | Out-Null
    $prev | Move-Item -Destination $dst
}
# Working dir = Painter's folder: if it were this folder, Painter would find the repo copy of prop_job_hook.py first and skip the installed one.
Start-Process -FilePath $exe -WorkingDirectory (Split-Path $exe) -ArgumentList '--disable-modal-popup', '--disable-version-checking'
