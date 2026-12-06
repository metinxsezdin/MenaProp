# Version history of an object (2026-12-06).
# Every change that finishes (a run, a material change, an edit by hand, a change the object's Claude made, its parts)
# leaves a copy of the result in <run folder>/versions/vNNN/, so any earlier look can be viewed in 3D and brought back.
#
# What a version holds (about 60 MB at 4K; the preview GLB is not copied, it is made again from these when needed):
#   low.fbx        <name>_low.fbx                       the low-poly
#   maps           substance/<name>_AlbedoTransparency / _MetallicSmoothness / _Normal.png   the Unity maps
#   bake inputs    substance/<name>_AO / _Curvature.png, <name>_basecolor.png   what a Designer material run reads
#   renders        <name>_preview_front.png / _persp.png
#   records        pair.json, summary.json               the low's facts and the run's numbers
#   parts/         the object's separate parts (glass, ...) with their own material, and parts.json
# plus index.json: {versions: [{n, t, label, by, kind, state, files, size, pinned, fp}]}. state = the app's record of
# the material (values, engine, plan) and edits at that time, put back on restore.
# The newest KEEP versions are kept, and every pinned one; older ones are removed (they are this app's own copies).
import hashlib
import json
import os
import shutil
import time
import uuid

KEEP = 15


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


NEEDED = ('low.fbx', 'AlbedoTransparency.png', 'MetallicSmoothness.png', 'Normal.png')


def vdir(out, n):
    return os.path.join(out, 'versions', 'v%03d' % n)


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


def fingerprint(out, name):
    """What the result is now: the low and the three Unity maps, by content. None when there is no full result."""
    f = _files(out, name)
    h = hashlib.sha1()
    for k in NEEDED:
        p = f[k]
        if not os.path.isfile(p):
            return None
        with open(p, 'rb') as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b''):
                h.update(chunk)
    parts = os.path.join(out, 'parts')
    for fn in sorted(os.listdir(parts)) if os.path.isdir(parts) else []:
        p = os.path.join(parts, fn)
        if os.path.isfile(p):
            h.update(fn.encode('utf-8'))
            with open(p, 'rb') as fh:
                h.update(fh.read())
    return h.hexdigest()[:16]


def current(out, name, versions=None):
    """The version number the result is now (same content), or None."""
    fp = fingerprint(out, name)
    for v in reversed(versions if versions is not None else load(out)):
        if fp and v.get('fp') == fp:
            return v['n']
    return None


def snapshot(out, name, label, by='app', kind='', state=None, keep=KEEP):
    """Copy the current result into a new version. Returns the new entry, or None when there is no full result or it
    is the same as the newest version."""
    versions = load(out)
    fp = fingerprint(out, name)
    if not fp or (versions and versions[-1].get('fp') == fp):
        return None
    n = (max(v['n'] for v in versions) + 1) if versions else 1
    d = vdir(out, n)
    if os.path.isdir(d):                                  # a half copy from a crash: start it again
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    size, have = 0, []
    try:
        for k, src in _files(out, name).items():
            if os.path.isfile(src):
                shutil.copyfile(src, os.path.join(d, k))
                size += os.path.getsize(src)
                have.append(k)
        parts = os.path.join(out, 'parts')
        if os.path.isdir(parts):
            shutil.copytree(parts, os.path.join(d, 'parts'))
            size += sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(os.path.join(d, 'parts')) for f in fs)
            have.append('parts')
    except OSError:
        shutil.rmtree(d, ignore_errors=True)
        raise
    e = {'n': n, 't': int(time.time() * 1000), 'label': str(label or 'Change')[:200], 'by': by, 'kind': kind,
         'state': state or {}, 'files': have, 'size': size, 'pinned': False, 'fp': fp}
    versions.append(e)
    versions = prune(out, versions, keep)
    _save(out, versions)
    return e


def prune(out, versions, keep=KEEP):
    """The newest `keep` versions and every pinned one stay; the copies of the others are removed."""
    if len(versions) <= keep:
        return versions
    newest = {v['n'] for v in versions[-keep:]}
    stay = []
    for v in versions:
        if v['n'] in newest or v.get('pinned'):
            stay.append(v)
        else:
            shutil.rmtree(vdir(out, v['n']), ignore_errors=True)
    return stay


def pin(out, n, on):
    versions = load(out)
    v = next((x for x in versions if x['n'] == n), None)
    if not v:
        raise ValueError('There is no version v%03d.' % n)
    v['pinned'] = bool(on)
    _save(out, versions)
    return v


def get(out, n):
    v = next((x for x in load(out) if x['n'] == n), None)
    if not v or not os.path.isdir(vdir(out, n)):
        raise ValueError('There is no version v%03d.' % n)
    return v


def restore(out, name, n):
    """Put version n's files back in their places (the current result must have been kept as a version first).
    Returns its entry. Files of the version that are missing are left as they are now."""
    v = get(out, n)
    d = vdir(out, n)
    for missing in [k for k in NEEDED if k not in v.get('files', [])]:
        raise ValueError('Version v%03d is not complete (%s missing).' % (n, missing))
    for k, dst in _files(out, name).items():
        src = os.path.join(d, k)
        if os.path.isfile(src):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + '.restore.tmp'
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
    parts, src_parts = os.path.join(out, 'parts'), os.path.join(d, 'parts')
    if os.path.isdir(parts):
        shutil.rmtree(parts)
    if os.path.isdir(src_parts):
        shutil.copytree(src_parts, parts)
    return v
