# Tencent Hy3D 3.6 (Hunyuan 3D) client for the MenaProp app (2026-12-05). Standard library only.
# API (Tencent Cloud Token Hub, https://www.tencentcloud.com/document/product/1300/86390):
#   POST https://tokenhub-intl.tencentcloudmaas.com/v1/api/3d/submit   {model, image_base64, face_count, enable_pbr, ...} -> {id, status}
#   POST https://tokenhub-intl.tencentcloudmaas.com/v1/api/3d/query    {model, id} -> {status, data: [{type, url, preview_image_url}]}
#   Authorization: Bearer <API key>   (Token Hub console > API Key Management)
#   status: queued | in_progress | completed | failed.  The task id is valid for 24 hours.
# The key is never in the repo or the job records: it comes from the environment (HUNYUAN_API_KEY) or from
# %LOCALAPPDATA%\PropPipeline\app\hunyuan.json, which the user fills in:
#   {"api_key": "", "model": "hy-3d-3.6", "tex_res": "4k", "base": "https://tokenhub-intl.tencentcloudmaas.com"}
#   python hunyuan3d.py --check          one free call that proves the key is accepted
# A submit is PAID. The task id is saved by the caller before waiting, so a restart polls the same task instead of paying again.
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request

CONFIG = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'PropPipeline', 'app', 'hunyuan.json')
TEMPLATE = {'api_key': '', 'model': 'hy-3d-3.6', 'tex_res': '4k', 'base': 'https://tokenhub-intl.tencentcloudmaas.com'}
FACES = (1000, 2000000)


class HunyuanError(RuntimeError):
    pass


def settings():
    cfg = dict(TEMPLATE)
    try:
        with open(CONFIG, encoding='utf-8') as f:
            cfg.update({k: v for k, v in json.load(f).items() if k in TEMPLATE and v not in (None, '')})
    except (OSError, ValueError):
        pass
    cfg['api_key'] = os.environ.get('HUNYUAN_API_KEY') or cfg['api_key']
    return cfg


def configured():
    return bool(settings()['api_key'])


def ensure_template():
    """Create the settings file with an empty key (an existing file with a key is never touched). Returns its path."""
    try:
        with open(CONFIG, encoding='utf-8') as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = None
    if old is None or not (old.get('api_key') or old.get('secret_id') or old.get('secret_key')):
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        with open(CONFIG, 'w', encoding='utf-8') as f:
            json.dump(TEMPLATE, f, indent=1)
    return CONFIG


def call(path, body, cfg=None, timeout=60):
    cfg = cfg or settings()
    if not cfg['api_key']:
        raise HunyuanError('The Hunyuan API key is not set (%s).' % CONFIG)
    base = str(cfg['base']).rstrip('/')
    if not base.startswith('https://'):
        raise HunyuanError('The Hunyuan address must be https.')
    req = urllib.request.Request(base + path, data=json.dumps(body).encode('utf-8'), method='POST', headers={
        'Authorization': 'Bearer ' + cfg['api_key'], 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            resp = json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        detail = ''
        try:
            d = json.loads(e.read().decode('utf-8', 'replace'))
            err = d.get('error') if isinstance(d.get('error'), dict) else d
            detail = '%s %s' % (err.get('code', ''), err.get('message', ''))
        except (ValueError, AttributeError):
            pass
        raise HunyuanError('HTTP %s %s' % (e.code, detail.strip()))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise HunyuanError('Could not reach Hunyuan: %s' % e)
    if isinstance(resp.get('error'), dict):
        raise HunyuanError('%s %s' % (resp['error'].get('code', ''), resp['error'].get('message', '')))
    return resp


def check():
    """Free: asks for a task that does not exist. 401/403 mean the key is refused; any other answer means it works."""
    try:
        call('/v1/api/3d/query', {'model': settings()['model'], 'id': '0'})
    except HunyuanError as e:
        msg = str(e)
        if msg.startswith(('HTTP 401', 'HTTP 403')) or 'is not set' in msg or 'Could not reach' in msg:
            return False, msg
    return True, 'ok'


def submit(image_path, face_count, pbr=True, cfg=None):
    """PAID. Returns the task id."""
    cfg = cfg or settings()
    with open(image_path, 'rb') as f:
        data = f.read()
    if len(data) > 6 * 1024 * 1024:
        raise HunyuanError('The image is too large for Hunyuan (6 MB at most).')
    body = {'model': cfg['model'], 'image_base64': base64.b64encode(data).decode('ascii'), 'generate_type': 'Normal',
            'face_count': max(FACES[0], min(FACES[1], int(face_count))), 'enable_pbr': bool(pbr),
            'tex_res': cfg['tex_res'], 'tex_fmt': 'png'}      # bake_lighting stays off: an albedo texture, no baked light
    r = call('/v1/api/3d/submit', body, cfg, timeout=180)
    if not r.get('id'):
        raise HunyuanError('Hunyuan gave no job id: %s' % json.dumps(r)[:200])
    return r['id']


def result_url(resp):
    files = resp.get('data') or []
    for want in ('glb', 'fbx'):
        for f in files:
            if str(f.get('type', '')).lower() == want and f.get('url'):
                return f['url'], want
    return None, ','.join(str(f.get('type')) for f in files)


def wait(job_id, on_step=None, timeout_s=2400, poll_s=10, cfg=None, stop=None):
    """Poll until completed. Returns (url, type). Free."""
    cfg = cfg or settings()
    t0, last = time.time(), None
    labels = {'queued': 'Hunyuan: queued', 'in_progress': 'Hunyuan: making the model', 'completed': 'Hunyuan: model ready'}
    while time.time() - t0 < timeout_s:
        if stop and stop():
            raise HunyuanError('cancelled')
        r = call('/v1/api/3d/query', {'model': cfg['model'], 'id': job_id}, cfg)
        st = r.get('status')
        if st != last and on_step:
            on_step(labels.get(st, 'Hunyuan: %s' % st))
        last = st
        if st == 'completed':
            url, kind = result_url(r)
            if not url:
                raise HunyuanError('Hunyuan finished but no .glb file came back (got: %s).' % kind)
            return url, kind
        if st == 'failed':
            err = r.get('error') or {}
            raise HunyuanError('The Hunyuan job failed: %s' % (err.get('message') if isinstance(err, dict) else err or ''))
        time.sleep(poll_s)
    raise HunyuanError('Hunyuan timed out (%d min)' % (timeout_s // 60))


if __name__ == '__main__':
    if '--check' in sys.argv:
        ok, msg = check()
        sys.stdout.buffer.write(('Hunyuan OK\n' if ok else 'Hunyuan ERROR: %s\n' % msg).encode('utf-8'))
        sys.exit(0 if ok else 1)
    print('python hunyuan3d.py --check')
