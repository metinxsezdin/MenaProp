# MenaProp app: the whole pipeline from one window (2026-12-05).
#   python -I app/server.py            (MenaProp.cmd does this) -> opens the app window
# A small local web server (127.0.0.1 only, standard library only) plus a page shown in an Edge app window.
# Jobs: image in -> Tripo (Claude Code, headless, app/tripo_agent.py) -> run_prop.py (align, Painter bake, render)
# -> results in the window. One job runs at a time (Painter runs one project at a time); the rest wait in the queue.
# State lives in %LOCALAPPDATA%/PropPipeline/app/jobs.json; outputs in <runs>/<name>_tripo/ as before.
import base64
import glob
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
FROZEN = bool(getattr(sys, 'frozen', False))      # running as MenaProp.exe (PyInstaller)


def find_root():
    """The MenaProp package folder (run_prop.py, tripo/, substance/, designer/). Next to or above the exe."""
    if os.environ.get('PROP_ROOT') and os.path.isfile(os.path.join(os.environ['PROP_ROOT'], 'run_prop.py')):
        return os.environ['PROP_ROOT']
    d = os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else os.path.dirname(HERE)
    for _ in range(5):
        if os.path.isfile(os.path.join(d, 'run_prop.py')):
            return d
        d = os.path.dirname(d)
    raise SystemExit('MenaProp folder not found (run_prop.py). MenaProp.exe must be inside the MenaProp folder.')


ROOT = find_root()
RES = os.path.join(getattr(sys, '_MEIPASS', ''), 'app') if FROZEN else HERE   # index.html + vendor/
sys.path.insert(0, HERE)
sys.path.insert(1, ROOT)
import tripo_agent  # noqa: E402
import chat  # noqa: E402
import hunyuan3d  # noqa: E402
import higgsfield_mcp  # noqa: E402
from run_prop import MATERIAL_PARAMS, material_values  # noqa: E402

APP_DIR = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'PropPipeline', 'app')
CFG = os.path.join(os.path.dirname(APP_DIR), 'config.json')
JOBS_FILE = os.path.join(APP_DIR, 'jobs.json')
INSTANCE = os.path.join(APP_DIR, 'instance.json')
PORTS = range(8765, 8785)
TOKEN = secrets.token_urlsafe(24)
VERSION = open(os.path.join(ROOT, 'VERSION'), encoding='utf-8').read().strip() if os.path.isfile(os.path.join(ROOT, 'VERSION')) else '?'
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

LOCK = threading.RLock()
WAKE = threading.Event()
JOBS = []                 # newest first
PROCS = {}                # job id -> running subprocess
STATUS = {'tripo': None, 'checked': 0}


# ------------------------------------------------------------------ state
def now_ms():
    return int(time.time() * 1000)


def load_jobs():
    global JOBS
    try:
        with open(JOBS_FILE, encoding='utf-8') as f:
            JOBS = json.load(f)
    except (OSError, ValueError):
        JOBS = []
    for j in JOBS:                         # the app was closed mid-job: that run is gone
        j.pop('chat_thinking', None)
        if j['status'] in ('tripo', 'pipeline'):
            j.update(status='failed', error='The app was closed while the job was running. Use "Continue where it stopped" to go on.')


def save_jobs():
    with LOCK:
        os.makedirs(APP_DIR, exist_ok=True)
        tmp = JOBS_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(JOBS, f, ensure_ascii=False, indent=1)
        os.replace(tmp, JOBS_FILE)


def job(jid):
    return next((j for j in JOBS if j['id'] == jid), None)


def update(j, **kw):
    with LOCK:
        j.update(kw)
        j['updated'] = now_ms()
        save_jobs()


def log(j, line):
    with LOCK:
        j.setdefault('log', []).append(time.strftime('%H:%M:%S ') + line)
        j['log'] = j['log'][-300:]
        j['updated'] = now_ms()
    save_jobs()


def config():
    try:
        with open(CFG, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(ROOT, 'install.ps1')],
                       check=False, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        with open(CFG, encoding='utf-8') as f:
            return json.load(f)


