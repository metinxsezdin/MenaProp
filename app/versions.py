# Version history of an object (2026-12-06; files kept once by content since 0.22.1).
# Every change that finishes (a run, a material change, an edit by hand, a change the object's Claude made, its parts)
# is kept as a version, so any earlier look can be viewed in 3D and brought back.
#
# Files are kept ONCE, by their content: <run>/versions/store/<sha1>.<ext>. A version only lists which stored files it
# uses, so a change that leaves the low-poly and the 4K maps as they were (a glass part, a new label) adds only what
# changed (a few KB), not another 60 MB. What a version lists:
#   low.fbx        <name>_low.fbx                       the low-poly
#   maps           substance/<name>_AlbedoTransparency / _MetallicSmoothness / _Normal.png   the Unity maps
#   bake inputs    substance/<name>_AO / _Curvature.png, <name>_basecolor.png   what a Designer material run reads
#   renders        <name>_preview_front.png / _persp.png
#   records        pair.json, summary.json               the low's facts and the run's numbers
#   parts          the object's separate parts (glass, ...) and parts.json
# index.json: {versions: [{n, t, label, by, kind, state, files, blobs, parts, size, total, pinned, fp}]}; size = what
# the version added to the store, total = the size of all its files. The viewer's GLB of a version is made on the first
# look and kept in the store too, by the content it is made from (two versions with the same low and maps share it);
# it is only a cache, so just the VIEW_KEEP most recently looked at stay.
# The newest KEEP versions are kept, and every pinned one; stored files no version uses any more are removed.
# thumbs/<fp>.jpg: a small picture of each version (THUMB_PX, a few KB), always from the same camera angle (the persp
# render's, tripo/preview_pbr.py): another computer shows them without copying the version (2026-12-08).
# An object brought from the project drive lists all its versions, but only the chosen ones have their files here
# (missing()); the others stay in its backup on the drive and can be brought later (shared.fetch_version).
# Versions from before the store (copies in versions/vNNN/) are moved into it the first time the history is touched.
import hashlib
import json
import os
import shutil
import time
import uuid

KEEP = 15
THUMB_PX = 160         # width of a version's small picture
VIEW_KEEP = 2          # viewer GLBs kept (the most recently looked at); each is about 30-45 MB at 4K
NEEDED = ('low.fbx', 'AlbedoTransparency.png', 'MetallicSmoothness.png', 'Normal.png')


def _files(out, name):
    """version file name -> its place in the run folder."""
    s = os.path.join(out, 'substance')
    return {
        'low.fbx': os.path.join(out, name + '_low.fbx'),
        'AlbedoTransparency.png': os.path.join(s, name + '_AlbedoTransparency.png'),
        'MetallicSmoothness.png': os.path.join(s, name + '_MetallicSmoothness.png'),
        'Normal.png': os.path.join(s, name + '_Normal.png'),
        'AO.png': os.path.join(s, name + '_AO.png'),
        'Curvature.png': os.path.join(s, name + '_Curvature.png'),
        'basecolor.png': os.path.join(out, name + '_basecolor.png'),
        'front.png': os.path.join(out, name + '_preview_front.png'),
        'persp.png': os.path.join(out, name + '_preview_persp.png'),
        'pair.json': os.path.join(out, 'pair.json'),
        'summary.json': os.path.join(out, 'summary.json'),
    }


def vdir(out, n):
    return os.path.join(out, 'versions', 'v%03d' % n)


def store(out):
    return os.path.join(out, 'versions', 'store')


def _ext(name):
    e = os.path.splitext(name)[1].lower()
    return e if e in ('.fbx', '.png', '.json', '.glb', '.jpg', '.webp', '.obj') else '.bin'


def blob_path(out, h, name):
    return os.path.join(store(out), h + _ext(name))


def sha1(path):
    h = hashlib.sha1()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def load(out):
    try:
        with open(os.path.join(out, 'versions', 'index.json'), encoding='utf-8') as f:
            d = json.load(f)
        v = d.get('versions') if isinstance(d, dict) else None
        return [x for x in v if isinstance(x, dict) and isinstance(x.get('n'), int)] if isinstance(v, list) else []
    except (OSError, ValueError):
        return []


