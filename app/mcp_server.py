"""MenaProp as an MCP server (2026-12-08): Claude Code, Claude Desktop or any other MCP client uses the app by its tools.

    MenaProp-MCP.exe          (python app/mcp_server.py from source)

The client starts this process and talks JSON-RPC over stdin / stdout, one message per line. It holds no state: every
tool is one or more calls to the running app's own local HTTP API (port and token from instance.json, this Windows user
only), so it can do what the window can do, with the same checks. The app is opened when it is not running.

The user's decision (2026-12-08): no limits. Paid steps, publishing and deleting run at once; the tools' annotations say
which ones spend credits or remove things, so the client can ask. The app's own chats do not get this server
(chat.mcp_denied): there a paid step still waits for the user's OK.

A small exe of its own, next to MenaProp.exe: a client keeps it running for hours, and a running exe locks its files, so
as a part of MenaProp.exe it would have stopped every update (installed.py moves this one aside). Standard library only."""
import base64
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

FROZEN = bool(getattr(sys, 'frozen', False))
HERE = os.path.dirname(os.path.abspath(__file__))
INSTANCE = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'PropPipeline', 'app', 'instance.json')
PROTOCOLS = ('2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05')
RUNNING = ('queued', 'tripo', 'pipeline')
OPEN_WAIT = 60                # seconds for the app to open
WAIT_MAX = 540
PICTURE_PX = 1100
IMG = {'.png': 'png', '.jpg': 'jpeg', '.jpeg': 'jpeg', '.webp': 'webp'}
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))         # never through a proxy

INSTRUCTIONS = """MenaProp turns one concept image (or a model file) into a game-ready prop: an HD model from Tripo, a low-poly, \
bakes in Substance Painter, a material, three Unity maps, then Prism and Unity. An "object" is one prop; name it by its name or id.
Jobs run in the background: start one, then use wait_object. When an object stops on a question (a card), read it with get_object \
and answer it with answer_card; a Tripo object stops once before its texture, and once for its material plan when the material is "auto".
Tools marked PAID spend the user's Tripo or Higgsfield credits at once, with no further question in the app: use them only for what the \
user asked for, and never repeat a paid step because it failed or was slow (check get_object first). Look at results with show_object."""


class ToolError(Exception):
    """Goes back to the model as the tool's error."""


# ------------------------------------------------------------------ the running app
def _instance():
    try:
        with open(INSTANCE, encoding='utf-8') as f:
            d = json.load(f)
        return d if d.get('port') and d.get('token') else None
    except (OSError, ValueError):
        return None


def _http(inst, method, path, body=None, timeout=300, raw=False):
    req = urllib.request.Request('http://127.0.0.1:%d%s' % (int(inst['port']), path), method=method, headers={'X-Token': inst['token']})
    if method == 'POST':
        req.data = json.dumps(body or {}).encode('utf-8')
        req.add_header('Content-Type', 'application/json')
    with _OPENER.open(req, timeout=timeout) as r:
        data = r.read()
    return data if raw else json.loads(data or b'{}')


def _alive(inst):
    try:
        return bool(inst and _http(inst, 'GET', '/api/ping', timeout=3).get('ok'))
    except (OSError, ValueError):
        return False


_OPENING = threading.Lock()


def app():
    """The running app; opened first when it is closed."""
    inst = _instance()
    if _alive(inst):
        return inst
    with _OPENING:
        inst = _instance()
        if _alive(inst):
            return inst
        cmd = [os.path.join(os.path.dirname(sys.executable), 'MenaProp.exe')] if FROZEN else [sys.executable, os.path.join(HERE, 'main.py')]
        flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
        try:
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, creationflags=flags)
        except OSError as e:
            raise ToolError('MenaProp is closed and could not be opened: %s' % e)
        end = time.monotonic() + OPEN_WAIT
        while time.monotonic() < end:
            time.sleep(1)
            inst = _instance()
            if _alive(inst):
                return inst
        raise ToolError('MenaProp is closed and did not open in %d seconds. Open it and try again.' % OPEN_WAIT)


def api(method, path, body=None, timeout=300, raw=False):
    inst = app()
    try:
        return _http(inst, method, path, body, timeout, raw)
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read() or b'{}').get('error')
        except ValueError:
            msg = None
        if e.code == 404 and msg in (None, 'not found'):
            msg = 'the running MenaProp does not know %s (is it an older version? close and open it)' % path
        raise ToolError(msg or 'MenaProp answered %d' % e.code)
    except (OSError, ValueError) as e:
        raise ToolError('MenaProp did not answer (%s). What was asked may still have started: look with get_object before trying again.' % e)


def post(path, **body):
    return api('POST', path, {k: v for k, v in body.items() if v is not None})


