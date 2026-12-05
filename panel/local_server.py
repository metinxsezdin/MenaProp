# MenaProp local panel server. Python standard library only.
#   python local_server.py [--port 8765] [--no-browser]
# Serves panel/index.html at http://127.0.0.1:<port>/ and keeps the job queue as JSON files on THIS machine:
#   %LOCALAPPDATA%/PropPipeline/jobs/<id>.json      one file per job (the worker reads and updates these)
#   %LOCALAPPDATA%/PropPipeline/worker.json         worker heartbeat
#   %LOCALAPPDATA%/PropPipeline/config.json         painter, blender, inbox, runs, optional links (written by install.ps1)
#   %LOCALAPPDATA%/PropPipeline/audit.log           every write request
# A dropped image is saved full-size into the inbox folder.
#
# Security model (see SECURITY.md):
#   - listens on 127.0.0.1 only; there is no option to expose it on the network
#   - Host header must be 127.0.0.1 / localhost (blocks DNS rebinding)
#   - every /api and /files request needs the per-run token that is embedded in the served page
#   - writes also check the Origin header
#   - files are served only as images from the inbox and runs folders; uploads are checked by content, never overwritten
#   - strict Content-Security-Policy with a per-response script nonce; the page makes no outside requests
import argparse
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'PropPipeline')
JOBS = os.path.join(DATA, 'jobs')
IMG_TYPES = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp'}
MAX_UPLOAD = 40 * 1024 * 1024
MAX_JSON = 64 * 1024
MAX_QUEUED = 50
TOKEN = secrets.token_urlsafe(32)        # new for every server start; lives only in memory and in the served page
LOCK = threading.Lock()
PORT = 0


