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


def find_git():
    p = shutil.which('git') or shutil.which('bash')
    if p:
        return p
    for c in (os.path.join(PF, 'Git', 'cmd', 'git.exe'), os.path.join(PF86, 'Git', 'cmd', 'git.exe'),
              os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'Git', 'cmd', 'git.exe')):
        if os.path.isfile(c):
            return c
    return ''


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


def checklist(root, hunyuan_ready, unity, higgsfield, skipped):
    """The first-run rows. state: ready / missing / checking; optional rows: ready / off (not set up) / later."""
    cfg = read_config()
    if not cfg.get('runs') or 'sbsrender' not in cfg or 'zbrush' not in cfg:   # first start, or an older config
        cfg = write_config(root)
    refresh_slow()
    ok = lambda p: bool(p and os.path.isfile(p))          # noqa: E731
    get = lambda rid, label: ([_act('locate:' + rid, 'Locate…', True)] if rid in ('blender', 'painter', 'designer') else []) + [
        _act('link:' + rid, 'Get' if rid in ('blender', 'painter', 'designer') else label, rid not in ('blender', 'painter', 'designer'))]     # noqa: E731
    req = []
    b = cfg.get('blender')
    req.append(_row('blender', 'Blender', 'ready' if ok(b) else 'missing',
                    os.path.basename(os.path.dirname(b)) if ok(b) else 'Free. Install it, then check again.',
                    [] if ok(b) else get('blender', 'Get Blender'), 'Low-poly, colour bake, renders'))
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
    m = shutil.which('magick')
    req.append(_row('magick', 'ImageMagick', 'ready' if m else 'missing',
                    'Found' if m else 'Free. Install it, then check again.',
                    [] if m else [_act('link:magick', 'Get', True)], 'Packs the texture maps'))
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
    pr = find_prism()
    opt.append(_row('prism', 'Prism', 'ready' if pr else ('later' if 'prism' in skipped else 'off'),
                    os.path.basename(pr) if pr else 'Publishes props to a team project.',
                    [] if pr else [_act('link:prism', 'Get Prism', True), _act('later:prism', 'Later')], 'Team library'))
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
