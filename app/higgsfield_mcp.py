# Direct, read-only Higgsfield access for the MenaProp app (2026-12-05): the app talks to Higgsfield's MCP server itself
# (https://mcp.higgsfield.ai/mcp, streamable HTTP, JSON-RPC). This is the only way the app reads Higgsfield: the user
# connects once ("Connect Higgsfield"), then browsing takes a fraction of a second.
#
# Sign-in is OAuth 2.1 with PKCE, as the server's metadata describes it:
#   1. the app registers itself once as a public client (dynamic client registration; no client secret),
#   2. connect_url() gives the address of Higgsfield's own consent page; the USER approves there in their browser,
#   3. Higgsfield redirects to http://127.0.0.1:<app port>/hf/callback and finish() swaps the code for tokens.
# The tokens are kept only on this machine, encrypted for this Windows user (DPAPI), in
# %LOCALAPPDATA%\PropPipeline\app\hf_auth.bin. They are never written to the repo, job records, logs or the page.
# The token is not limited to reading by Higgsfield: the limit is this file, which can only call the tools in READ.
import base64
import ctypes
import ctypes.wintypes
import hashlib
import json
import os
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.parse
import urllib.request


MCP_URL = 'https://mcp.higgsfield.ai/mcp'
META_URL = 'https://mcp.higgsfield.ai/.well-known/oauth-authorization-server'
SCOPE = 'openid email offline_access'
APP_DIR = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'PropPipeline', 'app')
CLIENT_FILE = os.path.join(APP_DIR, 'hf_client.json')       # client id + endpoints (not secret)
AUTH_FILE = os.path.join(APP_DIR, 'hf_auth.bin')            # tokens, DPAPI-encrypted
PORTS = range(8765, 8785)                                   # the app's own ports: every one is a registered redirect
HOSTS = ('.cloudfront.net', '.higgsfield.ai')          # where Higgsfield serves result files
UUID = re.compile(r'[0-9a-fA-F-]{36}')
# job_display, with the image's folder: also the images a teammate made and shared into the folder (2026-12-10).
# show_generation_by_ids only knows this account's own images: shared folders looked empty in the picker.
READ = ('list_workspaces', 'list_projects', 'list_folders', 'list_project_assets', 'job_display', 'balance')
LOOKUPS = 6                                                 # images asked at the same time
LOCK = threading.RLock()
PENDING = {}                                                # state -> {verifier, redirect, t}
SESSION = {'id': None, 't': 0}


class HfError(RuntimeError):
    pass


# ------------------------------------------------------------------ token storage (Windows DPAPI)
class _Blob(ctypes.Structure):
    _fields_ = [('cbData', ctypes.wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]


def _dpapi(data, protect):
    buf = ctypes.create_string_buffer(data, len(data))
    src, dst = _Blob(len(data), buf), _Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(dst)):
        raise HfError('Windows could not %s the Higgsfield sign-in.' % ('protect' if protect else 'read'))
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(dst.pbData)


def _tokens():
    try:
        with open(AUTH_FILE, 'rb') as f:
            return json.loads(_dpapi(f.read(), False).decode('utf-8'))
    except (OSError, ValueError, HfError):
        return None


def _save_tokens(tok):
    os.makedirs(APP_DIR, exist_ok=True)
    tmp = AUTH_FILE + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(_dpapi(json.dumps(tok).encode('utf-8'), True))
    os.replace(tmp, AUTH_FILE)


def connected():
    return _tokens() is not None


def disconnect():
    with LOCK:
        SESSION.update(id=None)
        for f in (AUTH_FILE,):
            try:
                os.remove(f)
            except OSError:
                pass


