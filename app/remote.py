# Companion mode (2026-12-07): MenaProp on an iPad (or any browser) through a Cloudflare Tunnel to a PC where the app
# is open. The app itself stays bound to 127.0.0.1; cloudflared (Cloudflare's connector, run by the app with the
# tunnel's token) carries the requests for this PC's public name (e.g. pc1.menaworks.xyz) to it. Three locks:
#   1. Cloudflare Access in front of the name (the team's e-mails only): a request through the tunnel without Access's
#      header (Cf-Access-Jwt-Assertion) is refused, so the app is never used without that gate.
#   2. A paired device: a 6-digit code shown on the PC (5 minutes, 5 tries) gives the browser a long random key in a
#      cookie; only its SHA-256 is kept (devices.json next to the shared objects when sharing is on, so one pairing
#      works on every PC of the team; else in the app folder). Any device can be removed on a PC.
#   3. Follow and approve only (first version): the object list, chats, approval cards, results and the 3D view. No
#      new objects, no setup, no deleting, no opening folders; paid steps still wait for their card's OK.
import hashlib
import json
import os
import re
import secrets
import threading
import time
import uuid

COOKIE = 'mp_dev'
PAIR_TTL = 300
PAIR_TRIES = 5
LOCK = threading.Lock()
PAIR = {'code': None, 'until': 0, 'tries': 0}

# what a paired device may do (the page's own files are served before any check)
GET_OK = re.compile(r'/(api/ping|api/state|files/[0-9a-f]{10}/.+|hf/[0-9a-fA-F-]{8,64}|prism/preview)$')
POST_OK = re.compile(r'/(api/jobs/[0-9a-f]{10}/(chat|confirm|chatstop|threads)|api/master/chat|api/notes)$')


def host_of(headers):
    return (headers.get('Host') or '').split(':')[0].strip().lower()


def is_remote(headers, remote_host):
    """A request that came through the tunnel: for this PC's public name (or carrying Cloudflare's headers)."""
    h = host_of(headers)
    return bool(remote_host and h == remote_host.lower()) or bool(headers.get('Cf-Connecting-IP'))


def access_ok(headers):
    """Cloudflare Access let it through (its signed header is there; Access is set up for the name)."""
    return bool((headers.get('Cf-Access-Jwt-Assertion') or '').strip())


def _hash(key):
    return hashlib.sha256(key.encode('utf-8')).hexdigest()


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        return d.get('devices') if isinstance(d, dict) and isinstance(d.get('devices'), list) else []
    except (OSError, ValueError):
        return []


def _write(path, devices):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.%s.tmp' % uuid.uuid4().hex[:6]
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'devices': devices}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def cookie_key(headers):
    for part in (headers.get('Cookie') or '').split(';'):
        k, _, v = part.strip().partition('=')
        if k == COOKIE and re.fullmatch(r'[A-Za-z0-9_-]{40,100}', v):
            return v
    return None


def device_for(headers, path):
    """The paired device this request comes from, or None."""
    key = cookie_key(headers)
    if not key:
        return None
    h = _hash(key)
    return next((d for d in load(path) if secrets.compare_digest(d.get('hash', ''), h)), None)


def pair_start():
    """A new one-time code to type on the device (the old one stops working)."""
    with LOCK:
        PAIR.update(code='%06d' % secrets.randbelow(1000000), until=time.time() + PAIR_TTL, tries=0)
        return {'code': PAIR['code'], 'seconds': PAIR_TTL}


def pair_finish(path, code, name, by):
    """The code typed on the device -> its key (only its hash is kept). Raises ValueError."""
    with LOCK:
        if not PAIR['code'] or time.time() > PAIR['until']:
            raise ValueError('No pairing code is open. On the PC: bell menu, Companion, Pair a device.')
        PAIR['tries'] += 1
        if not secrets.compare_digest(str(code or '').strip(), PAIR['code']):
            if PAIR['tries'] >= PAIR_TRIES:
                PAIR.update(code=None, until=0)
                raise ValueError('Wrong code too many times; make a new one on the PC.')
            raise ValueError('Wrong code.')
        PAIR.update(code=None, until=0)
        key = secrets.token_urlsafe(48)
        devices = load(path)
        devices.append({'id': uuid.uuid4().hex[:8], 'name': (str(name or '').strip() or 'Device')[:60], 'hash': _hash(key),
                        'paired_on': str(by)[:80], 't': int(time.time() * 1000)})
        _write(path, devices[-50:])
        return key


def remove(path, dev_id):
    with LOCK:
        devices = [d for d in load(path) if d.get('id') != dev_id]
        _write(path, devices)
        return devices


def public(path):
    return [{k: d.get(k) for k in ('id', 'name', 'paired_on', 't')} for d in load(path)]