# ------------------------------------------------------------------ helpers
def find(name):
    """The object by id or name (upper / lower case does not matter) -> its full record."""
    want = str(name or '').strip()
    if not want:
        raise ToolError('Which object? Give its name or id.')
    objs = api('GET', '/api/objects')['objects']
    hit = [o for o in objs if o['id'] == want] or [o for o in objs if o['name'].lower() == want.lower()]
    if not hit:
        near = [o['name'] for o in objs if want.lower() in o['name'].lower()][:8]
        raise ToolError('There is no object called %s.%s' % (want, ' Similar: %s' % ', '.join(near) if near else ''))
    if len(hit) > 1:
        raise ToolError('%d objects are called %s; give the id: %s' % (len(hit), want, ', '.join('%s (%s)' % (o['id'], o['status']) for o in hit)))
    return api('GET', '/api/jobs/%s' % hit[0]['id'])


def job_post(j, act, **body):
    return post('/api/jobs/%s/%s' % (j['id'], act), **body)


def cards(j):
    return [m for m in j.get('chat') or [] if m.get('role') == 'confirm' and m.get('state') == 'pending']


def brief(j, chat=6, log=12):
    """What a model needs to know about an object."""
    s, out = j.get('settings') or {}, j.get('out_dir') or ''
    busy = [k for k, v in (('chat', j.get('chat_busy')), ('Unity import', j.get('unity_busy')), ('export', j.get('export_busy')),
                           ('candidates', j.get('cand_busy'))) if v]
    d = {'id': j['id'], 'name': j['name'], 'status': j['status'], 'step': j.get('step'), 'error': j.get('error') or None, 'busy_with': busy or None,
         'made_from': j.get('mode'), 'settings': {'faces': s.get('faceLimit'), 'texture_size': 2 ** s['sizeLog2'] if s.get('sizeLog2') else None,
                                                  'material': s.get('material')},
         'material_values': j.get('material') or None, 'material_plan': {k: (j.get('material_plan') or {}).get(k) for k in ('engine', 'look', 'reason')}
         if j.get('material_plan') else None,
         'waiting_for_an_answer': [{'card_id': m['id'], 'question': m.get('text'), 'kind': (m.get('action') or {}).get('type'),
                                    'details': (m.get('action') or {}).get('params') or None} for m in cards(j)] or None,
         'folder': out, 'files': {k: os.path.normpath(os.path.join(out, v)) for k, v in (j.get('files') or {}).items()},
         'parts': [p['name'] for p in j.get('parts') or []] or None,
         'rig': {k: j['rig'].get(k) for k in ('fbx', 'bones', 'clips', 'warnings')} if j.get('rig') else None,
         'candidates': [{k: c.get(k) for k in ('n', 'tris', 'faces', 'source')} for c in j.get('candidates') or []] or None, 'picked_candidate': j.get('picked'),
         'final': bool(j.get('final')), 'prism': j.get('prism') or None, 'prism_would_be': j.get('prism_defaults'),
         'on_another_computer': j.get('home') if j.get('away') else None, 'costs': j.get('costs') or None,
         'notes': [{k: n.get(k) for k in ('id', 'kind', 'text', 'done')} for n in j.get('notes') or []] or None,
         'chat': [{'from': m.get('role'), 'text': str(m.get('text') or '')[:1500]} for m in (j.get('chat') or [])[-chat:]] if chat else None,
         'log': (j.get('log') or [])[-log:] if log else None}
    return {k: v for k, v in d.items() if v is not None}


def data_url(path):
    p = os.path.abspath(os.path.expanduser(str(path or '').strip('" ')))
    kind = IMG.get(os.path.splitext(p)[1].lower())
    if not kind or not os.path.isfile(p):
        raise ToolError('Picture not found, or not PNG / JPG / WebP: %s' % p)
    if os.path.getsize(p) > 20 * 1024 * 1024:
        raise ToolError('The picture is over 20 MB: %s' % p)
    with open(p, 'rb') as f:
        return 'data:image/%s;base64,%s' % (kind, base64.b64encode(f.read()).decode())


def picture(j, rel):
    """An MCP image of a picture in the object's folder, at most PICTURE_PX wide (the app makes it small)."""
    data = api('GET', '/api/jobs/%s/picture?px=%d&f=%s' % (j['id'], PICTURE_PX, urllib.parse.quote(rel, safe='')), raw=True)
    return {'type': 'image', 'data': base64.b64encode(data).decode(), 'mimeType': 'image/jpeg'}


def into_folder(j, path, sub='work'):
    """A file from anywhere on this PC -> its relative path inside the object's folder (copied there when it is outside)."""
    src = os.path.realpath(os.path.join(j['out_dir'], os.path.expanduser(str(path or '').strip('" '))))
    if not os.path.isfile(src):
        raise ToolError('File not found: %s' % path)
    base = os.path.realpath(j['out_dir'])
    if not src.startswith(base + os.sep):
        d = os.path.join(base, sub)
        os.makedirs(d, exist_ok=True)
        stem, ext = os.path.splitext(os.path.basename(src))
        dst, n = os.path.join(d, stem + ext), 1
        while os.path.exists(dst):
            n += 1
            dst = os.path.join(d, '%s_%d%s' % (stem, n, ext))
        shutil.copyfile(src, dst)
        src = dst
    return os.path.relpath(src, base).replace('\\', '/')


