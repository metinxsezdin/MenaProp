# MenaProp: what this computer has, and the first-run checklist (2026-12-05).
# Finds Painter / Blender / Designer, writes %LOCALAPPDATA%\PropPipeline\config.json and puts the
# job hook into Painter's startup folder. Standard library only; imported by server.py and by run_prop.py.
# checklist() is what the first-run screen (the patch bay) shows: required rows (Blender, Painter, Designer, ImageMagick, Claude
# sign-in, a model generator) and optional rows (Prism, Unity, Higgsfield). Slow checks (Claude Code is a process
# start) run in a background thread and are cached; a row is 'checking' until its first answer.
import ctypes
import glob
import json
import os
import shutil
import subprocess
import threading
import time

NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
BASE = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'PropPipeline')
CFG = os.path.join(BASE, 'config.json')
PF = os.environ.get('ProgramFiles', r'C:\Program Files')
PF86 = os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')
STEAM = [os.path.join(PF86, 'Steam', 'steamapps', 'common'), r'D:\SteamLibrary\steamapps\common']
TRIPO_URL = 'https://msapi.tripo3d.ai/mcp'
LINKS = {'blender': 'https://www.blender.org/download/',
         'painter': 'https://www.adobe.com/products/substance3d/apps/painter.html',
         'designer': 'https://www.adobe.com/products/substance3d/apps/designer.html',
         'magick': 'https://imagemagick.org/script/download.php#windows',
         'claude': 'https://claude.com/product/claude-code',
         'git': 'https://git-scm.com/download/win',
         'prism': 'https://prism-pipeline.com/downloads/',
         'hunyuan': 'https://www.tencentcloud.com/products/tokenhub',
         'zbrush': 'https://www.maxon.net/en/zbrush'}
ZBRUSH_MIN = (2024,)          # the first ZBrush with Python (zbrush.commands), which the app's ZBrush scripts need


# ------------------------------------------------------------------ finding programs
def file_version(path):
    """Product version of an exe as a tuple, () when it has none."""
    try:
        ver = ctypes.windll.version
        n = ver.GetFileVersionInfoSizeW(path, None)
        if not n:
            return ()
        buf = ctypes.create_string_buffer(n)
        if not ver.GetFileVersionInfoW(path, 0, n, buf):
            return ()
        p, size = ctypes.c_void_p(), ctypes.c_uint()
        if not ver.VerQueryValueW(buf, '\\', ctypes.byref(p), ctypes.byref(size)) or size.value < 52:
            return ()
        v = ctypes.cast(p, ctypes.POINTER(ctypes.c_uint32 * 13)).contents
        return (v[4] >> 16, v[4] & 0xFFFF, v[5] >> 16, v[5] & 0xFFFF)       # dwProductVersionMS / LS
    except (OSError, AttributeError, ValueError):
        return ()


