@echo off
title MenaProp Kurulum
rem MenaProp automatic installer. Double-click it. It installs what is missing (Git, Python, ImageMagick, Blender,
rem Claude Code) with winget, downloads MenaProp into Documents\MenaProp, connects Tripo, runs the one-time setup,
rem puts a shortcut on the desktop and opens the panel. Safe to run again: it skips what is already there.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$f='%~f0'; $s=[IO.File]::ReadAllText($f,[Text.Encoding]::UTF8); iex $s.Substring($s.LastIndexOf('#PS-START'))"
echo.
pause
exit /b
#PS-START
$ErrorActionPreference = 'Continue'
$repo = 'https://github.com/velocinaci/MenaProp'
$test = $env:MENAPROP_KUR_TEST -eq '1'          # test mode: no logins, no windows, temp folder
$report = @()

function Say($t, $c = 'Cyan') { Write-Host ''; Write-Host ('== ' + $t) -ForegroundColor $c }
function Note($name, $ok, $msg) { $script:report += [pscustomobject]@{ Name = $name; Ok = $ok; Msg = $msg } }
function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User') }
function Have($c) { [bool](Get-Command $c -ErrorAction SilentlyContinue) }
function Have-Python { $p = Get-Command python -ErrorAction SilentlyContinue; [bool]($p -and $p.Source -notlike '*WindowsApps*') }
function Have-Blender { [bool](Get-ChildItem (Join-Path $env:ProgramFiles 'Blender Foundation') -Filter blender.exe -Recurse -Depth 1 -ErrorAction SilentlyContinue) -or (Have blender) }
function Have-Painter {
    foreach ($r in @((Join-Path $env:ProgramFiles 'Adobe'), (Join-Path $env:ProgramFiles 'Allegorithmic'))) {
        if (Get-ChildItem $r -Directory -Filter '*Substance 3D Painter*' -ErrorAction SilentlyContinue) { return $true }
    }
    return $false
}
function Install($name, $id, [scriptblock]$check) {
    if (& $check) { Note $name $true 'zaten kurulu'; return }
    Say ($name + ' kuruluyor (pencere acilirsa "Evet" de)...')
    if ($test) { Note $name $false 'test modu: kurulmadi'; return }
    winget install --id $id -e --silent --accept-source-agreements --accept-package-agreements
    Refresh-Path
    if (& $check) { Note $name $true 'kuruldu' } else { Note $name $false 'kurulamadi: elle kur' }
}

Say 'MenaProp kurulumu basliyor. Bu pencereyi kapatma.' 'Green'
if (-not (Have winget)) {
    Say 'winget bulunamadi.' 'Red'
    Write-Host 'Microsoft Store''u ac, "App Installer" (Uygulama Yukleyicisi) ara, kur. Sonra bu dosyaya tekrar cift tikla.'
    return
}

Install 'Git' 'Git.Git' { Have git }
Install 'Python' 'Python.Python.3.12' { Have-Python }
if (-not (Have-Python)) {       # installed but not on PATH yet: add it for this user
    $py = Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Programs\Python') -Filter python.exe -Recurse -Depth 1 -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($py) {
        $dir = $py.DirectoryName
        $u = [Environment]::GetEnvironmentVariable('Path', 'User')
        if ($u -notlike ('*' + $dir + '*')) { [Environment]::SetEnvironmentVariable('Path', ($dir + ';' + $u), 'User') }
        Refresh-Path
        $report = @($report | Where-Object { $_.Name -ne 'Python' }); Note 'Python' (Have-Python) 'kuruldu, PATH ayarlandi'
    }
}
Install 'ImageMagick' 'ImageMagick.ImageMagick' { Have magick }
Install 'Blender' 'BlenderFoundation.Blender' { Have-Blender }
Install 'Claude Code' 'Anthropic.ClaudeCode' { Have claude }

if (Have-Painter) { Note 'Substance 3D Painter' $true 'kurulu' }
else { Note 'Substance 3D Painter' $false 'KURULU DEGIL: Adobe Creative Cloud''dan kur, bir kere ac-kapat, sonra bu dosyayi tekrar calistir' }

# ---- the package
$dest = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'MenaProp'
if ($test) { $dest = Join-Path $env:TEMP 'MenaProp_kur_test' }
if (Have git) {
    if (Test-Path (Join-Path $dest '.git')) { Say 'MenaProp guncelleniyor...'; git -C $dest pull --ff-only }
    else { Say 'MenaProp indiriliyor (GitHub giris penceresi acilirsa giris yap)...'; git clone $repo $dest }
}
if (Test-Path (Join-Path $dest 'MenaProp.cmd')) { Note 'MenaProp paketi' $true $dest }
else {
    Note 'MenaProp paketi' $false 'indirilemedi'
    Say 'Paket indirilemedi.' 'Red'
    Write-Host 'En sik sebep: GitHub davetini kabul etmedin. E-postandaki "Accept invitation" dugmesine bas, sonra bu dosyayi tekrar calistir.'
}

# ---- Tripo for Claude Code
if ((Have claude) -and -not $test) {
    Say 'Tripo, Claude Code''a baglaniyor...'
    $list = (claude mcp list 2>&1 | Out-String)
    if ($list -notmatch 'tripo') { claude mcp add --transport http --scope user tripo https://msapi.tripo3d.ai/mcp }
    Write-Host 'Simdi tarayici acilacak: KENDI Tripo hesabinla giris yap, sonra bu pencereye don.' -ForegroundColor Yellow
    claude mcp login tripo
    Note 'Tripo baglantisi' $true 'eklendi (giris yapmadiysan: claude mcp login tripo)'
}

# ---- one-time machine setup, shortcut, start
if (Test-Path (Join-Path $dest 'install.ps1')) {
    Say 'Bilgisayar ayari yapiliyor (Painter ve Blender bulunuyor)...'
    & (Join-Path $dest 'install.ps1')
    if (-not $test) {
        $lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'MenaProp.lnk'
        $sh = New-Object -ComObject WScript.Shell
        $s = $sh.CreateShortcut($lnk); $s.TargetPath = (Join-Path $dest 'MenaProp.cmd'); $s.WorkingDirectory = $dest; $s.Save()
        Note 'Masaustu kisayolu' $true 'MenaProp'
    }
}

Say 'OZET' 'Green'
foreach ($r in $report) {
    if ($r.Ok) { Write-Host ('  [TAMAM] ' + $r.Name + ': ' + $r.Msg) -ForegroundColor Green }
    else { Write-Host ('  [EKSIK] ' + $r.Name + ': ' + $r.Msg) -ForegroundColor Red }
}
$bad = @($report | Where-Object { -not $_.Ok })
if ($bad.Count -eq 0 -and -not $test) {
    Say 'Her sey hazir. Panel ve Claude aciliyor.' 'Green'
    Start-Process (Join-Path $dest 'MenaProp.cmd') -WorkingDirectory $dest
    Start-Process cmd -ArgumentList '/k', ('cd /d "' + $dest + '" && claude')
    Write-Host ''
    Write-Host 'Bundan sonra: masaustundeki MenaProp kisayoluna cift tikla.'
    Write-Host 'Kullanim: gorseli panele surukle, "Siraya ekle"ye bas, Claude penceresine  paneli isle  yaz.'
    Write-Host 'Claude ilk acilista giris ister: ekrandaki adimlari izle.'
}
elseif ($bad.Count -gt 0) {
    Say 'Eksikler var. Kirmizi satirlari duzelt, sonra bu dosyaya tekrar cift tikla.' 'Yellow'
}