def _save(out, versions):
    d = os.path.join(out, 'versions')
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, 'index.json.%s.tmp' % uuid.uuid4().hex[:6])
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'versions': versions}, f, indent=1, ensure_ascii=False)
    os.replace(tmp, os.path.join(d, 'index.json'))


def _current_files(out, name):
    """{version file name: (path, sha1)} of what the result is now, and {part file: (path, sha1)}."""
    main = {k: (p, sha1(p)) for k, p in _files(out, name).items() if os.path.isfile(p)}
    pd = os.path.join(out, 'parts')
    pts = {fn: (os.path.join(pd, fn), sha1(os.path.join(pd, fn))) for fn in sorted(os.listdir(pd))
           if os.path.isfile(os.path.join(pd, fn))} if os.path.isdir(pd) else {}
    return main, pts


def _fp(main_hashes, part_hashes):
    if not all(k in main_hashes for k in NEEDED):
        return None
    h = hashlib.sha1()
    for k in NEEDED:
        h.update(main_hashes[k].encode())
    for fn in sorted(part_hashes):
        h.update(fn.encode('utf-8') + b'=' + part_hashes[fn].encode())
    return h.hexdigest()[:16]


def fingerprint(out, name):
    """What the result is now: the low, the three Unity maps and the parts, by content. None without a full result."""
    main, pts = _current_files(out, name)
    return _fp({k: h for k, (_, h) in main.items()}, {k: h for k, (_, h) in pts.items()})


def _put(out, src, h, name):
    """Copy a file into the store unless that content is there already. Returns the bytes added."""
    dst = blob_path(out, h, name)
    if os.path.isfile(dst):
        return 0
    os.makedirs(store(out), exist_ok=True)
    tmp = dst + '.%s.tmp' % uuid.uuid4().hex[:6]
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)
    return os.path.getsize(dst)


def current(out, name, versions=None):
    """The version number the result is now (same content), or None."""
    fp = fingerprint(out, name)
    for v in reversed(versions if versions is not None else load(out)):
        if fp and v.get('fp') == fp:
            return v['n']
    return None


def migrate(out):
    """Versions from before the store (whole copies in versions/vNNN/): their files move into the store (a content
    that is there already is not kept twice) and their folders go. Returns the bytes freed."""
    versions, freed, changed = load(out), 0, False
    for v in versions:
        if 'blobs' in v:
            continue
        d = vdir(out, v['n'])
        blobs, pts, added = {}, {}, 0
        pd = os.path.join(d, 'parts')
        olds = [(os.path.join(d, k), k, blobs) for k in _files(out, 'x')] + \
            [(os.path.join(pd, fn), fn, pts) for fn in (sorted(os.listdir(pd)) if os.path.isdir(pd) else [])]
        for src, key, into in olds:
            if not os.path.isfile(src):
                continue
            h = sha1(src)
            dst = blob_path(out, h, key)
            if os.path.isfile(dst):
                freed += os.path.getsize(src)
            else:
                os.makedirs(store(out), exist_ok=True)
                os.replace(src, dst)
                added += os.path.getsize(dst)
            into[key] = h
        glb = os.path.join(d, 'preview.glb')
        if os.path.isfile(glb) and all(k in blobs for k in NEEDED):
            dst = _glb_path(out, blobs)
            if os.path.isfile(dst):
                freed += os.path.getsize(glb)
                os.remove(glb)
            else:
                os.replace(glb, dst)
        v.update(blobs=blobs, parts=pts, size=added, total=v.get('size', 0),
                 fp=_fp(blobs, pts) or v.get('fp'))        # the fingerprint is made per file now
        shutil.rmtree(d, ignore_errors=True)
        changed = True
    if changed:
        _save(out, versions)
        freed += gc(out, versions)
    return freed


