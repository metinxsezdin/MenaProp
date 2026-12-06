# Archive (2026-12-06): an archived prop is hidden in the app's library AND in Prism, through Prism's own "Omit" list:
#   <project>/00_Pipeline/Configs/omits.json  {"asset": ["Props\\lotus", ...], "shot": {...}}
# the same file Prism's right-click "Omit" / "Restore" writes (Prism 2.1.4 ProjectEntities.omitEntity), so an asset
# archived here is omitted in Prism and one omitted in Prism shows as archived here. Nothing is moved or deleted:
# Restore takes it back everywhere. Unity is not touched (its copy keeps working in scenes).
# Without a Prism project the list is kept in the app's settings instead (server.py).
import json
import os
import threading
import uuid

LOCK = threading.Lock()


def norm(p):
    return str(p or '').strip().strip('/\\').replace('\\', '/')


def omits_file(pipeline_dir):
    return os.path.join(pipeline_dir, 'Configs', 'omits.json')


def _read(path):
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}
    except ValueError:
        raise ValueError("Prism's omit list (%s) cannot be read; nothing was changed." % path)


def load(path):
    """The archived (omitted) asset paths, as a/b/c."""
    try:
        d = _read(path)
    except (OSError, ValueError):
        return []
    return [norm(x) for x in d.get('asset') or [] if isinstance(x, str) and norm(x)]


def change(path, paths, on):
    """Add (on) or remove asset paths in Prism's omit list: re-read, change, write at once. Returns the new list.
    Other keys (shots) and the entries Prism wrote stay as they are; new entries are written the way Prism writes
    them (backslashes)."""
    with LOCK:
        d = _read(path)
        cur = [x for x in d.get('asset') or [] if isinstance(x, str)]
        have = {norm(x) for x in cur}
        want = [norm(p) for p in paths if norm(p)]
        if on:
            cur += [p.replace('/', '\\') for p in dict.fromkeys(want) if p not in have]
        else:
            cur = [x for x in cur if norm(x) not in set(want)]
        d['asset'] = cur
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + '.%s.tmp' % uuid.uuid4().hex[:6]
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(d, f, indent=4, ensure_ascii=False)
        os.replace(tmp, path)
        return [norm(x) for x in cur]
