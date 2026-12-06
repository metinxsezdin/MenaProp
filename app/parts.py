# Separate parts of an object (2026-12-06): pieces with their own material that do not go through the bake (glass in a
# lantern, a light, a plain-coloured piece), next to the low-poly and its maps. The object's Claude (or a person) makes
# one in Blender, exports it as GLB with its material (glass: Principled BSDF with Transmission, which glTF keeps as
# KHR_materials_transmission), and adds it; the 3D view shows it with the object, the Unity FBX and Prism take it as an
# own mesh with an own material slot, and it is part of every version.
#   <run>/parts/<part>.glb
#   <run>/parts/parts.json   {"parts": [{"name", "file", "kind", "label", "by", "t"}]}
import json
import os
import re
import shutil
import time
import uuid

NAME_RE = re.compile(r'[A-Za-z0-9_]{1,40}')
KINDS = ('glass', 'emissive', 'colour', 'own')
MAX_BYTES = 200 * 1024 * 1024


def pdir(out):
    return os.path.join(out, 'parts')


def load(parts_dir):
    """The parts listed in parts_dir/parts.json whose file is there."""
    try:
        with open(os.path.join(parts_dir, 'parts.json'), encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    items = d.get('parts') if isinstance(d, dict) else None
    return [p for p in items or [] if isinstance(p, dict) and NAME_RE.fullmatch(str(p.get('name', '')))
            and os.path.isfile(os.path.join(parts_dir, str(p.get('file', ''))))]


def _save(parts_dir, items):
    os.makedirs(parts_dir, exist_ok=True)
    tmp = os.path.join(parts_dir, 'parts.json.%s.tmp' % uuid.uuid4().hex[:6])
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'parts': items}, f, indent=1, ensure_ascii=False)
    os.replace(tmp, os.path.join(parts_dir, 'parts.json'))


def add(out, name, src, kind='own', label='', by='claude'):
    """Add (or replace) a part from a GLB file inside the run folder. Returns its entry."""
    name = str(name or '')
    if not NAME_RE.fullmatch(name):
        raise ValueError('A part name has letters, digits and _ only (up to 40), e.g. "glass".')
    if kind not in KINDS:
        raise ValueError('kind must be one of %s.' % ', '.join(KINDS))
    src = os.path.realpath(os.path.join(out, str(src or '')))
    if not src.startswith(os.path.realpath(out) + os.sep) or not os.path.isfile(src):
        raise ValueError('The part file must be a file inside this object\'s folder.')
    if not src.lower().endswith('.glb'):
        raise ValueError('The part must be a .glb file (export it from Blender as glTF Binary, with its material).')
    with open(src, 'rb') as f:
        head = f.read(4)
    if head != b'glTF' or os.path.getsize(src) > MAX_BYTES:
        raise ValueError('That is not a GLB file (or it is over 200 MB).')
    d = pdir(out)
    os.makedirs(d, exist_ok=True)
    fn = name + '.glb'
    if os.path.realpath(os.path.join(d, fn)) != src:
        shutil.copyfile(src, os.path.join(d, fn + '.tmp'))
        os.replace(os.path.join(d, fn + '.tmp'), os.path.join(d, fn))
    items = [p for p in load(d) if p['name'] != name]
    e = {'name': name, 'file': fn, 'kind': kind, 'label': str(label or name)[:200], 'by': by, 't': int(time.time() * 1000)}
    items.append(e)
    _save(d, items)
    return e


def remove(out, name):
    d = pdir(out)
    items = load(d)
    p = next((x for x in items if x['name'] == name), None)
    if not p:
        raise ValueError('There is no part named %s.' % name)
    _save(d, [x for x in items if x['name'] != name])
    try:
        os.remove(os.path.join(d, p['file']))
    except OSError:
        pass
    return p