def snapshot(out, name, label, by='app', kind='', state=None, keep=KEEP):
    """Keep the current result as a new version. Returns the new entry, or None when there is no full result or it is
    the same as the newest version."""
    migrate(out)
    versions = load(out)
    main, pts = _current_files(out, name)
    fp = _fp({k: h for k, (_, h) in main.items()}, {k: h for k, (_, h) in pts.items()})
    if not fp or (versions and versions[-1].get('fp') == fp):
        return None
    n = (max(v['n'] for v in versions) + 1) if versions else 1
    added = 0
    for k, (p, h) in main.items():
        added += _put(out, p, h, k)
    for fn, (p, h) in pts.items():
        added += _put(out, p, h, fn)
    total = sum(os.path.getsize(p) for p, _ in list(main.values()) + list(pts.values()))
    e = {'n': n, 't': int(time.time() * 1000), 'label': str(label or 'Change')[:200], 'by': by, 'kind': kind,
         'state': state or {}, 'files': sorted(main) + (['parts'] if pts else []),
         'blobs': {k: h for k, (_, h) in main.items()}, 'parts': {fn: h for fn, (_, h) in pts.items()},
         'size': added, 'total': total, 'pinned': False, 'fp': fp}
    versions.append(e)
    versions = prune(out, versions, keep)
    _save(out, versions)
    thumb_plain(out, e)
    return e


def prune(out, versions, keep=KEEP):
    """The newest `keep` versions and every pinned one stay; stored files no remaining version uses are removed."""
    if len(versions) > keep:
        newest = {v['n'] for v in versions[-keep:]}
        versions = [v for v in versions if v['n'] in newest or v.get('pinned')]
    gc(out, versions)
    return versions


def gc(out, versions):
    """Remove stored files (and viewer GLBs) that no version uses. Returns the bytes freed."""
    sd = store(out)
    if not os.path.isdir(sd):
        return 0
    used = set()
    for v in versions:
        used.update('%s%s' % (h, _ext(k)) for k, h in (v.get('blobs') or {}).items())
        used.update('%s%s' % (h, _ext(fn)) for fn, h in (v.get('parts') or {}).items())
        if all(k in (v.get('blobs') or {}) for k in NEEDED):
            used.add(os.path.basename(_glb_path(out, v['blobs'])))
    views = sorted((f for f in used if f.startswith('view_') and os.path.isfile(os.path.join(sd, f))),
                   key=lambda f: os.path.getmtime(os.path.join(sd, f)), reverse=True)
    used.difference_update(views[VIEW_KEEP:])          # viewer GLBs are a cache (made again in seconds): the last few stay
    freed = 0
    for fn in os.listdir(sd):
        if fn not in used and not fn.endswith('.tmp'):
            p = os.path.join(sd, fn)
            try:
                freed += os.path.getsize(p)
                os.remove(p)
            except OSError:
                pass
    td = os.path.join(out, 'versions', 'thumbs')
    keep = {os.path.basename(thumb_rel(v)) for v in versions if v.get('fp')}
    for fn in os.listdir(td) if os.path.isdir(td) else []:
        if fn not in keep and not fn.endswith('.tmp'):
            try:
                os.remove(os.path.join(td, fn))
            except OSError:
                pass
    return freed


def disk(out):
    """Bytes the whole history takes on disk."""
    d = os.path.join(out, 'versions')
    return sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(d) for f in fs) if os.path.isdir(d) else 0


def pin(out, n, on):
    versions = load(out)
    v = next((x for x in versions if x['n'] == n), None)
    if not v:
        raise ValueError('There is no version v%03d.' % n)
    v['pinned'] = bool(on)
    _save(out, versions)
    return v


def stored(v):
    """{file name in the store: the version file name or part it is} of a version."""
    return {h + _ext(k): k for d in (v.get('parts') or {}, v.get('blobs') or {}) for k, h in d.items()}


def missing(out, v):
    """The stored files of version v that are not on this computer."""
    return [f for f in stored(v) if not os.path.isfile(os.path.join(store(out), f))]