def read_json(path, default=None):
    try:
        with open(path, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def audit(line):
    try:
        with open(os.path.join(DATA, 'audit.log'), 'a', encoding='utf-8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + line + '\n')
    except OSError:
        pass


def config():
    c = read_json(os.path.join(DATA, 'config.json'), {}) or {}
    docs = os.path.join(os.path.expanduser('~'), 'Documents', 'MenaProp')
    c.setdefault('inbox', os.path.join(docs, 'inbox'))
    c.setdefault('runs', os.path.join(docs, 'runs'))
    return c


def roots():
    c = config()
    return [os.path.realpath(c['inbox']), os.path.realpath(c['runs'])]


def inside(path, root):
    try:
        return os.path.commonpath([os.path.realpath(path), root]) == root
    except ValueError:      # different drives
        return False


def looks_like_image(data, ext):
    if ext == '.png':
        return data[:8] == b'\x89PNG\r\n\x1a\n'
    if ext in ('.jpg', '.jpeg'):
        return data[:3] == b'\xff\xd8\xff'
    if ext == '.webp':
        return data[:4] == b'RIFF' and data[8:12] == b'WEBP'
    return False


def https_link(value):
    """Only plain https links from the config are handed to the page."""
    value = str(value or '')
    return value if re.fullmatch(r'https://[A-Za-z0-9._~:/?#\[\]@!$&\'()*+,;=%-]{1,300}', value) else ''


def list_jobs():
    out = []
    if os.path.isdir(JOBS):
        for n in os.listdir(JOBS):
            if n.endswith('.json'):
                d = read_json(os.path.join(JOBS, n))
                if isinstance(d, dict):
                    out.append({'id': n[:-5], 'data': d})
    out.sort(key=lambda j: j['data'].get('createdAt', 0), reverse=True)
    return out[:80]


def clean_job(body):
    if not isinstance(body, dict):
        raise ValueError('body')
    s = body.get('settings') if isinstance(body.get('settings'), dict) else {}
    name = re.sub(r'[^a-z0-9]+', '_', str(body.get('name', '')).lower()).strip('_')[:40]
    if not name:
        raise ValueError('name')
    fname = os.path.basename(str(body.get('file', '')))[:200]
    if os.path.splitext(fname)[1].lower() not in IMG_TYPES:
        raise ValueError('file')
    thumb = str(body.get('thumb', ''))[:400]
    if thumb and not (os.path.splitext(thumb)[1].lower() in IMG_TYPES and any(inside(thumb, r) for r in roots())):
        thumb = ''
    return {
        'name': name,
        'object': re.sub(r'[\x00-\x1f]', ' ', str(body.get('object', '')))[:120],
        'kind': 'prompt' if body.get('kind') == 'prompt' else 'run',
        'file': fname,
        'thumb': thumb,
        'settings': {'faceLimit': max(500, min(5000, int(s.get('faceLimit', 5000) or 5000))),   # 5k is the hard cap
                     'depthCm': max(0.25, min(16.0, float(s.get('depthCm', 4) or 4))),
                     'exportSize': 2048 if int(s.get('exportSize', 1024) or 1024) == 2048 else 1024},
        'status': 'queued', 'step': '', 'createdAt': int(time.time() * 1000), 'source': 'local',
    }


class Handler(BaseHTTPRequestHandler):
    server_version = 'MenaProp'
    sys_version = ''
    timeout = 20

    def log_message(self, fmt, *args):      # quiet console
        pass

    def _send(self, code, body=b'', ctype='application/json; charset=utf-8', extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _host_ok(self):
        return (self.headers.get('Host') or '') in ('127.0.0.1:' + str(PORT), 'localhost:' + str(PORT))

    def _token_ok(self, query=None):
        got = self.headers.get('X-MenaProp-Token') or ''
        if not got and query is not None:
            got = (query.get('t') or [''])[0]
        return hmac.compare_digest(got.encode(), TOKEN.encode())

    def _origin_ok(self):
        o = self.headers.get('Origin')
        return o is None or o in ('http://127.0.0.1:' + str(PORT), 'http://localhost:' + str(PORT))

    def _body(self, limit):
        n = int(self.headers.get('Content-Length') or 0)
        if n < 0 or n > limit:
            raise ValueError('too large')
        return self.rfile.read(n)

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {'error': 'forbidden'})
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in ('/', '/index.html'):
            nonce = secrets.token_urlsafe(16)
            with open(os.path.join(HERE, 'index.html'), encoding='utf-8') as f:
                html = f.read()
            html = html.replace('<meta name="menaprop-token" content="">', '<meta name="menaprop-token" content="%s">' % TOKEN)
            html = html.replace('<script>', '<script nonce="%s">' % nonce)
            csp = ("default-src 'none'; script-src 'nonce-%s'; style-src 'unsafe-inline'; img-src 'self' blob:; "
                   "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" % nonce)
            return self._send(200, html.encode('utf-8'), 'text/html; charset=utf-8', {'Content-Security-Policy': csp})
        if not self._token_ok(q):
            return self._send(403, {'error': 'forbidden'})
        if u.path == '/api/state':
            c = config()
            return self._send(200, {
                'jobs': list_jobs(),
                'worker': read_json(os.path.join(DATA, 'worker.json')),
                'config': {'inbox': c['inbox'], 'runs': c['runs'], 'package': os.path.dirname(HERE),
                           'painter': c.get('painter', ''), 'painter_version': c.get('painter_version', ''),
                           'blender': c.get('blender', ''),
                           'artifact': https_link(c.get('artifact_url')), 'doc': https_link(c.get('doc_url')),
                           'repo': https_link(c.get('repo_url'))},
            })
        if u.path == '/files':
            p = (q.get('p') or [''])[0]
            ctype = IMG_TYPES.get(os.path.splitext(p)[1].lower())
            if not ctype or not any(inside(p, r) for r in roots()) or not os.path.isfile(p):
                return self._send(404, {'error': 'not found'})
            with open(p, 'rb') as f:
                return self._send(200, f.read(), ctype)
        return self._send(404, {'error': 'not found'})

    def _write_ok(self):
        return self._host_ok() and self._origin_ok() and self._token_ok()

    def do_POST(self):
        if not self._write_ok():
            return self._send(403, {'error': 'forbidden'})
        u = urlparse(self.path)
        try:
            if u.path == '/api/upload':
                name = os.path.basename((parse_qs(u.query).get('name') or [''])[0])
                name = re.sub(r'[^A-Za-z0-9._-]+', '_', name).lstrip('.')[:120]
                ext = os.path.splitext(name)[1].lower()
                if ext not in IMG_TYPES:
                    return self._send(400, {'error': 'image files only (png, jpg, webp)'})
                data = self._body(MAX_UPLOAD)
                if not looks_like_image(data, ext):
                    return self._send(400, {'error': 'the file content is not a %s image' % ext[1:]})
                inbox = os.path.realpath(config()['inbox'])
                os.makedirs(inbox, exist_ok=True)
                dst = os.path.join(inbox, name)
                if os.path.exists(dst):      # never overwrite: same bytes -> reuse, else add a time stamp
                    with open(dst, 'rb') as f:
                        same = f.read() == data
                    if not same:
                        base, e = os.path.splitext(name)
                        name = '%s_%s%s' % (base, time.strftime('%H%M%S'), e)
                        dst = os.path.join(inbox, name)
                if not inside(dst, inbox):
                    return self._send(400, {'error': 'bad name'})
                if not os.path.exists(dst):
                    with open(dst, 'wb') as f:
                        f.write(data)
                audit('upload %s (%d bytes)' % (name, len(data)))
                return self._send(200, {'file': name, 'path': dst})
            if u.path == '/api/jobs':
                job = clean_job(json.loads(self._body(MAX_JSON).decode('utf-8')))
                os.makedirs(JOBS, exist_ok=True)
                with LOCK:
                    if sum(1 for j in list_jobs() if j['data'].get('status') == 'queued') >= MAX_QUEUED:
                        return self._send(429, {'error': 'too many queued jobs'})
                    jid = time.strftime('%Y%m%d_%H%M%S_') + job['name']
                    n = 0
                    while os.path.exists(os.path.join(JOBS, jid + ('_%d' % n if n else '') + '.json')):
                        n += 1
                    jid += '_%d' % n if n else ''
                    write_json(os.path.join(JOBS, jid + '.json'), job)
                audit('job %s kind=%s file=%s' % (jid, job['kind'], job['file']))
                return self._send(200, {'id': jid})
            m = re.fullmatch(r'/api/jobs/([A-Za-z0-9_]{1,80})/cancel', u.path)
            if m:
                p = os.path.join(JOBS, m.group(1) + '.json')
                with LOCK:
                    d = read_json(p)
                    if not d:
                        return self._send(404, {'error': 'no such job'})
                    if d.get('status') == 'queued':
                        d['status'] = 'cancelled'
                        write_json(p, d)
                audit('cancel %s' % m.group(1))
                return self._send(200, {'status': d.get('status')})
        except (ValueError, KeyError, TypeError, UnicodeDecodeError):
            return self._send(400, {'error': 'bad request'})
        return self._send(404, {'error': 'not found'})

    def do_DELETE(self):
        if not self._write_ok():
            return self._send(403, {'error': 'forbidden'})
        m = re.fullmatch(r'/api/jobs/([A-Za-z0-9_]{1,80})', urlparse(self.path).path)
        if not m:
            return self._send(404, {'error': 'not found'})
        p = os.path.join(JOBS, m.group(1) + '.json')
        d = read_json(p) or {}
        if d.get('status') == 'working':
            return self._send(409, {'error': 'job is running'})
        if os.path.exists(p):       # the job record only; run folders and images stay on disk
            os.replace(p, p[:-5] + '.deleted')
        audit('delete %s' % m.group(1))
        return self._send(200, {'ok': True})


def main():
    global PORT
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--no-browser', action='store_true')
    a = ap.parse_args()
    os.makedirs(JOBS, exist_ok=True)
    srv = None
    for port in range(a.port, a.port + 10):
        try:
            srv = ThreadingHTTPServer(('127.0.0.1', port), Handler)     # loopback only, on purpose
            break
        except OSError:
            continue
    if not srv:
        sys.exit('no free port near %d' % a.port)
    PORT = srv.server_address[1]
    url = 'http://127.0.0.1:%d/' % PORT
    print('MenaProp panel: %s   (this computer only; Ctrl+C to stop)' % url, flush=True)
    if not a.no_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