# ------------------------------------------------------------------ http
def _http(url, data=None, headers=None, form=False, timeout=40):
    body = None
    h = {'Accept': 'application/json', 'User-Agent': 'MenaProp'}
    if data is not None:
        body = (urllib.parse.urlencode(data) if form else json.dumps(data)).encode('utf-8')
        h['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
    h.update(headers or {})
    req = urllib.request.Request(url, data=body, headers=h, method='POST' if body is not None else 'GET')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode('utf-8', 'replace')
    except (urllib.error.URLError, OSError) as e:
        raise HfError('Could not reach Higgsfield: %s' % e)


def _client():
    """The app's OAuth client at Higgsfield (registered once)."""
    try:
        with open(CLIENT_FILE, encoding='utf-8') as f:
            c = json.load(f)
        if c.get('client_id') and c.get('token_endpoint'):
            return c
    except (OSError, ValueError):
        pass
    st, _, text = _http(META_URL)
    if st != 200:
        raise HfError('Higgsfield sign-in information is not available (HTTP %s).' % st)
    meta = json.loads(text)
    for k in ('authorization_endpoint', 'token_endpoint', 'registration_endpoint'):
        if not str(meta.get(k, '')).startswith('https://'):
            raise HfError('Higgsfield sign-in information is incomplete (%s).' % k)
    st, _, text = _http(meta['registration_endpoint'], {
        'client_name': 'MenaProp', 'redirect_uris': ['http://127.0.0.1:%d/hf/callback' % p for p in PORTS],
        'grant_types': ['authorization_code', 'refresh_token'], 'response_types': ['code'],
        'token_endpoint_auth_method': 'none', 'scope': SCOPE, 'application_type': 'native'})
    if st not in (200, 201):
        raise HfError('Higgsfield did not accept the app as a client (HTTP %s): %s' % (st, text[:200]))
    reg = json.loads(text)
    c = {'client_id': reg['client_id'], 'authorization_endpoint': meta['authorization_endpoint'],
         'token_endpoint': meta['token_endpoint'], 'registered': int(time.time())}
    os.makedirs(APP_DIR, exist_ok=True)
    with open(CLIENT_FILE, 'w', encoding='utf-8') as f:
        json.dump(c, f, indent=1)
    return c


def connect_url(port):
    """Address of Higgsfield's consent page for this app (the user opens it and approves)."""
    if port not in PORTS:
        raise HfError('The app is running on an unexpected port.')
    c = _client()
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).decode('ascii').rstrip('=')
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).decode('ascii').rstrip('=')
    state = secrets.token_urlsafe(24)
    redirect = 'http://127.0.0.1:%d/hf/callback' % port
    with LOCK:
        for k in [k for k, v in PENDING.items() if time.time() - v['t'] > 900]:
            PENDING.pop(k, None)
        PENDING[state] = {'verifier': verifier, 'redirect': redirect, 't': time.time()}
    return c['authorization_endpoint'] + '?' + urllib.parse.urlencode({
        'response_type': 'code', 'client_id': c['client_id'], 'redirect_uri': redirect, 'scope': SCOPE, 'state': state,
        'code_challenge': challenge, 'code_challenge_method': 'S256', 'resource': MCP_URL})


def finish(state, code):
    """The redirect came back: swap the code for tokens."""
    with LOCK:
        p = PENDING.pop(state, None)
    if not p or not code:
        raise HfError('This sign-in link is not valid any more. Press Connect again.')
    c = _client()
    st, _, text = _http(c['token_endpoint'], {'grant_type': 'authorization_code', 'code': code, 'redirect_uri': p['redirect'],
                                              'client_id': c['client_id'], 'code_verifier': p['verifier'], 'resource': MCP_URL}, form=True)
    if st != 200:
        raise HfError('Higgsfield did not complete the sign-in (HTTP %s).' % st)
    _store(json.loads(text), None)


def _store(tok, old):
    if not tok.get('access_token'):
        raise HfError('Higgsfield returned no access.')
    _save_tokens({'access_token': tok['access_token'], 'refresh_token': tok.get('refresh_token') or (old or {}).get('refresh_token'),
                  'expires': time.time() + float(tok.get('expires_in') or 3600) - 60})
    SESSION.update(id=None)


def _access(force_refresh=False):
    with LOCK:
        tok = _tokens()
        if not tok:
            raise HfError('Higgsfield is not connected.')
        if not force_refresh and time.time() < tok.get('expires', 0):
            return tok['access_token']
        if not tok.get('refresh_token'):
            disconnect()
            raise HfError('The Higgsfield sign-in expired. Connect again.')
        c = _client()
        st, _, text = _http(c['token_endpoint'], {'grant_type': 'refresh_token', 'refresh_token': tok['refresh_token'],
                                                  'client_id': c['client_id'], 'resource': MCP_URL}, form=True)
        if st in (400, 401):          # the refresh token is refused: the sign-in is really over
            disconnect()
            raise HfError('The Higgsfield sign-in expired. Connect again.')
        if st != 200:                 # busy / rate limited: keep the sign-in, try again later
            raise HfError('Higgsfield could not renew the sign-in right now (HTTP %s). Try again.' % st)
        _store(json.loads(text), tok)
        return _tokens()['access_token']


