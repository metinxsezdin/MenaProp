# Notes (2026-12-06): on a prop, and on the app itself (bugs and ideas for making MenaProp better).
#   Prop notes live in the object's record (job['notes']), so they travel with it to the shared drive and the
#   object's Claude sees the open ones.
#   App notes live in app_notes.json: in the shared objects folder when sharing is on (the whole team writes one
#   list), otherwise in %LOCALAPPDATA%\PropPipeline\app. Every change re-reads the file first and writes it back at
#   once, so two computers adding notes at the same time both keep theirs.
# A note: {id, text, kind (note | bug | idea), done, by, t (ms), edited (ms, optional)}
import json
import os
import threading
import time
import uuid

KINDS = ('note', 'bug', 'idea')
MAX_TEXT = 2000
MAX_NOTES = 500
LOCK = threading.Lock()


def _now():
    return int(time.time() * 1000)


def apply(notes, d, by):
    """One change to a list of notes (returns the new list). d: {action: add | edit | done | delete, ...}."""
    notes = [dict(n) for n in notes or [] if isinstance(n, dict)]
    a = d.get('action')
    if a == 'add':
        text = str(d.get('text') or '').strip()
        if not text:
            raise ValueError('The note is empty.')
        if len(text) > MAX_TEXT:
            raise ValueError('The note is too long (%d characters at most).' % MAX_TEXT)
        kind = d.get('kind') if d.get('kind') in KINDS else 'note'
        if len(notes) >= MAX_NOTES:
            raise ValueError('There are %d notes already; remove some done ones first.' % MAX_NOTES)
        notes.append({'id': uuid.uuid4().hex[:10], 'text': text, 'kind': kind, 'done': False, 'by': str(by)[:80], 't': _now()})
        return notes
    n = next((x for x in notes if x.get('id') == d.get('id')), None)
    if not n:
        raise ValueError('That note is gone (someone may have removed it).')
    if a == 'edit':
        text = str(d.get('text') or '').strip()
        if not text or len(text) > MAX_TEXT:
            raise ValueError('The note is empty or too long.')
        n.update(text=text, edited=_now())
        if d.get('kind') in KINDS:
            n['kind'] = d['kind']
    elif a == 'done':
        n['done'] = bool(d.get('done'))
    elif a == 'delete':
        notes = [x for x in notes if x is not n]
    else:
        raise ValueError('unknown action')
    return notes


def app_file(app_dir, share_root):
    return os.path.join(share_root, 'app_notes.json') if share_root else os.path.join(app_dir, 'app_notes.json')


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        return d.get('notes') if isinstance(d, dict) and isinstance(d.get('notes'), list) else []
    except (OSError, ValueError):
        return []


def change(path, d, by):
    """Re-read, change, write at once (the shared file may have changed on another computer meanwhile)."""
    with LOCK:
        notes = apply(load(path), d, by)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + '.%s.tmp' % uuid.uuid4().hex[:6]
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({'notes': notes}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        return notes


def open_for_claude(notes, limit=20):
    """The open notes of a prop, short, for the object's Claude."""
    return [{'text': n['text'][:400], 'kind': n.get('kind', 'note'), 'by': n.get('by')} for n in notes or []
            if isinstance(n, dict) and not n.get('done')][:limit]
