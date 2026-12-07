# Companion mode (2026-12-07): MenaProp on an iPad (or any browser) through a Cloudflare Tunnel to a PC where the app
# is open. The app itself stays bound to 127.0.0.1; cloudflared (Cloudflare's connector, run by the app with the
# tunnel's token) carries the requests for this PC's public name (e.g. pc1.menaworks.xyz) to it. Three locks:
#   1. Cloudflare Access in front of the name (the team's e-mails only): every request through the tunnel must carry
#      Access's signed token (Cf-Access-Jwt-Assertion), checked here with the team's public keys and AUD tag.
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
POST_OK = re.compile(r'/(api/jobs/[0-9a-f]{10}/(chat|confirm|chatstop|threads|notes)|api/master/chat|api/notes'
                     r'|api/prism/library|api/prism-projects|api/whatsnew)$')    # the last three only read


def host_of(headers):
    return (headers.get('Host') or '').split(':')[0].strip().lower()


def is_remote(headers, remote_host):
    """A request that came through the tunnel: for this PC's public name (or carrying Cloudflare's headers)."""
    h = host_of(headers)
    return bool(remote_host and h == remote_host.lower()) or bool(headers.get('Cf-Connecting-IP'))


# ---- Cloudflare Access's token (a JWT, RS256), checked with Cloudflare's public keys for the team: signed by Access,
# for this application (its AUD tag), from the team's issuer, not expired. Standard library only (RSA by pow()).
CERTS = {}                                   # team -> {'t': fetched, 'keys': {kid: (n, e)}}
SHA256_INFO = bytes.fromhex('3031300d060960864801650304020105000420')


def _b64(s):
    import base64
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))


def _int(b):
    return int.from_bytes(b, 'big')


def team_url(team):
    return 'https://%s.cloudflareaccess.com' % team


def fetch_certs(team):
    """Access's public keys for the team (kid -> (n, e)), from its certs address."""
    import urllib.request
    with urllib.request.urlopen(urllib.request.Request(team_url(team) + '/cdn-cgi/access/certs',
                                                       headers={'User-Agent': 'MenaProp'}), timeout=8) as r:
        d = json.loads(r.read(200000).decode('utf-8'))
    return {k['kid']: (_int(_b64(k['n'])), _int(_b64(k['e']))) for k in d.get('keys') or []
            if k.get('kty') == 'RSA' and k.get('kid') and k.get('n') and k.get('e')}


def _key(team, kid):
    c = CERTS.get(team)
    if not c or (kid not in c['keys'] and time.time() - c['t'] > 60):   # new keys: Access rotates them
        try:
            CERTS[team] = c = {'t': time.time(), 'keys': fetch_certs(team)}
        except (OSError, ValueError, KeyError):
            return None
    return c['keys'].get(kid)


def rs256_ok(signing_input, sig, n, e):
    """RSASSA-PKCS1-v1_5 with SHA-256."""
    k = (n.bit_length() + 7) // 8
    if len(sig) != k:
        return False
    em = pow(_int(sig), e, n).to_bytes(k, 'big')
    t = SHA256_INFO + hashlib.sha256(signing_input).digest()
    return secrets.compare_digest(em, b'\x00\x01' + b'\xff' * (k - len(t) - 3) + b'\x00' + t)


def access_claims(headers, team, aud):
    """The checked claims of Access's token (email, ...), or None: wrong signature, another application, expired."""
    tok = (headers.get('Cf-Access-Jwt-Assertion') or '').strip()
    if not (tok and team and aud) or tok.count('.') != 2:
        return None
    try:
        h64, p64, s64 = tok.split('.')
        head, claims = json.loads(_b64(h64)), json.loads(_b64(p64))
        if head.get('alg') != 'RS256':
            return None
        key = _key(team, head.get('kid'))
        if not key or not rs256_ok((h64 + '.' + p64).encode('ascii'), _b64(s64), *key):
            return None
    except (ValueError, TypeError):
        return None
    auds = claims.get('aud') if isinstance(claims.get('aud'), list) else [claims.get('aud')]
    now = time.time()
    late = float(claims.get('exp') or 0) <= now - 30 or float(claims.get('nbf') or 0) > now + 30
    if aud not in auds or claims.get('iss') != team_url(team) or late:
        return None
    return claims


