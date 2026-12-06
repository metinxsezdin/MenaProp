# Claude decides the material of a prop from how it looks (2026-12-06).
# Before the Painter step of a new object, Claude (headless, the Read tool only) looks at the concept image and
# writes a material plan; run_prop.py builds it:
#   smart     one smart material from the Painter shelf, its base colours bound to the object. "MenaProp Oxidized
#             Silver" is nc's house look for silver / metal props (shipped with the app).
#   layers    a custom Painter stack over the object's own base colour: fills (colour or the base colour itself,
#             metallic, roughness, opacity, a smart mask) and shelf smart materials as layers.
#   designer  the Substance Designer silver / oxide material with slider values (run_prop.MATERIAL_PARAMS).
# Every name Claude uses is checked against the shelf list; an unknown one is dropped, and a plan that is not usable
# falls back to nc's smart material. Nothing here spends credits.
import json
import os
import subprocess
import threading

from tripo_agent import find_claude, subscription_env

NACI = 'MenaProp Oxidized Silver'
MAX_LAYERS = 8
MODEL = 'fable'

SCHEMA = {
    'type': 'object',
    'properties': {
        'look': {'type': 'string'},
        'engine': {'type': 'string', 'enum': ['smart', 'layers', 'designer']},
        'smart_material': {'type': 'string'},
        'layers': {'type': 'array', 'items': {'type': 'object', 'properties': {
            'name': {'type': 'string'}, 'smart_material': {'type': 'string'},
            'color': {}, 'metallic': {'type': 'number'}, 'roughness': {'type': 'number'}, 'opacity': {'type': 'number'},
            'mask': {'type': 'object', 'properties': {
                'smart_mask': {'type': 'string'}, 'invert': {'type': 'boolean'},
                'id_color': {'type': 'array', 'items': {'type': 'integer'}, 'minItems': 3, 'maxItems': 3}}}}}},
        'designer_params': {'type': 'object'},
        'reason': {'type': 'string'},
    },
    'required': ['look', 'engine', 'reason'],
}


def shelf(app_dir, package_dir):
    """The shelf names: this computer's latest list (written by every Painter run), else the one shipped."""
    for p in (os.path.join(app_dir, 'painter_shelf.json'), os.path.join(package_dir, 'substance', 'painter_shelf.json')):
        try:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            if d.get('smart_masks'):
                return {'smart_materials': sorted(set(d.get('smart_materials') or []) | {NACI}), 'smart_masks': d['smart_masks']}
        except (OSError, ValueError):
            pass
    return {'smart_materials': [NACI], 'smart_masks': ['Dirt Cavities', 'Edges Strong', 'Oxydation']}


def prompt(images, sh, params, id_map=None, preview_path=None):
    plist = '\n'.join('  %s (default %s): %s' % (k, json.dumps(v[0]), v[1]) for k, v in params.items())
    id_block = ''
    regs = (id_map or {}).get('regions') or []
    if regs:
        rlines = '\n'.join('  region %s: id_color %s, average base colour %s, share %.1f%%' % (
            r.get('id', i + 1), r.get('color'), r.get('mean'), float(r.get('share') or 0) * 100)
            for i, r in enumerate(regs))
        prev_line = ('\nLook at the ID map preview (50%% overlay on the base colour) with the Read tool:\n  %s' % preview_path) if preview_path else ''
        id_block = f"""

ID map (colour regions of this prop's texture):{prev_line}
{rlines}
In the "layers" engine, a fill layer may use "mask": {{"id_color": [r, g, b]}} (0..255, one of the exact id_color
values above) to cover only that region (e.g. glass on the dial, brass on the letters)."""
    return f"""You choose the material of ONE game prop in the MenaProp pipeline. Look at the picture(s) with the Read tool:
{chr(10).join('  ' + p for p in images)}
The prop's own base colour texture (from the 3D generator, painted with the concept's colours and detail) sits at the
bottom of the Painter stack; its normal, AO and curvature are baked from a high-poly model. You decide what goes on top.

Engines:
- "smart": one smart material from the shelf, whole. "{NACI}" is the house look for silver / metal props (thin bright
  silver over the base colour, the base colour again at 70% so painted detail stays, dark oxide in the hollows, light
  tarnish, polished edges, relief from the base colour). Use it for silver, pewter, nickel, oxidized or antique
  silver-like metal. Another shelf smart material only when it matches the WHOLE prop.
- "layers": your own stack, bottom to top, up to {MAX_LAYERS} layers, for anything else or mixed materials (gold, bronze,
  copper, iron, wood, stone, painted, leather, fabric, enamel, gems, several materials). Keep the base colour readable,
  as the house look does: a material coat at partial opacity, then {{"color": "basecolor"}} again at 0.5-0.8 opacity
  for the painted detail, then wear: cavity dirt / oxide, edge highlights, dust, with smart masks. Each layer is either
  {{"name", "smart_material": <shelf name>, "opacity"}} or a fill {{"name", "color": [r, g, b] (sRGB 0..1) or
  "basecolor", "metallic": 0..1, "roughness": 0..1, "opacity": 0..1, "mask": {{"smart_mask": <shelf name>,
  "invert": false}} or {{"id_color": [r, g, b]}} or null}}. Names: short, English, letters and _ only.
- "designer": the Substance Designer silver / oxide material with these values (only for silver variants that need
  fine tuning; prefer "smart" for silver):
{plist}

Shelf smart materials: {', '.join(sh['smart_materials'])}
Shelf smart masks: {', '.join(sh['smart_masks'])}
Use only these exact names.{id_block}

Answer with: look (one short sentence: what the prop is made of, as you see it), engine, and smart_material, layers or
designer_params for that engine, and reason (one sentence)."""