def tripo_status(force=False):
    """Is the Tripo MCP connected in Claude Code? Checked at most every 5 minutes (claude mcp list is slow)."""
    if not force and STATUS['tripo'] is not None and time.time() - STATUS['checked'] < 300:
        return STATUS['tripo']
    exe = tripo_agent.find_claude()
    if not exe:
        st = 'no-claude'
    else:
        try:
            out = subprocess.run([exe, 'mcp', 'list'], capture_output=True, text=True, timeout=90, encoding='utf-8',
                                 errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
            line = next((l for l in out.splitlines() if l.lower().startswith('tripo')), '')
            st = 'connected' if 'Connected' in line or '✓' in line or '√' in line else ('needs-login' if line else 'missing')
        except (OSError, subprocess.TimeoutExpired):
            st = 'unknown'
    STATUS.update(tripo=st, checked=time.time())
    return st


# ------------------------------------------------------------------ jobs
def new_job(d):
    name = str(d.get('name', '')).strip()
    if not re.fullmatch(r'[A-Za-z0-9_]{1,60}', name):
        raise ValueError('The asset name can only have letters, digits and _ (60 at most).')
    mode = d.get('mode', 'tripo')
    face_limit = int(d.get('faceLimit', 5000))
    if not 500 <= face_limit <= 5000:
        raise ValueError('The face limit must be between 500 and 5000.')
    high_faces = int(d.get('highFaces', 1000000))
    if not 20000 <= high_faces <= 2000000:
        raise ValueError('The high-poly face count must be between 20k and 2M.')
    size_log2 = int(d.get('sizeLog2', 10))
    if size_log2 not in (10, 11):
        raise ValueError('The texture size must be 1024 or 2048.')
    prism_asset = str(d.get('prism_asset') or '').strip().strip('/\\').replace('\\', '/')
    if prism_asset and not re.fullmatch(PRISM_ASSET_RE, prism_asset):
        raise ValueError('The Prism asset path can have letters, digits, _ and / (e.g. Props/compass1).')
    provider = d.get('provider', 'tripo')
    if provider not in ('tripo', 'hunyuan'):
        raise ValueError('unknown model generator')
    if mode == 'tripo' and provider == 'hunyuan' and not hunyuan3d.configured():
        raise ValueError('The Hunyuan API key is not set.')
    cfg = config()
    out = os.path.join(cfg['runs'], name + '_tripo')
    n = 2
    while os.path.exists(out) or any(j.get('out_dir') == out for j in JOBS):
        out = os.path.join(cfg['runs'], '%s_tripo_%d' % (name, n)); n += 1
    os.makedirs(os.path.join(out, 'input'), exist_ok=True)
    jid = uuid.uuid4().hex[:10]
    j = {'id': jid, 'name': name, 'mode': mode, 'status': 'queued', 'step': 'Queued', 'created': now_ms(),
         'settings': {'faceLimit': face_limit, 'highFaces': high_faces, 'sizeLog2': size_log2,
                      'multiview': bool(d.get('multiview')) and mode == 'tripo' and provider == 'tripo'},
         'out_dir': out, 'log': [], 'tripo': {}, 'provider': provider if mode == 'tripo' else None,
         'prism_asset': prism_asset or None}
    if mode == 'tripo':
        if d.get('higgsfield_id'):
            src = HF['urls'].get(str(d['higgsfield_id']))
            if not src:
                raise ValueError('Pick the Higgsfield image again.')
            data = hf_fetch(src['url'])
            ext = '.' + src['url'].lower().rsplit('.', 1)[-1].replace('jpeg', 'jpg')
            j['higgsfield'] = {'id': src['id']}
        else:
            m = re.match(r'data:image/(png|jpeg|webp);base64,(.+)', str(d.get('image', '')), re.S)
            if not m:
                raise ValueError('The image must be PNG, JPG or WebP.')
            data = base64.b64decode(m.group(2))
            if len(data) > 20 * 1024 * 1024:
                raise ValueError('The image is over the 20 MB limit.')
            ext = {'png': '.png', 'jpeg': '.jpg', 'webp': '.webp'}[m.group(1)]
        img = os.path.join(out, 'input', name + ext)
        with open(img, 'wb') as f:
            f.write(data)
        j['image'] = os.path.relpath(img, out)
    elif mode == 'files':
        hf, lf = str(d.get('highFile', '')).strip('" '), str(d.get('lowFile', '')).strip('" ')
        for p in (hf, lf) if lf else (hf,):        # low optional: without it the low is made from the high
            if os.path.splitext(p)[1].lower() not in ('.glb', '.fbx') or not os.path.isfile(p):
                raise ValueError('Model file not found or not .glb/.fbx: %s' % p)
        j.update(high_file=hf, low_file=lf)
    else:
        raise ValueError('unknown job type')
    with LOCK:
        JOBS.insert(0, j)
    save_jobs()
    WAKE.set()
    return j


def kill_tree(p):
    if p and p.poll() is None:
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def run_tripo(j, paid=None):
    s = j['settings']
    have = j.get('tripo') or {}
    update(j, status='tripo', step='Tripo: starting (Claude Code)')
    if paid:
        log(j, 'Paid job approved in the chat: %s' % ('new HD model' if paid['action'] == 'regenerate' else 'new texture'))
    elif have.get('hd_model_id'):
        log(j, 'A textured HD model already exists: only reading its download link (no credits)')
    elif have.get('high_model_id'):
        log(j, 'The old job has an HD model: adding a texture to it (one paid job)')
    elif s.get('multiview'):
        log(j, 'Tripo started: four views, then a textured HD v3.5 model from them (two paid jobs)')
    else:
        log(j, 'Tripo started: textured HD v3.5 model (one paid job)')
    last = {'label': None}

    def step(label, tool):
        if label != last['label']:
            last['label'] = label
            update(j, step=label)
            log(j, label)

    res = tripo_agent.run(os.path.join(j['out_dir'], j['image']), 'mp-%s-%s' % (j['name'], j['id']),
                          s['highFaces'], os.path.join(APP_DIR, 'agent'), step,
                          on_proc=lambda p: PROCS.__setitem__(j['id'], p), existing=have, paid=paid,
                          multiview=bool(s.get('multiview')), views_dir=os.path.join(j['out_dir'], 'multiview'))
    ids = dict(have)
    if res.get('hd_model_id'):
        if paid and ids.get('hd_model_id') and ids['hd_model_id'] != res['hd_model_id']:
            ids.setdefault('previous_hd', []).append(ids['hd_model_id'])
        ids['hd_model_id'] = res['hd_model_id']
    update(j, tripo=ids)
    if not res.get('ok') or not res.get('high_url'):
        raise RuntimeError('Tripo: %s' % (res.get('error') or 'no model link came back'))
    log(j, 'Tripo done: textured HD %s' % ids.get('hd_model_id', '?')[-8:])
    return res['high_url']


def run_hunyuan(j, fresh=False):
    """Textured HD model from Tencent Hunyuan 3D (paid: one job). A job already submitted is polled, not paid again."""
    hy = dict(j.get('hunyuan') or {})
    update(j, status='tripo', step='Hunyuan: starting')
    if fresh or not hy.get('job_id') or now_ms() - hy.get('submitted', 0) > 23 * 3600 * 1000:
        if hy.get('job_id') and not fresh and os.path.isdir(os.path.join(j['out_dir'], 'source')) and os.listdir(os.path.join(j['out_dir'], 'source')):
            return None                          # the job id expired but its model is already downloaded
        log(j, 'Hunyuan started: textured HD model (one paid job, model %s)' % hunyuan3d.settings()['model'])
        job_id = hunyuan3d.submit(os.path.join(j['out_dir'], j['image']), j['settings']['highFaces'])
        hy = {'job_id': job_id, 'submitted': now_ms(), 'model': hunyuan3d.settings()['model']}
        update(j, hunyuan=hy)                     # saved before waiting: a restart never submits twice
    else:
        log(j, 'The Hunyuan job was already submitted: waiting for its result (no credits)')

    def step(label):
        update(j, step=label)
        log(j, label)

    url, kind = hunyuan3d.wait(hy['job_id'], on_step=step, stop=lambda: j.get('status') == 'canceled')
    if kind not in ('glb', 'fbx'):
        raise RuntimeError('Hunyuan returned a %s file; .glb was expected.' % kind)
    log(j, 'Hunyuan done')
    return url


def run_pipeline(j, high_url=None, material_only=False):
    s = j['settings']
    update(j, status='pipeline', step='Rebuilding the material' if material_only else 'Preparing the models')
    head = [sys.executable, '--run-prop'] if FROZEN else [sys.executable, '-I', os.path.join(ROOT, 'run_prop.py')]
    cmd = head + ['--name', j['name'], '--out', j['out_dir'],
                  '--size-log2', str(s['sizeLog2']), '--face-limit', str(s['faceLimit'])]
    if j.get('material'):
        cmd += ['--material-params', json.dumps(j['material'])]
    src = os.path.join(j['out_dir'], 'source')
    if material_only:
        cmd += ['--material-only']
    elif high_url:                         # the low is made from the high in Blender
        cmd += ['--high-url', high_url]
    elif j['mode'] == 'files':
        cmd += ['--high-file', j['high_file']] + (['--low-file', j['low_file']] if j.get('low_file') else [])
    else:                                  # re-run without Tripo: the HD downloaded last time
        hs = [f for f in os.listdir(src) if f.startswith('%s_high_src' % j['name'])] if os.path.isdir(src) else []
        if not hs:
            raise RuntimeError('No downloaded model; the Tripo step must finish first.')
        cmd += ['--high-file', os.path.join(src, hs[0])]
    steps = [('aligning', 'Blender: aligning the low to the high'), ('making the low', 'Blender: making the low from the HD + colour bake'),
             ('Substance Painter', 'Substance Painter: bake + material + export'),
             ('Painter started', 'Substance Painter is running (hidden)'), ('result: OK', 'Render and maps are being prepared'),
             ('downloaded', 'Models downloaded')]
    env = dict(os.environ, PROP_ROOT=ROOT, PYTHONIOENCODING='utf-8')
    if FROZEN:
        env['PROP_RUNNER'] = sys.executable          # run_job.ps1 starts the Painter runner through the exe
    p = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                         errors='replace', creationflags=NOWIN, env=env)
    PROCS[j['id']] = p
    for line in p.stdout:
        line = line.rstrip()
        if not line or 'http' in line:     # never keep a line that could hold a signed URL
            continue
        log(j, line[9:] if re.match(r'\d\d:\d\d:\d\d ', line) else line)
        for key, label in steps:
            if key in line:
                update(j, step=label)
    p.wait()
    summ = None
    try:
        with open(os.path.join(j['out_dir'], 'summary.json'), encoding='utf-8') as f:
            summ = json.load(f)
    except (OSError, ValueError):
        pass
    update(j, summary=summ)
    if p.returncode != 0:
        raise RuntimeError((summ or {}).get('error') or 'run_prop.py failed (exit %s)' % p.returncode)


# ------------------------------------------------------------------ Prism Pipeline (prism/publish_prism.py)
SETTINGS = os.path.join(APP_DIR, 'settings.json')
PRISM_PRODUCT_RE = r'[A-Za-z0-9_]{1,60}'
PRISM_ASSET_RE = r'[A-Za-z0-9_]{1,60}(/[A-Za-z0-9_]{1,60}){0,4}'