def approve_new(j, before):
    """Say yes to the cards an action just made (the app asks with a card before a paid or outside step)."""
    now = find(j['id'])
    new = [m for m in cards(now) if m['id'] not in before]
    for m in new:
        job_post(j, 'confirm', msg_id=m['id'], accept=True)
    return [m.get('text') for m in new]


def action(j, kind, params, summary=None):
    """One of the actions the object's own chat can do, then yes to its card."""
    before = {m['id'] for m in cards(j)}
    job_post(j, 'action', type=kind, params=params, summary=summary)
    done = approve_new(j, before)
    if not done:
        raise ToolError('Nothing was started: %s' % '; '.join(str(m.get('text')) for m in find(j['id'])['chat'][-2:]))
    return {'started': done, 'next': 'wait_object'}


def size_log2(v):
    if v is None:
        return None
    m = {1024: 10, 2048: 11, 4096: 12}.get(int(v))
    if not m:
        raise ToolError('texture_size is 1024, 2048 or 4096.')
    return m


# ------------------------------------------------------------------ the tools
TOOLS, CALLS = [], {}


def tool(name, desc, props=None, need=(), read=False, remove=False, paid=False):
    def deco(fn):
        TOOLS.append({'name': name, 'description': ('PAID. ' if paid else '') + desc,
                      'inputSchema': {'type': 'object', 'properties': props or {}, 'required': list(need), 'additionalProperties': False},
                      'annotations': {'readOnlyHint': read, 'destructiveHint': bool(remove or paid), 'idempotentHint': read, 'openWorldHint': bool(paid)}})
        CALLS[name] = fn
        return fn
    return deco


def S(desc, **kw):
    return dict({'type': 'string', 'description': desc}, **kw)


def N(desc, **kw):
    return dict({'type': 'integer', 'description': desc}, **kw)


def B(desc):
    return {'type': 'boolean', 'description': desc}


OBJ = S('The object: its name or id')


@tool('app_status', 'The app: version, which tools are connected, credits left, prices of the paid steps, what is running now, material values and their defaults.', read=True)
def _(a):
    st = api('GET', '/api/state')
    return {'version': st['version'], 'tools': {k: st.get(k) for k in ('tripo', 'blender', 'painter', 'painter_version', 'zbrush', 'higgsfield_direct', 'prism_available')},
            'unity': st.get('unity'), 'credits': st.get('credits'), 'prices': st.get('prices'), 'costs_this_month': st.get('costs_month'),
            'running': [{'name': o['name'], 'status': o['status'], 'step': o.get('step')} for o in st['jobs'] if o['status'] in RUNNING],
            'material_values': st.get('material_params'), 'runs_folder': st.get('runs'), 'update': (st.get('update') or {}).get('latest') if (st.get('update') or {}).get('available') else None}


@tool('list_objects', 'Every object in the app, newest first: name, id, status, what it waits for.',
      {'search': S('Only names that contain this'), 'status': S('Only this status', enum=['queued', 'tripo', 'pipeline', 'waiting', 'done', 'failed', 'canceled'])}, read=True)
def _(a):
    q = str(a.get('search') or '').lower()
    return {'objects': [o for o in api('GET', '/api/objects')['objects'] if q in o['name'].lower() and a.get('status') in (None, o['status'])]}


@tool('get_object', 'One object in full: status, error, settings, material, the question it waits with, its files on this PC, parts, rig, candidates, Prism, the end of its chat and log.',
      {'object': OBJ, 'chat': N('How many chat messages (default 6)'), 'log': N('How many log lines (default 12)')}, ('object',), read=True)
def _(a):
    return brief(find(a['object']), max(0, int(a.get('chat', 6))), max(0, int(a.get('log', 12))))


PICS = {'render': 'preview', 'front': 'front', 'maps': 'maps', 'model': 'sheet', 'concept': 'input', 'before': 'before', 'idmap': 'idmap_preview'}


@tool('show_object', 'Pictures of an object: render (3/4 view with its material), front, maps (albedo, metallic, normal), model (the low-poly from three sides, with wire), concept, before (the '
      'front before the last material change), idmap. Or any picture file in its folder.',
      {'object': OBJ, 'pictures': {'type': 'array', 'items': {'type': 'string', 'enum': list(PICS)}, 'description': 'Default: render'},
       'file': S('Instead: a picture file in the object\'s folder, e.g. rig/check_1.png')}, ('object',), read=True)
def _(a):
    j = find(a['object'])
    files = j.get('files') or {}
    want = [(a['file'], a['file'])] if a.get('file') else [(p, files.get(PICS[p])) for p in a.get('pictures') or ['render'] if p in PICS]
    out, base = [], os.path.realpath(j['out_dir'])
    for label, rel in want:
        p = os.path.realpath(os.path.join(base, rel)) if rel else ''
        if rel and p.startswith(base + os.sep) and os.path.isfile(p):
            out += [{'type': 'text', 'text': '%s: %s' % (label, p)}, picture(j, rel)]
        else:
            out.append({'type': 'text', 'text': '%s: this object has none.' % label})
    return out


