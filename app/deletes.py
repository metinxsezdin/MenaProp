# Deleting a prop everywhere (2026-12-06).
# Prism has no delete for assets (2.1.4 only deletes shots, for good), so a delete here never erases the team's work:
# everything is MOVED into one folder of the project's trash, with a deleted.json that says where each part came from,
# so it can be put back by hand:
#   <project>/00_Pipeline/MenaProp/_deleted/<date>_<Props__lotus>/
#       prism/Props/lotus/...          the Prism asset folder (all products and versions)
#       unity/Props/lotus(.meta)       Assets/Prism/Props/lotus of the Unity project, with its .meta
#       unity_imports/<id>.json        ProjectSettings/PrismUnity/imports records of the asset
#       shared/<object id>/            the object's record on the shared drive (when sharing is on)
#       deleted.json                   who, when, what, and from -> to of every part
# The moves are all or nothing (moves.Journal undoes the done ones when one fails). The object's own working folder
# goes to the Windows Recycle Bin and the app record is removed by server.py after this succeeded.
import json
import os
import time

import moves


def plan(prism_assets, unity_project, path, trash_root, share_dirs=()):
    path = moves.norm(path)
    if not moves.PATH_RE.fullmatch(path):
        raise moves.MoveError('That is not an asset path.')
    parts = path.split('/')
    p = {'path': path, 'prism': None, 'unity': None, 'records': [], 'shared': [d for d in share_dirs if d and os.path.isdir(d)],
         'trash': os.path.join(trash_root, '%s_%s' % (time.strftime('%Y%m%d-%H%M%S'), path.replace('/', '__')))}
    if prism_assets:
        src = os.path.join(prism_assets, *parts)
        if os.path.isdir(src):
            if not moves.is_asset_dir(src):
                raise moves.MoveError('%s in Prism is a folder, not an asset; it is not deleted.' % path)
            p['prism'] = src
    if unity_project and os.path.isdir(os.path.join(unity_project, 'Assets')):
        src = os.path.join(unity_project, 'Assets', 'Prism', *parts)
        if os.path.isdir(src):
            p['unity'] = src
        rec_dir = os.path.join(unity_project, 'ProjectSettings', 'PrismUnity', 'imports')
        for f in sorted(os.listdir(rec_dir)) if os.path.isdir(rec_dir) else []:
            if not f.endswith('.json'):
                continue
            try:
                r = json.loads(moves._read(os.path.join(rec_dir, f)))
            except (OSError, ValueError):
                continue
            ent = r.get('entity') or {}
            if ent.get('type') == 'asset' and moves.norm(ent.get('asset_path')) == path:
                p['records'].append(os.path.join(rec_dir, f))
    base, n = p['trash'], 1
    while os.path.exists(p['trash']):                 # two deletes of the same path in one second
        n += 1
        p['trash'] = '%s_%d' % (base, n)
    return p


def run(p, info):
    """Move every part into the trash folder; all or nothing. Returns {done, trash}."""
    j = moves.Journal()
    t, parts, done, where = p['trash'], p['path'].split('/'), [], []
    try:
        if p['prism']:
            dst = os.path.join(t, 'prism', *parts)
            moves._move(j, p['prism'], dst)
            where.append([p['prism'], dst])
            done.append('Prism asset')
        if p['unity']:
            dst = os.path.join(t, 'unity', *parts)
            moves._move(j, p['unity'], dst)
            where.append([p['unity'], dst])
            if os.path.isfile(p['unity'] + '.meta'):
                moves._move(j, p['unity'] + '.meta', dst + '.meta')
                where.append([p['unity'] + '.meta', dst + '.meta'])
            done.append('Unity folder')
        for f in p['records']:
            dst = os.path.join(t, 'unity_imports', os.path.basename(f))
            moves._move(j, f, dst)
            where.append([f, dst])
        if p['records']:
            done.append('Unity import record%s' % ('s' if len(p['records']) > 1 else ''))
        for d in p['shared']:
            dst = os.path.join(t, 'shared', os.path.basename(d))
            moves._move(j, d, dst)
            where.append([d, dst])
        if p['shared']:
            done.append('shared record')
        os.makedirs(t, exist_ok=True)
        rec = dict(info, asset_path=p['path'], moved=where,
                   restore='Move every "to" back to its "from" (Prism, Unity, shared drive) to bring the asset back.')
        with open(os.path.join(t, 'deleted.json'), 'w', encoding='utf-8') as f:
            json.dump(rec, f, indent=2, ensure_ascii=False)
        for a, _b in where:
            if os.path.exists(a):
                raise OSError('%s is still there after the move' % a)
    except (OSError, ValueError) as e:
        errors = j.undo()
        try:
            if os.path.isfile(os.path.join(t, 'deleted.json')):
                os.remove(os.path.join(t, 'deleted.json'))
        except OSError:
            pass
        for root, _dirs, _files in os.walk(t, topdown=False):      # the empty folders the moves made
            try:
                os.rmdir(root)                                       # only empty ones go
            except OSError:
                pass
        raise moves.MoveError('Nothing was deleted: %s%s' % (str(e)[:300], (' (and undoing failed: %s)' % '; '.join(errors)[:300]) if errors else ''))
    return {'done': done, 'trash': t}
