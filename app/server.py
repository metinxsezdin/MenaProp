# MenaProp app: the whole pipeline from one window (2026-12-05).
#   python -I app/server.py            -> opens the app in an Edge app window (development; users run MenaProp.exe)
# A small local web server (127.0.0.1 only, standard library only) plus a page shown in an Edge app window.
# Jobs: image in -> Tripo (Claude Code, headless, app/tripo_agent.py) -> run_prop.py (align, Painter bake, render)
# -> results in the window. One job runs at a time (Painter runs one project at a time); the rest wait in the queue.
# State lives in %LOCALAPPDATA%/PropPipeline/app/jobs.json; outputs in <runs>/<name>_tripo/ as before.
import base64
import glob
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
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
# run_prop (imported below) finds designer/prop_material.sbsar and its other files from PROP_ROOT; inside MenaProp.exe
# its own __file__ is in the bundle, where they are not (the Designer preview said "sbsrender is not on this computer").
os.environ['PROP_ROOT'] = ROOT
RES =os.path.join(getattr(sys, '_MEIPASS', ''), 'app') if FROZEN else HERE   # index.html + vendor/
sys.path.insert(0, HERE)
sys.path.insert(1, ROOT)
import tripo_agent  # noqa: E402
import chat  # noqa: E402
import hunyuan3d  # noqa: E402
import higgsfield_mcp  # noqa: E402
import notes_plan  # noqa: E402
import remote  # noqa: E402
import localllm  # noqa: E402
import localjobs  # noqa: E402
import riganim  # noqa: E402
import character  # noqa: E402
import unity_agent  # noqa: E402
import machine  # noqa: E402
import shared  # noqa: E402
import credits  # noqa: E402
import moves  # noqa: E402
import notes  # noqa: E402
import material_agent  # noqa: E402
import archive  # noqa: E402
import deletes  # noqa: E402
import trash  # noqa: E402
import ben2  # noqa: E402
import idmap  # noqa: E402
import nomad  # noqa: E402
import versions  # noqa: E402
import parts  # noqa: E402
import looks  # noqa: E402
import variants  # noqa: E402
from run_prop import MATERIAL_PARAMS, material_values, painter_open, PAINTER_OPEN, TRIPO_HOSTS  # noqa: E402
import run_prop  # noqa: E402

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
        j.pop('takeover', None)            # closed while its files were being copied here: it is still elsewhere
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
    if 'status' in kw:                     # a job started or ended: tell the shared drive now, not at the next round
        SHARE_WAKE.set()


def log(j, line):
    with LOCK:
        j.setdefault('log', []).append(time.strftime('%H:%M:%S ') + line)
        j['log'] = j['log'][-300:]
        j['updated'] = now_ms()
    save_jobs()


# ------------------------------------------------------------------ paid generator jobs (what each object cost)
# Every paid step is recorded when it is submitted: job['costs'] per object, plus an app-wide ledger (costs.json) so
# the month total still counts objects that were removed from the list. No money amounts: credit prices are not known.
COSTS_FILE = os.path.join(APP_DIR, 'costs.json')
COSTS = []
PAID_TRIPO = {'tripo_image_to_model': 'tripo_model', 'tripo_multiview_to_model': 'tripo_model',
              'tripo_generate_multiview_images': 'tripo_views', 'tripo_texture_model': 'tripo_texture'}


def costs_load():
    global COSTS
    try:
        with open(COSTS_FILE, encoding='utf-8') as f:
            COSTS = json.load(f)
    except (OSError, ValueError):
        COSTS = []


def cost_add(j, kind, dedupe=True, key=None, price=None):
    """Record one paid step of j. A resumed Tripo run calls the same tool with the same idempotency key and is not
    charged again, so Tripo steps count once per (kind, attempt); a candidate counts once per key (its own task)."""
    attempt = int(j.get('tripo_attempt') or 1)
    with LOCK:
        costs = j.setdefault('costs', [])
        if key:
            if any(c.get('key') == key for c in costs):
                return
        elif dedupe and any(c.get('kind') == kind and c.get('attempt') == attempt for c in costs):
            return
        c = {'kind': kind, 't': now_ms(), 'attempt': attempt,
             'credits': price if price is not None else credits.price(kind, key)}      # reference price (top bar estimate)
        if key:
            c['key'] = key
        costs.append(c)
        COSTS.append(dict(c, job=j['id'], name=j['name']))
        try:
            os.makedirs(APP_DIR, exist_ok=True)
            tmp = COSTS_FILE + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(COSTS[-5000:], f, ensure_ascii=False)
            os.replace(tmp, COSTS_FILE)
        except OSError:
            pass
    save_jobs()
    credits.WAKE.set()                     # read the live balances again soon


def costs_month():
    """Paid jobs of the current calendar month (local time), per kind."""
    t = time.localtime()
    start = time.mktime((t.tm_year, t.tm_mon, 1, 0, 0, 0, 0, 0, -1)) * 1000
    out = {}
    with LOCK:
        for c in COSTS:
            if c.get('t', 0) >= start:
                out[c['kind']] = out.get(c['kind'], 0) + 1
                if str(c['kind']).startswith('tripo'):     # reference prices, Tripo only
                    out['_credits'] = out.get('_credits', 0) + (c['credits'] if 'credits' in c else credits.price(c['kind'], c.get('key')))
                elif c['kind'] in ('higgsfield_image', 'higgsfield_video'):
                    out['_hf_credits'] = out.get('_hf_credits', 0) + (c.get('credits') or 0)
    return out


def config():
    try:
        with open(CFG, encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        return machine.write_config(ROOT)          # first start on this computer: find the programs once
    if isinstance(d, dict) and 'zbrush' not in d:   # a config from before ZBrush was looked up (2026-12-06): once
        d['zbrush'] = machine.find_zbrush().replace('\\', '/')
        try:
            tmp = CFG + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            os.replace(tmp, CFG)
        except OSError:
            pass
    return d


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
FACE_MAX = 50000          # low-poly face limit (2026-12-06: was 5000, the user raised it for bigger props)
CAND_MAX = {'p1': 20000, 'p2': 20000, 'remesh': 50000, 'smart': 20000}      # what each Tripo tool accepts


def new_job(d):
    name = str(d.get('name', '')).strip()
    if not re.fullmatch(r'[A-Za-z0-9_]{1,60}', name):
        raise ValueError('The asset name can only have letters, digits and _ (60 at most).')
    mode = d.get('mode', 'tripo')
    char = d.get('kind') == 'character'          # a four-legged animal (2026-12-09): character.py, char_* below
    if char and d.get('provider', 'tripo') != 'tripo':
        raise ValueError('A character is made with Tripo (Smart Mesh P2) or from your own model file.')
    face_limit = int(d.get('faceLimit', 5000))
    if not 500 <= face_limit <= FACE_MAX:
        raise ValueError('The face limit must be between 500 and %d.' % FACE_MAX)
    high_faces = int(d.get('highFaces', 1000000))
    if not 20000 <= high_faces <= 2000000:
        raise ValueError('The high-poly face count must be between 20k and 2M.')
    size_log2 = int(d.get('sizeLog2', 12))         # 4096 by default (2026-12-06; was 1024)
    if size_log2 not in (10, 11, 12):
        raise ValueError('The texture size must be 1024, 2048 or 4096.')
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
    try:
        jid = uuid.uuid4().hex[:10]
        hold = (bool(d.get('hold')) or char) and mode == 'tripo'   # several images at once / a character: its own approval first
        j = {'id': jid, 'name': name, 'mode': mode, 'status': 'waiting' if hold else 'queued',
             'step': 'Waiting for approval' if hold else 'Queued', 'created': now_ms(),
             'settings': {'faceLimit': face_limit, 'highFaces': high_faces, 'sizeLog2': size_log2,
                          'material': d.get('material') if d.get('material') in ('auto', 'painter', 'designer') else 'auto',
                          'multiview': bool(d.get('multiview')) and mode == 'tripo' and provider == 'tripo'},
             'out_dir': out, 'log': [], 'tripo': {}, 'provider': provider if mode == 'tripo' else None,
             'prism_asset': prism_asset or None}
        # the model first, then the texture after a question: which image to texture it from (the concept, or another
        # image: its Higgsfield references, any Higgsfield image, a file). Asked every time (2026-12-06; before, only with
        # "approve the model"). Same price: HD without texture 30 + texture 10 = textured HD 40. Tripo only, and not
        # with the four-views route (kept to the one path that was tried).
        j['settings']['approveModel'] = mode == 'tripo' and provider == 'tripo' and not j['settings']['multiview'] and d.get('approveModel') is not False
        if char:
            j['kind'] = 'character'
            j['settings'].update(multiview=False, approveModel=False)
            j['character'] = {'step': 'model', 'animal': re.sub(r'[^A-Za-z0-9 \-]', '', str(d.get('animal') or ''))[:40].strip() or 'animal',
                              'video': d.get('video') if d.get('video') in CHAR_VIDEO else 'local', 'unity': d.get('unity') is not False,
                              'fur': {'on': bool(d.get('fur'))}}
            if d.get('source') == 'prism':      # a finished character from Prism (import_character): nothing is made again
                j['character'].update(source='prism', fur={'on': True, 'done': True})
                j['imported'] = d.get('imported') or {}
        if mode == 'tripo':
            if d.get('higgsfield_id'):
                src = HF['urls'].get(str(d['higgsfield_id']))
                if not src:
                    raise ValueError('Pick the Higgsfield image again.')
                data = hf_fetch(src['url'])
                ext = '.' + src['url'].lower().rsplit('.', 1)[-1].replace('jpeg', 'jpg')
                j['higgsfield'] = {'id': src['id'], **({'folder': src['folder']} if src.get('folder') else {})}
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
            cm = re.match(r'data:image/(png|jpeg|webp);base64,(.+)', str(d.get('concept') or ''), re.S)
            if cm and isinstance(d.get('clean'), dict):        # the original concept stays next to the clean image
                with open(os.path.join(out, 'input', '%s_concept.%s' % (name, cm.group(1).replace('jpeg', 'jpg'))), 'wb') as f:
                    f.write(base64.b64decode(cm.group(2)))
            if isinstance(d.get('clean'), dict):
                j['clean_image'] = {k: d['clean'].get(k) for k in ('model', 'label', 'job', 'look') if k != 'look' or d['clean'].get(k)}
                if d['clean'].get('model') not in ('ben2', 'crop') and re.fullmatch(r'[0-9a-f-]{36}', str(d['clean'].get('job') or '')):
                    j['higgsfield'] = {'id': d['clean']['job']}   # the redraw is the source: its prompt can be edited later
        elif mode == 'files':
            hf, lf = str(d.get('highFile', '')).strip('" '), str(d.get('lowFile', '')).strip('" ')
            if char:
                lf = ''                                # a character is rigged as it is: there is no low
            for p in (hf, lf) if lf else (hf,):        # low optional: without it the low is made from the high
                if os.path.splitext(p)[1].lower() not in ('.glb', '.fbx') or not os.path.isfile(p):
                    raise ValueError('Model file not found or not .glb/.fbx: %s' % p)
            j.update(high_file=hf, low_file=lf)
        else:
            raise ValueError('unknown job type')
    except Exception:
        shutil.rmtree(out, ignore_errors=True)       # nothing was started: do not leave an empty <name>_tripo folder
        raise
    with LOCK:
        JOBS.insert(0, j)
    save_jobs()
    if j.get('higgsfield') and higgsfield_mcp.connected():
        hf_source_keep_later(j)                  # its prompt and references, kept in the object's folder (free)
    if j.get('clean_image') and j['clean_image'].get('model') not in ('ben2', 'crop'):   # paid before the object existed (BEN2, a crop: free)
        c = d['clean'].get('credits')
        cost_add(j, 'higgsfield_image', dedupe=False, price=float(c) if isinstance(c, (int, float)) else None)
    if hold:
        what = ('Tripo: a Smart Mesh P2 character model, 25000 faces, symmetric, textured (one paid job); then the check, '
                'the rig and the clips (free)' if char else
                'Hunyuan: textured HD model (one paid job)' if provider == 'hunyuan' else
                'Tripo: four views, then a textured HD model (two paid jobs)' if j['settings']['multiview'] else
                'Tripo: the HD model first; its texture after you choose its image (two paid jobs)'
                if j['settings']['approveModel'] else 'Tripo: textured HD model (one paid job)')
        chat_add(j, 'confirm', 'Start %s. %s' % (name, what), action={'type': 'start', 'params': {}}, state='pending')
    WAKE.set()
    return j


def kill_tree(p):
    if p and p.poll() is None:
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def run_tripo(j, paid=None, geometry_only=False):
    """Returns the HD model's download link. geometry_only (the stop before the texture): the model without its
    texture; when it exists already only its link is read again."""
    s = j['settings']
    have = j.get('tripo') or {}
    update(j, status='tripo', step='Tripo: starting (Claude Code)')
    if geometry_only:
        log(j, 'The model exists already: only reading its download link (no credits)' if have.get('high_model_id')
            else 'Tripo started: HD v3.5 model without texture (one paid job); the texture waits for your approval')
    elif paid:
        log(j, 'Paid job approved in the chat: %s' % ('new HD model' if paid['action'] == 'regenerate' else 'new texture'))
    elif have.get('hd_model_id'):
        log(j, 'A textured HD model already exists: only reading its download link (no credits)')
    elif have.get('high_model_id'):
        log(j, 'The HD model exists: adding a texture to it (one paid job)')
    elif s.get('multiview'):
        log(j, 'Tripo started: four views, then a textured HD v3.5 model from them (two paid jobs)')
    elif is_char(j):
        log(j, 'Tripo started: Smart Mesh P2 character model, 25000 faces, symmetric, textured (one paid job)')
    else:
        log(j, 'Tripo started: textured HD v3.5 model (one paid job)')
    last = {'label': None}

    def step(label, tool):
        if tool in PAID_TRIPO:
            kind = PAID_TRIPO[tool]
            if is_char(j) and kind == 'tripo_model':
                kind = 'tripo_character'          # Smart Mesh P2 + texture
            q = (paid or {}).get('texture_quality') if kind == 'tripo_texture' else None
            cost_add(j, kind, price=credits.price('tripo_model_geo') if geometry_only and kind == 'tripo_model'
                     else credits.price(kind, q))
        if label != last['label']:
            last['label'] = label
            update(j, step=label)
            log(j, label)

    tex = texture_source(j, paid, geometry_only, have)
    if tex:
        log(j, 'Texture from %s (%s)' % (tex['label'], tex['file']))
    res = tripo_agent.run(os.path.join(j['out_dir'], tex['file'] if tex else j['image']), 'mp-%s-%s' % (j['name'], j['id']),
                          s['highFaces'], os.path.join(APP_DIR, 'agent'), step,
                          on_proc=lambda p: PROCS.__setitem__(j['id'], p), existing=have, paid=paid,
                          multiview=bool(s.get('multiview')), views_dir=os.path.join(j['out_dir'], 'multiview'),
                          geometry_only=geometry_only, texture_align='geometry' if tex else 'original_image',
                          character=is_char(j))
    ids = dict(have)
    if geometry_only:
        got = res.get('high_model_id') or res.get('hd_model_id')        # the link-only read answers as hd_model_id
        if got and not ids.get('high_model_id'):
            ids['high_model_id'] = got
        update(j, tripo=ids)
        if not res.get('ok') or not res.get('high_url'):
            raise RuntimeError('Tripo: %s' % (res.get('error') or 'no model link came back'))
        log(j, 'Tripo done: HD model without texture %s' % ids.get('high_model_id', '?')[-8:])
        return res['high_url']
    if res.get('hd_model_id'):
        if paid and ids.get('hd_model_id') and ids['hd_model_id'] != res['hd_model_id']:
            ids.setdefault('previous_hd', []).append(ids['hd_model_id'])
        ids['hd_model_id'] = res['hd_model_id']
    update(j, tripo=ids)
    if not res.get('ok') or not res.get('high_url'):
        raise RuntimeError('Tripo: %s' % (res.get('error') or 'no model link came back'))
    log(j, 'Tripo done: textured HD %s' % ids.get('hd_model_id', '?')[-8:])
    vd = os.path.join(j['out_dir'], 'multiview')
    views = [v for v in ('front', 'left', 'back', 'right') if os.path.isfile(os.path.join(vd, v + '.jpeg'))]
    if views and not j.get('views_told'):                # say where Tripo's four views are (they were easy to miss)
        update(j, views_told=True)
        chat_note(j, "Tripo's four views (%s) are in the Images tab, first row; the HD model was made from them." % ', '.join(views))
    return res['high_url']


def texture_source(j, paid, geometry_only, have):
    """The image a texture step uses when it is not the concept: {file, label}, else None. The first texture (after
    the model question) takes the job's texture_image; a paid re-texture takes the one in its approved params."""
    if geometry_only:
        return None
    if paid:
        t = paid.get('texture_image') if paid.get('action') == 'retexture' else None
        label = paid.get('texture_label')
    elif have.get('high_model_id') and not have.get('hd_model_id'):
        t, label = j.get('texture_image'), (j.get('texture_from') or {}).get('label')
    else:
        return None
    if not t or not os.path.isfile(os.path.join(j['out_dir'], t)) or not os.path.realpath(os.path.join(j['out_dir'], t)).startswith(
            os.path.realpath(j['out_dir']) + os.sep):
        return None
    return {'file': t, 'label': label or 'another image'}


def texture_image_set(j, d):
    """POST /api/jobs/<id>/teximage: the image the texture is made from. {source: concept} | {higgsfield_id} (an image
    of a Higgsfield project or one of the source image's references) | {image: data URL} (a file). With retexture: true
    (a finished object) a paid card asks to texture it again from that image; otherwise it is used by the waiting
    texture question."""
    if j.get('mode') != 'tripo' or j.get('provider') not in (None, 'tripo'):
        raise ValueError('Choosing the texture image works for Tripo objects.')
    if j['status'] in ('queued', 'tripo', 'pipeline'):
        raise ValueError('It is running; choose the texture image when it stops.')
    retex = bool(d.get('retexture'))
    if retex and not (j.get('tripo') or {}).get('hd_model_id'):
        raise ValueError('This object has no textured Tripo model yet.')
    if d.get('source') == 'concept':
        if retex:
            raise ValueError('Choose an image to texture it from.')
        update(j, texture_image=None, texture_from=None)
        return {'ok': True, 'texture_image': None}
    if d.get('higgsfield_id'):
        src = HF['urls'].get(str(d['higgsfield_id']))
        if not src:
            raise ValueError('Pick the Higgsfield image again.')
        data = hf_fetch(src['url'])
        ext = src['url'].lower().rsplit('.', 1)[-1].replace('jpeg', 'jpg')
        label = 'a Higgsfield reference' if src.get('ref') else 'a Higgsfield image'
    else:
        m = re.match(r'data:image/(png|jpeg|webp);base64,(.+)', str(d.get('image', '')), re.S)
        if not m:
            raise ValueError('The image must be PNG, JPG or WebP.')
        data = base64.b64decode(m.group(2))
        ext, label = m.group(1).replace('jpeg', 'jpg'), 'your file'
    if ext not in ('png', 'jpg', 'webp'):
        raise ValueError('The image must be PNG, JPG or WebP.')
    if len(data) > 20 * 1024 * 1024:
        raise ValueError('The image is over the 20 MB limit.')
    d_in = os.path.join(j['out_dir'], 'input')
    os.makedirs(d_in, exist_ok=True)
    n = 1 + len([f for f in os.listdir(d_in) if f.startswith(j['name'] + '_texture')])
    rel = os.path.join('input', '%s_texture%d.%s' % (j['name'], n, ext)).replace('\\', '/')
    with open(os.path.join(j['out_dir'], rel), 'wb') as f:
        f.write(data)
    if retex:
        for m2 in j.get('chat', []):              # an older question of this kind is replaced
            if m2.get('role') == 'confirm' and m2.get('state') == 'pending' and (m2.get('action') or {}).get('type') == 'retexture':
                m2['state'] = 'declined'
        chat_add(j, 'confirm', 'Texture %s again from %s (one paid Tripo job; the shape stays).' % (j['name'], label),
                 action={'type': 'retexture', 'params': {'texture_image': rel, 'texture_label': label}}, state='pending', pic=rel)
        update(j)
    else:
        update(j, texture_image=rel, texture_from={'label': label})
    log(j, 'Texture image chosen: %s (%s)' % (label, rel))
    return {'ok': True, 'texture_image': rel}


def hf_refs(j):
    """POST /api/jobs/<id>/hfrefs: the references (and prompt) of the Higgsfield image this object was made from. Read
    once from Higgsfield (free) and kept with the object."""
    gid = (j.get('higgsfield') or {}).get('id')
    if not gid:
        return {'refs': [], 'prompt': '', 'source': False}
    info = j.get('hf_refs')
    if not info:
        try:
            info = hf_api().generation(gid, (j.get('higgsfield') or {}).get('folder'))
        except higgsfield_mcp.HfError as e:
            raise ValueError(str(e))
        update(j, hf_refs=info)
    with HF_LOCK:                                  # thumbnails (/hf/<id>) and the pick by id work for them too
        for r in info.get('refs') or []:
            HF['urls'].setdefault(r['id'], {'id': r['id'], 'url': r['url'], 'thumb': r.get('thumb') or r['url'], 'liked': False, 'ref': True})
    return {'refs': [{'id': r['id'], 'kind': r.get('kind', '')} for r in info.get('refs') or []],
            'prompt': info.get('prompt', ''), 'model': info.get('model', ''), 'source': True}


HF_SOURCE_DIR = 'input/source'                 # the Higgsfield source's prompt, references and the images made again
HF_MAKING = set()                              # objects with a Higgsfield image being made right now


def hf_source_keep(j):
    """The Higgsfield image this object was made from: its prompt, model, settings and references, kept in the object's
    folder (input/source/prompt.txt, ref_<id>.<ext>) so they stay when Higgsfield links change. Free (a read)."""
    if not (j.get('higgsfield') or {}).get('id'):
        raise ValueError('This object was not made from a Higgsfield image.')
    src = j.get('hf_source')
    if src and src.get('kept'):
        return src
    info = j.get('hf_refs')
    if not info or 'params' not in info:
        try:
            info = hf_api().generation(j['higgsfield']['id'], j['higgsfield'].get('folder'))
        except higgsfield_mcp.HfError as e:
            raise ValueError(str(e))
    d = os.path.join(j['out_dir'], *HF_SOURCE_DIR.split('/'))
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'prompt.txt'), 'w', encoding='utf-8') as f:
        f.write(info.get('prompt') or '')
    refs = []
    for r in (info.get('refs') or [])[:8]:
        ext = r['url'].lower().split('?')[0].rsplit('.', 1)[-1].replace('jpeg', 'jpg')
        ext = ext if ext in ('png', 'jpg', 'webp') else 'png'
        rel = '%s/ref_%s.%s' % (HF_SOURCE_DIR, r['id'][:8], ext)
        try:
            if not os.path.isfile(os.path.join(j['out_dir'], rel)):
                data = hf_fetch(r['url'])
                with open(os.path.join(j['out_dir'], rel), 'wb') as f:
                    f.write(data)
        except (ValueError, OSError):
            rel = ''                                # the id still works on Higgsfield; only the local copy is missing
        refs.append({'id': r['id'], 'file': rel, 'kind': r.get('kind', '')})
    src = dict(src or {}, kept=True, prompt=info.get('prompt') or '', model=info.get('model') or '',
               params=info.get('params') or {}, credits=info.get('credits'), refs=refs)
    src.setdefault('made', [])
    update(j, hf_source=src, hf_refs=info)
    log(j, 'Higgsfield source kept: its prompt and %d reference%s in %s' % (len(refs), '' if len(refs) == 1 else 's', HF_SOURCE_DIR))
    return src


def hf_source_keep_later(j):
    """Right after an object is made from a Higgsfield image: keep its source in the background (a slow read)."""
    def run():
        try:
            hf_source_keep(j)
        except Exception as e:  # noqa: BLE001  not connected, offline: kept on the first open of the prompt
            log(j, 'Higgsfield source not kept yet: %s' % str(e)[:200])
    threading.Thread(target=run, daemon=True).start()


def hf_source_act(j, d):
    """POST /api/jobs/<id>/hfsource. read: the kept prompt, settings, references and the images made again.
    price: the credits of one image. make {prompt}: a new image with the same model, settings and references and the
    edited prompt (paid on Higgsfield; the button shows the price first). use {file, how: revise | new, name}: a card in
    the chat asks before the paid Tripo job (this object made again from it, or a new object)."""
    a = d.get('action') or 'read'
    src = hf_source_keep(j)
    if a == 'read':
        return src
    if a == 'use':
        rel = object_image(j, d.get('file'))
        if not rel.startswith(HF_SOURCE_DIR + '/made_'):
            raise ValueError('Pick one of the images made from the prompt.')
        if d.get('how') == 'new':
            apply_actions(j, [{'type': 'new_object', 'params': {'image': rel, 'name': str(d.get('name') or '').strip()}}])
        else:
            apply_actions(j, [{'type': 'regenerate', 'params': {'image': rel},
                               'summary': 'Make %s again from the image made from the edited prompt' % j['name']}])
        last = next((m for m in reversed(j.get('chat') or []) if m.get('role') in ('confirm', 'note')), None)
        if last and last.get('role') == 'note' and last.get('text', '').startswith('Could not apply'):
            raise ValueError(last['text'].split(': ', 1)[-1])
        return dict(src, ok=True)
    if not higgsfield_mcp.connected():
        raise ValueError('Connect Higgsfield first (setup screen, or "Pick from Higgsfield").')
    model, params = src.get('model'), dict(src.get('params') or {})
    if not re.fullmatch(r'[a-z0-9_]{1,60}', model or ''):
        raise ValueError('The source image\'s model is not known.')
    key = '%s|%s' % (model, json.dumps(params, sort_keys=True))
    if a == 'price':
        c = CLEAN_PRICES.get(key)
        if not c or time.time() - c[1] > 1800:
            try:
                CLEAN_PRICES[key] = (higgsfield_mcp.estimate(model, params), time.time())
            except higgsfield_mcp.HfError:
                CLEAN_PRICES[key] = (None, time.time())
        return dict(src, price=CLEAN_PRICES[key][0])
    if a != 'make':
        raise ValueError('unknown action')
    prompt = str(d.get('prompt') or '').strip()
    if not prompt or len(prompt) > 4000:
        raise ValueError('Write the prompt (4000 characters at most).')
    with LOCK:
        if j['id'] in HF_MAKING:
            raise ValueError('An image is already being made for this object.')
        HF_MAKING.add(j['id'])
    try:
        jid = higgsfield_mcp.generate(model, params, [r['id'] for r in src.get('refs') or []], prompt)
        log(j, 'Higgsfield: a new image from the edited prompt (paid, %s)' % model)
        url = higgsfield_mcp.wait(jid)
        img = hf_fetch(url)
    except higgsfield_mcp.HfError as e:
        raise ValueError(str(e))
    finally:
        HF_MAKING.discard(j['id'])
        credits.WAKE.set()
    ext = url.lower().split('?')[0].rsplit('.', 1)[-1].replace('jpeg', 'jpg')
    ext = ext if ext in ('png', 'jpg', 'webp') else 'png'
    made = list(src.get('made') or [])
    rel = '%s/made_%d.%s' % (HF_SOURCE_DIR, len(made) + 1, ext)
    with open(os.path.join(j['out_dir'], rel), 'wb') as f:
        f.write(img)
    price = (CLEAN_PRICES.get(key) or (None,))[0]
    made.append({'file': rel, 'prompt': prompt, 'job': jid, 't': now_ms(), 'credits': price})
    with open(os.path.join(j['out_dir'], HF_SOURCE_DIR, 'made_%d_prompt.txt' % len(made)), 'w', encoding='utf-8') as f:
        f.write(prompt)
    src = dict(src, made=made)
    update(j, hf_source=src)
    cost_add(j, 'higgsfield_image', dedupe=False, price=float(price) if isinstance(price, (int, float)) else None)
    log(j, 'Higgsfield image made: %s' % rel)
    return dict(src, file=rel)


def hf_image_run(j, prompt):
    """After the OK on Claude's hf_image card: make the image, then show it in the chat with what can be done with it."""
    try:
        src = hf_source_act(j, {'action': 'make', 'prompt': prompt})
    except Exception as e:  # noqa: BLE001  Higgsfield refused, offline, ...: said in the chat, nothing to retry on its own
        chat_note(j, 'The Higgsfield image was not made: %s' % str(e)[:300])
        return
    chat_add(j, 'hfimage', 'Made on Higgsfield from the edited prompt', image=src['file'], prompt=prompt)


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
        cost_add(j, 'hunyuan_model', dedupe=False)   # every Hunyuan submit is a new paid job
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


def front_render(j):
    res = (((j.get('summary') or {}).get('steps') or {}).get('results') or {})
    p = res.get('preview_front') or os.path.join(j['out_dir'], '%s_preview_front.png' % j['name'])
    return p if os.path.isfile(p) else None


def keep_before(j):
    """A material change overwrites the front render: keep the current one as <name>_before_front.png (only the
    latest "before" is kept), so the Images tab can show before and after."""
    src = front_render(j)
    if not src:
        return
    try:
        shutil.copyfile(src, os.path.join(j['out_dir'], '%s_before_front.png' % j['name']))
    except OSError as e:
        log(j, 'Could not keep the earlier front render: %s' % e)


SMART_MATERIAL = 'MenaProp Oxidized Silver'


def material_pictures(j):
    """What Claude looks at to choose the material: the concept image, else the last render, else Tripo's front view."""
    out = []
    if j.get('image'):
        out.append(os.path.join(j['out_dir'], j['image']))
    elif os.path.isdir(os.path.join(j['out_dir'], 'input')):        # an object from own files with a concept image put there
        out += sorted(os.path.join(j['out_dir'], 'input', f) for f in os.listdir(os.path.join(j['out_dir'], 'input'))
                      if f.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')))[:2]
    for f in ('%s_preview_front.png' % j['name'], os.path.join('multiview', 'front.jpeg')):
        p = os.path.join(j['out_dir'], f)
        if not out and os.path.isfile(p):
            out.append(p)
    return [p for p in out if os.path.isfile(p)]


PREVIEW_LOCKS = {}


def idmap_act(j, d):
    """POST /api/jobs/<id>/idmap {count} or {action: 'clear'}: cluster the object's base colour into N flat ID
    regions for Painter masking (free, seconds)."""
    if j['status'] in ('queued', 'tripo', 'pipeline'):
        raise ValueError('It is running; wait until the run is over.')
    if away(j):
        raise ValueError('This object is on another computer.')
    out, name = j['out_dir'], j['name']
    sub = os.path.join(out, 'substance')
    if d.get('action') == 'clear':
        old = j.get('idmap') or {}
        paths = [os.path.join(sub, name + '_id.png'), os.path.join(sub, name + '_id_preview.jpg')]
        for k in ('file', 'preview'):
            if old.get(k):
                paths.append(os.path.join(out, old[k]))
        for p in set(paths):
            try:
                if os.path.isfile(p):
                    os.remove(p)
            except OSError:
                pass
        update(j, idmap=None)
        log(j, 'ID map removed')
        return {'ok': True, 'idmap': None}
    try:
        count = int(d.get('count', 5))
    except (TypeError, ValueError):
        raise ValueError('count must be a number between 2 and 12.')
    if not 2 <= count <= 12:
        raise ValueError('count must be between 2 and 12.')
    try:
        with open(os.path.join(out, 'pair.json'), encoding='utf-8') as f:
            basecolor = json.load(f).get('basecolor') or ''
    except (OSError, ValueError):
        basecolor = ''
    if not basecolor or not os.path.isfile(basecolor):
        raise ValueError('This object has no base colour texture yet.')
    os.makedirs(sub, exist_ok=True)
    out_png = os.path.join(sub, name + '_id.png')
    res = idmap.make(basecolor, out_png, count=count)
    prev_jpg = idmap.preview_path(out_png)
    rec = {
        'file': os.path.relpath(out_png, out).replace('\\', '/'),
        'preview': os.path.relpath(prev_jpg, out).replace('\\', '/'),
        'count': count,
        'regions': res['regions'],
        't': now_ms(),
    }
    update(j, idmap=rec)
    log(j, 'ID map made: %d regions (%s)' % (len(rec['regions']), rec['file']))
    chat_add(j, 'note', 'ID map made: %d regions' % len(rec['regions']))
    return {'ok': True, 'idmap': rec}


def material_preview(j, d):
    """POST /api/jobs/<id>/matpreview {params}: the Designer material made by the real sbsrender at 1024 px (about
    1.5 s) with the slider values not applied yet, for the 3D view. Nothing of the object changes: the maps go to
    substance/material/preview/ and "Apply" still makes the real ones."""
    if j['status'] in ('queued', 'tripo', 'pipeline'):
        raise ValueError('It is running; the preview works when the run is over.')
    if (j.get('settings') or {}).get('material', 'designer') != 'designer':
        raise ValueError('The preview is for the Designer material.')
    params = d.get('params') or {}
    if not isinstance(params, dict):
        raise ValueError('params must be an object')
    try:
        material_values(params)                                  # refuses unknown names and bad values
    except SystemExit as e:
        raise ValueError(str(e))
    out, name = j['out_dir'], j['name']
    sub = os.path.join(out, 'substance')
    try:
        with open(os.path.join(out, 'pair.json'), encoding='utf-8') as f:
            basecolor = json.load(f)['basecolor']
    except (OSError, ValueError, KeyError):
        raise ValueError('This object has no baked maps to make a preview from.')
    inputs = {'basecolor': basecolor, 'ao': os.path.join(sub, name + '_AO.png'), 'curvature': os.path.join(sub, name + '_Curvature.png')}
    if not all(os.path.isfile(p) for p in inputs.values()):
        raise ValueError('This object has no baked maps to make a preview from.')
    sbs = run_prop.find_sbsrender(config())
    if not (sbs and os.path.isfile(run_prop.SBSAR)):
        raise ValueError('Substance Designer (sbsrender) is not on this computer.')
    auto = {}
    try:
        with open(os.path.join(sub, 'material', name + '_auto.json'), encoding='utf-8') as f:
            auto = json.load(f).get('values') or {}
    except (OSError, ValueError, AttributeError):
        pass
    values = dict(auto)                                          # the same order as the real run: auto < saved < new
    values.update(j.get('material') or {})
    values.update(params)
    lock = PREVIEW_LOCKS.setdefault(j['id'], threading.Lock())
    if not lock.acquire(blocking=False):
        raise ValueError('A preview is being made; try again in a moment.')
    try:
        dst = os.path.join(sub, 'material', 'preview')
        os.makedirs(dst, exist_ok=True)
        t = time.time()
        try:
            outs = run_prop._sbsrender(sbs, inputs, dst, name, 10, values)
        except SystemExit as e:
            raise ValueError(str(e)[:300])
        return {'files': {k: os.path.relpath(v, out).replace('\\', '/') for k, v in outs.items()},
                'seconds': round(time.time() - t, 2)}
    finally:
        lock.release()


def _shot_name(j, ext):
    d = os.path.join(j['out_dir'], 'shots')
    os.makedirs(d, exist_ok=True)
    base = '%s_turntable_%s' % (j['name'], time.strftime('%Y%m%d-%H%M%S'))
    name, n = base + ext, 1
    while os.path.exists(os.path.join(d, name)):
        n += 1
        name = '%s_%d%s' % (base, n, ext)
    return d, name


def turntable_save(j, kind, data):
    """The full viewer's turntable into <object>/shots/: kind 'webm' = one video (data: URL, as the browser recorded it),
    kind 'gif' = a list of PNG frames (data: URLs) that ImageMagick puts together (looping, ~16 frames a second)."""
    if kind == 'webm':
        head = 'data:video/webm;base64,'
        if not isinstance(data, str) or not data.startswith(head):
            raise ValueError('Not a WebM video.')
        try:
            raw = base64.b64decode(data[len(head):], validate=True)
        except ValueError:
            raise ValueError('Not a WebM video.')
        if not raw.startswith(b'\x1a\x45\xdf\xa3') or len(raw) > 38 * 1024 * 1024:     # EBML (Matroska / WebM)
            raise ValueError('Not a WebM video.')
        d, name = _shot_name(j, '.webm')
        with open(os.path.join(d, name), 'wb') as f:
            f.write(raw)
    elif kind == 'gif':
        head = 'data:image/png;base64,'
        if not isinstance(data, list) or not 8 <= len(data) <= 120:
            raise ValueError('A turntable GIF needs 8 to 120 frames.')
        d, name = _shot_name(j, '.gif')
        tmp = os.path.join(d, '_frames_%s' % uuid.uuid4().hex[:6])
        os.makedirs(tmp)
        try:
            for i, fr in enumerate(data):
                if not isinstance(fr, str) or not fr.startswith(head):
                    raise ValueError('Not a PNG frame.')
                try:
                    raw = base64.b64decode(fr[len(head):], validate=True)
                except ValueError:
                    raise ValueError('Not a PNG frame.')
                if not raw.startswith(b'\x89PNG\r\n\x1a\n'):
                    raise ValueError('Not a PNG frame.')
                with open(os.path.join(tmp, 'f%03d.png' % i), 'wb') as f:
                    f.write(raw)
            p = subprocess.run(['magick', '-delay', '6', '-loop', '0', os.path.join(tmp, 'f*.png'), '-layers', 'Optimize',
                                os.path.join(d, name)], capture_output=True, text=True, timeout=300, creationflags=NOWIN)
            if p.returncode != 0 or not os.path.isfile(os.path.join(d, name)):
                raise ValueError('ImageMagick could not make the GIF: %s' % (p.stderr or p.stdout).strip()[-200:])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    else:
        raise ValueError('kind is gif or webm')
    log(j, 'Turntable saved: shots/' + name)
    return 'shots/' + name


def shot_save(j, data):
    """A PNG from the full viewer (a data: URL) into <object>/shots/; returns its path in the object's folder."""
    head = 'data:image/png;base64,'
    if not isinstance(data, str) or not data.startswith(head):
        raise ValueError('Not a PNG picture.')
    try:
        raw = base64.b64decode(data[len(head):], validate=True)
    except ValueError:                                 # binascii.Error is one
        raise ValueError('Not a PNG picture.')
    if not raw.startswith(b'\x89PNG\r\n\x1a\n') or len(raw) > 30 * 1024 * 1024:
        raise ValueError('Not a PNG picture.')
    d = os.path.join(j['out_dir'], 'shots')
    os.makedirs(d, exist_ok=True)
    base = '%s_%s' % (j['name'], time.strftime('%Y%m%d-%H%M%S'))
    name, n = base + '.png', 1
    while os.path.exists(os.path.join(d, name)):
        n += 1
        name = '%s_%d.png' % (base, n)
    with open(os.path.join(d, name), 'wb') as f:
        f.write(raw)
    log(j, 'Viewer picture saved: shots/' + name)
    return 'shots/' + name


class MaterialWait(Exception):
    """The run stops before Blender / Painter: Claude's material plan waits for the user's OK (a chat card)."""


def material_ask(j, plan):
    what = {'smart': 'smart material "%s"' % plan.get('smart_material'),
            'layers': 'its own Painter layers: %s' % ', '.join(L['name'] for L in plan.get('layers') or []),
            'designer': 'the Designer material with chosen values'}.get(plan.get('engine'), plan.get('engine'))
    for m in j.get('chat') or []:                  # an older question about the material is replaced
        if m.get('role') == 'confirm' and m.get('state') == 'pending' and (m.get('action') or {}).get('type') == 'material':
            m['state'] = 'declined'
    update(j, status='waiting', step='Waiting for your OK on the material', material_wait=True)
    log(j, 'Waiting for the OK on the material plan')
    chat_add(j, 'confirm', 'Material for %s: %s%s.' % (j['name'], (plan.get('look') + ' → ') if plan.get('look') else '', what),
             action={'type': 'material', 'params': {}}, state='pending',
             reason=(plan.get('reason') or '') + ((' Left out: %s.' % '; '.join(plan['dropped'])) if plan.get('dropped') else ''))


def have_hd(j):
    """Is the HD model downloaded here? (The material plan is asked for right after Tripo, before the download.)"""
    src = os.path.join(j['out_dir'], 'source')
    return j.get('mode') == 'files' or (os.path.isdir(src) and any(f.startswith('%s_high_src' % j['name']) for f in os.listdir(src)))


def material_approve(j):
    """The OK: the plan is kept and the run goes on (free; Tripo is not asked again)."""
    plan = dict(j.get('material_plan') or {}, approved=True)
    update(j, material_plan=plan, material_wait=False, status='queued', step='Queued', error='',
           resume='pipeline' if have_hd(j) else None)
    log(j, 'Material plan approved')
    WAKE.set()


def material_decide(j):
    """Claude's material plan for this object (app/material_agent.py), kept on the object. Never stops the run: when
    Claude cannot be asked, the house silver look is used and the chat says why."""
    update(j, step='Claude: choosing the material')
    log(j, 'Claude is choosing the material from the look of the object')
    try:
        plan = material_agent.decide(material_pictures(j), j['out_dir'], APP_DIR, ROOT, MATERIAL_PARAMS,
                                     on_proc=lambda p: PROCS.__setitem__(j['id'], p), id_map=j.get('idmap'))
    except (RuntimeError, OSError) as e:
        plan = dict(material_agent.clean({'engine': 'smart', 'smart_material': material_agent.NACI},
                                         material_agent.shelf(APP_DIR, ROOT), MATERIAL_PARAMS),
                    reason='Claude could not be asked (%s): the house silver look.' % str(e)[:160])
    plan['t'] = now_ms()
    if not material_pictures(j):
        plan['no_picture'] = True
    update(j, material_plan=plan)
    what = {'smart': 'the smart material "%s"' % plan.get('smart_material'),
            'layers': 'its own Painter layers (%s)' % ', '.join(L['name'] for L in plan.get('layers') or []),
            'designer': 'the Designer material'}.get(plan['engine'], plan['engine'])
    log(j, 'Material plan: %s%s' % (what, (' (left out: %s)' % '; '.join(plan['dropped'])) if plan.get('dropped') else ''))
    return plan


def smart_material_file():
    """nc's smart material as an .spsm file, when someone put it where every computer can find it: the Prism
    project's 00_Pipeline/MenaProp/smart_materials/ (shared drive) or the package's substance/smart_materials/."""
    proj = settings_get().get('prism_project') or ''
    for d in ([os.path.join(os.path.dirname(proj), 'MenaProp', 'smart_materials')] if proj else []) + \
            [os.path.join(ROOT, 'substance', 'smart_materials')]:
        p = os.path.join(d, SMART_MATERIAL + '.spsm')
        if os.path.isfile(p):
            return p
    return None


def run_pipeline(j, high_url=None, material_only=False, edit_low=None, painter_project=None, painter_prep=None, outside_low=None,
                 moved_low=None, follow=None):
    """edit_low / painter_project / painter_prep: the manual fix loop (see edit_paths). outside_low: a low without UVs
    (a ZBrush edit after ZRemesher), fitted and unwrapped like a picked candidate. moved_low: the low with a sculpt's
    positions under the maps it has. follow: the sculpts the HD follows before an edit_low / outside_low bake (default:
    the ones this object has)."""
    s = j['settings']
    update(j, status='pipeline', step='Rebuilding the material' if material_only else 'Preparing the models')
    head = [sys.executable, '--run-prop'] if FROZEN else [sys.executable, '-I', os.path.join(ROOT, 'run_prop.py')]
    cmd = head + ['--name', j['name'], '--out', j['out_dir'],
                  '--size-log2', str(s['sizeLog2']), '--face-limit', str(s['faceLimit'])]
    if j.get('material'):
        cmd += ['--material-params', json.dumps(j['material'])]
    if not material_only and not painter_prep and not painter_project and not moved_low:     # which material the full run makes
        if s.get('material') == 'auto':                # Claude looks at the object and writes the material
            plan = j.get('material_plan')
            # a plan made without a picture is made again once one exists, unless the user said yes to it already
            # (own model files have no picture before this run: re-asking each time looped on the OK, 2026-12-06)
            if not plan or (plan.get('no_picture') and not plan.get('approved') and material_pictures(j)):
                plan = material_decide(j)
            if not plan.get('approved'):                  # Claude chose; the user says yes before Painter runs
                material_ask(j, plan)
                raise MaterialWait()
            pf = os.path.join(j['out_dir'], 'material_plan.json')
            with open(pf, 'w', encoding='utf-8') as f:
                json.dump(plan, f, ensure_ascii=False, indent=1)
            cmd += ['--material-plan', pf]
            spsm = smart_material_file()
            if spsm:
                cmd += ['--smart-material-file', spsm]
        elif s.get('material') == 'painter':
            cmd += ['--material', 'material_oxidized_silver']
            spsm = smart_material_file()
            if spsm:
                cmd += ['--smart-material-file', spsm]
        else:                                  # objects made before 2026-12-06 keep the Designer material they had
            cmd += ['--material', 'designer']
    src = os.path.join(j['out_dir'], 'source')
    pick = None if (material_only or painter_prep or painter_project or edit_low or outside_low or moved_low) else low_pick(j)
    if material_only:
        cmd += ['--material-only']
        keep_before(j)
    elif painter_prep:                     # makes the user's Painter copy only; results and summary stay as they are
        cmd += ['--painter-prep', painter_prep]
    elif painter_project:                  # the user's painted project gives the maps (no Designer this time)
        cmd += ['--painter-project', painter_project]
        keep_before(j)
    elif moved_low:                        # the sculpted low, nothing baked
        cmd += ['--moved-low', moved_low]
        keep_before(j)
    elif high_url:                         # the low is made from the high in Blender
        cmd += ['--high-url', high_url]
    elif j['mode'] == 'files':
        cmd += ['--high-file', j['high_file']] + (['--low-file', j['low_file']] if j.get('low_file') and not edit_low and not pick else [])
    else:                                  # re-run without Tripo: the HD downloaded last time
        hs = [f for f in os.listdir(src) if f.startswith('%s_high_src' % j['name'])] if os.path.isdir(src) else []
        if not hs:
            raise RuntimeError('No downloaded model; the Tripo step must finish first.')
        cmd += ['--high-file', os.path.join(src, hs[0])]
    if edit_low:                           # the user's Blender edit is the low (same HD as before)
        cmd += ['--low-file', edit_low, '--edited-low']
        keep_before(j)
    elif outside_low:                      # the user's ZBrush edit without UVs: fitted and unwrapped
        cmd += ['--low-file', outside_low, '--outside-low']
        keep_before(j)
    if edit_low or outside_low:            # an HD that does not follow the sculpted low would bake the old shape
        d = edit_paths(j)['dir']
        for b, a in (edit_follow(j) if follow is None else follow):
            cmd += ['--follow', os.path.join(d, b), os.path.join(d, a)]
    elif pick:                             # a picked Tripo candidate / imported file is the low
        cmd += ['--low-file', pick, '--outside-low']
    steps = [('aligning', 'Blender: aligning the low to the high'), ('making the low', 'Blender: making the low from the HD + colour bake'),
             ('Substance Painter', 'Substance Painter: bake + material + export'),
             ('Painter started', 'Substance Painter is running (hidden)'), ('result: OK', 'Render and maps are being prepared'),

             ('downloaded', 'Models downloaded'), ('your edited low', 'Blender: your mesh + colour bake'), ('using your sculpt', 'Blender: your sculpt with its maps'),
             ('using the picked low', 'Blender: fitting the picked low + colour bake'),
             ('preparing your copy', 'Painter: preparing your copy'), ('your Painter project', 'Painter: exporting your paint')]
    failed = None
    env = dict(os.environ, PROP_ROOT=ROOT, PYTHONIOENCODING='utf-8')
    if FROZEN:
        env['PROP_RUNNER'] = sys.executable          # the Painter runner is started through the exe
    p = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                         errors='replace', creationflags=NOWIN, env=env)
    PROCS[j['id']] = p
    for line in p.stdout:
        line = line.rstrip()
        if not line or 'http' in line:     # never keep a line that could hold a signed URL
            continue
        log(j, line[9:] if re.match(r'\d\d:\d\d:\d\d ', line) else line)
        if 'FAILED: ' in line:
            failed = line.split('FAILED: ', 1)[1]
        for key, label in steps:
            if key in line:
                update(j, step=label)
    p.wait()
    if painter_prep:                       # no summary is written by this mode: the message comes from the output
        if p.returncode != 0:
            raise RuntimeError(failed or 'run_prop.py failed (exit %s)' % p.returncode)
        return
    summ = None
    try:
        with open(os.path.join(j['out_dir'], 'summary.json'), encoding='utf-8') as f:
            summ = json.load(f)
    except (OSError, ValueError):
        pass
    update(j, summary=summ)
    if p.returncode != 0:
        raise RuntimeError((summ or {}).get('error') or 'run_prop.py failed (exit %s)' % p.returncode)


# ------------------------------------------------------------------ manual fix loop: Blender mesh, Painter paint
# The user fixes a finished object by hand and the app takes the edit back and runs the rest again, free. <run>/edit/
# holds the files the user edits; the app makes each once and never writes over it (a newer automatic result moves it
# to edit/old/, kept). Blender: <name>_low_edit.blend (the low + its albedo) -> exported to <name>_low_edit.fbx -> the
# pipeline again with it as the low. Painter: <name>_paint.spp (the bake project + the Designer material as a layer,
# made by a hidden Painter run) -> its three Unity maps replace the material.
# j['edit']: 'mesh' / 'paint' while the low / the maps are the user's; '<file>_made' / '<file>_used': the edit file's
# time when made / last used, so "Use edit" shows only after the user saved it.
EDIT_TOOLS = ('blender', 'painter', 'zbrush', 'nomad')
EDIT_ACTIONS = ('open', 'apply', 'revert')
EDIT_KINDS = ('edit_prep', 'edit_mesh', 'edit_paint', 'edit_zbrush', 'edit_nomad', 'edit_nomad_keep')
EDIT_OPENING = set()             # job ids whose Blender file is being made right now
DETACHED = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)


class EditRefused(Exception):
    """The edit cannot be used; nothing of the object was changed."""


def edit_paths(j):
    d, n = os.path.join(j['out_dir'], 'edit'), j['name']
    return {'dir': d, 'blend': os.path.join(d, n + '_low_edit.blend'), 'fbx': os.path.join(d, n + '_low_edit.fbx'),
            'spp': os.path.join(d, n + '_paint.spp'),
            # ZBrush (2026-12-06): the low as OBJ with its UVs goes in, the user's "MenaProp Save" writes zobj
            'zsrc': os.path.join(d, n + '_low_zb_src.obj'), 'zobj': os.path.join(d, n + '_low_zb.obj'),
            'zjob': os.path.join(d, 'zbrush_open.json'), 'zdone': os.path.join(d, 'zbrush_opened.json'),
            # Nomad Sculpt (2026-12-08): the low as OBJ with its UVs goes to Nomad, the sculpt comes back as nobj
            'nsrc': os.path.join(d, n + '_low_nomad_src.obj'), 'nobj': os.path.join(d, n + '_low_nomad.obj')}


def mtime(p):
    try:
        return os.path.getmtime(p)
    except OSError:
        return None


def edit_state(j):
    """For the UI: which edit file exists, whether it was saved since it was made / last used, what is in use."""
    e, p = j.get('edit') or {}, edit_paths(j)
    out = {'mesh': bool(e.get('mesh')), 'paint': bool(e.get('paint'))}
    for tool, key in (('blender', 'blend'), ('painter', 'spp'), ('zbrush', 'zobj')):
        t = mtime(p[key])
        last = max(e.get(key + '_made') or 0, e.get(key + '_used') or 0)
        out[tool] = {'file': t is not None, 'new': bool(t and t > last + 1)}
    # Nomad: the sculpt lives in Nomad, so "Use edit" shows while the object is there (and after a Send from Nomad)
    t, last = mtime(p['nobj']), max(e.get('nobj_made') or 0, e.get('nobj_used') or 0)
    out['nomad'] = {'file': t is not None, 'new': bool(j.get('nomad') or (t and t > last + 1)), 'linked': bool(j.get('nomad'))}
    return out


def edit_shelve(j, keys):
    """Edit files made from an earlier result go to edit/old/ (kept, never deleted), so the next Open starts fresh."""
    p, e, moved = edit_paths(j), dict(j.get('edit') or {}), []
    for k in keys:
        if os.path.isfile(p[k]):
            base, ext = os.path.splitext(os.path.basename(p[k]))
            dst = os.path.join(p['dir'], 'old', '%s_%s%s' % (base, time.strftime('%Y%m%d_%H%M%S'), ext))
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.rename(p[k], dst)
                moved.append(os.path.basename(p[k]))
            except OSError as ex:             # still open in Blender / Painter: it stays, and stays usable
                log(j, 'Could not move %s to edit/old: %s' % (os.path.basename(p[k]), ex))
                continue
        e.pop(k + '_made', None)
        e.pop(k + '_used', None)
    update(j, edit=e)
    if moved:
        log(j, 'Edit files of the earlier result moved to edit/old: %s' % ', '.join(moved))


def edit_after_run(j, want):
    """An automatic run replaces hand edits: a material run the painted maps; any other run the mesh and the maps,
    and the edit files (made from the earlier low) move to edit/old/."""
    e = j.get('edit')
    if not e:
        return
    if want == 'material':
        if e.get('paint'):
            update(j, edit={k: v for k, v in e.items() if k != 'paint'})
        return
    update(j, edit={k: v for k, v in e.items() if k not in ('mesh', 'paint', 'follow')})
    edit_shelve(j, ['blend', 'spp', 'zsrc', 'zobj', 'nsrc', 'nobj'])
    update(j, nomad=None)                  # the object in Nomad is the old low now


def edit_launch(exe, path):
    """Blender / Painter UI on the user's file, detached: it stays open after the app closes. PROP_JOB / PROP_TOOLS
    are left out so Painter's job hook stays idle."""
    env = {k: v for k, v in os.environ.items() if k not in ('PROP_JOB', 'PROP_TOOLS')}
    subprocess.Popen([exe, path], cwd=os.path.dirname(path), env=env, close_fds=True, creationflags=DETACHED)


def blender_ui(exe):
    launcher = os.path.join(os.path.dirname(exe), 'blender-launcher.exe')   # no console window
    return launcher if os.path.isfile(launcher) else exe


def edit_error(text):
    return next((l[11:].strip() for l in reversed(text.splitlines()) if l.startswith('EDIT ERROR ')), '')


def blender_open(j, exe):
    """Thread: make the .blend once (the low + its albedo, tripo/edit_low.py), then open Blender on it."""
    p = edit_paths(j)
    try:
        if not os.path.isfile(p['blend']):
            low = os.path.join(j['out_dir'], '%s_low.fbx' % j['name'])
            albedo = os.path.join(j['out_dir'], 'substance', '%s_AlbedoTransparency.png' % j['name'])
            r = subprocess.run([exe, '--background', '--factory-startup', '--python', os.path.join(ROOT, 'tripo', 'edit_low.py'),
                                '--', 'make', low, albedo if os.path.isfile(albedo) else '-', p['blend']],
                               capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN, timeout=600)
            if r.returncode != 0 or not os.path.isfile(p['blend']):
                raise RuntimeError(edit_error(r.stdout + r.stderr) or 'Blender exit %s' % r.returncode)
            update(j, edit=dict(j.get('edit') or {}, blend_made=mtime(p['blend'])))
            log(j, 'Edit file made: edit/%s' % os.path.basename(p['blend']))
        edit_launch(blender_ui(exe), p['blend'])
        log(j, 'Blender opened: edit/%s' % os.path.basename(p['blend']))
    except Exception as e:  # noqa: BLE001  the click must always get an answer in the chat
        chat_note(j, 'Could not open Blender: %s' % str(e)[:300])
    finally:
        EDIT_OPENING.discard(j['id'])


def zbrush_open_edit(j, exe):
    """Thread: the low as OBJ with its UVs (zbrush/hd_to_obj.py --uv, made again when the low is newer), then a
    visible ZBrush with zbrush/zb_edit.py: the low on the canvas and a "ZScript > MenaProp Save" button that writes
    edit/<name>_low_zb.obj. ZBrush stays open for the user (detached)."""
    p = edit_paths(j)
    try:
        low = os.path.join(j['out_dir'], '%s_low.fbx' % j['name'])
        os.makedirs(p['dir'], exist_ok=True)
        if not os.path.isfile(p['zsrc']) or os.path.getmtime(p['zsrc']) < os.path.getmtime(low):
            blender = config().get('blender') or ''
            r = subprocess.run([blender, '--background', '--factory-startup', '--python', os.path.join(ROOT, 'zbrush', 'hd_to_obj.py'),
                                '--', low, p['zsrc'], '--uv'], capture_output=True, text=True, encoding='utf-8', errors='replace',
                               creationflags=NOWIN, timeout=600)
            if not os.path.isfile(p['zsrc']) or not re.search(r'^OBJ \d+', r.stdout or '', re.M):
                raise RuntimeError('the low could not be prepared for ZBrush: %s' % (r.stdout + r.stderr).strip()[-200:])
        if run_prop.zbrush_open():
            raise RuntimeError(run_prop.ZBRUSH_OPEN)
        fwd = lambda x: os.path.abspath(x).replace('\\', '/')        # noqa: E731
        with open(p['zjob'], 'w', encoding='utf-8') as f:
            json.dump({'in': fwd(p['zsrc']), 'out': fwd(p['zobj']), 'done': fwd(p['zdone'])}, f, indent=1)
        subprocess.Popen([exe, '-script', os.path.join(ROOT, 'zbrush', 'zb_edit.py'), p['zjob']], cwd=os.path.dirname(exe),
                         close_fds=True, creationflags=DETACHED)
        update(j, edit=dict(j.get('edit') or {}, zobj_made=mtime(p['zobj']) or 0))
        log(j, 'ZBrush opened with the low (edit/%s)' % os.path.basename(p['zsrc']))
        chat_note(j, 'ZBrush opens with the low-poly (F frames it). Edit it, press ZScript > MenaProp Save, then "Use edit" here.')
    except Exception as e:  # noqa: BLE001  the click must always get an answer in the chat
        chat_note(j, 'Could not open ZBrush: %s' % str(e)[:300])
    finally:
        EDIT_OPENING.discard(j['id'])


def edit_action(j, tool, action, bake=False):
    """POST /api/jobs/<id>/edit. Returns a short text for the UI (or raises ValueError). bake (Nomad's apply): bake
    again with the HD following the sculpt; without it the maps stay."""
    if tool not in EDIT_TOOLS or action not in EDIT_ACTIONS:
        raise ValueError('tool must be blender, painter or zbrush; action open, apply or revert.')
    partial_guard(j)
    if j['status'] != 'done':
        raise ValueError('Edit by hand works on a finished object.')
    if not os.path.isfile(os.path.join(j['out_dir'], '%s_low.fbx' % j['name'])):
        raise ValueError('This object has no finished result.')
    cfg, p, e = config(), edit_paths(j), j.get('edit') or {}
    exe = cfg.get(tool) or ''
    if action == 'revert':
        if tool in ('blender', 'zbrush', 'nomad'):
            if not e.get('mesh'):
                raise ValueError('The low is the automatic one already.')
            schedule(j, 'pipeline', from_chat=False)
            chat_note(j, 'Back to the automatic low: re-run without credits.')
        else:
            if not e.get('paint'):
                raise ValueError('The maps are the Designer material already.')
            schedule(j, 'material', from_chat=False)
            chat_note(j, 'Back to the Designer material.')
        return 'queued'
    if tool == 'nomad':                    # Nomad runs on the iPad: Blender here only makes the OBJ
        if action == 'open' and not os.path.isfile(cfg.get('blender') or ''):
            raise ValueError('Blender not found on this computer (it prepares the low for Nomad).')
        if action == 'apply' and not j.get('nomad') and not edit_state(j)['nomad']['new']:
            raise ValueError('Open it in Nomad first.')
        if j['id'] in EDIT_OPENING:
            return 'opening'
        EDIT_OPENING.add(j['id'])
        threading.Thread(target=nomad_open_edit if action == 'open' else nomad_apply,
                         args=(j,) if action == 'open' else (j, bool(bake)), daemon=True).start()
        return 'opening'
    if not os.path.isfile(exe):
        raise ValueError('%s not found on this computer.' % {'blender': 'Blender', 'painter': 'Substance Painter', 'zbrush': 'ZBrush 2024 or newer'}[tool])
    if action == 'open' and tool == 'zbrush':
        if run_prop.zbrush_open():
            raise ValueError(run_prop.ZBRUSH_OPEN)
        if j['id'] in EDIT_OPENING:
            return 'opening'
        EDIT_OPENING.add(j['id'])
        threading.Thread(target=zbrush_open_edit, args=(j, exe), daemon=True).start()
        return 'opening'
    if action == 'apply' and tool == 'zbrush':
        if not os.path.isfile(p['zobj']):
            raise ValueError('Nothing saved from ZBrush yet: press ZScript > MenaProp Save in ZBrush first.')
        schedule(j, 'edit_zbrush', from_chat=False)
        chat_note(j, 'Using your ZBrush edit: new colour bake, Painter bake and material.')
        return 'queued'
    if action == 'open':
        if tool == 'blender':
            if j['id'] in EDIT_OPENING:
                return 'opening'
            EDIT_OPENING.add(j['id'])
            threading.Thread(target=blender_open, args=(j, exe), daemon=True).start()
            return 'opening'
        if os.path.isfile(p['spp']):
            edit_launch(exe, p['spp'])
            log(j, 'Painter opened: edit/%s' % os.path.basename(p['spp']))
            return 'opened'
        if not os.path.isfile(os.path.join(j['out_dir'], 'substance', j['name'] + '.spp')) \
                and not shared.on_drive(share_dir(j), shared.painter_rel(j['name'])):      # left on the drive: it comes first
            raise ValueError('This object has no Painter project; run it again first.')
        if painter_open():                     # the copy is made by a hidden Painter, which needs Painter closed
            raise ValueError(PAINTER_OPEN)
        schedule(j, 'edit_prep', from_chat=False)
        chat_note(j, 'Preparing your Painter copy (about a minute), then Painter opens.')
        return 'queued'
    # apply
    key = 'blend' if tool == 'blender' else 'spp'
    if not os.path.isfile(p[key]):
        raise ValueError('Open it in %s first.' % ('Blender' if tool == 'blender' else 'Painter'))
    if tool == 'painter' and painter_open():
        raise ValueError(PAINTER_OPEN)
    schedule(j, 'edit_mesh' if tool == 'blender' else 'edit_paint', from_chat=False)
    chat_note(j, 'Using your Blender edit: new colour bake, Painter bake and material.' if tool == 'blender'
              else 'Using your Painter edit: its maps replace the material.')
    return 'queued'


def blender_export(j):
    """The saved .blend -> edit/<name>_low_edit.fbx (headless Blender). EditRefused when it cannot be used."""
    p, exe = edit_paths(j), config().get('blender') or ''
    if not os.path.isfile(p['blend']):
        raise EditRefused('No Blender edit yet: "Open in Blender" first.')
    r = subprocess.run([exe, '--background', '--factory-startup', p['blend'], '--python', os.path.join(ROOT, 'tripo', 'edit_low.py'),
                        '--', 'export', p['fbx']],
                       capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN, timeout=900)
    out = r.stdout + r.stderr
    if r.returncode != 0 or 'EDIT exported' not in out:
        raise EditRefused('Your Blender edit was not used: %s' % (edit_error(out) or 'Blender exit %s' % r.returncode))
    log(j, 'Blender: %s' % next(l for l in out.splitlines() if l.startswith('EDIT exported')).replace(p['dir'] + os.sep, '')[5:])


def run_edit(j, kind):
    """Worker part of the manual fix loop. A refusal before anything was overwritten leaves the object as it was."""
    p = edit_paths(j)
    try:
        if kind == 'edit_prep':
            try:
                if shared.on_drive(share_dir(j), shared.painter_rel(j['name'])) \
                        and not os.path.isfile(os.path.join(j['out_dir'], shared.painter_rel(j['name']))):
                    update(j, step='Bringing the Painter project from the drive')
                    shared.fetch_painter(share_dir(j), j['out_dir'], j['name'])
                    log(j, 'Painter project brought from the project drive')
            except OSError as ex:
                raise EditRefused('The Painter project did not come from the project drive: %s' % ex)
            try:
                run_pipeline(j, painter_prep=p['spp'])
            except RuntimeError as ex:         # the copy failed: the object's results were not touched
                raise EditRefused('Your Painter copy was not made: %s' % ex)
            update(j, status='done', step='Done', error='', edit=dict(j.get('edit') or {}, spp_made=mtime(p['spp'])))
            edit_launch(config().get('painter') or '', p['spp'])
            chat_note(j, 'Opened in Painter. Paint, save, close Painter, then "Use edit".')
            return
        if kind == 'edit_mesh':
            update(j, status='pipeline', step='Blender: reading your edit')
            used = mtime(p['blend'])
            if j.pop('edit_from_fbx', False):      # the object's Claude gave an FBX (action use_mesh)
                if not os.path.isfile(p['fbx']):
                    raise EditRefused('The mesh file from the chat is gone.')
            else:
                blender_export(j)
            run_pipeline(j, edit_low=p['fbx'])
            e = {k: v for k, v in (j.get('edit') or {}).items() if k != 'paint'}
            update(j, edit=dict(e, mesh={'t': now_ms()}, blend_used=used), nomad=None)
            edit_shelve(j, ['spp', 'zsrc', 'zobj', 'nsrc', 'nobj'])     # a Painter copy, ZBrush / Nomad files hold the old low
            text = 'Your mesh is in: new colour bake, Painter bake and material.'
        elif kind == 'edit_zbrush':
            update(j, status='pipeline', step='Reading your ZBrush edit')
            if not os.path.isfile(p['zobj']):
                raise EditRefused('Nothing saved from ZBrush: press ZScript > MenaProp Save there first.')
            used = mtime(p['zobj'])
            with open(p['zobj'], 'rb') as f:
                uv = b'\nvt ' in f.read()      # ZRemesher / DynaMesh in ZBrush drop the UVs: then it is unwrapped again
            log(j, 'ZBrush edit: %s' % ('with its UVs' if uv else 'no UVs (it is unwrapped again)'))
            if uv:
                run_pipeline(j, edit_low=p['zobj'])
            else:
                run_pipeline(j, outside_low=p['zobj'])
            e = {k: v for k, v in (j.get('edit') or {}).items() if k != 'paint'}
            update(j, edit=dict(e, mesh={'t': now_ms(), 'tool': 'zbrush'}, zobj_used=used), nomad=None)
            edit_shelve(j, ['spp', 'blend', 'nsrc', 'nobj'])    # a Painter copy, Blender / Nomad files hold the old low
            text = 'Your ZBrush mesh is in: new colour bake, Painter bake and material.'
        elif kind in ('edit_nomad', 'edit_nomad_keep'):
            update(j, status='pipeline', step='Reading your Nomad sculpt')
            if not os.path.isfile(p['nobj']):
                raise EditRefused('Nothing came back from Nomad: press "Use edit" again with Nomad open.')
            bake, used = kind == 'edit_nomad', mtime(p['nobj'])
            mesh, before, pos, same = nomad_match(j)
            if not bake and not same:
                raise EditRefused(NOMAD_NEEDS_BAKE)
            chain = edit_follow(j)
            if pos is not None:
                chain = nomad_follow(j, chain, before, pos)
            low = nomad_low(j, chain[-1]) if same else p['nobj']
            if not bake:
                run_pipeline(j, moved_low=low)
            elif mesh.get('uv') is not None or same:
                run_pipeline(j, edit_low=low, follow=chain)
            else:                              # a remesh in Nomad drops the UVs: it is unwrapped again
                run_pipeline(j, outside_low=low, follow=chain)
            e = {k: v for k, v in (j.get('edit') or {}).items() if k != 'paint' or not bake}
            # the object in Nomad is this low now: it stays linked for the next round
            update(j, edit=dict(e, mesh={'t': now_ms(), 'tool': 'nomad'}, nobj_used=used, follow=chain))
            edit_shelve(j, (['spp'] if bake else []) + ['blend', 'zsrc', 'zobj'])   # they hold the old low
            text = ('Your Nomad sculpt is in with the maps it had (no bake).' if not bake else
                    'Your Nomad sculpt is in: new colour bake, Painter bake and material.' + (
                        ' The HD model followed the sculpt.' if pos is not None else
                        ' It was remeshed in Nomad, so the HD model could not follow it: where you changed the shape, look at the baked detail.'))
        else:
            if painter_open():
                raise EditRefused(PAINTER_OPEN)
            used = mtime(p['spp'])
            run_pipeline(j, painter_project=p['spp'])
            update(j, edit=dict(j.get('edit') or {}, paint={'t': now_ms()}, spp_used=used))
            text = 'Your paint is in.'
        update(j, status='done', step='Done', error='', finished=now_ms())
        log(j, 'Done')
        version_snapshot(j, j.pop('change_label', None) or VLABEL.get(kind, 'Change'), j.pop('change_by', None) or 'you', kind)
        chat_add(j, 'result', text, finished=j['finished'])
    except EditRefused as ex:
        if j.get('status') == 'canceled':
            return
        update(j, status='done', step='Done', error='')
        log(j, 'Edit not used: %s' % ex)
        chat_note(j, str(ex)[:400])
    except Exception as ex:  # noqa: BLE001  every failure ends up on the job card
        if j.get('status') == 'canceled':
            return
        update(j, status='failed', step='Error', error=str(ex)[:600], finished=now_ms())
        log(j, 'ERROR: %s' % ex)
        chat_note(j, 'The run failed: %s' % str(ex)[:300])


# ------------------------------------------------------------------ Nomad Sculpt (app/nomad.py, 2026-12-08)
# "Open in Nomad" sends the low (OBJ with its UVs, made by Blender like the ZBrush one) and its base colour to Nomad
# Sculpt on the iPad over the local network; "Use edit" asks Nomad for the object's current mesh (or takes the one the
# user sent with Send in Nomad's Link tab) and runs the rest again like a ZBrush edit. j['nomad']: {mesh_id,
# geometry_id} while the object is in Nomad. settings.json 'nomad': {host (typed address, '' = search), token (the
# pairing token, DPAPI-encrypted)}.
NOMAD_MAX_FACES = 300000            # a game low; more means Nomad's resolution was raised (multires / dyntopo)


def nomad_settings():
    return settings_get().get('nomad') or {}


def nomad_token(token=None):
    """Nomad's pairing token, kept encrypted for this Windows user (DPAPI); set with token=..., read without."""
    if token is not None:
        enc = base64.b64encode(higgsfield_mcp._dpapi(token.encode('utf-8'), True)).decode() if token else ''
        settings_set(nomad=dict(nomad_settings(), token=enc))
        return token
    enc = nomad_settings().get('token') or ''
    try:
        return higgsfield_mcp._dpapi(base64.b64decode(enc), False).decode('utf-8') if enc else ''
    except Exception:  # noqa: BLE001  another Windows user or a broken value: Nomad asks for approval again
        return ''


def nomad_job(mesh_id, name=''):
    """The object linked to this Nomad object (by id, else by name among the linked ones)."""
    with LOCK:
        linked = [j for j in JOBS if j.get('nomad')]
    return (next((j for j in linked if j['nomad'].get('mesh_id') == mesh_id), None)
            or next((j for j in linked if name and j['name'] == name), None))


def nomad_take(j, mesh):
    """A mesh from Nomad -> edit/<name>_low_nomad.obj. NomadError when it cannot be a low."""
    faces = len(mesh['faces'])
    if faces > NOMAD_MAX_FACES:
        raise nomad.NomadError('The mesh from Nomad has %s faces; a low-poly needs far fewer. Lower its resolution in Nomad '
                               '(Multires: pick a lower level, or Decimate) and press Use edit again.' % format(faces, ','))
    p = edit_paths(j)
    os.makedirs(p['dir'], exist_ok=True)
    nomad.write_obj(p['nobj'], mesh, j['name'])
    log(j, 'From Nomad: edit/%s (%d faces, %s)' % (os.path.basename(p['nobj']), faces, 'with UVs' if mesh.get('uv') is not None else 'no UVs'))
    return faces


def nomad_pairing(j):
    return lambda: chat_note(j, 'Nomad asks to approve this PC: on the iPad, accept MenaProp in Nomad (once).')


def nomad_src(j):
    """The current low as a mesh (edit/<name>_low_nomad_src.obj, made by Blender when the low is newer)."""
    p = edit_paths(j)
    low = os.path.join(j['out_dir'], '%s_low.fbx' % j['name'])
    os.makedirs(p['dir'], exist_ok=True)
    if not os.path.isfile(p['nsrc']) or os.path.getmtime(p['nsrc']) < os.path.getmtime(low):
        r = subprocess.run([config().get('blender') or '', '--background', '--factory-startup', '--python',
                            os.path.join(ROOT, 'zbrush', 'hd_to_obj.py'), '--', low, p['nsrc'], '--uv'],
                           capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN, timeout=600)
        if not os.path.isfile(p['nsrc']) or not re.search(r'^OBJ \d+', r.stdout or '', re.M):
            raise EditRefused('the low could not be prepared for Nomad: %s' % (r.stdout + r.stderr).strip()[-200:])
    return nomad.read_obj(p['nsrc'])


NOMAD_NEEDS_BAKE = ('The mesh from Nomad is not the low with moved points any more (remeshed or subdivided there), so the maps it has '
                    'do not fit. Press "Use edit" again and choose Bake again.')


def nomad_match(j):
    """The mesh from Nomad against the low: (mesh, the low before, its sculpted positions or None, same vertices)."""
    mesh, before = nomad.read_obj(edit_paths(j)['nobj']), nomad_src(j)
    m = nomad.match(before, mesh)
    return (mesh, before) + (m if m else (None, False))


def edit_follow(j):
    """[[before, after], ...] file names in edit/: the sculpts the HD model must follow before a bake (it is the model
    from Tripo, unchanged). Emptied by an automatic run."""
    d = edit_paths(j)['dir']
    chain = (j.get('edit') or {}).get('follow') or []
    if any(not os.path.isfile(os.path.join(d, f)) for pair in chain for f in pair):
        raise EditRefused('The earlier Nomad sculpt\'s files are not in this object\'s edit folder, so a bake would use the wrong shape. '
                          'Bring back a version from before the sculpt, or make the low again.')
    return [list(pair) for pair in chain]


def nomad_follow(j, chain, before, pos):
    """The chain with this sculpt. One right after another is one move: the last pair gets a new end (new files each
    time, so the versions in the history keep theirs)."""
    d, tag = edit_paths(j)['dir'], '%d_%s' % (now_ms(), secrets.token_hex(2))
    after = 'follow_%s_after.obj' % tag
    nomad.write_obj(os.path.join(d, after), dict(before, positions=pos), j['name'])
    if chain:
        last = nomad.read_obj(os.path.join(d, chain[-1][1]))
        size = float(max(before['positions'].max(0) - before['positions'].min(0))) or 1.0
        if last['faces'].shape == before['faces'].shape and (last['faces'] == before['faces']).all() and \
                abs(last['positions'] - before['positions']).max() < size * 1e-3:
            return chain[:-1] + [[chain[-1][0], after]]
    first = 'follow_%s_before.obj' % tag
    nomad.write_obj(os.path.join(d, first), before, j['name'])
    return chain + [[first, after]]


def nomad_low(j, pair):
    """The current low with the sculpted positions -> edit/<name>_low_nomad.fbx (tripo/move_low.py): its UVs, shading
    and material stay."""
    p = edit_paths(j)
    fbx = os.path.join(p['dir'], '%s_low_nomad.fbx' % j['name'])
    if os.path.isfile(fbx):
        os.remove(fbx)
    r = subprocess.run([config().get('blender') or '', '--background', '--factory-startup', '--python',
                        os.path.join(ROOT, 'tripo', 'move_low.py'), '--', os.path.join(j['out_dir'], '%s_low.fbx' % j['name']),
                        p['nsrc'], os.path.join(p['dir'], pair[1]), fbx],
                       capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN, timeout=600)
    m = re.search(r'^MOVED (\d+) ([\d.]+)', r.stdout or '', re.M)
    if not m or not os.path.isfile(fbx):
        e = re.search(r'MOVE ERROR (.*)', r.stdout + r.stderr)
        raise EditRefused('The sculpt could not be put on the low: %s' % (e.group(1) if e else (r.stdout + r.stderr).strip()[-200:]))
    log(j, 'Nomad sculpt: %s points moved, at most %s%% of the size' % m.groups())
    return fbx


def nomad_push(j):
    """The low (made into edit/<name>_low_nomad_src.obj when the low is newer) and its base colour to Nomad."""
    p = edit_paths(j)
    mesh = nomad_src(j)
    link = j.get('nomad') or {}
    gid = link.get('geometry_id') or uuid.uuid4().hex
    albedo = os.path.join(j['out_dir'], 'substance', '%s_AlbedoTransparency.png' % j['name'])
    mid = NOMAD.push(mesh, j['name'], link.get('mesh_id') or uuid.uuid4().hex, gid, albedo, note=nomad_pairing(j))
    update(j, nomad={'mesh_id': mid, 'geometry_id': gid, 't': now_ms()},
           edit=dict(j.get('edit') or {}, nobj_made=mtime(p['nobj']) or 0))
    log(j, 'Sent to Nomad: %d faces%s' % (len(mesh['faces']), ' with the base colour' if os.path.isfile(albedo) else ''))
    return len(mesh['faces'])


def nomad_open_edit(j):
    """Thread: "Open in Nomad"."""
    try:
        nomad_push(j)
        chat_note(j, 'The low is in Nomad on the iPad. Sculpt it there, then press "Use edit" here (or Send in Nomad\'s Link tab).')
    except nomad.NomadError as e:
        chat_note(j, str(e))
    except Exception as e:  # noqa: BLE001  the click must always get an answer in the chat
        chat_note(j, 'Could not send to Nomad: %s' % str(e)[:300])
    finally:
        EDIT_OPENING.discard(j['id'])


def nomad_apply(j, bake=False):
    """Thread: "Use edit": the object's mesh from Nomad (or the one sent from Nomad earlier), then the edit run: with
    the maps it has, or (bake) baked again."""
    try:
        link, mesh = j.get('nomad') or {}, None
        try:
            if not link:
                raise nomad.NomadError('Open it in Nomad first.')
            mesh = NOMAD.fetch(link['mesh_id'], j['name'], note=nomad_pairing(j))
        except nomad.NomadError:
            e, t = j.get('edit') or {}, mtime(edit_paths(j)['nobj'])
            if not t or t <= max(e.get('nobj_used') or 0, e.get('nobj_made') or 0) + 1:
                raise                          # no unused Send from Nomad to fall back on
            log(j, 'Nomad not reachable: the mesh sent from Nomad earlier is used')
        if mesh is not None:
            nomad_take(j, mesh)                # a refusal here (too many faces) never falls back to an older file
        if not bake and not nomad_match(j)[3]:
            raise nomad.NomadError(NOMAD_NEEDS_BAKE)
        schedule(j, 'edit_nomad' if bake else 'edit_nomad_keep', from_chat=False)
        chat_note(j, 'Using your Nomad sculpt: the HD model follows it, then new colour bake, Painter bake and material.' if bake else
                  'Using your Nomad sculpt with the maps it has (no bake).')
    except nomad.NomadError as e:
        chat_note(j, str(e))
    except Exception as e:  # noqa: BLE001
        chat_note(j, 'Could not take the sculpt from Nomad: %s' % str(e)[:300])
    finally:
        EDIT_OPENING.discard(j['id'])


def nomad_received(mesh_id, name, mesh):
    """Nomad's Send (its Link tab): the mesh of a linked object is kept for "Use edit"; nothing runs by itself."""
    j = nomad_job(mesh_id, name)
    if not j:
        return
    try:
        faces = nomad_take(j, mesh)
        chat_note(j, 'Nomad sent the sculpt (%s faces). Press "Use edit" to take it.' % format(faces, ','))
    except nomad.NomadError as e:
        chat_note(j, str(e))


def nomad_requested(mesh_id):
    """Nomad's Get: the linked object's low again."""
    j = nomad_job(mesh_id) if mesh_id else None
    if j and j['id'] not in EDIT_OPENING:
        EDIT_OPENING.add(j['id'])
        nomad_open_edit(j)


NOMAD = nomad.Link(nomad_token, nomad_token, host=lambda: nomad_settings().get('host') or '',
                   on_mesh=nomad_received, on_request=nomad_requested, log=lambda s: print(s, flush=True))


def nomad_act(req):
    """POST /api/nomad: {action: status} / {action: set, host} (the typed address, '' = search the network) /
    {action: forget} (pair again)."""
    a = (req or {}).get('action') or 'status'
    if a == 'set':
        host = str(req.get('host') or '').strip()[:100]
        if host and not re.fullmatch(r'[A-Za-z0-9.\-]+(:\d{1,5})?', host):
            raise ValueError('Type the iPad\'s address, e.g. 192.168.1.20')
        settings_set(nomad=dict(nomad_settings(), host=host))
        NOMAD.start()
    elif a == 'forget':
        nomad_token('')
    elif a != 'status':
        raise ValueError('action must be status, set or forget')
    return nomad_public()


def nomad_public():
    return dict(NOMAD.status(), host=nomad_settings().get('host') or '', paired=bool(nomad_settings().get('token')))


# ------------------------------------------------------------------ version history (app/versions.py)
# Every change that finishes leaves a copy of the result in <run>/versions/vNNN/; the History tab views one in 3D and
# brings one back. The label says what changed, "by" who asked for it: you (the app's own buttons), claude (the
# object's chat) or app (automatic).
VLABEL = {'material': 'Material changed', 'pipeline': 'Made again (no credits)', 'paid': 'New model or texture (paid)',
          'edit_mesh': 'Mesh edited in Blender', 'edit_zbrush': 'Mesh edited in ZBrush', 'edit_nomad': 'Sculpted in Nomad', 'edit_nomad_keep': 'Sculpted in Nomad (no bake)', 'edit_paint': 'Painted in Painter', None: 'First result', '': 'First result'}


def version_state(j):
    s = j.get('settings') or {}
    return {'material': j.get('material') or {}, 'material_plan': j.get('material_plan'), 'edit': j.get('edit'),
            'engine': s.get('material'), 'faceLimit': s.get('faceLimit'), 'sizeLog2': s.get('sizeLog2')}


def version_snapshot(j, label=None, by=None, kind=''):
    """Keep the current result as a new version (nothing when it equals the newest one). Never fails a run."""
    if label is None:
        label = j.pop('change_label', None)
    if by is None:
        by = j.pop('change_by', None)
    try:
        e = versions.snapshot(j['out_dir'], j['name'], label or 'Change', by or 'app', kind, version_state(j))
    except OSError as ex:
        log(j, 'The version was not kept: %s' % ex)
        return None
    if e:
        log(j, 'Version v%03d kept: %s' % (e['n'], e['label']))
        update(j, versions_n=e['n'])                     # the History tab reads its list again
    return e


def thumbs_missing(j):
    """The versions whose files are here but that have no small picture yet, newest first."""
    out = j['out_dir']
    return [v for v in reversed(versions.load(out)) if versions.thumb_rel(v) and not versions.missing(out, v)
            and not os.path.isfile(os.path.join(out, versions.thumb_rel(v)))]


def thumbs_fill(j):
    """The small pictures that are missing, before the object goes to the drive. From the version's own render; one with
    parts (glass, ...) is rendered with them by Blender, small, from the same camera. Never fails."""
    out, n = j['out_dir'], 0
    for v in thumbs_missing(j):
        dst = os.path.join(out, versions.thumb_rel(v))
        if versions.thumb_plain(out, v):                  # also when an equal version just got it
            n += 1
            continue
        blender = config().get('blender')
        if not blender or not os.path.isfile(blender) or not all(k in (v.get('blobs') or {}) for k in versions.NEEDED):
            continue
        src = {k: versions.blob_path(out, h, k) for k, h in v['blobs'].items()}
        pts = [versions.blob_path(out, h, fn) for fn, h in sorted(v['parts'].items()) if fn.lower().endswith('.glb')]
        tmp = tempfile.mkdtemp(prefix='menaprop_thumb_')
        try:
            subprocess.run([blender, '--background', '--factory-startup', '--python', os.path.join(ROOT, 'tripo', 'preview_pbr.py'), '--',
                            src['low.fbx'], os.path.join(tmp, 't'), src['AlbedoTransparency.png'], src['MetallicSmoothness.png'],
                            src['Normal.png']] + pts, capture_output=True, creationflags=NOWIN, timeout=300,
                           env=dict(os.environ, PREVIEW_SHOTS='persp', PREVIEW_SIZE=str(versions.THUMB_PX * 2)))
            versions.thumb_save(os.path.join(tmp, 't_persp.png'), dst)
            n += 1
        except (OSError, ValueError, ImportError, subprocess.SubprocessError) as ex:
            print('No small picture of %s v%03d: %s' % (j['name'], v['n'], str(ex)[:120]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return n


def version_baseline(j):
    """Before the first change of an object made before the history existed: keep what it is now."""
    if j.get('status') in ('done', 'failed', 'canceled') and not versions.load(j['out_dir']):
        version_snapshot(j, 'How it was before the history began', 'app', 'baseline')


def change_note(j, label, by):
    """What the next finished run is about, for its version (the label of a chat action, a button, ...)."""
    j['change_label'], j['change_by'] = str(label)[:200], by


def preview_glb(low, albedo, ms, normal, out_glb):
    """The viewer's GLB from a low and its three Unity maps (as run_prop does it): glTF metal/rough = G roughness
    (1 - smoothness), B metallic."""
    cfg = config()
    mr = out_glb[:-4] + '_metalrough.png'
    w = subprocess.run(['magick', 'identify', '-format', '%w', ms], capture_output=True, text=True, creationflags=NOWIN).stdout.strip()
    if not w.isdigit():
        raise RuntimeError('The maps of this version cannot be read.')
    r = subprocess.run(['magick', '-size', '%sx%s' % (w, w), 'xc:black', '(', ms, '-alpha', 'extract', '-negate', ')',
                        '(', ms, '-alpha', 'off', '-channel', 'R', '-separate', '+channel', ')', '-combine',
                        '-define', 'png:color-type=2', mr], capture_output=True, text=True, creationflags=NOWIN)
    if r.returncode != 0:
        raise RuntimeError('ImageMagick: %s' % (r.stderr or '').strip()[-200:])
    r = subprocess.run([cfg.get('blender') or 'blender', '--background', '--factory-startup', '--python',
                        os.path.join(ROOT, 'tripo', 'make_preview_glb.py'), '--', low, out_glb, albedo, mr, normal],
                       capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN, timeout=600)
    if not os.path.isfile(out_glb):
        raise RuntimeError('Blender did not make the GLB: %s' % ((r.stdout + r.stderr).strip()[-200:]))
    return out_glb


# ------------------------------------------------------------------ Prism assets into MenaProp (2026-12-06)
# An asset that is only in Prism (made elsewhere, or before MenaProp) becomes a MenaProp object: its product's latest
# model file is the high (a new low is made) or already the low ("use it as it is"). "Pieces…" first splits a model that
# holds several things side by side (barks of a tree) into its pieces (tripo/split_pieces.py), and each picked piece
# becomes an object of its own.
IMPORTS = os.path.join(APP_DIR, 'imports')
MODEL_EXT = ('.fbx', '.glb', '.gltf', '.obj')


def prism_product_file(asset_path, product):
    """The model file of the product's latest version (from the library tree; older trees: looked for on disk)."""
    tree = PRISM_LIB.get('tree') or {}
    a = next((x for x in tree.get('assets') or [] if x.get('path') == asset_path), None)
    pr = next((x for x in (a or {}).get('products') or [] if x.get('name') == product), None)
    if not pr or not pr.get('latest'):
        raise ValueError('This product has no version in Prism yet.')
    f = pr.get('file_path') or ''
    if not f and tree.get('root') and pr.get('file'):
        hits = glob.glob(os.path.join(tree['root'], '*', 'Assets', *asset_path.split('/'), 'Export', product, pr['latest'], '**', pr['file']),
                         recursive=True)
        f = hits[0] if hits else ''
    if not f or not os.path.isfile(f):
        raise ValueError('The file of %s %s was not found (is the drive connected?).' % (product, pr.get('latest')))
    if os.path.splitext(f)[1].lower() not in MODEL_EXT:
        raise ValueError('%s is not a model MenaProp can read (FBX, GLB, glTF or OBJ).' % os.path.basename(f))
    return f


def split_pieces(src, out, most=24):
    blender = config().get('blender')
    if not blender or not os.path.isfile(blender):
        raise ValueError('Blender was not found on this computer.')
    p = subprocess.run([blender, '--background', '--factory-startup', '--python', os.path.join(ROOT, 'tripo', 'split_pieces.py'),
                        '--', src, out, '--max', str(most)], capture_output=True, text=True, encoding='utf-8', errors='replace',
                       creationflags=NOWIN, timeout=900)
    bad = re.search(r'^SPLITFAIL (.+)$', p.stdout or '', re.M)
    if bad:
        raise ValueError(bad.group(1).strip())
    pieces = [{'n': int(m.group(1)), 'tris': int(m.group(2)), 'size': [float(m.group(3)), float(m.group(4)), float(m.group(5))]}
              for m in re.finditer(r'^PIECE (\d+) (\d+) ([\d.]+) ([\d.]+) ([\d.]+)\s*$', p.stdout or '', re.M)]
    if not pieces:
        raise ValueError('Blender could not split the model (%s).' % ((p.stderr or p.stdout or '').strip()[-200:] or 'no answer'))
    return pieces


PIECES_MAX_MB = 60          # a model bigger than this is not split (a furred character took 3.3 GB of Blender, 2026-12-10)


def looks_rigged(asset_path, product):
    """A rigged character in Prism: under Characters/, or a *_rig / *_anim product. The prop import would split or remesh it."""
    return asset_path.split('/')[0].lower() == 'characters' or bool(re.search(r'_(rig|anim)$', product, re.I))


def prism_product_version(asset_path, product):
    tree = PRISM_LIB.get('tree') or {}
    a = next((x for x in tree.get('assets') or [] if x.get('path') == asset_path), None)
    pr = next((x for x in (a or {}).get('products') or [] if x.get('name') == product), None)
    return (pr or {}).get('latest') or ''


def import_character(d):
    """POST /api/import {action: character, asset_path, rig_product, anim_product, name, animal}: a character rigged and
    animated elsewhere becomes a MenaProp character, free. The rig product holds the FBX (body + fur skinned to LionRig)
    and the .blend the clips were made on; the anim product one FBX per clip and a README with the state names."""
    asset_path = str(d.get('asset_path') or '').strip('/')
    rig_product, anim_product = str(d.get('rig_product') or ''), str(d.get('anim_product') or '')
    name = str(d.get('name') or '').strip()
    rig_fbx = prism_product_file(asset_path, rig_product)
    if os.path.splitext(rig_fbx)[1].lower() != '.fbx':
        raise ValueError('The rig product must be an FBX (%s).' % os.path.basename(rig_fbx))
    rig_dir = os.path.dirname(rig_fbx)
    blends = sorted(glob.glob(os.path.join(rig_dir, '*.blend')), key=lambda f: ('rig' not in os.path.basename(f).lower(), f))
    if not blends:
        raise ValueError('%s has no .blend next to its FBX (the rig the clips were made on).' % rig_product)
    clips = []
    if anim_product:
        anim_dir = os.path.dirname(prism_product_file(asset_path, anim_product))
        clips = character.import_clip_list(anim_dir)
        if not clips:
            raise ValueError('%s has no clip FBX.' % anim_product)
    imported = {'asset_path': asset_path, 'rig_product': rig_product, 'rig_version': prism_product_version(asset_path, rig_product),
                'anim_product': anim_product or None, 'anim_version': prism_product_version(asset_path, anim_product) if anim_product else None,
                'rig_fbx': rig_fbx, 'rig_blend': blends[0], 'clips': clips}
    j = new_job({'mode': 'files', 'name': name, 'highFile': rig_fbx, 'kind': 'character', 'animal': d.get('animal'),
                 'video': 'none', 'unity': False, 'prism_asset': asset_path, 'source': 'prism', 'imported': imported})
    log(j, 'Brought in from Prism as a character: %s · %s %s%s' % (asset_path, rig_product, imported['rig_version'],
        ' + %s %s (%d clips)' % (anim_product, imported['anim_version'], len(clips)) if anim_product else ''))
    return {'made': [{'id': j['id'], 'name': j['name']}]}


def import_act(d):
    """POST /api/import {action: pieces (asset_path, product) | make (asset_path, product, id?, items: [{piece, name,
    as_low}])}. pieces: the model split into its pieces, with pictures. make: one MenaProp object per item (piece 0 = the
    whole model). No credits: the low, the bake and the material are made here."""
    a = d.get('action')
    asset_path, product = str(d.get('asset_path') or ''), str(d.get('product') or '')
    if a == 'character':
        return import_character(d)
    if a in ('pieces', 'make') and looks_rigged(asset_path, product):
        raise ValueError('%s / %s looks like a rigged character: bring it in as a character (Characters / a *_rig product), '
                         'not as a prop.' % (asset_path, product))
    if a == 'pieces':
        src = prism_product_file(asset_path, product)
        if os.path.getsize(src) > PIECES_MAX_MB * 1e6:
            raise ValueError('%s is %d MB: too heavy to split into pieces (at most %d MB).' % (
                os.path.basename(src), os.path.getsize(src) // 1000000, PIECES_MAX_MB))
        iid = uuid.uuid4().hex[:10]
        out = os.path.join(IMPORTS, iid)
        os.makedirs(out)
        pieces = split_pieces(src, out)
        with open(os.path.join(out, 'import.json'), 'w', encoding='utf-8') as f:
            json.dump({'source': src, 'asset_path': asset_path, 'product': product, 'pieces': pieces}, f)

        def pic(name):
            try:
                with open(os.path.join(out, name), 'rb') as fh:
                    return 'data:image/jpeg;base64,' + base64.b64encode(fh.read()).decode()
            except OSError:
                return ''
        return {'id': iid, 'whole': pic('whole.jpg'), 'pieces': [dict(x, pic=pic('piece_%02d.jpg' % x['n'])) for x in pieces]}
    if a != 'make':
        raise ValueError('unknown action')
    items = d.get('items') if isinstance(d.get('items'), list) else []
    if not 1 <= len(items) <= 24:
        raise ValueError('Pick what to bring in.')
    iid = str(d.get('id') or '')
    out = os.path.join(IMPORTS, iid) if re.fullmatch(r'[0-9a-f]{10}', iid) else ''
    folder = '/'.join(asset_path.split('/')[:-1])
    plan = []
    for it in items:
        n, name = int((it or {}).get('piece') or 0), str((it or {}).get('name') or '').strip()
        if not re.fullmatch(r'[A-Za-z0-9_]{1,60}', name):
            raise ValueError('"%s": a name can only have letters, digits and _ (60 at most).' % name)
        if n:
            src = os.path.join(out, 'piece_%02d.glb' % n) if out else ''
            if not src or not os.path.isfile(src):
                raise ValueError('Split the model into its pieces again (piece %d is not there any more).' % n)
            where = (folder + '/' + name) if folder else name
        else:
            src = prism_product_file(asset_path, product)
            if os.path.splitext(src)[1].lower() not in ('.fbx', '.glb'):       # glTF / OBJ: made a GLB first
                conv = os.path.join(IMPORTS, uuid.uuid4().hex[:10])
                split_pieces(src, conv, most=1)
                src = os.path.join(conv, 'piece_01.glb')
            where = asset_path
        plan.append((name, src, bool(it.get('as_low')), where))
    made = []
    for name, src, as_low, where in plan:
        j = new_job({'mode': 'files', 'name': name, 'highFile': src, 'lowFile': src if as_low else '',
                     'prism_asset': where, 'faceLimit': int(d.get('faceLimit') or 5000), 'sizeLog2': int(d.get('sizeLog2') or 12),
                     'material': d.get('material') if d.get('material') in ('auto', 'painter', 'designer') else 'auto'})
        update(j, imported={'asset_path': asset_path, 'product': product, 'file': os.path.basename(src), 'as_low': as_low})
        log(j, 'Brought in from Prism: %s · %s%s' % (asset_path, product, ' (used as the low-poly as it is)' if as_low else ''))
        made.append({'id': j['id'], 'name': name})
    return {'made': made}


def material_full(j):
    """Every Designer value of the object as its last material run used them: defaults < the run's automatic values
    (substance/material/<name>_auto.json) < the values set by hand or by Claude."""
    values = {k: v[0] for k, v in MATERIAL_PARAMS.items()}
    try:
        with open(os.path.join(j['out_dir'], 'substance', 'material', j['name'] + '_auto.json'), encoding='utf-8') as f:
            values.update((json.load(f).get('values') or {}))
    except (OSError, ValueError, AttributeError):
        pass
    values.update(j.get('material') or {})
    return values


def looks_act(d):
    """POST /api/looks {action: list | save (job, name) | delete (id) | apply (id, jobs: [...])}."""
    a = d.get('action') or 'list'
    if a == 'save':
        j = job(str(d.get('job') or ''))
        if not j:
            raise ValueError('Which object?')
        if (j.get('settings') or {}).get('material', 'designer') != 'designer':
            raise ValueError('Only a Designer material can be kept as a look (switch to Designer sliders first).')
        e = looks.save(APP_DIR, d.get('name'), material_full(j), MATERIAL_PARAMS, j['name'],
                       os.path.join(j['out_dir'], j['name'] + '_preview_front.png'))
        log(j, 'Look "%s" kept in the material library' % e['name'])
    elif a == 'delete':
        looks.delete(APP_DIR, str(d.get('id') or ''))
    elif a == 'apply':
        e = looks.get(APP_DIR, str(d.get('id') or ''))
        ids = d.get('jobs') if isinstance(d.get('jobs'), list) else [d.get('job')]
        done, skipped = [], []
        for jid in ids:
            j = job(str(jid or ''))
            if not j:
                continue
            if not os.path.isdir(os.path.join(j['out_dir'], 'substance')) or j['status'] == 'waiting':
                skipped.append(j['name'])
                continue
            change_note(j, 'Look "%s"' % e['name'], 'you')
            apply_actions(j, [{'type': 'set_material', 'params': dict(e['values']), 'summary': 'Look "%s"' % e['name']}])
            done.append(j['name'])
        if not done:
            raise ValueError('None of them has a finished material yet.' if skipped else 'Which object?')
        return {'applied': done, 'skipped': skipped}
    elif a != 'list':
        raise ValueError('unknown action')
    out = []
    for e in reversed(looks.load(APP_DIR)):
        thumb = ''
        if e.get('thumb'):
            try:
                with open(os.path.join(looks.folder(APP_DIR), e['thumb']), 'rb') as f:
                    thumb = 'data:image/png;base64,' + base64.b64encode(f.read()).decode()
            except OSError:
                pass
        out.append({'id': e['id'], 'name': e['name'], 'values': e['values'], 'from': e.get('from'), 't': e.get('t'), 'thumb': thumb})
    return {'looks': out}


VARIANT_PRESETS = {                     # quick variations, on top of the object's own values
    'clean': ('Clean', {'oxide_amount': 0.08, 'polish_amount': 0.35}),
    'worn': ('Worn', {'oxide_amount': 0.9, 'polish_amount': 0.85, 'cavity_reach': 1.0}),
    'dark': ('Dark', {'silver_bright': 0.62, 'oxide_amount': 0.75, 'rough_metal': 0.5}),
}


def variants_act(j, d):
    """POST /api/jobs/<id>/variants {action: info | make, items: [{name, kind: clean | worn | dark | look:<id>}]}.
    make: new objects from this one's files, each with its own material run (seconds each, no credits)."""
    if d.get('action') == 'info':
        return {'presets': [{'kind': k, 'label': v[0]} for k, v in VARIANT_PRESETS.items()],
                'bytes': variants.size(j['out_dir'])}
    partial_guard(j)
    if j['status'] in ('queued', 'tripo', 'pipeline', 'waiting') or not os.path.isdir(os.path.join(j['out_dir'], 'substance')):
        raise ValueError('Make variations of a finished object.')
    items = d.get('items')
    if not isinstance(items, list) or not 1 <= len(items) <= 6:
        raise ValueError('Pick one to six variations.')
    plan, names = [], {x['name'].lower() for x in JOBS}
    for it in items:
        name, kind = str((it or {}).get('name') or '').strip(), str((it or {}).get('kind') or '')
        if not re.fullmatch(r'[A-Za-z0-9_]{1,60}', name):
            raise ValueError('"%s": a name can only have letters, digits and _ (60 at most).' % name)
        if name.lower() in names:
            raise ValueError('There is already an object called %s.' % name)
        names.add(name.lower())
        if kind in VARIANT_PRESETS:
            label, params = VARIANT_PRESETS[kind]
        elif kind.startswith('look:'):
            lk = looks.get(APP_DIR, kind[5:])
            label, params = 'Look "%s"' % lk['name'], dict(lk['values'])
        else:
            raise ValueError('unknown variation')
        plan.append((name, label, params))
    made = []
    folder = '/'.join(prism_defaults(j)['asset_path'].split('/')[:-1])       # beside the original in the library
    for name, label, params in plan:
        out = os.path.join(os.path.dirname(j['out_dir']), name + '_tripo')
        k = 2
        while os.path.exists(out) or any(x.get('out_dir') == out for x in JOBS):
            out = os.path.join(os.path.dirname(j['out_dir']), '%s_tripo_%d' % (name, k)); k += 1
        variants.copy_run(j['out_dir'], j['name'], out, name)
        v = variants.record(j, name, out, lambda t, n=name, o=out: variants.rewrite(t, j['out_dir'], o, j['name'], n))
        v.update(id=uuid.uuid4().hex[:10], name=name, out_dir=out, created=now_ms(), finished=now_ms(), status='done',
                 step='Done', error='', log=[], prism_asset=(folder + '/' + name) if folder else name,
                 variant_of={'id': j['id'], 'name': j['name'], 'label': label})
        with LOCK:
            JOBS.insert(0, v)
        save_jobs()
        log(v, 'Variation of %s (%s): its files were copied, its material is made now' % (j['name'], label))
        change_note(v, label, 'you')
        apply_actions(v, [{'type': 'set_material', 'params': params, 'summary': '%s (variation of %s)' % (label, j['name'])}])
        made.append(name)
    chat_note(j, 'Variations made: %s.' % ', '.join(made))
    return {'made': made}


def rename_job(j, name):
    """POST /api/jobs/<id>/rename {name}: rename an object in place — its name, folder, files and records.
    An object already sent to Prism keeps its Prism asset and product names so Unity links do not break."""
    partial_guard(j)
    if j['status'] in ('queued', 'tripo', 'pipeline') or j['id'] in CHAT_BUSY or j['id'] in UNITY_BUSY \
            or j['id'] in EXPORT_BUSY or j['id'] in CAND_BUSY:
        raise ValueError('%s is busy right now; rename it when it is done.' % j['name'])
    new = str(name or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_]{1,60}', new):
        raise ValueError('The asset name can only have letters, digits and _ (60 at most).')
    old = j['name']
    if new == old:
        raise ValueError('This object is already called %s.' % new)
    if any(x is not j and x['name'].lower() == new.lower() for x in JOBS):
        raise ValueError('There is already an object called %s.' % new)
    src = j['out_dir']
    dst = variants.rename_dir(src, old, new)
    if any(x is not j and os.path.normcase(os.path.normpath(x.get('out_dir') or '')) == os.path.normcase(os.path.normpath(dst))
           for x in JOBS):
        raise ValueError('The folder for %s exists already.' % new)
    variants.rename_run(src, old, dst, new)
    shared.renamed(share_dir(j), dst, old, new)
    rw = lambda v: json.loads(variants.rewrite(json.dumps(v), src, dst, old, new))   # noqa: E731
    # preserve identity, history prose, external links (Prism when published, variant/import origin)
    keep = {'id', 'name', 'out_dir', 'prism', 'prism_asset', 'prism_defaults', 'variant_of', 'imported',
            'chat', 'log', 'notes', 'home', 'writer', 'created', 'updated', 'finished', 'status', 'step',
            'mode', 'provider', 'cloud', 'higgsfield', 'clean_image', 'threads', 'costs'}
    patch = {'name': new, 'out_dir': dst}
    for k, v in j.items():
        if k not in keep and v is not None:
            patch[k] = rw(v)
    if j.get('chat'):
        chat_copy = json.loads(json.dumps(j['chat']))
        for m in chat_copy:
            if isinstance(m, dict):
                if isinstance(m.get('image'), str):
                    m['image'] = rw(m['image'])
                p = (m.get('action') or {}).get('params')
                if isinstance(p, dict):
                    for pk in ('image', 'texture_image'):
                        if isinstance(p.get(pk), str):
                            p[pk] = rw(p[pk])
        patch['chat'] = chat_copy
    if not j.get('prism'):
        if j.get('prism_asset'):
            pa = j['prism_asset'].rstrip('/').split('/')
            pa[-1] = new
            patch['prism_asset'] = '/'.join(pa)
        if isinstance(j.get('prism_defaults'), dict):
            pd = dict(j['prism_defaults'])
            if pd.get('asset_path'):
                pa = pd['asset_path'].rstrip('/').split('/')
                pa[-1] = new
                pd['asset_path'] = '/'.join(pa)
            if pd.get('product'):
                pd['product'] = variants.renamed(pd['product'], old, new)
            patch['prism_defaults'] = pd
    update(j, **patch)
    log(j, 'Renamed from %s to %s' % (old, new))
    chat_note(j, 'Renamed from %s to %s' % (old, new))
    if j.get('cloud'):
        SHARE_WAKE.set()
    return {'ok': True, 'name': new, 'out_dir': dst}


def version_glb(j, n):
    """The viewer's GLB of version n: made from its stored low and maps on the first look, then kept in the store."""
    src, glb = versions.sources(j['out_dir'], n), versions.glb_path(j['out_dir'], n)
    if not os.path.isfile(glb):
        missing = [k for k in versions.NEEDED if k not in src]
        if missing:
            raise ValueError('Version v%03d is not complete (%s missing).' % (n, ', '.join(missing)))
        preview_glb(src['low.fbx'], src['AlbedoTransparency.png'], src['MetallicSmoothness.png'], src['Normal.png'], glb)
        versions.gc(j['out_dir'], versions.load(j['out_dir']))      # only the last few viewer GLBs stay
    return glb


def versions_act(j, d):
    """POST /api/jobs/<id>/versions {action: list | view | restore | pin | fetch, n, on}."""
    out, a = j['out_dir'], d.get('action') or 'list'
    if a != 'list':
        try:
            n = int(d.get('n'))
        except (TypeError, ValueError):
            raise ValueError('Which version?')
    if a == 'pin':
        versions.pin(out, n, bool(d.get('on')))
    elif a == 'fetch':                                 # it stayed on the project drive when the object came here
        if not share_dir(j):
            raise ValueError('The project drive is not connected.')
        size = shared.fetch_version(share_dir(j), out, n)
        log(j, 'Version v%03d brought from the project drive (%.0f MB)' % (n, size / 1e6))
    elif a == 'view':                                  # its GLB (made on the first look) and its parts, for the 3D view
        glb = version_glb(j, n)
        rel = lambda p: os.path.relpath(p, out).replace('\\', '/')      # noqa: E731
        return {'n': n, 'glb': rel(glb),
                'parts': [rel(p) for fn, p in versions.part_files(out, n) if fn.lower().endswith('.glb')]}
    elif a == 'restore':
        partial_guard(j)
        if j['status'] in ('queued', 'tripo', 'pipeline', 'waiting'):
            raise ValueError('It is running or waiting; bring a version back when it is done.')
        vs = versions.load(out)
        if versions.current(out, j['name'], vs) is None:         # what it is now was never kept: keep it first
            version_snapshot(j, 'Before going back to v%03d' % n, 'app', 'auto')
        glb = version_glb(j, n)
        v = versions.restore(out, j['name'], n)
        shutil.copyfile(glb, os.path.join(out, j['name'] + '_preview.glb'))
        st, s = v.get('state') or {}, dict(j.get('settings') or {})
        for k in ('faceLimit', 'sizeLog2'):
            if st.get(k):
                s[k] = st[k]
        if st.get('engine'):
            s['material'] = st['engine']
        summ = j.get('summary')
        try:
            with open(os.path.join(out, 'summary.json'), encoding='utf-8') as f:
                summ = json.load(f)
        except (OSError, ValueError):
            pass
        update(j, settings=s, material=st.get('material') or {}, material_plan=st.get('material_plan'), edit=st.get('edit'), nomad=None,
               summary=summ, finished=now_ms(), versions_n=n)
        log(j, 'Back to version v%03d (%s)' % (n, v.get('label')))
        chat_note(j, 'Back to version v%03d: %s.' % (n, v.get('label')))
    elif a != 'list':
        raise ValueError('unknown action')
    freed = versions.migrate(out)                 # copies from before 0.22.1 go into the store the first time
    if freed:
        log(j, 'Version history: %d MB freed (each file is kept once now)' % (freed // 1048576))
    vs = versions.load(out)
    cur = versions.current(out, j['name'], vs)
    return {'keep': versions.KEEP, 'current': cur, 'disk': versions.disk(out), 'freed': freed, 'versions': [
        {'n': v['n'], 't': v['t'], 'label': v['label'], 'by': v.get('by'), 'kind': v.get('kind'), 'pinned': bool(v.get('pinned')),
         'size': v.get('size', 0), 'total': v.get('total', v.get('size', 0)), 'current': v['n'] == cur,
         'thumb': versions.thumb(out, v), 'here': not versions.missing(out, v),
         'fetch': shared.fetch_size(share_dir(j), out, v) if versions.missing(out, v) else 0}
        for v in reversed(vs)]}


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


def anthropic_key(key=None):
    """The Anthropic API key from Settings, kept encrypted for this Windows user (DPAPI) like the tunnel token; set with
    key=... ('' removes it), read without. Never sent back to the page. Used only by chats switched to API credits."""
    if key is not None:
        enc = base64.b64encode(higgsfield_mcp._dpapi(key.encode('utf-8'), True)).decode() if key else ''
        settings_set(anthropic_key=enc)
        return key
    enc = settings_get().get('anthropic_key') or ''
    try:
        return higgsfield_mcp._dpapi(base64.b64decode(enc), False).decode('utf-8') if enc else ''
    except Exception:  # noqa: BLE001  another Windows user or a broken value: set it again
        return ''


def mcp_command():
    """How an MCP client starts MenaProp's server (app/mcp_server.py)."""
    return [os.path.join(os.path.dirname(sys.executable), 'MenaProp-MCP.exe')] if FROZEN else [sys.executable, os.path.join(RES, 'mcp_server.py')]


def mcp_act(d):
    """POST /api/mcp {action: status | connect | remove}: MenaProp's MCP server in this user's Claude Code."""
    a, cmd = d.get('action') or 'status', mcp_command()
    if a in ('connect', 'remove'):
        if not machine.find_claude():
            raise ValueError('Claude Code is not installed on this PC.')
        machine._claude(['mcp', 'remove', '--scope', 'user', 'menaprop'], 60)          # an older path goes first
        if a == 'connect':
            p = machine._claude(['mcp', 'add', '--scope', 'user', 'menaprop', '--'] + cmd, 60)
            if p is None or p.returncode != 0:
                raise ValueError('It could not be added to Claude Code: %s' % ((p.stderr or p.stdout).strip()[-200:] if p else 'no answer'))
    elif a != 'status':
        raise ValueError('action must be status, connect or remove')
    try:
        with open(os.path.join(os.environ.get('USERPROFILE') or os.path.expanduser('~'), '.claude.json'), encoding='utf-8') as f:
            have = (json.load(f).get('mcpServers') or {}).get('menaprop')
    except (OSError, ValueError, AttributeError):
        have = None
    now = [have.get('command')] + list(have.get('args') or []) if isinstance(have, dict) else None
    return {'claude': bool(machine.find_claude()), 'connected': now == cmd, 'other': bool(now) and now != cmd,
            'config': json.dumps({'mcpServers': {'menaprop': {'command': cmd[0], 'args': cmd[1:]}}}, indent=1)}


def app_settings(d):
    """Settings page: the API key (save / remove; only whether one is saved goes back) and the local model
    (local: install | on | off | remove)."""
    if 'key' in d:
        k = str(d.get('key') or '').strip()
        if k and not re.fullmatch(r'sk-ant-[A-Za-z0-9_\-]{20,250}', k):
            raise ValueError('That does not look like an Anthropic API key (it starts with sk-ant-).')
        anthropic_key(k)
    a = d.get('local')
    if a == 'install':
        localllm.install()
        settings_set(local_llm=True)
    elif a in ('on', 'off'):
        settings_set(local_llm=a == 'on')
        if a == 'off':
            localllm.stop()
    elif a == 'remove':
        settings_set(local_llm=False)
        localllm.remove()
    elif a is not None:
        raise ValueError('unknown local model action')
    return {'key_set': bool(anthropic_key()), 'local': localllm.public(settings_get().get('local_llm'))}


# ---- the local model's small jobs (app/localllm.py, app/localjobs.py): each in the background, never blocking
def local_on():
    return bool(settings_get().get('local_llm')) and localllm.installed()


def local_title(j, th):
    """Name a conversation (tab) after its first answer, unless the user named it meanwhile."""
    title = localjobs.tab_title([m for m in thread_messages(j, th) if m.get('role') in ('user', 'assistant')])
    ts = list(j.get('threads') or [])
    if title and any(x['id'] == th and x.get('auto_title') for x in ts):
        update(j, threads=[dict(x, title=title, auto_title=False) if x['id'] == th else x for x in ts])


def local_note_kind(nid, text, kind):
    """Sort a new app note the user did not sort; a kind the user set later wins."""
    k = localjobs.note_kind(text)
    cur = next((n for n in app_notes(force=True) if n.get('id') == nid), None)
    if k and cur and cur.get('kind') == kind and k != kind:
        NOTES_CACHE.update(t=time.time(), path=app_notes_path(),
                           notes=notes.change(app_notes_path(), {'action': 'edit', 'id': nid, 'text': cur['text'], 'kind': k},
                                              shared.me()))


def local_comment(j):
    """A Prism version note drafted from the object's chat (the Send to Prism form asks for it)."""
    if not local_on():
        return {'comment': None}
    return {'comment': localjobs.publish_comment([m for m in j.get('chat') or [] if m.get('role') in ('user', 'assistant')])}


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
    # a new computer: Prism has not opened the team's project yet, so its recent list is empty. Offer the selected one
    # and the projects found on the drives too (looked for in the background, then kept for 10 minutes).
    have = {os.path.normcase(p.get('config') or '') for p in data.get('projects') or []}
    for f in ([data['selected']] if data['selected'] else []) + drive_projects():
        if f and os.path.normcase(f) not in have:
            have.add(os.path.normcase(f))
            data.setdefault('projects', []).append({'name': os.path.basename(os.path.dirname(os.path.dirname(f))), 'config': f,
                                                    'reachable': os.path.isfile(f), 'found': True})
    for p in data.get('projects') or []:           # where each one is (the same name can be on two drives)
        p['where'] = os.path.dirname(os.path.dirname(os.path.dirname(p.get('config') or '')))
    data['prism_found'] = bool(prism_python())
    data['scanning'] = DRIVE_PROJECTS['busy']
    PRISM_CACHE.update(t=time.time(), data=data)
    return data


DRIVE_PROJECTS = {'t': 0, 'list': [], 'busy': False}


def drive_projects():
    """Prism projects on the drives (machine.find_prism_projects); the last answer, looked for again in the background
    when older than 10 minutes."""
    if not DRIVE_PROJECTS['busy'] and time.time() - DRIVE_PROJECTS['t'] > 600:
        DRIVE_PROJECTS['busy'] = True

        def work():
            try:
                DRIVE_PROJECTS['list'] = machine.find_prism_projects()
            finally:
                DRIVE_PROJECTS.update(t=time.time(), busy=False)
                PRISM_CACHE['data'] = None                 # the next list has them
        threading.Thread(target=work, daemon=True).start()
    return list(DRIVE_PROJECTS['list'])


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
    req['lods'] = bool(req.get('lods'))
    req['rigged'] = bool(req.get('rigged'))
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


def prism_review(d):
    """Mark a product version approved / changes wanted / none (prism/publish_prism.py --review). The mark is stored in
    the Prism project, so the whole team sees it; the cached tree is patched at once and read again in the background."""
    proj = PRISM_LIB['project'] or settings_get().get('prism_project')
    req = prism_validate({'project': proj, 'asset_path': d.get('asset_path'), 'product': d.get('product')})
    version, status = str(d.get('version') or ''), str(d.get('status') or '')
    if not re.fullmatch(r'v\d{1,6}', version):
        raise ValueError('That is not a version.')
    if status not in ('approved', 'changes', 'none'):
        raise ValueError('The status must be approved, changes or none.')
    note = ' '.join(str(d.get('note') or '').split())[:300]
    try:
        p = subprocess.run(prism_cmd('--project', req['project'], '--asset-path', req['asset_path'], '--product', req['product'],
                                     '--version', version, '--review', status, '--note', note),
                           capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180,
                           creationflags=NOWIN, env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        raise ValueError('Prism did not answer: %s' % str(e)[:200])
    line = next((x for x in p.stdout.splitlines() if x.startswith('RESULT ')), None)
    if not line:
        err = next((x for x in (p.stdout + p.stderr).splitlines() if x.startswith('ERROR')), None)
        raise ValueError((err or 'Prism could not save the review (exit %s).' % p.returncode)[:300])
    r = json.loads(line[7:])
    with LOCK:
        a = next((x for x in (PRISM_LIB['tree'] or {}).get('assets') or [] if x.get('path') == r['asset_path']), None)
        pr = next((x for x in (a or {}).get('products') or [] if x.get('name') == r['product']), None)
        for h in (pr or {}).get('history') or []:
            if h.get('version') == version:
                h.update({k: r[k] for k in ('review', 'review_note', 'review_by', 'review_date')})
        if pr and pr.get('latest') == version:
            pr['review'] = r['review']
        PRISM_LIB['rev'] += 1
    return r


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


# ---- Moving an asset to another folder (app/moves.py): Prism, Unity and the app's records together, all or nothing.
MOVE_LOCK = threading.Lock()


def prism_assets_dir(config_path):
    """<project>/03_Production/Assets for a pipeline.json, or None when the project uses another layout (then the app
    does not move its folders: it would not know where they are)."""
    try:
        with open(config_path, encoding='utf-8') as f:
            tpl = ((json.load(f).get('folder_structure') or {}).get('assets') or {}).get('value') or ''
    except (OSError, ValueError):
        return None
    if tpl.replace('\\', '/') not in ('', '@project_path@/03_Production/Assets/@asset_path@'):
        return None
    d = os.path.join(os.path.dirname(os.path.dirname(config_path)), '03_Production', 'Assets')
    return d if os.path.isdir(d) else None


def prism_folder(d):
    """A new (empty) folder in the Prism project's assets, to drag objects onto. Prism shows it as an asset folder."""
    path = moves.norm(d.get('path'))
    if not moves.PATH_RE.fullmatch(path):
        raise ValueError('Folder names can have letters, digits and _ only (five levels at most).')
    proj = PRISM_LIB['project'] or settings_get().get('prism_project')
    base = prism_assets_dir(proj) if proj and os.path.isfile(proj) else None
    if not base:
        raise ValueError('The Prism project is not reachable.')
    full = os.path.join(base, *path.split('/'))
    segs = path.split('/')
    for i in range(1, len(segs) + 1):              # never inside an asset
        if moves.is_asset_dir(os.path.join(base, *segs[:i])):
            raise ValueError('%s is an asset, not a folder.' % '/'.join(segs[:i]))
    if os.path.isdir(full):
        raise ValueError('That folder exists already.')
    os.makedirs(full)
    with LOCK:
        tree = PRISM_LIB['tree'] or {}
        tree.setdefault('folders', []).append(path)
        PRISM_LIB['rev'] += 1
    return {'ok': True, 'path': path}


def asset_move(d):
    old, folder = moves.norm(d.get('asset_path')), moves.norm(d.get('folder'))
    mine = [j for j in JOBS if moves.norm(prism_defaults(j)['asset_path']) == old]
    for j in mine:
        partial_guard(j)
        if j['status'] in ('queued', 'tripo', 'pipeline') or j['id'] in CHAT_BUSY or j['id'] in UNITY_BUSY or j['id'] in EXPORT_BUSY:
            raise ValueError('%s is busy right now; move it when it is done.' % j['name'])
    proj = PRISM_LIB['project'] or settings_get().get('prism_project')
    base = prism_assets_dir(proj) if proj and os.path.isfile(proj) else None
    if proj and not base and any(a.get('path') == old for a in ((PRISM_LIB['tree'] or {}).get('assets') or [])):
        raise ValueError('The Prism project is not reachable or uses another folder layout; nothing was moved.')
    unity = settings_get().get('unity_project') or ''
    if not MOVE_LOCK.acquire(blocking=False):
        raise ValueError('Another move is running.')
    try:
        p = moves.plan(base, unity, old, folder)
        if not (p['prism'] or p['unity'] or p['records'] or mine):
            raise ValueError('There is nothing at %s to move.' % old)
        r = moves.run(p, os.path.dirname(proj) if proj else None)
        for j in mine:                              # the app's own records follow
            pr = dict(j.get('prism') or {})
            if pr:
                pr['asset_path'] = p['new']
                pr['history'] = [dict(h, asset_path=p['new']) if moves.norm(h.get('asset_path')) == old else h
                                 for h in pr.get('history') or []]
            update(j, prism_asset=p['new'], **({'prism': pr} if pr else {}))
            log(j, 'Moved from %s to %s (%s)' % (old, p['new'], ', '.join(r['done'] + ['app']) ))
        r['objects'] = [j['name'] for j in mine]
        with LOCK:                                  # the left panel shows it at the new place at once
            tree = PRISM_LIB['tree'] or {}
            for a in tree.get('assets') or []:
                if a.get('path') == old:
                    a['path'] = p['new']
            parent = p['new'].rsplit('/', 1)[0] if '/' in p['new'] else ''
            if parent and parent not in (tree.get('folders') or []):
                tree.setdefault('folders', []).append(parent)
            PRISM_LIB['rev'] += 1
        UNITY_CACHE.update(t=0, data=None)
        if old in archived():                       # an archived asset stays archived at its new place
            try:
                archive_set({'asset_paths': [old], 'on': False})
                archive_set({'asset_paths': [p['new']], 'on': True})
            except ValueError as e:
                r.setdefault('warnings', []).append(str(e))
        if base:
            prism_library(force=True)
        return r
    finally:
        MOVE_LOCK.release()


# ---- Archive and delete (app/archive.py, app/deletes.py, app/trash.py)
# Archive: hidden in the app's library and omitted in Prism (Prism's own omit list); Restore brings it back.
# Delete: the Prism asset, the Unity copy and its import records move into the project's _deleted folder (Prism has
# no delete of its own; this way nothing of the team's work is erased), the object's working folder goes to the
# Recycle Bin, the object leaves the app here and, through the shared drive, on the other computers too.
ARCH_CACHE = {'t': 0, 'path': None, 'list': []}


def prism_pipeline_dir():
    proj = PRISM_LIB['project'] or settings_get().get('prism_project')
    return os.path.dirname(proj) if proj and os.path.isfile(proj) else None


def archived(force=False):
    pd = prism_pipeline_dir()
    if not pd:
        return [moves.norm(x) for x in settings_get().get('archived') or []]
    f = archive.omits_file(pd)
    if force or ARCH_CACHE['path'] != f or time.time() - ARCH_CACHE['t'] > 10:   # Prism may change it too
        ARCH_CACHE.update(t=time.time(), path=f, list=archive.load(f))
    return list(ARCH_CACHE['list'])


def archive_set(d):
    paths = d.get('asset_paths')
    if not isinstance(paths, list) or not paths or len(paths) > 200:
        raise ValueError('Give the asset paths to archive.')
    paths = [moves.norm(x) for x in paths]
    for x in paths:
        if not moves.PATH_RE.fullmatch(x):
            raise ValueError('That is not an asset path: %s' % x[:80])
    on, pd = bool(d.get('on')), prism_pipeline_dir()
    if pd:
        f = archive.omits_file(pd)
        try:
            lst = archive.change(f, paths, on)
        except OSError as e:
            raise ValueError("Prism's omit list could not be written: %s" % str(e)[:200])
        ARCH_CACHE.update(t=time.time(), path=f, list=lst)
    else:
        cur = [moves.norm(x) for x in settings_get().get('archived') or []]
        settings_set(archived=sorted(set(cur) | set(paths)) if on else [x for x in cur if x not in set(paths)])
    for j in list(JOBS):
        if moves.norm(prism_defaults(j)['asset_path']) in paths:
            log(j, ('Archived: hidden in the app%s' % (' and omitted in Prism' if pd else '')) if on else 'Taken out of the archive')
    return {'archived': archived(), 'prism': bool(pd)}


def trash_root():
    pd = prism_pipeline_dir()
    return os.path.join(pd, 'MenaProp', '_deleted') if pd else os.path.join(config()['runs'], '_deleted')


def share_tombs(sroot):
    """Objects deleted on any computer (ids), from <shared folder>/deleted.json."""
    try:
        with open(os.path.join(sroot, 'deleted.json'), encoding='utf-8') as f:
            d = json.load(f)
        return set(x for x in d.get('ids') or [] if isinstance(x, str))
    except (OSError, ValueError, AttributeError):
        return set()


def share_tomb_add(ids):
    sroot = SHARE['dir'] if SHARE['on'] else ''
    if not sroot or not ids:
        return
    ids = sorted(share_tombs(sroot) | set(ids))
    tmp = os.path.join(sroot, 'deleted.json.%s.tmp' % uuid.uuid4().hex[:6])
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'ids': ids}, f, indent=1)
    os.replace(tmp, os.path.join(sroot, 'deleted.json'))


def asset_delete(d):
    """POST /api/asset/delete {asset_path, dry}: what a delete touches (dry) or the delete itself."""
    path = moves.norm(d.get('asset_path'))
    if not moves.PATH_RE.fullmatch(path):
        raise ValueError('That is not an asset path.')
    mine = [j for j in JOBS if moves.norm(prism_defaults(j)['asset_path']) == path]
    for j in mine:
        if j['status'] in ('queued', 'tripo', 'pipeline') or j['id'] in CHAT_BUSY or j['id'] in UNITY_BUSY or j['id'] in EXPORT_BUSY:
            raise ValueError('%s is busy right now; delete it when it is done (or cancel it first).' % j['name'])
    proj = PRISM_LIB['project'] or settings_get().get('prism_project')
    base = prism_assets_dir(proj) if proj and os.path.isfile(proj) else None
    if proj and not base and any(a.get('path') == path for a in ((PRISM_LIB['tree'] or {}).get('assets') or [])):
        raise ValueError('The Prism project is not reachable or uses another folder layout; nothing was deleted.')
    unity = settings_get().get('unity_project') or ''
    runs = os.path.abspath(config()['runs'])
    local = [j['out_dir'] for j in mine if j.get('out_dir') and os.path.isdir(j['out_dir'])]
    p = deletes.plan(base, unity, path, trash_root(), [share_dir(j) for j in mine])
    if not (p['prism'] or p['unity'] or p['records'] or mine):
        raise ValueError('There is nothing at %s to delete.' % path)
    out = {'asset_path': path, 'name': path.rsplit('/', 1)[-1], 'prism': bool(p['prism']), 'unity': bool(p['unity']),
           'records': len(p['records']), 'objects': [j['name'] for j in mine], 'local': len(local), 'shared': len(p['shared']),
           'trash': p['trash']}
    if d.get('dry'):
        return out
    if not MOVE_LOCK.acquire(blocking=False):
        raise ValueError('Another move or delete is running.')
    try:
        r = deletes.run(p, {'by': shared.me(), 't': now_ms(), 'objects': [{'id': j['id'], 'name': j['name'], 'out_dir': j.get('out_dir')} for j in mine]})
        with LOCK:
            for j in mine:
                if j in JOBS:
                    JOBS.remove(j)
        save_jobs()
        done, warn = r['done'] + (['app'] if mine else []), []
        try:
            share_tomb_add([j['id'] for j in mine if SHARE['on']])
        except OSError as e:
            warn.append('The other computers were not told (shared drive: %s); they can use "Remove from list".' % str(e)[:120])
        for f in local:                             # the working files: to the Recycle Bin (only our own runs folder)
            try:
                if os.path.commonpath([os.path.abspath(f), runs]) != runs:
                    raise OSError('it is outside the app\'s runs folder')
                trash.recycle(f)
                if 'Recycle Bin' not in done:
                    done.append('Recycle Bin')
            except (OSError, ValueError) as e:
                warn.append('The working folder %s is still there (%s); delete it by hand if you want.' % (f, str(e)[:160]))
        if path in archived():
            try:
                archive_set({'asset_paths': [path], 'on': False})
            except ValueError:
                pass
        with LOCK:                                  # the left panel drops it at once
            tree = PRISM_LIB['tree'] or {}
            tree['assets'] = [a for a in tree.get('assets') or [] if a.get('path') != path]
            PRISM_LIB['rev'] += 1
        UNITY_CACHE.update(t=0, data=None)
        if base:
            prism_library(force=True)
        out.update(done=done, warnings=warn, trash=r['trash'])
        return out
    finally:
        MOVE_LOCK.release()


def prism_defaults(j):
    pr = j.get('prism') or {}
    return {'project': pr.get('project') or settings_get().get('prism_project'),
            'asset_path': pr.get('asset_path') or j.get('prism_asset') or 'Props/%s' % j['name'],
            'product': pr.get('product') or '%s_model' % j['name']}


# ------------------------------------------------------------------ Unity import (app/unity_agent.py)
# After a publish Unity still has to import the product. Claude Code (headless) calls the Prism Unity package's
# prism_import through the unity-mcp server; the open Unity editor does the import. Runs beside the job queue.
UNITY_BUSY = set()
UNITY_PROCS = {}


def prism_latest(asset_path, product):
    tree = PRISM_LIB['tree'] or {}
    a = next((x for x in tree.get('assets') or [] if x.get('path') == asset_path), None)
    pr = next((x for x in (a or {}).get('products') or [] if x.get('name') == product), None)
    return (pr or {}).get('latest')


def unity_start(j):
    if j['id'] in UNITY_BUSY:
        raise ValueError('The Unity import is already running.')
    if not unity_status()['ok']:
        raise ValueError('Set the Unity project first (Prism tab).')
    d = prism_defaults(j)
    if not re.fullmatch(PRISM_ASSET_RE, d['asset_path'] or '') or not re.fullmatch(PRISM_PRODUCT_RE, d['product'] or ''):
        raise ValueError('The Prism asset path or product name is not valid.')
    if not (prism_latest(d['asset_path'], d['product']) or (j.get('prism') or {}).get('version')):
        raise ValueError('This product has no version in Prism yet; send it to Prism first.')
    if not tripo_agent.find_claude():
        raise ValueError('Claude Code was not found.')
    UNITY_BUSY.add(j['id'])
    update(j)
    threading.Thread(target=unity_run, args=(j, d['asset_path'], d['product']), daemon=True).start()


def unity_run(j, asset_path, product):
    log(j, 'Unity: importing %s · %s (latest version)' % (asset_path, product))
    try:
        r = unity_agent.run(asset_path, product, os.path.join(APP_DIR, 'unity_agent'),
                            on_proc=lambda p: UNITY_PROCS.__setitem__(j['id'], p))
        if r.get('ok'):
            text = 'Imported into Unity: %s %s' % (product, r.get('version') or 'latest')
            if r.get('prefab'):
                text += ' (prefab %s)' % r['prefab']
        else:
            text = 'Unity import failed: %s' % (r.get('error') or 'no reason was given')
    except Exception as e:  # noqa: BLE001  every failure ends up as a note in the chat
        text = 'Unity import failed: %s' % e
    finally:
        UNITY_PROCS.pop(j['id'], None)
        UNITY_BUSY.discard(j['id'])
        UNITY_CACHE['data'] = None             # the Prism tab reads Unity's import records again
    log(j, text[:300])
    chat_note(j, text[:400])


def unity_files(j):
    """The finished object's low-poly FBX and its three Unity maps; raises when the job has not finished."""
    sub = os.path.join(j['out_dir'], 'substance')
    maps = {k: os.path.join(sub, '%s_%s.png' % (j['name'], k)) for k in ('AlbedoTransparency', 'MetallicSmoothness', 'Normal')}
    low = os.path.join(j['out_dir'], '%s_low.fbx' % j['name'])
    for f in [low] + list(maps.values()):
        if not os.path.isfile(f):
            raise RuntimeError('A file is missing: %s (the job must finish first)' % os.path.basename(f))
    return low, maps


def unity_fbx(j, low, maps, fbx, lods=False):
    """The Unity-ready FBX of the low-poly (Blender, hidden): material named after the object, maps bound by name."""
    cfg = config()
    if not cfg.get('blender'):
        raise RuntimeError('Blender not found.')
    os.makedirs(os.path.dirname(fbx), exist_ok=True)
    p = subprocess.run([cfg['blender'], '--background', '--factory-startup', '--python',
                        os.path.join(ROOT, 'tripo', 'make_unity_fbx.py'), '--', low, fbx, j['name'],
                        maps['AlbedoTransparency'], maps['MetallicSmoothness'], maps['Normal']]
                       + (['--lods'] if lods else [])                 # LOD0-2 + convex collider in the same FBX
                       + [x for p in parts.load(parts.pdir(j['out_dir']))      # separate parts with their own material
                          for x in ('--part', '%s=%s' % (p['name'], os.path.join(parts.pdir(j['out_dir']), p['file'])))],
                       capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN)
    if p.returncode != 0 or not os.path.isfile(fbx):
        raise RuntimeError('Could not make the Unity FBX: %s' % (p.stdout + p.stderr).strip()[-300:])
    return fbx


# ---- Export: the same files Prism would get, into a folder the user picks (for people without a Prism project).
# <folder>/<name>/: <name>.fbx, the three Unity maps and the preview picture. Free; runs beside the queue because it
# only reads the finished object. An existing export of the same object is replaced file by file.
EXPORT_BUSY = set()


def run_export(j, folder, lods=False):
    try:
        low, maps = unity_files(j)
        dst = os.path.join(folder, j['name'])
        os.makedirs(dst, exist_ok=True)
        unity_fbx(j, low, maps, os.path.join(dst, '%s.fbx' % j['name']), lods)
        for m in maps.values():
            shutil.copyfile(m, os.path.join(dst, os.path.basename(m)))
        preview = os.path.join(j['out_dir'], '%s_preview_persp.png' % j['name'])
        if os.path.isfile(preview):
            shutil.copyfile(preview, os.path.join(dst, '%s_preview.png' % j['name']))
        rigged = os.path.join(j['out_dir'], (j.get('rig') or {}).get('fbx') or '-')
        if os.path.isfile(rigged):                      # the rigged version goes along (bones + clips)
            shutil.copyfile(rigged, os.path.join(dst, os.path.basename(rigged)))
        update(j, export={'folder': dst.replace('\\', '/'), 't': now_ms(), 'lods': bool(lods)})
        settings_set(export_folder=folder.replace('\\', '/'))
        log(j, 'Exported to %s' % dst)
        chat_add(j, 'export', 'Exported: %s' % dst, folder=dst.replace('\\', '/'))
    except Exception as e:  # noqa: BLE001  whatever went wrong is shown in the object's chat
        log(j, 'Export failed: %s' % e)
        chat_note(j, 'Export failed: %s' % str(e)[:300])
    finally:
        EXPORT_BUSY.discard(j['id'])


def export_start(j, d):
    folder = os.path.normpath(str(d.get('folder') or '').strip().strip('"'))
    if not str(d.get('folder') or '').strip() or not os.path.isabs(folder):
        raise ValueError('Pick the folder to export into.')
    if not os.path.isdir(folder):
        raise ValueError('That folder does not exist: %s' % folder)
    if j['status'] in ('queued', 'tripo', 'pipeline'):
        raise ValueError('The object is still running; export it when it finishes.')
    if j['id'] in EXPORT_BUSY:
        raise ValueError('This object is already being exported.')
    try:
        unity_files(j)
    except RuntimeError as e:
        raise ValueError(str(e))
    EXPORT_BUSY.add(j['id'])
    threading.Thread(target=run_export, args=(j, folder, bool(d.get('lods'))), daemon=True).start()


# ---- Low-poly candidates and finals (the idea is nc's, branch naci_development: look at several models at different
# face counts and pick one before more work is spent; mark the approved one as final). Where a candidate comes from:
#   blender  made from the object's own HD with the pipeline's geometry code (tripo/candidates.py): free
#   file     a .glb / .fbx the user has (made on the Tripo website, or anywhere else): free
#   p1, p2   Tripo Smart Mesh from the concept image: one paid Tripo job per candidate
#   retopo   Tripo's own low-poly of this object's HD model: one paid Tripo job per candidate
# Picking a "blender" candidate sets the face limit and the pipeline makes that low again. Picking any other makes
# that model file the low: the pipeline fits it onto the HD and bakes the HD's colour and relief onto it.
CAND_BUSY = set()
CAND_DEFAULT = [1000, 2000, 3000, 5000]
CAND_PAID = {'p1': 'Smart Mesh P1', 'p2': 'Smart Mesh P2 (quads)', 'retopo': "Tripo's low-poly of the HD model"}
CAND_FILE_MAX = 300 * 1024 * 1024


def candidates_hd(j):
    """The object's HD model file on this computer, or raise."""
    if j.get('mode') == 'files' and j.get('high_file') and os.path.isfile(j['high_file']):
        return j['high_file']
    src = os.path.join(j['out_dir'], 'source')
    hs = sorted(f for f in os.listdir(src) if f.startswith('%s_high_src' % j['name'])) if os.path.isdir(src) else []
    if not hs:
        raise ValueError('This object has no HD model yet; candidates can be made when its first run has finished.')
    return os.path.join(src, hs[0])


def low_pick(j):
    """The model file of the picked candidate when it is not one the pipeline makes itself, else None."""
    rel = j.get('low_pick')
    p = os.path.join(j['out_dir'], rel) if rel else None
    return p if p and os.path.isfile(p) else None


def cand_next(j):
    """(first free candidate number, next batch number); numbers of a paid batch that did not finish stay taken."""
    old = j.get('candidates') or []
    pend = j.get('cand_pending') or {}
    ns = [c['n'] for c in old] + [pend['first'] + len(pend['faces']) - 1 if pend else 0]
    return 1 + max(ns or [0]), 1 + max([c.get('batch', 1) for c in old] + [pend.get('batch', 0)] or [0])


def candidates_start(j, d):
    partial_guard(j)
    source = d.get('source') or 'blender'
    if source not in ('blender', 'file', 'zbrush') and source not in CAND_PAID:
        raise ValueError('Unknown kind of candidate.')
    if j['status'] in ('queued', 'tripo', 'pipeline', 'waiting'):
        raise ValueError('The object is still running; make candidates when it finishes.')
    if j['id'] in CAND_BUSY:
        raise ValueError('Candidates are already being made for this object.')
    hd = candidates_hd(j)

    def blender():
        cfg = config()
        if not cfg.get('blender') or not os.path.isfile(cfg['blender']):
            raise ValueError('Blender not found.')
        return cfg['blender']
    if source == 'file':
        files = d.get('files')
        if not isinstance(files, list) or not 1 <= len(files) <= 6:
            raise ValueError('Give one to six model files.')
        files = [str(f).strip('" ') for f in files]
        for f in files:
            if os.path.splitext(f)[1].lower() not in ('.glb', '.fbx') or not os.path.isfile(f):
                raise ValueError('Model file not found or not .glb/.fbx: %s' % f)
            if os.path.getsize(f) > CAND_FILE_MAX:
                raise ValueError('That file is over 300 MB; a low-poly model is expected: %s' % os.path.basename(f))
        exe = blender()
        CAND_BUSY.add(j['id'])
        threading.Thread(target=run_file_candidates, args=(j, files, exe), daemon=True).start()
        return
    faces = d.get('faces') or CAND_DEFAULT
    if not isinstance(faces, list) or not 1 <= len(faces) <= 6:
        raise ValueError('Give one to six face counts.')
    faces = [int(f) for f in faces]
    if any(not 500 <= f <= FACE_MAX for f in faces):
        raise ValueError('Each face count must be between 500 and %d.' % FACE_MAX)
    if source == 'blender':
        exe = blender()
        CAND_BUSY.add(j['id'])
        threading.Thread(target=run_candidates, args=(j, hd, faces, exe), daemon=True).start()
        return
    if source == 'zbrush':
        exe = blender()
        zb = config().get('zbrush')
        if not zb or not os.path.isfile(zb):
            raise ValueError('ZBrush 2024 or newer was not found on this computer (install it, then "Check again" in the setup).')
        if run_prop.zbrush_open():
            raise ValueError(run_prop.ZBRUSH_OPEN)
        CAND_BUSY.add(j['id'])
        threading.Thread(target=run_zbrush_candidates, args=(j, hd, faces, exe), daemon=True).start()
        return
    # ---- paid: Tripo makes them
    if d.get('paid') is not True:
        raise ValueError('Tripo candidates spend credits (one Tripo job each): approve them first.')
    if not tripo_agent.find_claude():
        raise ValueError('Claude Code not found; it runs the Tripo steps.')
    ids = j.get('tripo') or {}
    image, model = None, None
    if source == 'retopo':
        if ids.get('high_model_id'):                 # the untextured HD: Tripo's retopology takes only that
            kind, model = 'remesh', ids['high_model_id']
        elif ids.get('hd_model_id'):
            kind, model = 'smart', ids['hd_model_id']
        else:
            raise ValueError('The HD model of this object is not on Tripo, so Tripo cannot make a low-poly from it.')
    else:
        kind = source
        image = os.path.join(j['out_dir'], j['image']) if j.get('image') else ''
        if not image or not os.path.isfile(image):
            raise ValueError('This object has no concept image; Smart Mesh candidates are made from the image.')
    exe = blender()
    top = CAND_MAX.get(kind, FACE_MAX)
    if any(f > top for f in faces):
        raise ValueError('Tripo makes these with at most %d faces each.' % top)
    pend = j.get('cand_pending') or {}
    if pend and (pend.get('kind'), pend.get('faces'), pend.get('model')) == (kind, faces, model):
        first, batch = pend['first'], pend['batch']  # the same request again: same keys, started tasks are not paid twice
    else:
        first, batch = cand_next(j)
        update(j, cand_pending={'kind': kind, 'faces': faces, 'first': first, 'batch': batch, 'model': model})
    CAND_BUSY.add(j['id'])
    threading.Thread(target=run_tripo_candidates, args=(j, source, kind, faces, first, batch, image, model, exe),
                     daemon=True).start()


def run_candidates(j, hd, faces, blender):
    try:
        old = j.get('candidates') or []
        first, batch = cand_next(j)
        out = os.path.join(j['out_dir'], 'candidates')
        log(j, 'Low-poly candidates: %s faces (Blender, free)' % ', '.join(str(f) for f in faces))
        p = subprocess.run([blender, '--background', '--factory-startup', '--python', os.path.join(ROOT, 'tripo', 'candidates.py'),
                            '--', hd, out, ','.join(str(f) for f in faces), str(first)],
                           capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN, timeout=1800)
        made = []
        for line in (p.stdout or '').splitlines():
            m = re.match(r'CAND (\d+) (\d+) (\d+)$', line.strip())
            if m and os.path.isfile(os.path.join(out, 'c%s.jpg' % m.group(1))):
                made.append({'n': int(m.group(1)), 'faces': int(m.group(2)), 'tris': int(m.group(3)),
                             'pic': 'candidates/c%s.jpg' % m.group(1), 'batch': batch, 'source': 'blender'})
        if not made:
            raise RuntimeError((p.stdout + p.stderr).strip()[-300:] or 'Blender made no candidate')
        update(j, candidates=old + made)
        chat_add(j, 'candidates', '%d low-poly candidate%s' % (len(made), '' if len(made) == 1 else 's'), batch=batch)
    except Exception as e:  # noqa: BLE001  shown in the object's chat
        log(j, 'Candidates failed: %s' % e)
        chat_note(j, 'The candidates could not be made: %s' % str(e)[:300])
    finally:
        CAND_BUSY.discard(j['id'])


def cand_picture(blender, out, n, path):
    """Draw one existing model as candidate n (candidates/c<n>.jpg); returns its triangle count."""
    p = subprocess.run([blender, '--background', '--factory-startup', '--python', os.path.join(ROOT, 'tripo', 'candidates.py'),
                        '--', 'FILES', out, str(n), path],
                       capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN, timeout=900)
    m = re.search(r'^CAND %d 0 (\d+)\s*$' % n, p.stdout or '', re.M)
    if not m or not os.path.isfile(os.path.join(out, 'c%d.jpg' % n)):
        bad = re.search(r'^CANDFAIL %d (.+)$' % n, p.stdout or '', re.M)
        raise RuntimeError(bad.group(1).strip() if bad else 'Blender could not open the model')
    return int(m.group(1))


def cand_entry(n, tris, batch, source, ext, faces=None, **more):
    return dict({'n': n, 'faces': faces or tris, 'tris': tris, 'pic': 'candidates/c%d.jpg' % n, 'batch': batch,
                 'source': source, 'file': 'candidates/c%d%s' % (n, ext)}, **more)


def run_file_candidates(j, files, blender):
    """Model files the user has (downloaded from the Tripo website, or made anywhere) become candidates. Free."""
    try:
        first, batch = cand_next(j)
        out = os.path.join(j['out_dir'], 'candidates')
        os.makedirs(out, exist_ok=True)
        log(j, 'Candidates from %d model file%s (free)' % (len(files), '' if len(files) == 1 else 's'))
        made, failed = [], []
        for i, src in enumerate(files):
            n, ext = first + i, os.path.splitext(src)[1].lower()
            dst = os.path.join(out, 'c%d%s' % (n, ext))
            try:
                shutil.copyfile(src, dst)
                made.append(cand_entry(n, cand_picture(blender, out, n, dst), batch, 'file', ext, origin=os.path.basename(src)[:80]))
            except (OSError, RuntimeError, subprocess.SubprocessError) as e:
                failed.append('%s: %s' % (os.path.basename(src), str(e)[:120]))
        if made:
            update(j, candidates=(j.get('candidates') or []) + made)
            chat_add(j, 'candidates', '%d candidate%s from your files' % (len(made), '' if len(made) == 1 else 's'),
                     batch=batch, source='file')
        if failed:
            chat_note(j, 'Could not use: %s' % '; '.join(failed)[:400])
    except Exception as e:  # noqa: BLE001  shown in the object's chat
        log(j, 'Candidates failed: %s' % e)
        chat_note(j, 'The candidates could not be made: %s' % str(e)[:300])
    finally:
        CAND_BUSY.discard(j['id'])


def zb_dynamesh(faces):
    """DynaMesh resolution before ZRemesher: the fused shape must have clearly more faces than the largest target
    (256 gave 83k faces on a 1 m test prop)."""
    return 256 if max(faces) <= 20000 else 512


def run_zbrush_candidates(j, hd, faces, blender):
    """Quad low-poly candidates from the object's HD: ZBrush DynaMesh + ZRemesher, out of sight (zbrush/zb_remesh.py
    through run_hidden.py --zbrush). Free. The HD goes to ZBrush as one OBJ (zbrush/hd_to_obj.py, made once)."""
    try:
        first, batch = cand_next(j)
        out = os.path.join(j['out_dir'], 'candidates')
        work = os.path.join(out, 'zbrush')
        os.makedirs(work, exist_ok=True)
        fwd = lambda p: os.path.abspath(p).replace('\\', '/')       # noqa: E731  ZBrush file names with / only
        log(j, 'ZBrush candidates: %s faces (ZRemesher, quads, free)' % ', '.join(str(f) for f in faces))
        src = os.path.join(work, 'hd.obj')
        if not os.path.isfile(src) or os.path.getmtime(src) < os.path.getmtime(hd):
            p = subprocess.run([blender, '--background', '--factory-startup', '--python', os.path.join(ROOT, 'zbrush', 'hd_to_obj.py'),
                                '--', hd, src], capture_output=True, text=True, encoding='utf-8', errors='replace',
                               creationflags=NOWIN, timeout=1800)
            if not os.path.isfile(src) or not re.search(r'^OBJ \d+', p.stdout or '', re.M):
                raise RuntimeError('the HD model could not be prepared for ZBrush: %s' % (p.stdout + p.stderr).strip()[-200:])
        outs = [os.path.join(out, 'c%d.obj' % (first + i)) for i in range(len(faces))]
        for o in outs:
            if os.path.isfile(o):
                os.remove(o)
        done = os.path.join(work, 'done.json')
        if os.path.isfile(done):
            os.remove(done)
        job = os.path.join(work, 'job.json')
        with open(job, 'w', encoding='utf-8') as f:
            json.dump({'in': fwd(src), 'dynamesh': zb_dynamesh(faces), 'done': fwd(done),
                       'targets': [{'faces': n, 'out': fwd(o)} for n, o in zip(faces, outs)]}, f, indent=1)
        run_prop.zbrush_job(os.path.join(ROOT, 'zbrush', 'zb_remesh.py'), job, 6 + 3 * len(faces))
        try:
            with open(done, encoding='utf-8') as f:
                res = json.load(f)
        except (OSError, ValueError):
            res = {'ok': False, 'error': 'ZBrush wrote no result'}
        made = []
        for i, m in enumerate(res.get('made') or []):
            n, path = first + i, outs[i]
            if not os.path.isfile(path):
                continue
            made.append(cand_entry(n, cand_picture(blender, out, n, path), batch, 'zbrush', '.obj', faces=int(m.get('got') or m['faces']),
                                   origin='ZBrush · %s quads (%s asked)' % ('{:,}'.format(int(m.get('got') or 0)), '{:,}'.format(int(m['faces'])))))
        if made:
            update(j, candidates=(j.get('candidates') or []) + made)
            chat_add(j, 'candidates', '%d quad candidate%s made by ZBrush' % (len(made), '' if len(made) == 1 else 's'),
                     batch=batch, source='zbrush')
        if not res.get('ok'):
            err = str(res.get('error') or 'ZBrush stopped').strip().splitlines()[-1][:300]
            log(j, 'ZBrush candidates failed: %s' % err)
            chat_note(j, 'ZBrush could not make %s: %s%s' % ('all the candidates' if made else 'the candidates', err,
                                                              ' (a screenshot of it is in candidates/zbrush)' if res.get('screenshot') else ''))
    except Exception as e:  # noqa: BLE001  shown in the object's chat
        log(j, 'ZBrush candidates failed: %s' % e)
        chat_note(j, 'The ZBrush candidates could not be made: %s' % str(e)[:300])
    finally:
        CAND_BUSY.discard(j['id'])


def fetch_model(url, out_dir, stem):
    """Download one model from a signed Tripo link (curl: Tripo's file host refuses urllib). The link is never logged."""
    u = urllib.parse.urlparse(url)
    if u.scheme != 'https' or not (u.hostname or '').endswith(TRIPO_HOSTS):
        raise RuntimeError('the model link is not a Tripo address')
    ext = os.path.splitext(u.path)[1].lower()
    if ext not in ('.glb', '.fbx'):
        raise RuntimeError('the model is not a .glb or .fbx file')
    curl = shutil.which('curl') or shutil.which('curl.exe')
    if not curl:
        raise RuntimeError('curl not found')
    os.makedirs(out_dir, exist_ok=True)
    dst = os.path.join(out_dir, stem + ext)
    p = subprocess.run([curl, '-s', '-S', '--fail', '-L', '--proto', '=https', '--proto-redir', '=https',
                        '--max-filesize', '800000000', '--retry', '2', '-o', dst, '-w', '%{http_code}', url],
                       capture_output=True, text=True, creationflags=NOWIN, timeout=1800)
    if p.returncode != 0 or not os.path.isfile(dst) or not os.path.getsize(dst):
        raise RuntimeError('the download failed (HTTP %s)' % (p.stdout.strip() or '?'))
    return dst


def run_tripo_candidates(j, source, kind, faces, first, batch, image, model, blender):
    """One paid Tripo job per candidate (tripo_agent.candidates), then a picture of each model that came back."""
    what = CAND_PAID[source]
    try:
        out = os.path.join(j['out_dir'], 'candidates')
        items = [(first + i, f) for i, f in enumerate(faces)]
        log(j, 'Tripo candidates (%s): %s faces, one paid job each' % (what, ', '.join(str(f) for f in faces)))
        last = {'label': None}

        def step(label, tool, tool_input):
            key = str(tool_input.get('idempotency_key') or '')
            if tool == tripo_agent.CAND_TOOL[kind] and key:
                cost_add(j, 'tripo_candidate', key=key.split('-cand-', 1)[-1])
            if label != last['label']:
                last['label'] = label
                log(j, label)

        res = tripo_agent.candidates(kind, items, 'mp-%s-%s' % (j['name'], j['id']), batch, os.path.join(APP_DIR, 'agent'),
                                     step, on_proc=lambda p: PROCS.__setitem__('cand-' + j['id'], p), image=image,
                                     source_model=model)
        want, made, failed = dict(items), [], []
        for c in res.get('candidates') or []:
            n = c.get('n')
            if n not in want or any(m['n'] == n for m in made):
                continue
            if not c.get('url'):
                failed.append('#%d: %s' % (n, str(c.get('error') or 'no model came back')[:120]))
                continue
            try:
                path = fetch_model(c['url'], out, 'c%d' % n)
                made.append(cand_entry(n, cand_picture(blender, out, n, path), batch, source, os.path.splitext(path)[1],
                                       faces=want[n], model=str(c.get('model_id') or '')[:40]))
            except (OSError, RuntimeError, subprocess.SubprocessError) as e:
                failed.append('#%d: %s' % (n, str(e)[:120]))
        update(j, cand_pending=None)       # every task of this batch has ended on Tripo, one way or the other
        if made:
            update(j, candidates=(j.get('candidates') or []) + made)
            chat_add(j, 'candidates', '%d candidate%s made by Tripo' % (len(made), '' if len(made) == 1 else 's'),
                     batch=batch, source=source)
        if failed or not made:
            chat_note(j, 'Tripo candidates that did not work: %s' % ('; '.join(failed) or res.get('error') or 'none came back')[:400])
    except Exception as e:  # noqa: BLE001  shown in the object's chat
        log(j, 'Tripo candidates failed: %s' % e)
        chat_note(j, 'The Tripo candidates stopped: %s. Tasks that had started keep running on Tripo; asking for the '
                     'same candidates again (same kind, same face counts) picks them up without paying twice.' % str(e)[:240])
    finally:
        PROCS.pop('cand-' + j['id'], None)
        CAND_BUSY.discard(j['id'])


def candidate_pick(j, n):
    """Use candidate n. One the pipeline makes itself (source blender): its face count becomes the object's limit.
    Any other: its model file becomes the low. Then the free part of the pipeline runs again."""
    partial_guard(j)
    c = next((x for x in j.get('candidates') or [] if x['n'] == n), None)
    if not c:
        raise ValueError('No such candidate.')
    if j['id'] in CAND_BUSY:
        raise ValueError('Candidates are still being made.')
    if c.get('file'):
        if not os.path.isfile(os.path.join(j['out_dir'], c['file'])):
            raise ValueError('The model file of this candidate is not on this computer.')
        update(j, settings=dict(j['settings'], faceLimit=max(500, min(FACE_MAX, int(c.get('faces') or c['tris'])))),
               picked=n, low_pick=c['file'])
    else:
        update(j, settings=dict(j['settings'], faceLimit=c['faces']), picked=n, low_pick=None)
    started = schedule(j, 'pipeline', from_chat=False)
    chat_note(j, 'Candidate #%d picked (%s): the %s, bakes and material are %s. No credits.' % (
        n, '%d tris, its own mesh' % c['tris'] if c.get('file') else '%d faces' % c['faces'],
        'colour bake' if c.get('file') else 'low-poly',
        'being made again' if started else 'made again when this job finishes'))


def model_gate(j):
    """The stop before the texture (settings.approveModel). Makes the HD model without texture if it does not exist
    yet (one paid job), shows its picture and waits: True = the run stops here until the user approves the texture."""
    ids = j.get('tripo') or {}
    if not (j.get('settings') or {}).get('approveModel') or ids.get('hd_model_id') or j.get('model_ok'):
        return False
    url = run_tripo(j, geometry_only=True)
    update(j, step='Drawing the model')
    src = os.path.join(j['out_dir'], 'source')
    pic = None
    try:
        path = fetch_model(url, src, '%s_geo_src' % j['name'])
        blender = config().get('blender') or ''
        dst = os.path.join(j['out_dir'], 'model_check.jpg')
        p = subprocess.run([blender, '--background', '--factory-startup', '--python', os.path.join(ROOT, 'tripo', 'candidates.py'),
                            '--', 'CLAY', dst, path],
                           capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN, timeout=1800)
        if os.path.isfile(dst) and 'CLAY ' in (p.stdout or ''):
            pic = 'model_check.jpg'
    except (OSError, RuntimeError, subprocess.SubprocessError) as e:
        log(j, 'The model picture could not be made: %s' % str(e)[:200])
    if j.get('status') == 'canceled':
        return True
    for m in j.get('chat', []):                      # an older question about this model is replaced by the new one
        if m.get('role') == 'confirm' and m.get('state') == 'pending' and (m.get('action') or {}).get('type') == 'texture':
            m['state'] = 'declined'
    update(j, status='waiting', step='Waiting for approval')
    chat_add(j, 'confirm', 'The model of %s is ready%s. Texture it from the concept image, or choose another image? '
             '(one paid Tripo job, then the free part runs)' % (
        j['name'], '' if pic else ' (its picture could not be made; open it on Tripo to look)'),
        action={'type': 'texture', 'params': {}}, state='pending', pic=pic)
    return True


def final_set(j, on):
    """Mark the object as final (approved). Its Unity files are copied to <runs>/_final/<name>/; nothing is deleted
    when the mark is taken off again."""
    if not on:
        update(j, final=None)
        return
    if j['status'] in ('queued', 'tripo', 'pipeline'):
        raise ValueError('The object is still running; mark it final when it finishes.')
    try:
        low, maps = unity_files(j)
    except RuntimeError as e:
        raise ValueError(str(e))
    dst = os.path.join(config()['runs'], '_final', j['name'])
    os.makedirs(dst, exist_ok=True)
    extra = [os.path.join(j['out_dir'], '%s_preview_persp.png' % j['name'])]
    for f in [low] + list(maps.values()) + [x for x in extra if os.path.isfile(x)]:
        shutil.copyfile(f, os.path.join(dst, os.path.basename(f)))
    update(j, final={'t': now_ms(), 'folder': dst.replace(os.sep, '/')})
    chat_note(j, 'Marked final. Its files are in %s' % dst)


def run_prism(j, req):
    """Unity FBX (maps embedded) in Blender, then a new product version in the Prism project."""
    try:
        low, maps = unity_files(j)
    except RuntimeError as e:
        raise RuntimeError(str(e).replace('A file is missing:', 'A file is missing for Prism:'))
    if req.get('rigged'):
        # the rigged model (Rig…): its FBX already carries the armature, the skin, the clips and the material bound to the
        # three maps by name; it is sent as it is (LODs are for the plain model only)
        rig = j.get('rig') or {}
        fbx = os.path.join(j['out_dir'], *str(rig.get('fbx') or '').split('/')) if rig.get('fbx') else ''
        if not fbx or not os.path.isfile(fbx):
            raise RuntimeError('This object has no rigged FBX: rig it first (Rig… in the object menu).')
        log(j, 'Prism: the rigged FBX (%d bones, %d clips)' % (len(rig.get('bones') or []), len(rig.get('clips') or [])))
    else:
        update(j, status='pipeline', step='Prism: preparing the Unity FBX')
        log(j, 'Prism: preparing the Unity FBX (textures embedded)')
        fbx = unity_fbx(j, low, maps, os.path.join(j['out_dir'], 'prism', '%s_unity.fbx' % j['name']), req.get('lods'))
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
            if want in EDIT_KINDS:               # manual fix loop: the user's Blender / Painter edit
                try:
                    run_edit(j, want)
                finally:
                    PROCS.pop(j['id'], None)
                    follow = j.pop('followup', None)
                    if follow and j.get('status') != 'canceled':
                        schedule(j, follow)
                continue
            if is_char(j):                       # a character: the model and its check; the rig, clips ... follow
                try:
                    if want not in (None, 'char'):
                        raise RuntimeError('This step does not exist for a character.')
                    if char_get(j).get('source') == 'prism':
                        char_import(j)
                        continue
                    ck = char_model(j)
                    update(j, status='done', step='Character: rig' if ck['ok'] else 'Character: check failed', error='', finished=now_ms())
                    if ck['ok']:
                        chat_add(j, 'result', 'Model checked: it passes the pose rules. Claude now places the joints (free).', finished=j['finished'])
                        try:
                            char_rig_start(j)
                        except ValueError as e:
                            chat_note(j, 'The rig did not start: %s' % e)
                    else:
                        chat_note(j, 'The model does not pass the pose rules: %s. A new model is the fix (paid); "Rig anyway" '
                                     'in the Character tab tries it as it is.' % '; '.join(
                                         c['text'] for c in ck['checks'] if c['must'] and not c['ok']))
                except Exception as e:  # noqa: BLE001
                    if j.get('status') != 'canceled':
                        update(j, status='failed', step='Error', error=str(e)[:600], finished=now_ms())
                        log(j, 'ERROR: %s' % e)
                        chat_note(j, 'The run failed: %s' % str(e)[:300])
                finally:
                    PROCS.pop(j['id'], None)
                    j.pop('followup', None)
                continue
            try:
                hy = j.get('provider') == 'hunyuan'
                if want == 'paid':
                    paid = j.pop('paid_request')
                    if paid.get('action') == 'regenerate' and j.get('low_pick'):
                        update(j, low_pick=None, picked=None)     # the picked low belonged to the model being replaced
                    if paid.get('action') == 'regenerate' and paid.get('image') and paid['image'] != j.get('image'):
                        revision_image(j, paid['image'])      # a revision from a picture shared in the chat
                    run_pipeline(j, run_hunyuan(j, fresh=True) if hy else run_tripo(j, paid=paid))
                elif want == 'material':
                    run_pipeline(j, material_only=True)
                elif j['mode'] == 'tripo' and want != 'pipeline':
                    if not hy and model_gate(j):
                        continue                     # stopped before the texture: the user's approval starts it again
                    run_pipeline(j, run_hunyuan(j) if hy else run_tripo(j))
                else:
                    run_pipeline(j)
                update(j, status='done', step='Done', error='', finished=now_ms())
                log(j, 'Done')
                edit_after_run(j, want)          # automatic results replace hand edits
                version_snapshot(j, j.pop('change_label', None) or VLABEL.get(want, 'Change'),
                                 j.pop('change_by', None) or ('claude' if from_chat and want else 'you' if want else 'app'), want or 'first')
                # the chat-centred UI shows every finished run as a result card in the object's conversation
                chat_add(j, 'result', {'material': 'Material updated.',
                                       'pipeline': 'Re-run finished.',
                                       'paid': 'New model finished.'}.get(want, 'Ready.') if (from_chat or want)
                         else 'Ready.', finished=j['finished'])
            except MaterialWait:                 # paused for the OK on the material: not a failure
                continue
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


# ---- Conversations (tabs) of one object (2026-12-06). Every object has "Main" (its first conversation: chat_session,
# chat_rev, messages without "th") and may have more in job['threads'] = [{id, title, session, rev, t}], each with its
# own Claude memory. Messages carry "th" (the conversation id; none = Main). What shows where: the user's messages and
# Claude's replies only in their conversation; pending confirmation cards and the app's own messages (results, notes
# of a run, candidates, ...) in every one. Every conversation is also written to <run>/chat/<id>.md, so the other
# conversations of the object, the other objects' chats and the main chat can read it.
THREAD_TURN = {}           # job id -> the conversation a running chat turn belongs to (its notes and cards go there)
THREAD_MAX = 12


def threads_of(j):
    return [{'id': 'main', 'title': 'Main', 'session': j.get('chat_session'), 'rev': j.get('chat_rev'),
             'ctx': j.get('chat_ctx')}] + list(j.get('threads') or [])


def thread_get(j, th):
    t = next((x for x in threads_of(j) if x['id'] == (th or 'main')), None)
    if not t:
        raise ValueError('That conversation is gone.')
    return t


def thread_set(j, th, **kw):
    """session / rev / ctx of a conversation (Main keeps the old fields chat_session / chat_rev / chat_ctx)."""
    if (th or 'main') == 'main':
        update(j, **{{'session': 'chat_session', 'rev': 'chat_rev', 'ctx': 'chat_ctx'}[k]: v for k, v in kw.items()})
        return
    ts = [dict(x, **kw) if x['id'] == th else x for x in j.get('threads') or []]
    update(j, threads=ts)


def msg_thread(m):
    return m.get('th') or 'main'


def msg_in_thread(m, th):
    """Does message m show in conversation th? (the rule above)"""
    if m.get('role') == 'confirm':
        return True
    if m.get('role') in ('user', 'assistant'):
        return msg_thread(m) == (th or 'main')
    return not m.get('th') or m['th'] == (th or 'main')


def thread_messages(j, th):
    return [m for m in j.get('chat') or [] if msg_in_thread(m, th)]


def transcript_write(j, th):
    """<run>/chat/<id>.md: the conversation as text, for other conversations, other objects and the main chat."""
    try:
        t = thread_get(j, th)
    except ValueError:
        return
    lines = ['# %s · conversation "%s"' % (j['name'], t['title']), '']
    for m in thread_messages(j, th):
        if m.get('role') in ('user', 'assistant') or (m.get('role') == 'note' and m.get('th')):
            who = {'user': 'User' + (' (via the main chat)' if m.get('via') == 'master' else ''), 'assistant': 'Claude'}.get(m['role'], 'App')
            lines += ['**%s** (%s):' % (who, time.strftime('%Y-%m-%d %H:%M', time.localtime((m.get('t') or 0) / 1000))),
                      str(m.get('text') or ''), '']
    try:
        d = os.path.join(j['out_dir'], 'chat')
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, '%s.md' % t['id']), 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))
    except OSError:
        pass


CHAT_IMAGE_RE = r'data:image/(png|jpeg|webp);base64,(.+)'


def chat_image_save(j, data):
    """A picture sent with a chat message (pasted, dropped or attached) -> chat/images/<time>.<ext> in the object's
    folder; returns that path (relative)."""
    m = re.fullmatch(CHAT_IMAGE_RE, str(data or ''), re.S)
    if not m:
        raise ValueError('The picture must be PNG, JPG or WebP.')
    raw = base64.b64decode(m.group(2))
    if len(raw) > 20 * 1024 * 1024:
        raise ValueError('The picture is over the 20 MB limit.')
    d = os.path.join(j['out_dir'], 'chat', 'images')
    os.makedirs(d, exist_ok=True)
    base = time.strftime('%Y%m%d-%H%M%S')
    name, n = '%s.%s' % (base, m.group(1).replace('jpeg', 'jpg')), 1
    while os.path.exists(os.path.join(d, name)):
        n += 1
        name = '%s_%d.%s' % (base, n, m.group(1).replace('jpeg', 'jpg'))
    with open(os.path.join(d, name), 'wb') as f:
        f.write(raw)
    return 'chat/images/' + name


def object_image(j, rel):
    """A picture inside the object's folder (one shared in the chat, the concept, ...): its normalised relative path."""
    rel = str(rel or '').replace('\\', '/').strip('/')
    p = os.path.realpath(os.path.join(j['out_dir'], rel))
    if not rel or not p.startswith(os.path.realpath(j['out_dir']) + os.sep) or not os.path.isfile(p) \
            or os.path.splitext(p)[1].lower() not in ('.png', '.jpg', '.jpeg', '.webp'):
        raise ValueError('That picture is not in this object\'s folder: %s' % rel)
    return os.path.relpath(p, os.path.realpath(j['out_dir'])).replace('\\', '/')


def small_picture(j, rel, px):
    """A picture inside the object's folder as a JPEG at most px wide; a cut-out render on mid grey (shows light and dark)."""
    from PIL import Image
    with Image.open(os.path.join(j['out_dir'], object_image(j, rel))) as im:
        im = im.convert('RGBA')
        im.thumbnail((max(64, min(px, 2048)),) * 2)
        bg = Image.new('RGB', im.size, (128, 128, 128))
        bg.paste(im, mask=im.getchannel('A'))
        b = io.BytesIO()
        bg.save(b, 'JPEG', quality=85)
        return b.getvalue()


def revision_image(j, rel):
    """A revision: the picture shared in the chat becomes the object's concept image for the new model. The earlier
    concept stays in the folder (listed in image_history); four views made from it are moved aside so new ones are made."""
    rel = object_image(j, rel)
    vd = os.path.join(j['out_dir'], 'multiview')
    if os.path.isdir(vd) and os.listdir(vd):
        os.replace(vd, os.path.join(j['out_dir'], 'multiview_before_%s' % time.strftime('%Y%m%d-%H%M%S')))
    update(j, image=rel, image_history=(j.get('image_history') or []) + [j.get('image')], views_told=False)
    change_note(j, 'New model from a picture in the chat', 'you')
    log(j, 'Revision: the new model is made from %s (the earlier concept stays in the folder)' % rel)


def chat_add(j, role, text, **extra):
    if 'th' not in extra and j['id'] in THREAD_TURN and role not in ('result',):
        extra['th'] = THREAD_TURN[j['id']]           # said during a chat turn: it belongs to that conversation
    if extra.get('th') == 'main':
        extra.pop('th')
    m = dict({'id': uuid.uuid4().hex[:8], 'role': role, 'text': text, 't': now_ms()}, **extra)
    with LOCK:
        j.setdefault('chat', []).append(m)
        j['chat'] = j['chat'][-400:]
    update(j)
    if role in ('user', 'assistant') or (role == 'note' and m.get('th')):
        transcript_write(j, msg_thread(m))
    return m


def threads_act(j, d):
    """POST /api/jobs/<id>/threads {action: add | rename | delete, id, title}."""
    a, title = d.get('action'), re.sub(r'\s+', ' ', str(d.get('title') or '')).strip()[:40]
    ts = list(j.get('threads') or [])
    if a == 'add':
        if len(ts) + 1 >= THREAD_MAX:
            raise ValueError('An object can have %d conversations at most; delete one first.' % THREAD_MAX)
        t = {'id': 't' + uuid.uuid4().hex[:6], 'title': title or 'Conversation %d' % (len(ts) + 2), 'session': None,
             'rev': None, 't': now_ms()}
        if not title:
            t['auto_title'] = True                # the local model may name it after its first answer (local_title)
        update(j, threads=ts + [t])
        return {'ok': True, 'id': t['id'], 'threads': [{'id': x['id'], 'title': x['title']} for x in threads_of(j)]}
    th = str(d.get('id') or '')
    if th == 'main' and a == 'delete':
        raise ValueError('Main stays; clear it with /clear instead.')
    thread_get(j, th)
    if a == 'rename':
        if not title:
            raise ValueError('Give it a name.')
        if th == 'main':
            raise ValueError('Main keeps its name.')
        update(j, threads=[dict(x, title=title, auto_title=False) if x['id'] == th else x for x in ts])
    elif a == 'delete':
        if j['id'] in CHAT_BUSY and THREAD_TURN.get(j['id']) == th:
            raise ValueError('Claude is replying in it; stop it first.')
        with LOCK:
            j['chat'] = [m for m in j.get('chat') or [] if m.get('th') != th]
        update(j, threads=[x for x in ts if x['id'] != th])
        try:
            os.remove(os.path.join(j['out_dir'], 'chat', th + '.md'))
        except OSError:
            pass
    else:
        raise ValueError('unknown action')
    return {'ok': True, 'threads': [{'id': x['id'], 'title': x['title']} for x in threads_of(j)]}


def thread_clear(j, th):
    """/clear in one conversation: its messages go, its Claude starts fresh."""
    with LOCK:
        if (th or 'main') == 'main':
            j['chat'] = [m for m in j.get('chat') or [] if m.get('th') or m.get('role') not in ('user', 'assistant', 'note')]
        else:
            j['chat'] = [m for m in j.get('chat') or [] if m.get('th') != th]
    thread_set(j, th, session=None, rev=None, ctx=None)
    if (th or 'main') == 'main':
        update(j, chat_usage=None)
    transcript_write(j, th)


def chats_overview(j, th):
    """What one conversation's Claude is told about the other conversations of its object and about the other objects."""
    def last(msgs, n):
        return [{'from': 'Claude' if m['role'] == 'assistant' else 'user', 'text': str(m.get('text') or '')[:240]}
                for m in [x for x in msgs if x.get('role') in ('user', 'assistant')][-n:]]
    with LOCK:
        others = [x for x in JOBS if x['id'] != j['id']][:40]
    for o in [j] + others:                       # conversations from before the files existed get theirs now
        for t in threads_of(o):
            if not os.path.isfile(os.path.join(o['out_dir'], 'chat', t['id'] + '.md')) and any(
                    m.get('role') in ('user', 'assistant') for m in thread_messages(o, t['id'])):
                transcript_write(o, t['id'])
    here = [{'conversation': t['title'], 'file': 'chat/%s.md' % t['id'], 'last': last(thread_messages(j, t['id']), 3)}
            for t in threads_of(j) if t['id'] != (th or 'main')]
    objs = []
    for o in others:
        convs = [{'conversation': t['title'], 'file': os.path.join(o['out_dir'], 'chat', t['id'] + '.md'),
                  'last': last(thread_messages(o, t['id']), 2)} for t in threads_of(o)]
        objs.append({'name': o['name'], 'status': o.get('status'), 'folder': o['out_dir'],
                     'material_engine': (o.get('settings') or {}).get('material'),
                     'parts': [p['name'] for p in parts.load(parts.pdir(o['out_dir']))] or None,
                     'conversations': [c for c in convs if c['last']] or None})
    return here, objs


def chat_note(j, text):
    return chat_add(j, 'note', text)


def schedule(j, kind, from_chat=True):
    """Queue a free/paid run of this job; if it is running now, run it right after (one follow-up, the bigger wins)."""
    if is_char(j) and kind != 'prism':
        raise ValueError('This is a character: its steps are in the Character tab (no low, no bake, no material).')
    if kind == 'prism' and char_get(j).get('source') == 'prism':
        imp = j.get('imported') or {}
        raise ValueError('This character is already in Prism (%s %s) and nothing was changed here.' % (imp.get('rig_product'), imp.get('rig_version') or ''))
    rank = {'prism': 0, 'edit_prep': 0, 'material': 1, 'edit_paint': 1, 'pipeline': 2, 'edit_mesh': 2, 'edit_zbrush': 2, 'edit_nomad': 2, 'edit_nomad_keep': 2, 'paid': 3}
    if kind != 'prism':
        partial_guard(j)
    first_run = False
    if j['status'] == 'waiting' and j.get('material_wait'):    # another material chosen instead of Claude's plan
        for m in j.get('chat') or []:
            if m.get('role') == 'confirm' and m.get('state') == 'pending' and (m.get('action') or {}).get('type') == 'material':
                m['state'] = 'declined'
        j.update(status='done', material_wait=False)
        # paused right after Tripo, before the download: the first run goes on from there (download, then the low,
        # the bake and the chosen material); a re-run would find no model ("No downloaded model")
        first_run = kind in ('material', 'pipeline') and not have_hd(j)
    if j['status'] == 'waiting':
        raise ValueError('This object has not started yet; approve its start first.')
    if j['status'] in ('queued', 'tripo', 'pipeline'):
        if rank[kind] >= rank.get(j.get('followup') or '', 0):
            j['followup'] = kind
        save_jobs()
        return False
    if first_run:
        update(j, status='queued', step='Queued', error='', resume=None, from_chat=from_chat)
        log(j, 'Material chosen while waiting: the run goes on from the download (no credits)')
        WAKE.set()
        return True
    if kind != 'prism':
        version_baseline(j)
    update(j, status='queued', step='Queued', error='', resume=kind, from_chat=from_chat)
    WAKE.set()
    return True


def apply_actions(j, actions):
    for a in actions:
        kind, params = a.get('type'), a.get('params')
        if not isinstance(params, dict):
            params = {}
        try:
            if kind == 'set_material':
                if params.get('reset'):
                    new = {}
                else:
                    new = dict(j.get('material') or {})
                    new.update({k: v for k, v in params.items() if k != 'reset'})
                material_values(new)                       # validates (SystemExit on a bad key / value)
                to_designer = (j.get('settings') or {}).get('material') in ('painter', 'auto')
                meshmaps = os.path.isfile(os.path.join(j['out_dir'], 'substance', '%s_AO.png' % j['name']))
                update(j, material=new, settings=dict(j['settings'], material='designer'))
                started = schedule(j, 'pipeline' if to_designer and not meshmaps else 'material')
                if to_designer:
                    chat_note(j, 'The material now comes from the Designer sliders instead of the Painter material.')
                chat_note(j, ('Material: %s' % a['summary'] if a.get('summary') else
                              'Material %s: %s' % ('resetting' if not new else 'changing',
                                                   ', '.join('%s=%s' % (k, json.dumps(v)) for k, v in params.items())))
                          + ('' if started else ' (will run when the job finishes)'))
            elif kind == 'rerun':
                s = dict(j['settings'])
                if 'faceLimit' in params:
                    s['faceLimit'] = max(500, min(FACE_MAX, int(params['faceLimit'])))
                if 'sizeLog2' in params and int(params['sizeLog2']) in (10, 11, 12):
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
            elif kind == 'new_object':                    # a variation from a picture: a new object of its own (paid)
                img = object_image(j, params.get('image'))
                name = str(params.get('name') or '').strip()
                if not re.fullmatch(r'[A-Za-z0-9_]{1,60}', name):
                    raise ValueError('the new object needs a name of letters, digits and _ (60 at most)')
                if any(x['name'].lower() == name.lower() for x in JOBS):
                    raise ValueError('there is already an object called %s' % name)
                p = {'image': img, 'name': name, 'multiview': bool(params.get('multiview'))}
                text = a.get('summary') or 'New object %s from the picture (Tripo)' % name
                chat_add(j, 'confirm', text, action={'type': kind, 'params': p}, state='pending', image=img)
            elif kind == 'hf_image':                      # the concept image again from an edited prompt (paid on Higgsfield)
                if not (j.get('higgsfield') or {}).get('id'):
                    chat_note(j, 'This object was not made from a Higgsfield image: share a picture in the chat instead.')
                    continue
                prompt = str(params.get('prompt') or '').strip()
                if not prompt or len(prompt) > 4000:
                    raise ValueError('the prompt is empty or longer than 4000 characters')
                price = None
                try:
                    price = hf_source_act(j, {'action': 'price'}).get('price')
                except Exception:  # noqa: BLE001  not connected / offline: the card shows no price, the OK still asks
                    pass
                for m2 in j.get('chat', []):              # an older card of this kind is replaced
                    if m2.get('role') == 'confirm' and m2.get('state') == 'pending' and (m2.get('action') or {}).get('type') == 'hf_image':
                        m2['state'] = 'declined'
                chat_add(j, 'confirm', a.get('summary') or 'Make a new image on Higgsfield from the edited prompt',
                         action={'type': 'hf_image', 'params': {'prompt': prompt, 'price': price}}, state='pending')
            elif kind in chat.PAID and is_char(j):
                chat_note(j, 'A new model for a character is a new character object (New, Character): this one keeps its rig and clips.')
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
                extra = {}
                if kind == 'regenerate' and params.get('image'):     # a revision from a picture shared in the chat
                    p['image'] = extra['image'] = object_image(j, params['image'])
                text = a.get('summary') or ('Make a new HD model' + (' from the picture you shared' if p.get('image') else '')
                                            if kind == 'regenerate' else 'Make a new texture')
                chat_add(j, 'confirm', text, action={'type': kind, 'params': p}, state='pending', **extra)
            elif kind in ('add_part', 'remove_part', 'use_mesh'):
                parts_act(j, dict(params, action=kind), 'claude', label=a.get('summary'))
        except (SystemExit, ValueError, TypeError) as e:
            chat_note(j, 'Could not apply (%s): %s' % (kind, e))


ACTIONS = ('set_material', 'rerun', 'publish_prism', 'new_object', 'hf_image') + tuple(chat.PAID) + ('add_part', 'remove_part', 'use_mesh')


def action_now(j, d):
    """POST /api/jobs/<id>/action {type, params, summary}: one action of the object's chat without Claude. What is paid or
    goes out makes a card as always (POST confirm answers it). ValueError when it could not be applied."""
    if d.get('type') not in ACTIONS:
        raise ValueError('The type is one of: %s.' % ', '.join(ACTIONS))
    partial_guard(j)
    seen = {m.get('id') for m in j.get('chat') or []}
    apply_actions(j, [{'type': d['type'], 'params': d.get('params'), 'summary': d.get('summary')}])
    new = [m for m in j.get('chat') or [] if m.get('id') not in seen]
    bad = next((m['text'] for m in new if str(m.get('text')).startswith('Could not apply')), None)
    if bad:
        raise ValueError(bad)
    return {'ok': True, 'cards': [m['id'] for m in new if m.get('role') == 'confirm'], 'notes': [m.get('text') for m in new]}


def object_line(j):
    s = j.get('settings') or {}
    return {'id': j['id'], 'name': j['name'], 'status': j['status'], 'step': j.get('step') or '', 'error': str(j.get('error') or '')[:200],
            'faces': s.get('faceLimit'), 'created': j.get('created'), 'finished': j.get('finished'), 'final': bool(j.get('final')),
            'prism': (j.get('prism') or {}).get('version'), 'on_another_computer': j.get('home') if away(j) else None,
            'asks': sum(1 for m in j.get('chat') or [] if m.get('role') == 'confirm' and m.get('state') == 'pending')}


def part_to_glb(j, rel, kind, name):
    """A part file given as FBX / OBJ (inside the object's folder) -> work/_part_<name>.glb, its path in the folder."""
    out = j['out_dir']
    src = os.path.realpath(os.path.join(out, rel))
    if not src.startswith(os.path.realpath(out) + os.sep) or not os.path.isfile(src):
        raise ValueError('The part file must be a file inside this object\'s folder.')
    if not re.fullmatch(r'[A-Za-z0-9_]{1,40}', name):
        raise ValueError('A part name has letters, digits and _ only (up to 40), e.g. "glass".')
    dst = os.path.join(out, 'work', '_part_%s.glb' % name)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.isfile(dst):
        os.remove(dst)
    r = subprocess.run([config().get('blender') or 'blender', '--background', '--factory-startup', '--python',
                        os.path.join(ROOT, 'tripo', 'part_to_glb.py'), '--', src, dst, kind],
                       capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN, timeout=600)
    if not os.path.isfile(dst):
        err = next((l[11:] for l in (r.stdout + r.stderr).splitlines() if l.startswith('PART ERROR')), '')
        raise ValueError('The part could not be made into a GLB: %s' % (err or (r.stdout + r.stderr).strip()[-200:]))
    log(j, 'Part %s made into a GLB from %s' % (name, os.path.basename(src)))
    return os.path.relpath(dst, out)


def parts_act(j, d, by, label=None):
    """A change of the model itself: add / remove a separate part (instant), or use a changed low-poly (use_mesh: the
    edit loop, bake and material again). Each finished one becomes a version. by: claude (chat action) / you."""
    a, out = d.get('action'), j['out_dir']
    label = str(d.get('label') or label or '').strip()
    partial_guard(j)
    if j['status'] in ('queued', 'tripo', 'pipeline', 'waiting'):
        raise ValueError('It is running or waiting; change the model when it is done.')
    if not os.path.isfile(os.path.join(out, '%s_low.fbx' % j['name'])):
        raise ValueError('This object has no finished result to change yet.')
    if a == 'use_mesh':
        src = os.path.realpath(os.path.join(out, str(d.get('file') or '')))
        if not src.startswith(os.path.realpath(out) + os.sep) or not src.lower().endswith('.fbx') or not os.path.isfile(src):
            raise ValueError('The changed low-poly must be an .fbx file inside the object\'s folder.')
        p = edit_paths(j)
        os.makedirs(p['dir'], exist_ok=True)
        shutil.copyfile(src, p['fbx'])                    # edit/<name>_low_edit.fbx: what the edit loop reads
        j['edit_from_fbx'] = True
        change_note(j, label or 'The low-poly changed', by)
        schedule(j, 'edit_mesh', from_chat=by == 'claude')
        chat_note(j, 'Using the changed low-poly: colour bake, Painter bake, material and maps again (free, a few minutes).')
        return {'ok': True, 'queued': True}
    version_baseline(j)                                  # how it was before, when there is no history yet
    if a == 'add_part' and d.get('upload'):              # "Add part…" in the History tab: a file from this computer
        m = re.match(r'data:[^;,]*;base64,(.+)', str(d['upload']), re.S)
        ext = os.path.splitext(str(d.get('filename') or ''))[1].lower()
        if not m or ext not in ('.glb', '.fbx', '.obj'):
            raise ValueError('Pick a .glb, .fbx or .obj file.')
        data = base64.b64decode(m.group(1))
        if len(data) > parts.MAX_BYTES:
            raise ValueError('The file is over 200 MB.')
        if not re.fullmatch(r'[A-Za-z0-9_]{1,40}', str(d.get('name') or '')):
            raise ValueError('A part name has letters, digits and _ only (up to 40), e.g. "glass".')
        rel = os.path.join('work', '_upload_%s%s' % (d['name'], ext))
        os.makedirs(os.path.join(out, 'work'), exist_ok=True)
        with open(os.path.join(out, rel), 'wb') as fh:
            fh.write(data)
        d = dict(d, file=rel)
    if a == 'add_part':
        f, name = str(d.get('file') or ''), str(d.get('name') or '')
        kind = d.get('kind') or ('glass' if re.search(r'glass|cam', name, re.I) else 'own')   # "glass", "cam": glass
        if f.lower().endswith(('.fbx', '.obj')):          # a part made as FBX / OBJ: the app makes the GLB
            f = part_to_glb(j, f, kind, name or 'part')
        e = parts.add(out, name, f, kind, label, by)
        what = label or 'Part added: %s' % e['name']
    elif a == 'remove_part':
        e = parts.remove(out, str(d.get('name') or ''))
        what = label or 'Part removed: %s' % e['name']
    else:
        raise ValueError('unknown action')
    update(j, finished=now_ms())                          # the 3D view loads the parts again
    log(j, what)
    version_snapshot(j, what, by, a)
    chat_note(j, what)
    return {'ok': True, 'parts': [x['name'] for x in parts.load(parts.pdir(out))]}


CHAT_PROCS = {}            # chat key (job id or 'master') -> the running Claude Code process
CHAT_STOPPED = set()


def chat_options(holder, key, on_tool, raw):
    """Claude Code options of one chat (its own model / effort / mode / billing), as chat._claude takes them."""
    key = None
    if holder.get('chat_billing') == 'api':
        key = anthropic_key()
        if not key:
            raise RuntimeError('this chat is set to API credits, but no API key is saved (settings menu, Claude and local model). '
                               'Save a key, or switch the chat back to Max.')
    return {'model': holder.get('chat_model') or 'sonnet', 'effort': holder.get('chat_effort'), 'api_key': key,
            'mode': holder.get('chat_mode'), 'raw': raw, 'on_tool': on_tool,
            'on_proc': lambda p: CHAT_PROCS.__setitem__(key, p), 'stopped': lambda: key in CHAT_STOPPED}


def ctx_check(before, meta, note):
    """After a turn: the conversation's size now (meta ctx; None after /compact). Says once, when it first goes over
    chat.CTX_WARN, that /compact (or /clear) would make every next message cheaper. Returns the size to keep."""
    now = meta.get('ctx')
    if now and now >= chat.CTX_WARN and not (before and before >= chat.CTX_WARN):
        note('This conversation is long now (about %dk tokens): every message re-reads all of it. Type /compact to '
             'shrink it to a summary (Claude keeps the gist), or /clear to start fresh.' % (now // 1000))
    return now


def usage_add(holder, meta):
    u = dict(holder.get('chat_usage') or {'ms': 0, 'turns': 0, 'messages': 0})
    u.pop('cost', None)              # no money figure: the chats run on the claude.ai subscription, not the API
    u.update(ms=u.get('ms', 0) + (meta.get('ms') or 0),
             turns=u.get('turns', 0) + (meta.get('turns') or 0), messages=u.get('messages', 0) + 1)
    if meta.get('tokens'):           # tokens of every turn so far: read from the cache, written to it, new input, output
        t = dict(u.get('tokens') or {})
        for k, v in meta['tokens'].items():
            t[k] = t.get(k, 0) + (v or 0)
        u['tokens'] = t
    return u


def tokens_text(t):
    k = lambda n: '%.1fM' % (n / 1e6) if n >= 1e6 else '%dk' % round(n / 1000) if n >= 1000 else str(n)   # noqa: E731
    return ('%s tokens in (%s read from the cache, %s written to it, %s new), %s out'
            % (k(t.get('read', 0) + t.get('written', 0) + t.get('fresh', 0)), k(t.get('read', 0)), k(t.get('written', 0)),
               k(t.get('fresh', 0)), k(t.get('out', 0))))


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
        elif chat.valid_model(arg.lower()):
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
    elif cmd == 'api':
        a = arg.lower()
        if a in ('on', 'off'):
            setv('chat_billing', 'api' if a == 'on' else None)
        if get('chat_billing') != 'api':
            note('This chat uses your **Max plan**. Type `/api on` to make only this chat spend API credits.')
        elif anthropic_key():
            note('This chat now spends **API credits**; the other chats stay on the Max plan. `/api off` goes back.')
        else:
            note('This chat is set to **API credits**, but no API key is saved: add one in the settings menu, Claude and local model.')
    elif cmd in ('cost', 'usage'):
        u = get('chat_usage') or {}
        ctx = get('chat_ctx')
        note('This chat: %d messages, %d steps, %.1f min of Claude time. It runs on %s.%s%s' % (
            u.get('messages', 0), u.get('turns', 0), u.get('ms', 0) / 60000.0,
            'API credits' if get('chat_billing') == 'api' else 'your Max plan (claude.ai subscription), not the API',
            ' Tokens so far: %s.' % tokens_text(u['tokens']) if u.get('tokens') else '',
            ' The conversation is about %dk tokens now: every message re-reads it.' % (ctx // 1000) if ctx else ''))
    elif cmd == 'help':
        note('App commands: /clear, /model, /effort, /plan, /usage, /api, /help. To stop a reply, press the red button. Other / commands (skills, /compact, '
             '/context, your own commands) go to Claude Code as they are; a list appears when you start typing with /.')
    else:
        return False
    return True


# ---- Rigging (2026-12-06): no generator. The object's own Claude plans the bones from pictures and runs the two
# Blender scripts in <package>/rigging (see rigging/SKILL.md); the result is rig/rig_report.json in the run folder.
RIG_MODEL = 'fable'                 # planning bones from pictures is spatial work: the strongest model does it


def rig_help():
    return os.path.join(ROOT, 'rigging', 'SKILL.md').replace(os.sep, '/')


RIG_BUSY = set()


def rig_clips(j, d):
    """POST /api/jobs/<id>/rigclips {action: list | retime | remove | copy | undo, ...}: change the rig's clips
    without Claude (app/riganim.py), then rebuild the rig from its spec in Blender (a few seconds, free)."""
    if not (j.get('rig') or {}).get('fbx'):
        raise ValueError('This object has no rig yet.')
    a = d.get('action') or 'list'
    if a == 'list':
        return {'clips': riganim.clips(riganim.load(j['out_dir'])), 'undo': os.path.isfile(
            os.path.join(j['out_dir'], 'rig', 'rig_spec.prev.json'))}
    if j['id'] in RIG_BUSY or j['id'] in CHAT_BUSY:
        raise ValueError('The rig is being changed already; wait a moment.')
    cfg = config()
    if not cfg.get('blender') or not os.path.isfile(cfg['blender']):
        raise ValueError('Blender not found on this computer.')
    if a == 'undo':
        riganim.undo(j['out_dir'])
    else:
        riganim.save(j['out_dir'], riganim.change(riganim.load(j['out_dir']), d))
    RIG_BUSY.add(j['id'])
    try:
        started = time.time() - 1
        p = subprocess.run([cfg['blender'], '--background', '--factory-startup', '--python',
                            os.path.join(ROOT, 'rigging', 'rig_build.py'), '--', riganim.spec_path(j['out_dir'])],
                           cwd=os.path.join(j['out_dir'], 'rig'), capture_output=True, text=True, encoding='utf-8',
                           errors='replace', timeout=300, creationflags=NOWIN)
        done = next((x for x in p.stdout.splitlines() if x.startswith('RIG DONE')), None)
        if not done:
            err = next((x for x in p.stdout.splitlines() if x.startswith('RIG ERROR')), '') or p.stderr.strip()[-200:]
            if a != 'undo':
                riganim.undo(j['out_dir'])                       # the spec goes back; the old files are still there
            raise ValueError('Blender could not build the rig: %s' % err)
        rig_register(j, started)
        log(j, 'Rig clips changed (%s): %s' % (a, done[9:]))
    finally:
        RIG_BUSY.discard(j['id'])
    return rig_clips(j, {'action': 'list'})


def rig_start(j, d):
    partial_guard(j)
    text = str(d.get('text') or '').strip()
    if len(text) > 1500:
        raise ValueError('The description is too long.')
    if j['status'] in ('queued', 'tripo', 'pipeline', 'waiting'):
        raise ValueError('The object is still running; rig it when it finishes.')
    if j['id'] in CHAT_BUSY:
        raise ValueError('Claude is still replying to the previous message.')
    try:
        unity_files(j)
    except RuntimeError as e:
        raise ValueError(str(e))
    if not os.path.isfile(rig_help()):
        raise ValueError('The rigging tools are missing from this installation.')
    if not tripo_agent.find_claude():
        raise ValueError('Claude Code not found; it does the rigging.')
    shown = 'Rig this object: %s' % text if text else 'Rig this object.'
    full = ('%s\n\n(From the app: this is a rigging request. Read %s and follow it step by step; work in the "rig" folder '
            'of the current folder. %sLook at every check picture before you answer.)' % (
                shown, rig_help(), '' if text else 'The user did not say what should move: decide it from the object and say what you chose. '))
    CHAT_BUSY.add(j['id'])
    chat_add(j, 'user', shown)
    threading.Thread(target=chat_turn, args=(j, shown, full, RIG_MODEL), daemon=True).start()


def rig_register(j, since):
    """A chat turn wrote a new rig/rig_report.json: remember the rig and show it in the conversation."""
    p = os.path.join(j['out_dir'], 'rig', 'rig_report.json')
    try:
        if os.path.getmtime(p) < since:
            return
        with open(p, encoding='utf-8') as f:
            r = json.load(f)
    except (OSError, ValueError):
        return
    fbx = os.path.basename(str(r.get('fbx') or ''))
    if not fbx or not os.path.isfile(os.path.join(j['out_dir'], 'rig', fbx)):
        return
    pics = [os.path.basename(str(v)) for k, v in sorted((r.get('pictures') or {}).items())
            if os.path.isfile(os.path.join(j['out_dir'], 'rig', os.path.basename(str(v))))][:12]
    glb = os.path.basename(str(r.get('glb') or ''))          # the same rig for the 3D view (rig_build.py, 2026-12-07)
    rig = {'t': now_ms(), 'fbx': 'rig/' + fbx,
           'glb': 'rig/' + glb if glb and os.path.isfile(os.path.join(j['out_dir'], 'rig', glb)) else None,
           'bones': [str(b.get('name'))[:40] for b in r.get('bones') or [] if isinstance(b, dict)][:40],
           'clips': [str(c.get('name'))[:60] for c in r.get('clips') or [] if isinstance(c, dict)][:20],
           'warnings': [str(w)[:200] for w in r.get('warnings') or []][:10], 'pictures': pics}
    update(j, rig=rig)
    chat_add(j, 'rig', 'Rig: %d bones%s' % (len(rig['bones']), ', %d clips' % len(rig['clips']) if rig['clips'] else ''), rig=rig)


# ---- Characters (2026-12-09): a four-legged animal through the app with the quadruped-walk skill (app/character.py).
# job['kind'] == 'character'; job['character'] = {step, animal, video: local|higgsfield|none, unity: bool, check, rig,
# clips, videos, unity_result, busy}. Steps: model -> check -> rig (the object's Claude, rigging/CHARACTER.md) -> card ->
# clips -> card -> reference videos -> card -> Unity. Every card is a 'confirm' chat message of type char_clips /
# char_videos / char_unity; the model itself is the usual 'start' card (paid, Tripo Smart Mesh P2).
CHAR_BUSY = set()
CHAR_VIDEO = ('local', 'higgsfield', 'none')
CHAR_RIG_MODEL, CHAR_RIG_EFFORT = 'opus', 'low'   # the character's joints (the user's choice, 2026-12-09); props keep RIG_MODEL
COMFY = 'http://127.0.0.1:8189'


def is_char(j):
    return j.get('kind') == 'character'


def char_get(j):
    return dict(j.get('character') or {})


def char_set(j, **kw):
    c = char_get(j)
    c.update(kw)
    update(j, character=c)
    return c


def char_scratch(j):
    d = os.path.join(j['out_dir'], 'char', 'tmp')
    os.makedirs(d, exist_ok=True)
    return d


def char_card(j, kind, text, **params):
    """The next step's card; an older card of the same kind is replaced."""
    for m in j.get('chat') or []:
        if m.get('role') == 'confirm' and m.get('state') == 'pending' and str((m.get('action') or {}).get('type')).startswith('char_'):
            m['state'] = 'declined'
    chat_add(j, 'confirm', text, action={'type': kind, 'params': params}, state='pending')


def char_model(j):
    """Worker: the model (Tripo P2 after its card, or the user's file), then the check. Runs as the object's run."""
    blender = config()['blender']
    md = character.cdir(j['out_dir'], 'model')
    if j['mode'] == 'tripo':
        url = run_tripo(j)
        update(j, status='pipeline', step='Downloading the model')
        model = fetch_model(url, md, j['name'])
    else:
        src = j['high_file']
        model = os.path.join(md, j['name'] + os.path.splitext(src)[1].lower())
        if os.path.normcase(os.path.abspath(src)) != os.path.normcase(model):
            shutil.copyfile(src, model)
    char_set(j, step='check', model=os.path.relpath(model, j['out_dir']).replace('\\', '/'))
    update(j, status='pipeline', step='Character: checking the model (Blender)')
    log(j, 'Character: checking the model against the pose rules (inspect_mesh.py)')
    ck = character.check(blender, ROOT, model, j['out_dir'], on_proc=lambda p: PROCS.__setitem__(j['id'], p))
    character.preview_glb(blender, j['out_dir'], j['name'], char_scratch(j))
    pics = {os.path.basename(p): os.path.join(j['out_dir'], p) for p in ck['pictures']}
    update(j, summary={'steps': {'results': {'preview_persp': pics.get('view_q.jpg'), 'preview_front': pics.get('view_side.jpg'),
                                             'glb': os.path.join(j['out_dir'], j['name'] + '_preview.glb')}}})
    failed = [c['name'] for c in ck['checks'] if c['must'] and not c['ok']]
    char_set(j, check=ck, step='rig' if ck['ok'] else 'check')
    log(j, 'Character check: %s' % ('passed' if ck['ok'] else 'failed (%s)' % ', '.join(failed)))
    return ck


def char_import(j):
    """Worker: a finished character from Prism (import_character). The rig .blend is read back (rig_verify, helper bones
    only warn), the clips are copied into char/clips, one GLB with the fur and every clip is made for the 3D view.
    Nothing is rigged, groomed or animated again; the Prism versions stay as they are."""
    imp = j.get('imported') or {}
    blender = config()['blender']
    update(j, status='pipeline', step='Character: bringing in the rig and the clips from Prism')
    md = character.cdir(j['out_dir'], 'model')
    rig_dir = os.path.dirname(imp['rig_fbx'])
    for f in os.listdir(rig_dir):                  # the FBX and its textures, so the object's folder holds the model
        if os.path.splitext(f)[1].lower() in ('.fbx', '.png', '.jpg', '.jpeg', '.tga'):
            shutil.copyfile(os.path.join(rig_dir, f), os.path.join(md, f))
    rp = character.rig_paths(j['out_dir'], j['name'])
    shutil.copyfile(imp['rig_blend'], rp['rig'])
    char_set(j, step='rig', model=os.path.relpath(os.path.join(md, os.path.basename(imp['rig_fbx'])), j['out_dir']).replace('\\', '/'))
    v = character.rig_verify(blender, j['out_dir'], j['name'], char_scratch(j), helpers_ok=True)
    char_set(j, rig=v)
    if not v['ok']:
        raise RuntimeError('The rig from Prism does not pass: %s' % ' '.join(v.get('problems') or []))
    log(j, 'Character rig from Prism: %d bones, every vertex weighted%s' % (v['bones'], ('; ' + ' '.join(v['warnings'])) if v.get('warnings') else ''))
    cd = character.cdir(j['out_dir'], 'clips')
    clips = []
    for c in imp.get('clips') or []:
        dst = os.path.join(cd, c['key'] + '.fbx')
        shutil.copyfile(c['file'], dst)
        clips.append(dict(c, path=dst))
    update(j, step='Character: the 3D view (Blender)')
    g = character.import_glb(blender, j['out_dir'], j['name'], imp['rig_fbx'], clips, char_scratch(j))
    res = [{'key': c['key'], 'label': c['label'], 'ok': c['key'] not in g['failed'], 'fbx': os.path.relpath(c['path'], j['out_dir']).replace('\\', '/'),
            'frames': g['frames'].get(c['key']), 'note': c.get('what') or '', 'source': 'prism'} for c in clips]
    ok = [c for c in res if c['ok']]
    update(j, rig={'t': now_ms(), 'fbx': None, 'glb': g['glb'], 'bones': ['%d bones' % v['bones']],
                   'clips': [c['key'] for c in ok], 'warnings': v.get('warnings') or [], 'pictures': [], 'character': True},
           prism={'asset_path': imp['asset_path'], 'product': imp['rig_product'], 'version': imp.get('rig_version'), 'history': []})
    pic = os.path.join(j['out_dir'], g['picture']) if g.get('picture') else None
    update(j, summary={'steps': {'results': {'preview_persp': pic, 'preview_front': pic, 'glb': os.path.join(j['out_dir'], g['glb'])}}})
    char_set(j, clips=res, fur={'on': g['meshes'] > 1, 'done': g['meshes'] > 1}, step='done', busy=None)
    update(j, status='done', step='Character: done', error='', finished=now_ms())
    bad = [c['label'] for c in res if not c['ok']]
    log(j, 'Character from Prism: %d of %d clips%s' % (len(ok), len(res), (', failed: ' + ', '.join(bad)) if bad else ''))
    chat_add(j, 'result', 'Brought in from Prism (%s %s%s): the rig (%d bones)%s and %d clips: %s.%s The 3D view plays them '
             '(Rig button). Nothing was made again; the Prism versions stay as they are.' % (
                 imp['rig_product'], imp.get('rig_version') or '', (', %s %s' % (imp['anim_product'], imp.get('anim_version') or '')) if imp.get('anim_product') else '',
                 v['bones'], ', with its fur' if g['meshes'] > 1 else '', len(ok), ', '.join(c['label'] for c in ok),
                 (' Failed: %s.' % ', '.join(bad)) if bad else ''), finished=j['finished'])


def char_rig_start(j, again=False):
    """The object's Claude plans the joints and builds the rig (free; rigging/CHARACTER.md)."""
    if not is_char(j):
        raise ValueError('This is not a character.')
    if j['id'] in CHAT_BUSY or j['id'] in CHAR_BUSY:
        raise ValueError('Something is running on this character; wait for it.')
    if not os.path.isfile(os.path.join(j['out_dir'], 'char', 'check', 'mesh.blend')):
        raise ValueError('The model has not been checked yet.')
    if not tripo_agent.find_claude():
        raise ValueError('Claude Code not found; it places the joints.')
    shown = 'Rig this character%s.' % (' again' if again else '')
    full = shown + '\n\n' + character.rig_brief(ROOT, j['out_dir'], j['name'], config()['blender'])
    CHAT_BUSY.add(j['id'])
    chat_add(j, 'user', shown)
    char_set(j, step='rig', busy='Claude is placing the joints and building the rig')
    update(j, step='Character: rig (Claude)')

    def go():
        try:
            chat_turn(j, shown, full, CHAR_RIG_MODEL, effort=CHAR_RIG_EFFORT)
        finally:
            char_after_rig(j)
    threading.Thread(target=go, daemon=True).start()


def char_after_rig(j):
    """After the rig turn (or the Check button): read the rig back; a good one gets the card for the clips."""
    try:
        v = character.rig_verify(config()['blender'], j['out_dir'], j['name'], char_scratch(j))
    except Exception as e:  # noqa: BLE001
        v = {'ok': False, 'problems': ['The rig could not be read: %s' % str(e)[:200]]}
    char_set(j, rig=v, busy=None, step='rig')
    update(j, step='Character: rig ready' if v['ok'] else 'Character: rig not finished')
    if v['ok']:
        log(j, 'Character rig: %d bones (%d ear bones), every vertex weighted' % (v['bones'], v.get('ears') or 0))
        if char_fur(j).get('on') and not char_fur(j).get('done'):
            try:
                char_fur_next(j)                  # the fur comes between the rig and the clips
            except ValueError as e:
                chat_note(j, 'The fur step did not start: %s' % e)
        else:
            char_clips_card(j)
    else:
        log(j, 'Character rig not finished: %s' % ' '.join(v.get('problems') or []))
        chat_note(j, 'The rig is not finished: %s Ask in the chat to fix it, or use "Rig again" in the Character tab.'
                  % ' '.join(v.get('problems') or []))


def char_thread(j, label, fn):
    if j['id'] in CHAR_BUSY or j['id'] in CHAT_BUSY:
        raise ValueError('Something is running on this character; wait for it.')
    CHAR_STOP.discard(j['id'])                    # an old Stop does not stop the next step
    CHAR_BUSY.add(j['id'])
    char_set(j, busy=label, error=None)            # the last step's error is not this one's

    def go():
        try:
            fn()
        except Exception as e:  # noqa: BLE001  shown in the chat and the tab
            log(j, 'Character ERROR: %s' % e)
            chat_note(j, '%s failed: %s' % (label, str(e)[:300]))
            char_set(j, error=str(e)[:300])
        finally:
            CHAR_BUSY.discard(j['id'])
            PROCS.pop(j['id'], None)
            char_set(j, busy=None)
    threading.Thread(target=go, daemon=True).start()


def char_clips(j):
    blender = config()['blender']
    char_set(j, step='clips', error=None)
    log(j, 'Character: making the clips on the rig (free)')
    def step(s):
        if j['id'] in CHAR_STOP:
            CHAR_STOP.discard(j['id'])
            raise RuntimeError('Stopped.')
        char_set(j, busy=s)
        update(j, step='Character: ' + s.lower())
    res = character.clips_build(blender, ROOT, j['out_dir'], j['name'], step, on_proc=lambda p: PROCS.__setitem__(j['id'], p))
    ok = [c for c in res if c.get('ok')]
    glb = character.clips_glb(blender, j['out_dir'], j['name'], ok, char_scratch(j)) if ok else None
    v = char_get(j).get('rig') or {}
    update(j, rig={'t': now_ms(), 'fbx': None, 'glb': glb, 'bones': ['%d bones' % (v.get('bones') or 0)],
                   'clips': [c['key'] for c in ok], 'warnings': [], 'pictures': [], 'character': True})
    char_set(j, clips=res, step='videos')
    bad = [c['label'] for c in res if not c.get('ok')]
    worst = max([c.get('miss_cm') or 0 for c in ok] or [0])
    log(j, 'Character clips: %d of %d made%s; largest target miss %.2f cm' % (len(ok), len(res), (', failed: ' + ', '.join(bad)) if bad else '', worst))
    chat_add(j, 'result', 'Clips ready: %s.%s The 3D view plays them (Rig button).' % (
        ', '.join(c['label'].lower() for c in ok), (' Failed: %s.' % ', '.join(bad)) if bad else ''), finished=now_ms())
    char_next(j, 'clips')


def char_next(j, after):
    """The card of the step after `after`, as the object's options say."""
    c = char_get(j)
    if after == 'clips' and c.get('video') in ('local', 'higgsfield'):
        n = len(character.CLIPS)
        if c['video'] == 'local':
            text = ('Make the reference videos on this computer (ComfyUI, MiniMax H3, 4 steps): %d clips of 8 s, about 5 minutes '
                    'each, free. ComfyUI must be running.' % n)
            char_card(j, 'char_videos', text, source='local')
        else:
            price = None
            try:
                price = higgsfield_mcp.video_estimate(8) if higgsfield_mcp.connected() else None
            except Exception:  # noqa: BLE001  the card shows no price then; the OK still asks
                pass
            text = 'Make the reference videos on Higgsfield (MiniMax H3): %d clips of 8 s, %s. Paid.' % (
                n, ('about %s credits each, %s in all' % (price, round(price * n, 1))) if price else 'price not read')
            char_card(j, 'char_videos', text, source='higgsfield', price=price)
        char_set(j, step='videos')
        return
    if after in ('clips', 'videos') and c.get('unity'):
        proj = settings_get().get('unity_project') or ''
        char_card(j, 'char_unity', 'Put %s into Unity (%s): the clips and the run-time scripts, then the chase scene and its test.'
                  % (j['name'], proj or 'no project chosen yet: choose one in the Character tab'), project=proj)
        char_set(j, step='unity')
        return
    char_set(j, step='done')
    update(j, step='Character: done')


def char_videos(j, source):
    c = char_get(j)
    blender = config()['blender']
    char_set(j, step='videos', error=None)
    png = character.sheet(blender, ROOT, j['out_dir'], j['name'], on_proc=lambda p: PROCS.__setitem__(j['id'], p))
    vd = character.cdir(j['out_dir'], 'videos')
    animal = c.get('animal') or 'animal'
    vids = []
    if source == 'local':
        if not character.comfy_up(COMFY):
            raise RuntimeError('ComfyUI is not answering at %s: start it, then "Make videos" in the Character tab.' % COMFY)
        py = sys.executable if not FROZEN else (shutil.which('python') or shutil.which('py'))
        if not py:
            raise RuntimeError('Python not found for the ComfyUI client.')
    else:
        if not higgsfield_mcp.connected():
            raise RuntimeError('Connect Higgsfield first.')
        with open(png, 'rb') as f:
            mid = higgsfield_mcp.upload_image(f.read(), 'png')
    for i, (key, label, _, _) in enumerate(character.CLIPS):
        if j['id'] in CHAR_STOP:
            CHAR_STOP.discard(j['id'])
            raise RuntimeError('Stopped.')
        char_set(j, busy='Video: %s (%d of %d)' % (label.lower(), i + 1, len(character.CLIPS)))
        update(j, step='Character: video %s' % label.lower())
        mp4 = os.path.join(vd, '%s_ref_%s.mp4' % (j['name'], key))
        t0 = time.time()
        try:
            if source == 'local':
                character.video_local(py, ROOT, png, key, animal, mp4, COMFY, on_proc=lambda p: PROCS.__setitem__(j['id'], p))
            else:
                prompt = character.video_prompt(key, animal)
                with open(os.path.splitext(mp4)[0] + '_prompt.txt', 'w', encoding='utf-8') as f:
                    f.write(prompt)
                jid = higgsfield_mcp.video_generate(higgsfield_mcp.video_params(mid, prompt))
                cost_add(j, 'higgsfield_video', dedupe=False, price=(c.get('video_price') or None))
                url = higgsfield_mcp.wait(jid, timeout_s=1200, kinds=('mp4', 'webm', 'mov'))
                req = urllib.request.Request(url, headers={'User-Agent': 'MenaProp'})
                with urllib.request.urlopen(req, timeout=300) as r, open(mp4, 'wb') as f:
                    shutil.copyfileobj(r, f)
            vids.append({'key': key, 'label': label, 'file': os.path.relpath(mp4, j['out_dir']).replace('\\', '/'),
                         'seconds': round(time.time() - t0), 'source': source})
        except Exception as e:  # noqa: BLE001  one clip failing does not stop the others (a paid one is never repeated)
            vids.append({'key': key, 'label': label, 'error': str(e)[:200], 'source': source})
            log(j, 'Character video %s failed: %s' % (key, e))
        char_set(j, videos=vids)
    ok = [v for v in vids if v.get('file')]
    log(j, 'Character videos: %d of %d made (%s)' % (len(ok), len(vids), source))
    chat_add(j, 'result', 'Reference videos ready: %d of %d (Character tab).' % (len(ok), len(vids)), finished=now_ms())
    char_next(j, 'videos')


CHAR_STOP = set()


def char_unity(j, project):
    c = char_get(j)
    if not project or not os.path.isdir(os.path.join(project, 'Assets')):
        raise RuntimeError('Choose the Unity project first (Character tab).')
    char_set(j, step='unity', error=None)
    others = character.unity_others(project, j['name'])
    dst, n = character.unity_copy(ROOT, j['out_dir'], j['name'], c.get('clips') or [], project)
    log(j, 'Character: %d FBX into %s, the scripts into Assets/Quadruped' % (n, dst))
    res = {'project': project, 'folder': dst, 'fbx': n, 'others': [os.path.relpath(o, project) for o in others], 't': now_ms()}
    if character.unity_open(project):
        open(os.path.join(project, 'build_chase.flag'), 'w').close()
        res['tested'] = False
        res['note'] = ('The project is open in Unity: the editor builds the chase scene itself once the scripts have compiled '
                       '(Assets/QuadrupedDemo/FoxChase). The batch test runs only on a project no editor holds.')
    else:
        exe = character.unity_exe(project)
        if not exe:
            res['tested'] = False
            res['note'] = 'The Unity editor of this project\'s version was not found; open the project and use MenaProp > Quadruped > Build chase scene.'
        else:
            char_set(j, busy='Unity: building the chase scene and testing it (batch mode)')
            update(j, step='Character: Unity test')
            t = character.unity_test(exe, project, j['out_dir'], on_proc=lambda p: PROCS.__setitem__(j['id'], p))
            res.update(t, tested=True)
    char_set(j, unity_result=res, step='done')
    update(j, step='Character: done', finished=now_ms())
    if res.get('tested') and res.get('ok'):
        chat_add(j, 'result', 'Unity: chase scene built and tested. Paws slide %.2f cm a frame on average (worst %.2f), %s pounces, fastest turn %s deg/s.' % (
            res.get('slide_avg_cm') or 0, res.get('slide_worst_cm') or 0, res.get('pounces', '?'), res.get('turn_deg_s', '?')), finished=now_ms())
    else:
        chat_note(j, 'Unity: %d clips copied. %s' % (n, res.get('note') or ('The test did not pass: %s' % (res.get('text') or '')[:300])))


def char_confirm(j, msg, accept):
    kind = msg['action']['type']
    p = msg['action'].get('params') or {}
    if kind.startswith('char_fur_'):
        if not accept:
            msg['state'] = 'declined'
            update(j)
            if kind == 'char_fur_images':          # no fur this time: the clips without it
                char_fur_set(j, on=False)
                char_clips_card(j)
            return
        if j['id'] in CHAR_BUSY or j['id'] in CHAT_BUSY:
            raise ValueError('Something is running on this character; wait for it.')
        msg['state'] = 'approved'
        update(j)
        return char_fur_confirm(j, msg, kind, p)
    if not accept:
        msg['state'] = 'declined'                  # the card itself now reads "Skipped: ..."
        update(j)
        nxt = {'char_clips': None, 'char_videos': 'videos', 'char_unity': 'unity'}[kind]
        if nxt:
            char_next(j, nxt)
        return
    if kind == 'char_videos' and p.get('source') == 'higgsfield' and not higgsfield_mcp.connected():
        raise ValueError('Connect Higgsfield first (setup screen).')
    if j['id'] in CHAR_BUSY or j['id'] in CHAT_BUSY:
        raise ValueError('Something is running on this character; wait for it.')
    msg['state'] = 'approved'
    update(j)
    if kind == 'char_clips':
        char_thread(j, 'Clips', lambda: char_clips(j))
    elif kind == 'char_videos':
        if p.get('price'):
            char_set(j, video_price=p['price'])
        char_thread(j, 'Reference videos', lambda: char_videos(j, p.get('source') or 'local'))
    elif kind == 'char_unity':
        proj = settings_get().get('unity_project') or p.get('project') or ''
        char_thread(j, 'Unity', lambda: char_unity(j, proj))


def char_act(j, d):
    """POST /api/jobs/<id>/character {action: set | rig | verify | next | stop, animal, video, unity}."""
    if not is_char(j):
        raise ValueError('This is not a character.')
    a = d.get('action')
    if a == 'fur' and char_get(j).get('source') == 'prism':
        raise ValueError('This character came finished from Prism, with its fur.')
    if a == 'fur':
        if j['status'] in ('queued', 'tripo', 'pipeline', 'waiting'):
            raise ValueError('The model step is still running.')
        return char_fur_act(j, d)
    if a == 'set':
        kw = {}
        if 'animal' in d:
            kw['animal'] = re.sub(r'[^A-Za-z0-9 \-]', '', str(d.get('animal') or ''))[:40].strip() or 'animal'
        if d.get('video') in CHAR_VIDEO:
            kw['video'] = d['video']
        if 'unity' in d:
            kw['unity'] = bool(d['unity'])
        char_set(j, **kw)
        return {'ok': True, 'character': char_get(j)}
    if j['status'] in ('queued', 'tripo', 'pipeline', 'waiting'):
        raise ValueError('The model step is still running.')
    if char_get(j).get('source') == 'prism' and a != 'stop':
        raise ValueError('This character came finished from Prism: its rig and clips are made there, not here.')
    if a == 'rig':
        char_rig_start(j, again=bool((char_get(j).get('rig') or {}).get('t')))
    elif a == 'verify':
        char_after_rig(j)
    elif a == 'next':                         # the card of a step again (clips / videos / unity), e.g. after a skip
        step = d.get('step')
        if step == 'clips':
            if not (char_get(j).get('rig') or {}).get('ok'):
                raise ValueError('The rig is not finished.')
            char_card(j, 'char_clips', 'Make the clips on the rig (walk, trot, lope, gallop, two pounces, sit, lie)? Free, a few minutes.')
        elif step == 'videos':
            if not char_get(j).get('clips'):
                raise ValueError('Make the clips first.')
            c = char_get(j)
            if c.get('video') not in ('local', 'higgsfield'):
                char_set(j, video='local')
            char_next(j, 'clips')
        elif step == 'unity':
            if not char_get(j).get('clips'):
                raise ValueError('Make the clips first.')
            char_set(j, unity=True)
            char_next(j, 'videos')
        else:
            raise ValueError('Unknown step.')
    elif a == 'stop':
        CHAR_STOP.add(j['id'])
        kill_tree(PROCS.get(j['id']))
        if character.comfy_cancel(COMFY, j['name']):            # its own clip in ComfyUI, never another's
            log(j, 'Character: its ComfyUI clip was stopped')
    else:
        raise ValueError('Unknown action.')
    return {'ok': True, 'character': char_get(j)}


# ---- Fur on a character (2026-12-09): hair cards on the rig (fur-card-groom skill, app/character.py fur_*).
# character.fur = {on, body: shrink | new, images: {furry, bare, guide}, shrink: {...}, groom: {...}, groom_ok, lods: {...},
# done}. After the rig: card char_fur_images (Higgsfield, paid) -> furless + guide pictures -> shrink (free, measured) ->
# the object's Claude grooms (opus, low effort) -> card char_fur_groom -> LODs (free) -> card char_fur_lods -> the clips.
# "New body" (card char_fur_newbody, Tripo, paid): a new character object from the four furless views, its fur step
# starts at the groom (pictures copied, no shrink).
FUR_IMG_MODEL = 'nano_banana_pro'
FUR_IMG_PARAMS = {'resolution': '2k', 'aspect_ratio': '1:1'}
FUR_MODEL, FUR_EFFORT = 'opus', 'low'          # the user's choice for the groom (2026-12-09)


def char_fur(j):
    return dict(char_get(j).get('fur') or {})


def char_fur_set(j, **kw):
    f = char_fur(j)
    f.update(kw)
    char_set(j, fur=f)
    return f


def char_clips_card(j):
    v = char_get(j).get('rig') or {}
    char_card(j, 'char_clips', 'The rig is ready (%s bones)%s. Look at the bone pictures in the Character tab; make the clips '
              '(walk, trot, lope, gallop, two pounces, sit, lie)? Free, a few minutes.' % (
                  v.get('bones') or '?', ', with fur' if char_fur(j).get('done') else ''))
    char_set(j, step='clips')


def char_fur_next(j):
    """What comes after the rig when the character has fur (not in a character thread)."""
    f = char_fur(j)
    p = character.fur_paths(j['out_dir'])
    if not f.get('on') or f.get('done'):
        return char_clips_card(j)
    char_set(j, step='fur')
    if not (os.path.isfile(p['bare']) and os.path.isfile(p['guide'])):
        price = None
        try:
            price = higgsfield_mcp.estimate(FUR_IMG_MODEL, FUR_IMG_PARAMS) if higgsfield_mcp.connected() else None
        except Exception:  # noqa: BLE001  no price on the card then; the OK still asks
            pass
        char_card(j, 'char_fur_images', 'The rig is ready. Fur: make the furless body and the fur guide pictures from the four views of '
                  'the model, on Higgsfield (Nano Banana Pro, two images%s). Paid.' % (
                      ', about %s credits each' % price if isinstance(price, (int, float)) else ''), price=price)
        return
    char_thread(j, 'Fur', lambda: char_fur_auto(j))


def char_fur_auto(j):
    """In a character thread: the free fur steps up to the groom (shrink, then Claude)."""
    f = char_fur(j)
    if f.get('body', 'shrink') == 'shrink' and not f.get('shrink'):
        char_set(j, busy='Fur: shrinking the body to the furless picture')
        update(j, step='Character: fur, shrinking the body')
        r = character.fur_shrink(config()['blender'], ROOT, j['out_dir'], j['name'], on_proc=lambda p: PROCS.__setitem__(j['id'], p))
        char_fur_set(j, shrink=r)
        ov = r.get('views') or {}
        log(j, 'Fur: body shrunk, %d vertices moved over 1 cm, at most %.1f cm; outline overlap with the furless picture %s' % (
            r['shrink']['moved_over_1cm'], 100 * r['shrink']['max'],
            ', '.join('%s %.2f -> %.2f' % (k, x['overlap_before'], x['overlap_after']) for k, x in ov.items())))
    if not f.get('groom'):
        threading.Thread(target=char_fur_groom_start, args=(j,), daemon=True).start()   # after this thread ends


def char_fur_images(j, price=None):
    """Higgsfield: the furless body from the furry four views, then the guides on it (two paid images)."""
    if not higgsfield_mcp.connected():
        raise RuntimeError('Connect Higgsfield first.')
    p = character.fur_paths(j['out_dir'])
    animal = char_get(j).get('animal') or 'animal'
    char_set(j, busy='Fur: the four views of the model')
    furry = character.fur_sheet(config()['blender'], ROOT, j['out_dir'], j['name'], on_proc=lambda q: PROCS.__setitem__(j['id'], q))
    with open(furry, 'rb') as f:
        mid = higgsfield_mcp.upload_image(f.read(), 'png')
    char_set(j, busy='Fur: the furless body picture (Higgsfield)')
    jid = higgsfield_mcp.generate(FUR_IMG_MODEL, FUR_IMG_PARAMS, mid, character.fur_prompt_bare(animal))
    cost_add(j, 'higgsfield_image', dedupe=False, price=price)
    url = higgsfield_mcp.wait(jid, timeout_s=600)
    with open(p['bare'], 'wb') as f:
        f.write(hf_fetch(url))
    char_set(j, busy='Fur: the guide picture (Higgsfield)')
    gid = higgsfield_mcp.generate(FUR_IMG_MODEL, FUR_IMG_PARAMS, [jid, mid], character.fur_prompt_guide(animal))
    cost_add(j, 'higgsfield_image', dedupe=False, price=price)
    url = higgsfield_mcp.wait(gid, timeout_s=600)
    with open(p['guide'], 'wb') as f:
        f.write(hf_fetch(url))
    char_fur_set(j, images={k: os.path.relpath(p[k], j['out_dir']).replace('\\', '/') for k in ('furry', 'bare', 'guide')})
    log(j, 'Fur: furless and guide pictures made on Higgsfield (two images)')
    chat_add(j, 'result', 'Fur pictures ready: the furless body and the guides (Character tab).', finished=now_ms())


def char_fur_groom_start(j, again=False):
    """The object's Claude sets the look and runs groom.py (rigging/FUR.md)."""
    for _ in range(50):                           # the thread that started this one is still finishing
        if j['id'] not in CHAR_BUSY:
            break
        time.sleep(.2)
    if j['id'] in CHAT_BUSY or j['id'] in CHAR_BUSY:
        chat_note(j, 'The fur did not start: something else is running on this character.')
        return
    shown = 'Groom the fur%s.' % (' again' if again else '')
    full = shown + '\n\n' + character.fur_brief(ROOT, j['out_dir'], j['name'], config()['blender'], char_get(j).get('animal'))
    CHAT_BUSY.add(j['id'])
    chat_add(j, 'user', shown)
    char_set(j, busy='Claude is grooming the fur', step='fur')
    update(j, step='Character: fur (Claude)')
    try:
        chat_turn(j, shown, full, FUR_MODEL, effort=FUR_EFFORT)
    finally:
        char_after_groom(j)


def char_after_groom(j):
    """Read the rig back: a skinned Fur object means the groom is in; then the card with its picture."""
    try:
        st = character.fur_state(config()['blender'], j['out_dir'], j['name'], char_scratch(j))
    except Exception as e:  # noqa: BLE001
        st = {'fur': False, 'error': str(e)[:200]}
    last = character.fur_last_groom(j['out_dir'])
    char_set(j, busy=None)
    if st.get('fur') and st.get('skinned'):
        char_fur_set(j, groom=dict(last or {}, cards=st['cards']), groom_ok=False, lods=None)
        update(j, step='Character: fur ready')
        log(j, 'Fur: %d cards on the rig (%s)' % (st['cards'], (last or {}).get('version', '?')))
        char_card(j, 'char_fur_groom', 'The fur is on: %d cards. Look at it next to the furry picture in the Character tab; make the phone '
                  'LODs? Free, a minute or two.' % st['cards'])
    else:
        update(j, step='Character: fur not finished')
        chat_note(j, 'The fur is not in the rig yet (no skinned "Fur" object). Ask in the chat to finish it with --save, or use '
                     '"Groom again" in the Character tab.')


def char_fur_lods(j):
    char_set(j, busy='Fur: phone LODs')
    update(j, step='Character: fur LODs')
    r = character.fur_lods(config()['blender'], ROOT, j['out_dir'], j['name'], on_proc=lambda p: PROCS.__setitem__(j['id'], p))
    char_fur_set(j, lods=r)
    l0 = (r.get('lods') or [{}])[0]
    log(j, 'Fur LODs: %s' % ', '.join('%s %d tris' % (x['name'], x['tris']) for x in r.get('lods') or []))
    char_card(j, 'char_fur_lods', 'Phone LODs ready: %s triangles (the full coat %s); LOD0 keeps %.0f%% of the outline. Make the clips '
              'with the fur?' % (' / '.join(str(x['tris']) for x in r.get('lods') or []), r.get('full_tris'),
                                 100 * min([v['overlap'] for v in (l0.get('views') or {}).values()] or [0])))


def char_fur_newbody(j, price=None):
    """Tripo: a furless body from the four furless views -> a new character object that starts with these pictures."""
    p = character.fur_paths(j['out_dir'])
    if not os.path.isfile(p['bare']):
        raise RuntimeError('Make the furless picture first.')
    char_set(j, busy='Fur: a new furless body on Tripo')
    views = character.fur_split(p['bare'], p['views'])
    paid = {'n': 0}

    def step(label, tool):
        if tool == 'tripo_multiview_to_model' and not paid['n']:
            paid['n'] = 1
            cost_add(j, 'tripo_barebody', dedupe=False, price=price)
        update(j, step='Character: ' + label)
    res = tripo_agent.run_views_model(views, 'mp-%s-%s' % (j['name'], j['id']), os.path.join(APP_DIR, 'agent'), step,
                                      on_proc=lambda q: PROCS.__setitem__(j['id'], q))
    if not res.get('ok') or not res.get('high_url'):
        raise RuntimeError('Tripo: %s' % (res.get('error') or 'no model link came back'))
    model = fetch_model(res['high_url'], os.path.join(p['dir'], 'newbody'), j['name'] + '_bare')
    c = char_get(j)
    name = j['name'] + '_bare'
    k = 2
    while any(x['name'].lower() == name.lower() for x in JOBS):
        name = '%s_bare%d' % (j['name'], k)
        k += 1
    new = new_job({'mode': 'files', 'name': name, 'highFile': model, 'kind': 'character', 'animal': c.get('animal'),
                   'video': c.get('video'), 'unity': c.get('unity'), 'fur': True,
                   'prism_asset': '/'.join((j.get('prism_asset') or j['name']).split('/')[:-1] + [name])})
    np_ = character.fur_paths(new['out_dir'])
    os.makedirs(np_['sheet'], exist_ok=True)
    for f in os.listdir(p['sheet']):
        shutil.copy2(os.path.join(p['sheet'], f), np_['sheet'])
    shutil.copy2(p['bare'], np_['bare']); shutil.copy2(p['guide'], np_['guide'])
    char_fur_set(new, on=True, body='new', from_object=j['id'], images={k_: os.path.relpath(np_[k_], new['out_dir']).replace('\\', '/') for k_ in ('furry', 'bare', 'guide')})
    update(new, variant_of={'id': j['id'], 'name': j['name'], 'label': 'furless body for the fur'})
    char_fur_set(j, newbody={'id': new['id'], 'name': name, 'tripo': res.get('hd_model_id')})
    log(j, 'Fur: new furless body made on Tripo; it is the new character %s' % name)
    chat_add(j, 'result', 'The furless body is a new character, %s: it runs the check, the rig and the fur with these pictures.' % name, finished=now_ms())


def char_fur_paint(j, price=None):
    """Tripo colours the body (unlit texture from the animal's name); its colours go onto the rig's body and Claude
    grooms again with them (the cards take the body's colour)."""
    blender = config()['blender']
    char_set(j, busy='Fur: the body to Tripo for its colours')
    glb = character.fur_body_export(blender, ROOT, j['out_dir'], j['name'])
    paid = {'n': 0}

    def step(label, tool):
        if tool == 'tripo_texture_model' and not paid['n']:
            paid['n'] = 1
            cost_add(j, 'tripo_texture', dedupe=False, price=price)
        update(j, step='Character: ' + label)
    res = tripo_agent.run_texture_body(glb, 'mp-%s-%s' % (j['name'], j['id']), char_get(j).get('animal'), os.path.join(APP_DIR, 'agent'),
                                       step, on_proc=lambda q: PROCS.__setitem__(j['id'], q))
    if not res.get('ok') or not res.get('high_url'):
        raise RuntimeError('Tripo: %s' % (res.get('error') or 'no model link came back'))
    tex = fetch_model(res['high_url'], os.path.join(j['out_dir'], 'char', 'fur', 'paint'), j['name'] + '_textured')
    char_set(j, busy='Fur: the colours onto the body')
    r = character.fur_body_colour(blender, ROOT, j['out_dir'], j['name'], tex)
    r['tripo'] = res.get('hd_model_id')
    char_fur_set(j, paint=r, done=False, groom_ok=False, lods=None)
    log(j, 'Fur: body coloured by Tripo (unlit), mean colour %s; the fur takes its colours from it' % r.get('mean_colour'))
    chat_add(j, 'result', 'The body has its colours from Tripo (Character tab). Claude grooms the fur again with them.', finished=now_ms())
    threading.Thread(target=char_fur_groom_start, args=(j, True), daemon=True).start()    # after this thread ends


def char_fur_confirm(j, msg, kind, p):
    if kind == 'char_fur_images':
        if not higgsfield_mcp.connected():
            raise ValueError('Connect Higgsfield first (setup screen).')
        char_thread(j, 'Fur pictures', lambda: (char_fur_images(j, p.get('price')), char_fur_auto(j)))
    elif kind == 'char_fur_groom':
        char_fur_set(j, groom_ok=True)
        char_thread(j, 'Fur LODs', lambda: char_fur_lods(j))
    elif kind == 'char_fur_lods':
        char_fur_set(j, done=True)
        char_thread(j, 'Clips', lambda: char_clips(j))
    elif kind == 'char_fur_newbody':
        char_thread(j, 'Furless body', lambda: char_fur_newbody(j, p.get('price')))
    elif kind == 'char_fur_paint':
        char_thread(j, 'Body colours', lambda: char_fur_paint(j, p.get('price')))


def char_fur_act(j, d):
    a = d.get('fur')
    f = char_fur(j)
    if a == 'on':
        char_fur_set(j, on=bool(d.get('on')))
    elif a == 'continue':                          # the next fur step again (pictures card, shrink, groom ...)
        if not (char_get(j).get('rig') or {}).get('ok'):
            raise ValueError('The rig is not finished.')
        char_fur_set(j, on=True, done=False)
        char_fur_next(j)
    elif a == 'groom':
        if j['id'] in CHAT_BUSY or j['id'] in CHAR_BUSY:
            raise ValueError('Something is running on this character; wait for it.')
        threading.Thread(target=char_fur_groom_start, args=(j, True), daemon=True).start()
    elif a == 'check':
        char_after_groom(j)
    elif a == 'reshrink':                          # measure again from the furry mesh (the *_furry.blend kept before)
        rig = character.rig_paths(j['out_dir'], j['name'])['rig']
        keep = os.path.splitext(rig)[0] + '_furry.blend'
        if os.path.isfile(keep):
            shutil.copy2(keep, rig)
        char_fur_set(j, shrink=None, groom=None, groom_ok=False, lods=None, done=False, body='shrink')
        char_fur_next(j)
    elif a == 'paint':
        if not (char_get(j).get('rig') or {}).get('ok'):
            raise ValueError('The rig is not finished.')
        price = credits.price('tripo_texture')
        char_card(j, 'char_fur_paint', 'Colour the body on Tripo: the body as it is goes to Tripo and gets an unlit %s texture (standard, '
                  'about %d credits, the import as Tripo charges it); the fur then takes its colours from it.' % (
                      char_get(j).get('animal') or 'animal', price), price=price)
    elif a == 'newbody':
        if not os.path.isfile(character.fur_paths(j['out_dir'])['bare']):
            raise ValueError('Make the furless picture first.')
        char_card(j, 'char_fur_newbody', 'Make a new furless body on Tripo from the four furless views (Smart Mesh P2, 25000 faces, no '
                  'texture, about %d credits)? It becomes a new character with these pictures.' % credits.price('tripo_barebody'),
                  price=credits.price('tripo_barebody'))
    else:
        raise ValueError('Unknown fur action.')
    return {'ok': True, 'character': char_get(j)}


def chat_turn(j, text, full=None, model=None, th='main', effort=None):
    """full: what Claude is told when it is more than the text shown in the chat; model: for this turn only;
    th: the conversation (tab) of the object."""
    trace = []
    started = time.time() - 1
    th = th or 'main'
    THREAD_TURN[j['id']] = th
    t = thread_get(j, th)
    if (j.get('higgsfield') or {}).get('id') and not (j.get('hf_source') or {}).get('kept') and higgsfield_mcp.connected():
        try:
            hf_source_keep(j)                     # its Higgsfield prompt, so Claude can offer hf_image (a free read)
        except Exception as e:  # noqa: BLE001  offline: Claude simply does not see the source this time
            log(j, 'Higgsfield source not read: %s' % str(e)[:200])

    def progress(label):
        update(j, chat_thinking=label)

    def on_tool(tool):
        trace.append(tool)
        update(j, chat_trace=trace[-8:])

    try:
        CHAT_STOPPED.discard(j['id'])
        update(j, chat_thinking='is thinking', chat_trace=[])
        here, others = chats_overview(j, th)
        view = dict(j, prism_defaults=prism_defaults(j),      # read-only copy with what the chat should know
                    rig_help=rig_help(), blender_exe=config().get('blender'),
                    chat_session=t['session'], chat_rev=t['rev'], chat=thread_messages(j, th),
                    conversation=t['title'], conversations_here=here or None, other_objects=others or None,
                    material_library=looks.load(APP_DIR))
        opts = chat_options(j, j['id'], on_tool, raw=text.startswith('/'))
        if model:
            opts['model'] = model
        if effort:
            opts['effort'] = effort
        sdir = share_dir(j)
        if sdir:                                              # another computer may have continued this conversation
            shared.set_busy(sdir, 'chat')
            shared.session_in(t['session'], sdir, j['out_dir'])
        said = full or text
        if t['session'] and not shared.local_session(t['session']) and not text.startswith('/'):
            # Claude's own conversation file is not on this computer: start a new session and tell it what was said
            view['chat_session'] = None
            past = shared.history_block(thread_messages(j, th)[:-1])
            said = (past + '\n\nThe new message:\n' + said) if past else said
            log(j, 'Chat: the earlier Claude session is not on this computer; continuing from the written conversation')
        if away(j) and not text.startswith('/'):
            said = ('(Note from the app: the working files of this object are on another computer, "%s". On this computer '
                    'you can look at the results and answer, but material changes, reruns and new models cannot run here: '
                    'do not propose those actions; say that the user can use "Work on it here" in the object menu.)\n\n' % j['home']) + said
        reply, actions, session, meta = chat.run_turn(view, said, MATERIAL_PARAMS, progress, opts)
        ctx = ctx_check(t.get('ctx'), meta, lambda s: chat_add(j, 'note', s, th=th))
        thread_set(j, th, **({'session': session} if session else {}), rev=chat.CAP_REV, ctx=ctx)   # the update notes were told
        update(j, chat_usage=usage_add(j, meta))
        chat_add(j, 'assistant', reply or '(empty reply)', tools=trace[-40:], model=meta.get('model'))
        if th != 'main' and t.get('auto_title') and local_on():
            threading.Thread(target=local_title, args=(j, th), daemon=True).start()
        rig_register(j, started)
        apply_actions(j, actions)
        return reply, actions
    except Exception as e:  # noqa: BLE001
        chat_note(j, 'Stopped.' if j['id'] in CHAT_STOPPED else 'Claude could not reply: %s' % str(e)[:300])
        return None, []
    finally:
        THREAD_TURN.pop(j['id'], None)
        CHAT_BUSY.discard(j['id'])
        CHAT_PROCS.pop(j['id'], None)
        update(j, chat_thinking=None, chat_trace=[], chat_busy_th=None)
        if share_dir(j):                                      # the conversation file and the record go to the drive now
            try:
                shared.session_out(thread_get(j, th)['session'], share_dir(j))
            except ValueError:
                pass
            SHARE_WAKE.set()


def chat_stop(key):
    CHAT_STOPPED.add(key)
    kill_tree(CHAT_PROCS.get(key))


# ------------------------------------------------------------------ master chat (sees every object; object chats are its agents)
MASTER_FILE = os.path.join(APP_DIR, 'master.json')
MASTER = {'chat': [], 'session': None, 'busy': False, 'thinking': None, 'trace': [],
          'chat_model': None, 'chat_effort': None, 'chat_mode': None, 'chat_billing': None, 'chat_usage': None,
          'chat_ctx': None}
MASTER_KEEP = ('session', 'chat_model', 'chat_effort', 'chat_mode', 'chat_billing', 'chat_usage', 'chat_ctx')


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
    want_th = str(d.get('conversation') or '').strip().lower()
    th = next((t['id'] for t in threads_of(j) if want_th and want_th in (t['id'], t['title'].lower())), 'main')
    chat_add(j, 'user', text, via='master', th=th)
    update(j, chat_busy_th=th)
    slot = master_add('agent', '', job=j['id'], name=j['name'], asked=text, state='working',
                      conversation=thread_get(j, th)['title'])
    reply, actions = chat_turn(j, text, th=th)
    kinds = [a.get('type') for a in actions]
    with LOCK:
        slot.update(text=reply or 'No reply received.', state='done' if reply is not None else 'failed', actions=kinds,
                    needs_confirm=any(k in chat.PAID or k in ('publish_prism', 'hf_image') for k in kinds))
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
        MASTER['chat_ctx'] = ctx_check(MASTER.get('chat_ctx'), meta, lambda s: master_add('note', s))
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
        if m and not chat.valid_model(m):
            raise ValueError('Unknown model.')
        setv('chat_model', m or None)
    if 'effort' in d:
        e = str(d['effort'] or '').lower()
        if e and e not in chat.EFFORTS:
            raise ValueError('Unknown effort.')
        setv('chat_effort', e or None)
    if 'mode' in d:
        setv('chat_mode', 'plan' if d['mode'] == 'plan' else None)
    if 'billing' in d:
        setv('chat_billing', 'api' if d['billing'] == 'api' else None)


def master_set(k, v):
    MASTER[k] = v
    master_save()


def master_clear():
    MASTER.update(chat=[], session=None, chat_usage=None, chat_ctx=None)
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


# ---- Clean prop image (2026-12-06): a concept with a scene behind it is redrawn alone on white by a Higgsfield image
# model before the 3D generator sees it. Asked every time on the New object page, which shows the model and the credits.
CLEAN_MODELS = [('nano_banana_pro', 'Nano Banana Pro', {'resolution': '2k', 'aspect_ratio': '1:1'}),
                ('gpt_image_2_6', 'GPT Image 2.6', {'quality': 'high', 'resolution': '2k', 'aspect_ratio': '1:1'}),
                ('seedream_5_5', 'Seedream 5.5', {'resolution': '2k', 'aspect_ratio': '1:1'}),
                ('nano_banana_2', 'Nano Banana 2', {'resolution': '2k', 'aspect_ratio': '1:1'}),
                ('flux_2', 'FLUX.2 Pro', {'variant': 'pro', 'resolution': '2k', 'aspect_ratio': '1:1'})]
CLEAN_PRICES = {}


# the looks of the clean image (2026-12-07, Naci: "pink-background version with an editable prompt"): the prompt of
# each is a file in prompts/; the team's own edit of a look's prompt is kept in settings "clean_prompts" (Reset = file)
CLEAN_LOOKS = [('white', 'Clean, white background', 'clean_prop_prompt.txt'),
               ('clay', 'Clay render: grey, pink background', 'clay_render_prompt.txt'),
               ('flatten', 'Flatten: parts sheet', 'flatten_prompt.txt')]


# piece-splitter instruction for the flatten look (prompts/flatten_sheet_prompt.md, v7.1): Claude reads the concept
# image and answers with one line "Pieces of this object (exactly N): ..." to append to the flatten base prompt
FLATTEN_PIECES_PROMPT = (
    'Read the image file at %s first.\n\n'
    'You are helping a 3D artist. The attached image is a concept render of one game prop. '
    'First decide what the object really is and how THIS object is built (a chest is boards, lid and metal fittings; '
    'a mirror is a frame and a stand; a lantern is a cage, bands and a dome; every object has its own logic), '
    'then list only its MAIN modular pieces, the big parts a 3D artist models one by one and assembles, '
    'so an image model can draw them as a flat parts sheet. Fewer, bigger pieces are better: usually 3 to 6, never more than 8. '
    'Rules: a piece that repeats is listed once; a mirror-symmetric piece (like one arm of a beam) is listed as one half; '
    'ornament, carving, relief, gems and small knobs stay ON the piece they belong to and are never separate pieces; '
    'one structural part is one piece, never split into segments; '
    'leave out thin parts completely (chains, ropes, cords, strings, wires, hooks, thin rods) and small connecting fittings '
    '(hangers, clasps, links, rings that only join parts); leave out light, flame, glass, liquid. '
    'After each piece write how it is drawn: (front view) = seen straight on from the side that shows its outline and '
    'ornament best, keeping its curves; use this for flat panels, pillars, arms, beams, handles, frames, bowls, bases, '
    'ornaments and anything curvy. (unrolled) = cut along a seam and pressed flat; use it only for a band, ring or sleeve '
    'whose ornament runs all the way around, or a dome or curved lid that must become a flat sector. Most pieces are (front view). '
    'Name each piece by what it is and say where it starts and ends when that is not obvious. '
    'The examples below only show the FORMAT and the kind of reasoning; never copy their pieces, take the pieces from the object in the image. '
    'Balance scale: Pieces of this object (exactly 5): 1. one half of the beam with its scroll end (front view), '
    '2. the central pillar with its carved relief, from the beam joint down to the collar above the base (front view), '
    '3. the top orb (front view), 4. one pan (front view), 5. the base, from the collar to the foot (front view). '
    'Treasure chest: Pieces of this object (exactly 5): 1. the front board with its carving (front view), '
    '2. one side board (front view), 3. the curved lid surface (unrolled), 4. one corner bracket (front view), '
    '5. the lock plate with its keyhole (front view). '
    'Standing mirror: Pieces of this object (exactly 3): 1. one half of the ornate frame, top to bottom (front view), '
    '2. the crest ornament on top of the frame (front view), 3. one foot of the stand (front view). '
    'Reply with ONE line only, in English, exactly in this form and nothing else:\n'
    'Pieces of this object (exactly N): 1. ..., 2. ..., 3. ...'
)
FLATTEN_PIECES_SCHEMA = {
    'type': 'object',
    'properties': {'line': {'type': 'string'}},
    'required': ['line'],
}


def clean_look_default(look):
    f = next((x[2] for x in CLEAN_LOOKS if x[0] == look), CLEAN_LOOKS[0][2])
    try:
        with open(os.path.join(ROOT, 'prompts', f), encoding='utf-8') as fh:
            return fh.read().strip()
    except OSError:
        return ('Redraw the prop from the reference image alone on a plain pure white background, whole and centered, '
                'three-quarter view, soft even light, no shadows. Keep its shapes, colours and detail exactly.')


def clean_prompt(look='white'):
    saved = (settings_get().get('clean_prompts') or {}).get(look)
    return saved if isinstance(saved, str) and saved.strip() else clean_look_default(look)


def flatten_material_para(mat='silver'):
    """The Material paragraph of the flatten prompt: antique oxidized silver (from flatten_prompt.txt), or clay grey
    (the Material + Lighting paragraphs of clay_render_prompt.txt, keeping flatten's pure white background)."""
    if mat == 'clay':
        ps = [p.strip() for p in re.split(r'\n\s*\n', clean_look_default('clay')) if p.strip().startswith(('Material:', 'Lighting:'))]
        if ps:
            return ' '.join(ps)
        return ('Material: plain matte light grey primer on every piece, like unpainted resin. One uniform grey, no colour, no metal, '
                'no shine, no reflections, no specular highlights. Lighting: soft, even, diffuse studio light from the front, slightly '
                'from the upper left. Gentle form shading and soft ambient occlusion in every recess. No cast shadows, no drop shadows.')
    ps = [p.strip() for p in re.split(r'\n\s*\n', clean_look_default('flatten')) if p.strip().startswith('Material:')]
    return ps[0] if ps else ''


def flatten_prompt_material(text, mat='silver'):
    """Swap the Material paragraph of a flatten prompt between oxidized silver and clay grey, leaving the rest intact."""
    rep = flatten_material_para(mat)
    if not rep:
        return text
    parts = re.split(r'\n\s*\n', str(text or '').strip())
    for i, p in enumerate(parts):
        if p.strip().startswith('Material:'):
            parts[i] = rep
            break
    return '\n\n'.join(parts)


def clean_looks():
    out = []
    for k, lbl, _ in CLEAN_LOOKS:
        row = {'id': k, 'label': lbl, 'prompt': clean_prompt(k), 'default': clean_look_default(k)}
        if k == 'flatten':
            row['materials'] = {'silver': flatten_material_para('silver'), 'clay': flatten_material_para('clay')}
        out.append(row)
    return out


def clean_pieces(d):
    """POST /api/clean {action: 'pieces', image | higgsfield_id | (job, file)}: Claude (read-only) lists the object's
    main modular pieces as one line for the flatten parts sheet prompt. Free, takes a minute."""
    if d.get('job'):
        j = job(str(d.get('job')))
        if not j:
            raise ValueError('Object not found.')
        rel = object_image(j, d.get('file'))
        p = os.path.join(j['out_dir'], rel)
        with open(p, 'rb') as f:
            data = f.read(20 * 1024 * 1024 + 1)
        if len(data) > 20 * 1024 * 1024:
            raise ValueError('The image is over the 20 MB limit.')
        ext = os.path.splitext(p)[1].lower().lstrip('.').replace('jpeg', 'jpg')
    elif d.get('higgsfield_id'):
        src = HF['urls'].get(str(d['higgsfield_id']))
        if not src:
            raise ValueError('Pick the Higgsfield image again.')
        data = hf_fetch(src['url'])
        ext = src['url'].lower().split('?')[0].rsplit('.', 1)[-1].replace('jpeg', 'jpg')
    else:
        m = re.match(r'data:image/(png|jpeg|webp);base64,(.+)', str(d.get('image', '')), re.S)
        if not m:
            raise ValueError('The image must be PNG, JPG or WebP.')
        data = base64.b64decode(m.group(2))
        if len(data) > 20 * 1024 * 1024:
            raise ValueError('The image is over the 20 MB limit.')
        ext = m.group(1).replace('jpeg', 'jpg')
    ext = ext if ext in ('png', 'jpg', 'webp') else 'png'
    exe = tripo_agent.find_claude()
    if not exe:
        raise ValueError('Claude Code was not found on this computer.')
    tmp_dir = os.path.join(APP_DIR, 'tmp')
    os.makedirs(tmp_dir, exist_ok=True)
    tmp = os.path.join(tmp_dir, 'pieces_%s.%s' % (uuid.uuid4().hex[:10], ext))
    with open(tmp, 'wb') as f:
        f.write(data)
    try:
        out, _, _ = chat._claude(exe, FLATTEN_PIECES_PROMPT % tmp.replace('\\', '/'), '', FLATTEN_PIECES_SCHEMA,
                                 tmp_dir, None, lambda _s: None,
                                 {'effort': 'medium', 'disallow': notes_plan.READ_ONLY}, 300)
    except RuntimeError as e:
        raise ValueError(str(e))
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    line = ' '.join(str((out or {}).get('line') or '').split())
    if not line.startswith('Pieces of this object'):
        raise ValueError('Claude did not return a piece list starting with "Pieces of this object".')
    return {'line': line}


def clean_prompt_set(look, text):
    """The team's edit of a look's prompt (kept for next time); the default text or '' goes back to the file."""
    if look not in [x[0] for x in CLEAN_LOOKS]:
        raise ValueError('unknown look')
    text = str(text or '').strip()
    if len(text) > 4000:
        raise ValueError('The prompt is too long (4000 characters at most).')
    cp = dict(settings_get().get('clean_prompts') or {})
    if not text or text == clean_look_default(look):
        cp.pop(look, None)
    else:
        cp[look] = text
    settings_set(clean_prompts=cp)


def ben2_entry():
    """The free cut-out, first in the clean bar's list (app/ben2.py)."""
    st = ben2.status(prism_pipeline_dir())
    return {'id': 'ben2', 'label': 'Cut out (BEN2)', 'credits': 0, 'free': True, 'ready': st['ready'], 'size_mb': st['size_mb']}


def ben2_clean(d):
    """/api/clean with model ben2: the prop cut out on this computer (free; the pixels are kept). Also
    action ben2_status / ben2_download: the model file (212.6 MB, downloaded once after the user agreed)."""
    pd = prism_pipeline_dir()
    a = d.get('action')
    if a == 'ben2_status':
        return ben2.status(pd)
    if a == 'ben2_download':
        if not ben2.find(pd):
            ben2.start_download()
        return ben2.status(pd)
    model = ben2.find(pd)
    if not model:
        raise ValueError('The BEN2 model is not on this computer yet.')
    if d.get('higgsfield_id'):
        src = HF['urls'].get(str(d['higgsfield_id']))
        if not src:
            raise ValueError('Pick the Higgsfield image again.')
        data = hf_fetch(src['url'])
    else:
        m = re.match(r'data:image/(png|jpeg|webp);base64,(.+)', str(d.get('image', '')), re.S)
        if not m:
            raise ValueError('The image must be PNG, JPG or WebP.')
        data = base64.b64decode(m.group(2))
        if len(data) > 20 * 1024 * 1024:
            raise ValueError('The image is over the 20 MB limit.')
    try:
        png, info = ben2.cut(data, model)
    except ValueError:
        raise
    except Exception as e:  # noqa: BLE001  onnxruntime / image errors: said in the clean bar
        raise ValueError('BEN2 could not cut it out: %s' % str(e)[:200])
    return {'image': 'data:image/png;base64,' + base64.b64encode(png).decode(), 'model': 'ben2', 'label': 'BEN2 cut-out',
            'credits': 0, 'job': None, 'seconds': info['seconds'], 'device': ben2.device(model)}


def clean_image(d):
    """action price: the credits of each model (cached a while). action make: the clean image as a data URL.
    model ben2 (and action ben2_*): the free cut-out on this computer, also without Higgsfield."""
    if d.get('model') == 'ben2' or str(d.get('action') or '').startswith('ben2'):
        return ben2_clean(d)
    if d.get('action') == 'looks':
        return {'looks': clean_looks()}
    if d.get('action') == 'pieces':
        return clean_pieces(d)
    if d.get('action') == 'prompt':                      # save a look's edited prompt, or reset it ('' = the default)
        clean_prompt_set(d.get('look'), d.get('prompt'))
        return {'looks': clean_looks()}
    if not higgsfield_mcp.connected():
        if d.get('action') == 'price':                   # without Higgsfield the free cut-out is still there
            return {'models': [ben2_entry()], 'default': 'ben2', 'looks': clean_looks()}
        raise ValueError('Connect Higgsfield first (setup screen, or "Pick from Higgsfield").')
    models = {m[0]: m for m in CLEAN_MODELS}
    if d.get('action') == 'price':
        out = [ben2_entry()]
        for mid, label, params in CLEAN_MODELS:
            c = CLEAN_PRICES.get(mid)
            if not c or time.time() - c[1] > 1800:
                try:
                    CLEAN_PRICES[mid] = (higgsfield_mcp.estimate(mid, params), time.time())
                except higgsfield_mcp.HfError:
                    CLEAN_PRICES[mid] = (None, time.time())
            out.append({'id': mid, 'label': label, 'credits': CLEAN_PRICES[mid][0]})
        return {'models': out, 'default': 'ben2', 'looks': clean_looks()}   # the free cut-out first; the redraw models after it
    model = d.get('model') if d.get('model') in models else CLEAN_MODELS[0][0]
    look = d.get('look') if d.get('look') in [x[0] for x in CLEAN_LOOKS] else 'white'
    if d.get('prompt') is not None:
        clean_prompt_set(look, d.get('prompt'))           # the edited prompt is kept for this look
    prompt = clean_prompt(look)
    if not (CLEAN_PRICES.get(model) or (None,))[0]:        # what it costs, for the object's paid jobs
        try:
            CLEAN_PRICES[model] = (higgsfield_mcp.estimate(model, models[model][2]), time.time())
        except higgsfield_mcp.HfError:
            pass
    try:
        if d.get('higgsfield_id'):                       # already on Higgsfield: its own id is the reference
            src = HF['urls'].get(str(d['higgsfield_id']))
            if not src:
                raise ValueError('Pick the Higgsfield image again.')
            ref = src['id']
        else:
            m = re.match(r'data:image/(png|jpeg|webp);base64,(.+)', str(d.get('image', '')), re.S)
            if not m:
                raise ValueError('The image must be PNG, JPG or WebP.')
            data = base64.b64decode(m.group(2))
            if len(data) > 20 * 1024 * 1024:
                raise ValueError('The image is over the 20 MB limit.')
            ref = higgsfield_mcp.upload_image(data, m.group(1))
        jid = higgsfield_mcp.generate(model, models[model][2], ref, prompt)
        url = higgsfield_mcp.wait(jid)
        img = hf_fetch(url)
    except higgsfield_mcp.HfError as e:
        raise ValueError(str(e))
    finally:
        credits.WAKE.set()                               # the Higgsfield balance in the top bar moves
    ext = url.lower().rsplit('.', 1)[-1].replace('jpg', 'jpeg')
    return {'image': 'data:image/%s;base64,%s' % (ext if ext in ('png', 'jpeg', 'webp') else 'png', base64.b64encode(img).decode()),
            'model': model, 'label': models[model][1] + {'white': '', 'clay': ' · clay render', 'flatten': ' · flatten'}.get(look, ''),
            'credits': (CLEAN_PRICES.get(model) or (None,))[0], 'job': jid, 'look': look}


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
        try:
            data = hf_fetch(i['thumb'])
        except (OSError, ValueError):              # a guessed small version that is not there: the image itself
            if i['thumb'] == i['url']:
                raise
            data = hf_fetch(i['url'])
        with open(path, 'wb') as f:
            f.write(data)
    with open(path, 'rb') as f:
        return f.read(), {'png': 'image/png', 'webp': 'image/webp'}.get(ext, 'image/jpeg')


# ------------------------------------------------------------------ http
# ------------------------------------------------------------------ update check
# A new version is announced by a small latest.json ({"version", "file", "sha256", "notes", "page"}) that
# setup/build_setup.ps1 writes next to the Setup exe (and into -PublishTo <folder>). Where to look: settings
# "update_source" (a folder, or an https link to latest.json), else <Prism project>/00_Pipeline/MenaProp on the
# team's shared drive. For a folder source in the installed app, MenaProp copies the Setup exe locally, verifies
# sha256 when given, starts Setup --auto-update <pid> detached and exits; Setup replaces the files and restarts it.
UPDATE = {'t': 0, 'data': {'available': False}, 'busy': False,
          'auto': None, 'postponed': False, 'result': None, 'timer': None, 'started': time.time()}
UPDATE_LOCK = threading.Lock()
UPDATE_AUTO_DELAY = 10
UPDATE_AUTO_WINDOW = 180
UPDATE_QUIT_DELAY = 1.5


def _quit():
    os._exit(0)


def _update_busy():
    """Reason the app cannot restart for an update right now, or '' when idle."""
    with LOCK:
        if any(j.get('status') in ('queued', 'tripo', 'pipeline') for j in JOBS):
            return 'A job is running or queued. Wait for it to finish before updating.'
    if CHAT_BUSY or MASTER.get('busy'):
        return 'Claude is replying in a chat. Wait for the reply to finish before updating.'
    if UNITY_BUSY or EXPORT_BUSY:
        return 'An export is running. Wait for it to finish before updating.'
    return ''


def update_result_load():
    """Read and remove the outcome written by MenaProp-Setup.exe --auto-update on the previous run."""
    p = os.path.join(APP_DIR, 'update_result.json')
    if not os.path.isfile(p):
        return
    try:
        with open(p, encoding='utf-8') as f:
            r = json.load(f)
        if isinstance(r, dict):
            UPDATE['result'] = {
                'ok': bool(r.get('ok')),
                'version': str(r.get('version') or '')[:20],
                'error': str(r.get('error') or '')[:300],
                't': int(r.get('t') or 0),
            }
    except (OSError, ValueError):
        pass
    try:
        os.remove(p)
    except OSError:
        pass


def update_public():
    out = dict(UPDATE['data'] or {'available': False})
    out['auto'] = dict(UPDATE['auto']) if UPDATE.get('auto') else None
    out['result'] = dict(UPDATE['result']) if UPDATE.get('result') else None
    return out


def _auto_cancel():
    t = UPDATE.get('timer')
    if t:
        t.cancel()
    UPDATE['timer'] = None
    UPDATE['auto'] = None


def update_postpone():
    with UPDATE_LOCK:
        UPDATE['postponed'] = True
        _auto_cancel()


def update_auto_fire():
    with UPDATE_LOCK:
        auto = UPDATE.get('auto')
        UPDATE['timer'] = None
        if not auto or UPDATE.get('postponed'):
            UPDATE['auto'] = None
            return
        if not settings_get().get('auto_update', True) or _update_busy():
            UPDATE['auto'] = None
            return
        UPDATE['auto'] = None
        UPDATE['postponed'] = True                  # only fire once per run (and stop retrying if install fails)
    try:
        update_install()
    except Exception:  # noqa: BLE001  drive gone, bad hash, busy: stay open
        pass


def update_auto_maybe():
    """Start the 10 s auto-update countdown shortly after launch when a newer folder release is ready and idle."""
    with UPDATE_LOCK:
        if UPDATE.get('auto'):
            if _update_busy() or UPDATE.get('postponed') or not settings_get().get('auto_update', True):
                _auto_cancel()
            return
        if not FROZEN or UPDATE.get('postponed') or not settings_get().get('auto_update', True):
            return
        if time.time() - UPDATE.get('started', 0) > UPDATE_AUTO_WINDOW:
            return
        d = UPDATE.get('data') or {}
        src = str(d.get('source') or '')
        if not d.get('available') or not d.get('file') or not src or re.match(r'[a-z]+://', src.lower()) or not os.path.isdir(src):
            return
        res = UPDATE.get('result')
        if res and not res.get('ok') and res.get('version') == d.get('latest'):
            return                                  # the last try to install this version failed: do not loop
        if _update_busy():
            return
        UPDATE['auto'] = {'version': d['latest'], 'at': time.time() + UPDATE_AUTO_DELAY}
        t = threading.Timer(UPDATE_AUTO_DELAY, update_auto_fire)
        t.daemon = True
        UPDATE['timer'] = t
        t.start()


def ver_key(v):
    m = re.match(r'(\d+)\.(\d+)\.(\d+)', str(v or ''))
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def update_source():
    s = settings_get()
    if s.get('update_source'):
        return str(s['update_source'])
    return os.path.join(os.path.dirname(s['prism_project']), 'MenaProp') if s.get('prism_project') else None


def update_read():
    src = update_source()
    data = {'available': False, 'source': src}
    try:
        if not src:
            return data
        if src.lower().startswith('https://'):
            import urllib.request
            with urllib.request.urlopen(urllib.request.Request(src, headers={'User-Agent': 'MenaProp'}), timeout=8) as r:
                d = json.loads(r.read(65536).decode('utf-8-sig'))
        elif re.match(r'[a-z]+://', src.lower()):
            raise ValueError('only a folder or an https link')
        else:
            with open(os.path.join(src, 'latest.json'), encoding='utf-8-sig') as f:
                d = json.loads(f.read(65536))
        latest = str(d.get('version') or '')[:20]
        page = str(d.get('page') or '')
        sha = str(d.get('sha256') or '').strip().lower()[:128]
        data.update(latest=latest, available=ver_key(latest) > ver_key(VERSION), notes=str(d.get('notes') or '')[:300],
                    file=os.path.basename(str(d.get('file') or ''))[:120], sha256=sha,
                    page=page if page.lower().startswith('https://') else '')
    except Exception as e:  # noqa: BLE001  no drive, no file, bad JSON: simply no update is shown
        data['error'] = str(e)[:200]
    finally:
        UPDATE.update(t=time.time(), data=data, busy=False)
    update_auto_maybe()
    return data


def update_watch():
    """At start, without the page (2026-12-07): read the release folder once, so the auto-update countdown starts even
    when the page itself cannot run (0.33.5: one missing "async" stopped app.js, and with it every /api/state that
    used to start the check). The countdown fires on its own (update_auto_fire), also with no window open."""
    time.sleep(5)
    if not UPDATE['busy']:
        UPDATE['busy'] = True
        update_read()


def update_check(force=False):
    """The last answer; reads again in the background once an hour (a shared drive can be slow or away)."""
    if not UPDATE['busy'] and (force or time.time() - UPDATE['t'] > 3600):
        UPDATE['busy'] = True
        threading.Thread(target=update_read, daemon=True).start()
    update_auto_maybe()
    return update_public()


# ------------------------------------------------------------------ What's new (app/whatsnew.json)
WHATSNEW_BASE = '0.25.2'        # the last version without "What's new": a computer that never saw it starts from here


def whatsnew_load():
    """The versions and their tips from whatsnew.json (shipped with the app), cleaned; [] when it is missing or broken."""
    try:
        with open(os.path.join(RES, 'whatsnew.json'), encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    out = []
    for v in (d.get('versions') if isinstance(d, dict) else None) or []:
        if not isinstance(v, dict) or not re.fullmatch(r'\d+\.\d+\.\d+', str(v.get('version') or '')):
            continue
        tips = []
        for t in v.get('tips') or []:
            if isinstance(t, dict) and t.get('title'):
                tips.append({k: str(t.get(k) or '')[:400] for k in ('title', 'text', 'target', 'how')})
        if tips:
            out.append({'version': v['version'], 'tips': tips})
    out.sort(key=lambda v: ver_key(v['version']), reverse=True)
    return out


def whatsnew_public():
    seen = str(settings_get().get('whatsnew_seen') or WHATSNEW_BASE)
    vs = whatsnew_load()
    now = ver_key(VERSION)
    return {'current': VERSION, 'seen': seen, 'versions': [v for v in vs if ver_key(v['version']) <= now],
            'unseen': [v['version'] for v in vs if ver_key(seen) < ver_key(v['version']) <= now]}


def whatsnew_act(d):
    if d.get('action') == 'seen' and ver_key(VERSION) > ver_key(settings_get().get('whatsnew_seen') or WHATSNEW_BASE):
        settings_set(whatsnew_seen=VERSION)
    return whatsnew_public()


def update_prepare():
    """Copy the new version's Setup exe from the shared folder into local downloads and verify its sha256."""
    if not FROZEN:
        raise ValueError('Updating works in the installed app.')
    d = UPDATE['data'] or {}
    if not d.get('available'):
        raise ValueError('No newer version is available.')
    src = str(d.get('source') or '')
    if re.match(r'[a-z]+://', src.lower()):
        raise ValueError('This update is on a web page; open the page to download it.')
    why = _update_busy()
    if why:
        raise ValueError(why)
    if not src or not os.path.isdir(src):
        raise ValueError('The update folder is not reachable.')
    fname = os.path.basename(str(d.get('file') or ''))
    if not fname:
        raise ValueError('latest.json does not name the installer file.')
    src_file = os.path.join(src, fname)
    if not os.path.isfile(src_file):
        raise ValueError('The installer file is not in the update folder: %s' % fname)
    dl_dir = os.path.join(os.path.dirname(APP_DIR), 'downloads')
    os.makedirs(dl_dir, exist_ok=True)
    dst = os.path.join(dl_dir, fname)
    part = dst + '.part'
    h = hashlib.sha256()
    try:
        with open(src_file, 'rb') as fin, open(part, 'wb') as fout:
            while True:
                chunk = fin.read(1024 * 1024)
                if not chunk:
                    break
                fout.write(chunk)
                h.update(chunk)
        os.replace(part, dst)
    except OSError as e:
        try:
            if os.path.exists(part):
                os.remove(part)
        except OSError:
            pass
        raise ValueError('Could not copy the new version: %s' % e)
    want = str(d.get('sha256') or '').strip().lower()
    if want and h.hexdigest().lower() != want:
        try:
            os.remove(dst)
        except OSError:
            pass
        raise ValueError("The new version's file is not the one latest.json describes; nothing was run.")
    return dst


def update_install():
    """Prepare the Setup exe, start it detached in --auto-update mode, and exit shortly after answering HTTP."""
    with UPDATE_LOCK:
        exe = update_prepare()
        ver = (UPDATE['data'] or {}).get('latest') or ''
        _auto_cancel()
        flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
        subprocess.Popen([exe, '--auto-update', str(os.getpid())], cwd=os.path.dirname(exe),
                         creationflags=flags, close_fds=True)
        t = threading.Timer(UPDATE_QUIT_DELAY, _quit)
        t.daemon = True
        t.start()
        return {'ok': True, 'version': ver}


def update_open():
    d = UPDATE['data'] or {}
    src = d.get('source') or ''
    if d.get('page'):
        webbrowser.open(d['page'])
    elif src and not re.match(r'[a-z]+://', src.lower()) and os.path.isdir(src):
        os.startfile(src)                                # noqa: S606  the folder that holds the release zip
    else:
        raise ValueError('The place of the new version cannot be opened: %s' % (src or 'not set'))


def update_set(src):
    src = str(src or '').strip().strip('"')
    if src and not (src.lower().startswith('https://') or os.path.isdir(src)):
        raise ValueError('Give a folder that exists, or an https link to latest.json.')
    settings_set(update_source=src or None)
    UPDATE.update(t=0)
    return update_check(force=True)


# ------------------------------------------------------------------ first run: the tool checklist
# settings.json: 'onboarded' (the first-run screen was finished) and 'setup_later' (optional rows put off).
# Someone who already has objects and never saw the screen is not sent to it; "/?setup=1" opens it any time.
def setup_needed():
    s = settings_get()
    return not s.get('onboarded') and not ('onboarded' not in s and JOBS)


def setup_state(recheck=False):
    s = settings_get()
    if recheck:
        machine.write_config(ROOT)
        machine.refresh_slow(force=True)
        UNITY_CACHE['data'] = None
    data = machine.checklist(ROOT, hunyuan3d.configured(), unity_status(), higgsfield_mcp.connected(),
                             s.get('setup_later') or [], s.get('prism_project') or '')
    data.update(version=VERSION, onboarded=bool(s.get('onboarded')))
    return data


def prism_choices():
    """Prism projects to offer: the ones Prism opened lately on this computer and the ones found on the drives
    (a new user has not opened the team's project in Prism yet). [{path, name, where}]"""
    seen, out = set(), []
    recent = (prism_projects(force=True) or {}).get('projects') or []
    for p in [x.get('config') if isinstance(x, dict) else x for x in recent] + machine.find_prism_projects():
        f = machine.prism_project_file(p)
        if f and os.path.normcase(f) not in seen:
            seen.add(os.path.normcase(f))
            root = os.path.dirname(os.path.dirname(f))
            out.append({'path': f, 'name': os.path.basename(root), 'where': os.path.dirname(root)})
    return out


def prism_project_set(path):
    """Use this Prism project (its pipeline.json, its folder or its 00_Pipeline folder) for the library and publishing."""
    f = machine.prism_project_file(path)
    if not f:
        raise ValueError('That is not a Prism project: pick the project folder (the one with 00_Pipeline in it) or its pipeline.json.')
    settings_set(prism_project=f)
    PRISM_CACHE['data'] = None
    prism_library(project=f)
    return f


def setup_act(d, port):
    a = str(d.get('id') or '')
    if a == 'recheck':
        return setup_state(recheck=True)
    if a.startswith('link:') and a[5:] in machine.LINKS:
        webbrowser.open(machine.LINKS[a[5:]])
    elif a.startswith('locate:'):
        machine.locate(a[7:], d.get('value'))
        return setup_state(recheck=True)
    elif a.startswith('later:') and a[6:] in ('prism', 'unity', 'higgsfield', 'zbrush'):
        settings_set(setup_later=sorted(set(settings_get().get('setup_later') or []) | {a[6:]}))
    elif a == 'install:magick':
        machine.install_magick()
    elif a == 'install:blender':
        machine.install_blender(ROOT)
    elif a == 'install:prism':                  # a newer Prism: its official installer, signature checked, opened
        machine.install_prism()
    elif a == 'prism-update-check':
        machine.prism_update_state(force=True)
    elif a == 'claude-login':
        machine.claude_login()
    elif a == 'tripo-connect':
        machine.tripo_connect()
    elif a == 'hunyuan-key':
        key = str(d.get('value') or '').strip()
        if not re.fullmatch(r'[!-~]{16,300}', key):
            raise ValueError('That does not look like a key.')
        cfg = dict(hunyuan3d.settings(), api_key=key)
        os.makedirs(APP_DIR, exist_ok=True)
        with open(hunyuan3d.CONFIG, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, indent=1)
    elif a == 'unity-pick':
        if not str(d.get('value') or '').strip():
            raise ValueError('Pick the folder that holds Assets and ProjectSettings.')
        unity_set(d.get('value'))
    elif a == 'higgsfield':
        # the sign-in page opens in the browser; the link also comes back, to copy when no browser opened
        url = higgsfield_mcp.connect_url(port)
        webbrowser.open(url)
        return dict(setup_state(), link={'tool': 'higgsfield', 'url': url})
    elif a == 'prism-projects':                 # the choices for "Pick project…": Prism's recent ones + the drives
        return dict(setup_state(), prism_choices=prism_choices())
    elif a == 'prism-set':
        prism_project_set(d.get('value'))
        return setup_state(recheck=True)
    elif a == 'done':
        settings_set(onboarded=True)
    else:
        raise ValueError('unknown setup action')
    return setup_state()


# ------------------------------------------------------------------ shared drive: objects and chats on every computer
# See app/shared.py. A background loop pushes what changed here and brings in what changed elsewhere; the newer
# record of an object wins. Objects that came from another computer are "partial" (no heavy working files).
SHARE = {'on': False, 'error': '', 'dir': '', 'count': 0, 'pushed': {}, 'seen': {}, 'remote_upd': {}, 'busy': {}, 'want': {}, 't': 0}
SHARE_WAKE = threading.Event()
PARTIAL_MSG = ('The working files of this object are on %s. Here you can read and continue the chat, look at the result, '
               'send it to Prism or export it. To change it here, use "Work on it here" in its menu.')


def share_dir(j):
    """The object's folder on the shared drive, or '' when sharing is off / away."""
    return os.path.join(SHARE['dir'], j['id']) if SHARE['on'] and SHARE['dir'] else ''


def away(j):
    """True when this object's home (the computer with its working files) is another computer."""
    return bool(j.get('home')) and j['home'] != shared.me()


def partial_guard(j):
    if away(j):
        raise ValueError(PARTIAL_MSG % j['home'])


# ---- backup of the working files on the drive (2026-12-06, "B"): the computer that has an object mirrors its whole
# working folder into <object>/full on the drive after every change (not while it runs), one object at a time, at most
# every 2 minutes per object. Another computer then takes the object from there, also when the home computer is off.
BACKUP = {'busy': None, 'last': {}, 'info': {}, 'thumbs': set()}
BACKUP_EVERY = 120


def backup_due(j, sdir):
    info = shared.backup_info(sdir) or {}
    BACKUP['info'][j['id']] = info
    if BACKUP['busy'] or info.get('running') and time.time() - (info.get('t') or 0) < 3600:
        return False
    if j['id'] not in BACKUP['thumbs'] and info.get('complete'):      # versions kept before they had small pictures
        BACKUP['thumbs'].add(j['id'])
        if thumbs_missing(j):
            return True
    return info.get('upd') != j.get('updated') and time.time() - BACKUP['last'].get(j['id'], 0) > BACKUP_EVERY


def backup_run(j, sdir, upd):
    jid = j['id']
    try:
        thumbs_fill(j)
        n, size = shared.backup(j, sdir, upd)
        BACKUP['info'][jid] = shared.backup_info(sdir) or {}
    except OSError as e:
        BACKUP['info'][jid] = {'error': str(e)[:200], 't': time.time()}
    finally:
        BACKUP['busy'] = None
        BACKUP['last'][jid] = time.time()


def backup_public(j):
    """What the app shows about the object's backup on the drive."""
    i = BACKUP['info'].get(j['id']) or {}
    if not SHARE['on'] or away(j):
        return None
    if BACKUP['busy'] == j['id'] or i.get('running'):
        return {'state': 'running'}
    if i.get('error'):
        return {'state': 'error', 'error': i['error']}
    if i.get('complete'):
        return {'state': 'ok' if i.get('upd') == j.get('updated') else 'behind', 't': int((i.get('t') or 0) * 1000),
                'files': i.get('files'), 'bytes': i.get('bytes')}
    return {'state': 'none'}


def cloud_share(j):
    """POST /api/jobs/<id>/cloud: put this object in the cloud (the project drive): its record, chat and results, then
    its working files as a backup. The team's computers see it. Turns the drive on when it was off."""
    if j.get('cloud') or away(j):
        return {'ok': True, 'already': True}
    s = settings_get()
    if not s.get('share'):
        why = shared.available(dict(s, share=True))
        if why:
            raise ValueError(why if why != 'off' else 'Pick a Prism project first.')
        settings_set(share=True)
    if j['id'] in set(s.get('share_hidden') or []):
        settings_set(share_hidden=[x for x in s.get('share_hidden') or [] if x != j['id']])
    update(j, cloud=True)
    log(j, 'Put in the cloud (the project drive): the team sees it, its working files are backed up there')
    SHARE_WAKE.set()
    return {'ok': True}


# ---- "Work on it here": what comes from the backup is the user's choice (2026-12-08). The page first asks for the plan
# (what there is and how big), shows it, and only its "Bring it here" starts the copy; until the copy is whole the object
# stays where it is, so stopping it or a lost drive changes nothing.
TAKING = {}                      # object id -> {'done', 'total' (bytes), 'stop'} while its files are being copied here


def takeover_check(j):
    sdir = share_dir(j)
    if not sdir:
        raise ValueError('Turn on "Share on the project drive" first.')
    if not away(j):
        raise ValueError('The working files of this object are already on this computer.')
    b = shared.busy_elsewhere(sdir)
    if b:
        raise ValueError('This object is in use on %s right now (%s). Ask again when it is done.' % (b['who'], b['what']))
    info = shared.backup_info(sdir) or {}
    return sdir, info if info.get('complete') and os.path.isdir(os.path.join(sdir, 'full')) else None


def takeover_plan(j):
    """What "Work on it here" can bring, for the dialog; nothing is copied. 'store': bytes by stored file, so the page
    counts a file that several chosen versions share once."""
    sdir, info = takeover_check(j)
    if not info:
        return {'backup': False, 'home': j['home']}
    plan = shared.bring_plan(sdir, j['out_dir'], j['name'])
    out = {'backup': True, 'home': j['home'], 'from': info.get('from'), 't': int((info.get('t') or 0) * 1000),
           'object': sum(plan['object'].values()), 'painter': sum(plan['painter'].values()) if plan['painter'] else None,
           'versions': []}
    for v in plan['versions']:
        rel = versions.thumb_rel(v)
        there = rel and (os.path.isfile(os.path.join(j['out_dir'], rel)) or shared.on_drive(sdir, rel))
        out['versions'].append(dict({k: v[k] for k in ('n', 't', 'label', 'by', 'pinned')}, thumb=bool(there),
                                    files={os.path.basename(r): n for r, n in v['files'].items()}))
    return out


def takeover_thumb(j, n):
    """The small picture of version n of an object that is elsewhere -> its place in this computer's folder. From the
    drive; one that was never made is made from the version's own render there and kept beside the version."""
    sdir = share_dir(j)
    base = os.path.join(sdir, 'full') if sdir else ''
    v = next((x for x in versions.load(base) if x['n'] == n), None) if base else None
    rel = versions.thumb_rel(v) if v else None
    if not rel:
        raise ValueError('There is no version v%03d.' % n)
    here, there = os.path.join(j['out_dir'], rel), os.path.join(base, rel)
    if os.path.isfile(here):
        return rel
    try:
        if os.path.isfile(there):
            shared._copy_newer(there, here)
        else:
            h = (v.get('blobs') or {}).get('persp.png')
            src = versions.blob_path(base, h, 'persp.png') if h else ''
            if not os.path.isfile(src):
                return None
            if versions.has_parts(v):            # its glass is not in this render: only for now, its home makes the real one
                rel = 'versions/thumbs/plain_%s.jpg' % h
                here = os.path.join(j['out_dir'], rel)
                if not os.path.isfile(here):
                    versions.thumb_save(src, here)
            else:
                versions.thumb_save(src, here)
                shared._copy_newer(here, there)
    except (OSError, ValueError, ImportError):
        return None
    return rel if os.path.isfile(here) else None


def takeover_from_backup(j, sdir, info, pick=None, painter=False):
    t = TAKING[j['id']]

    def step(done):
        t['done'] = done
        if t['stop']:
            raise shared.Stopped()
    try:
        shared.set_busy(sdir, 'taking over')
        n = shared.bring(sdir, j['out_dir'], j['name'], pick, painter, step)
        if (shared.backup_info(sdir) or {}).get('t') != info.get('t'):
            raise OSError('%s changed it meanwhile; bring it again in a minute.' % (info.get('from') or j.get('home')))
        old = j.get('home')
        vs = versions.load(j['out_dir'])
        update(j, home=shared.me(), takeover=None, versions_n=vs[-1]['n'] if vs else None)
        when = time.strftime('%d %b %H:%M', time.localtime(info.get('t') or 0))
        left = sum(1 for v in vs if versions.missing(j['out_dir'], v))
        log(j, 'Taken from the backup on the drive (%d files, backed up %s on %s)' % (n, when, info.get('from') or old))
        chat_note(j, 'This object is on this computer now, from its backup on the drive (made %s on %s).%s' % (
            when, info.get('from') or old, ' %d of its %d versions stayed on the drive: History brings one when you need it.' % (left, len(vs)) if left else ''))
    except shared.Stopped:
        update(j, takeover=None)
        log(j, 'Bringing it here was stopped: it stays on %s' % j.get('home'))
    except OSError as e:
        update(j, takeover=None)
        chat_note(j, 'Taking the object from the backup failed: %s' % str(e)[:200])
    finally:
        TAKING.pop(j['id'], None)
        shared.clear_busy(sdir)
        SHARE_WAKE.set()


def takeover_ask(j, pick=None, painter=False):
    """The working files come from the object's backup on the drive when there is a complete one (the home computer need
    not be on): the object, the versions in pick (None: the newest) and, when wanted, its Painter project. Without a
    backup, the home computer is asked to hand them over."""
    if j['id'] in TAKING:
        raise ValueError('It is being brought here already.')
    if pick is not None and (not isinstance(pick, list) or not all(type(n) is int for n in pick)):
        raise ValueError('Which versions?')
    sdir, info = takeover_check(j)
    if info:
        total = sum(shared.bring_list(shared.bring_plan(sdir, j['out_dir'], j['name']), pick, painter).values())
        TAKING[j['id']] = {'done': 0, 'total': total, 'stop': False}
        update(j, takeover={'from': 'backup', 't': now_ms()})
        threading.Thread(target=takeover_from_backup, args=(j, sdir, info, pick, painter), daemon=True).start()
        return 'Taking it from its backup on the drive (%.0f MB).' % (total / 1e6)
    shared.ask(sdir)
    SHARE['want'][j['id']] = shared.me()
    SHARE_WAKE.set()
    return 'No backup on the drive yet: asked %s. It hands the object over as soon as MenaProp is open there.' % j['home']


def takeover_act(j, d):
    """POST /api/jobs/<id>/takeover {action: plan | thumb {n} | stop | bring {versions: [n], painter}}."""
    a = d.get('action') or 'bring'
    if a == 'plan':
        return takeover_plan(j)
    if a == 'thumb':
        return {'file': takeover_thumb(j, int(d.get('n') or 0))}
    if a == 'stop':
        if j['id'] in TAKING:
            TAKING[j['id']]['stop'] = True
        elif share_dir(j):
            shared.unask(share_dir(j))                   # the question to the home computer is taken back
            SHARE['want'].pop(j['id'], None)
        return {'ok': True}
    if a != 'bring':
        raise ValueError('unknown action')
    return {'ok': True, 'note': takeover_ask(j, d.get('versions'), bool(d.get('painter')))}


def share_local_dir(name):
    cfg = config()
    out = os.path.join(cfg['runs'], name + '_tripo')
    n = 2
    while os.path.exists(out) or any(x.get('out_dir') == out for x in JOBS):
        out = os.path.join(cfg['runs'], '%s_tripo_%d' % (name, n)); n += 1
    return out


def share_take(j, rec, sdir, new):
    """Put a record from the drive into job j (a new partial object, or an update of one we already have)."""
    running = rec.get('status') in ('queued', 'tripo', 'pipeline', 'waiting')
    keep = ('chat', 'chat_session', 'chat_rev', 'threads', 'chat_usage', 'chat_model', 'chat_effort', 'chat_mode', 'chat_billing', 'prism', 'costs', 'material')
    src = shared.from_record(rec, j['out_dir'])
    for k in keep:
        if k in src:
            j[k] = src[k]
    j['home'] = rec.get('home') or rec.get('writer') or '?'
    if new or away(j):
        for k in ('settings', 'summary', 'error', 'finished', 'image', 'provider', 'prism_asset', 'tripo', 'hunyuan', 'log', 'edit'):
            if k in src:                     # edit: what was changed by hand there, e.g. the sculpts its HD must follow
                j[k] = src[k]
        j['nomad'] = None                    # what this computer sent to Nomad is an older low by now
        shared.pull_files(sdir, j['out_dir'])
        has = os.path.isfile(os.path.join(j['out_dir'], '%s_low.fbx' % j['name']))
        j['status'] = ('done' if has else 'canceled') if running else rec.get('status') or 'done'
        j['step'] = 'Running on %s' % rec.get('writer', '?') if running else rec.get('step') or ''
    j['updated'] = rec.get('updated') or now_ms()


def share_sync():
    s = settings_get()
    why = shared.available(s)
    SHARE.update(on=why == '', error='' if why in ('', 'off') else why, dir=shared.root(s) if why == '' else '', t=time.time())
    if why:
        SHARE.update(busy={}, count=0)
        return
    sroot = SHARE['dir']
    os.makedirs(sroot, exist_ok=True)
    hidden = set(s.get('share_hidden') or [])
    remote = shared.listing(sroot)
    tomb = share_tombs(sroot)                          # deleted on some computer: gone here too
    changed = False
    with LOCK:
        gone = [j for j in JOBS if j['id'] in tomb and j['status'] not in ('queued', 'tripo', 'pipeline')]
        for j in gone:
            JOBS.remove(j)
    if gone:
        save_jobs()
    for jid, sdir in remote.items():                   # ---- what changed on the drive
        if jid in tomb:
            continue
        try:
            mt = os.path.getmtime(os.path.join(sdir, 'object.json'))
        except OSError:
            continue
        if SHARE['seen'].get(jid) == mt:
            continue
        rec = shared.read(sdir)
        if not rec or rec['id'] != jid:
            continue
        SHARE['seen'][jid] = mt
        SHARE['remote_upd'][jid] = rec.get('updated') or 0
        if jid in hidden:
            continue
        with LOCK:
            j = job(jid)
            if j is None:
                name = str(rec.get('name') or '')
                if not re.fullmatch(r'[A-Za-z0-9_]{1,60}', name):
                    continue
                out = share_local_dir(name)
                os.makedirs(out, exist_ok=True)
                j = {'id': jid, 'name': name, 'mode': rec.get('mode') or 'tripo', 'created': rec.get('created') or now_ms(),
                     'out_dir': out, 'log': [], 'tripo': {}, 'settings': {}, 'cloud': True}
                share_take(j, rec, sdir, True)
                JOBS.insert(0, j)
                JOBS.sort(key=lambda x: -(x.get('created') or 0))
                SHARE['pushed'][jid] = j['updated']
                changed = True
            elif (rec.get('updated') or 0) > (j.get('updated') or 0) and rec.get('writer') != shared.me() \
                    and j['status'] not in ('queued', 'tripo', 'pipeline') and jid not in CHAT_BUSY:
                share_take(j, rec, sdir, False)
                SHARE['pushed'][jid] = j['updated']
                changed = True
    if changed:
        save_jobs()
    busy = {}
    with LOCK:
        local = list(JOBS)
    for j in local:                                    # ---- what changed here
        jid, sdir = j['id'], os.path.join(sroot, j['id'])
        if jid in hidden:
            continue
        # only objects that are in the cloud: shared by a click on their cloud symbol, already on the drive (shared
        # before 0.25), or made on another computer. The rest stay on this computer only (2026-12-06).
        if jid in remote and not j.get('cloud'):
            j['cloud'] = True
        if not j.get('cloud') and not away(j):
            continue
        working = j['status'] in ('queued', 'tripo', 'pipeline') or jid in CHAT_BUSY
        try:
            if working:
                shared.set_busy(sdir, 'chat' if jid in CHAT_BUSY else 'job')
            elif jid in remote and jid not in TAKING:
                shared.clear_busy(sdir)
                b = shared.busy_elsewhere(sdir)
                if b:
                    busy[jid] = b
            j.setdefault('home', shared.me())             # an object made here: this computer has its working files
            if jid in remote and not working:
                w, h = shared.want(sdir), shared.handover(sdir)
                if w and w.get('who') and w['who'] != shared.me() and not away(j):
                    # someone asked for it: put the working files on the drive and name them the new home
                    shared.set_busy(sdir, 'handing over')
                    n, size = shared.hand_over(j, sdir, w['who'])
                    update(j, home=w['who'])
                    log(j, 'Handed over to %s (%d files, %.0f MB)' % (w['who'], n, size / 1e6))
                    chat_note(j, 'Handed over to %s: the working files are there now.' % w['who'])
                    shared.clear_busy(sdir)
                elif h and h.get('to') == shared.me() and j.get('home') == shared.me():
                    n = shared.bring(sdir, j['out_dir'], j['name'])       # it is ours now: bring the working files in
                    log(j, 'Taken over from %s (%d files)' % (h.get('from'), n))
                    chat_note(j, 'This object is on this computer now (from %s).' % h.get('from'))
                    update(j, takeover=None)
                SHARE['want'][jid] = (shared.want(sdir) or {}).get('who')
            # backup of the working files: after a change, not while it runs, one object at a time
            if jid in remote and not working and not away(j) and backup_due(j, sdir) and not j.get('takeover'):
                BACKUP['busy'] = jid
                threading.Thread(target=backup_run, args=(j, sdir, j.get('updated')), daemon=True).start()
            upd = j.get('updated') or 0
            if SHARE['pushed'].get(jid) != upd and upd >= SHARE['remote_upd'].get(jid, 0) and not (away(j) and jid not in remote):
                with LOCK:
                    snap = json.loads(json.dumps(j))
                shared.push(snap, sroot)
                if not working:
                    for t in threads_of(j):                   # every conversation's Claude memory travels along
                        shared.session_out(t['session'], sdir)
                SHARE['pushed'][jid] = upd
                SHARE['remote_upd'][jid] = upd
                try:
                    SHARE['seen'][jid] = os.path.getmtime(os.path.join(sdir, 'object.json'))
                except OSError:
                    pass
        except OSError as e:
            SHARE['error'] = 'The shared drive did not take a file: %s' % str(e)[:160]
    SHARE.update(busy=busy, count=len(shared.listing(sroot)))


def share_loop():
    while True:
        try:
            share_sync()
        except Exception as e:  # noqa: BLE001  a drive that went away must never stop the app
            SHARE['error'] = str(e)[:200]
        SHARE_WAKE.wait(15)
        SHARE_WAKE.clear()


def share_set(d):
    kw = {'share': bool(d.get('on'))}
    if 'dir' in d:
        p = str(d.get('dir') or '').strip().strip('"')
        if p and not os.path.isdir(p):
            raise ValueError('That folder does not exist: %s' % p)
        kw['share_dir'] = p or None
    settings_set(**kw)
    SHARE.update(pushed={}, seen={}, remote_upd={})
    share_sync()
    return share_public()


# ------------------------------------------------------------------ credit balances in the top bar (app/credits.py)
TRIPO_BASE = {}


def tripo_base():
    if not TRIPO_BASE:
        b = settings_get().get('tripo_base')
        if isinstance(b, dict) and isinstance(b.get('value'), (int, float)):
            TRIPO_BASE.update(b)
    return dict(TRIPO_BASE)


def tripo_base_set(value, source):
    """The estimate starts again from this balance. Written to settings only when the number changes."""
    old = tripo_base()
    TRIPO_BASE.update(value=float(value), t=now_ms(), source=source)
    if old.get('value') != float(value) or old.get('source') != source:
        settings_set(tripo_base=dict(TRIPO_BASE))


def credits_act(d):
    a = d.get('action')
    if a == 'tripo_signin':
        try:
            tripo_base_set(credits.tripo_sign_in(d.get('value')), 'live')
        except RuntimeError as e:
            raise ValueError(str(e))
    elif a == 'tripo_forget':
        credits.tripo_forget()
    elif a == 'tripo_set':
        try:
            v = float(str(d.get('value')).replace(',', '').strip())
        except ValueError:
            raise ValueError('Type the balance as a number.')
        if not 0 <= v <= 10_000_000:
            raise ValueError('Type the balance as a number.')
        tripo_base_set(v, 'typed')
    elif a == 'refresh':
        credits.WAKE.set()
    elif a == 'membership':
        webbrowser.open(credits.MEMBERSHIP_URL)
    else:
        raise ValueError('unknown action')
    with LOCK:
        costs = list(COSTS)
    return credits.public(tripo_base(), costs)


# ---- Notes (app/notes.py): on a prop (in its record) and on the app (one list for the team when sharing is on)
NOTES_CACHE = {'t': 0, 'path': None, 'notes': []}


def app_notes_path():
    return notes.app_file(APP_DIR, SHARE['dir'] if SHARE['on'] and SHARE['dir'] else None)


def app_notes(force=False):
    p = app_notes_path()
    if force or NOTES_CACHE['path'] != p or time.time() - NOTES_CACHE['t'] > 5:   # the shared file may change elsewhere
        NOTES_CACHE.update(t=time.time(), path=p, notes=notes.load(p))
    return NOTES_CACHE['notes']


PLAN_STATE = {'busy': False, 'step': '', 'error': ''}


def app_plan_public():
    return {'plan': notes_plan.load(notes_plan.plan_file(app_notes_path())), 'busy': PLAN_STATE['busy'],
            'step': PLAN_STATE['step'], 'error': PLAN_STATE['error'], 'shared': bool(SHARE['on'] and SHARE['dir'])}


def app_plan_run(open_notes, path, by):
    """Claude reads the open notes (and, read-only, the app's files) and answers with a plan; no credits."""
    try:
        exe = tripo_agent.find_claude()
        if not exe:
            raise RuntimeError('Claude Code was not found on this computer.')
        out, _, _ = chat._claude(exe, notes_plan.message(open_notes), '', notes_plan.SCHEMA, ROOT, None,
                                 lambda label: PLAN_STATE.update(step='Claude ' + label),
                                 {'effort': 'medium', 'disallow': notes_plan.READ_ONLY}, 1500)
        notes_plan.save_new(path, notes_plan.clean(out, open_notes, by))
        PLAN_STATE.update(error='')
    except Exception as e:  # noqa: BLE001  said in the notes window; the old plan stays
        PLAN_STATE.update(error=str(e)[:300])
    finally:
        PLAN_STATE.update(busy=False, step='')


def app_plan_act(d):
    """/api/notes plan actions. plan: Claude makes a new plan from the open notes (in the background). plan_get: the
    plan and whether one is being made. plan_decide {item, decision: approved | skipped | open, comment}. plan_text:
    the approved items as text."""
    a = d.get('action')
    path = notes_plan.plan_file(app_notes_path())
    if a == 'plan':
        if PLAN_STATE['busy']:
            raise ValueError('A plan is being made already.')
        open_notes = [n for n in app_notes(force=True) if not n.get('done')]
        if not open_notes:
            raise ValueError('There are no open notes to plan.')
        PLAN_STATE.update(busy=True, step='Claude is reading the notes', error='')
        threading.Thread(target=app_plan_run, args=(open_notes, path, shared.me()), daemon=True).start()
    elif a == 'plan_decide':
        notes_plan.decide(path, str(d.get('item') or ''), d.get('decision'), d.get('comment'), shared.me())
    elif a == 'plan_text':
        plan = notes_plan.load(path)
        return {'text': notes_plan.approved_text(plan, app_notes()) if plan else ''}
    return app_plan_public()


def app_notes_change(d):
    if str(d.get('action') or '').startswith('plan'):
        return app_plan_act(d)
    before = {n.get('id') for n in app_notes(force=True)} if d.get('action') == 'add' and d.get('auto_kind') else None
    NOTES_CACHE.update(t=time.time(), path=app_notes_path(), notes=notes.change(app_notes_path(), d, shared.me()))
    if before is not None and local_on():                 # the user left the kind as it was: the local model sorts it
        new = next((n for n in NOTES_CACHE['notes'] if n.get('id') not in before), None)
        if new:
            threading.Thread(target=local_note_kind, args=(new['id'], new['text'], new.get('kind')), daemon=True).start()
    return {'notes': NOTES_CACHE['notes'], 'shared': bool(SHARE['on'] and SHARE['dir'])}


# ---- Companion mode (app/remote.py): this PC through a Cloudflare Tunnel, for paired devices
CLOUDFLARED = os.path.join(machine.BASE, 'tools', 'cloudflared.exe')
COMPANION_PORT = [0]                      # the port this app listens on (the tunnel's target, shown in the setup)
CLOUDFLARED_API = 'https://api.github.com/repos/cloudflare/cloudflared/releases/latest'
CLOUDFLARED_DL = 'https://github.com/cloudflare/cloudflared/releases/download/'


def companion_settings():
    """This PC's companion settings; the team's Access name and AUD tag come from the project drive when this PC has
    none of its own (companion_team.json, written by the PC that set them), so a new PC needs only its address and token."""
    c = settings_get().get('companion')
    c = dict(c) if isinstance(c, dict) else {}
    if not (c.get('team') and c.get('aud')):
        t = companion_team()
        if t:
            c['team'] = c.get('team') or t['team']
            c['aud'] = c.get('aud') or t['aud']
            c['team_from_drive'] = True
    return c


def companion_team_path():
    return os.path.join(SHARE['dir'], 'companion_team.json') if SHARE['on'] and SHARE['dir'] else None


def companion_team(write=None):
    """The team's Cloudflare Access name and AUD tag on the project drive (not secrets: names, no keys or tokens)."""
    p = companion_team_path()
    if not p:
        return None
    if write:
        try:
            tmp = p + '.%s.tmp' % uuid.uuid4().hex[:6]
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump({'team': write['team'], 'aud': write['aud'], 'by': shared.me(), 't': int(time.time())}, f, indent=1)
            os.replace(tmp, p)
        except OSError:
            pass
        return write
    try:
        with open(p, encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    t, a = str(d.get('team') or ''), str(d.get('aud') or '')
    if re.fullmatch(r'[a-z0-9-]{1,63}', t) and re.fullmatch(r'[0-9a-f]{32,128}', a):
        return {'team': t, 'aud': a}
    return None


def companion_suggest_host():
    """The next free mpN address under the domain the team's other PCs use (mp1.example.com -> mp2.example.com)."""
    hosts = [x.get('host') or '' for x in companion_pcs()]
    m = next((re.fullmatch(r'mp(\d+)\.(.+)', h) for h in hosts if re.fullmatch(r'mp\d+\..+', h)), None)
    if not m:
        return ''
    used = {int(re.fullmatch(r'mp(\d+)\..+', h).group(1)) for h in hosts if re.fullmatch(r'mp\d+\..+', h)}
    n = 1
    while n in used:
        n += 1
    return 'mp%d.%s' % (n, m.group(2))


def devices_path():
    """The paired devices: next to the shared objects when sharing is on (one pairing for every PC of the team)."""
    return os.path.join(SHARE['dir'] if SHARE['on'] and SHARE['dir'] else APP_DIR, 'companion_devices.json')


def pcs_path():
    return os.path.join(SHARE['dir'], 'companion_pcs.json') if SHARE['on'] and SHARE['dir'] else None


def companion_token(token=None):
    """The tunnel token, kept encrypted for this Windows user (DPAPI); set with token=..., read without."""
    if token is not None:
        enc = base64.b64encode(higgsfield_mcp._dpapi(token.encode('utf-8'), True)).decode() if token else ''
        settings_set(companion=dict(companion_settings(), token=enc))
        return token
    enc = companion_settings().get('token') or ''
    try:
        return higgsfield_mcp._dpapi(base64.b64decode(enc), False).decode('utf-8') if enc else ''
    except Exception:  # noqa: BLE001  another Windows user or a broken value: set it again
        return ''


def companion_pcs(announce=False):
    """The team's PCs with the companion on (from the shared drive), this one written in when announce."""
    p = pcs_path()
    if not p:
        return []
    try:
        with open(p, encoding='utf-8') as f:
            pcs = json.load(f).get('pcs') or []
    except (OSError, ValueError):
        pcs = []
    if announce:
        c = companion_settings()
        pcs = [x for x in pcs if x.get('machine') != shared.me()]
        if c.get('on') and c.get('host'):
            pcs.append({'machine': shared.me(), 'host': c['host'], 't': int(time.time())})
        try:
            tmp = p + '.%s.tmp' % uuid.uuid4().hex[:6]
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump({'pcs': pcs}, f, ensure_ascii=False, indent=1)
            os.replace(tmp, p)
        except OSError:
            pass
    return [{'machine': x.get('machine'), 'host': x.get('host'), 'open': time.time() - int(x.get('t') or 0) < 600}
            for x in pcs if re.fullmatch(r'[a-z0-9.-]{3,200}', str(x.get('host') or ''))]


PCS_CACHE = {'t': 0, 'pcs': []}


def companion_pcs_cached():
    if time.time() - PCS_CACHE['t'] > 30:                 # the page asks often; the shared drive can be slow
        PCS_CACHE.update(t=time.time(), pcs=companion_pcs())
    return PCS_CACHE['pcs']


def companion_apk():
    """The Android companion app: the copy in the update folder on the project drive (the newest, put there with a
    release) first, else the one that came with this installation (android/ next to the app)."""
    src = update_source()
    for p in ((os.path.join(src, 'MenaProp-Companion.apk') if src and not re.match(r'[a-z]+://', src.lower()) else None),
              os.path.join(ROOT, 'android', 'MenaProp-Companion.apk')):
        if p and os.path.isfile(p):
            return p
    return None


BRIDGES = {}                              # extra port -> server: the port the tunnel was set up with, when this app has another


def companion_target(config, host=''):
    """The localhost port Cloudflare sends this PC's address to (cloudflared's /config: the tunnel's ingress). None when
    it is not a local http address."""
    rules = ((config or {}).get('config') or {}).get('ingress') or []
    for r in rules:
        if host and r.get('hostname') and r['hostname'].lower() != host.lower():
            continue
        m = re.fullmatch(r'https?://(?:localhost|127\.0\.0\.1):(\d+)/?', str(r.get('service') or ''))
        if m:
            return int(m.group(1))
    return None


def companion_bridge(line):
    """cloudflared's metrics address shows up in its log: read the tunnel's target port there and, when it is not the
    port this app got (the first free one of 8765-8784: 8765 was taken the day the tunnel was made, so Cloudflare says
    8766, and later the app got 8765 -> every request "Bad gateway"), listen on that port too. Nothing to change in
    Cloudflare, whichever port it was set up with."""
    m = re.search(r'metrics server on (127\.0\.0\.1:\d+)', line)
    if not m:
        return
    port = None
    for _ in range(30):                   # the tunnel's settings come from Cloudflare a few seconds after the start
        try:
            with urllib.request.urlopen('http://%s/config' % m.group(1), timeout=5) as r:
                port = companion_target(json.loads(r.read().decode('utf-8')), companion_settings().get('host') or '')
        except (OSError, ValueError):
            pass
        if port:
            break
        time.sleep(1)
    if not port or port == COMPANION_PORT[0] or port in BRIDGES:
        return
    try:
        srv = Server(('127.0.0.1', port), Handler)
    except OSError as e:
        remote.TUNNEL['error'] = 'The tunnel sends to port %d, which another program uses (%s).' % (port, e)
        return
    BRIDGES[port] = srv
    threading.Thread(target=srv.serve_forever, daemon=True).start()


def companion_start():
    """Run the tunnel when the companion is on and everything for it is there (at start and after a change)."""
    c = companion_settings()
    if c.get('team') and c.get('aud') and not c.get('team_from_drive') and companion_team_path()             and not os.path.isfile(companion_team_path()):
        companion_team(write={'team': c['team'], 'aud': c['aud']})     # set before this was shared: share it now
    if not c.get('on'):
        remote.tunnel_stop()
        return
    tok = companion_token()
    if tok and os.path.isfile(CLOUDFLARED):
        try:
            remote.tunnel_start(CLOUDFLARED, tok, on_line=lambda ln: 'metrics server' in ln and threading.Thread(
                target=companion_bridge, args=(ln,), daemon=True).start())
        except ValueError as e:
            remote.TUNNEL.update(state='off', error=str(e))
    companion_pcs(announce=True)


def companion_loop():
    """Say every few minutes on the shared drive that this PC is open for companions (the list shows it as open)."""
    while True:
        time.sleep(300)
        if companion_settings().get('on'):
            companion_pcs(announce=True)


def install_cloudflared():
    """cloudflared.exe from Cloudflare's GitHub releases into PropPipeline/tools, checked against the SHA-256 GitHub lists."""
    def job(say, files):
        try:
            with machine._http(CLOUDFLARED_API, 30) as r:
                d = json.loads(r.read().decode('utf-8'))
        except (OSError, ValueError) as e:
            raise ValueError('GitHub could not be reached (%s).' % e)
        a = next((x for x in d.get('assets') or [] if x.get('name') == 'cloudflared-windows-amd64.exe'), None)
        url, dg = str((a or {}).get('browser_download_url') or ''), str((a or {}).get('digest') or '')
        if not a or not url.startswith(CLOUDFLARED_DL) or not re.fullmatch(r'sha256:[0-9a-f]{64}', dg):
            return say('The newest cloudflared release has no checked Windows file; nothing was installed.', 'failed')
        rel = {'url': url, 'sha256': dg[7:], 'size': int(a.get('size') or 0), 'version': str(d.get('tag_name') or '')}
        machine._download(rel, CLOUDFLARED, say, 'cloudflared')
        companion_start()
    machine._start_install('cloudflared', 'Looking for the newest cloudflared…', job)


def companion_public():
    c = companion_settings()
    return {'on': bool(c.get('on')), 'host': c.get('host') or '', 'token_set': bool(c.get('token')), 'port': COMPANION_PORT[0],
            'team': c.get('team') or '', 'aud': c.get('aud') or '', 'team_from_drive': bool(c.get('team_from_drive')),
            'suggest_host': '' if c.get('host') else companion_suggest_host(),
            'cloudflared': os.path.isfile(CLOUDFLARED), 'install': machine.INSTALLS.get('cloudflared'),
            'tunnel': {k: remote.TUNNEL[k] for k in ('state', 'error')}, 'devices': remote.public(devices_path()),
            'shared': bool(SHARE['on'] and SHARE['dir']), 'pcs': companion_pcs()}


def companion_act(d):
    """/api/companion (on the PC only): set {on, host, token}, install, pair (a code), remove {id}, restart."""
    a = d.get('action') or 'status'
    if a == 'set':
        c = dict(companion_settings())
        if 'host' in d:
            h = str(d.get('host') or '').strip().lower()
            if h and not re.fullmatch(r'[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63})+', h):
                raise ValueError('The address must be a name like pc1.example.com.')
            c['host'] = h
        if 'team' in d:                            # Cloudflare Zero Trust team name (<team>.cloudflareaccess.com)
            t = str(d.get('team') or '').strip().lower().replace('.cloudflareaccess.com', '').replace('https://', '')
            if t and not re.fullmatch(r'[a-z0-9-]{1,63}', t):
                raise ValueError('The team name is the first part of <team>.cloudflareaccess.com.')
            c['team'] = t
        if 'aud' in d:                             # the Access application's AUD tag
            a2 = str(d.get('aud') or '').strip().lower()
            if a2 and not re.fullmatch(r'[0-9a-f]{32,128}', a2):
                raise ValueError('The AUD tag is the long hex text on the Access application page.')
            c['aud'] = a2
        c.pop('team_from_drive', None)
        if c.get('team') and c.get('aud') and ('team' in d or 'aud' in d):
            companion_team(write={'team': c['team'], 'aud': c['aud']})   # the team's other PCs get them from the drive
        if 'on' in d:
            c['on'] = bool(d.get('on'))
        settings_set(companion=c)
        if d.get('token') is not None:
            companion_token(str(d.get('token') or '').strip())
        companion_start()
    elif a == 'install':
        install_cloudflared()
    elif a == 'pair':
        return dict(companion_public(), pair=remote.pair_start())
    elif a == 'remove':
        remote.remove(devices_path(), str(d.get('id') or ''))
    elif a == 'restart':
        companion_start()
    return companion_public()


def share_public():
    return {'on': SHARE['on'], 'wanted': bool(settings_get().get('share')), 'error': SHARE['error'], 'dir': SHARE['dir'],
            'count': SHARE['count'], 'me': shared.me()}


def public(j):
    d = {k: v for k, v in j.items() if k not in ('log', 'chat', 'paid_request', 'prism_request')}
    d['prism_defaults'] = prism_defaults(j)
    d['log'] = j.get('log', [])[-80:]
    d['chat'] = j.get('chat', [])[-100:]
    d['chat_busy'] = j['id'] in CHAT_BUSY
    d['unity_busy'] = j['id'] in UNITY_BUSY
    d['export_busy'] = j['id'] in EXPORT_BUSY
    d['cand_busy'] = j['id'] in CAND_BUSY
    d['busy_on'] = SHARE['busy'].get(j['id'])
    d['away'] = away(j)                                  # its working files are on another computer (j['home'])
    d['asked'] = SHARE['want'].get(j['id']) or ''        # who asked to take it over
    d['asked_me'] = d['asked'] == shared.me()
    tk = TAKING.get(j['id'])                             # its files are being copied here right now
    d['taking'] = {'done': tk['done'], 'total': tk['total'], 'stop': tk['stop']} if tk else None
    files = {}
    summ = j.get('summary') or {}
    res = (summ.get('steps') or {}).get('results') or {}
    sheet = ((summ.get('steps') or {}).get('sheet') or {})
    for key, path in (('sheet', sheet.get('file') if isinstance(sheet, dict) else None),
                      ('preview', res.get('preview_persp')), ('front', res.get('preview_front')), ('maps', res.get('maps_sheet')),
                      ('glb', res.get('glb') or os.path.join(j['out_dir'], j['name'] + '_preview.glb'))):
        if path and os.path.isfile(path):
            files[key] = os.path.relpath(path, j['out_dir']).replace('\\', '/')
    if os.path.isfile(os.path.join(j['out_dir'], '%s_before_front.png' % j['name'])):
        files['before'] = '%s_before_front.png' % j['name']        # the front render before the last material change
    if j.get('image'):
        files['input'] = j['image'].replace('\\', '/')
    for view in ('front', 'left', 'back', 'right'):          # Tripo's four views, when the object was made from them
        if os.path.isfile(os.path.join(j['out_dir'], 'multiview', view + '.jpeg')):
            files['mv_' + view] = 'multiview/%s.jpeg' % view
    idm = j.get('idmap') or {}
    for key, field in (('idmap', 'file'), ('idmap_preview', 'preview')):
        rel = idm.get(field)
        if rel and os.path.isfile(os.path.join(j['out_dir'], rel)):
            files[key] = rel.replace('\\', '/')
    pl = parts.load(parts.pdir(j['out_dir']))
    d['threads'] = [{'id': t['id'], 'title': t['title'], 'ctx': t.get('ctx')} for t in threads_of(j)]
    d['parts'] = [{'name': x['name'], 'kind': x.get('kind'), 'label': x.get('label'), 'by': x.get('by'),
                   'file': 'parts/' + x['file']} for x in pl]
    d['files'] = files
    d['edit'] = edit_state(j)
    d['backup'] = backup_public(j) if j.get('cloud') else None
    # the cloud symbol: in the cloud (and the drive is on), in the cloud but the drive is off here, or only here
    d['cloud'] = 'away' if away(j) else ('on' if SHARE['on'] else 'paused') if j.get('cloud') else 'off'
    return d


class Handler(BaseHTTPRequestHandler):
    server_version = 'MenaProp'

    def log_message(self, *a):
        pass

    def _host_ok(self):
        host = (self.headers.get('Host') or '').split(':')[0]
        return host in ('127.0.0.1', 'localhost') or self._remote()

    def _remote(self):
        """Through the companion tunnel (app/remote.py), when it is turned on for this PC."""
        c = companion_settings()
        return bool(c.get('on') and remote.is_remote(self.headers, c.get('host')))

    def _token_ok(self, q):
        if self._remote():
            return False                              # through the tunnel only a paired device counts (_device_ok)
        return secrets.compare_digest(self.headers.get('X-Token') or (q.get('t') or [''])[0], TOKEN)

    def _device_ok(self, method, path):
        """A request through the tunnel: Cloudflare Access let it in, it comes from a paired device and asks for something
        a companion may do (follow and approve)."""
        c = companion_settings()
        return (remote.access_ok(self.headers, c.get('team'), c.get('aud'))
                and remote.device_for(self.headers, devices_path()) is not None
                and remote.allowed(method, path))

    def _remote_gate(self, method, u):
        """The answer for a tunnel request that may not go on (True when it answered; None to go on)."""
        c = companion_settings()
        if not remote.access_ok(self.headers, c.get('team'), c.get('aud')):
            self._send(403, {'error': 'Cloudflare Access did not let this request in (or its team / AUD tag is not set on the PC).'})
            return True
        if u.path == '/manifest.json':
            self._send(200, remote.manifest(os.path.join(RES, 'logos', 'menaprop.png')), 'application/manifest+json')
            return True
        if u.path == '/sw.js':
            self._send(200, remote.SW, 'text/javascript; charset=utf-8', {'Service-Worker-Allowed': '/'})
            return True
        if u.path == '/MenaProp-Companion.json':       # its version: the Android app checks it for an update
            p = companion_apk()
            info = None
            if p and os.path.isfile(p[:-4] + '.json'):
                try:
                    with open(p[:-4] + '.json', encoding='utf-8') as f:
                        info = json.load(f)
                except (OSError, ValueError):
                    info = None
            self._send(200 if info else 404, info or {'error': 'no version file'})
            return True
        if u.path == '/MenaProp-Companion.apk':        # the Android app, for a phone that came in through Access
            p = companion_apk()
            if not p:
                self._send(404, {'error': 'The Android app is not on this PC or the project drive.'})
                return True
            with open(p, 'rb') as f:
                self._send(200, f.read(), 'application/vnd.android.package-archive',
                           {'Content-Disposition': 'attachment; filename="MenaProp-Companion.apk"'})
            return True
        if u.path in ('/app.css', '/app.js', '/viewer.js', '/ui.js', '/dropdown.js', '/winctl.js') or u.path.startswith(('/vendor/', '/fonts/', '/logos/')):
            return None                               # the page's own files
        dev = remote.device_for(self.headers, devices_path())
        if u.path == '/api/pair' and method == 'POST':
            return None
        if not dev:
            if u.path == '/' and method == 'GET':
                self._send(200, remote.PAIR_PAGE, 'text/html; charset=utf-8')
                return True
            self._send(403, {'error': 'This device is not paired.'})
            return True
        if u.path == '/' and method == 'GET':
            return None
        if not remote.allowed(method, u.path):
            self._send(403, {'error': 'Not available on a companion device yet.'})
            return True
        return None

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
        far = self._remote()
        if far and self._remote_gate('GET', u):
            return
        if u.path == '/':
            page = 'onboard.html' if not far and (q.get('setup') or (setup_needed() and not q.get('app'))) else 'index.html'
            html = (open(os.path.join(RES, page), encoding='utf-8').read()
                    .replace('__TOKEN__', '' if far else TOKEN).replace('__VER__', VERSION))
            if far:                                   # the companion page: no token, the cookie is the key
                html = html.replace('<head>', '<head><script>window.MP_REMOTE = true;</script>' + remote.LINKS, 1)
            return self._send(200, html, 'text/html; charset=utf-8',
                              {'Content-Security-Policy': "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self' blob: data:; frame-ancestors 'none'"})
        if u.path in ('/app.css', '/app.js', '/viewer.js', '/onboard.css', '/onboard.js', '/winctl.js', '/dropdown.js', '/ui.js'):        # the page's own code (no token needed)
            with open(os.path.join(RES, u.path[1:]), 'rb') as f:
                return self._send(200, f.read(), 'text/css; charset=utf-8' if u.path.endswith('.css')
                                  else 'text/javascript; charset=utf-8')
        if u.path.startswith('/vendor/'):                  # three.js (public library files, no token needed)
            base = os.path.realpath(os.path.join(RES, 'vendor'))
            p = os.path.realpath(os.path.join(base, urllib.parse.unquote(u.path[len('/vendor/'):])))
            if not p.startswith(base + os.sep) or not p.endswith('.js') or not os.path.isfile(p):
                return self._send(404, {'error': 'file'})
            with open(p, 'rb') as f:
                return self._send(200, f.read(), 'text/javascript; charset=utf-8', {'Cache-Control': 'max-age=86400'})
        m = re.fullmatch(r'/fonts/([A-Za-z-]{2,40}\.ttf)', u.path)       # the typefaces of the page (app/fonts)
        if m:
            p = os.path.join(RES, 'fonts', m.group(1))
            if not os.path.isfile(p):
                return self._send(404, {'error': 'file'})
            with open(p, 'rb') as f:
                return self._send(200, f.read(), 'font/ttf', {'Cache-Control': 'max-age=604800'})
        m = re.fullmatch(r'/logos/([a-z]{2,20}\.(svg|png))', u.path)      # the tools' logos on the first-run rack
        if m:
            p = os.path.join(RES, 'logos', m.group(1))
            if not os.path.isfile(p):
                return self._send(404, {'error': 'file'})
            with open(p, 'rb') as f:
                return self._send(200, f.read(), 'image/svg+xml' if m.group(2) == 'svg' else 'image/png',
                                  {'Cache-Control': 'max-age=86400'})
        if u.path == '/hf/callback':
            try:
                if (q.get('error') or [''])[0]:
                    raise higgsfield_mcp.HfError('Higgsfield: %s' % (q.get('error_description') or q.get('error'))[0][:200])
                higgsfield_mcp.finish((q.get('state') or [''])[0], (q.get('code') or [''])[0])
                msg = 'Higgsfield is connected. You can close this tab and go back to MenaProp.'
            except Exception as e:  # noqa: BLE001
                msg = 'Higgsfield was not connected: %s' % str(e)[:300]
            # the page the browser shows after Higgsfield's consent screen, in the app's look
            page = ('<!doctype html><meta charset="utf-8"><title>MenaProp</title><style>'
                    '@font-face{font-family:Manrope;src:url(/fonts/Manrope.ttf) format("truetype");font-weight:200 800}'
                    'html,body{height:100%%;margin:0}body{display:grid;place-items:center;font:14px/1.5 Manrope,"Segoe UI",sans-serif;color:#1f1d1b;'
                    'background:radial-gradient(60%% 55%% at 0%% 0%%,#f6e1d6 0,transparent 70%%),radial-gradient(60%% 55%% at 100%% 100%%,#f6e3da 0,transparent 70%%),#efc6b2}'
                    '.c{width:min(460px,90vw);padding:36px 34px;border-radius:24px;background:#fafaf9;text-align:center;box-shadow:0 24px 60px rgba(122,58,26,.15)}'
                    'img{width:64px;height:64px}h1{margin:16px 0 6px;font-size:24px;font-weight:600;letter-spacing:-.4px}p{margin:0;color:#7a7a7a}'
                    '</style><div class="c"><img src="/logos/menaprop.png" alt=""><h1>%s</h1><p>%s</p></div>'
                    % ('Higgsfield is connected' if msg.startswith('Higgsfield is connected') else 'Higgsfield was not connected',
                       msg.replace('&', '&amp;').replace('<', '&lt;')))
            return self._send(200, page, 'text/html; charset=utf-8')
        if not (self._token_ok(q) or (far and self._device_ok('GET', u.path))):
            return self._send(403, {'error': 'token'})
        if u.path == '/api/ping':
            return self._send(200, {'ok': True})
        if u.path == '/api/setup':
            return self._send(200, setup_state())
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
                                    'zbrush': bool(cfg.get('zbrush') and os.path.isfile(cfg['zbrush'])),
                                    'runs': cfg.get('runs', ''), 'claude_found': bool(tripo_agent.find_claude()),
                                    'costs_month': costs_month(),
                                    'material_params': {k: v[0] for k, v in MATERIAL_PARAMS.items()},
                                    'hunyuan': hunyuan3d.configured(), 'hunyuan_model': hunyuan3d.settings()['model'],
                                    'master': {'chat': MASTER['chat'][-100:], 'busy': MASTER['busy'],
                                               'thinking': MASTER['thinking'], 'trace': MASTER['trace'],
                                               'chat_model': MASTER['chat_model'], 'chat_effort': MASTER['chat_effort'],
                                               'chat_mode': MASTER['chat_mode'], 'chat_billing': MASTER['chat_billing'],
                                               'chat_ctx': MASTER.get('chat_ctx')},
                                    'ctx_warn': chat.CTX_WARN,
                                    'api_key_set': bool(settings_get().get('anthropic_key')),
                                    'nomad': nomad_public(),
                                    'local_llm': local_on(),
                                    'claude': dict(chat.INFO, models=chat.MODELS, model_labels=chat.LABELS, efforts=chat.EFFORTS),
                                    'higgsfield_direct': higgsfield_mcp.connected(),
                                    'credits': credits.public(tripo_base(), list(COSTS)), 'prices': credits.PRICES,
                                    'app_notes': app_notes(), 'app_notes_shared': bool(SHARE['on'] and SHARE['dir']),
                                    'archived': archived(),
                                    'prism_lib': {k: PRISM_LIB[k] for k in ('project', 'loading', 'error', 'rev', 't')},
                                    'unity': unity_status(), 'update': update_check(),
                                    'prism_update': machine.prism_update_state() if machine.find_prism() else None,
                                    'prism_install': machine.INSTALLS.get('prism'),
                                    'prism_available': bool(prism_python()), 'share': share_public(), 'export_folder': settings_get().get('export_folder') or '',
                                    'companion': {'remote': far, 'pcs': companion_pcs_cached(), 'apk': bool(far and companion_apk()),
                                                  'here': companion_settings().get('host') or ''}})
        if u.path == '/api/objects':                  # every object, short (the state has the newest 60 in full)
            with LOCK:
                return self._send(200, {'objects': [object_line(j) for j in JOBS]})
        m = re.fullmatch(r'/api/jobs/([0-9a-f]{10})', u.path)
        if m:
            with LOCK:
                j = job(m.group(1))
                return self._send(200, public(j)) if j else self._send(404, {'error': 'no such job'})
        m = re.fullmatch(r'/api/jobs/([0-9a-f]{10})/picture', u.path)
        if m:                                         # a picture of its folder, made small (app/mcp_server.py)
            j = job(m.group(1))
            try:
                return self._send(200, small_picture(j, (q.get('f') or [''])[0], int((q.get('px') or ['1100'])[0])), 'image/jpeg') if j \
                    else self._send(404, {'error': 'no such job'})
            except (ValueError, OSError) as e:
                return self._send(400, {'error': str(e)[:300]})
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
                     '.glb': 'model/gltf-binary', '.gif': 'image/gif', '.webm': 'video/webm',
                     '.mp4': 'video/mp4'}.get(ext)   # + turntables, a character's reference videos
            if not ctype:
                return self._send(404, {'error': 'type'})
            with open(p, 'rb') as f:
                return self._send(200, f.read(), ctype)
        return self._send(404, {'error': 'not found'})

    def do_POST(self):
        if not self._host_ok():
            return self._send(403, {'error': 'host'})
        u = urllib.parse.urlparse(self.path)
        far = self._remote()
        if far and self._remote_gate('POST', u):
            return
        if far and u.path == '/api/pair':             # the code shown on the PC -> this device's key (a cookie)
            n = min(int(self.headers.get('Content-Length') or 0), 4096)
            try:
                d = json.loads(self.rfile.read(n) or b'{}')
                key = remote.pair_finish(devices_path(), d.get('code'), d.get('name'), 'tunnel')
            except (ValueError, TypeError) as e:
                return self._send(400, {'error': str(e)})
            return self._send(200, {'ok': True}, extra={'Set-Cookie': remote.set_cookie(key)})
        if not (self._token_ok({}) or (far and self._device_ok('POST', u.path))):
            return self._send(403, {'error': 'token'})
        n = int(self.headers.get('Content-Length') or 0)
        if n > 40 * 1024 * 1024:
            return self._send(413, {'error': 'too large'})
        try:
            d = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self._send(400, {'error': 'json'})
        if not isinstance(d, dict):
            return self._send(400, {'error': 'The request must be a JSON object.'})
        try:
            if u.path == '/api/jobs':
                return self._send(200, public(new_job(d)))
            if u.path == '/api/setup':
                return self._send(200, setup_act(d, self.server.server_address[1]))
            if u.path == '/api/share':                # objects and chats on the shared drive: on / off, folder
                return self._send(200, share_set(d))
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
            if u.path == '/api/higgsfield/connect':     # opens the sign-in page; the link comes back to copy as well
                url = higgsfield_mcp.connect_url(self.server.server_address[1])
                webbrowser.open(url)
                return self._send(200, {'ok': True, 'url': url})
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
            if u.path == '/api/update':               # install / postpone / open the place of the new version / look again / set
                if d.get('action') == 'open':
                    update_open()
                elif d.get('action') == 'install':
                    return self._send(200, update_install())
                elif d.get('action') == 'postpone':
                    update_postpone()
                elif 'source' in d:
                    update_set(d.get('source'))
                else:
                    update_check(force=True)
                return self._send(200, dict(update_public(), current=VERSION))
            if u.path == '/api/companion':            # this PC for paired devices through a Cloudflare Tunnel
                return self._send(200, companion_act(d))
            if u.path == '/api/nomad':                # Nomad Sculpt's address on the network (app/nomad.py)
                return self._send(200, nomad_act(d))
            if u.path == '/api/mcp':                  # MenaProp in Claude Code as an MCP server: connect / remove
                return self._send(200, mcp_act(d))
            if u.path == '/api/settings':             # Settings page: the API key (this PC only, never through the tunnel)
                return self._send(200, app_settings(d))
            if u.path == '/api/whatsnew':             # the tips of the new versions; action "seen" once they were shown
                return self._send(200, whatsnew_act(d))
            if u.path == '/api/clean':                # a clean prop image from a scene concept (Higgsfield, paid)
                return self._send(200, clean_image(d))
            if u.path == '/api/notes':                # notes on the app itself
                return self._send(200, app_notes_change(d))
            if u.path == '/api/prism/folder':
                return self._send(200, prism_folder(d))
            if u.path == '/api/looks':                # the material library: list / save / delete / apply
                return self._send(200, looks_act(d))
            if u.path == '/api/import':               # a Prism asset into MenaProp (whole, or picked pieces)
                return self._send(200, import_act(d))
            if u.path == '/api/move':                 # drag and drop in the library (Prism + Unity + app)
                try:
                    return self._send(200, asset_move(d))
                except moves.MoveError as e:
                    raise ValueError(str(e))
            if u.path == '/api/credits':
                return self._send(200, credits_act(d))
            if u.path == '/api/archive':              # archive / restore: the app's library and Prism's omit list
                return self._send(200, archive_set(d))
            if u.path == '/api/asset/delete':         # delete everywhere (Prism + Unity to the project's _deleted)
                try:
                    return self._send(200, asset_delete(d))
                except moves.MoveError as e:
                    raise ValueError(str(e))
            if u.path == '/api/prism/review':
                return self._send(200, prism_review(d))
            if u.path == '/api/prism-projects':
                return self._send(200, prism_projects(force=bool(d.get('force'))))
            m = re.fullmatch(r'/api/jobs/([0-9a-f]{10})/(cancel|resume|rerun|open|delete|chat|confirm|prism|material|chatset|chatstop|unity|edit|export|reveal|takeover|candidates|pick|final|rig|notes|shot|matpreview|teximage|hfrefs|hfsource|versions|parts|threads|texsize|turntable|variants|cloud|rename|idmap|prismnote|rigclips|action|character)', u.path)
            if m:
                j = job(m.group(1))
                if not j:
                    return self._send(404, {'error': 'no such job'})
                act = m.group(2)
                if act == 'candidates':               # low-poly candidates: free ones, or Tripo's after an approval
                    candidates_start(j, d)
                    return self._send(200, {'ok': True})
                if act == 'character':                # a character's steps (app/character.py)
                    return self._send(200, char_act(j, d))
                if act == 'action':                   # one action of the object's chat, without Claude (app/mcp_server.py)
                    return self._send(200, action_now(j, d))
                if act == 'notes':                    # notes on this prop
                    update(j, notes=notes.apply(j.get('notes'), d, shared.me()))
                    return self._send(200, {'ok': True, 'notes': j['notes']})
                if act == 'versions':                 # version history: list, view in 3D, bring back, pin
                    return self._send(200, versions_act(j, d))
                if act == 'parts':                    # separate parts (glass, ...): remove one
                    return self._send(200, parts_act(j, d, 'you'))
                if act == 'teximage':                 # the image the texture is made from (concept / Higgsfield / file)
                    return self._send(200, texture_image_set(j, d))
                if act == 'hfsource':                 # the source Higgsfield image's prompt: kept, edited, made again (paid)
                    return self._send(200, hf_source_act(j, d))
                if act == 'hfrefs':                   # the source Higgsfield image's references, to texture from
                    return self._send(200, hf_refs(j))
                if act == 'matpreview':               # the Designer sliders, rendered small, before Apply
                    return self._send(200, material_preview(j, d))
                if act == 'idmap':                    # colour-clustered ID map from the object's base colour
                    return self._send(200, idmap_act(j, d))
                if act == 'shot':                     # a picture from the full 3D viewer, kept in the object's folder
                    return self._send(200, {'ok': True, 'file': shot_save(j, d.get('png'))})
                if act == 'cloud':                    # the cloud symbol: share this object on the project drive
                    return self._send(200, cloud_share(j))
                if act == 'variants':                 # new objects from this one with another material (no credits)
                    return self._send(200, variants_act(j, d))
                if act == 'rename':                   # rename the object, its folder, files and records in place
                    return self._send(200, rename_job(j, d.get('name')))
                if act == 'turntable':                # a 360° turn from the full viewer: GIF (from frames) or WebM video
                    return self._send(200, {'ok': True, 'file': turntable_save(j, d.get('kind'), d.get('data'))})
                if act == 'rig':                      # Claude rigs it in Blender (free)
                    rig_start(j, d)
                    return self._send(200, {'ok': True})
                if act == 'pick':
                    candidate_pick(j, int(d.get('n') or 0))
                    return self._send(200, {'ok': True})
                if act == 'final':
                    final_set(j, bool(d.get('on')))
                    return self._send(200, {'ok': True})
                if act == 'takeover':                 # bring the working files to this computer (shared objects)
                    return self._send(200, takeover_act(j, d))
                if act == 'export':                   # the Unity files into a folder (no Prism needed)
                    export_start(j, d)
                    return self._send(200, {'ok': True})
                if act == 'reveal':                   # open the last export's folder
                    f = (j.get('export') or {}).get('folder') or ''
                    if not os.path.isdir(f):
                        raise ValueError('That export folder is gone.')
                    os.startfile(f)                                    # noqa: S606  a folder this app wrote
                    return self._send(200, {'ok': True})
                if act == 'unity':                    # import the latest Prism version into the open Unity editor
                    unity_start(j)
                    return self._send(200, {'ok': True})
                if act == 'edit':                     # manual fix loop: {tool: blender|painter, action: open|apply|revert}
                    return self._send(200, {'ok': True, 'state': edit_action(j, d.get('tool'), d.get('action'), bool(d.get('bake')))})
                if act == 'material' and d.get('engine') in ('painter', 'auto'):   # Claude decides / nc's Painter material
                    partial_guard(j)
                    redecide = d.get('engine') == 'auto' and (d.get('redecide') or not j.get('material_plan'))
                    update(j, settings=dict(j['settings'], material=d['engine']),
                           **({'material_plan': None} if redecide else {}))
                    started = schedule(j, 'pipeline')
                    chat_note(j, '%s: %s.' % ("Claude chooses the material again from the object's look" if redecide else
                                              "The material follows Claude's plan again" if d['engine'] == 'auto' else
                                              "The material is made in Painter again (nc's method)",
                                              'running now, a few minutes' if started else 'when this job finishes'))
                    return self._send(200, {'ok': True})
                if act == 'texsize':                  # texture budget (full viewer, Stats): the maps again at 1K / 2K / 4K
                    n = int(d.get('sizeLog2') or 0)
                    if n not in (10, 11, 12):
                        raise ValueError('The texture size is 1K, 2K or 4K.')
                    partial_guard(j)
                    if j['status'] == 'waiting':
                        raise ValueError('This object has not started yet.')
                    change_note(j, 'Texture size %dK' % (2 ** n // 1024), 'you')
                    apply_actions(j, [{'type': 'rerun', 'params': {'sizeLog2': n}}])
                    return self._send(200, {'ok': True})
                if act == 'material':                 # the Materyal panel: same free path as the chat's set_material
                    partial_guard(j)
                    if not os.path.isdir(os.path.join(j['out_dir'], 'substance')) and not j.get('material_wait'):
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
                    req = prism_validate({k: d.get(k) for k in ('project', 'asset_path', 'product', 'comment', 'lods', 'rigged')})
                    if req['rigged'] and not (j.get('rig') or {}).get('fbx'):
                        raise ValueError('This object has no rig yet: use Rig… in the object menu first.')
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
                    if (not text and not d.get('image')) or len(text) > 4000:
                        raise ValueError('The message is empty or too long.')
                    if j['id'] in CHAT_BUSY:
                        raise ValueError('Claude is still replying to the previous message.')
                    elsewhere = shared.busy_elsewhere(share_dir(j)) if share_dir(j) else None
                    if elsewhere:
                        raise ValueError('This object is in use on %s right now (%s). Try again when it is done.' % (elsewhere['who'], elsewhere['what']))
                    th = str(d.get('thread') or 'main')
                    thread_get(j, th)                     # the conversation (tab) must exist
                    # chat_ctx: the size of THIS conversation (a tab keeps its own), for /usage
                    get = lambda k: thread_get(j, th).get('ctx') if k == 'chat_ctx' else j.get(k)   # noqa: E731
                    if text.startswith('/') and slash_local(
                            text, get, lambda k, v: update(j, **{k: v}), lambda s: chat_add(j, 'note', s, th=th),
                            lambda: thread_clear(j, th)):
                        return self._send(200, {'ok': True})
                    img = chat_image_save(j, d['image']) if d.get('image') else None
                    CHAT_BUSY.add(j['id'])
                    chat_add(j, 'user', text or '(a picture)', th=th, **({'image': img} if img else {}))
                    update(j, chat_busy_th=th)
                    ask = text
                    if img:                               # Claude reads the picture from the object's folder
                        ask = (text or 'Look at this picture.') + (
                            '\n\n[The user attached a picture: %s (in the object\'s folder: %s). Look at it with Read before you '
                            'answer. A new model from it: "regenerate" with params.image = "%s" (a revision of this object), or '
                            '"new_object" (a variation: a new object of its own); both are paid and wait for the user\'s OK.]'
                            % (os.path.join(j['out_dir'], img), img, img))
                    threading.Thread(target=chat_turn, args=(j, ask), kwargs={'th': th}, daemon=True).start()
                    return self._send(200, {'ok': True})
                if act == 'threads':                  # the object's conversations (tabs): add, rename, delete
                    return self._send(200, threads_act(j, d))
                if act == 'prismnote':                # the local model's draft of the Prism version note (or none)
                    return self._send(200, local_comment(j))
                if act == 'rigclips':                 # the rig's clips: list, retime, remove, copy (reverse), undo
                    return self._send(200, rig_clips(j, d))
                if act == 'confirm':
                    msg = next((c for c in j.get('chat', []) if c.get('id') == d.get('msg_id') and c.get('role') == 'confirm'), None)
                    if not msg or msg.get('state') != 'pending':
                        raise ValueError('This confirmation is no longer valid.')
                    kind = msg['action']['type']
                    if str(kind).startswith('char_'):     # a character's next step (clips / videos / Unity)
                        char_confirm(j, msg, bool(d.get('accept')))
                        return self._send(200, {'ok': True})
                    if kind == 'hf_image':                 # Claude's edited prompt: the image is made on Higgsfield (paid)
                        if not d.get('accept'):
                            msg['state'] = 'declined'
                            update(j)
                            chat_note(j, 'Cancelled: %s' % msg['text'])
                            return self._send(200, {'ok': True})
                        if j['id'] in HF_MAKING:
                            raise ValueError('An image is already being made for this object.')
                        if not higgsfield_mcp.connected():
                            raise ValueError('Connect Higgsfield first (setup screen, or "Pick from Higgsfield").')
                        msg['state'] = 'approved'
                        update(j)
                        chat_note(j, 'Approved: the image is being made on Higgsfield (a minute or two).')
                        threading.Thread(target=hf_image_run, args=(j, msg['action']['params'].get('prompt')), daemon=True).start()
                        return self._send(200, {'ok': True})
                    if kind == 'material':                 # Claude's material plan: OK, or stop here
                        if j['status'] != 'waiting' or not j.get('material_wait'):
                            raise ValueError('This confirmation is no longer valid.')
                        msg['state'] = 'approved' if d.get('accept') else 'declined'
                        if d.get('accept'):
                            material_approve(j)
                        else:
                            update(j, status='canceled', step='Stopped: material not chosen', material_wait=False)
                            chat_note(j, 'Stopped before the material. Choose one in the Material tab to go on.')
                        return self._send(200, {'ok': True})
                    start = kind in ('start', 'texture')   # texture: the stop before the texture (model_gate)
                    if j['status'] == 'waiting' and not start:
                        raise ValueError('This object has not started yet; approve its start first.')
                    if not d.get('accept'):
                        msg['state'] = 'declined'
                        if start and j['status'] == 'waiting':
                            j.update(status='canceled', step='Not started' if kind == 'start' else 'Stopped before the texture')
                        update(j)
                        chat_note(j, 'Cancelled: %s' % msg['text'])
                        return self._send(200, {'ok': True})
                    if start:                         # a held object (several images added at once) starts now
                        if j['status'] != 'waiting':
                            raise ValueError('This confirmation is no longer valid.')
                        msg['state'] = 'approved'
                        if kind == 'texture':
                            j['model_ok'] = True
                        update(j, status='queued', step='Queued', error='')
                        log(j, 'Start approved' if kind == 'start' else 'Model approved: the texture starts')
                        WAKE.set()
                        return self._send(200, {'ok': True})
                    if msg['action']['type'] == 'publish_prism':
                        req = prism_validate(dict(msg['action'].get('params') or {}))
                        msg['state'] = 'approved'
                        update(j, prism_request=req)
                        started = schedule(j, 'prism')
                        chat_note(j, 'Approved, Prism publish %s.' % ('is starting' if started else 'will start when this job finishes'))
                        return self._send(200, {'ok': True})
                    if kind == 'new_object':          # a variation from a picture: the new object starts (its own Tripo)
                        p = msg['action'].get('params') or {}
                        src = os.path.join(j['out_dir'], object_image(j, p.get('image')))
                        ext = os.path.splitext(src)[1].lower().lstrip('.').replace('jpg', 'jpeg')
                        with open(src, 'rb') as f:
                            data = 'data:image/%s;base64,%s' % (ext, base64.b64encode(f.read()).decode())
                        folder = '/'.join(prism_defaults(j)['asset_path'].split('/')[:-1])
                        s = j.get('settings') or {}
                        new = new_job({'mode': 'tripo', 'name': p.get('name'), 'image': data,
                                       'prism_asset': (folder + '/' + p.get('name')) if folder else p.get('name'),
                                       'faceLimit': s.get('faceLimit', 5000), 'sizeLog2': s.get('sizeLog2', 12),
                                       'material': s.get('material', 'auto'), 'multiview': bool(p.get('multiview')),
                                       'provider': 'tripo'})
                        update(new, variant_of={'id': j['id'], 'name': j['name'], 'label': 'from a picture in the chat'})
                        msg['state'] = 'approved'
                        update(j)
                        chat_note(j, 'Approved: %s is starting (its own Tripo job), next to this object.' % new['name'])
                        return self._send(200, {'ok': True, 'id': new['id']})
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
                    partial_guard(j)
                    if j['status'] in ('tripo', 'pipeline', 'queued'):
                        raise ValueError('The job is already running or queued.')
                    if j['status'] == 'waiting':
                        raise ValueError('Approve the start in the chat first.')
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
                    if settings_get().get('share'):                      # and it stays on the shared drive for the others
                        settings_set(share_hidden=sorted(set(settings_get().get('share_hidden') or []) | {j['id']}))
                return self._send(200, {'ok': True})
        except ValueError as e:
            return self._send(400, {'error': str(e)})
        except (TypeError, AttributeError, KeyError) as e:      # wrong types in the body: answer, never drop the connection
            return self._send(400, {'error': 'Bad request: %s' % str(e)[:200]})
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


INSTANCE_LOCK = []


class Server(ThreadingHTTPServer):
    # Windows lets a second process bind a port that is already in use when address reuse is on (the default here):
    # two apps then shared one port and each got some of the other's requests. Off = the next free port is taken.
    allow_reuse_address = False


def lock_state_folder():
    """Hold APP_DIR\\instance.lock for the life of the process. A second server on the same state folder would keep its
    own copy of the jobs in memory and overwrite jobs.json (a setting changed in one was lost in the other)."""
    import msvcrt
    os.makedirs(APP_DIR, exist_ok=True)
    f = open(os.path.join(APP_DIR, 'instance.lock'), 'a+')
    try:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        f.close()
        raise RuntimeError('MenaProp is already running (another window or a development server uses this data folder).')
    INSTANCE_LOCK.append(f)


def start():
    """Start the server and the job worker in background threads. Returns (url, stop). Used by app/main.py (window)."""
    lock_state_folder()
    os.makedirs(APP_DIR, exist_ok=True)
    machine.magick_on_path()          # ImageMagick installed but not on this app's PATH (installed later, PATH not set)
    load_jobs()
    costs_load()
    master_load()
    hf_load()
    prism_lib_load()
    update_result_load()
    UPDATE['started'] = time.time()
    save_jobs()
    srv = None
    for port in PORTS:
        try:
            srv = Server(('127.0.0.1', port), Handler)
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
    threading.Thread(target=share_loop, daemon=True).start()
    threading.Thread(target=credits.loop, args=(lambda v: tripo_base_set(v, 'live'),), daemon=True).start()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    WAKE.set()
    COMPANION_PORT[0] = port
    threading.Thread(target=companion_start, daemon=True).start()
    threading.Thread(target=companion_loop, daemon=True).start()
    threading.Thread(target=localllm.idle_loop, daemon=True).start()
    threading.Thread(target=update_watch, daemon=True).start()

    def stop():
        remote.tunnel_stop()
        localllm.stop()
        srv.shutdown()
        for b in list(BRIDGES.values()):
            b.shutdown()
        for p in list(PROCS.values()) + list(UNITY_PROCS.values()):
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