@tool('wait_object', 'Wait until an object stops running, its chat has answered, or it asks something; then its state as in get_object. Call it again when it says still_running.',
      {'object': OBJ, 'seconds': N('At most this long (default 90, up to %d)' % WAIT_MAX)}, ('object',), read=True)
def _(a):
    end = time.monotonic() + max(1, min(WAIT_MAX, int(a.get('seconds') or 90)))
    j = find(a['object'])
    while True:
        busy = j['status'] in RUNNING or any(j.get(k) for k in ('chat_busy', 'unity_busy', 'export_busy', 'cand_busy'))
        if not busy or cards(j):
            return brief(j)
        if time.monotonic() >= end:
            return {'still_running': True, 'name': j['name'], 'status': j['status'], 'step': j.get('step'), 'log': (j.get('log') or [])[-4:]}
        time.sleep(2)
        j = api('GET', '/api/jobs/%s' % j['id'])


@tool('create_object', 'A new object. From a concept image: Tripo makes the HD model (30 credits) and, after one question, its texture (10). From your own model files (high_file, optional '
      'low_file): free. It starts at once; then wait_object. Give one of image, higgsfield_id or high_file.',
      {'name': S('Letters, digits and _ (60 at most)'), 'image': S('Path of the concept image (PNG / JPG / WebP)'),
       'higgsfield_id': S('Instead: an image id from higgsfield_images'), 'high_file': S('Instead: path of an HD model (.glb / .fbx), no credits'),
       'low_file': S('With high_file: path of your low-poly (.glb / .fbx); without it the low is made from the HD'),
       'faces': N('Face limit of the low-poly (default 5000, 500 to 50000)'), 'texture_size': N('1024, 2048 or 4096 (default)', enum=[1024, 2048, 4096]),
       'hd_faces': N('Faces of the HD model (default 1000000, 20000 to 2000000)'),
       'material': S('auto: Claude chooses from the look and asks once. painter: the house silver material in Painter. designer: the sliders (change_material)', enum=['auto', 'painter', 'designer']),
       'ask_before_texture': B('Stop after the model and ask which image to texture it from (default true); false: the concept image, no question'),
       'multiview': B('Four views first, then the model from them (10 credits more)'), 'provider': S('Model generator', enum=['tripo', 'hunyuan']),
       'prism_asset': S('Where it goes in Prism, e.g. Props/Nav/compass1 (default Props/<name>)')}, ('name',), paid=True)
def _(a):
    body = {'name': a['name'], 'faceLimit': a.get('faces'), 'sizeLog2': size_log2(a.get('texture_size')), 'highFaces': a.get('hd_faces'), 'material': a.get('material'),
            'multiview': a.get('multiview'), 'provider': a.get('provider'), 'prism_asset': a.get('prism_asset'), 'approveModel': a.get('ask_before_texture')}
    given = [k for k in ('image', 'higgsfield_id', 'high_file') if a.get(k)]
    if len(given) != 1:
        raise ToolError('Give exactly one of image, higgsfield_id or high_file.')
    if given[0] == 'high_file':
        body.update(mode='files', highFile=os.path.abspath(a['high_file']), lowFile=os.path.abspath(a['low_file']) if a.get('low_file') else None)
    else:
        body.update(mode='tripo', image=data_url(a['image']) if a.get('image') else None, higgsfield_id=a.get('higgsfield_id'))
    j = post('/api/jobs', **body)
    return {'id': j['id'], 'name': j['name'], 'status': j['status'], 'next': 'wait_object'}


@tool('answer_card', 'Answer the question an object waits with (waiting_for_an_answer in get_object). Yes may start a paid step or a publish: the question says what.',
      {'object': OBJ, 'accept': B('true: go on. false: no'), 'card_id': S('Which question; not needed when there is only one'),
       'texture_image': S('For the texture question: path of another image to texture the model from (default: the concept)')}, ('object', 'accept'), paid=True)
def _(a):
    j = find(a['object'])
    c = [m for m in cards(j) if a.get('card_id') in (None, m['id'])]
    if len(c) != 1:
        raise ToolError('%s waits with no such question.' % j['name'] if not c else 'It waits with %d questions; give card_id: %s' % (len(c), ', '.join(m['id'] for m in c)))
    if a.get('texture_image'):
        job_post(j, 'teximage', image=data_url(a['texture_image']))
    r = job_post(j, 'confirm', msg_id=c[0]['id'], accept=bool(a['accept']))
    return dict(r, question=c[0].get('text'), answer='yes' if a['accept'] else 'no')


@tool('change_material', 'Change the material; free, about half a minute. values: the Designer sliders (names and defaults in app_status.material_values; colours are [r, g, b] from 0 to 1), only the '
      'ones that change. Or engine: auto (Claude plans it again and asks), painter (house silver). Or look: a saved look (list_looks).',
      {'object': OBJ, 'values': {'type': 'object', 'description': 'e.g. {"oxide_amount": 0.4, "dirt_color": [0.2, 0.1, 0.1]}'}, 'reset': B('All sliders back to their defaults'),
       'engine': S('Another way to make the material', enum=['auto', 'painter']), 'look': S('Id of a saved look')}, ('object',))
