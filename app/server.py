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
    raise SystemExit('MenaProp klasörü bulunamadı (run_prop.py). MenaProp.exe, MenaProp klasörünün içinde olmalı.')


ROOT = find_root()
RES = os.path.join(getattr(sys, '_MEIPASS', ''), 'app') if FROZEN else HERE   # index.html + vendor/
sys.path.insert(0, HERE)
sys.path.insert(1, ROOT)
import tripo_agent  # noqa: E402
import chat  # noqa: E402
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
            j.update(status='failed', error='Uygulama iş sürerken kapandı. "Devam et" ile sürdürebilirsin.')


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
        raise ValueError('Asset adı sadece harf, rakam ve _ olabilir (en fazla 60).')
    mode = d.get('mode', 'tripo')
    face_limit = int(d.get('faceLimit', 5000))
    if not 500 <= face_limit <= 5000:
        raise ValueError('Yüz sınırı 500 ile 5000 arasında olmalı.')
    high_faces = int(d.get('highFaces', 1000000))
    if not 20000 <= high_faces <= 2000000:
        raise ValueError('High-poly yüz sayısı 20k ile 2M arasında olmalı.')
    size_log2 = int(d.get('sizeLog2', 10))
    if size_log2 not in (10, 11):
        raise ValueError('Texture boyutu 1024 ya da 2048 olmalı.')
    cfg = config()
    out = os.path.join(cfg['runs'], name + '_tripo')
    n = 2
    while os.path.exists(out) or any(j.get('out_dir') == out for j in JOBS):
        out = os.path.join(cfg['runs'], '%s_tripo_%d' % (name, n)); n += 1
    os.makedirs(os.path.join(out, 'input'), exist_ok=True)
    jid = uuid.uuid4().hex[:10]
    j = {'id': jid, 'name': name, 'mode': mode, 'status': 'queued', 'step': 'Sırada', 'created': now_ms(),
         'settings': {'faceLimit': face_limit, 'highFaces': high_faces, 'sizeLog2': size_log2},
         'out_dir': out, 'log': [], 'tripo': {}}
    if mode == 'tripo':
        m = re.match(r'data:image/(png|jpeg|webp);base64,(.+)', str(d.get('image', '')), re.S)
        if not m:
            raise ValueError('Görsel PNG, JPG ya da WebP olmalı.')
        data = base64.b64decode(m.group(2))
        if len(data) > 20 * 1024 * 1024:
            raise ValueError('Görsel 20 MB sınırının üstünde.')
        ext = {'png': '.png', 'jpeg': '.jpg', 'webp': '.webp'}[m.group(1)]
        img = os.path.join(out, 'input', name + ext)
        with open(img, 'wb') as f:
            f.write(data)
        j['image'] = os.path.relpath(img, out)
    elif mode == 'files':
        hf, lf = str(d.get('highFile', '')).strip('" '), str(d.get('lowFile', '')).strip('" ')
        for p in (hf, lf) if lf else (hf,):        # low optional: without it the low is made from the high
            if os.path.splitext(p)[1].lower() not in ('.glb', '.fbx') or not os.path.isfile(p):
                raise ValueError('Model dosyası bulunamadı ya da .glb/.fbx değil: %s' % p)
        j.update(high_file=hf, low_file=lf)
    else:
        raise ValueError('bilinmeyen iş türü')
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
    update(j, status='tripo', step='Tripo: başlıyor (Claude Code)')
    if paid:
        log(j, 'Sohbetten onaylanan ücretli iş: %s' % ('yeni HD model' if paid['action'] == 'regenerate' else 'yeni texture'))
    elif have.get('hd_model_id'):
        log(j, 'Texture\'lı HD model zaten var: sadece indirme linki alınıyor (kredisiz)')
    elif have.get('high_model_id'):
        log(j, 'Eski işin HD modeli var: ona texture ekleniyor (bir ücretli iş)')
    else:
        log(j, 'Tripo başladı: texture\'lı HD v3.5 model (bir ücretli iş)')
    last = {'label': None}

    def step(label, tool):
        if label != last['label']:
            last['label'] = label
            update(j, step=label)
            log(j, label)

    res = tripo_agent.run(os.path.join(j['out_dir'], j['image']), 'mp-%s-%s' % (j['name'], j['id']),
                          s['highFaces'], os.path.join(APP_DIR, 'agent'), step,
                          on_proc=lambda p: PROCS.__setitem__(j['id'], p), existing=have, paid=paid)
    ids = dict(have)
    if res.get('hd_model_id'):
        if paid and ids.get('hd_model_id') and ids['hd_model_id'] != res['hd_model_id']:
            ids.setdefault('previous_hd', []).append(ids['hd_model_id'])
        ids['hd_model_id'] = res['hd_model_id']
    update(j, tripo=ids)
    if not res.get('ok') or not res.get('high_url'):
        raise RuntimeError('Tripo: %s' % (res.get('error') or 'model linki gelmedi'))
    log(j, 'Tripo tamam: texture\'lı HD %s' % ids.get('hd_model_id', '?')[-8:])
    return res['high_url']


