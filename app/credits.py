# Credit balances shown in the app's top bar (2026-12-06): Tripo and Higgsfield.
#
# Higgsfield: live, from Higgsfield's own MCP tool `balance`, through the app's existing Higgsfield connection
# (higgsfield_mcp.py). Nothing else is needed.
#
# Tripo: the official Tripo MCP has no balance tool, and Tripo's developer API reads a different wallet (API credits,
# not the Studio subscription). So there are two ways, and the app uses the better one it has:
#   live      Tripo Studio's own web API, the call the website makes for its Membership page:
#             GET https://api.tripo3d.ai/v2/studio/user/profile/payment  ->  data.wallet.total_credit
#             It needs the website's sign-in cookie (ory_kratos_session), which the USER copies from their browser
#             and pastes into the app once (it lasts about a month). Not an official API: Tripo can change it any
#             day; then the app says so and falls back to the estimate.
#   estimate  the last known balance (typed in by the user, or the last live reading) minus the reference price of
#             every paid Tripo step the app recorded since then (server.cost_add). It does not see credits spent on
#             the website or on another computer.
# The cookie is kept only on this machine, encrypted for this Windows user (DPAPI) in tripo_auth.bin, like the
# Higgsfield sign-in. It never goes into settings, job records, logs, the page or the shared drive.
import json
import os
import threading
import time
import urllib.error
import urllib.request

import higgsfield_mcp

APP_DIR = higgsfield_mcp.APP_DIR
AUTH_FILE = os.path.join(APP_DIR, 'tripo_auth.bin')
PAYMENT_URL = 'https://api.tripo3d.ai/v2/studio/user/profile/payment'
MEMBERSHIP_URL = 'https://studio.tripo3d.ai/'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36'
EVERY = 60                      # seconds between live reads while the app is open
LOCK = threading.RLock()
STATE = {'tripo': {}, 'higgsfield': {}}
WAKE = threading.Event()

# Reference prices of Tripo Studio steps, in credits. Tripo does not publish all of them in one place and some pages
# could not be read (2026-12-06), so these come from Tripo's P2 pages (P2 100, texture +10 / +20), nc's runbook
# (Smart Mesh P1 35, HD without texture 30, retopology 5) and guesses marked "?". A live reading corrects any error:
# the estimate always starts again from it.
PRICES = {
    'tripo_model': 40,          # textured HD v3.5 (30 + texture 10)
    'tripo_model_geo': 30,      # HD v3.5 without texture (the stop before the texture)
    'tripo_views': 10,          # ? four views (an image job)
    'tripo_texture': 10,        # texture, standard (detailed: 20)
    'p1': 35, 'p2': 100, 'remesh': 5,
    'tripo_character': 110,     # a character: Smart Mesh P2 (100) + texture (10)
    'tripo_barebody': 100,      # a character's furless body: Smart Mesh P2 from four views, no texture
    'smart': 10,                # ? Smart Low Poly
}


def price(kind, detail=None):
    if kind == 'tripo_candidate':
        return PRICES.get(str(detail or '').split('-', 1)[0], 0)
    if kind == 'tripo_texture' and detail == 'detailed':
        return 20
    return PRICES.get(kind, 0)


# ------------------------------------------------------------------ Tripo sign-in cookie (DPAPI, this Windows user)
def _cookie():
    try:
        with open(AUTH_FILE, 'rb') as f:
            return higgsfield_mcp._dpapi(f.read(), False).decode('utf-8')
    except (OSError, higgsfield_mcp.HfError, UnicodeDecodeError):
        return ''


def tripo_connected():
    return os.path.isfile(AUTH_FILE)


def tripo_sign_in(value):
    """Store the pasted cookie. Accepts the bare value or 'ory_kratos_session=<value>' (or a whole cookie line)."""
    v = str(value or '').strip().strip('"\'')
    if 'ory_kratos_session=' in v:
        v = v.split('ory_kratos_session=', 1)[1].split(';', 1)[0].strip()
    if not v or len(v) < 20 or len(v) > 4096 or any(c in v for c in ' \r\n\t;'):
        raise ValueError('That does not look like the ory_kratos_session value: copy only the Value column.')
    os.makedirs(APP_DIR, exist_ok=True)
    tmp = AUTH_FILE + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(higgsfield_mcp._dpapi(v.encode('utf-8'), True))
    os.replace(tmp, AUTH_FILE)
    try:
        bal = tripo_live()                      # check it right away; a wrong value is not kept
    except RuntimeError:
        tripo_forget()
        raise
    return bal


def tripo_forget():
    try:
        os.remove(AUTH_FILE)
    except OSError:
        pass
    with LOCK:
        STATE['tripo'] = {k: v for k, v in STATE['tripo'].items() if k not in ('live', 'error', 'expired')}