def _(a):
    j = find(a['object'])
    if a.get('look'):
        return post('/api/looks', action='apply', id=a['look'], jobs=[j['id']])
    if a.get('engine'):
        return job_post(j, 'material', engine=a['engine'], redecide=True)
    return job_post(j, 'material', params=a.get('values'), reset=a.get('reset'))


@tool('list_looks', 'The material library: saved looks with their ids.', read=True)
def _(a):
    return post('/api/looks', action='list')


@tool('save_look', 'Keep an object\'s Designer material as a look for other objects.', {'object': OBJ, 'name': S('Name of the look')}, ('object', 'name'))
def _(a):
    return post('/api/looks', action='save', job=find(a['object'])['id'], name=a['name'])


@tool('run_again', 'Make the low-poly, the bakes, the material and the pictures again from the HD model it has: free, a few minutes. With faces or texture_size they change first. resume: go on where a '
      'failed or cancelled run stopped (finished Tripo steps are not paid twice).',
      {'object': OBJ, 'faces': N('New face limit, 500 to 50000'), 'texture_size': N('1024, 2048 or 4096', enum=[1024, 2048, 4096]), 'resume': B('Go on where it stopped')}, ('object',))
def _(a):
    j = find(a['object'])
    if a.get('resume'):
        return job_post(j, 'resume')
    p = {k: v for k, v in (('faceLimit', a.get('faces')), ('sizeLog2', size_log2(a.get('texture_size')))) if v}
    return job_post(j, 'action', type='rerun', params=p) if p else job_post(j, 'rerun')


@tool('make_model_again', 'A new HD model from Tripo for an existing object (40 credits), from its concept or from another image; then everything after it.',
      {'object': OBJ, 'image': S('Path of another image; it becomes the object\'s concept'), 'hd_faces': N('Faces of the HD model'), 'multiview': B('From four views (10 credits more)')}, ('object',), paid=True)
def _(a):
    j = find(a['object'])
    return action(j, 'regenerate', {k: v for k, v in (('image', into_folder(j, a['image'], 'chat/images') if a.get('image') else None), ('highFaces', a.get('hd_faces')),
                                                      ('multiview', a.get('multiview'))) if v})


@tool('make_texture_again', 'A new Tripo texture for the HD model it has (10 credits; detailed 20), from an image or a description; then the bakes and the material.',
      {'object': OBJ, 'image': S('Path of the image to texture it from'), 'prompt': S('Or: what the texture should look like'), 'quality': S('detailed costs twice', enum=['standard', 'detailed'])}, ('object',), paid=True)
def _(a):
    j = find(a['object'])
    if a.get('image'):
        before = {m['id'] for m in cards(j)}
        job_post(j, 'teximage', image=data_url(a['image']), retexture=True)
        return {'started': approve_new(j, before), 'next': 'wait_object'}
    return action(j, 'retexture', {k: v for k, v in (('texture_prompt', a.get('prompt')), ('texture_quality', a.get('quality'))) if v})


@tool('make_candidates', 'Several low-polys of an object to choose from; then pick_candidate. Free from blender (its HD), zbrush (quads, ZBrush must be closed) or file. Paid, per candidate: '
      'p1 (35 credits), p2 (100), retopo (5).',
      {'object': OBJ, 'source': S('Where they come from (default blender)', enum=['blender', 'zbrush', 'file', 'p1', 'p2', 'retopo']),
       'faces': {'type': 'array', 'items': {'type': 'integer'}, 'description': 'One to six face counts, e.g. [1000, 2000, 5000]'},
       'files': {'type': 'array', 'items': {'type': 'string'}, 'description': 'With source file: one to six .glb / .fbx paths'}}, ('object',), paid=True)
def _(a):
    j = find(a['object'])
    before = {m['id'] for m in cards(j)}
    job_post(j, 'candidates', source=a.get('source'), faces=a.get('faces'), files=a.get('files'))
    return {'approved': approve_new(j, before) if a.get('source') in ('p1', 'p2', 'retopo') else None, 'next': 'wait_object, then pick_candidate'}


@tool('pick_candidate', 'Use candidate n as the low-poly: bakes and material are made again, free.', {'object': OBJ, 'n': N('Its number')}, ('object', 'n'))
def _(a):
    return job_post(find(a['object']), 'pick', n=a['n'])


@tool('change_model', 'Change the model itself, free. use_mesh: your changed low-poly (.fbx, with UVs, in the place of the old one) is baked again. add_part: a separate part with its own material (glass, a '
      'gem; .glb / .fbx / .obj), at once. remove_part.',
      {'object': OBJ, 'what': S('What to do', enum=['use_mesh', 'add_part', 'remove_part']), 'file': S('Path of the model file (use_mesh, add_part)'),
       'name': S('Name of the part'), 'kind': S('add_part: how it looks', enum=['glass', 'own']), 'label': S('What changed, for the history')}, ('object', 'what'))