# ------------------------------------------------------------------ MCP (streamable HTTP)
def _rpc(method, params=None, notify=False, retry=True):
    body = {'jsonrpc': '2.0', 'method': method}
    if params is not None:
        body['params'] = params
    if not notify:
        body['id'] = secrets.randbelow(10 ** 9)
    headers = {'Authorization': 'Bearer ' + _access(), 'Accept': 'application/json, text/event-stream',
               'MCP-Protocol-Version': '2025-06-18'}
    if SESSION['id'] and method != 'initialize':
        headers['Mcp-Session-Id'] = SESSION['id']
    st, hdrs, text = _http(MCP_URL, body, headers, timeout=90)
    if st == 401 and retry:
        _access(force_refresh=True)
        return _rpc(method, params, notify, retry=False)
    if st in (400, 404) and retry and method != 'initialize' and SESSION['id']:      # the server forgot the session
        SESSION.update(id=None)
        _session()
        return _rpc(method, params, notify, retry=False)
    if st not in (200, 202):
        raise HfError('Higgsfield answered HTTP %s.' % st)
    sid = next((v for k, v in hdrs.items() if k.lower() == 'mcp-session-id'), None)
    if sid:
        SESSION.update(id=sid, t=time.time())
    if notify:
        return None
    msg = None
    if 'text/event-stream' in next((v for k, v in hdrs.items() if k.lower() == 'content-type'), ''):
        for line in text.splitlines():
            if line.startswith('data:'):
                try:
                    m = json.loads(line[5:].strip())
                except ValueError:
                    continue
                if m.get('id') == body['id']:
                    msg = m
    else:
        try:
            msg = json.loads(text)
        except ValueError:
            msg = None
    if not isinstance(msg, dict):
        raise HfError('Higgsfield sent an answer the app could not read.')
    if msg.get('error'):
        raise HfError('Higgsfield: %s' % str(msg['error'].get('message'))[:200])
    return msg.get('result') or {}


def _session():
    with LOCK:
        if SESSION['id'] and time.time() - SESSION['t'] < 1500:
            return
        SESSION.update(id=None)
        _rpc('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {},
                            'clientInfo': {'name': 'MenaProp', 'version': '1'}})
        _rpc('notifications/initialized', notify=True)
        SESSION['t'] = time.time()


def call(tool, args):
    """One read-only tool call; returns the tool's JSON."""
    if tool not in READ:
        raise HfError('The app only reads from Higgsfield (%s is not allowed).' % tool)
    _session()
    res = _rpc('tools/call', {'name': tool, 'arguments': args})
    if isinstance(res.get('structuredContent'), dict) and not res.get('isError'):
        return res['structuredContent']
    text = ''.join(c.get('text', '') for c in res.get('content') or [] if isinstance(c, dict) and c.get('type') == 'text')
    if res.get('isError'):
        raise HfError('Higgsfield: %s' % text[:200])
    try:
        return json.loads(text)
    except ValueError:
        raise HfError('Higgsfield sent a result the app could not read.')


def ok_url(u, kinds=('png', 'jpg', 'jpeg', 'webp')):
    """https on a Higgsfield file host, an image file (or another kind of file: kinds)."""
    try:
        p = urllib.parse.urlparse(str(u))
    except ValueError:
        return False
    return (p.scheme == 'https' and (p.hostname or '').endswith(HOSTS)
            and p.path.lower().rsplit('.', 1)[-1] in kinds)


# ------------------------------------------------------------------ the two reads the picker needs
def projects():
    ws = next((w.get('id') for w in call('list_workspaces', {}).get('workspaces') or [] if w.get('is_selected')), None)
    if not ws:
        raise HfError('No Higgsfield workspace is selected.')
    items, cursor = [], None
    for _ in range(20):
        page = call('list_projects', dict({'workspace_id': ws, 'size': 50}, **({'cursor': cursor} if cursor else {})))
        items += page.get('items') or []
        cursor = page.get('cursor')
        if not page.get('has_more') or not cursor:
            break
    return {'workspace_id': ws,
            'projects': [{'id': str(i['project_id']), 'name': str(i.get('name') or '?')[:120]} for i in items if i.get('project_id')]}


