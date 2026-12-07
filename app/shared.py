# MenaProp: objects and their chats on a shared drive, so they follow you to another computer (2026-12-06).
# Off unless the user turns it on (settings "share"). Folder: settings "share_dir", else next to the Prism project:
#   <Prism project>/00_Pipeline/MenaProp/objects/<object id>/
#       object.json                 the object's record: name, settings, status, the whole chat, Claude's session id
#       files/...                   the small results: concept image, renders, preview model, low-poly FBX, Unity maps
#       session/<session id>.jsonl  Claude Code's own conversation file: with it Claude remembers the chat elsewhere
#       busy.json                   which computer is working on the object right now (a chat turn or a job)
#       full/...                    the whole working folder (HD model, Painter project, bakes, history), mirrored
#                                   after every change by the computer that has the object (backup.json says when)
# What never goes there: sign-ins and keys, the per-machine config. An object opened on another computer is
# "partial": you can read and continue its chat, see the results, send it to Prism or export it; "Work on it here"
# takes the working files from full/ (the backup, 2026-12-06: the home computer need not be on) and makes this
# computer its home.
# No locking exists on a synced drive: one file per object, the newer record wins, and busy.json tells the others.
# Standard library only. server.py owns the job list; this module only reads and writes the shared folder.
import glob
import json
import os
import re
import shutil
import time

RECORD = ('id', 'name', 'mode', 'status', 'step', 'error', 'created', 'updated', 'finished', 'settings', 'provider',
          'prism_asset', 'image', 'chat', 'chat_session', 'chat_rev', 'threads', 'chat_model', 'chat_effort', 'chat_mode', 'chat_billing', 'chat_usage',
          'material', 'summary', 'prism', 'costs', 'tripo', 'hunyuan', 'export', 'candidates', 'picked', 'low_pick', 'final', 'rig', 'notes', 'material_plan')
BUSY_FRESH_S = 15 * 60           # a busy mark older than this is from a computer that was switched off mid-work
OUT = '{OUT}'                    # stands for the object's own folder inside a record
# a synced drive makes copies like "low (1).fbx" or "object (conflicted copy).json" when two computers write at once
CONFLICT = re.compile(r' [(](?:[0-9]+|[^)]*conflict[^)]*)[)](?:[.][A-Za-z0-9]+)?$', re.I)


def me():
    # MENAPROP_MACHINE: another name for this computer (two copies of the app on one PC, for testing the sharing)
    return os.environ.get('MENAPROP_MACHINE') or '%s / %s' % (os.environ.get('COMPUTERNAME', '?'), os.environ.get('USERNAME', '?'))


def root(settings):
    """The shared objects folder, or '' when sharing is off or there is no place for it."""
    if not settings.get('share'):
        return ''
    d = settings.get('share_dir') or (os.path.join(os.path.dirname(settings['prism_project']), 'MenaProp', 'objects')
                                       if settings.get('prism_project') else '')
    return os.path.normpath(d) if d else ''


def available(settings):
    """'' when the folder can be used now, else why not (shown in the app)."""
    if not settings.get('share'):
        return 'off'
    d = root(settings)
    if not d:
        return 'Pick a Prism project or a folder first.'
    parent = d if os.path.isdir(d) else os.path.dirname(os.path.dirname(d)) if not settings.get('share_dir') else os.path.dirname(d)
    return '' if os.path.isdir(parent) else 'The shared drive is not connected (%s).' % d


# ------------------------------------------------------------------ records
def _swap(v, a, b):
    """Every string in v that starts with folder a starts with b instead (paths inside a record)."""
    if isinstance(v, str):
        n = v.replace('\\', '/')
        return b + n[len(a):] if n.lower().startswith(a.lower()) else v
    if isinstance(v, list):
        return [_swap(x, a, b) for x in v]
    if isinstance(v, dict):
        return {k: _swap(x, a, b) for k, x in v.items()}
    return v