def access_ok(headers, team=None, aud=None):
    """Cloudflare Access let it through: its token is signed by Access for this team and application."""
    return access_claims(headers, team, aud) is not None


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
            raise ValueError('No pairing code is open. On the PC: settings menu (the gear), Companion, Pair a device.')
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
<title>MenaProp</title><link rel="manifest" href="/manifest.json" crossorigin="use-credentials"><meta name="apple-mobile-web-app-capable" content="yes">
<meta name="theme-color" content="#ececec"><link rel="apple-touch-icon" href="/logos/menaprop.png"><style>
@font-face{font-family:Manrope;src:url(/fonts/Manrope.ttf) format("truetype");font-weight:200 800}
*{-webkit-tap-highlight-color:transparent}html,body{height:100%;margin:0}body{display:grid;place-items:center;font:15px/1.5 Manrope,system-ui,sans-serif;color:#1f1d1b;
background:radial-gradient(60% 55% at 0% 0%,#f6e1d6 0,transparent 70%),radial-gradient(60% 55% at 100% 100%,#f6e3da 0,transparent 70%),#efc6b2}
.c{width:min(420px,90vw);padding:32px 28px;border-radius:24px;background:#fafaf9;text-align:center;box-shadow:0 24px 60px rgba(122,58,26,.15)}
img{width:56px;height:56px}h1{margin:12px 0 4px;font-size:22px;font-weight:600}p{margin:0 0 16px;color:#7a7a7a}
input{width:100%;box-sizing:border-box;height:52px;margin:6px 0;padding:0 14px;border:1px solid #e4e4e4;border-radius:14px;font:inherit;font-size:18px;text-align:center}
#code{letter-spacing:.4em;font-size:24px}button{width:100%;height:50px;margin-top:8px;border:0;border-radius:14px;background:#f07a45;color:#fff;font:inherit;font-weight:650;font-size:16px}
.e{color:#b4401f;min-height:1.5em;margin-top:10px}</style>
<div class="c"><img src="/logos/menaprop.png" alt=""><h1>Pair this device</h1><p>On the PC: settings menu (the gear), Companion, <b>Pair a device</b>. Type the code it shows.</p>
<input id="code" inputmode="numeric" maxlength="6" autocomplete="one-time-code" placeholder="000000"><input id="name" placeholder="Name of this device (e.g. Naci's phone)">
<button id="go">Pair</button><div class="e" id="err"></div></div>
<script>
document.getElementById('go').onclick = async () => {
  const r = await fetch('/api/pair', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({code: document.getElementById('code').value, name: document.getElementById('name').value})});
  const d = await r.json().catch(() => ({}));
  if (r.ok) location.replace('/'); else document.getElementById('err').textContent = d.error || 'Pairing failed.';
};
</script></html>"""

# The web app manifest. Behind Cloudflare Access every request needs the login cookie: the page asks for the manifest
# with it (crossorigin="use-credentials"), and the icons are inside the manifest (data: URLs), so Android never has to
# fetch them on its own (without the cookie they came back as the login page: "this app cannot be installed").
_MANIFEST = {}


def manifest(logo_png):
    if not _MANIFEST:
        import base64
        import io
        from PIL import Image

        def png(img):
            b = io.BytesIO()
            img.save(b, 'PNG', optimize=True)
            return 'data:image/png;base64,' + base64.b64encode(b.getvalue()).decode()
        logo = Image.open(logo_png).convert('RGBA')
        icons = [{'src': png(logo.resize((n, n), Image.LANCZOS)), 'sizes': '%dx%d' % (n, n), 'type': 'image/png',
                  'purpose': 'any'} for n in (192, 512)]
        for n in (192, 512):                         # maskable: the logo inside the safe circle on the brand colour
            bg = Image.new('RGBA', (n, n), (239, 198, 178, 255))
            k = int(n * 0.62)
            bg.alpha_composite(logo.resize((k, k), Image.LANCZOS), ((n - k) // 2, (n - k) // 2))
            icons.append({'src': png(bg), 'sizes': '%dx%d' % (n, n), 'type': 'image/png', 'purpose': 'maskable'})
        _MANIFEST.update({'id': '/', 'name': 'MenaProp', 'short_name': 'MenaProp', 'description': 'MenaProp companion',
                          'start_url': '/', 'scope': '/', 'display': 'fullscreen',
                          # full screen: the page under the whole screen, the system bars only when swiped in (Android
                          # has no transparent status bar for web apps; this is the closest); standalone where not
                          'display_override': ['fullscreen', 'standalone'],
                          'background_color': '#ececec', 'theme_color': '#ececec', 'icons': icons})
    return _MANIFEST


# a service worker with a fetch handler: what Android's "Install app" looks for; it passes every request through
SW = """self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', () => {});
"""
LINKS = ('<link rel="manifest" href="/manifest.json" crossorigin="use-credentials">'
         '<meta name="theme-color" content="#ececec"><meta name="mobile-web-app-capable" content="yes">'
         '<meta name="apple-mobile-web-app-capable" content="yes"><link rel="apple-touch-icon" href="/logos/menaprop.png">')


# ------------------------------------------------------------------ the tunnel (cloudflared, run by the app)
TUNNEL = {'proc': None, 'state': 'off', 'error': '', 'log': [], 'cleared': 0}
_JOB = [None]


def _kill_with_app(pid):
    """Put cloudflared in a Windows job object that dies with this app (KILL_ON_JOB_CLOSE): however the app ends (an
    update closing it, a crash, the task manager), cloudflared ends too. 2026-12-07: without it every app start left
    one more cloudflared on the same tunnel (14 on one PC); Cloudflare spread the requests over all of them, and the
    ones whose app was gone answered "Bad gateway". Windows only; elsewhere nothing happens."""
    if os.name != 'nt':
        return False
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]

    class IO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ('a', 'b', 'c', 'd', 'e', 'f')]

    class BASIC(ctypes.Structure):
        _fields_ = [('PerProcessUserTimeLimit', ctypes.c_longlong), ('PerJobUserTimeLimit', ctypes.c_longlong),
                    ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                    ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                    ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD), ('SchedulingClass', wintypes.DWORD)]

    class EXT(ctypes.Structure):
        _fields_ = [('Basic', BASIC), ('Io', IO), ('ProcessMemoryLimit', ctypes.c_size_t), ('JobMemoryLimit', ctypes.c_size_t),
                    ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]
    if not _JOB[0]:                                   # one job for the app's life; its handle closes when the app ends
        job = k32.CreateJobObjectW(None, None)
        if not job:
            return False
        info = EXT()
        info.Basic.LimitFlags = 0x2000                # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            k32.CloseHandle(job)
            return False
        _JOB[0] = job
    h = k32.OpenProcess(0x0001 | 0x0100, False, pid)  # PROCESS_TERMINATE | PROCESS_SET_QUOTA
    if not h:
        return False
    try:
        return bool(k32.AssignProcessToJobObject(_JOB[0], h))
    finally:
        k32.CloseHandle(h)


def _clear_strays(exe):
    """End every cloudflared started from this app's own copy (exe) that is not the one this app runs now: left over by
    earlier app runs. A cloudflared the user started from somewhere else is not touched. Returns how many."""
    if os.name != 'nt' or not exe:
        return 0
    import subprocess
    mine = TUNNEL.get('proc')
    keep = mine.pid if mine and mine.poll() is None else None
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-Command',
                              "Get-CimInstance Win32_Process -Filter \"Name='cloudflared.exe'\" | "
                              "ForEach-Object { '{0}|{1}' -f $_.ProcessId, $_.ExecutablePath }"],
                             capture_output=True, text=True, timeout=30,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    want, n = os.path.normcase(os.path.abspath(exe)), 0
    for line in out.splitlines():
        pid, _, path = line.strip().partition('|')
        if not pid.isdigit() or int(pid) == keep or not path or os.path.normcase(os.path.abspath(path)) != want:
            continue
        subprocess.run(['taskkill', '/F', '/PID', pid], capture_output=True,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        n += 1
    return n


def tunnel_start(exe, token, on_line=None):
    """Run cloudflared with the tunnel's token (given in the environment, never on the command line or in a file).
    Only one runs per PC: the ones earlier app runs left are ended first, and this one ends with the app."""
    import subprocess
    tunnel_stop()
    if not exe or not os.path.isfile(exe):
        raise ValueError('cloudflared is not on this computer yet.')
    if not re.fullmatch(r'[A-Za-z0-9_=+/.-]{40,4000}', str(token or '')):
        raise ValueError('That does not look like a tunnel token.')
    TUNNEL['cleared'] = _clear_strays(exe)
    p = subprocess.Popen([exe, 'tunnel', '--no-autoupdate', 'run'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, text=True, encoding='utf-8', errors='replace',
                         env=dict(os.environ, TUNNEL_TOKEN=token),
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        _kill_with_app(p.pid)
    except Exception:  # noqa: BLE001  the tunnel still runs; only the clean-up at the app's end is missing
        pass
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
