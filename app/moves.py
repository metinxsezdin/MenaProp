# Moving an asset to another folder of the library, everywhere at once (2026-12-06).
# Dragging an object in the app's left panel moves its Prism asset, the Unity copy of it and the app's own records, so
# that nothing points at the old place afterwards. Every step is written down as it is done; when a step fails, the
# finished ones are undone in reverse order and the error is reported, so a move is all or nothing.
#
# What a move touches (asset "Props/compass1" to the folder "Props/Nav"):
#   Prism     <project>/03_Production/Assets/Props/compass1 -> .../Props/Nav/compass1 (Prism 2.1.4 has no move of
#             its own; its product records and file names use the asset NAME, not its path, so a moved folder stays
#             valid while the name is kept). 00_Pipeline/Assetinfo/assetInfo.json: links to the asset from other
#             entities ("connectedEntities") name it by path, so they are rewritten.
#   Unity     Assets/Prism/Props/compass1 (+ its .meta) -> Assets/Prism/Props/Nav/compass1. Moving a folder together
#             with its .meta files keeps every GUID, so scenes and prefabs that use the model keep working.
#             ProjectSettings/PrismUnity/imports/<id>.json: the import record of each product, renamed to the new id
#             with the new entity path, source path and Unity paths, so "update" keeps finding it.
#             <product>.asset (the Prism asset definition): entityPath follows; addressableKey is NOT changed, so
#             game code that loads the prop by its Addressables address keeps working.
#   App       the object's prism_asset and Prism history (server.py does that part with update()).
# Never moved: a name change (the folder name is the asset name everywhere in Prism), anything onto an existing
# asset, an asset into itself.
import json
import os
import re
import shutil

PATH_RE = re.compile(r'[A-Za-z0-9_]{1,60}(/[A-Za-z0-9_]{1,60}){0,4}')
ASSET_MARKS = ('Export', 'Scenefiles', 'Renders', 'Playblasts', 'Textures')


class MoveError(ValueError):
    pass


def norm(p):
    return str(p or '').strip().strip('/\\').replace('\\', '/')


def target_path(old, folder):
    old, folder = norm(old), norm(folder)
    if not PATH_RE.fullmatch(old):
        raise MoveError('That is not an asset path.')
    if folder and not PATH_RE.fullmatch(folder):
        raise MoveError('Folder names can have letters, digits and _ only.')
    name = old.rsplit('/', 1)[-1]
    new = (folder + '/' + name) if folder else name
    if not PATH_RE.fullmatch(new):
        raise MoveError('The new path is too deep (five folders at most).')
    if new == old:
        raise MoveError('It is already in that folder.')
    if (folder + '/').startswith(old + '/'):
        raise MoveError('An asset cannot be moved into itself.')
    return new


def is_asset_dir(p):
    return os.path.isdir(p) and any(os.path.isdir(os.path.join(p, m)) for m in ASSET_MARKS)


class Journal:
    """Done steps, newest last; undo() reverses them."""

    def __init__(self):
        self.steps = []

    def moved(self, src, dst):
        self.steps.append(('move', src, dst))

    def wrote(self, path, old_text):              # old_text None: the file did not exist before
        self.steps.append(('write', path, old_text))

    def removed(self, path, old_text):
        self.steps.append(('remove', path, old_text))

    def undo(self):
        errors = []
        for kind, a, b in reversed(self.steps):
            try:
                if kind == 'move':
                    if os.path.exists(b) and not os.path.exists(a):
                        os.makedirs(os.path.dirname(a), exist_ok=True)
                        shutil.move(b, a)
                elif kind == 'write':
                    if b is None:
                        if os.path.exists(a):
                            os.remove(a)
                    else:
                        _write(a, b)
                elif kind == 'remove':
                    _write(a, b)
            except OSError as e:
                errors.append('%s: %s' % (a, e))
        self.steps = []
        return errors


def _read(p):
    with open(p, encoding='utf-8') as f:
        return f.read()


def _write(p, text):
    tmp = p + '.mp-tmp'
    with open(tmp, 'w', encoding='utf-8', newline='') as f:
        f.write(text)
    os.replace(tmp, p)