def _(a):
    j = find(a['object'])
    rel = into_folder(j, a['file']) if a.get('file') else None
    return job_post(j, 'parts', action=a['what'], file=rel, name=a.get('name'), kind=a.get('kind'), label=a.get('label'))


@tool('versions', 'The history of an object: every change that finished. list; restore brings version n back (what it is now is kept first); pin keeps a version for good; unpin.',
      {'object': OBJ, 'action': S('Default list', enum=['list', 'restore', 'pin', 'unpin', 'fetch']), 'n': N('The version number')}, ('object',))
def _(a):
    j, act = find(a['object']), a.get('action') or 'list'
    return job_post(j, 'versions', action='pin' if act == 'unpin' else act, n=a.get('n'), on=(act == 'pin') if act in ('pin', 'unpin') else None)


@tool('make_variations', 'New objects from a finished one, each with another material; free. kind: clean, worn, dark, or look:<id of a saved look>.',
      {'object': OBJ, 'variations': {'type': 'array', 'items': {'type': 'object', 'properties': {'name': S('Name of the new object'), 'kind': S('clean, worn, dark or look:<id>')},
                                                                  'required': ['name', 'kind']}}}, ('object', 'variations'))
def _(a):
    return job_post(find(a['object']), 'variants', action='make', items=a['variations'])


@tool('rig_object', 'The app\'s Claude rigs and animates the object in Blender; free, several minutes. Then wait_object and show_object with its check pictures.',
      {'object': OBJ, 'text': S('What should move and which clips, e.g. "the lid opens, 1 second"')}, ('object',))
def _(a):
    return job_post(find(a['object']), 'rig', text=a.get('text') or '')


@tool('rig_clips', 'The clips of a rigged object: list, retime (seconds), copy (reversed or not), remove, undo.',
      {'object': OBJ, 'action': S('Default list', enum=['list', 'retime', 'copy', 'remove', 'undo']), 'options': {'type': 'object', 'description': 'What the action needs, as the list names it, e.g. '
                                                                                                        '{"clip": "open", "seconds": 1.5} or {"clip": "open", "name": "close", "reverse": true}'}}, ('object',))
def _(a):
    return api('POST', '/api/jobs/%s/rigclips' % find(a['object'])['id'], dict(a.get('options') or {}, action=a.get('action') or 'list'))


@tool('chat', 'Say something to the Claude inside the app: an object\'s own chat (it knows the object and can change it), or without object the main chat about all objects. Waits for the answer. Paid steps it '
      'proposes come back as a question for answer_card.',
      {'text': S('The message (4000 characters at most)'), 'object': S('The object: its name or id; empty = the main chat'), 'image': S('Path of a picture to send with it'),
       'seconds': N('Wait at most this long for the answer (default 240, up to %d)' % WAIT_MAX)}, ('text',))
def _(a):
    end = time.monotonic() + max(1, min(WAIT_MAX, int(a.get('seconds') or 240)))
    if not a.get('object'):
        seen = {m.get('id') for m in api('GET', '/api/state')['master']['chat']}
        post('/api/master/chat', text=a['text'])
        while True:
            time.sleep(1)
            m = api('GET', '/api/state')['master']
            if not m['busy'] or time.monotonic() > end:
                return {'still_answering': bool(m['busy']), 'answer': [{'from': x.get('role'), 'text': x.get('text')} for x in m['chat'] if x.get('id') not in seen and x.get('role') != 'user']}
    j = find(a['object'])
    seen = {m.get('id') for m in j.get('chat') or []}
    job_post(j, 'chat', text=a['text'], image=data_url(a['image']) if a.get('image') else None)
    while True:
        time.sleep(1)
        j = api('GET', '/api/jobs/%s' % j['id'])
        if not j.get('chat_busy') or time.monotonic() > end:
            b = brief(j, 0, 0)
            return {'still_answering': bool(j.get('chat_busy')), 'answer': [{'from': m.get('role'), 'text': m.get('text')} for m in j['chat'] if m.get('id') not in seen and m.get('role') != 'user'],
                    'status': j['status'], 'waiting_for_an_answer': b.get('waiting_for_an_answer')}


@tool('publish_to_prism', 'Send a finished object to the team\'s Prism project as a new version, at once. Empty fields: where it went last time, or Props/<name>.',
      {'object': OBJ, 'asset_path': S('e.g. Props/Nav/compass1'), 'product': S('e.g. compass1_model'), 'comment': S('Note of the version'), 'lods': B('With LODs and a collider'),
       'rigged': B('The rigged FBX'), 'project': S('pipeline.json of another Prism project')}, ('object',), remove=True)
def _(a):
    j = find(a['object'])
    d = j.get('prism_defaults') or {}
    return dict(job_post(j, 'prism', project=a.get('project') or d.get('project'), asset_path=a.get('asset_path') or d.get('asset_path'), product=a.get('product') or d.get('product'),
                         comment=a.get('comment') or '', lods=bool(a.get('lods')), rigged=bool(a.get('rigged'))), next='wait_object')


