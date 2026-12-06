# Publish a finished MenaProp prop to a Prism Pipeline project as a product version (2026-12-05).
# Runs with Prism's own Python, without any window:
#   "C:\Program Files\Prism2\Python311\python.exe" publish_prism.py --project <pipeline.json> --asset-path Props/compass1
#       --product compass1_model --model <unity.fbx> [--file <png> ...] [--preview <png>] [--renders <png> ...]
#       [--comment "..."] [--dry-run]
#   python publish_prism.py --list-projects        (Prism's recent projects, as JSON)
# What it makes, with Prism's own path templates (so Prism, and Unity's Prism importer, read it like any export):
#   <asset>/Export/<product>/vNNNN/<asset>_<product>_vNNNN.fbx   preferredFile in versioninfo.json (Unity takes this)
#   <asset>/Export/<product>/vNNNN/<extra files>                 the Unity maps, beside the model
#   <asset>/Export/<product>/master/                             Prism's master copy of the newest version
#   entity preview (Prism's asset thumbnail) from --preview, if the asset has none yet or --set-preview is given
# The asset (entity) is created when missing. Nothing existing is overwritten: every publish is a new version.
# Prints one JSON line starting with "RESULT " at the end.
import argparse
import glob
import json
import os
import shutil
import sys
import time

PRISM_ROOTS = [os.environ.get('PRISM_ROOT') or '', r'C:\Program Files\Prism2', r'C:\Prism2']


def prism_root():
    roots = [os.environ.get('PRISM_ROOT') or '']
    base = os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Prism Pipeline')
    try:        # the Prism 2.1.4+ installer: Program Files\Prism Pipeline\v<x.y.z>, newest first
        roots += sorted((os.path.join(base, d) for d in os.listdir(base) if d.lower().startswith('v')), reverse=True)
    except OSError:
        pass
    for r in roots + [r'C:\Program Files\Prism2', r'C:\Prism2']:
        if r and os.path.isfile(os.path.join(r, 'Scripts', 'PrismCore.py')):
            return r
    raise SystemExit('ERROR Prism was not found.')


def prism_prefs():
    """Prism's own user folder, found the way Prism finds it (PrismCore.getUserPrefDir): PRISM_USER_PREFS, else
    <Documents>/Prism2, where Documents is Windows' real one (often moved into OneDrive on new computers)."""
    if os.getenv('PRISM_USER_PREFS'):
        return os.getenv('PRISM_USER_PREFS')
    docs = os.path.join(os.path.expanduser('~'), 'Documents')
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:     # CSIDL_PERSONAL
            docs = buf.value
    except (OSError, AttributeError):
        pass
    return os.path.join(docs, 'Prism2')