def get(out, n):
    migrate(out)
    v = next((x for x in load(out) if x['n'] == n), None)
    if not v:
        raise ValueError('There is no version v%03d.' % n)
    if missing(out, v):
        raise ValueError('The files of version v%03d are not on this computer: bring it from the project drive first.' % n)
    return v


def sources(out, n):
    """{version file name: its stored file} of version n."""
    v = get(out, n)
    return {k: blob_path(out, h, k) for k, h in v['blobs'].items()}


def part_files(out, n):
    """[(part file name, its stored file)] of version n."""
    v = get(out, n)
    return [(fn, blob_path(out, h, fn)) for fn, h in sorted((v.get('parts') or {}).items())]


def _glb_path(out, blobs):
    key = hashlib.sha1(''.join(blobs[k] for k in NEEDED).encode()).hexdigest()
    return os.path.join(store(out), 'view_%s.glb' % key)


def glb_path(out, n):
    """Where the viewer's GLB of version n is (or will be) kept. Looking at it marks it as recently used."""
    p = _glb_path(out, get(out, n)['blobs'])
    if os.path.isfile(p):
        os.utime(p)
    return p


def thumb_rel(v):
    """The small picture of version v, inside the run folder: by content, so versions that look the same share it."""
    return 'versions/thumbs/%s.jpg' % v['fp'] if v.get('fp') else None


def has_parts(v):
    """True when separate parts (glass, ...) belong to its look: the render of the low alone does not show them."""
    return any(fn.lower().endswith('.glb') for fn in v.get('parts') or {})


def thumb_save(png, dst):
    """A render -> its small picture: THUMB_PX wide on a light ground, strongly compressed (2-5 KB)."""
    from PIL import Image
    with Image.open(png) as im:
        im = im.convert('RGBA')
        im.thumbnail((THUMB_PX, THUMB_PX), Image.LANCZOS)
        bg = Image.new('RGB', im.size, (245, 243, 241))
        bg.paste(im, mask=im.getchannel('A'))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + '.%s.tmp' % uuid.uuid4().hex[:6]
    bg.save(tmp, 'JPEG', quality=50, optimize=True)
    os.replace(tmp, dst)
    return dst


def thumb_plain(out, v):
    """The small picture from the version's own persp render (no Blender). False when there is none, or when the
    version has parts, which that render does not show."""
    dst, h = thumb_rel(v), (v.get('blobs') or {}).get('persp.png')
    if not dst:
        return False
    dst = os.path.join(out, dst)
    if os.path.isfile(dst):
        return True
    if not h or has_parts(v) or not os.path.isfile(blob_path(out, h, 'persp.png')):
        return False
    try:
        thumb_save(blob_path(out, h, 'persp.png'), dst)
        return True
    except (OSError, ValueError, ImportError):           # a broken picture never stops a version
        return False


def thumb(out, v):
    h = (v.get('blobs') or {}).get('front.png')
    if h and os.path.isfile(blob_path(out, h, 'front.png')):
        return os.path.relpath(blob_path(out, h, 'front.png'), out).replace('\\', '/')
    t = thumb_rel(v)                                     # its files are only on the drive: the small picture
    return t if t and os.path.isfile(os.path.join(out, t)) else None


def restore(out, name, n):
    """Put version n's files back in their places (the current result must have been kept as a version first).
    Returns its entry. Files the version does not list are left as they are now."""
    v = get(out, n)
    for missing in [k for k in NEEDED if k not in v['blobs']]:
        raise ValueError('Version v%03d is not complete (%s missing).' % (n, missing))
    for k, dst in _files(out, name).items():
        h = v['blobs'].get(k)
        if h:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + '.restore.tmp'
            shutil.copyfile(blob_path(out, h, k), tmp)
            os.replace(tmp, dst)
    pd = os.path.join(out, 'parts')
    if os.path.isdir(pd):
        shutil.rmtree(pd)
    if v.get('parts'):
        os.makedirs(pd)
        for fn, h in v['parts'].items():
            shutil.copyfile(blob_path(out, h, fn), os.path.join(pd, fn))
    return v