def settings_get():
    try:
        with open(SETTINGS, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def settings_set(**kw):
    s = settings_get()
    s.update(kw)
    os.makedirs(APP_DIR, exist_ok=True)
    with open(SETTINGS, 'w', encoding='utf-8') as f:
        json.dump(s, f, ensure_ascii=False, indent=1)


def prism_python():
    # newest "Program Files\Prism Pipeline\v*" (the Prism 2.1.4+ installer), then the old Prism2 folder
    new = sorted(glob.glob(os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Prism Pipeline', 'v*')), reverse=True)
    roots = [os.environ.get('PRISM_ROOT') or ''] + new + [r'C:\Program Files\Prism2', r'C:\Prism2']
    for r in roots:
        found = sorted(glob.glob(os.path.join(r, 'Python3*', 'python.exe'))) if r else []
        if found and os.path.isfile(os.path.join(r, 'Scripts', 'PrismCore.py')):
            return found[-1]
    return None


def prism_cmd(*args):
    py = prism_python()
    if not py:
        raise RuntimeError('Prism was not found on this computer.')
    return [py, os.path.join(ROOT, 'prism', 'publish_prism.py')] + list(args)


PRISM_CACHE = {'t': 0, 'data': None}


def prism_projects(force=False):
    if PRISM_CACHE['data'] is not None and not force and time.time() - PRISM_CACHE['t'] < 60:
        return PRISM_CACHE['data']
    data = {'available': False, 'projects': [], 'current': None}
    try:
        p = subprocess.run(prism_cmd('--list-projects'), capture_output=True, text=True, encoding='utf-8',
                           errors='replace', timeout=60, creationflags=NOWIN,
                           env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        line = next((x for x in p.stdout.splitlines() if x.startswith('RESULT ')), None)
        if line:
            data = dict(json.loads(line[7:]), available=True)
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired):
        pass
    data['selected'] = settings_get().get('prism_project')
    PRISM_CACHE.update(t=time.time(), data=data)
    return data


def prism_validate(req):
    """Raises ValueError on a bad request; normalises it in place."""
    proj = str(req.get('project') or '')
    if not proj.lower().endswith('pipeline.json') or not os.path.isfile(proj):
        raise ValueError('Prism project not found (is the drive connected?): %s' % proj)
    req['asset_path'] = str(req.get('asset_path') or '').strip().strip('/\\').replace('\\', '/')
    if not re.fullmatch(PRISM_ASSET_RE, req['asset_path']):
        raise ValueError('The asset path can have letters, digits, _ and / (e.g. Props/compass1).')
    req['product'] = str(req.get('product') or '').strip()
    if not re.fullmatch(PRISM_PRODUCT_RE, req['product']):
        raise ValueError('The product name can have letters, digits and _.')
    req['comment'] = str(req.get('comment') or '').strip()[:300]
    return req


# ------------------------------------------------------------------ Prism library (prism/prism_tree.py): the left panel
# The app's object list follows the Prism project: asset folders, assets, their products and versions. Reading the
# tree takes a while on a network drive (about 20 s), so it is cached on disk and refreshed in the background.
PRISM_LIB = {'project': None, 'tree': None, 't': 0, 'loading': False, 'error': None, 'rev': 0}
PRISM_LIB_FILE = os.path.join(APP_DIR, 'prism_tree.json')
PRISM_LIB_TTL = 300


def prism_lib_load():
    try:
        with open(PRISM_LIB_FILE, encoding='utf-8') as f:
            d = json.load(f)
        if d.get('project') and d.get('project') == settings_get().get('prism_project'):
            PRISM_LIB.update(project=d['project'], tree=d.get('tree'), t=d.get('t') or 0, rev=1)
    except (OSError, ValueError):
        pass


def prism_lib_read(project):
    try:
        py = prism_python()
        if not py:
            raise RuntimeError('Prism was not found on this computer.')
        p = subprocess.run([py, os.path.join(ROOT, 'prism', 'prism_tree.py'), '--project', project], capture_output=True,
                           text=True, encoding='utf-8', errors='replace', timeout=300, creationflags=NOWIN,
                           env=dict(os.environ, PYTHONIOENCODING='utf-8', PRISM_ROOT=os.path.dirname(os.path.dirname(py))))
        line = next((x for x in p.stdout.splitlines() if x.startswith('RESULT ')), None)
        if not line:
            err = next((x for x in (p.stdout + p.stderr).splitlines() if x.startswith('ERROR')), None)
            raise RuntimeError((err or 'Prism could not be read (exit %s).' % p.returncode)[:300])
        tree = json.loads(line[7:])
        with LOCK:
            if PRISM_LIB['project'] == project:
                PRISM_LIB.update(tree=tree, t=time.time(), error=None, rev=PRISM_LIB['rev'] + 1)
        try:
            with open(PRISM_LIB_FILE, 'w', encoding='utf-8') as f:
                json.dump({'project': project, 'tree': tree, 't': time.time()}, f)
        except OSError:
            pass
    except Exception as e:  # noqa: BLE001
        with LOCK:
            if PRISM_LIB['project'] == project:
                PRISM_LIB.update(error=str(e)[:300], rev=PRISM_LIB['rev'] + 1)
    finally:
        with LOCK:
            if PRISM_LIB['project'] == project:
                PRISM_LIB['loading'] = False


def prism_library(force=False, project=None):
    """The cached tree of the selected Prism project; starts a background refresh when it is old or forced."""
    with LOCK:
        if project and project != PRISM_LIB['project']:
            if not str(project).lower().endswith('pipeline.json') or not os.path.isfile(project):
                raise ValueError('Prism project not found (is the drive connected?).')
            settings_set(prism_project=project)
            PRISM_LIB.update(project=project, tree=None, t=0, loading=False, error=None, rev=PRISM_LIB['rev'] + 1)
        if not PRISM_LIB['project']:
            PRISM_LIB['project'] = settings_get().get('prism_project')
        proj = PRISM_LIB['project']
        if proj and not PRISM_LIB['loading'] and (force or time.time() - PRISM_LIB['t'] > PRISM_LIB_TTL):
            PRISM_LIB['loading'] = True
            threading.Thread(target=prism_lib_read, args=(proj,), daemon=True).start()
        return {'project': proj, 'tree': PRISM_LIB['tree'], 't': PRISM_LIB['t'], 'loading': PRISM_LIB['loading'],
                'error': PRISM_LIB['error'], 'rev': PRISM_LIB['rev']}


def prism_preview(asset_path):
    tree = PRISM_LIB['tree'] or {}
    a = next((x for x in tree.get('assets') or [] if x.get('path') == asset_path), None)
    if not a or not a.get('preview'):
        return None
    p, base = os.path.realpath(a['preview']), os.path.realpath(tree.get('root') or '')
    if not base or not p.startswith(base.rstrip('\\/') + os.sep) or os.path.splitext(p)[1].lower() not in ('.jpg', '.jpeg', '.png'):
        return None
    try:
        with open(p, 'rb') as f:
            return f.read()
    except OSError:
        return None


# ------------------------------------------------------------------ Unity status (what the Unity project imported from Prism)
# The Prism Unity package keeps one small JSON per imported product in <Unity project>/ProjectSettings/PrismUnity/imports/.
# The app only reads them, to show which version Unity has next to the version Prism has.
UNITY_CACHE = {'t': 0, 'data': None}


def unity_status():
    if UNITY_CACHE['data'] is not None and time.time() - UNITY_CACHE['t'] < 10:
        return UNITY_CACHE['data']
    proj = settings_get().get('unity_project') or ''
    data = {'project': proj, 'ok': False, 'imports': {}}
    d = os.path.join(proj, 'ProjectSettings', 'PrismUnity', 'imports') if proj else ''
    if proj and os.path.isdir(os.path.join(proj, 'Assets')):
        data['ok'] = True
        try:
            for name in os.listdir(d) if os.path.isdir(d) else []:
                if not name.endswith('.json'):
                    continue
                try:
                    with open(os.path.join(d, name), encoding='utf-8') as f:
                        r = json.load(f)
                except (OSError, ValueError):
                    continue
                ent = r.get('entity') or {}
                if ent.get('type') == 'asset' and ent.get('asset_path') and r.get('product'):
                    data['imports']['%s|%s' % (ent['asset_path'], r['product'])] = {
                        'version': r.get('contentVersion') or r.get('version'), 'at': r.get('importedAt')}
        except OSError:
            pass
    UNITY_CACHE.update(t=time.time(), data=data)
    return data


def unity_set(path):
    path = str(path or '').strip().strip('"')
    if path and not (os.path.isdir(os.path.join(path, 'Assets')) and os.path.isdir(os.path.join(path, 'ProjectSettings'))):
        raise ValueError('That is not a Unity project folder (it needs Assets and ProjectSettings).')
    settings_set(unity_project=path or None)
    UNITY_CACHE['data'] = None


def prism_defaults(j):
    pr = j.get('prism') or {}
    return {'project': pr.get('project') or settings_get().get('prism_project'),
            'asset_path': pr.get('asset_path') or j.get('prism_asset') or 'Props/%s' % j['name'],
            'product': pr.get('product') or '%s_model' % j['name']}


def run_prism(j, req):
    """Unity FBX (maps embedded) in Blender, then a new product version in the Prism project."""
    sub =os.path.join(j['out_dir'], 'substance')
    maps = {k: os.path.join(sub, '%s_%s.png' % (j['name'], k)) for k in ('AlbedoTransparency', 'MetallicSmoothness', 'Normal')}
    low = os.path.join(j['out_dir'], '%s_low.fbx' % j['name'])
    for f in [low] + list(maps.values()):
        if not os.path.isfile(f):
            raise RuntimeError('A file is missing for Prism: %s (the job must finish first)' % os.path.basename(f))
    cfg = config()
    if not cfg.get('blender'):
        raise RuntimeError('Blender not found.')
    update(j, status='pipeline', step='Prism: preparing the Unity FBX')
    log(j, 'Prism: preparing the Unity FBX (textures embedded)')
    pdir = os.path.join(j['out_dir'], 'prism')
    os.makedirs(pdir, exist_ok=True)
    fbx = os.path.join(pdir, '%s_unity.fbx' % j['name'])
    p = subprocess.run([cfg['blender'], '--background', '--factory-startup', '--python',
                        os.path.join(ROOT, 'tripo', 'make_unity_fbx.py'), '--', low, fbx, j['name'],
                        maps['AlbedoTransparency'], maps['MetallicSmoothness'], maps['Normal']],
                       capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN)
    if p.returncode != 0 or not os.path.isfile(fbx):
        raise RuntimeError('Could not make the Unity FBX: %s' % (p.stdout + p.stderr).strip()[-300:])
    update(j, step='Prism: publishing')
    log(j, 'Prism: publishing %s · %s · %s' % (os.path.basename(os.path.dirname(os.path.dirname(req['project']))),
                                              req['asset_path'], req['product']))
    preview = os.path.join(j['out_dir'], '%s_preview_persp.png' % j['name'])
    cmd = prism_cmd('--project', req['project'], '--asset-path', req['asset_path'], '--product', req['product'],
                    '--model', fbx, '--comment', req.get('comment') or 'MenaProp',
                    *sum((['--file', m] for m in maps.values()), []),
                    *(['--preview', preview] if os.path.isfile(preview) else []))
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                         errors='replace', creationflags=NOWIN, env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    PROCS[j['id']] = p
    result, errors = None, []
    for line in p.stdout:
        line = line.rstrip()
        if line.startswith('RESULT '):
            result = json.loads(line[7:])
        elif line.startswith('ERROR') or 'Error' in line:
            errors.append(line)
        elif line and not line.startswith(('DEBUG', 'INFO')):
            log(j, 'Prism: ' + line[:200])
    p.wait()
    if p.returncode != 0 or not result:
        raise RuntimeError('Prism publish failed: %s' % ('; '.join(errors)[-300:] or 'exit %s' % p.returncode))
    hist = ((j.get('prism') or {}).get('history') or [])[-19:]
    hist.append({'version': result['version'], 'project': result['project'], 'asset_path': result['asset_path'],
                 'product': result['product'], 't': now_ms(), 'comment': req.get('comment') or ''})
    update(j, prism={'project': req['project'], 'project_name': result['project'], 'asset_path': result['asset_path'],
                     'product': result['product'], 'version': result['version'], 'history': hist})
    settings_set(prism_project=req['project'])
    try:
        prism_library(force=True)          # the left panel shows the new version
    except ValueError:
        pass
    log(j, 'Prism done: %s %s %s' % (result['asset_path'], result['product'], result['version']))
    return result


def worker():
    while True:
        WAKE.wait(5)
        WAKE.clear()
        while True:
            with LOCK:
                nxt = next((j for j in reversed(JOBS) if j['status'] == 'queued'), None)
            if not nxt:
                break
            j = nxt
            want = j.pop('resume', None)
            from_chat = j.pop('from_chat', False)
            if want == 'prism':                  # publish only: the object's results stay as they are, pass or fail
                req = j.pop('prism_request', None) or {}
                try:
                    r = run_prism(j, req)
                    update(j, status='done', step='Done', error='')
                    chat_add(j, 'prism', 'Sent to Prism: %s · %s · %s %s' % (
                        r['project'], r['asset_path'], r['product'], r['version']), prism=r)
                except Exception as e:  # noqa: BLE001
                    if j.get('status') != 'canceled':
                        update(j, status='done', step='Done', error='')
                        log(j, 'Prism ERROR: %s' % e)
                        chat_note(j, 'Could not send to Prism: %s' % str(e)[:300])
                finally:
                    PROCS.pop(j['id'], None)
                    follow = j.pop('followup', None)
                    if follow and j.get('status') != 'canceled':
                        schedule(j, follow)
                continue
            try:
                hy = j.get('provider') == 'hunyuan'
                if want == 'paid':
                    paid = j.pop('paid_request')
                    run_pipeline(j, run_hunyuan(j, fresh=True) if hy else run_tripo(j, paid=paid))
                elif want == 'material':
                    run_pipeline(j, material_only=True)
                elif j['mode'] == 'tripo' and want != 'pipeline':
                    run_pipeline(j, run_hunyuan(j) if hy else run_tripo(j))
                else:
                    run_pipeline(j)
                update(j, status='done', step='Done', error='', finished=now_ms())
                log(j, 'Done')
                # the chat-centred UI shows every finished run as a result card in the object's conversation
                chat_add(j, 'result', {'material': 'Material updated.',
                                       'pipeline': 'Re-run finished.',
                                       'paid': 'New model finished.'}.get(want, 'Ready.') if (from_chat or want)
                         else 'Ready.', finished=j['finished'])
            except Exception as e:  # noqa: BLE001  every failure ends up on the job card
                if j.get('status') == 'canceled':
                    continue
                update(j, status='failed', step='Error', error=str(e)[:600], finished=now_ms())
                log(j, 'ERROR: %s' % e)
                chat_note(j, 'The run failed: %s' % str(e)[:300])
            finally:
                PROCS.pop(j['id'], None)
                follow = j.pop('followup', None)
                if follow and j.get('status') != 'canceled':
                    schedule(j, follow)


# ------------------------------------------------------------------ per-object Claude chat (app/chat.py)
CHAT_BUSY = set()


def chat_add(j, role, text, **extra):
    m = dict({'id': uuid.uuid4().hex[:8], 'role': role, 'text': text, 't': now_ms()}, **extra)
    with LOCK:
        j.setdefault('chat', []).append(m)
        j['chat'] = j['chat'][-200:]
    update(j)
    return m


def chat_note(j, text):
    return chat_add(j, 'note', text)


def schedule(j, kind, from_chat=True):
    """Queue a free/paid run of this job; if it is running now, run it right after (one follow-up, the bigger wins)."""
    rank = {'prism': 0, 'material': 1, 'pipeline': 2, 'paid': 3}
    if j['status'] in ('queued', 'tripo', 'pipeline'):
        if rank[kind] >= rank.get(j.get('followup') or '', 0):
            j['followup'] = kind
        save_jobs()
        return False
    update(j, status='queued', step='Queued', error='', resume=kind, from_chat=from_chat)
    WAKE.set()
    return True


def apply_actions(j, actions):
    for a in actions:
        kind, params = a.get('type'), a.get('params') or {}
        try:
            if kind == 'set_material':
                if params.get('reset'):
                    new = {}
                else:
                    new = dict(j.get('material') or {})
                    new.update({k: v for k, v in params.items() if k != 'reset'})
                material_values(new)                       # validates (SystemExit on a bad key / value)
                update(j, material=new)
                started = schedule(j, 'material')
                chat_note(j, 'Material %s: %s' % ('resetting' if not new else 'changing',
                                                  ', '.join('%s=%s' % (k, json.dumps(v)) for k, v in params.items()))
                          + ('' if started else ' (will run when the job finishes)'))
            elif kind == 'rerun':
                s = dict(j['settings'])
                if 'faceLimit' in params:
                    s['faceLimit'] = max(500, min(5000, int(params['faceLimit'])))
                if 'sizeLog2' in params and int(params['sizeLog2']) in (10, 11):
                    s['sizeLog2'] = int(params['sizeLog2'])
                update(j, settings=s)
                started = schedule(j, 'pipeline')
                chat_note(j, 'Re-run without credits: %d faces, %d px%s' % (s['faceLimit'], 2 ** s['sizeLog2'],
                                                                          '' if started else ' (when the job finishes)'))
            elif kind == 'publish_prism':
                req = dict(prism_defaults(j))
                req.update({k: str(params[k]) for k in ('asset_path', 'product', 'comment') if params.get(k)})
                if not req.get('project'):
                    chat_note(j, 'No Prism project is selected: pick one once with the "Send to Prism" button.')
                    continue
                prism_validate(req)
                name = os.path.basename(os.path.dirname(os.path.dirname(req['project'])))
                text = a.get('summary') or 'Send to Prism: %s · %s · %s' % (name, req['asset_path'], req['product'])
                chat_add(j, 'confirm', text, action={'type': kind, 'params': req}, state='pending')
            elif kind in chat.PAID:
                if j['mode'] != 'tripo':
                    chat_note(j, 'This job was made from your own files; there is no Tripo step.')
                    continue
                if j.get('provider') == 'hunyuan' and kind == 'retexture':
                    chat_note(j, 'This object was made with Hunyuan; retexturing exists only for Tripo objects.')
                    continue
                p = {k: params[k] for k in ('highFaces', 'texture_quality', 'texture_prompt') if k in params}
                if kind == 'regenerate' and params.get('multiview') and j.get('provider') != 'hunyuan':
                    p['multiview'] = True
                if kind == 'retexture' and not (j.get('tripo') or {}).get('hd_model_id'):
                    chat_note(j, 'Retexturing needs an HD model first.')
                    continue
                text = a.get('summary') or ('Make a new HD model' if kind == 'regenerate' else 'Make a new texture')
                chat_add(j, 'confirm', text, action={'type': kind, 'params': p}, state='pending')
        except (SystemExit, ValueError, TypeError) as e:
            chat_note(j, 'Could not apply (%s): %s' % (kind, e))


CHAT_PROCS = {}            # chat key (job id or 'master') -> the running Claude Code process
CHAT_STOPPED = set()


def chat_options(holder, key, on_tool, raw):
    """Claude Code options of one chat (its own model / effort / mode), as chat._claude takes them."""
    return {'model': holder.get('chat_model') or 'sonnet', 'effort': holder.get('chat_effort'),
            'mode': holder.get('chat_mode'), 'raw': raw, 'on_tool': on_tool,
            'on_proc': lambda p: CHAT_PROCS.__setitem__(key, p), 'stopped': lambda: key in CHAT_STOPPED}


def usage_add(holder, meta):
    u = dict(holder.get('chat_usage') or {'ms': 0, 'turns': 0, 'messages': 0})
    u.pop('cost', None)              # no money figure: the chats run on the claude.ai subscription, not the API
    u.update(ms=u.get('ms', 0) + (meta.get('ms') or 0),
             turns=u.get('turns', 0) + (meta.get('turns') or 0), messages=u.get('messages', 0) + 1)
    return u


def slash_local(text, get, setv, note, clear):
    """The slash commands the app answers itself (Claude Code's own ones need its terminal). True when handled.
    Every other /command (skills, /compact, /context, custom commands) goes to Claude Code as it is."""
    cmd, _, arg = text[1:].partition(' ')
    cmd, arg = cmd.lower(), arg.strip()
    if cmd in ('clear', 'reset', 'new'):
        clear()
        note('Chat cleared; Claude no longer remembers this conversation.')
    elif cmd == 'model':
        if not arg:
            note('Model: **%s**. Options: %s (or a full model name).' % (get('chat_model') or 'sonnet', ', '.join(chat.MODELS)))
        elif arg.lower() in chat.MODELS or re.fullmatch(r'claude-[a-z0-9.\-]{3,60}', arg.lower()):
            setv('chat_model', arg.lower())
            note('Model is now **%s**.' % arg.lower())
        else:
            note('Unknown model: %s. Options: %s.' % (arg[:40], ', '.join(chat.MODELS)))
    elif cmd == 'effort':
        if not arg:
            note('Effort: **%s**. Options: auto, %s.' % (get('chat_effort') or 'auto', ', '.join(chat.EFFORTS)))
        elif arg.lower() in chat.EFFORTS + ('auto',):
            setv('chat_effort', None if arg.lower() == 'auto' else arg.lower())
            note('Effort is now **%s**.' % arg.lower())
        else:
            note('Unknown effort: %s.' % arg[:40])
    elif cmd == 'plan':
        on = get('chat_mode') != 'plan'
        setv('chat_mode', 'plan' if on else None)
        note('Plan mode **%s**: Claude %s.' % ('on' if on else 'off', 'plans first and runs nothing' if on else 'runs tools directly'))
    elif cmd in ('cost', 'usage'):
        u = get('chat_usage') or {}
        note('This chat: %d messages, %d steps, %.1f min of Claude time. It runs on your claude.ai subscription, not the API.' % (
            u.get('messages', 0), u.get('turns', 0), u.get('ms', 0) / 60000.0))
    elif cmd == 'help':
        note('App commands: /clear, /model, /effort, /plan, /usage, /help. To stop a reply, press the red button. Other / commands (skills, /compact, '
             '/context, your own commands) go to Claude Code as they are; a list appears when you start typing with /.')
    else:
        return False
    return True


def chat_turn(j, text):
    trace = []

    def progress(label):
        update(j, chat_thinking=label)

    def on_tool(tool):
        trace.append(tool)
        update(j, chat_trace=trace[-8:])

    try:
        CHAT_STOPPED.discard(j['id'])
        update(j, chat_thinking='is thinking', chat_trace=[])
        view = dict(j, prism_defaults=prism_defaults(j))      # read-only copy with what the chat should know
        opts = chat_options(j, j['id'], on_tool, raw=text.startswith('/'))
        reply, actions, session, meta = chat.run_turn(view, text, MATERIAL_PARAMS, progress, opts)
        if session:
            update(j, chat_session=session)
        update(j, chat_usage=usage_add(j, meta))
        chat_add(j, 'assistant', reply or '(empty reply)', tools=trace[-40:], model=meta.get('model'))
        apply_actions(j, actions)
        return reply, actions
    except Exception as e:  # noqa: BLE001
        chat_note(j, 'Stopped.' if j['id'] in CHAT_STOPPED else 'Claude could not reply: %s' % str(e)[:300])
        return None, []
    finally:
        CHAT_BUSY.discard(j['id'])
        CHAT_PROCS.pop(j['id'], None)
        update(j, chat_thinking=None, chat_trace=[])


def chat_stop(key):
    CHAT_STOPPED.add(key)
    kill_tree(CHAT_PROCS.get(key))


# ------------------------------------------------------------------ master chat (sees every object; object chats are its agents)
MASTER_FILE = os.path.join(APP_DIR, 'master.json')
MASTER = {'chat': [], 'session': None, 'busy': False, 'thinking': None, 'trace': [],
          'chat_model': None, 'chat_effort': None, 'chat_mode': None, 'chat_usage': None}
MASTER_KEEP = ('session', 'chat_model', 'chat_effort', 'chat_mode', 'chat_usage')


def master_load():
    try:
        with open(MASTER_FILE, encoding='utf-8') as f:
            d = json.load(f)
        MASTER.update(chat=d.get('chat') or [], **{k: d.get(k) for k in MASTER_KEEP})
    except (OSError, ValueError):
        pass


def master_save():
    with LOCK:
        os.makedirs(APP_DIR, exist_ok=True)
        tmp = MASTER_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(dict({k: MASTER[k] for k in MASTER_KEEP}, chat=MASTER['chat'][-200:]), f, ensure_ascii=False, indent=1)
        os.replace(tmp, MASTER_FILE)


def master_add(role, text, **extra):
    m = dict({'id': uuid.uuid4().hex[:8], 'role': role, 'text': text, 't': now_ms()}, **extra)
    with LOCK:
        MASTER['chat'].append(m)
    master_save()
    return m


def master_delegate(d):
    """Send the master's message to one object's chat (as its user) and put the agent's answer in the master chat."""
    want = str(d['object']).strip().lower()
    with LOCK:
        j = next((x for x in JOBS if x['name'].lower() == want or x['id'] == want), None)
    if not j:
        return master_add('note', 'Object not found: %s' % d['object'])
    if j['id'] in CHAT_BUSY:
        return master_add('note', '%s is replying to another message right now; not delivered.' % j['name'])
    CHAT_BUSY.add(j['id'])
    text = str(d['message'])[:4000]
    chat_add(j, 'user', text, via='master')
    slot = master_add('agent', '', job=j['id'], name=j['name'], asked=text, state='working')
    reply, actions = chat_turn(j, text)
    kinds = [a.get('type') for a in actions]
    with LOCK:
        slot.update(text=reply or 'No reply received.', state='done' if reply is not None else 'failed', actions=kinds,
                    needs_confirm=any(k in chat.PAID or k == 'publish_prism' for k in kinds))
    master_save()


def master_turn(text):
    trace = []

    def progress(label):
        MASTER['thinking'] = label

    def on_tool(tool):
        trace.append(tool)
        MASTER['trace'] = trace[-8:]

    try:
        CHAT_STOPPED.discard('master')
        MASTER.update(thinking='is thinking', trace=[])
        with LOCK:
            jobs = [dict(j) for j in JOBS[:60]]
        runs = config().get('runs') or (os.path.dirname(jobs[0]['out_dir']) if jobs else '')
        os.makedirs(runs, exist_ok=True)
        opts = chat_options(MASTER, 'master', on_tool, raw=text.startswith('/'))
        reply, dels, session, meta = chat.run_master_turn(text, jobs, MATERIAL_PARAMS, runs, MASTER['session'], progress, opts)
        if session:
            MASTER['session'] = session
        MASTER['chat_usage'] = usage_add(MASTER, meta)
        master_add('assistant', reply or '(empty reply)', tools=trace[-40:], model=meta.get('model'))
        if dels:
            MASTER['thinking'] = 'is asking the objects'
            ts = [threading.Thread(target=master_delegate, args=(d,), daemon=True) for d in dels]
            for th in ts:
                th.start()
            for th in ts:
                th.join()
    except Exception as e:  # noqa: BLE001
        master_add('note', 'Stopped.' if 'master' in CHAT_STOPPED else 'Claude could not reply: %s' % str(e)[:300])
    finally:
        CHAT_PROCS.pop('master', None)
        MASTER.update(busy=False, thinking=None, trace=[])


def chat_set(d, setv):
    """Model / effort / mode from the pickers under the message box."""
    if 'model' in d:
        m = str(d['model'] or '').lower()
        if m and m not in chat.MODELS and not re.fullmatch(r'claude-[a-z0-9.\-]{3,60}', m):
            raise ValueError('Unknown model.')
        setv('chat_model', m or None)
    if 'effort' in d:
        e = str(d['effort'] or '').lower()
        if e and e not in chat.EFFORTS:
            raise ValueError('Unknown effort.')
        setv('chat_effort', e or None)
    if 'mode' in d:
        setv('chat_mode', 'plan' if d['mode'] == 'plan' else None)


def master_set(k, v):
    MASTER[k] = v
    master_save()


def master_clear():
    MASTER.update(chat=[], session=None, chat_usage=None)
    master_save()



# ------------------------------------------------------------------ Higgsfield (read-only browsing, app/higgsfield_mcp.py)
HF = {'workspace': None, 'projects': None, 't': 0, 'pages': {}, 'urls': {}}
HF_CACHE = os.path.join(APP_DIR, 'hf_cache')
HF_INDEX = os.path.join(HF_CACHE, 'index.json')
HF_LOCK = threading.Lock()                 # guards the HF dict
HF_BUSY = {}                               # key -> Event of a read in flight (others wait for it instead of reading twice)
HF_SLOTS = threading.Semaphore(3)          # Claude Code processes reading Higgsfield at once
HF_TTL = {'projects': 1800, 'page': 900}   # seconds; "Refresh" in the picker ignores them


def hf_api():
    if not higgsfield_mcp.connected():
        raise ValueError('Connect Higgsfield first.')
    return higgsfield_mcp


def hf_load():
    try:
        with open(HF_INDEX, encoding='utf-8') as f:
            d = json.load(f)
        HF.update(workspace=d.get('workspace'), projects=d.get('projects'), t=d.get('t') or 0,
                  pages={tuple(k.split('|')): v for k, v in (d.get('pages') or {}).items()})
        for page in HF['pages'].values():
            for im in page.get('images') or []:
                HF['urls'][im['id']] = im
    except (OSError, ValueError, KeyError, TypeError):
        pass


def hf_save():
    try:
        os.makedirs(HF_CACHE, exist_ok=True)
        with HF_LOCK:
            d = {'workspace': HF['workspace'], 'projects': HF['projects'], 't': HF['t'],
                 'pages': {'|'.join(k): v for k, v in list(HF['pages'].items())[-400:]}}
        tmp = HF_INDEX + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(d, f)
        os.replace(tmp, HF_INDEX)
    except OSError:
        pass


def hf_once(key, fresh, read):
    """Return the cached value of key, or read it (one reader per key; at most three readers at a time)."""
    while True:
        with HF_LOCK:
            val = fresh()
            if val is not None:
                return val
            ev = HF_BUSY.get(key)
            if ev is None:
                ev = HF_BUSY[key] = threading.Event()
                mine = True
            else:
                mine = False
        if not mine:
            ev.wait(240)
            continue
        try:
            with HF_SLOTS:
                read()
        finally:
            with HF_LOCK:
                HF_BUSY.pop(key, None)
            ev.set()
        hf_save()
        with HF_LOCK:
            val = fresh()
        if val is None:
            raise RuntimeError('Higgsfield could not be read.')
        return val


def hf_projects(force=False):
    state = {'force': force}

    def fresh():
        if HF['projects'] is not None and not state['force'] and time.time() - HF['t'] < HF_TTL['projects']:
            return {'projects': HF['projects']}

    def read():
        r = hf_api().projects()
        state['force'] = False
        with HF_LOCK:
            HF.update(workspace=r['workspace_id'], projects=r['projects'], t=time.time())

    return hf_once(('projects',), fresh, read)


def hf_images(project_id, cursor=None, force=False, folder_id=None, prefetch=True):
    if not re.fullmatch(r'[0-9a-f-]{36}', str(project_id)):
        raise ValueError('Unknown project.')
    if folder_id and not re.fullmatch(r'[0-9a-fA-F-]{36}', str(folder_id)):
        raise ValueError('Unknown folder.')
    if not HF['workspace']:
        hf_projects()
    key = (project_id, folder_id or '', cursor or '')
    state = {'force': force}

    def fresh():
        page = HF['pages'].get(key)
        if page is not None and not state['force'] and time.time() - page.get('t', 0) < HF_TTL['page']:
            return page

    def read():
        page = hf_api().images(HF['workspace'], project_id, cursor, folder_id or None)
        page['t'] = time.time()
        state['force'] = False
        with HF_LOCK:
            HF['pages'][key] = page
            for im in page['images']:
                HF['urls'][im['id']] = im

    page = hf_once(key, fresh, read)
    if prefetch and not cursor:                 # read the subfolders in the background: opening one is then instant
        for f in (page.get('folders') or [])[:12]:
            threading.Thread(target=hf_quiet, args=(project_id, f['id']), daemon=True).start()
    return {'images': [{'id': im['id'], 'liked': im['liked']} for im in page['images']], 'cursor': page['cursor'],
            'folders': page.get('folders') or []}


def hf_quiet(project_id, folder_id):
    try:
        hf_images(project_id, None, False, folder_id, prefetch=False)
    except Exception:  # noqa: BLE001  a failed prefetch only means the folder loads when it is opened
        pass


def hf_fetch(url, limit=25 * 1024 * 1024):
    if not higgsfield_mcp.ok_url(url):
        raise ValueError('Not a Higgsfield image address.')
    req = urllib.request.Request(url, headers={'User-Agent': 'MenaProp'})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError('The image is too large.')
    return data


def hf_thumb(image_id):
    i = HF['urls'].get(image_id)
    if not i:
        return None, None
    ext = i['thumb'].lower().rsplit('.', 1)[-1]
    path = os.path.join(HF_CACHE, re.sub(r'[^0-9a-zA-Z-]', '', image_id) + '.' + ext)
    if not os.path.isfile(path):
        os.makedirs(HF_CACHE, exist_ok=True)
        with open(path, 'wb') as f:
            f.write(hf_fetch(i['thumb']))
    with open(path, 'rb') as f:
        return f.read(), {'png': 'image/png', 'webp': 'image/webp'}.get(ext, 'image/jpeg')


# ------------------------------------------------------------------ http
def public(j):
    d = {k: v for k, v in j.items() if k not in ('log', 'chat', 'paid_request', 'prism_request')}
    d['prism_defaults'] = prism_defaults(j)
    d['log'] = j.get('log', [])[-80:]
    d['chat'] = j.get('chat', [])[-100:]
    d['chat_busy'] = j['id'] in CHAT_BUSY
    files = {}
    summ = j.get('summary') or {}
    res = (summ.get('steps') or {}).get('results') or {}
    sheet = ((summ.get('steps') or {}).get('sheet') or {})
    for key, path in (('sheet', sheet.get('file') if isinstance(sheet, dict) else None),
                      ('preview', res.get('preview_persp')), ('front', res.get('preview_front')), ('maps', res.get('maps_sheet')),
                      ('glb', res.get('glb') or os.path.join(j['out_dir'], j['name'] + '_preview.glb'))):
        if path and os.path.isfile(path):
            files[key] = os.path.relpath(path, j['out_dir']).replace('\\', '/')
    if j.get('image'):
        files['input'] = j['image'].replace('\\', '/')
    for view in ('front', 'left', 'back', 'right'):          # Tripo's four views, when the object was made from them
        if os.path.isfile(os.path.join(j['out_dir'], 'multiview', view + '.jpeg')):
            files['mv_' + view] = 'multiview/%s.jpeg' % view
    d['files'] = files
    return d


class Handler(BaseHTTPRequestHandler):
    server_version = 'MenaProp'

    def log_message(self, *a):
        pass

    def _host_ok(self):
        host = (self.headers.get('Host') or '').split(':')[0]
        return host in ('127.0.0.1', 'localhost')

    def _token_ok(self, q):
        return secrets.compare_digest(self.headers.get('X-Token') or (q.get('t') or [''])[0], TOKEN)

    def _send(self, code, body, ctype='application/json; charset=utf-8', extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode('utf-8')
        elif isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        if 'Cache-Control' not in (extra or {}):
            self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {'error': 'host'})
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path == '/':
            html = open(os.path.join(RES, 'index.html'), encoding='utf-8').read().replace('__TOKEN__', TOKEN)
            return self._send(200, html, 'text/html; charset=utf-8',
                              {'Content-Security-Policy': "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self' blob: data:; frame-ancestors 'none'"})
        if u.path.startswith('/vendor/'):                  # three.js (public library files, no token needed)
            base = os.path.realpath(os.path.join(RES, 'vendor'))
            p = os.path.realpath(os.path.join(base, urllib.parse.unquote(u.path[len('/vendor/'):])))
            if not p.startswith(base + os.sep) or not p.endswith('.js') or not os.path.isfile(p):
                return self._send(404, {'error': 'file'})
            with open(p, 'rb') as f:
                return self._send(200, f.read(), 'text/javascript; charset=utf-8', {'Cache-Control': 'max-age=86400'})
        if u.path == '/hf/callback':
            try:
                if (q.get('error') or [''])[0]:
                    raise higgsfield_mcp.HfError('Higgsfield: %s' % (q.get('error_description') or q.get('error'))[0][:200])
                higgsfield_mcp.finish((q.get('state') or [''])[0], (q.get('code') or [''])[0])
                msg = 'Higgsfield is connected. You can close this tab and go back to MenaProp.'
            except Exception as e:  # noqa: BLE001
                msg = 'Higgsfield was not connected: %s' % str(e)[:300]
            page = ('<!doctype html><meta charset="utf-8"><title>MenaProp</title><body style="font:16px Segoe UI,sans-serif;'
                    'margin:80px auto;max-width:520px;text-align:center"><h2>MenaProp</h2><p>%s</p>'
                    % msg.replace('&', '&amp;').replace('<', '&lt;'))
            return self._send(200, page, 'text/html; charset=utf-8')
        if not self._token_ok(q):
            return self._send(403, {'error': 'token'})
        if u.path == '/api/ping':
            return self._send(200, {'ok': True})
        if u.path == '/api/state':
            cfg = {}
            try:
                cfg = config()
            except (OSError, ValueError):
                pass
            with LOCK:
                jobs = [public(j) for j in JOBS[:60]]
            return self._send(200, {'version': VERSION, 'jobs': jobs, 'tripo': STATUS['tripo'],
                                    'painter': bool(cfg.get('painter') and os.path.isfile(cfg['painter'])),
                                    'painter_version': cfg.get('painter_version', ''),
                                    'blender': bool(cfg.get('blender') and os.path.isfile(cfg['blender'])),
                                    'runs': cfg.get('runs', ''), 'claude': bool(tripo_agent.find_claude()),
                                    'material_params': {k: v[0] for k, v in MATERIAL_PARAMS.items()},
                                    'hunyuan': hunyuan3d.configured(), 'hunyuan_model': hunyuan3d.settings()['model'],
                                    'master': {'chat': MASTER['chat'][-100:], 'busy': MASTER['busy'],
                                               'thinking': MASTER['thinking'], 'trace': MASTER['trace'],
                                               'chat_model': MASTER['chat_model'], 'chat_effort': MASTER['chat_effort'],
                                               'chat_mode': MASTER['chat_mode']},
                                    'claude': dict(chat.INFO, models=chat.MODELS, efforts=chat.EFFORTS),
                                    'higgsfield_direct': higgsfield_mcp.connected(),
                                    'prism_lib': {k: PRISM_LIB[k] for k in ('project', 'loading', 'error', 'rev', 't')},
                                    'unity': unity_status()})
        if u.path == '/prism/preview':
            data = prism_preview((q.get('p') or [''])[0])
            if not data:
                return self._send(404, {'error': 'preview'})
            return self._send(200, data, 'image/png' if data[:4] == b'\x89PNG' else 'image/jpeg', {'Cache-Control': 'max-age=300'})
        m = re.fullmatch(r'/hf/([0-9a-fA-F-]{8,64})', u.path)
        if m:
            try:
                data, ctype = hf_thumb(m.group(1))
            except Exception:  # noqa: BLE001
                data = None
            if not data:
                return self._send(404, {'error': 'image'})
            return self._send(200, data, ctype, {'Cache-Control': 'max-age=86400'})
        m = re.fullmatch(r'/files/([0-9a-f]{10})/(.+)', u.path)
        if m:
            j = job(m.group(1))
            if not j:
                return self._send(404, {'error': 'job'})
            base = os.path.realpath(j['out_dir'])
            p = os.path.realpath(os.path.join(base, urllib.parse.unquote(m.group(2))))
            if not p.startswith(base + os.sep) or not os.path.isfile(p):
                return self._send(404, {'error': 'file'})
            ext = os.path.splitext(p)[1].lower()
            ctype = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp',
                     '.glb': 'model/gltf-binary'}.get(ext)
            if not ctype:
                return self._send(404, {'error': 'type'})
            with open(p, 'rb') as f:
                return self._send(200, f.read(), ctype)
        return self._send(404, {'error': 'not found'})

    def do_POST(self):
        if not self._host_ok():
            return self._send(403, {'error': 'host'})
        u = urllib.parse.urlparse(self.path)
        if not self._token_ok({}):
            return self._send(403, {'error': 'token'})
        n = int(self.headers.get('Content-Length') or 0)
        if n > 40 * 1024 * 1024:
            return self._send(413, {'error': 'too large'})
        try:
            d = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self._send(400, {'error': 'json'})
        try:
            if u.path == '/api/jobs':
                return self._send(200, public(new_job(d)))
            if u.path == '/api/tripo-check':
                return self._send(200, {'tripo': tripo_status(force=True)})
            if u.path == '/api/master/chat':
                text = str(d.get('text', '')).strip()
                if not text or len(text) > 4000:
                    raise ValueError('The message is empty or too long.')
                if MASTER['busy']:
                    raise ValueError('Claude is still replying to the previous message.')
                if text.startswith('/') and slash_local(text, MASTER.get, master_set, lambda s: master_add('note', s), master_clear):
                    return self._send(200, {'ok': True})
                MASTER['busy'] = True
                master_add('user', text)
                threading.Thread(target=master_turn, args=(text,), daemon=True).start()
                return self._send(200, {'ok': True})
            if u.path == '/api/master/clear':
                if MASTER['busy']:
                    raise ValueError('Cannot clear while Claude is replying.')
                master_clear()
                return self._send(200, {'ok': True})
            if u.path == '/api/master/chatset':
                chat_set(d, master_set)
                return self._send(200, {'ok': True})
            if u.path == '/api/master/chatstop':
                chat_stop('master')
                return self._send(200, {'ok': True})
            if u.path == '/api/higgsfield/connect':
                webbrowser.open(higgsfield_mcp.connect_url(self.server.server_address[1]))
                return self._send(200, {'ok': True})
            if u.path == '/api/higgsfield/disconnect':
                higgsfield_mcp.disconnect()
                with HF_LOCK:                      # nothing of the account stays readable after disconnecting
                    HF.update(workspace=None, projects=None, t=0, pages={}, urls={})
                hf_save()
                shutil.rmtree(HF_CACHE, ignore_errors=True)
                return self._send(200, {'ok': True})
            if u.path == '/api/higgsfield/projects':
                return self._send(200, hf_projects(force=bool(d.get('force'))))
            if u.path == '/api/higgsfield/images':
                return self._send(200, hf_images(d.get('project_id'), d.get('cursor') or None, force=bool(d.get('force')),
                                                   folder_id=d.get('folder_id') or None))
            if u.path == '/api/unity-project':
                unity_set(d.get('path'))
                return self._send(200, unity_status())
            if u.path == '/api/prism/library':
                return self._send(200, prism_library(force=bool(d.get('force')), project=d.get('project') or None))
            if u.path == '/api/prism-projects':
                return self._send(200, prism_projects(force=bool(d.get('force'))))
            m = re.fullmatch(r'/api/jobs/([0-9a-f]{10})/(cancel|resume|rerun|open|delete|chat|confirm|prism|material|chatset|chatstop)', u.path)
            if m:
                j = job(m.group(1))
                if not j:
                    return self._send(404, {'error': 'no such job'})
                act = m.group(2)
                if act == 'material':                 # the Materyal panel: same free path as the chat's set_material
                    if not os.path.isdir(os.path.join(j['out_dir'], 'substance')):
                        raise ValueError('This object has no material yet; set it when the job finishes.')
                    params = d.get('params') or {}
                    if not isinstance(params, dict) or (not params and not d.get('reset')):
                        raise ValueError('No value has changed.')
                    if d.get('reset'):
                        params = {'reset': True}
                    else:
                        try:
                            material_values(params)              # validates before anything is queued
                        except (SystemExit, TypeError) as e:
                            raise ValueError('Invalid material value: %s' % e)
                    apply_actions(j, [{'type': 'set_material', 'params': params}])
                    return self._send(200, {'ok': True})
                if act == 'prism':
                    if j['status'] in ('queued', 'tripo', 'pipeline'):
                        raise ValueError('The object is still running; send it when it finishes.')
                    if not os.path.isfile(os.path.join(j['out_dir'], '%s_low.fbx' % j['name'])):
                        raise ValueError('This object has no finished result.')
                    req = prism_validate({k: d.get(k) for k in ('project', 'asset_path', 'product', 'comment')})
                    update(j, prism_request=req)
                    schedule(j, 'prism', from_chat=False)
                    chat_note(j, 'Sending to Prism: %s · %s · %s' % (
                        os.path.basename(os.path.dirname(os.path.dirname(req['project']))), req['asset_path'], req['product']))
                    return self._send(200, {'ok': True})
                if act == 'chatset':
                    chat_set(d, lambda k, v: update(j, **{k: v}))
                    return self._send(200, {'ok': True})
                if act == 'chatstop':
                    chat_stop(j['id'])
                    return self._send(200, {'ok': True})
                if act == 'chat':
                    text = str(d.get('text', '')).strip()
                    if not text or len(text) > 4000:
                        raise ValueError('The message is empty or too long.')
                    if j['id'] in CHAT_BUSY:
                        raise ValueError('Claude is still replying to the previous message.')
                    if text.startswith('/') and slash_local(
                            text, j.get, lambda k, v: update(j, **{k: v}), lambda s: chat_note(j, s),
                            lambda: update(j, chat=[], chat_session=None, chat_usage=None)):
                        return self._send(200, {'ok': True})
                    CHAT_BUSY.add(j['id'])
                    chat_add(j, 'user', text)
                    threading.Thread(target=chat_turn, args=(j, text), daemon=True).start()
                    return self._send(200, {'ok': True})
                if act == 'confirm':
                    msg = next((c for c in j.get('chat', []) if c.get('id') == d.get('msg_id') and c.get('role') == 'confirm'), None)
                    if not msg or msg.get('state') != 'pending':
                        raise ValueError('This confirmation is no longer valid.')
                    if not d.get('accept'):
                        msg['state'] = 'declined'
                        update(j)
                        chat_note(j, 'Cancelled: %s' % msg['text'])
                        return self._send(200, {'ok': True})
                    if msg['action']['type'] == 'publish_prism':
                        req = prism_validate(dict(msg['action'].get('params') or {}))
                        msg['state'] = 'approved'
                        update(j, prism_request=req)
                        started = schedule(j, 'prism')
                        chat_note(j, 'Approved, Prism publish %s.' % ('is starting' if started else 'will start when this job finishes'))
                        return self._send(200, {'ok': True})
                    if j.get('paid_request'):
                        raise ValueError('An approved paid job is already waiting for this object.')
                    n = int(j.get('tripo_attempt') or 1) + 1
                    paid = dict(msg['action'].get('params') or {}, action=msg['action']['type'], attempt=n)
                    msg['state'] = 'approved'
                    update(j, tripo_attempt=n, paid_request=paid)
                    started = schedule(j, 'paid')
                    chat_note(j, 'Approved, %s job %s: %s' % ('Hunyuan' if j.get('provider') == 'hunyuan' else 'Tripo',
                                                                 'is starting' if started else 'will start when this job finishes', msg['text']))
                    return self._send(200, {'ok': True})
                if act == 'open':
                    os.startfile(j['out_dir'])                         # noqa: S606  local folder, our own path
                elif act == 'cancel':
                    if j['status'] in ('queued', 'tripo', 'pipeline'):
                        was = j['status']
                        update(j, status='canceled', step='Cancelled', error='')
                        kill_tree(PROCS.get(j['id']))
                        log(j, 'Cancelled' + (' (Tripo tasks that already started may keep running on Tripo)' if was == 'tripo' else ''))
                elif act in ('resume', 'rerun'):
                    if j['status'] in ('tripo', 'pipeline', 'queued'):
                        raise ValueError('The job is already running or queued.')
                    # resume: run again from where it stopped (same Tripo keys = no second charge for finished tasks)
                    # rerun: only the free part (align, Painter, render) with the models already downloaded
                    update(j, status='queued', step='Queued', error='', resume='pipeline' if act == 'rerun' else None)
                    log(j, 'Queued again (%s)' % ('no credits: only align + Painter' if act == 'rerun' else 'from where it stopped'))
                    WAKE.set()
                elif act == 'delete':
                    if j['status'] in ('tripo', 'pipeline'):
                        raise ValueError('A running job cannot be deleted; cancel it first.')
                    with LOCK:
                        JOBS.remove(j)
                    save_jobs()                                          # the run folder on disk is kept
                return self._send(200, {'ok': True})
        except ValueError as e:
            return self._send(400, {'error': str(e)})
        return self._send(404, {'error': 'not found'})


# ------------------------------------------------------------------ start
def open_window(url):
    edge = [p for p in (os.path.join(os.environ.get('ProgramFiles(x86)', ''), 'Microsoft', 'Edge', 'Application', 'msedge.exe'),
                        os.path.join(os.environ.get('ProgramFiles', ''), 'Microsoft', 'Edge', 'Application', 'msedge.exe'))
            if os.path.isfile(p)]
    if edge:
        subprocess.Popen([edge[0], '--app=' + url, '--window-size=1280,900'])
    else:
        webbrowser.open(url)


def running_instance():
    try:
        with open(INSTANCE, encoding='utf-8') as f:
            inst = json.load(f)
        import urllib.request
        req = urllib.request.Request('http://127.0.0.1:%d/api/ping' % inst['port'], headers={'X-Token': inst['token']})
        with urllib.request.urlopen(req, timeout=2) as r:
            return inst if r.status == 200 else None
    except Exception:  # noqa: BLE001
        return None


def fix_streams():
    for s in (sys.stdout, sys.stderr):    # Windows consoles / pipes may be cp1252: never crash on Turkish text
        try:
            if s is not None:
                s.reconfigure(encoding='utf-8' if not s.isatty() else s.encoding, errors='replace')
        except (AttributeError, ValueError):
            pass


def start():
    """Start the server and the job worker in background threads. Returns (url, stop). Used by app/main.py (window)."""
    os.makedirs(APP_DIR, exist_ok=True)
    load_jobs()
    master_load()
    hf_load()
    prism_lib_load()
    save_jobs()
    srv = None
    for port in PORTS:
        try:
            srv = ThreadingHTTPServer(('127.0.0.1', port), Handler)
            break
        except OSError:
            continue
    if not srv:
        raise SystemExit('No free port found (8765-8784).')
    port = srv.server_address[1]
    with open(INSTANCE, 'w', encoding='utf-8') as f:
        json.dump({'port': port, 'token': TOKEN, 'pid': os.getpid()}, f)
    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=tripo_status, daemon=True).start()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    WAKE.set()

    def stop():
        srv.shutdown()
        for p in list(PROCS.values()):
            kill_tree(p)
        try:
            with open(INSTANCE, encoding='utf-8') as f:
                if json.load(f).get('pid') == os.getpid():
                    os.remove(INSTANCE)
        except (OSError, ValueError):
            pass
    return 'http://127.0.0.1:%d/?t=%s' % (port, TOKEN), stop


def main():
    """Console mode (python app/server.py): the page opens in an Edge app window."""
    fix_streams()
    inst = running_instance()
    if inst and '--new' not in sys.argv:
        print('MenaProp is already open; opening a window.')
        open_window('http://127.0.0.1:%d/?t=%s' % (inst['port'], inst['token']))
        return
    url, stop = start()
    print('MenaProp %s is running: closing this window also closes the app.' % VERSION)
    if '--no-window' not in sys.argv:
        open_window(url)
    else:
        print(url)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        stop()


if __name__ == '__main__':
    main()