def _installed(match):
    """InstallLocation of every installed program whose display name contains match (registry uninstall list)."""
    out = []
    try:
        import winreg
    except ImportError:
        return out
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for key in (r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',
                    r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'):
            try:
                with winreg.OpenKey(hive, key) as k:
                    for i in range(winreg.QueryInfoKey(k)[0]):
                        try:
                            with winreg.OpenKey(k, winreg.EnumKey(k, i)) as s:
                                if match.lower() in str(winreg.QueryValueEx(s, 'DisplayName')[0]).lower():
                                    loc = str(winreg.QueryValueEx(s, 'InstallLocation')[0])
                                    if loc and os.path.isdir(loc):
                                        out.append(loc)
                        except OSError:
                            continue
            except OSError:
                continue
    return out


def _newest(paths):
    paths = sorted({os.path.normpath(p) for p in paths if p and os.path.isfile(p)},
                   key=lambda p: (file_version(p), os.path.getmtime(p)), reverse=True)
    return paths[0] if paths else ''


def manual(key):
    """A program the user pointed to by hand ("Locate…" on the first-run screen), kept in config.json under 'manual'."""
    p = (read_config().get('manual') or {}).get(key) or ''
    return p if p and os.path.isfile(p) else ''


def locate(key, path):
    """Remember where the user says a program is. key: blender / painter / designer / zbrush. Raises ValueError when the file
    is not that program."""
    path = os.path.normpath(str(path or '').strip().strip('"'))
    name = os.path.basename(path).lower()
    if not os.path.isfile(path) or not name.endswith('.exe'):
        raise ValueError('Pick the program file (.exe).')
    if key == 'designer':                             # the material is rendered by sbsrender.exe, next to Designer
        path = path if name == 'sbsrender.exe' else os.path.join(os.path.dirname(path), 'sbsrender.exe')
        if not os.path.isfile(path):
            raise ValueError('sbsrender.exe is not in that folder; pick Substance 3D Designer or sbsrender.exe.')
    elif key == 'blender' and name != 'blender.exe':
        raise ValueError('Pick blender.exe.')
    elif key == 'painter' and 'painter' not in name:
        raise ValueError('Pick Adobe Substance 3D Painter.exe.')
    elif key == 'zbrush' and name != 'zbrush.exe':
        raise ValueError('Pick ZBrush.exe.')
    elif key not in ('blender', 'painter', 'designer', 'zbrush'):
        raise ValueError('unknown program')
    cfg = read_config()
    cfg['manual'] = dict(cfg.get('manual') or {}, **{key: path.replace('\\', '/')})
    os.makedirs(BASE, exist_ok=True)
    with open(CFG, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)


def find_painter():
    env = os.environ.get('PROP_PAINTER')
    if env and os.path.isfile(env):
        return env
    if manual('painter'):
        return manual('painter')
    dirs = _installed('Substance 3D Painter')
    for root in [os.path.join(PF, 'Adobe'), os.path.join(PF, 'Allegorithmic')] + STEAM:
        dirs += glob.glob(os.path.join(root, '*Substance 3D Painter*'))
    return _newest(e for d in dirs for e in glob.glob(os.path.join(d, '*Substance 3D Painter*.exe')))


def find_blender():
    env = os.environ.get('PROP_BLENDER')
    if env and os.path.isfile(env):
        return env
    if manual('blender'):
        return manual('blender')
    found = glob.glob(os.path.join(PF, 'Blender Foundation', 'Blender*', 'blender.exe'))
    found += [os.path.join(s, 'Blender', 'blender.exe') for s in STEAM]
    found += glob.glob(os.path.join(BASE, 'tools', 'blender-*-windows-x64', 'blender.exe'))   # "Install" puts it here
    return _newest(found) or shutil.which('blender') or ''


def find_sbsrender():
    env = os.environ.get('PROP_SBSRENDER')
    if env and os.path.isfile(env):
        return env
    if manual('designer'):
        return manual('designer')
    dirs = _installed('Substance 3D Designer') + [os.path.join(PF, 'Adobe', 'Adobe Substance 3D Designer')]
    for s in STEAM:
        dirs += glob.glob(os.path.join(s, '*Substance 3D Designer*'))
    return _newest(os.path.join(d, 'sbsrender.exe') for d in dirs)


def find_zbrush():
    """ZBrush 2024 or newer (Maxon's installer: Program Files/Maxon ZBrush <year>/ZBrush.exe)."""
    env = os.environ.get('PROP_ZBRUSH')
    if env and os.path.isfile(env):
        return env
    if manual('zbrush'):
        return manual('zbrush')
    dirs = _installed('ZBrush') + glob.glob(os.path.join(PF, 'Maxon ZBrush*')) + glob.glob(os.path.join(PF, 'Pixologic', 'ZBrush*'))
    exe = _newest(os.path.join(d, 'ZBrush.exe') for d in dirs)
    v = file_version(exe) if exe else ()
    return exe if exe and (not v or v[:1] >= ZBRUSH_MIN) else ''


def find_prism():
    roots = [os.environ.get('PRISM_ROOT') or ''] + sorted(glob.glob(os.path.join(PF, 'Prism Pipeline', 'v*')), reverse=True)
    roots += [r'C:\Program Files\Prism2', r'C:\Prism2']
    return next((r for r in roots if r and os.path.isfile(os.path.join(r, 'Scripts', 'PrismCore.py'))), '')


def prism_project_file(path):
    """The pipeline.json of a Prism project from what the user picked: the file itself, the project folder, its
    00_Pipeline folder, or any file inside 00_Pipeline. '' when it is not a Prism project."""
    p = os.path.normpath(str(path or '').strip().strip('"'))
    if not p or p == '.':
        return ''
    cands = [p] if p.lower().endswith('pipeline.json') else []
    d = p if os.path.isdir(p) else os.path.dirname(p)
    cands += [os.path.join(d, '00_Pipeline', 'pipeline.json'), os.path.join(d, 'pipeline.json')]
    if os.path.basename(d).lower() != '00_pipeline':
        cands.append(os.path.join(os.path.dirname(d), '00_Pipeline', 'pipeline.json'))
    return next((c for c in cands if os.path.basename(os.path.dirname(c)).lower() == '00_pipeline' and os.path.isfile(c)), '')


def find_prism_projects(timeout=8.0):
    """Prism projects on this computer's drives (the shared drive too): <drive>/<project>/00_Pipeline/pipeline.json,
    also one folder deeper (Google Drive: G:/My Drive/<project>, G:/Shared drives/<project>). Each drive is looked at in
    its own thread; a slow or sleeping network drive is given up after `timeout` seconds."""
    import string
    found, lock = [], threading.Lock()

    def look(root):
        pats = [os.path.join(root, '*', '00_Pipeline', 'pipeline.json'), os.path.join(root, '*', '*', '00_Pipeline', 'pipeline.json')]
        hits = [h for pat in pats for h in glob.glob(pat)]
        with lock:
            found.extend(hits)
    ts = []
    for letter in string.ascii_uppercase:
        root = letter + ':\\'
        if letter in 'AB' or not os.path.exists(root):
            continue
        t = threading.Thread(target=look, args=(root,), daemon=True)
        t.start()
        ts.append(t)
    end = time.time() + timeout
    for t in ts:
        t.join(max(0.0, end - time.time()))
    with lock:
        return sorted({os.path.normpath(h) for h in found if '$recycle' not in h.lower()})


def find_git():
    p = shutil.which('git') or shutil.which('bash')
    if p:
        return p
    for c in (os.path.join(PF, 'Git', 'cmd', 'git.exe'), os.path.join(PF86, 'Git', 'cmd', 'git.exe'),
              os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'Git', 'cmd', 'git.exe')):
        if os.path.isfile(c):
            return c
    return ''


def find_magick():
    """ImageMagick's magick.exe: on PATH, or in its install folder (Program Files/ImageMagick-<version>), which a program
    started before ImageMagick was installed does not have on its PATH yet."""
    p = shutil.which('magick')
    if p:
        return p
    dirs = _installed('ImageMagick') + glob.glob(os.path.join(PF, 'ImageMagick*'))
    return _newest(os.path.join(d, 'magick.exe') for d in dirs)


def magick_on_path():
    """Put ImageMagick's folder on this app's PATH when Windows has not (every `magick` the app and its runs start
    then finds it). Returns magick.exe or ''."""
    p = find_magick()
    if p and not shutil.which('magick'):
        os.environ['PATH'] = os.path.dirname(p) + os.pathsep + os.environ.get('PATH', '')
    return p