def _find(d, names):
    """First number under one of these keys anywhere in d (the response shape is not documented)."""
    if isinstance(d, dict):
        for k in names:
            if isinstance(d.get(k), (int, float)) and not isinstance(d.get(k), bool):
                return float(d[k])
        for v in d.values():
            r = _find(v, names)
            if r is not None:
                return r
    elif isinstance(d, list):
        for v in d:
            r = _find(v, names)
            if r is not None:
                return r
    return None


def tripo_live():
    """One live read. Returns the balance (float) or raises RuntimeError with a sentence for the user."""
    c = _cookie()
    if not c:
        raise RuntimeError('No Tripo sign-in is stored.')
    req = urllib.request.Request(PAYMENT_URL, headers={
        'Cookie': 'ory_kratos_session=' + c, 'Origin': 'https://studio.tripo3d.ai', 'Referer': 'https://studio.tripo3d.ai/',
        'User-Agent': UA, 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = json.loads(r.read(200000).decode('utf-8', 'replace'))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise RuntimeError('Tripo did not accept the sign-in (expired, or not the right value): paste a new one.')
        raise RuntimeError('Tripo answered HTTP %s.' % e.code)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise RuntimeError('Tripo could not be reached (%s).' % str(getattr(e, 'reason', e))[:80])
    data = body.get('data') if isinstance(body, dict) else None
    wallet = data.get('wallet') if isinstance(data, dict) else None
    total = _find(wallet, ('total_credit', 'credit', 'credits', 'balance', 'available')) if wallet else None
    if total is None:
        raise RuntimeError('Tripo answered, but its reply no longer shows the balance where the app looks for it.')
    plan = (data.get('member') or {}).get('type') if isinstance(data.get('member'), dict) else None
    expiring = _find(wallet, ('expiring_credit',))
    with LOCK:
        STATE['tripo'].update(live=total, t=time.time(), error=None, expired=False, plan=str(plan or '')[:40] or None,
                              expiring=expiring)
    return total


# ------------------------------------------------------------------ Higgsfield (official MCP tool `balance`)
def higgsfield_live():
    if not higgsfield_mcp.connected():
        raise RuntimeError('Higgsfield is not connected.')
    try:
        r = higgsfield_mcp.call('balance', {})
    except higgsfield_mcp.HfError as e:
        raise RuntimeError(str(e))
    total = r.get('credits')
    if not isinstance(total, (int, float)):
        raise RuntimeError('Higgsfield answered, but without a credit number.')
    with LOCK:
        STATE['higgsfield'] = {'live': float(total), 't': time.time(), 'error': None,
                               'plan': str(r.get('subscription_plan_type') or '')[:40] or None}
    return total


# ------------------------------------------------------------------ what the page shows
def tripo_estimate(base, costs):
    """base = {'value', 't' (ms)}; costs = the app's ledger. Returns (estimate, credits counted since base)."""
    if not base or not isinstance(base.get('value'), (int, float)):
        return None, 0
    spent = sum(c.get('credits') or 0 for c in costs if c.get('t', 0) > base.get('t', 0) and str(c.get('kind', '')).startswith('tripo'))
    return base['value'] - spent, spent


def public(base, costs):
    """For /api/state. base: the stored Tripo base (settings['tripo_base'])."""
    with LOCK:
        t, h = dict(STATE['tripo']), dict(STATE['higgsfield'])
    est, spent = tripo_estimate(base, costs)
    tripo = {'connected': tripo_connected(), 'live': t.get('live'), 't': t.get('t'), 'error': t.get('error'),
             'plan': t.get('plan'), 'expiring': t.get('expiring'), 'estimate': est, 'spent_since': spent,
             'base_t': (base or {}).get('t'), 'base_source': (base or {}).get('source')}
    return {'tripo': tripo, 'higgsfield': dict(h, connected=higgsfield_mcp.connected())}


def loop(on_live):
    """Background thread: read both balances now and then every EVERY seconds (sooner after WAKE.set(), e.g. when a
    paid step was recorded). on_live(value) is told about every good Tripo reading (it moves the estimate's base)."""
    while True:
        if tripo_connected():
            try:
                on_live(tripo_live())
            except RuntimeError as e:
                with LOCK:
                    STATE['tripo'].update(error=str(e), expired='did not accept' in str(e))
        if higgsfield_mcp.connected():
            try:
                higgsfield_live()
            except RuntimeError as e:
                with LOCK:
                    STATE['higgsfield'].update(error=str(e))
        WAKE.wait(EVERY)
        WAKE.clear()
        time.sleep(2)               # a paid step was just submitted: give Tripo a moment to charge it