def allowed(method, path):
    """Follow and approve: what a paired device may call."""
    return bool((GET_OK if method == 'GET' else POST_OK).fullmatch(path))


def set_cookie(key):
    # the cookie is sent to every PC of the team under the same domain (pc1.example.com, pc2.example.com...)
    return '%s=%s; Max-Age=31536000; Path=/; Secure; HttpOnly; SameSite=Lax' % (COOKIE, key)


PAIR_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MenaProp</title><link rel="manifest" href="/manifest.json"><meta name="apple-mobile-web-app-capable" content="yes">
<link rel="apple-touch-icon" href="/logos/menaprop.png"><style>
@font-face{font-family:Manrope;src:url(/fonts/Manrope.ttf) format("truetype");font-weight:200 800}
html,body{height:100%;margin:0}body{display:grid;place-items:center;font:15px/1.5 Manrope,system-ui,sans-serif;color:#1f1d1b;
background:radial-gradient(60% 55% at 0% 0%,#f6e1d6 0,transparent 70%),radial-gradient(60% 55% at 100% 100%,#f6e3da 0,transparent 70%),#efc6b2}
.c{width:min(420px,90vw);padding:32px 28px;border-radius:24px;background:#fafaf9;text-align:center;box-shadow:0 24px 60px rgba(122,58,26,.15)}
img{width:56px;height:56px}h1{margin:12px 0 4px;font-size:22px;font-weight:600}p{margin:0 0 16px;color:#7a7a7a}
input{width:100%;box-sizing:border-box;height:52px;margin:6px 0;padding:0 14px;border:1px solid #e4e4e4;border-radius:14px;font:inherit;font-size:18px;text-align:center}
#code{letter-spacing:.4em;font-size:24px}button{width:100%;height:50px;margin-top:8px;border:0;border-radius:14px;background:#f07a45;color:#fff;font:inherit;font-weight:650;font-size:16px}
.e{color:#b4401f;min-height:1.5em;margin-top:10px}</style>
<div class="c"><img src="/logos/menaprop.png" alt=""><h1>Pair this device</h1><p>On the PC: bell menu, Companion, <b>Pair a device</b>. Type the code it shows.</p>
<input id="code" inputmode="numeric" maxlength="6" autocomplete="one-time-code" placeholder="000000"><input id="name" placeholder="Name of this device (e.g. Naci's iPad)">
<button id="go">Pair</button><div class="e" id="err"></div></div>
<script>
document.getElementById('go').onclick = async () => {
  const r = await fetch('/api/pair', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({code: document.getElementById('code').value, name: document.getElementById('name').value})});
  const d = await r.json().catch(() => ({}));
  if (r.ok) location.replace('/'); else document.getElementById('err').textContent = d.error || 'Pairing failed.';
};
</script></html>"""

MANIFEST = {'name': 'MenaProp', 'short_name': 'MenaProp', 'start_url': '/', 'display': 'standalone',
            'background_color': '#ececec', 'theme_color': '#efc6b2',
            'icons': [{'src': '/logos/menaprop.png', 'sizes': '512x512', 'type': 'image/png'}]}


# ------------------------------------------------------------------ the tunnel (cloudflared, run by the app)
TUNNEL = {'proc': None, 'state': 'off', 'error': '', 'log': []}


def tunnel_start(exe, token, on_line=None):
    """Run cloudflared with the tunnel's token (given in the environment, never on the command line or in a file)."""
    import subprocess
    tunnel_stop()
    if not exe or not os.path.isfile(exe):
        raise ValueError('cloudflared is not on this computer yet.')
    if not re.fullmatch(r'[A-Za-z0-9_=+/.-]{40,4000}', str(token or '')):
        raise ValueError('That does not look like a tunnel token.')
    p = subprocess.Popen([exe, 'tunnel', '--no-autoupdate', 'run'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, text=True, encoding='utf-8', errors='replace',
                         env=dict(os.environ, TUNNEL_TOKEN=token),
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    TUNNEL.update(proc=p, state='starting', error='', log=[])

    def read():
        for line in p.stdout:
            line = re.sub(r'(token|eyJ)[A-Za-z0-9_=+/.-]{20,}', r'\1…', line.strip())[:300]   # never keep a token
            TUNNEL['log'] = (TUNNEL['log'] + [line])[-30:]
            if 'Registered tunnel connection' in line:
                TUNNEL['state'] = 'on'
            if on_line:
                on_line(line)
        if TUNNEL.get('proc') is p:
            TUNNEL.update(state='off', error='cloudflared stopped (exit %s).' % p.wait())
    threading.Thread(target=read, daemon=True).start()


def tunnel_stop():
    p = TUNNEL.get('proc')
    TUNNEL.update(proc=None, state='off')
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(5)
        except Exception:  # noqa: BLE001
            p.kill()
