# Run a Substance Painter job (see prop_job_hook.py), out of sight, and wait until it is finished.
#   run_job.ps1 -Job D:\path\job.json                 run hidden (default); Painter is always closed afterwards
#   run_job.ps1 -Job D:\path\job.json -Visible        show Painter while it works (debugging)
#   run_job.ps1 -Job D:\path\job.json -TimeoutMin 30  give up (and close Painter) after 30 minutes; default 15
#   run_job.ps1 -Job --where                          only print which Painter this machine uses
# Painter comes from the per-machine config written once by ..\install.ps1 (%LOCALAPPDATA%\PropPipeline\config.json).
# The work is done by run_hidden.py: hidden desktop, Windows Job Object that kills Painter and its children when the
# run ends, timeout with a screenshot of the hung window. Exit code 0 = job OK and all checks passed.
param([Parameter(Mandatory = $true)][string]$Job, [switch]$Visible, [double]$TimeoutMin = 15)

$cfgFile = Join-Path $env:LOCALAPPDATA 'PropPipeline\config.json'
function Read-Painter { if (Test-Path $cfgFile) { (Get-Content $cfgFile -Raw | ConvertFrom-Json).painter } }
$exe = Read-Painter
if (-not $exe -or -not (Test-Path $exe)) {
    & (Join-Path $PSScriptRoot '..\install.ps1') | Out-Host      # first run on this machine: small one-time setup
    $exe = Read-Painter
}
if (-not $exe -or -not (Test-Path $exe)) { throw 'No Substance 3D Painter found on this machine (install it, or set PROP_PAINTER, then run install.ps1).' }
if ($Job -eq '--where') { $exe; (Get-Item $exe).VersionInfo.ProductVersion; return }

# A Painter that someone opened by hand is never touched; the job simply waits for it to be closed.
$mine = Get-CimInstance Win32_Process -Filter "name like '%Substance 3D Painter%'" -ErrorAction SilentlyContinue
if ($mine) { throw 'A Substance Painter is already open on this computer. Close it (save your work first), then run the job again.' }

$jobPath = (Resolve-Path $Job).Path
# Keep every attempt: move the previous run's outputs into attempts/<timestamp>/.
$out = Split-Path $jobPath
$prev = Get-ChildItem $out -File | Where-Object { $_.Name -ne 'job.json' }
if ($prev) {
    $dst = Join-Path $out ('attempts\' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
    New-Item -ItemType Directory -Force $dst | Out-Null
    $prev | Move-Item -Destination $dst
}
$pyArgs = @('--job', $jobPath, '--timeout-min', $TimeoutMin)
if ($Visible) { $pyArgs += '--visible' }
if ($env:PROP_RUNNER -and (Test-Path $env:PROP_RUNNER)) {
    # MenaProp.exe carries run_hidden.py (no Python needed). It is a windowed exe, which '&' would not wait for:
    # Start-Process -Wait does, and gives its exit code. Arguments with spaces are quoted by hand (PowerShell 5.1).
    $argList = @('--run-hidden') + ($pyArgs | ForEach-Object { if ("$_" -match '\s') { '"' + $_ + '"' } else { "$_" } })
    $p = Start-Process -FilePath $env:PROP_RUNNER -ArgumentList $argList -Wait -PassThru -NoNewWindow
    exit $p.ExitCode
} else {
    & python (Join-Path $PSScriptRoot 'run_hidden.py') @pyArgs
}
exit $LASTEXITCODE