def _move(j, src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.move(src, dst)
    j.moved(src, dst)


def _relink(obj, old, new):
    """Rewrite asset_path values equal to old (or below it) inside connectedEntities lists; True when changed."""
    changed = False
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == 'connectedEntities' and isinstance(v, list):
                for e in v:
                    if isinstance(e, dict) and e.get('type') == 'asset':
                        ap = norm(e.get('asset_path'))
                        if ap == old or ap.startswith(old + '/'):
                            e['asset_path'] = new + ap[len(old):]
                            changed = True
            elif _relink(v, old, new):
                changed = True
    elif isinstance(obj, list):
        for v in obj:
            if _relink(v, old, new):
                changed = True
    return changed


def plan(prism_assets, unity_project, old, folder):
    """What a move will do, without doing it. prism_assets: <project>/03_Production/Assets (or None)."""
    new = target_path(old, folder)
    p = {'old': norm(old), 'new': new, 'prism': None, 'unity': None, 'records': [], 'definitions': []}
    if prism_assets:
        src, dst = os.path.join(prism_assets, *p['old'].split('/')), os.path.join(prism_assets, *new.split('/'))
        if os.path.exists(dst):
            raise MoveError('Prism already has something at %s.' % new)
        if os.path.isdir(src):
            if not is_asset_dir(src):
                raise MoveError('%s in Prism is a folder, not an asset.' % p['old'])
            p['prism'] = {'src': src, 'dst': dst}
    if unity_project and os.path.isdir(os.path.join(unity_project, 'Assets')):
        src = os.path.join(unity_project, 'Assets', 'Prism', *p['old'].split('/'))
        dst = os.path.join(unity_project, 'Assets', 'Prism', *new.split('/'))
        if os.path.isdir(src):
            if os.path.exists(dst):
                raise MoveError('Unity already has a folder at Assets/Prism/%s.' % new)
            p['unity'] = {'src': src, 'dst': dst}
            for root, _, files in os.walk(src):
                for f in files:
                    if f.endswith('.asset'):
                        full = os.path.join(root, f)
                        try:
                            if re.search(r'^\s*entityPath:\s*%s\s*$' % re.escape(p['old']), _read(full), re.M):
                                p['definitions'].append(os.path.relpath(full, src))
                        except (OSError, UnicodeDecodeError):
                            pass
        rec_dir = os.path.join(unity_project, 'ProjectSettings', 'PrismUnity', 'imports')
        for f in sorted(os.listdir(rec_dir)) if os.path.isdir(rec_dir) else []:
            if not f.endswith('.json'):
                continue
            try:
                r = json.loads(_read(os.path.join(rec_dir, f)))
            except (OSError, ValueError):
                continue
            ent = r.get('entity') or {}
            if ent.get('type') == 'asset' and norm(ent.get('asset_path')) == p['old'] and r.get('product'):
                nid = new.replace('/', '__') + '__' + r['product']
                if os.path.exists(os.path.join(rec_dir, nid + '.json')):
                    raise MoveError('Unity already has an import record %s.json.' % nid)
                p['records'].append({'file': os.path.join(rec_dir, f), 'new_file': os.path.join(rec_dir, nid + '.json'), 'id': nid})
    return p


def run(p, pipeline_dir=None):
    """Do a plan. Returns a report; raises MoveError after undoing everything when a step fails."""
    j = Journal()
    old, new = p['old'], p['new']
    done = []
    try:
        if p['prism']:
            _move(j, p['prism']['src'], p['prism']['dst'])
            done.append('Prism folder')
            info = os.path.join(pipeline_dir, 'Assetinfo', 'assetInfo.json') if pipeline_dir else None
            if info and os.path.isfile(info):
                text = _read(info)
                data = json.loads(text)
                if _relink(data, old, new):
                    _write(info, json.dumps(data, indent=4, ensure_ascii=False))
                    j.wrote(info, text)
                    done.append('Prism links')
        if p['unity']:
            src, dst = p['unity']['src'], p['unity']['dst']
            _move(j, src, dst)
            if os.path.isfile(src + '.meta'):
                _move(j, src + '.meta', dst + '.meta')
            done.append('Unity folder')
            for rel in p['definitions']:
                f = os.path.join(dst, rel)
                text = _read(f)
                new_text = re.sub(r'^(\s*entityPath:\s*)%s(\s*)$' % re.escape(old), lambda m: m.group(1) + new + m.group(2), text, flags=re.M)
                if new_text != text:
                    _write(f, new_text)
                    j.wrote(f, text)
            if p['definitions']:
                done.append('Unity asset definition')
        for rec in p['records']:
            text = _read(rec['file'])
            r = json.loads(text)
            r['id'] = rec['id']
            r.setdefault('entity', {})['asset_path'] = new
            seg_old, seg_new = '/Assets/%s/' % old, '/Assets/%s/' % new
            if r.get('sourcePath'):
                r['sourcePath'] = str(r['sourcePath']).replace('\\', '/').replace(seg_old, seg_new, 1)
            u_old, u_new = 'Assets/Prism/%s/' % old, 'Assets/Prism/%s/' % new
            if isinstance(r.get('assetPath'), str) and r['assetPath'].startswith(u_old):
                r['assetPath'] = u_new + r['assetPath'][len(u_old):]
            if isinstance(r.get('textures'), list):
                r['textures'] = [u_new + t[len(u_old):] if isinstance(t, str) and t.startswith(u_old) else t for t in r['textures']]
            _write(rec['new_file'], json.dumps(r, indent=2, ensure_ascii=False) + '\n')
            j.wrote(rec['new_file'], None)
            os.remove(rec['file'])
            j.removed(rec['file'], text)
        if p['records']:
            done.append('Unity import record%s' % ('s' if len(p['records']) > 1 else ''))
        problems = verify(p)
        if problems:
            raise MoveError('the check after the move failed: ' + '; '.join(problems))
    except (OSError, ValueError, KeyError) as e:
        errors = j.undo()
        raise MoveError('Nothing was moved: %s%s' % (str(e)[:300], (' (and undoing failed: %s)' % '; '.join(errors)[:300]) if errors else ''))
    return {'old': old, 'new': new, 'done': done, 'prism': bool(p['prism']), 'unity': bool(p['unity']),
            'records': len(p['records'])}


def verify(p):
    out = []
    for side in ('prism', 'unity'):
        if p[side]:
            if os.path.exists(p[side]['src']):
                out.append('the old %s folder is still there' % side)
            if not os.path.isdir(p[side]['dst']):
                out.append('the new %s folder is missing' % side)
    for rec in p['records']:
        if not os.path.isfile(rec['new_file']) or os.path.isfile(rec['file']):
            out.append('import record %s' % rec['id'])
    return out