def to_record(j):
    out = j['out_dir'].replace('\\', '/').rstrip('/')
    rec = {k: j[k] for k in RECORD if k in j}
    rec = _swap(rec, out, OUT)
    rec['home'] = j.get('home') or me()
    rec['writer'] = me()
    rec['log'] = (j.get('log') or [])[-80:]
    return rec


def from_record(rec, out_dir):
    out = out_dir.replace('\\', '/').rstrip('/')
    j = _swap({k: v for k, v in rec.items() if k in RECORD or k in ('home', 'log')}, OUT, out)
    j['out_dir'] = out_dir
    return j


def read(sdir):
    try:
        with open(os.path.join(sdir, 'object.json'), encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) and re.fullmatch(r'[0-9a-f]{10}', str(d.get('id') or '')) else None
    except (OSError, ValueError):
        return None


def listing(sroot):
    """{object id: its shared folder} for every object on the drive."""
    out = {}
    try:
        for name in os.listdir(sroot):
            if re.fullmatch(r'[0-9a-f]{10}', name) and os.path.isfile(os.path.join(sroot, name, 'object.json')):
                out[name] = os.path.join(sroot, name)
    except OSError:
        pass
    return out


def small_files(j):
    """The files of the object that travel: relative paths inside its folder (only those that exist)."""
    n, d = j['name'], j['out_dir']
    rel = ['%s_preview_persp.png' % n, '%s_preview_front.png' % n, '%s_before_front.png' % n, '%s_maps.jpg' % n,
           'shots/%s_sheet.jpg' % n, '%s_preview.glb' % n, '%s_low.fbx' % n, 'summary.json'] + \
          ['substance/%s_%s.png' % (n, k) for k in ('AlbedoTransparency', 'MetallicSmoothness', 'Normal')] + \
          ['multiview/%s.jpeg' % v for v in ('front', 'left', 'back', 'right')]
    if j.get('image'):
        rel.append(j['image'].replace('\\', '/'))
    rel += [c['pic'] for c in j.get('candidates') or [] if c.get('pic')]
    rel += [m['image'] for m in j.get('chat') or [] if isinstance(m.get('image'), str)]      # pictures shared in the chat
    rel += ['rig/' + p for p in (j.get('rig') or {}).get('pictures') or []]
    return [r for r in rel if os.path.isfile(os.path.join(d, r))]


def _copy_newer(src, dst):
    try:
        if os.path.isfile(dst) and os.path.getmtime(dst) >= os.path.getmtime(src) - 1 and os.path.getsize(dst) == os.path.getsize(src):
            return False
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + '.part'
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
        os.utime(dst, (time.time(), os.path.getmtime(src)))
        return True
    except OSError:
        return False


def push(j, sroot):
    """Write the object's record and its small files to the drive. Returns the object's shared folder."""
    sdir = os.path.join(sroot, j['id'])
    os.makedirs(sdir, exist_ok=True)
    for r in small_files(j):
        _copy_newer(os.path.join(j['out_dir'], r), os.path.join(sdir, 'files', r))
    tmp = os.path.join(sdir, 'object.json.part')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(to_record(j), f, ensure_ascii=False)
    os.replace(tmp, os.path.join(sdir, 'object.json'))
    return sdir


def pull_files(sdir, out_dir):
    """Copy the shared small files into the object's local folder (newer ones only). Returns how many were copied."""
    n, base = 0, os.path.join(sdir, 'files')
    for dirpath, _dirs, files in os.walk(base):
        for f in files:
            if f.endswith('.part') or CONFLICT.search(f):
                continue
            src = os.path.join(dirpath, f)
            n += _copy_newer(src, os.path.join(out_dir, os.path.relpath(src, base)))
    return n


# ------------------------------------------------------------------ who is working on it
def set_busy(sdir, what):
    try:
        os.makedirs(sdir, exist_ok=True)
        with open(os.path.join(sdir, 'busy.json'), 'w', encoding='utf-8') as f:
            json.dump({'who': me(), 'what': what, 't': time.time()}, f)
    except OSError:
        pass


