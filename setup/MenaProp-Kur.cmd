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
# ---- installing without winget (Windows LTSC and other systems that have no winget) ----
# The official installer address and its SHA-256 are read from Microsoft's public winget package list on GitHub,
# the file is downloaded from the vendor, its hash is checked, then it is installed silently.
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ProgressPreference = 'SilentlyContinue'
function Get-Plan($id) {
    $path = 'manifests/' + $id.Substring(0, 1).ToLower() + '/' + ($id -replace '\.', '/')
    $dirs = Invoke-RestMethod -UseBasicParsing -Uri ('https://api.github.com/repos/microsoft/winget-pkgs/contents/' + $path) -Headers @{ 'User-Agent' = 'menaprop-setup' }
    $ver = $dirs | Where-Object { $_.type -eq 'dir' -and $_.name -match '^[0-9]' } | ForEach-Object { $_.name } |
        Sort-Object { try { [version]$_ } catch { [version]'0.0' } } | Select-Object -Last 1
    $wc = New-Object Net.WebClient; $wc.Headers['User-Agent'] = 'menaprop-setup'
    $yaml = $wc.DownloadString('https://raw.githubusercontent.com/microsoft/winget-pkgs/master/' + $path + '/' + $ver + '/' + $id + '.installer.yaml')
    $root = @{}; $blocks = @(); $cur = $null; $inSw = $false
    foreach ($line in ($yaml -split "`n")) {
        $l = $line.TrimEnd("`r")
        if ($l -match '^- Architecture:\s*(\S+)') { $cur = @{ Architecture = $Matches[1] }; $blocks += $cur; $inSw = $false; continue }
        if ($cur -and $l -match '^\S') { $cur = $null; $inSw = $false }
        if ($cur) {
            if ($l -match '^\s+InstallerSwitches:') { $inSw = $true }
            elseif ($inSw -and $l -match '^\s{4,}(\w+):\s*(.*)$') { $cur['Sw' + $Matches[1]] = $Matches[2] }
            elseif ($l -match '^\s{2}(\w+):\s*(.*)$') { $inSw = $false; $cur[$Matches[1]] = $Matches[2] }
        }
        else {
            if ($l -match '^InstallerSwitches:') { $inSw = $true }
            elseif ($inSw -and $l -match '^\s+(\w+):\s*(.*)$') { $root['Sw' + $Matches[1]] = $Matches[2] }
            elseif ($l -match '^(\w+):\s*(.*)$') { $inSw = $false; $root[$Matches[1]] = $Matches[2] }
        }
    }
    $x64 = @($blocks | Where-Object { $_.Architecture -eq 'x64' })
    $b = @($x64 | Where-Object { $_.Scope -eq 'user' }) + $x64 | Select-Object -First 1      # per-user first: no admin question
    if (-not $b) { throw ('no 64-bit installer listed for ' + $id) }
    $get = { param($k) if ($b[$k]) { $b[$k] } else { $root[$k] } }
    [pscustomobject]@{ Id = $id; Version = $ver; Type = (& $get 'InstallerType'); Scope = (& $get 'Scope'); Url = $b.InstallerUrl
        Sha = $b.InstallerSha256; Silent = (& $get 'SwSilent'); Custom = (& $get 'SwCustom') }
}
function Get-Verified($plan) {
    if ($plan.Url -notmatch '^https://') { throw 'installer address is not https' }
    $file = Join-Path $env:TEMP ('menaprop_' + [IO.Path]::GetFileName(([Uri]$plan.Url).AbsolutePath))
    $wc = New-Object Net.WebClient; $wc.Headers['User-Agent'] = 'menaprop-setup'
    $wc.DownloadFile($plan.Url, $file)
    $hash = (Get-FileHash $file -Algorithm SHA256).Hash
    if (-not $plan.Sha -or $hash -ne $plan.Sha.ToUpper()) { Remove-Item $file -Force; throw 'downloaded file failed the SHA-256 check' }
    $file
}
function Install-Direct($name, $id) {
    $plan = Get-Plan $id
    Write-Host ('  ' + $name + ' ' + $plan.Version + ' indiriliyor: ' + ([Uri]$plan.Url).Host + ' (buyuk dosyalar birkac dakika surebilir)')
    $file = Get-Verified $plan
    Write-Host '  dosya dogrulandi (SHA-256), kuruluyor...'
    $admin = $plan.Scope -ne 'user'
    switch -Regex ($plan.Type) {
        '^portable$' {
            $bin = Join-Path $env:USERPROFILE '.local\bin'; New-Item -ItemType Directory -Force $bin | Out-Null
            Copy-Item $file (Join-Path $bin ([IO.Path]::GetFileName(([Uri]$plan.Url).AbsolutePath))) -Force
            $u = [Environment]::GetEnvironmentVariable('Path', 'User')
            if ($u -notlike ('*' + $bin + '*')) { [Environment]::SetEnvironmentVariable('Path', ($bin + ';' + $u), 'User') }
            return
        }
        '^(wix|msi)$' { $exe = 'msiexec.exe'; $a = '/i "' + $file + '" /qn /norestart'; $admin = $true }
        '^inno$' { $exe = $file; $a = $(if ($plan.Silent) { $plan.Silent } else { '/SP- /VERYSILENT /SUPPRESSMSGBOXES /NORESTART' }) }
        '^burn$' { $exe = $file; $a = '/quiet /norestart' }
        '^nullsoft$' { $exe = $file; $a = '/S' }
        default { $exe = $file; $a = [string]$plan.Silent }
    }
    if ($plan.Custom) { $a = ($a + ' ' + $plan.Custom).Trim() }
    if ($admin) { Start-Process -FilePath $exe -ArgumentList $a -Verb RunAs -Wait } else { Start-Process -FilePath $exe -ArgumentList $a -Wait }
}
function Install($name, $id, [scriptblock]$check) {
    if ($test) {
        try { $p = Get-Plan $id; Write-Host ('  PLAN ' + $name + ' ' + $p.Version + ' | ' + $p.Type + '/' + $p.Scope + ' | ' + $p.Url + ' | sha ' + $p.Sha.Substring(0, 8) + ' | ' + $p.Silent + ' ' + $p.Custom) }
        catch { Write-Host ('  PLAN ' + $name + ' FAILED: ' + $_) -ForegroundColor Red }
        if ($env:MENAPROP_KUR_TEST_DL -eq $name) { $f = Get-Verified $p; Write-Host ('  test download verified: ' + (Get-Item $f).Length + ' bytes'); Remove-Item $f -Force }
    }
    if (& $check) { Note $name $true 'zaten kurulu'; return }
    Say ($name + ' kuruluyor ("Bu uygulamanin degisiklik yapmasina izin veriyor musunuz" diye sorarsa "Evet" de)...')
    if ($test) { Note $name $false 'test modu: kurulmadi'; return }
    $done = $false
    if (Have winget) {
        winget install --id $id -e --silent --accept-source-agreements --accept-package-agreements
        Refresh-Path; $done = [bool](& $check)
    }
    if (-not $done) {
        try { Install-Direct $name $id } catch { Write-Host ('  kurulamadi: ' + $_) -ForegroundColor Red }
        Refresh-Path
    }
    if (& $check) { Note $name $true 'kuruldu' } else { Note $name $false 'kurulamadi: elle kur, sonra bu dosyayi tekrar calistir' }
}