def decide(images, run_dir, app_dir, package_dir, params, on_proc=None, timeout_s=600, id_map=None):
    """Returns a checked plan dict (see clean()). Raises RuntimeError when Claude cannot be asked."""
    exe = find_claude()
    if not exe:
        raise RuntimeError('Claude Code not found')
    imgs = [os.path.abspath(p).replace('\\', '/') for p in images if p and os.path.isfile(p)]
    if not imgs:
        return dict(clean({'engine': 'smart', 'smart_material': NACI}, shelf(app_dir, package_dir), params, id_map=id_map),
                    look='', reason='No picture of the object: the house silver look.')
    sh = shelf(app_dir, package_dir)
    prev = None
    if isinstance(id_map, dict) and id_map.get('preview'):
        cand = os.path.abspath(os.path.join(run_dir, id_map['preview'])).replace('\\', '/')
        if os.path.isfile(cand):
            prev = cand
    cmd = [exe, '-p', prompt(imgs, sh, params, id_map=id_map, preview_path=prev), '--output-format', 'json', '--permission-mode', 'dontAsk',
           '--allowedTools', 'Read', '--no-session-persistence', '--json-schema', json.dumps(SCHEMA), '--model', MODEL]
    p = subprocess.Popen(cmd, cwd=run_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8',
                         errors='replace', env=subscription_env(), creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if on_proc:
        on_proc(p)
    timer = threading.Timer(timeout_s, p.kill)
    timer.start()
    try:
        out, err = p.communicate()
    finally:
        timer.cancel()
    try:
        res = json.loads(out)
        plan = res.get('structured_output') if isinstance(res, dict) else None
        if not isinstance(plan, dict):
            plan = json.loads(res.get('result') or '')
    except (ValueError, TypeError, AttributeError):
        raise RuntimeError('Claude gave no material plan (exit %s) %s' % (p.returncode, (err or '')[-200:]))
    return clean(plan, sh, params, id_map=id_map)


def _num(v, lo=0.0, hi=1.0, d=0.5):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return d


def clean(plan, sh, params, id_map=None):
    """Only known names, numbers in range, at most MAX_LAYERS layers; unusable -> nc's smart material."""
    mats, masks = set(sh['smart_materials']), set(sh['smart_masks'])
    id_colors = {tuple(int(x) for x in r['color'][:3]) for r in (id_map or {}).get('regions') or []
                 if isinstance(r, dict) and isinstance(r.get('color'), (list, tuple)) and len(r['color']) >= 3}
    out = {'look': str(plan.get('look') or '')[:200], 'reason': str(plan.get('reason') or '')[:300], 'dropped': []}
    eng = plan.get('engine')
    if eng == 'smart' and plan.get('smart_material') in mats:
        out.update(engine='smart', smart_material=plan['smart_material'])
    elif eng == 'layers' and isinstance(plan.get('layers'), list):
        layers = []
        for n, L in enumerate(plan['layers'][:MAX_LAYERS]):
            if not isinstance(L, dict):
                continue
            name = ''.join(c if c.isalnum() or c == '_' else '_' for c in str(L.get('name') or 'Layer_%d' % n))[:40] or 'Layer_%d' % n
            if L.get('smart_material'):
                if L['smart_material'] in mats:
                    layers.append({'name': name, 'smart_material': L['smart_material'], 'opacity': _num(L.get('opacity'), d=1.0)})
                else:
                    out['dropped'].append('%s (smart material %s)' % (name, L['smart_material']))
                continue
            col = L.get('color', 'basecolor')
            if col != 'basecolor':
                try:
                    col = [_num(x) for x in list(col)[:3]]
                    if len(col) != 3:
                        raise ValueError
                except (TypeError, ValueError):
                    col = 'basecolor'
            m = L.get('mask') if isinstance(L.get('mask'), dict) else None
            mask_out = None
            if m and m.get('id_color') is not None:
                try:
                    ic = tuple(max(0, min(255, int(round(float(x))))) for x in list(m['id_color'])[:3])
                    if len(ic) != 3 or ic not in id_colors:
                        raise ValueError
                    mask_out = {'id_color': list(ic)}
                except (TypeError, ValueError):
                    out['dropped'].append('%s (id_color %s)' % (name, m.get('id_color')))
            elif m and m.get('smart_mask') is not None:
                if m.get('smart_mask') in masks:
                    mask_out = {'smart_mask': m['smart_mask'], 'invert': bool(m.get('invert'))}
                else:
                    out['dropped'].append('%s (mask %s)' % (name, m.get('smart_mask')))
            layers.append({'name': name, 'color': col, 'metallic': _num(L.get('metallic'), d=0.0),
                           'roughness': _num(L.get('roughness')), 'opacity': _num(L.get('opacity'), d=1.0),
                           'mask': mask_out})
        if layers:
            out.update(engine='layers', layers=layers)
    elif eng == 'designer' and isinstance(plan.get('designer_params'), dict):
        dp = {}
        for k, v in plan['designer_params'].items():
            if k in params:
                if isinstance(params[k][0], list):
                    try:
                        dp[k] = [_num(x) for x in list(v)[:3]]
                    except (TypeError, ValueError):
                        pass
                else:
                    dp[k] = _num(v)
        out.update(engine='designer', designer_params=dp)
    if 'engine' not in out:
        out.update(engine='smart', smart_material=NACI)
        out['dropped'].append('the plan was not usable: the house silver look instead')
    return out