def clear_busy(sdir):
    try:
        with open(os.path.join(sdir, 'busy.json'), encoding='utf-8') as f:
            if json.load(f).get('who') != me():
                return
        os.remove(os.path.join(sdir, 'busy.json'))
    except (OSError, ValueError):
        pass


def busy_elsewhere(sdir):
    """{'who', 'what'} while another computer works on the object, else None."""
    try:
        with open(os.path.join(sdir, 'busy.json'), encoding='utf-8') as f:
            b = json.load(f)
        if b.get('who') != me() and time.time() - float(b.get('t') or 0) < BUSY_FRESH_S:
            return {'who': str(b.get('who'))[:80], 'what': str(b.get('what'))[:40]}
    except (OSError, ValueError, TypeError):
        pass
    return None


# ------------------------------------------------------------------ Claude Code's conversation files
def claude_projects():
    return os.path.join(os.path.expanduser('~'), '.claude', 'projects')


def local_session(session):
    """This computer's newest copy of a Claude Code conversation file, or ''."""
    if not session or not re.fullmatch(r'[0-9a-fA-F-]{8,64}', str(session)):
        return ''
    found = glob.glob(os.path.join(claude_projects(), '*', '%s.jsonl' % session))
    return max(found, key=os.path.getmtime) if found else ''


def session_out(session, sdir):
    """After a chat turn: the conversation file goes to the drive."""
    src = local_session(session)
    return bool(src) and _copy_newer(src, os.path.join(sdir, 'session', '%s.jsonl' % session))


def session_in(session, sdir, cwd):
    """Before a chat turn: bring the conversation file from the drive when it is newer than what this computer has
    (or this computer has none). It is put where Claude Code keeps the conversations of folder cwd."""
    if not session or not re.fullmatch(r'[0-9a-fA-F-]{8,64}', str(session)):
        return False
    src = os.path.join(sdir, 'session', '%s.jsonl' % session)
    if not os.path.isfile(src):
        return False
    have = local_session(session)
    if have and os.path.getmtime(have) >= os.path.getmtime(src) - 1:
        return False
    dst = have or os.path.join(claude_projects(), re.sub(r'[^A-Za-z0-9]', '-', os.path.abspath(cwd)), '%s.jsonl' % session)
    return _copy_newer(src, dst)


def history_block(chat, limit=6000):
    """The earlier conversation as text, for a Claude session that does not have it (no conversation file here)."""
    lines = []
    for m in chat or []:
        role, text = m.get('role'), str(m.get('text') or '').strip()
        if role in ('user', 'assistant') and text:
            lines.append('%s: %s' % ('User' if role == 'user' else 'You', text[:1500]))
        elif role in ('note', 'result', 'prism', 'export') and text:
            lines.append('(%s)' % text[:300])
    out, size = [], 0
    for line in reversed(lines):
        size += len(line) + 1
        if size > limit:
            break
        out.append(line)
    if not out:
        return ''
    return ('Earlier conversation about this object. It happened in another Claude session that is not available here, '
            'so it is given to you as text; continue from it and do not mention this note.\n' + '\n'.join(reversed(out)))


# ------------------------------------------------------------------ taking an object over on another computer
# Only the object's home computer runs pipeline steps, because only it has the working files (HD model, Painter
# project, bakes). Another computer can ask for the object: it writes want.json; the home computer, when its app is
# open and the object is idle, copies the working files to full/, names the asker as the new home in the record and
# writes handover.json; the asker then brings full/ into its own folder and removes it from the drive again.
# One home at a time, so the working files never fork.
SKIP_DIRS = ('attempts', '__pycache__', 'old')


def _json(path):
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def want(sdir):
    """Who asked for this object: {'who', 't'} or None."""
    return _json(os.path.join(sdir, 'want.json'))