def images(workspace_id, project_id, cursor=None, folder_id=None, size=24):
    base = {'workspace_id': workspace_id, 'project_id': project_id}
    folders = []
    if not cursor:
        page = call('list_folders', dict(base, size=50, **({'parent_folder_id': folder_id} if folder_id else {})))
        folders = [{'id': str(f['folder_id']), 'name': str(f.get('name') or '?')[:120]} for f in page.get('items') or []
                   if UUID.fullmatch(str(f.get('folder_id', '')))]
    args = dict(base, output_kinds=['image'], source_types=['job'], statuses=['completed'], size=size)
    if folder_id:
        args['folder_id'] = folder_id
    if cursor:
        args['cursor'] = cursor
    assets = call('list_project_assets', args)
    items = [i for i in assets.get('items') or [] if UUID.fullmatch(str(i.get('item_id') or ''))]

    def one(i):
        g = _job(i['item_id'], i.get('folder_id'))
        res = (g or {}).get('results') or {}
        url = res.get('rawUrl')
        if not ok_url(url):
            return None
        thumb = res.get('minUrl')
        out = {'id': str(i['item_id']), 'url': url, 'thumb': thumb if ok_url(thumb) else url, 'liked': bool(g.get('liked'))}
        if UUID.fullmatch(str(i.get('folder_id') or '')):
            out['folder'] = str(i['folder_id'])
        return out
    if items:
        _session()                                          # one session before the lookups run side by side
        with ThreadPoolExecutor(min(LOOKUPS, len(items))) as pool:
            found = list(pool.map(one, items))
    else:
        found = []
    return {'images': [x for x in found if x],
            'cursor': assets.get('cursor') if assets.get('has_more') else None, 'folders': folders}


def _job(gen_id, folder_id=None):
    """One image's record (prompt, results, ...), asked with its folder so a shared image is found too; None when
    Higgsfield does not give it."""
    args = {'id': str(gen_id)}
    if UUID.fullmatch(str(folder_id or '')):
        args['folder_id'] = str(folder_id)
    try:
        r = call('job_display', args)
    except HfError:
        return None
    return next((x for x in r.get('results') or r.get('items') or [] if str(x.get('id')) == str(gen_id)), None)


def min_url(url, kind):
    """The small webp Higgsfield keeps next to a generated image (..._<id>.png -> ..._<id>_min.webp); uploads have none."""
    if str(kind or '').endswith('_job') and re.search(r'/hf_[^/]+\.(png|jpe?g|webp)$', str(url)):
        return re.sub(r'\.(png|jpe?g|webp)$', '_min.webp', url)
    return url


def generation(gen_id, folder_id=None):
    """One generation's prompt and the images it was made from (its references): {prompt, model, refs: [{id, url,
    thumb, kind}]}. A read; spends nothing. A teammate's image shared into a folder comes without its prompt."""
    if not UUID.fullmatch(str(gen_id)):
        raise HfError('Not a Higgsfield generation id.')
    g = _job(gen_id, folder_id)
    if not g:
        raise HfError('Higgsfield did not return that image.')
    p = g.get('params') or {}
    raw = list(p.get('input_images') or [])
    if isinstance(p.get('input_image'), dict):
        raw.append(p['input_image'])
    refs, seen = [], set()
    for x in raw:
        if not isinstance(x, dict):
            continue
        rid, url = str(x.get('id') or ''), x.get('url')
        if not UUID.fullmatch(rid) or rid in seen or not ok_url(url):
            continue
        seen.add(rid)
        thumb = min_url(url, x.get('type'))
        refs.append({'id': rid, 'url': url, 'thumb': thumb if ok_url(thumb) else url, 'kind': str(x.get('type') or '')[:40]})
    keep = {k: str(p[k])[:20] for k in KEEP_PARAMS if isinstance(p.get(k), (str, int)) and str(p[k])}
    pay = g.get('payment') or {}
    return {'prompt': str(p.get('prompt') or '')[:4000], 'model': str(g.get('model') or '')[:60], 'refs': refs[:40],
            'params': keep, 'credits': pay.get('credits') if isinstance(pay.get('credits'), (int, float)) else None}


KEEP_PARAMS = ('aspect_ratio', 'resolution', 'quality', 'variant')    # what a remake needs to look like the source


# ------------------------------------------------------------------ the one thing the app makes on Higgsfield (2026-12-06)
# A clean prop image: the concept redrawn alone on white, for the 3D generator. Only these calls, only from
# server.clean_image(), and only after the user pressed the button that shows the model and its credits.
WRITE = ('estimate_image_cost', 'media_upload', 'media_confirm', 'generate_image', 'jobs_wait',
         'estimate_video_cost', 'generate_video')          # videos: a character's reference clips (2026-12-09)
UPLOAD_HOSTS = ('.higgsfield.ai',)


def call_write(tool, args):
    if tool not in WRITE:
        raise HfError('The app does not make %s on Higgsfield.' % tool)
    _session()
    res = _rpc('tools/call', {'name': tool, 'arguments': args})
    if isinstance(res.get('structuredContent'), dict) and not res.get('isError'):
        return res['structuredContent']
    text = ''.join(c.get('text', '') for c in res.get('content') or [] if isinstance(c, dict) and c.get('type') == 'text')
    if res.get('isError'):
        raise HfError('Higgsfield: %s' % text[:300])
    try:
        return json.loads(text)
    except ValueError:
        raise HfError('Higgsfield sent a result the app could not read.')


