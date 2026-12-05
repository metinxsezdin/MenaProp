# Per-object Claude chat for the MenaProp app (2026-12-05).
# Every job (object) has its own Claude Code conversation (claude -p --resume <session>), run in the job's own folder,
# allowed only to READ files there (renders, maps, summary). Claude answers with structured output: a Turkish reply and
# a list of actions. The app runs the actions itself:
#   set_material, rerun          free: run at once (material only: a few seconds; rerun: Blender + Painter + material)
#   regenerate, retexture        paid (Tripo credits): shown in the chat as a card; they run only after the user
#                                presses "Onayla" in the app
import json
import os
import subprocess
import threading
import time

import tripo_agent

ACTIONS = ('set_material', 'rerun', 'regenerate', 'retexture', 'publish_prism')
PAID = ('regenerate', 'retexture')

SCHEMA = {
    'type': 'object',
    'properties': {
        'reply': {'type': 'string'},
        'actions': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {
                    'type': {'type': 'string', 'enum': list(ACTIONS)},
                    'params': {'type': 'object'},
                    'summary': {'type': 'string'},
                },
                'required': ['type'],
            },
        },
    },
    'required': ['reply'],
}

TOOL_LABELS = {'Read': 'dosyalara bakıyor', 'Glob': 'dosyalara bakıyor', 'StructuredOutput': 'yanıt yazıyor'}


def system_prompt(material_params):
    lines = ['  %s (default %s): %s' % (k, json.dumps(v[0]), v[1]) for k, v in material_params.items()]
    return """You are the assistant for ONE game prop inside the MenaProp app (concept image -> Tripo HD model ->
low-poly made from it in Blender -> Substance Painter bakes -> Substance Designer mask material -> Unity URP maps).
Talk with the user about this object only. Reply in Turkish, short and plain; keep technical words (normal, AO,
roughness, Tripo) in English. The user may not be technical.

You can READ files in the current folder (it is this object's run folder) with the Read tool: look at the renders
before judging the look. Useful files: <name>_preview_front.png, <name>_preview_persp.png (latest render),
shots/<name>_sheet.jpg (low-poly shape), <name>_maps.jpg (Unity maps), input/ (the concept image), summary.json.
You cannot run anything yourself. You change things only through "actions" in your structured output; the app runs
them right after your reply. Never say something is already done: say what will run now.

Actions:
- set_material  (free, seconds): params = only the material values to change; {"reset": true} goes back to defaults.
  Values are 0..1; colours are [r, g, b] in sRGB 0..1. Parameters:
""" + '\n'.join(lines) + """
- rerun  (free, about 2 minutes): params {"faceLimit": 500..5000, "sizeLog2": 10 (1024) or 11 (2048)} - remakes the
  low-poly from the HD model, bakes again, material again. Use for polygon budget or texture size changes.
- regenerate  (PAID, Tripo credits): a brand new HD model from the concept image. params {"highFaces": 20000..2000000,
  "texture_quality": "standard" | "detailed"(4K, costs more)}. Use when the shape itself is wrong.
- retexture  (PAID, Tripo credits): keep the shape, make a new Tripo texture. params {"texture_quality": ...,
  "texture_prompt": optional English description of the wanted colours/materials; without it the concept image is
  used}. Use when the colours/pattern from Tripo are wrong (not for oxide/shine: that is set_material, free).
- publish_prism  (no credits, but writes to the team's shared Prism Pipeline project): publishes the finished prop as a
  new product version (Unity FBX with the maps embedded + the Unity maps), which the Unity project imports with its
  Prism tools. params {"comment": short English/Turkish version note, optional "asset_path" (e.g. "Props/compass1"),
  "product" (e.g. "compass1_model")}; without them the last used / default ones are taken (state: prism_defaults).
  Use only when the user asks to send/publish it to Prism (or Unity through Prism). It needs a finished result.
Paid actions and publish_prism are shown to the user as a confirmation card; mention that paid ones cost Tripo credits.
Prefer free actions. Give at most one rerun/regenerate/retexture per reply. If nothing should run, return an empty
actions list."""


def state_block(j, material_now):
    s = (j.get('summary') or {}).get('steps') or {}
    al = s.get('align') or {}
    st = {'status': j.get('status'), 'step': j.get('step'), 'error': j.get('error') or None,
          'settings': j.get('settings'), 'material_now': material_now,
          'low_faces': al.get('faces'), 'high_tris': al.get('high_tris'),
          'painter_checks_failed': (s.get('painter') or {}).get('checks_failed'),
          'has_hd_model': bool((j.get('tripo') or {}).get('hd_model_id')), 'name': j.get('name'),
          'prism_last': {k: (j.get('prism') or {}).get(k) for k in ('project_name', 'asset_path', 'product', 'version')}
          if j.get('prism') else None,
          'prism_defaults': j.get('prism_defaults')}
    return '[App state, not from the user: %s]' % json.dumps(st, ensure_ascii=False)


def run_turn(j, text, material_params, on_progress, on_proc=None, model='sonnet', timeout_s=600):
    """One chat turn. Returns (reply, actions, session_id)."""
    exe = tripo_agent.find_claude()
    if not exe:
        raise RuntimeError('Claude Code bulunamadı')
    material_now = dict({k: v[0] for k, v in material_params.items()}, **(j.get('material') or {}))
    msg = state_block(j, material_now) + '\n\n' + text
    cmd = [exe, '-p', msg, '--output-format', 'stream-json', '--verbose', '--permission-mode', 'dontAsk',
           '--allowedTools', 'Read(./**)', '--append-system-prompt', system_prompt(material_params),
           '--json-schema', json.dumps(SCHEMA)]
    if j.get('chat_session'):
        cmd += ['--resume', j['chat_session']]
    if model:
        cmd += ['--model', model]
    p = subprocess.Popen(cmd, cwd=j['out_dir'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         encoding='utf-8', errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if on_proc:
        on_proc(p)
    timer = threading.Timer(timeout_s, p.kill)
    timer.start()
    result, session = None, j.get('chat_session')
    try:
        for line in p.stdout:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            session = e.get('session_id') or session
            if e.get('type') == 'assistant':
                for c in e.get('message', {}).get('content', []):
                    if c.get('type') == 'tool_use':
                        on_progress(TOOL_LABELS.get(c.get('name'), 'çalışıyor'))
            elif e.get('type') == 'result':
                result = e
        p.wait()
    finally:
        timer.cancel()
    if result is None:
        raise RuntimeError('Claude yanıt vermedi (%s)' % (p.stderr.read() or '').strip()[-200:])
    out = result.get('structured_output')
    if not isinstance(out, dict):
        try:
            out = json.loads(result.get('result') or '')
        except ValueError:
            out = {'reply': result.get('result') or '(boş yanıt)', 'actions': []}
    actions = [a for a in (out.get('actions') or []) if isinstance(a, dict) and a.get('type') in ACTIONS]
    return (out.get('reply') or '').strip(), actions, session


def now_ms():
    return int(time.time() * 1000)