def ask(sdir):
    os.makedirs(sdir, exist_ok=True)
    with open(os.path.join(sdir, 'want.json'), 'w', encoding='utf-8') as f:
        json.dump({'who': me(), 't': time.time()}, f)


def unask(sdir):
    w = want(sdir)
    if w and w.get('who') == me():
        try:
            os.remove(os.path.join(sdir, 'want.json'))
        except OSError:
            pass


def working_files(out_dir):
    """Every file of the object's folder that a pipeline step may need (relative paths), without old attempts."""
    out = []
    for dirpath, dirs, files in os.walk(out_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if not f.endswith('.part'):
                out.append(os.path.relpath(os.path.join(dirpath, f), out_dir))
    return out


def hand_over(j, sdir, to):
    """Home computer: put the working files on the drive for `to`. Returns (files, bytes)."""
    n = size = 0
    for r in working_files(j['out_dir']):
        src = os.path.join(j['out_dir'], r)
        _copy_newer(src, os.path.join(sdir, 'full', r))
        n += 1
        size += os.path.getsize(src)
    with open(os.path.join(sdir, 'handover.json'), 'w', encoding='utf-8') as f:
        json.dump({'to': to, 'from': me(), 't': time.time(), 'files': n, 'bytes': size}, f)
    try:
        os.remove(os.path.join(sdir, 'want.json'))
    except OSError:
        pass
    return n, size


def handover(sdir):
    return _json(os.path.join(sdir, 'handover.json'))


def backup(j, sdir, upd):
    """The object's whole working folder, mirrored into <sdir>/full on the drive (only files that changed are copied;
    files that are gone here go there too). backup.json says when, for which record ('upd' = the object's 'updated'),
    from which computer, and that it is complete. While it runs, backup.json says running. Returns (files, bytes)."""
    base, info = os.path.join(sdir, 'full'), os.path.join(sdir, 'backup.json')
    _write(info, {'running': True, 'from': me(), 't': time.time(), 'upd': (_json(info) or {}).get('upd')})
    keep, n, size = set(), 0, 0
    for r in working_files(j['out_dir']):
        src = os.path.join(j['out_dir'], r)
        if not _copy_newer(src, os.path.join(base, r)) and not os.path.isfile(os.path.join(base, r)):
            raise OSError('could not copy %s' % r)
        keep.add(os.path.normcase(r))
        n += 1
        size += os.path.getsize(src)
    for dirpath, _dirs, files in os.walk(base):            # mirror: what was removed here goes from the copy too
        for f in files:
            p = os.path.join(dirpath, f)
            if os.path.normcase(os.path.relpath(p, base)) not in keep:
                try:
                    os.remove(p)
                except OSError:
                    pass
    _write(info, {'complete': True, 'from': me(), 't': time.time(), 'upd': upd, 'files': n, 'bytes': size})
    return n, size


def backup_info(sdir):
    """{complete, from, t, upd, files, bytes} of the last backup, or {running, ...}, or None."""
    return _json(os.path.join(sdir, 'backup.json'))


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.part'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f)
    os.replace(tmp, path)


def take_over(sdir, out_dir, keep=False):
    """New home: bring the working files in, then remove them from the drive (keep=True: they stay there as the
    object's backup). Returns how many files came."""
    base, n = os.path.join(sdir, 'full'), 0
    for dirpath, _dirs, files in os.walk(base):
        for f in files:
            if f.endswith('.part'):
                continue
            src = os.path.join(dirpath, f)
            dst = os.path.join(out_dir, os.path.relpath(src, base))
            _copy_newer(src, dst)
            if not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(src):
                raise OSError('could not copy %s' % os.path.relpath(src, base))
            n += 1
    if not keep:
        shutil.rmtree(base, ignore_errors=True)
    try:
        os.remove(os.path.join(sdir, 'handover.json'))
    except OSError:
        pass
    return n