# ------------------------------------------------------------------ installing ImageMagick (free) from its own release
# "Install" on the setup screen: the newest Windows installer from ImageMagick's GitHub release (ImageMagick-<v>-Q16-HDRI-
# x64-dll.exe, what imagemagick.org recommends), checked against the SHA-256 GitHub gives for it, then run without
# questions; Windows asks once for permission (it installs for the whole computer). winget is not used: Windows LTSC
# and some company PCs do not have it.
MAGICK_API = 'https://api.github.com/repos/ImageMagick/ImageMagick/releases/latest'
MAGICK_DL = 'https://github.com/ImageMagick/ImageMagick/releases/download/'
MAGICK_ASSET = r'ImageMagick-[0-9.]+-[0-9]+-Q16-HDRI-x64-dll\.exe'
INSTALLS = {}                     # 'magick' -> {'state': running / failed / done, 'detail': ...}
INSTALL_LOCK = threading.Lock()


def _http(url, timeout=60):
    import urllib.request
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'MenaProp-setup',
                                                                       'Accept': 'application/vnd.github+json'}), timeout=timeout)


def magick_release():
    """{name, url, sha256, size, version} of the newest ImageMagick Windows installer. Raises ValueError."""
    import re
    try:
        with _http(MAGICK_API, 30) as r:
            d = json.load(r)
    except (OSError, ValueError) as e:
        raise ValueError('GitHub could not be reached (%s).' % e)
    for a in d.get('assets') or []:
        name, url, dg = str(a.get('name') or ''), str(a.get('browser_download_url') or ''), str(a.get('digest') or '')
        if re.fullmatch(MAGICK_ASSET, name):
            if not url.startswith(MAGICK_DL) or not re.fullmatch(r'sha256:[0-9a-f]{64}', dg):
                raise ValueError('The ImageMagick installer has no checksum on GitHub; use Get instead.')
            return {'name': name, 'url': url, 'sha256': dg[7:], 'size': int(a.get('size') or 0),
                    'version': str(d.get('tag_name') or '')}
    raise ValueError('The newest ImageMagick release has no Windows installer; use Get instead.')