@tool('import_to_unity', 'Import the object\'s latest Prism version into the open Unity editor.', {'object': OBJ}, ('object',))
def _(a):
    return job_post(find(a['object']), 'unity')


@tool('export_files', 'Copy the Unity files of an object (FBX, three maps, picture) into a folder on this PC.',
      {'object': OBJ, 'folder': S('An existing folder (full path)'), 'lods': B('With LODs and a collider')}, ('object', 'folder'))
def _(a):
    return job_post(find(a['object']), 'export', folder=a['folder'], lods=bool(a.get('lods')))


@tool('mark_final', 'Mark an object as final (its files are copied to the _final folder), or take the mark off.', {'object': OBJ, 'on': B('Default true')}, ('object',))
def _(a):
    return job_post(find(a['object']), 'final', on=a.get('on', True))


@tool('rename_object', 'Rename an object, its folder and files. What is in Prism already keeps its name there.', {'object': OBJ, 'name': S('Letters, digits and _')}, ('object', 'name'))
def _(a):
    r = job_post(find(a['object']), 'rename', name=a['name'])
    return {'ok': True, 'name': r.get('name', a['name'])} if isinstance(r, dict) else {'ok': True}


@tool('stop_object', 'Stop what an object is doing: its run, or its chat\'s answer. A Tripo step that already started may still be charged.', {'object': OBJ, 'chat': B('Only the chat\'s answer')}, ('object',), remove=True)
def _(a):
    return job_post(find(a['object']), 'chatstop' if a.get('chat') else 'cancel')


@tool('delete_object', 'Take an object away, at once. Default: only from this app\'s list (its files, Prism and Unity stay). everywhere: the app, Prism, Unity and the shared drive too (Prism and Unity files '
      'go to the project\'s _deleted folder, the working folder to the Recycle Bin).', {'object': OBJ, 'everywhere': B('Also Prism, Unity, the shared drive and the files')}, ('object',), remove=True)
def _(a):
    j = find(a['object'])
    return post('/api/asset/delete', asset_path=j['prism_defaults']['asset_path']) if a.get('everywhere') else dict(job_post(j, 'delete'), removed=j['name'], files_kept=j['out_dir'])


@tool('prism_library', 'The assets and products in the selected Prism project, with their versions and review marks.', {'search': S('Only asset paths that contain this'), 'refresh': B('Read the project again')}, read=True)
def _(a):
    r = post('/api/prism/library', force=a.get('refresh'))
    end = time.monotonic() + 60
    while r.get('loading') and (a.get('refresh') or not r.get('tree')) and time.monotonic() < end:
        time.sleep(1)
        r = post('/api/prism/library')
    q = str(a.get('search') or '').lower()
    return {'project': r.get('project'), 'error': r.get('error'), 'assets': [x for x in (r.get('tree') or {}).get('assets') or [] if q in str(x.get('path')).lower()]}


@tool('review_in_prism', 'Mark a version in Prism for the team.', {'asset_path': S('e.g. Props/Nav/compass1'), 'product': S('e.g. compass1_model'), 'version': S('e.g. v0003'),
                                                                'status': S('The mark', enum=['approved', 'changes', 'none']), 'note': S('What should change')}, ('asset_path', 'product', 'version', 'status'))
def _(a):
    return post('/api/prism/review', **a)


@tool('higgsfield_images', 'Images of the connected Higgsfield account, for create_object. Without project_id: the projects.',
      {'project_id': S('A project'), 'folder_id': S('A folder in it'), 'cursor': S('The next page')}, read=True)
def _(a):
    return post('/api/higgsfield/images', **a) if a.get('project_id') else post('/api/higgsfield/projects')


@tool('notes', 'Notes on an object, or without object on MenaProp itself (bugs, ideas).',
      {'object': S('The object; empty = notes on the app'), 'action': S('Default list', enum=['list', 'add', 'edit', 'done', 'delete']),
       'options': {'type': 'object', 'description': 'What the action needs: {"text": "...", "kind": "bug"}, {"id": "...", "done": true} or {"id": "..."}'}})
def _(a):
    act, o = a.get('action') or 'list', dict(a.get('options') or {})
    if a.get('object'):
        j = find(a['object'])
        return {'notes': j.get('notes') or []} if act == 'list' else api('POST', '/api/jobs/%s/notes' % j['id'], dict(o, action=act))
    return {'notes': api('GET', '/api/state').get('app_notes') or []} if act == 'list' else api('POST', '/api/notes', dict(o, action=act))


@tool('menaprop_api', 'Everything else the window can do: one request to the app\'s own local API, with the same checks and no question. GET /api/state (all), /api/objects, /api/jobs/<id>. POST (JSON body): '
      '/api/jobs/<id>/<edit {tool: blender|zbrush|painter|nomad, action: open|apply|revert, bake} | idmap {count} | matpreview {params} | takeover {action: plan|bring|stop, versions, painter} | '
      'threads {action, title} | chatset {model, effort, mode} | hfsource {action: read|price|make|use} | cloud | texsize {sizeLog2}>; /api/clean {action: price|looks|pieces, ...} (a clean image from a '
      'scene; make is paid); /api/import {action: pieces|make, asset_path, product}; /api/move; /api/archive {asset_paths, on}; /api/prism/folder; /api/prism-projects; /api/unity-project {path}; '
      '/api/share {on, dir}; /api/update {action: install}; /api/credits. An error says what is missing.',
      {'method': S('Default POST', enum=['GET', 'POST']), 'path': S('Starts with /api/'), 'body': {'type': 'object', 'description': 'The JSON body of a POST'}}, ('path',), paid=True)