Say 'MenaProp kurulumu basliyor. Bu pencereyi kapatma.' 'Green'
if (-not (Have winget)) { Write-Host 'Bu Windows''ta winget yok (LTSC gibi): programlar resmi adreslerinden dogrudan indirilecek.' }

Install 'Git' 'Git.Git' { Have git }
# Python: never install a second one. If a Python 3.8+ is anywhere on this computer, use it
# (only put its folder on this user's PATH when the "python" command does not reach it yet).
function Find-Python {
    $found = @()
    foreach ($k in 'HKCU:\SOFTWARE\Python\PythonCore\*\InstallPath', 'HKLM:\SOFTWARE\Python\PythonCore\*\InstallPath', 'HKLM:\SOFTWARE\WOW6432Node\Python\PythonCore\*\InstallPath') {
        Get-ItemProperty $k -ErrorAction SilentlyContinue | ForEach-Object { if ($_.'(default)') { $found += (Join-Path $_.'(default)' 'python.exe') } }
    }
    foreach ($r in @((Join-Path $env:LOCALAPPDATA 'Programs\Python'), $env:ProgramFiles, 'C:\')) {
        Get-ChildItem $r -Directory -Filter 'Python3*' -ErrorAction SilentlyContinue | ForEach-Object { $found += (Join-Path $_.FullName 'python.exe') }
    }
    if (Have py) { try { $p = (& py -3 -c 'import sys; print(sys.executable)' 2>$null); if ($p) { $found += $p.Trim() } } catch { } }
    $good = @()
    foreach ($f in ($found | Where-Object { $_ -and (Test-Path $_) -and $_ -notlike '*WindowsApps*' } | Select-Object -Unique)) {
        try { $v = [version]((Get-Item $f).VersionInfo.ProductVersion -replace '[^0-9.].*$', '') } catch { $v = [version]'0.0' }
        if ($v -ge [version]'3.8') { $good += [pscustomobject]@{ Path = $f; Version = $v } }
    }
    $good | Sort-Object Version -Descending | Select-Object -First 1
}
if (Have-Python) { Note 'Python' $true 'zaten kurulu' }
else {
    $have = Find-Python
    if ($have) {
        $dir = Split-Path $have.Path
        $u = [Environment]::GetEnvironmentVariable('Path', 'User')
        if ($u -notlike ('*' + $dir + '*')) { [Environment]::SetEnvironmentVariable('Path', ($dir + ';' + $u), 'User') }
        Refresh-Path
        Note 'Python' (Have-Python) ('zaten kurulu (' + $have.Version + '), yeniden kurulmadi; sadece PATH ayarlandi')
    }
    else {
        Install 'Python' 'Python.Python.3.12' { Have-Python }
        if (-not (Have-Python)) {       # freshly installed but the "python" command is not reachable yet
            $have = Find-Python
            if ($have) {
                $dir = Split-Path $have.Path
                $u = [Environment]::GetEnvironmentVariable('Path', 'User')
                if ($u -notlike ('*' + $dir + '*')) { [Environment]::SetEnvironmentVariable('Path', ($dir + ';' + $u), 'User') }
                Refresh-Path
                $report = @($report | Where-Object { $_.Name -ne 'Python' }); Note 'Python' (Have-Python) 'kuruldu, PATH ayarlandi'
            }
        }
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