def run_pipeline(j, high_url=None, material_only=False):
    s = j['settings']
    update(j, status='pipeline', step='Materyal yeniden üretiliyor' if material_only else 'Modeller hazırlanıyor')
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
            raise RuntimeError('İndirilmiş model yok; önce Tripo adımı bitmeli.')
        cmd += ['--high-file', os.path.join(src, hs[0])]
    steps = [('aligning', 'Blender: low, high üstüne hizalanıyor'), ('making the low', 'Blender: low, HD\'den çıkarılıyor + renk bake'),
             ('Substance Painter', 'Substance Painter: bake + materyal + export'),
             ('Painter started', 'Substance Painter çalışıyor (gizli)'), ('result: OK', 'Render ve maps hazırlanıyor'),
             ('downloaded', 'Modeller indirildi')]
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
        raise RuntimeError((summ or {}).get('error') or 'run_prop.py hata verdi (çıkış %s)' % p.returncode)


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
    roots = [os.environ.get('PRISM_ROOT') or '', r'C:\Program Files\Prism2', r'C:\Prism2']
    for r in roots:
        found = sorted(glob.glob(os.path.join(r, 'Python3*', 'python.exe'))) if r else []
        if found and os.path.isfile(os.path.join(r, 'Scripts', 'PrismCore.py')):
            return found[-1]
    return None


def prism_cmd(*args):
    py = prism_python()
    if not py:
        raise RuntimeError('Prism bulunamadı (C:\\Program Files\\Prism2).')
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
        raise ValueError('Prism projesi bulunamadı (sürücü bağlı mı?): %s' % proj)
    req['asset_path'] = str(req.get('asset_path') or '').strip().strip('/\\').replace('\\', '/')
    if not re.fullmatch(PRISM_ASSET_RE, req['asset_path']):
        raise ValueError('Asset yolu harf, rakam, _ ve / olabilir (ör. Props/compass1).')
    req['product'] = str(req.get('product') or '').strip()
    if not re.fullmatch(PRISM_PRODUCT_RE, req['product']):
        raise ValueError('Product adı harf, rakam ve _ olabilir.')
    req['comment'] = str(req.get('comment') or '').strip()[:300]
    return req


def prism_defaults(j):
    pr = j.get('prism') or {}
    return {'project': pr.get('project') or settings_get().get('prism_project'),
            'asset_path': pr.get('asset_path') or 'Props/%s' % j['name'],
            'product': pr.get('product') or '%s_model' % j['name']}