def recent_projects():
    cfg = os.path.join(prism_prefs(), 'Prism.json')
    try:
        with open(cfg, encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {'current': None, 'projects': []}
    cur = (d.get('globals') or {}).get('current project')
    out = []
    for p in d.get('recent_projects') or []:
        path = p.get('configPath')
        if path:
            out.append({'name': p.get('name') or os.path.basename(os.path.dirname(os.path.dirname(path))),
                        'config': path, 'reachable': os.path.isfile(path)})
    return {'current': cur, 'projects': out}


def review(core, entity, a):
    """The review mark of one product version lives in that version's own versioninfo file (keys review, review_note,
    review_by, review_date), next to Prism's comment / user / date; everything else in the file is kept."""
    vers = core.products.getVersionsFromContext(dict(entity, product=a.product)) or []
    v = next((x for x in vers if x.get('version') == a.version and x.get('path')), None)
    if not v:
        raise SystemExit('ERROR version not found: %s %s %s' % (entity['asset_path'], a.product, a.version))
    info_path = core.getVersioninfoPath(v['path'])
    info = (core.getConfig(configPath=info_path) or {}) if os.path.exists(info_path) else {}
    for k in ('review', 'review_note', 'review_by', 'review_date'):
        info.pop(k, None)
    if a.review != 'none':
        info.update(review=a.review, review_note=a.note[:300], review_by=str(core.user or ''),
                    review_date=time.strftime('%d.%m.%y %X'))
    if not a.dry_run:
        core.setConfig(data=info, configPath=info_path)
    print('RESULT ' + json.dumps({'asset_path': entity['asset_path'], 'product': a.product, 'version': a.version,
                                  'review': info.get('review') or '', 'review_note': info.get('review_note') or '',
                                  'review_by': info.get('review_by') or '', 'review_date': info.get('review_date') or '',
                                  'dry_run': a.dry_run}, ensure_ascii=False))


def main():
    for s in (sys.stdout, sys.stderr):    # pipes on Windows default to cp1252: messages are Turkish
        try:
            s.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument('--list-projects', action='store_true')
    ap.add_argument('--project')
    ap.add_argument('--asset-path')
    ap.add_argument('--product')
    ap.add_argument('--model')
    ap.add_argument('--file', action='append', default=[])
    ap.add_argument('--preview')
    ap.add_argument('--set-preview', action='store_true')
    ap.add_argument('--comment', default='')
    ap.add_argument('--source', default='MenaProp')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--review', choices=('approved', 'changes', 'none'),
                    help='only mark an existing version (needs --version): approved / changes wanted / none = clear')
    ap.add_argument('--version')
    ap.add_argument('--note', default='')
    a = ap.parse_args()
    if a.list_projects:
        print('RESULT ' + json.dumps(recent_projects(), ensure_ascii=False))
        return
    for k in ('project', 'asset_path', 'product') + (('version',) if a.review else ('model',)):
        if not getattr(a, k):
            raise SystemExit('ERROR --%s is required' % k.replace('_', '-'))
    if not os.path.isfile(a.project):
        raise SystemExit('ERROR Prism project not found: %s (is the drive connected?)' % a.project)
    for f in ([] if a.review else [a.model]) + a.file + ([a.preview] if a.preview else []):
        if not os.path.isfile(f):
            raise SystemExit('ERROR file not found: %s' % f)

    root = prism_root()
    sys.path.insert(0, os.path.join(root, 'Scripts'))
    t = time.time()
    import PrismCore  # noqa: E402  (Prism's own modules, from its install)
    core = PrismCore.create(app='Standalone', prismArgs=['noUI', 'noProjectBrowser'])
    core.changeProject(a.project)
    if not getattr(core, 'projectPath', None):
        raise SystemExit('ERROR could not open the Prism project: %s' % a.project)
    print('Prism %s, project %s (%.1f s)' % (core.version, core.projectName, time.time() - t))

    asset_path = a.asset_path.strip('/\\').replace('\\', '/')
    entity = {'type': 'asset', 'asset_path': asset_path, 'asset': os.path.basename(asset_path)}
    if a.review:
        return review(core, entity, a)
    asset_dir = os.path.join(core.assetPath, asset_path)
    created = False
    if not os.path.isdir(asset_dir):
        if a.dry_run:
            print('asset will be created: %s' % asset_path)
        else:
            res = core.entities.createEntity(dict(entity), silent=True) or {}
            if res.get('error'):
                raise SystemExit('ERROR could not create the asset: %s' % res['error'])
            created = True
            print('asset created: %s' % asset_path)

    version = core.products.getNextAvailableVersion(dict(entity), a.product)
    target = core.products.generateProductPath(entity=dict(entity), task=a.product, extension='.fbx', version=version,
                                               comment=a.comment, user=core.user)
    if not target:
        raise SystemExit('ERROR could not build the Prism product path')
    vdir = os.path.dirname(target)
    if os.path.exists(vdir) and os.listdir(vdir):
        raise SystemExit('ERROR this version folder is not empty: %s' % vdir)
    result = {'project': core.projectName, 'asset_path': asset_path, 'product': a.product, 'version': version,
              'model': target.replace('\\', '/'), 'files': [], 'created_asset': created, 'dry_run': a.dry_run}
    if a.dry_run:
        print('RESULT ' + json.dumps(result, ensure_ascii=False))
        return

    os.makedirs(vdir, exist_ok=True)
    shutil.copy2(a.model, target)
    for f in a.file:
        dst = os.path.join(vdir, os.path.basename(f))
        shutil.copy2(f, dst)
        result['files'].append(os.path.basename(dst))
    info = {'product': a.product, 'version': version, 'comment': a.comment, 'source': a.source,
            'preferredFile': os.path.basename(target)}
    core.saveVersionInfo(filepath=vdir, details=info)
    print('version written: %s' % vdir)
    try:
        core.products.updateMasterVersion(target)
        result['master'] = True
    except Exception as e:  # noqa: BLE001  the numbered version is the real publish; master is a convenience copy
        result['master'] = False
        print('warning: could not update master: %s' % e)

    if a.preview:
        prv = core.entities.getEntityPreviewPath(dict(entity))
        if prv and (a.set_preview or created or not os.path.isfile(prv)):
            try:
                from qtpy.QtGui import QImage  # noqa: E402  (Prism ships qtpy + PySide)
                img = QImage(a.preview)
                if not img.isNull():
                    img = img.scaledToWidth(250) if img.width() / float(img.height()) > 1.7778 else img.scaledToHeight(141)
                    os.makedirs(os.path.dirname(prv), exist_ok=True)
                    img.save(prv)
                    result['preview'] = True
            except Exception as e:  # noqa: BLE001
                print('warning: could not write the preview: %s' % e)
    print('RESULT ' + json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