def _download(rel, dst, progress, what='ImageMagick'):
    """Download rel['url'] to dst, checking its SHA-256. Raises ValueError."""
    import hashlib
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    part, h, got = dst + '.part', hashlib.sha256(), 0
    try:
        with _http(rel['url'], 120) as r, open(part, 'wb') as f:
            for chunk in iter(lambda: r.read(1 << 20), b''):
                f.write(chunk)
                h.update(chunk)
                got += len(chunk)
                if rel['size']:
                    progress('Downloading %s %s… %d%%' % (what, rel['version'], got * 100 // rel['size']))
    except OSError as e:
        raise ValueError('The download stopped (%s).' % e)
    if rel['sha256'] and h.hexdigest() != rel['sha256']:          # (Prism has no checksum: its signature is checked)
        os.remove(part)
        raise ValueError('The download is not the file %s lists (checksum differs); nothing was used.' % what)
    os.replace(part, dst)


def _signed_by_imagemagick(exe):
    """True when Windows says the file's signature is valid and it is ImageMagick Studio's."""
    return _signed_by(exe, 'ImageMagick Studio LLC')


def _run_elevated(exe, args, timeout_ms=900000, verb='runas', show=False):
    """Run exe with administrator rights (Windows asks the user) and wait. Returns its exit code; None when the user said
    no to Windows' question."""
    from ctypes import wintypes

    class SEI(ctypes.Structure):
        _fields_ = [('cbSize', wintypes.DWORD), ('fMask', ctypes.c_ulong), ('hwnd', wintypes.HWND),
                    ('lpVerb', wintypes.LPCWSTR), ('lpFile', wintypes.LPCWSTR), ('lpParameters', wintypes.LPCWSTR),
                    ('lpDirectory', wintypes.LPCWSTR), ('nShow', ctypes.c_int), ('hInstApp', wintypes.HINSTANCE),
                    ('lpIDList', ctypes.c_void_p), ('lpClass', wintypes.LPCWSTR), ('hkeyClass', wintypes.HKEY),
                    ('dwHotKey', wintypes.DWORD), ('hIconOrMonitor', wintypes.HANDLE), ('hProcess', wintypes.HANDLE)]
    shell32, k32 = ctypes.WinDLL('shell32', use_last_error=True), ctypes.WinDLL('kernel32', use_last_error=True)
    shell32.ShellExecuteExW.argtypes, shell32.ShellExecuteExW.restype = [ctypes.POINTER(SEI)], wintypes.BOOL
    k32.WaitForSingleObject.argtypes, k32.WaitForSingleObject.restype = [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD
    k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    ctypes.windll.ole32.CoInitializeEx(None, 2)              # ShellExecuteEx wants COM on its thread (apartment)
    sei = SEI(cbSize=ctypes.sizeof(SEI), fMask=0x40 | 0x100, lpVerb=verb, lpFile=exe, lpParameters=args,
              nShow=1 if show else 0)                        # SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC; hidden unless show
    if not shell32.ShellExecuteExW(ctypes.byref(sei)):
        if ctypes.get_last_error() == 1223:                 # ERROR_CANCELLED: "No" on Windows' question
            return None
        raise ValueError('The installer could not be started (Windows error %d).' % ctypes.get_last_error())
    try:
        if k32.WaitForSingleObject(sei.hProcess, timeout_ms) != 0:
            raise ValueError('The installer did not finish in %d minutes.' % (timeout_ms // 60000))
        code = wintypes.DWORD()
        k32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
        return code.value
    finally:
        k32.CloseHandle(sei.hProcess)


def _start_install(key, first, job, cleanup=()):
    """Run job(say) in the background once at a time; INSTALLS[key] says how it goes for the setup screen. job returns
    nothing (done) or calls say(text, 'failed'). Files in cleanup (a list job may fill) are removed afterwards."""
    with INSTALL_LOCK:
        if (INSTALLS.get(key) or {}).get('state') == 'running':
            return
        INSTALLS[key] = {'state': 'running', 'detail': first}

    def say(text, state='running'):
        INSTALLS[key] = {'state': state, 'detail': text}

    def work():
        files = list(cleanup)
        try:
            job(say, files)
            if INSTALLS[key]['state'] == 'running':
                say('Installed', 'done')
        except ValueError as e:
            say(str(e), 'failed')
        except Exception as e:  # noqa: BLE001 - the screen must not stay on "Installing" forever
            say('The install failed: %s' % e, 'failed')
        finally:
            for p in files:
                for q in (p, p + '.part'):
                    if q and os.path.isfile(q):
                        try:
                            os.remove(q)
                        except OSError:
                            pass
    threading.Thread(target=work, daemon=True).start()


def install_magick():
    """Start installing ImageMagick in the background (the setup screen shows how it goes, from INSTALLS['magick'])."""
    def job(say, files):
        rel = magick_release()
        exe = os.path.join(BASE, 'downloads', rel['name'])
        files.append(exe)
        _download(rel, exe, say)
        if not _signed_by_imagemagick(exe):
            return say('The downloaded installer is not signed by ImageMagick; nothing was run. Use Get instead.', 'failed')
        say('Installing ImageMagick %s… Windows asks once for permission.' % rel['version'])
        code = _run_elevated(exe, '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-')
        if code is None:
            return say('Windows was not allowed to install it. Press Install again and answer Yes.', 'failed')
        if code != 0:
            return say('The ImageMagick installer stopped (code %d). Try again, or use Get.' % code, 'failed')
        if not magick_on_path():
            return say('ImageMagick was installed, but magick.exe was not found. Check again, or use Get.', 'failed')
    _start_install('magick', 'Looking for the newest ImageMagick…', job)


# ------------------------------------------------------------------ Prism Pipeline: is there a newer one, and updating it
# The installed version is PrismCore.py's own (self.version = "v2.1.4.3"; the folder name keeps only v2.1.4). The newest
# Windows version is the file name Prism's "latest installer" link points to (it redirects to Prism_v2.1.4.3.exe), read
# without downloading; GitHub's newest release tag is the fallback. "Update" downloads that official installer, checks
# that Windows sees a valid Prism Software GmbH signature, and opens it: the user goes through Prism's own installer.
PRISM_LATEST = 'https://service.prism-pipeline.com/api/service/links/installer/latest'
PRISM_GITHUB = 'https://api.github.com/repos/PrismPipeline/Prism/releases/latest'
PRISM_TESTED = '2.1.4.3'          # the Prism version MenaProp's publishing and the Unity package are made with
PRISM_STATE = {'t': 0, 'data': None, 'busy': False}


def vtuple(v):
    import re
    return tuple(int(x) for x in re.findall(r'\d+', str(v or ''))[:4])


def prism_installed_version(root=None):
    import re
    root = root or find_prism()
    try:
        with open(os.path.join(root, 'Scripts', 'PrismCore.py'), encoding='utf-8', errors='replace') as f:
            m = re.search(r'self\.version\s*=\s*["\']v?([\d.]+)["\']', f.read())
        return m.group(1) if m else ''
    except (OSError, TypeError):
        return ''


def prism_latest_version():
    """(version, where it came from). Raises ValueError when neither source answers."""
    import re
    import urllib.request

    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    try:
        r = urllib.request.build_opener(Stay).open(urllib.request.Request(PRISM_LATEST, headers={'User-Agent': 'MenaProp-setup'}), timeout=20)
        loc = r.headers.get('Location') or ''
    except urllib.error.HTTPError as e:                      # the 302 itself comes here with the redirect refused
        loc = e.headers.get('Location') or ''
    except OSError:
        loc = ''
    m = re.search(r'Prism_v([\d.]+?)\.exe', loc)
    if m:
        return m.group(1), 'installer'
    try:
        with _http(PRISM_GITHUB, 20) as r:
            tag = str(json.load(r).get('tag_name') or '')
        if re.fullmatch(r'v?[\d.]+', tag):
            return tag.lstrip('v'), 'github'
    except (OSError, ValueError):
        pass
    raise ValueError('The newest Prism version could not be read (no internet?).')


def prism_update_state(force=False):
    """{installed, latest, available, tested, untested} or None before the first answer. Read again in the background
    every 6 hours (or when forced)."""
    if not PRISM_STATE['busy'] and (force or time.time() - PRISM_STATE['t'] > 6 * 3600):
        PRISM_STATE['busy'] = True

        def work():
            try:
                inst = prism_installed_version()
                latest, src = prism_latest_version() if inst else ('', '')
                PRISM_STATE['data'] = {'installed': inst, 'latest': latest, 'source': src, 'tested': PRISM_TESTED,
                                       'available': bool(inst and latest and vtuple(latest) > vtuple(inst)),
                                       'untested': bool(latest and vtuple(latest) > vtuple(PRISM_TESTED))}
            except ValueError as e:
                PRISM_STATE['data'] = dict(PRISM_STATE['data'] or {}, error=str(e))
            finally:
                PRISM_STATE.update(t=time.time(), busy=False)
        threading.Thread(target=work, daemon=True).start()
    return PRISM_STATE['data']


def _signed_by(exe, org):
    """True when Windows says the file's signature is valid and its owner is org (O=... in the certificate)."""
    try:
        p = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command',
                            '$s = Get-AuthenticodeSignature -LiteralPath $env:MP_SIGNED; "$($s.Status)|$($s.SignerCertificate.Subject)"'],
                           capture_output=True, text=True, timeout=60, creationflags=NOWIN, stdin=subprocess.DEVNULL,
                           env=dict(os.environ, MP_SIGNED=exe))
    except (OSError, subprocess.TimeoutExpired):
        return False
    status, _, subject = p.stdout.strip().partition('|')
    return status == 'Valid' and ('O=%s,' % org) in subject + ','


def install_prism():
    """Download the newest official Prism installer, check its signature, open it (Prism's own windows; Windows asks
    for permission) and wait for it; then the installed version is read again."""
    def job(say, files):
        latest, _ = prism_latest_version()
        name = 'Prism_v%s.exe' % latest
        exe = os.path.join(BASE, 'downloads', name)
        files.append(exe)
        size = 0
        try:
            with _http(PRISM_LATEST, 30) as r:                 # only the size, for the progress
                size = int(r.headers.get('Content-Length') or 0)
        except (OSError, ValueError):
            pass
        _download({'url': PRISM_LATEST, 'size': size, 'version': latest, 'sha256': None}, exe, say, 'Prism')
        if not _signed_by(exe, 'Prism Software GmbH'):
            return say('The downloaded installer is not signed by Prism Software; nothing was run. Use Get instead.', 'failed')
        say('The Prism %s installer is open: close Prism, Unity and the DCC apps, then follow it. Windows asks once for permission.' % latest)
        code = _run_elevated(exe, '', timeout_ms=3600000, verb='open', show=True)
        if code is None:
            return say('Windows was not allowed to start the installer. Press Update again and answer Yes.', 'failed')
        now = prism_installed_version()
        prism_update_state(force=True)
        if vtuple(now) < vtuple(latest):
            return say('The installer closed; Prism is still %s. Run Update again, or use Get.' % (now or 'not found'), 'failed')
    _start_install('prism', 'Looking for the newest Prism…', job)


# ------------------------------------------------------------------ installing Blender (free), the portable zip
# "Install" for Blender: the newest patch of the series this app is made and tested with (BLENDER_SERIES), the official
# portable zip from download.blender.org, checked against the SHA-256 in Blender's own .sha256 file for that release,
# unpacked into %LOCALAPPDATA%/PropPipeline/tools/ (no administrator rights, nothing else on the computer changes).
# About 400 MB to download and 1.2 GB on disk.
BLENDER_SERIES = '5.2'
BLENDER_DL = 'https://download.blender.org/release/Blender%s/'
TOOLS = os.path.join(BASE, 'tools')


def blender_release(series=BLENDER_SERIES):
    """{name, url, sha256, size, version} of the newest Windows zip of the series. Raises ValueError."""
    import re
    base = BLENDER_DL % series
    try:
        with _http(base, 30) as r:
            page = r.read().decode('utf-8', 'replace')
    except OSError as e:
        raise ValueError('download.blender.org could not be reached (%s).' % e)
    vs = sorted({tuple(int(x) for x in m.split('.')) for m in re.findall(r'blender-(%s\.\d+)-windows-x64\.zip' % re.escape(series), page)})
    if not vs:
        raise ValueError('No Blender %s for Windows was found; use Get instead.' % series)
    v = '.'.join(str(x) for x in vs[-1])
    name = 'blender-%s-windows-x64.zip' % v
    try:
        with _http(base + 'blender-%s.sha256' % v, 30) as r:
            sums = r.read().decode('utf-8', 'replace')
    except OSError as e:
        raise ValueError('Blender\'s checksum file could not be read (%s).' % e)
    m = re.search(r'^([0-9a-f]{64})\s+\*?%s\s*$' % re.escape(name), sums, re.M)
    if not m:
        raise ValueError('Blender %s has no checksum for the Windows zip; use Get instead.' % v)
    size = 0
    try:
        with _http(base + name, 30) as r:                      # only the size, for the progress
            size = int(r.headers.get('Content-Length') or 0)
    except (OSError, ValueError):
        pass
    return {'name': name, 'url': base + name, 'sha256': m.group(1), 'size': size, 'version': v}


def install_blender(root):
    """Start installing Blender (portable, into PropPipeline/tools) in the background; then the config is written again."""
    def job(say, files):
        import zipfile
        rel = blender_release()
        zp = os.path.join(BASE, 'downloads', rel['name'])
        files.append(zp)
        _download(rel, zp, say, 'Blender')
        say('Unpacking Blender %s…' % rel['version'])
        os.makedirs(TOOLS, exist_ok=True)
        tmp = os.path.join(TOOLS, '_unpack')
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            with zipfile.ZipFile(zp) as z:
                z.extractall(tmp)                               # zipfile drops absolute and .. paths
        except (OSError, zipfile.BadZipFile) as e:
            raise ValueError('The Blender zip could not be unpacked (%s).' % e)
        top = rel['name'][:-4]
        if not os.path.isfile(os.path.join(tmp, top, 'blender.exe')):
            shutil.rmtree(tmp, ignore_errors=True)
            raise ValueError('blender.exe is not in the zip; use Get instead.')
        dst = os.path.join(TOOLS, top)
        shutil.rmtree(dst, ignore_errors=True)
        os.replace(os.path.join(tmp, top), dst)
        shutil.rmtree(tmp, ignore_errors=True)
        write_config(root)
        if not os.path.isfile(read_config().get('blender') or ''):
            return say('Blender was unpacked, but the app does not find it. Use Locate… and pick %s.' % os.path.join(dst, 'blender.exe'), 'failed')
    _start_install('blender', 'Looking for Blender %s…' % BLENDER_SERIES, job)


def find_agy():
    """Antigravity's command line (agy.exe): the helper the chat's Claude may hand long, mechanical work to."""
    p = shutil.which('agy')
    if p:
        return p
    p = os.path.join(os.environ.get('USERPROFILE', ''), '.gemini', 'bin', 'agy.exe')
    return p if os.path.isfile(p) else ''


AGY_USAGE = {'t': 0, 'data': None, 'busy': False}


def agy_quota(agy=None, max_age=600):
    """Gemini's quota in Antigravity ('agy usage'): {'gemini': lowest % left of the 5-hour and weekly limits, 'reset':
    when the empty one comes back}, or None before the first answer. Read in the background, at most every 10 minutes,
    so a chat turn never waits for it."""
    agy = agy or find_agy()
    if agy and not AGY_USAGE['busy'] and time.time() - AGY_USAGE['t'] > max_age:
        AGY_USAGE['busy'] = True

        def work():
            try:
                p = subprocess.run([agy, 'usage'], capture_output=True, text=True, encoding='utf-8', errors='replace',
                                   timeout=60, creationflags=NOWIN, stdin=subprocess.DEVNULL)
                AGY_USAGE['data'] = agy_usage_parse(p.stdout)
            except (OSError, subprocess.SubprocessError):
                pass
            finally:
                AGY_USAGE.update(t=time.time(), busy=False)
        threading.Thread(target=work, daemon=True).start()
    return AGY_USAGE['data']


def agy_usage_parse(text):
    """'Gemini Models<TAB>Five Hour Limit Remaining<TAB>37%<TAB>2026-12-07T01:49:01Z' lines -> {'gemini', 'reset'}."""
    import re
    left, reset = None, ''
    for line in (text or '').splitlines():
        parts = [x.strip() for x in line.split('\t')]
        if len(parts) >= 3 and parts[0].lower().startswith('gemini'):
            m = re.match(r'(\d+(?:\.\d+)?)\s*%', parts[2])
            if m and (left is None or float(m.group(1)) < left):
                left, reset = float(m.group(1)), parts[3] if len(parts) > 3 else ''
    return {'gemini': left, 'reset': reset} if left is not None else None


def find_claude():
    for name in ('claude', 'claude.exe', 'claude.cmd'):
        p = shutil.which(name)
        if p:
            return p
    local = os.path.join(os.environ.get('USERPROFILE', ''), '.local', 'bin', 'claude.exe')
    return local if os.path.isfile(local) else ''


# ------------------------------------------------------------------ per-machine config
def read_config():
    try:
        with open(CFG, encoding='utf-8-sig') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def documents():
    try:
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:     # CSIDL_PERSONAL
            return buf.value
    except (OSError, AttributeError):
        pass
    return os.path.join(os.path.expanduser('~'), 'Documents')


def write_config(root):
    """Find the programs again and write config.json. Folders an earlier setup (or the user) chose are kept.
    root = the package folder (run_prop.py, substance/). Returns the config."""
    old = read_config()
    fwd = lambda p: (p or '').replace('\\', '/')          # noqa: E731
    base = os.path.join(documents(), 'MenaProp')
    inbox, runs = old.get('inbox') or os.path.join(base, 'inbox'), old.get('runs') or os.path.join(base, 'runs')
    for d in (inbox, runs):
        os.makedirs(d, exist_ok=True)
    painter = find_painter()
    startup = os.path.join(documents(), 'Adobe', 'Adobe Substance 3D Painter', 'python', 'startup')
    cfg = {'inbox': fwd(inbox), 'runs': fwd(runs), 'painter': fwd(painter),
           'painter_version': '.'.join(str(n) for n in file_version(painter)[:3]) if painter else '',
           'blender': fwd(find_blender()), 'sbsrender': fwd(find_sbsrender()), 'zbrush': fwd(find_zbrush()),
           'startup': fwd(startup),
           'package': fwd(root), 'machine': os.environ.get('COMPUTERNAME', ''),
           'written': time.strftime('%Y-%m-%d %H:%M')}
    for k in ('artifact_slug', 'artifact_url', 'doc_url', 'repo_url', 'manual'):       # kept: set by hand / by Locate
        if old.get(k):
            cfg[k] = old[k]
    os.makedirs(BASE, exist_ok=True)
    tmp = CFG + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, CFG)
    install_hook(root, cfg)
    return cfg


def install_hook(root, cfg):
    """Copy the unattended-job hook into Painter's startup folder (it does nothing unless the app starts Painter).
    The folder exists only after Painter was started once. Returns True when the hook is in place."""
    src, dst = os.path.join(root, 'substance', 'prop_job_hook.py'), cfg.get('startup') or ''
    if not (os.path.isfile(src) and os.path.isdir(dst)):
        return False
    try:
        shutil.copyfile(src, os.path.join(dst, 'prop_job_hook.py'))
        return True
    except OSError:
        return False


# ------------------------------------------------------------------ Claude Code: sign-in and Tripo
SLOW = {'claude': None, 'tripo': None, 't': 0, 'busy': False}
SLOW_LOCK = threading.Lock()


def _claude(args, timeout=60):
    exe = find_claude()
    if not exe:
        return None
    try:
        return subprocess.run([exe] + args, capture_output=True, text=True, timeout=timeout, encoding='utf-8',
                              errors='replace', creationflags=NOWIN, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None


def claude_signed_in():
    """'missing' (no Claude Code), 'signed-out', 'api-key' (signed in, but not with a claude.ai subscription), 'ready'."""
    if not find_claude():
        return 'missing'
    p = _claude(['auth', 'status'], 30)
    try:
        d = json.loads(p.stdout) if p else {}
    except ValueError:
        d = {}
    if not d.get('loggedIn'):
        return 'signed-out'
    return 'ready' if d.get('authMethod') == 'claude.ai' else 'api-key'


def tripo_state():
    """'no-claude', 'missing' (not added to Claude Code), 'needs-login', 'connected', 'unknown'."""
    if not find_claude():
        return 'no-claude'
    p = _claude(['mcp', 'list'], 90)
    if p is None:
        return 'unknown'
    try:                                       # every server of this user, so the chats can leave out the ones they
        import chat                            # do not need (chat.mcp_denied), also those that connect late
        chat.mcp_seen_add(chat.mcp_list_names(p.stdout))
    except Exception:  # noqa: BLE001  a check of Tripo must not fail on this
        pass
    line = next((l for l in p.stdout.splitlines() if l.lower().startswith('tripo')), '')
    return 'connected' if 'Connected' in line or '✓' in line or '√' in line else ('needs-login' if line else 'missing')


def refresh_slow(force=False, wait=False):
    """Check Claude sign-in and Tripo in the background (at most once a minute unless forced)."""
    def work():
        try:
            c = claude_signed_in()
            t = tripo_state() if c != 'missing' else 'no-claude'
            SLOW.update(claude=c, tripo=t, t=time.time())
        finally:
            SLOW['busy'] = False
    with SLOW_LOCK:
        if SLOW['busy'] or (not force and SLOW['claude'] is not None and time.time() - SLOW['t'] < 60):
            return
        SLOW['busy'] = True
    if wait:
        work()
    else:
        threading.Thread(target=work, daemon=True).start()


def claude_login():
    """Start Claude Code's sign-in (it opens the browser). Runs hidden in the background; the checklist polls."""
    exe = find_claude()
    if not exe:
        raise ValueError('Claude Code is not installed yet.')
    subprocess.Popen([exe, 'auth', 'login', '--claudeai'], creationflags=NOWIN, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def tripo_connect():
    """Add Tripo to Claude Code (once) and start its sign-in in the browser."""
    exe = find_claude()
    if not exe:
        raise ValueError('Claude Code is not installed yet.')
    if tripo_state() == 'missing':
        p = _claude(['mcp', 'add', '--transport', 'http', '--scope', 'user', 'tripo', TRIPO_URL], 60)
        if p is None or p.returncode != 0:
            raise ValueError('Tripo could not be added to Claude Code: %s' % ((p.stderr or p.stdout).strip()[-200:] if p else 'no answer'))
    subprocess.Popen([exe, 'mcp', 'login', 'tripo'], creationflags=NOWIN, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ------------------------------------------------------------------ the checklist
def _row(rid, name, state, detail, actions=(), why=''):
    return {'id': rid, 'name': name, 'state': state, 'detail': detail, 'why': why, 'actions': list(actions)}


def _act(aid, label, primary=False):
    return {'id': aid, 'label': label, 'primary': primary}


def checklist(root, hunyuan_ready, unity, higgsfield, skipped, prism_project=''):
    """The first-run rows. state: ready / missing / checking; optional rows: ready / off (not set up) / later."""
    cfg = read_config()
    if not cfg.get('runs') or 'sbsrender' not in cfg or 'zbrush' not in cfg:   # first start, or an older config
        cfg = write_config(root)
    refresh_slow()
    ok = lambda p: bool(p and os.path.isfile(p))          # noqa: E731
    get = lambda rid, label: ([_act('locate:' + rid, 'Locate…', True)] if rid in ('blender', 'painter', 'designer') else []) + [
        _act('link:' + rid, 'Get' if rid in ('blender', 'painter', 'designer') else label, rid not in ('blender', 'painter', 'designer'))]     # noqa: E731
    req = []
    b, inst = cfg.get('blender'), INSTALLS.get('blender') or {}
    why = 'Low-poly, colour bake, renders'
    if ok(b):
        req.append(_row('blender', 'Blender', 'ready', os.path.basename(os.path.dirname(b)), [], why))
    elif inst.get('state') == 'running':
        req.append(_row('blender', 'Blender', 'installing', inst.get('detail') or 'Installing…', [], why))
    else:
        req.append(_row('blender', 'Blender', 'missing', inst.get('detail') if inst.get('state') == 'failed' else
                        'Free. Install downloads Blender %s from blender.org into the app\'s folder (about 400 MB, no '
                        'administrator rights).' % BLENDER_SERIES,
                        [_act('install:blender', 'Install', True), _act('locate:blender', 'Locate…'), _act('link:blender', 'Get')], why))
        req[-1]['error'] = inst.get('state') == 'failed'
    p = cfg.get('painter')
    hook = os.path.isfile(os.path.join(cfg.get('startup') or '', 'prop_job_hook.py'))
    if not ok(p):
        req.append(_row('painter', 'Substance 3D Painter', 'missing', 'Paid Adobe app. Install it and start it once.',
                        get('painter', 'Get Painter'), 'Bakes the detail onto the low-poly'))
    elif not hook:
        req.append(_row('painter', 'Substance 3D Painter', 'missing', 'Found. Start Painter once and close it, then check again.',
                        [_act('recheck', 'Check again', True)], 'Bakes the detail onto the low-poly'))
    else:
        req.append(_row('painter', 'Substance 3D Painter', 'ready', cfg.get('painter_version') or 'Found', [],
                        'Bakes the detail onto the low-poly'))
    s = cfg.get('sbsrender')
    req.append(_row('designer', 'Substance 3D Designer', 'ready' if ok(s) else 'missing',
                    'Found' if ok(s) else 'Paid Adobe app. Install it, then check again.',
                    [] if ok(s) else get('designer', 'Get Designer'), 'Builds the material'))
    m, inst = magick_on_path(), INSTALLS.get('magick') or {}
    why = 'Packs the texture maps'
    if m:
        req.append(_row('magick', 'ImageMagick', 'ready', 'Found', [], why))
    elif inst.get('state') == 'running':
        req.append(_row('magick', 'ImageMagick', 'installing', inst.get('detail') or 'Installing…', [], why))
    else:
        req.append(_row('magick', 'ImageMagick', 'missing',
                        inst.get('detail') if inst.get('state') == 'failed' else
                        'Free. Install downloads it from ImageMagick\'s GitHub and installs it (Windows asks once).',
                        [_act('install:magick', 'Install', True), _act('link:magick', 'Get')], why))
        req[-1]['error'] = inst.get('state') == 'failed'
    c = SLOW['claude']
    if c is None:
        req.append(_row('claude', 'Claude sign-in', 'checking', 'Checking…', [], 'Runs the chat and the model step'))
    elif c == 'missing':
        req.append(_row('claude', 'Claude sign-in', 'missing', 'Claude Code is not installed.',
                        get('claude', 'Get Claude Code'), 'Runs the chat and the model step'))
    elif c == 'ready':
        git = find_git()                           # Claude Code on Windows runs its commands through Git Bash
        req.append(_row('claude', 'Claude sign-in', 'ready', 'Signed in with your claude.ai plan' +
                        ('' if git else ' · Git for Windows was not found; Claude Code may need it'),
                        [] if git else [_act('link:git', 'Get Git')], 'Runs the chat and the model step'))
    else:
        req.append(_row('claude', 'Claude sign-in', 'missing',
                        'Sign in with a claude.ai plan.' if c == 'signed-out' else 'Signed in with an API key; a claude.ai plan is needed.',
                        [_act('claude-login', 'Sign in', True)],
                        'Runs the chat and the model step'))
    t = SLOW['tripo']
    why = 'Makes the 3D model from your image (paid per model)'
    if hunyuan_ready or t == 'connected':
        req.append(_row('generator', 'Model generator', 'ready',
                        ' + '.join(n for n, on in (('Tripo', t == 'connected'), ('Hunyuan 3D', hunyuan_ready)) if on), [], why))
    elif t is None:
        req.append(_row('generator', 'Model generator', 'checking', 'Checking…', [], why))
    else:
        acts = [] if t == 'no-claude' else [_act('tripo-connect', 'Connect Tripo', True)]
        req.append(_row('generator', 'Model generator', 'missing',
                        'Tripo needs Claude sign-in first, or use a Hunyuan key.' if t == 'no-claude' else
                        'Connect your Tripo account, or use a Hunyuan key.',
                        acts + [_act('hunyuan-key', 'Hunyuan key')], why))
    opt = []
    # Prism: installed, and the team's project picked (its pipeline.json, usually on the shared drive)
    pr, pp = find_prism(), prism_project if prism_project and os.path.isfile(prism_project) else ''
    later = 'later' if 'prism' in skipped else 'off'
    if not pr:
        opt.append(_row('prism', 'Prism', later, 'Publishes props to a team project.',
                        [_act('link:prism', 'Get Prism', True), _act('later:prism', 'Later')], 'Team library'))
    elif not pp:
        opt.append(_row('prism', 'Prism', later, 'Found (%s). Pick the team\'s Prism project.' % os.path.basename(pr),
                        [_act('prism-pick', 'Pick project…', True), _act('later:prism', 'Later')], 'Team library'))
    else:
        opt.append(_row('prism', 'Prism', 'ready', os.path.basename(os.path.dirname(os.path.dirname(pp))),
                        [_act('prism-pick', 'Change project…')], 'Team library'))
    if pr:                                     # a newer Prism: say so on its row, with Update
        up, inst = prism_update_state() or {}, INSTALLS.get('prism') or {}
        row = opt[-1]
        if inst.get('state') == 'running':
            row['detail'] = inst.get('detail') or 'Updating Prism…'
            row['actions'], row['busy'] = [], True
        elif inst.get('state') == 'failed':
            row['detail'], row['error'] = 'Prism update: ' + (inst.get('detail') or 'it stopped.'), True
            row['actions'] = [_act('install:prism', 'Update Prism', True), _act('link:prism', 'Get')] + row['actions']
        elif up.get('available'):
            row['detail'] = 'Prism v%s is out (this computer has v%s)%s · %s' % (
                up['latest'], up['installed'], '; not tried with MenaProp yet' if up.get('untested') else '', row['detail'])
            row['actions'] = [_act('install:prism', 'Update Prism', True)] + row['actions']
    opt.append(_row('unity', 'Unity', 'ready' if unity.get('ok') else ('later' if 'unity' in skipped else 'off'),
                    unity.get('project') if unity.get('ok') else 'Point to your Unity project folder.',
                    [] if unity.get('ok') else [_act('unity-pick', 'Connect', True), _act('later:unity', 'Later')],
                    'Imports published props'))
    opt.append(_row('higgsfield', 'Higgsfield', 'ready' if higgsfield else ('later' if 'higgsfield' in skipped else 'off'),
                    'Connected' if higgsfield else 'Pick concept images from your Higgsfield projects.',
                    [] if higgsfield else [_act('higgsfield', 'Connect', True), _act('later:higgsfield', 'Later')],
                    'Concept images'))
    z = cfg.get('zbrush')
    opt.append(_row('zbrush', 'ZBrush', 'ready' if ok(z) else ('later' if 'zbrush' in skipped else 'off'),
                    '.'.join(str(n) for n in file_version(z)[:3]) or 'Found' if ok(z) else 'Quad low-poly candidates (ZRemesher). 2024 or newer.',
                    [] if ok(z) else [_act('locate:zbrush', 'Locate…', True), _act('link:zbrush', 'Get ZBrush'), _act('later:zbrush', 'Later')],
                    'Quad low-poly'))
    return {'required': req, 'optional': opt, 'ready': all(r['state'] == 'ready' for r in req),
            'checking': any(r['state'] == 'checking' for r in req)}