def run_prism(j, req):
    """Unity FBX (maps embedded) in Blender, then a new product version in the Prism project."""
    sub =os.path.join(j['out_dir'], 'substance')
    maps = {k: os.path.join(sub, '%s_%s.png' % (j['name'], k)) for k in ('AlbedoTransparency', 'MetallicSmoothness', 'Normal')}
    low = os.path.join(j['out_dir'], '%s_low.fbx' % j['name'])
    for f in [low] + list(maps.values()):
        if not os.path.isfile(f):
            raise RuntimeError('Prism için dosya eksik: %s (önce iş bitmeli)' % os.path.basename(f))
    cfg = config()
    if not cfg.get('blender'):
        raise RuntimeError('Blender bulunamadı.')
    update(j, status='pipeline', step='Prism: Unity FBX hazırlanıyor')
    log(j, 'Prism: Unity FBX (texture\'lar gömülü) hazırlanıyor')
    pdir = os.path.join(j['out_dir'], 'prism')
    os.makedirs(pdir, exist_ok=True)
    fbx = os.path.join(pdir, '%s_unity.fbx' % j['name'])
    p = subprocess.run([cfg['blender'], '--background', '--factory-startup', '--python',
                        os.path.join(ROOT, 'tripo', 'make_unity_fbx.py'), '--', low, fbx, j['name'],
                        maps['AlbedoTransparency'], maps['MetallicSmoothness'], maps['Normal']],
                       capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN)
    if p.returncode != 0 or not os.path.isfile(fbx):
        raise RuntimeError('Unity FBX yapılamadı: %s' % (p.stdout + p.stderr).strip()[-300:])
    update(j, step='Prism: yayınlanıyor')
    log(j, 'Prism: %s · %s · %s yayınlanıyor' % (os.path.basename(os.path.dirname(os.path.dirname(req['project']))),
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
        raise RuntimeError('Prism yayını başarısız: %s' % ('; '.join(errors)[-300:] or 'çıkış %s' % p.returncode))
    hist = ((j.get('prism') or {}).get('history') or [])[-19:]
    hist.append({'version': result['version'], 'project': result['project'], 'asset_path': result['asset_path'],
                 'product': result['product'], 't': now_ms(), 'comment': req.get('comment') or ''})
    update(j, prism={'project': req['project'], 'project_name': result['project'], 'asset_path': result['asset_path'],
                     'product': result['product'], 'version': result['version'], 'history': hist})
    settings_set(prism_project=req['project'])
    log(j, 'Prism tamam: %s %s %s' % (result['asset_path'], result['product'], result['version']))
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
                    update(j, status='done', step='Bitti', error='')
                    chat_add(j, 'prism', 'Prism\'e gönderildi: %s · %s · %s %s' % (
                        r['project'], r['asset_path'], r['product'], r['version']), prism=r)
                except Exception as e:  # noqa: BLE001
                    if j.get('status') != 'canceled':
                        update(j, status='done', step='Bitti', error='')
                        log(j, 'Prism HATA: %s' % e)
                        chat_note(j, 'Prism\'e gönderilemedi: %s' % str(e)[:300])
                finally:
                    PROCS.pop(j['id'], None)
                    follow = j.pop('followup', None)
                    if follow and j.get('status') != 'canceled':
                        schedule(j, follow)
                continue
            try:
                if want == 'paid':
                    run_pipeline(j, run_tripo(j, paid=j.pop('paid_request')))
                elif want == 'material':
                    run_pipeline(j, material_only=True)
                elif j['mode'] == 'tripo' and want != 'pipeline':
                    run_pipeline(j, run_tripo(j))
                else:
                    run_pipeline(j)
                update(j, status='done', step='Bitti', error='', finished=now_ms())
                log(j, 'Bitti')
                # the chat-centred UI shows every finished run as a result card in the object's conversation
                chat_add(j, 'result', {'material': 'Materyal güncellendi.',
                                       'pipeline': 'Yeniden çalıştırma bitti.',
                                       'paid': 'Tripo işi ve devamı bitti.'}.get(want, 'Hazır.') if (from_chat or want)
                         else 'Hazır.', finished=j['finished'])
            except Exception as e:  # noqa: BLE001  every failure ends up on the job card
                if j.get('status') == 'canceled':
                    continue
                update(j, status='failed', step='Hata', error=str(e)[:600], finished=now_ms())
                log(j, 'HATA: %s' % e)
                chat_note(j, 'Çalıştırma başarısız oldu: %s' % str(e)[:300])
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
    update(j, status='queued', step='Sırada', error='', resume=kind, from_chat=from_chat)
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
                chat_note(j, 'Materyal %s: %s' % ('sıfırlanıyor' if not new else 'değişiyor',
                                                  ', '.join('%s=%s' % (k, json.dumps(v)) for k, v in params.items()))
                          + ('' if started else ' (iş bitince çalışacak)'))
            elif kind == 'rerun':
                s = dict(j['settings'])
                if 'faceLimit' in params:
                    s['faceLimit'] = max(500, min(5000, int(params['faceLimit'])))
                if 'sizeLog2' in params and int(params['sizeLog2']) in (10, 11):
                    s['sizeLog2'] = int(params['sizeLog2'])
                update(j, settings=s)
                started = schedule(j, 'pipeline')
                chat_note(j, 'Kredisiz yeniden çalıştırma: %d yüz, %d px%s' % (s['faceLimit'], 2 ** s['sizeLog2'],
                                                                             '' if started else ' (iş bitince)'))
            elif kind == 'publish_prism':
                req = dict(prism_defaults(j))
                req.update({k: str(params[k]) for k in ('asset_path', 'product', 'comment') if params.get(k)})
                if not req.get('project'):
                    chat_note(j, 'Prism projesi seçili değil: sonuç kartındaki "Prism\'e gönder" ile bir kez seç.')
                    continue
                prism_validate(req)
                name = os.path.basename(os.path.dirname(os.path.dirname(req['project'])))
                text = a.get('summary') or 'Prism\'e gönder: %s · %s · %s' % (name, req['asset_path'], req['product'])
                chat_add(j, 'confirm', text, action={'type': kind, 'params': req}, state='pending')
            elif kind in chat.PAID:
                if j['mode'] != 'tripo':
                    chat_note(j, 'Bu iş kendi dosyalarınla yapıldı; Tripo adımı yok.')
                    continue
                p = {k: params[k] for k in ('highFaces', 'texture_quality', 'texture_prompt') if k in params}
                if kind == 'retexture' and not (j.get('tripo') or {}).get('hd_model_id'):
                    chat_note(j, 'Yeniden boyamak için önce bir HD model gerekli.')
                    continue
                text = a.get('summary') or ('Yeni HD model üret' if kind == 'regenerate' else 'Yeni texture üret')
                chat_add(j, 'confirm', text, action={'type': kind, 'params': p}, state='pending')
        except (SystemExit, ValueError, TypeError) as e:
            chat_note(j, 'Uygulanamadı (%s): %s' % (kind, e))


def chat_turn(j, text):
    def progress(label):
        update(j, chat_thinking=label)
    try:
        update(j, chat_thinking='düşünüyor')
        view = dict(j, prism_defaults=prism_defaults(j))      # read-only copy with what the chat should know
        reply, actions, session = chat.run_turn(view, text, MATERIAL_PARAMS, progress)
        if session:
            update(j, chat_session=session)
        chat_add(j, 'assistant', reply or '(boş yanıt)')
        apply_actions(j, actions)
    except Exception as e:  # noqa: BLE001
        chat_note(j, 'Claude yanıt veremedi: %s' % str(e)[:300])
    finally:
        CHAT_BUSY.discard(j['id'])
        update(j, chat_thinking=None)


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
                                    'material_params': {k: v[0] for k, v in MATERIAL_PARAMS.items()}})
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
            if u.path == '/api/prism-projects':
                return self._send(200, prism_projects(force=bool(d.get('force'))))
            m = re.fullmatch(r'/api/jobs/([0-9a-f]{10})/(cancel|resume|rerun|open|delete|chat|confirm|prism|material)', u.path)
            if m:
                j = job(m.group(1))
                if not j:
                    return self._send(404, {'error': 'iş yok'})
                act = m.group(2)
                if act == 'material':                 # the Materyal panel: same free path as the chat's set_material
                    if not os.path.isdir(os.path.join(j['out_dir'], 'substance')):
                        raise ValueError('Bu objenin henüz materyali yok; iş bitince ayarla.')
                    params = d.get('params') or {}
                    if not isinstance(params, dict) or (not params and not d.get('reset')):
                        raise ValueError('Değişen bir değer yok.')
                    if d.get('reset'):
                        params = {'reset': True}
                    else:
                        try:
                            material_values(params)              # validates before anything is queued
                        except (SystemExit, TypeError) as e:
                            raise ValueError('Geçersiz materyal değeri: %s' % e)
                    apply_actions(j, [{'type': 'set_material', 'params': params}])
                    return self._send(200, {'ok': True})
                if act == 'prism':
                    if j['status'] in ('queued', 'tripo', 'pipeline'):
                        raise ValueError('Obje hâlâ çalışıyor; bitince gönder.')
                    if not os.path.isfile(os.path.join(j['out_dir'], '%s_low.fbx' % j['name'])):
                        raise ValueError('Bu objenin bitmiş bir sonucu yok.')
                    req = prism_validate({k: d.get(k) for k in ('project', 'asset_path', 'product', 'comment')})
                    update(j, prism_request=req)
                    schedule(j, 'prism', from_chat=False)
                    chat_note(j, 'Prism\'e gönderiliyor: %s · %s · %s' % (
                        os.path.basename(os.path.dirname(os.path.dirname(req['project']))), req['asset_path'], req['product']))
                    return self._send(200, {'ok': True})
                if act == 'chat':
                    text = str(d.get('text', '')).strip()
                    if not text or len(text) > 4000:
                        raise ValueError('Mesaj boş ya da çok uzun.')
                    if j['id'] in CHAT_BUSY:
                        raise ValueError('Claude hâlâ önceki mesajı yanıtlıyor.')
                    CHAT_BUSY.add(j['id'])
                    chat_add(j, 'user', text)
                    threading.Thread(target=chat_turn, args=(j, text), daemon=True).start()
                    return self._send(200, {'ok': True})
                if act == 'confirm':
                    msg = next((c for c in j.get('chat', []) if c.get('id') == d.get('msg_id') and c.get('role') == 'confirm'), None)
                    if not msg or msg.get('state') != 'pending':
                        raise ValueError('Bu onay artık geçerli değil.')
                    if not d.get('accept'):
                        msg['state'] = 'declined'
                        update(j)
                        chat_note(j, 'Vazgeçildi: %s' % msg['text'])
                        return self._send(200, {'ok': True})
                    if msg['action']['type'] == 'publish_prism':
                        req = prism_validate(dict(msg['action'].get('params') or {}))
                        msg['state'] = 'approved'
                        update(j, prism_request=req)
                        started = schedule(j, 'prism')
                        chat_note(j, 'Onaylandı, Prism\'e gönderim %s.' % ('başlıyor' if started else 'bu iş bitince başlayacak'))
                        return self._send(200, {'ok': True})
                    if j.get('paid_request'):
                        raise ValueError('Bu obje için onaylanmış bir ücretli iş zaten bekliyor.')
                    n = int(j.get('tripo_attempt') or 1) + 1
                    paid = dict(msg['action'].get('params') or {}, action=msg['action']['type'], attempt=n)
                    msg['state'] = 'approved'
                    update(j, tripo_attempt=n, paid_request=paid)
                    started = schedule(j, 'paid')
                    chat_note(j, 'Onaylandı, Tripo işi %s: %s' % ('başlıyor' if started else 'bu iş bitince başlayacak', msg['text']))
                    return self._send(200, {'ok': True})
                if act == 'open':
                    os.startfile(j['out_dir'])                         # noqa: S606  local folder, our own path
                elif act == 'cancel':
                    if j['status'] in ('queued', 'tripo', 'pipeline'):
                        was = j['status']
                        update(j, status='canceled', step='İptal edildi', error='')
                        kill_tree(PROCS.get(j['id']))
                        log(j, 'İptal edildi' + (' (başlamış Tripo işleri Tripo tarafında sürebilir)' if was == 'tripo' else ''))
                elif act in ('resume', 'rerun'):
                    if j['status'] in ('tripo', 'pipeline', 'queued'):
                        raise ValueError('İş zaten sürüyor ya da sırada.')
                    # resume: run again from where it stopped (same Tripo keys = no second charge for finished tasks)
                    # rerun: only the free part (align, Painter, render) with the models already downloaded
                    update(j, status='queued', step='Sırada', error='', resume='pipeline' if act == 'rerun' else None)
                    log(j, 'Tekrar sıraya alındı (%s)' % ('kredisiz: sadece hizalama + Painter' if act == 'rerun' else 'kaldığı yerden'))
                    WAKE.set()
                elif act == 'delete':
                    if j['status'] in ('tripo', 'pipeline'):
                        raise ValueError('Çalışan iş silinemez; önce iptal et.')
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
    save_jobs()
    srv = None
    for port in PORTS:
        try:
            srv = ThreadingHTTPServer(('127.0.0.1', port), Handler)
            break
        except OSError:
            continue
    if not srv:
        raise SystemExit('Boş port bulunamadı (8765-8784).')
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
        print('MenaProp zaten açık; pencere açılıyor.')
        open_window('http://127.0.0.1:%d/?t=%s' % (inst['port'], inst['token']))
        return
    url, stop = start()
    print('MenaProp %s çalışıyor: bu pencereyi kapatınca uygulama da kapanır.' % VERSION)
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
