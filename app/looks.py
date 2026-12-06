# Material library ("looks"), 2026-12-06: a Designer material's values kept under a name, to give other objects the
# same look (a kit that should match: the same silver, oxide and polish).
# A look keeps the values of how the material LOOKS (metal, oxide, polished edges, roughness, tints); it does not keep
# the thresholds that find the non-metal parts (nonmetal_low/high, nonmetal_sat_low/high): those depend on the colours
# of each object, so every object keeps its own.
# Stored in %LOCALAPPDATA%/PropPipeline/app/looks/: index.json {looks: [{id, name, values, from, t, thumb}]} and a small
# picture per look (the object's front render when it was saved).
import json
import os
import re
import shutil
import subprocess
import time
import uuid

DETECT = ('nonmetal_low', 'nonmetal_high', 'nonmetal_sat_low', 'nonmetal_sat_high')
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def folder(app_dir):
    return os.path.join(app_dir, 'looks')


def load(app_dir):
    try:
        with open(os.path.join(folder(app_dir), 'index.json'), encoding='utf-8') as f:
            d = json.load(f)
        v = d.get('looks') if isinstance(d, dict) else None
        return [x for x in v if isinstance(x, dict) and x.get('id') and isinstance(x.get('values'), dict)] if isinstance(v, list) else []
    except (OSError, ValueError):
        return []


def _save(app_dir, looks):
    d = folder(app_dir)
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, 'index.json.%s.tmp' % uuid.uuid4().hex[:6])
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'looks': looks}, f, indent=1, ensure_ascii=False)
    os.replace(tmp, os.path.join(d, 'index.json'))


def look_values(values, known):
    """The look part of a full set of material values (only known keys, no detection thresholds)."""
    return {k: v for k, v in (values or {}).items() if k in known and k not in DETECT}


def save(app_dir, name, values, known, source='', picture=''):
    """Keep values as a look called name (the same name again: replaced). Returns the look."""
    name = re.sub(r'\s+', ' ', str(name or '')).strip()[:60]
    if not name:
        raise ValueError('Give the look a name.')
    vals = look_values(values, known)
    if not vals:
        raise ValueError('This object has no Designer values to keep.')
    looks = load(app_dir)
    old = next((x for x in looks if x['name'].lower() == name.lower()), None)
    lid = old['id'] if old else uuid.uuid4().hex[:10]
    thumb = ''
    if picture and os.path.isfile(picture):
        thumb = '%s.png' % lid
        dst = os.path.join(folder(app_dir), thumb)
        os.makedirs(folder(app_dir), exist_ok=True)
        try:
            subprocess.run(['magick', picture, '-resize', '160x160', dst], capture_output=True, timeout=60, creationflags=NOWIN, check=True)
        except (OSError, subprocess.SubprocessError):
            shutil.copyfile(picture, dst)
    e = {'id': lid, 'name': name, 'values': vals, 'from': str(source or '')[:80], 't': int(time.time() * 1000),
         'thumb': thumb or (old or {}).get('thumb', '')}
    looks = [x for x in looks if x['id'] != lid] + [e]
    _save(app_dir, looks)
    return e


def get(app_dir, lid):
    e = next((x for x in load(app_dir) if x['id'] == lid), None)
    if not e:
        raise ValueError('There is no such look (any more).')
    return e


def delete(app_dir, lid):
    e = get(app_dir, lid)
    _save(app_dir, [x for x in load(app_dir) if x['id'] != lid])
    if e.get('thumb'):
        try:
            os.remove(os.path.join(folder(app_dir), e['thumb']))
        except OSError:
            pass
