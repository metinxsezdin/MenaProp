# A plan from the open app notes (2026-12-07; Naci's idea "give the app notes to an agent to plan and present for
# approval"). Claude reads the open notes and, read-only (permission mode "plan": it runs nothing and changes nothing),
# the app's own files, then answers with work items; the team approves, skips or comments on each. The plan is kept
# next to app_notes.json (app_plan.json: on the project drive when sharing is on), so a Claude Code session working on
# MenaProp can read the approved items from there; "Copy the approved plan" gives them as text.
# A plan: {t, by, notes: [ids used], summary, items: [{id, title, what, why, kind, size, notes, questions, decision
# (open | approved | skipped), comment, decided_by}], skipped: [{note, reason}]}
import json
import os
import threading
import time
import uuid

LOCK = threading.Lock()
SIZES = ('small', 'medium', 'large')
DECISIONS = ('open', 'approved', 'skipped')
READ_ONLY = ('Edit', 'Write', 'NotebookEdit', 'Bash', 'PowerShell', 'Agent', 'Task')   # planning: it reads, nothing else

PROMPT = """You plan work on MenaProp, a Windows app that turns a concept image into a game-ready prop (Tripo, Blender,
Substance Painter / Designer, Unity maps, Prism Pipeline). The team wrote the notes below while using it: bugs, ideas
and notes. Your task: a short, practical plan a developer can follow, for the team to approve item by item.

Read the app's own files in the current folder where it helps you judge what a note means and how big the work is
(README.md and app/ when they are there). Change nothing and run nothing: this is planning only.

Rules:
- Group notes that are the same work into one item; split a note that is really two jobs.
- Each item: a short title; "what" = what will be done, in plain words the team understands (2-5 sentences, no code);
  "why" = the problem it solves or what it adds; kind bug | idea | note; size small (an hour or two) | medium (about a
  day) | large (several days); "notes" = the ids of the notes it covers; "questions" = what the team must answer
  before the work can start (empty when nothing is unclear).
- Order the items: bugs that block work first, then what helps most for the least work.
- A note that should not be done (already done, unclear, against how the app works) goes to "skipped" with its reason.
- Write in the language most of the notes are written in; keep technical names (Tripo, Painter, Prism) as they are.
"""

SCHEMA = {
    'type': 'object',
    'properties': {
        'summary': {'type': 'string'},
        'items': {'type': 'array', 'items': {'type': 'object', 'properties': {
            'title': {'type': 'string'}, 'what': {'type': 'string'}, 'why': {'type': 'string'},
            'kind': {'type': 'string', 'enum': ['bug', 'idea', 'note']},
            'size': {'type': 'string', 'enum': list(SIZES)},
            'notes': {'type': 'array', 'items': {'type': 'string'}},
            'questions': {'type': 'array', 'items': {'type': 'string'}}},
            'required': ['title', 'what', 'why', 'kind', 'size', 'notes', 'questions']}},
        'skipped': {'type': 'array', 'items': {'type': 'object', 'properties': {
            'note': {'type': 'string'}, 'reason': {'type': 'string'}}, 'required': ['note', 'reason']}}},
    'required': ['summary', 'items', 'skipped']}


def plan_file(notes_path):
    return os.path.join(os.path.dirname(notes_path), 'app_plan.json')


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) and isinstance(d.get('items'), list) else None
    except (OSError, ValueError):
        return None


def _write(path, plan):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.%s.tmp' % uuid.uuid4().hex[:6]
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def message(open_notes):
    rows = [{'id': n['id'], 'kind': n.get('kind', 'note'), 'text': n['text'][:2000], 'by': str(n.get('by') or '').split(' / ')[-1]}
            for n in open_notes]
    return PROMPT + '\nThe open notes (JSON):\n' + json.dumps(rows, ensure_ascii=False, indent=1)


def clean(out, open_notes, by):
    """Claude's answer -> a plan record (unknown note ids dropped, texts cut, every item open)."""
    ids = {n['id'] for n in open_notes}
    s = lambda v, n: str(v or '').strip()[:n]                     # noqa: E731
    items = []
    for it in (out.get('items') if isinstance(out, dict) else None) or []:
        if not isinstance(it, dict) or not s(it.get('title'), 200):
            continue
        items.append({'id': uuid.uuid4().hex[:8], 'title': s(it.get('title'), 200), 'what': s(it.get('what'), 2000),
                      'why': s(it.get('why'), 1000), 'kind': it.get('kind') if it.get('kind') in ('bug', 'idea', 'note') else 'note',
                      'size': it.get('size') if it.get('size') in SIZES else 'medium',
                      'notes': [str(x) for x in it.get('notes') or [] if str(x) in ids],
                      'questions': [s(q, 500) for q in it.get('questions') or [] if s(q, 500)][:8],
                      'decision': 'open', 'comment': '', 'decided_by': ''})
    skipped = [{'note': s(x.get('note'), 40), 'reason': s(x.get('reason'), 500)}
               for x in (out.get('skipped') or []) if isinstance(x, dict) and s(x.get('note'), 40) in ids]
    if not items and not skipped:
        raise ValueError('Claude gave no plan.')
    return {'t': int(time.time() * 1000), 'by': str(by)[:80], 'notes': sorted(ids), 'summary': s(out.get('summary'), 2000),
            'items': items[:40], 'skipped': skipped}


def save_new(path, plan):
    with LOCK:
        _write(path, plan)
    return plan


def decide(path, item_id, decision, comment, by):
    """One item approved / skipped / back to open, with an optional comment. Re-reads the file first (shared)."""
    if decision not in DECISIONS:
        raise ValueError('unknown decision')
    with LOCK:
        plan = load(path)
        if not plan:
            raise ValueError('There is no plan.')
        it = next((x for x in plan['items'] if x.get('id') == item_id), None)
        if not it:
            raise ValueError('That item is gone (the plan may have been made again).')
        it['decision'] = decision
        if comment is not None:
            it['comment'] = str(comment).strip()[:2000]
        it['decided_by'] = str(by)[:80] if decision != 'open' else ''
        _write(path, plan)
        return plan


def approved_text(plan, notes):
    """The approved items as a list to give to whoever does the work (Claude Code on the app)."""
    by_id = {n['id']: n for n in notes or []}
    out = ['MenaProp: approved plan from the app notes (%s)' % time.strftime('%Y-%m-%d', time.localtime(plan['t'] / 1000))]
    n = 0
    for it in plan['items']:
        if it.get('decision') != 'approved':
            continue
        n += 1
        out.append('\n%d. %s [%s, %s]\n   %s' % (n, it['title'], it['kind'], it['size'], it['what'].replace('\n', ' ')))
        if it.get('comment'):
            out.append('   Team: ' + it['comment'].replace('\n', ' '))
        for q in it.get('questions') or []:
            out.append('   Open question: ' + q)
        for nid in it.get('notes') or []:
            if nid in by_id:
                out.append('   Note: ' + by_id[nid]['text'].replace('\n', ' ')[:300])
    return '\n'.join(out) if n else ''
