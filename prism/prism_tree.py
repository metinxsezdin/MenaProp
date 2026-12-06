# The asset library of a Prism Pipeline project, as JSON, for the MenaProp app's left panel (2026-12-05).
# Runs with Prism's own Python, without any window; reads only, never writes to the project:
#   "<Prism>\Python313\python.exe" prism_tree.py --project <pipeline.json>
# Prints one line "RESULT {...}":
#   {project, root, folders: ["Props", "Props/Emergence", ...],            asset folders (may be empty)
#    assets: [{path: "Props/compass1", name, preview: <file or "">, description,
#              products: [{name, versions: ["v0001", ...], latest, master, comment, user, date, file,
#                          history: [{version, comment, user, date, review, review_note, review_by, review_date}]}]}]}
#   history is newest first; review is '' / 'approved' / 'changes' (written by publish_prism.py --review)
# Prism's layout (default template): <project>/03_Production/Assets/<folders...>/<asset>/Export/<product>/<version>/...
import argparse
import json
import os
import sys


def prism_root():
    roots = [os.environ.get('PRISM_ROOT') or '']
    base = os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Prism Pipeline')
    try:
        roots += sorted((os.path.join(base, d) for d in os.listdir(base) if d.lower().startswith('v')), reverse=True)
    except OSError:
        pass
    roots += [r'C:\Program Files\Prism2', r'C:\Prism2']
    for r in roots:
        if r and os.path.isfile(os.path.join(r, 'Scripts', 'PrismCore.py')):
            return r
    raise SystemExit('ERROR Prism was not found.')


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument('--project', required=True)
    a = ap.parse_args()
    if not os.path.isfile(a.project):
        raise SystemExit('ERROR Prism project was not found: %s (is the drive connected?)' % a.project)
    sys.path.insert(0, os.path.join(prism_root(), 'Scripts'))
    import PrismCore  # noqa: E402
    core = PrismCore.create(app='Standalone', prismArgs=['noUI', 'noProjectBrowser'])
    core.changeProject(a.project)
    if not getattr(core, 'projectPath', None):
        raise SystemExit('ERROR Prism project could not be opened: %s' % a.project)
    base = os.path.normpath(core.assetPath)

    def rel(p):
        return os.path.relpath(os.path.normpath(p), base).replace('\\', '/')

    asset_paths, folder_paths = core.entities.getAssetPaths(returnFolders=True)
    assets = []
    for ap_ in sorted(asset_paths, key=lambda p: rel(p).lower()):
        path = rel(ap_)
        ent = {'type': 'asset', 'asset_path': path, 'asset': os.path.basename(path)}
        products = []
        try:
            for pr in core.products.getProductsFromEntity(dict(ent)) or []:
                name = pr.get('product')
                versions, master, info = [], False, {}
                for v in core.products.getVersionsFromContext(dict(ent, product=name)) or []:
                    ver = v.get('version')
                    if ver == 'master':
                        master = True
                    elif ver:
                        versions.append((ver, v))
                versions.sort(key=lambda x: x[0])
                latest = versions[-1] if versions else None
                history = []
                for ver, v in reversed(versions[-30:]):
                    try:
                        hi = core.products.getVersionInfoFromVersion(v) or {}
                    except Exception:  # noqa: BLE001
                        hi = {}
                    history.append({'version': ver, 'comment': str(hi.get('comment') or '')[:300],
                                    'user': str(hi.get('user') or hi.get('username') or ''), 'date': str(hi.get('date') or ''),
                                    'review': str(hi.get('review') or ''), 'review_note': str(hi.get('review_note') or '')[:300],
                                    'review_by': str(hi.get('review_by') or ''), 'review_date': str(hi.get('review_date') or '')})
                if latest:
                    vi = history[0] if history else {}
                    f = core.products.getPreferredFileFromVersion(latest[1]) or ''
                    info = {'comment': vi.get('comment', ''), 'user': vi.get('user', ''), 'date': vi.get('date', ''),
                            'review': vi.get('review', ''),
                            'file': os.path.basename(f), 'file_path': f.replace('\\', '/')}
                products.append(dict({'name': name, 'history': history, 'versions': [x[0] for x in versions],
                                      'latest': latest[0] if latest else None, 'master': master}, **info))
        except Exception as e:  # noqa: BLE001  one unreadable asset must not hide the rest
            products = [{'name': '?', 'versions': [], 'latest': None, 'master': False, 'comment': 'unreadable: %s' % e}]
        prev = ''
        try:
            p = core.entities.getEntityPreviewPath(dict(ent))
            prev = p if p and os.path.isfile(p) else ''
        except Exception:  # noqa: BLE001
            pass
        desc = ''
        try:
            desc = str(core.entities.getAssetDescription(os.path.basename(path)) or '')[:300]
        except Exception:  # noqa: BLE001
            pass
        assets.append({'path': path, 'name': os.path.basename(path), 'preview': prev.replace('\\', '/'),
                       'description': desc, 'products': products})
    print('RESULT ' + json.dumps({'project': core.projectName, 'root': core.projectPath.replace('\\', '/'),
                                  'folders': sorted({rel(f) for f in folder_paths}, key=str.lower), 'assets': assets},
                                 ensure_ascii=False))


if __name__ == '__main__':
    main()