def _(a):
    if not str(a['path']).startswith('/api/'):
        raise ToolError('The path starts with /api/.')
    return api(a.get('method') or 'POST', urllib.parse.quote(a['path'], safe="/?&=%-_.~"), a.get('body') or {})


# ------------------------------------------------------------------ JSON-RPC over stdio
def call_tool(name, args):
    """-> the result of tools/call."""
    fn = CALLS.get(name)
    if not fn:
        return {'content': [{'type': 'text', 'text': 'There is no tool %s.' % name}], 'isError': True}
    try:
        t = next(x for x in TOOLS if x['name'] == name)['inputSchema']
        args = args if isinstance(args, dict) else {}
        odd = [k for k in args if k not in t['properties']]
        missing = [k for k in t['required'] if args.get(k) in (None, '')]
        if odd or missing:
            raise ToolError('%s' % '; '.join((['unknown: %s' % ', '.join(odd)] if odd else []) + (['missing: %s' % ', '.join(missing)] if missing else [])))
        r = fn(args)
        return {'content': r if isinstance(r, list) else [{'type': 'text', 'text': json.dumps(r, ensure_ascii=False, indent=1)}]}
    except ToolError as e:
        return {'content': [{'type': 'text', 'text': str(e)}], 'isError': True}
    except Exception as e:  # noqa: BLE001  a bad value must answer, not end the server
        return {'content': [{'type': 'text', 'text': '%s: %s' % (type(e).__name__, e)}], 'isError': True}


def handle(msg, version=''):
    """One JSON-RPC message -> its answer, or None for a notification."""
    mid, method, p = msg.get('id'), msg.get('method'), msg.get('params') or {}
    if method is None or mid is None:
        return None
    if method == 'initialize':
        r = {'protocolVersion': p.get('protocolVersion') if p.get('protocolVersion') in PROTOCOLS else PROTOCOLS[0],
             'capabilities': {'tools': {}}, 'serverInfo': {'name': 'menaprop', 'title': 'MenaProp', 'version': version or '1'}, 'instructions': INSTRUCTIONS}
    elif method == 'ping':
        r = {}
    elif method == 'tools/list':
        r = {'tools': TOOLS}
    elif method == 'tools/call':
        r = call_tool(p.get('name'), p.get('arguments'))
    else:
        return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': 'Method not found: %s' % method}}
    return {'jsonrpc': '2.0', 'id': mid, 'result': r}


def _stream(fd, mode):
    """stdin / stdout as bytes; the windowed exe may have no sys.stdin although the client gave it a pipe."""
    s = sys.stdin if fd == 0 else sys.stdout
    if s is not None and hasattr(s, 'buffer'):
        return s.buffer
    try:
        return os.fdopen(os.dup(fd), mode)
    except OSError:
        import ctypes
        import msvcrt
        get = ctypes.windll.kernel32.GetStdHandle
        get.restype = ctypes.c_void_p
        return os.fdopen(msvcrt.open_osfhandle(get(-10 if fd == 0 else -11), os.O_RDONLY if fd == 0 else 0), mode)


def serve(inp, out, version=''):
    lock, running = threading.Lock(), []

    def answer(msg):
        r = handle(msg, version)
        if r is not None:
            with lock:
                out.write(json.dumps(r, ensure_ascii=False).encode('utf-8') + b'\n')
                out.flush()
    for line in iter(inp.readline, b''):
        if not line.strip():
            continue
        try:
            msg = json.loads(line.decode('utf-8'))
        except ValueError:
            msg = None
        if not isinstance(msg, dict):
            with lock:
                out.write(b'{"jsonrpc": "2.0", "id": null, "error": {"code": -32700, "message": "Parse error"}}\n')
                out.flush()
            continue
        if msg.get('method') == 'tools/call':                 # beside each other: a wait does not hold up the rest
            t = threading.Thread(target=answer, args=(msg,), daemon=True)
            t.start()
            running = [x for x in running if x.is_alive()] + [t]
        else:
            answer(msg)
    for t in running:                                         # the client closed stdin: answers on the way still go out
        t.join(5)


def version():
    root = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(HERE)
    try:
        with open(os.path.join(root, 'VERSION'), encoding='utf-8') as f:
            return f.read().strip()
    except OSError:
        return ''


def main():
    out = _stream(1, 'wb')
    inp = _stream(0, 'rb')
    sys.stdout = sys.stderr if sys.stderr is not None else open(os.devnull, 'w')          # nothing else may write into the protocol
    try:
        serve(inp, out, version())
    except (BrokenPipeError, OSError):
        pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
