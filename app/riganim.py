# Quick clip changes without Claude (2026-12-07): the rig's own spec (rig/rig_spec.json, written when the object was
# rigged) is changed here and rigging/rig_build.py builds the rig again from it (Blender, a few seconds, free).
#   retime   a clip lasts this many seconds: its keys are spread over the new length, their order and poses kept
#   remove   a clip is dropped
#   copy     a clip is copied under a new name, optionally played backwards (Open -> Close)
# The bones, weights and poses never change here: only the "animations" list. The old spec is kept as
# rig_spec.prev.json so the last change can be undone.
import copy as _copy
import json
import os
import re
import shutil

NAME = re.compile(r'[A-Za-z][A-Za-z0-9_ -]{0,39}')


def spec_path(out_dir):
    return os.path.join(out_dir, 'rig', 'rig_spec.json')


def load(out_dir):
    p = spec_path(out_dir)
    if not os.path.isfile(p):
        raise ValueError('This rig has no spec to change (rig/rig_spec.json); ask the chat to change the clips.')
    with open(p, encoding='utf-8') as f:
        spec = json.load(f)
    if not isinstance(spec, dict) or not isinstance(spec.get('bones'), list):
        raise ValueError('The rig spec cannot be read.')
    return spec


def clips(spec):
    """[{name, seconds, fps, keys}] of the spec's animations."""
    out = []
    for a in spec.get('animations') or []:
        keys = sorted(a.get('keys') or [], key=lambda k: k.get('frame', 1))
        fps = int(a.get('fps') or 30)
        if len(keys) >= 2:
            out.append({'name': a.get('name'), 'fps': fps, 'keys': len(keys),
                        'seconds': round((keys[-1]['frame'] - keys[0]['frame']) / fps, 2)})
    return out


def _find(spec, name):
    for a in spec.get('animations') or []:
        if a.get('name') == name:
            return a
    raise ValueError('There is no clip named %s.' % name)


def change(spec, d):
    """Apply one change to a copy of spec and return it. d: {action: retime|remove|copy, clip, seconds, name, reverse}."""
    spec = _copy.deepcopy(spec)
    a = d.get('action')
    if a == 'retime':
        an = _find(spec, d.get('clip'))
        secs = float(d.get('seconds') or 0)
        if not 0.1 <= secs <= 60:
            raise ValueError('A clip lasts between 0.1 and 60 seconds.')
        keys = sorted(an.get('keys') or [], key=lambda k: k.get('frame', 1))
        f0, f1, fps = keys[0]['frame'], keys[-1]['frame'], int(an.get('fps') or 30)
        span, new = max(1, f1 - f0), max(1, round(secs * fps))
        last = None
        for k in keys:                                  # spread the keys, keep their order, never two on one frame
            f = f0 + round((k['frame'] - f0) * new / span)
            k['frame'] = f if last is None or f > last else last + 1
            last = k['frame']
        an['keys'] = keys
    elif a == 'remove':
        an = _find(spec, d.get('clip'))
        spec['animations'] = [x for x in spec['animations'] if x is not an]
    elif a == 'copy':
        an = _find(spec, d.get('clip'))
        name = str(d.get('name') or '').strip()
        if not NAME.fullmatch(name):
            raise ValueError('A clip name has letters, digits, spaces, _ and - (up to 40), and starts with a letter.')
        if any(x.get('name') == name for x in spec.get('animations') or []):
            raise ValueError('There is a clip named %s already.' % name)
        new = _copy.deepcopy(an)
        new['name'] = name
        if d.get('reverse'):
            keys = sorted(new.get('keys') or [], key=lambda k: k.get('frame', 1))
            f0, f1 = keys[0]['frame'], keys[-1]['frame']
            for k in keys:
                k['frame'] = f0 + f1 - k['frame']
            new['keys'] = sorted(keys, key=lambda k: k['frame'])
        spec['animations'] = list(spec.get('animations') or []) + [new]
    else:
        raise ValueError('unknown clip change')
    return spec


def save(out_dir, spec):
    """Write the new spec, keeping the old one as rig_spec.prev.json."""
    p = spec_path(out_dir)
    shutil.copyfile(p, os.path.join(out_dir, 'rig', 'rig_spec.prev.json'))
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(spec, f, indent=1)
    os.replace(tmp, p)


def undo(out_dir):
    prev = os.path.join(out_dir, 'rig', 'rig_spec.prev.json')
    if not os.path.isfile(prev):
        raise ValueError('There is no earlier clip change to undo.')
    os.replace(prev, spec_path(out_dir))