def estimate(model, params):
    r = call_write('estimate_image_cost', {'params': dict(params, model=model)})
    return (r.get('cost') or {}).get('credits')


def upload_image(data, ext):
    """Bytes of a PNG / JPG / WebP -> a Higgsfield media id (presigned PUT, then confirm). The link is never logged."""
    ct = {'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'webp': 'image/webp'}[ext]
    up = (call_write('media_upload', {'filename': 'menaprop_concept.' + ext, 'content_type': ct}).get('uploads') or [{}])[0]
    url, mid = up.get('upload_url') or '', up.get('media_id') or ''
    p = urllib.parse.urlparse(url)
    if p.scheme != 'https' or not (p.hostname or '').endswith(UPLOAD_HOSTS) or not UUID.fullmatch(str(mid)):
        raise HfError('Higgsfield gave no usable upload address.')
    # a named User-Agent: Higgsfield's upload host (behind Cloudflare) refuses Python's default one (error 1010)
    req = urllib.request.Request(url, data=data, method='PUT', headers={'Content-Type': ct, 'User-Agent': 'MenaProp'})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            if r.status not in (200, 201):
                raise HfError('The upload to Higgsfield failed (HTTP %s).' % r.status)
    except urllib.error.HTTPError as e:
        raise HfError('The upload to Higgsfield failed (HTTP %s).' % e.code)
    except (urllib.error.URLError, OSError) as e:
        raise HfError('Could not reach Higgsfield: %s' % e)
    call_write('media_confirm', {'type': 'image', 'media_id': mid})
    return mid


def generate(model, params, ref_id, prompt):
    """One image from references (media ids or finished generations' ids; one id, a list, or none). Returns the job id."""
    ids = [ref_id] if isinstance(ref_id, str) else list(ref_id or [])
    args = dict(params, model=model, prompt=prompt, use_unlim=False)
    if ids:
        args['medias'] = [{'value': i, 'role': 'image_references'} for i in ids]
    r = call_write('generate_image', {'params': args})
    jid = ((r.get('results') or [{}])[0]).get('id')
    if not UUID.fullmatch(str(jid or '')):
        raise HfError('Higgsfield did not start the image: %s' % str(r)[:200])
    return jid


VIDEO_MODEL = 'minimax_h3'        # a character's reference clips (MiniMax H3: image references + first / last frame)


def video_params(media_id, prompt, seconds=8):
    """The same request as the local H3 run: the four-view picture as reference, first and last frame."""
    return {'model': VIDEO_MODEL, 'prompt': prompt, 'duration': int(seconds), 'aspect_ratio': '16:9',
            'medias': [{'value': media_id, 'role': 'image_references'}, {'value': media_id, 'role': 'start_image'},
                       {'value': media_id, 'role': 'end_image'}]}


def video_estimate(seconds=8):
    r = call_write('estimate_video_cost', {'params': {'model': VIDEO_MODEL, 'duration': int(seconds), 'aspect_ratio': '16:9'}})
    c = (r.get('cost') or {}).get('credits') if isinstance(r.get('cost'), dict) else r.get('credits')
    return c if isinstance(c, (int, float)) else None


def video_generate(params):
    """One video; returns the job id. Paid: only after the user's OK in the app."""
    r = call_write('generate_video', {'params': dict(params, use_unlim=False)})
    jid = ((r.get('results') or [{}])[0]).get('id') or r.get('job_id')
    if not UUID.fullmatch(str(jid or '')):
        raise HfError('Higgsfield did not start the video: %s' % str(r)[:200])
    return jid


def wait(job_id, timeout_s=300, kinds=('png', 'jpg', 'jpeg', 'webp')):
    """Until the job ends; returns the result file's address (an image unless kinds says otherwise)."""
    end = time.time() + timeout_s
    while time.time() < end:
        r = call_write('jobs_wait', {'jobs': [{'index': 0, 'job_id': job_id}], 'timeout_seconds': 15})
        j = (r.get('jobs') or [{}])[0]
        st = j.get('status')
        if st == 'completed':
            if not ok_url(j.get('result_url'), kinds):
                raise HfError('Higgsfield finished, but the result is not a file the app can take.')
            return j['result_url']
        if st in ('failed', 'nsfw', 'ip_detected', 'canceled', 'cancelled'):
            raise HfError('Higgsfield could not make the image (%s%s).' % (st, (': ' + str(j.get('error'))[:160]) if j.get('error') else ''))
        time.sleep(max(1, min(10, int(r.get('poll_after_seconds') or 3))))
    raise HfError('Higgsfield did not finish the image in %d minutes.' % (timeout_s // 60))
