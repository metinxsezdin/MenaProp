"""MenaProp: low-poly candidates with ZBrush's ZRemesher (quads), run inside ZBrush (2026-12-06).

    ZBrush.exe -script zb_remesh.py <job.json>        (started by substance/run_hidden.py --zbrush, out of sight)

job.json: {"in": <HD model .obj>, "dynamesh": <resolution, 0 = off>, "targets": [{"faces": 3000, "out": <.obj>}, ...],
           "done": <done.json>}
done.json: {"ok", "in_faces", "dyn_faces", "made": [{"faces", "got", "out", "tries"}], "error"}

Why DynaMesh first: a Tripo HD model is hundreds of separate pieces (316 on the test prop) and ZRemesher gives every
piece a minimum of polygons, so the asked count was missed eightfold (5000 asked, 39,556 made). DynaMesh fuses the
model into one closed surface first; the detail is baked from the HD later anyway, the low only needs the shape.
ZRemesher's count is a target, not a promise (it made about twice the asked count on the test prop): up to two more
passes with a corrected target while it misses by more than 20 %. The DynaMesh shape is saved once (zb_shape.obj)
and imported again before every ZRemesher (Edit:Undo does not bring it back). Nothing here may open a question in
ZBrush, a hidden ZBrush would wait for ever: no subtool deletes (they ask "not an undoable operation"), no saves.
Measured on the test prop (995k faces, 316 pieces): DynaMesh 256 -> 83k faces in 1 s; 1000 / 3000 / 8000 asked ->
1024 / 2889 / 10480 made, one piece each, ~100 % quads, same place and size as the HD; 2.6 min in all.
"""
import json
import os
import sys
import time
import traceback

from zbrush import commands as zbc

JOB = sys.argv[sys.argv.index('-script') + 2] if '-script' in sys.argv and len(sys.argv) > sys.argv.index('-script') + 2 else ''
ZR = 'Tool:Geometry:ZRemesher:'


def log(msg):
    with open(JOB + '.log', 'a', encoding='utf-8') as f:
        f.write('%s %s\n' % (time.strftime('%H:%M:%S'), msg))


def faces():
    try:
        return int(zbc.query_mesh3d(1)[0])
    except Exception:  # noqa: BLE001  no mesh yet
        return 0


def zremesh(k):
    zbc.set(ZR + 'Target Polygons Count', max(0.1, round(k, 2)))
    zbc.press(ZR + 'ZRemesher')
    return faces()


def main(cfg):
    res = {'ok': False, 'made': []}
    zbc.set_next_filename(cfg['in'])
    zbc.press('Tool:Import')
    res['in_faces'] = faces()
    log('imported %s faces' % res['in_faces'])
    if not res['in_faces']:
        raise RuntimeError('the HD model could not be imported')
    if cfg.get('dynamesh'):
        zbc.set('Tool:Geometry:DynaMesh:Resolution', int(cfg['dynamesh']))
        zbc.press('Tool:Geometry:DynaMesh:DynaMesh')
    res['dyn_faces'] = base = faces()
    log('dynamesh %s: %s faces' % (cfg.get('dynamesh'), base))
    # the shape every target starts from, saved once and imported again before each ZRemesher (Edit:Undo does not
    # bring it back after a ZRemesher)
    shape = os.path.join(os.path.dirname(os.path.abspath(cfg['done'])), 'zb_shape.obj').replace('\\', '/')
    zbc.set_next_filename(shape)
    zbc.press('Tool:Export')

    def fresh():
        zbc.set_next_filename(shape)
        zbc.press('Tool:Import')
        if faces() != base:
            raise RuntimeError('the saved shape came back with %s faces, not %s' % (faces(), base))

    for t in cfg['targets']:
        want, tries = int(t['faces']), []
        k = want / 1000.0                                        # the slider counts thousands
        fresh()
        got = zremesh(k)
        tries.append([round(k, 2), got])
        while got and not 0.8 * want <= got <= 1.2 * want and len(tries) < 3:   # up to two corrected passes
            k = k * want / got
            fresh()
            got = zremesh(k)
            tries.append([round(k, 2), got])
        log('target %s: %s faces (%s)' % (want, got, tries))
        zbc.set_next_filename(t['out'])
        zbc.press('Tool:Export')
        if not os.path.isfile(t['out']):
            raise RuntimeError('ZBrush did not write %s' % t['out'])
        res['made'].append({'faces': want, 'got': got, 'out': t['out'], 'tries': tries})
    res['ok'] = True
    return res


if JOB:
    try:
        out = main(json.load(open(JOB, encoding='utf-8')))
    except Exception:  # noqa: BLE001  reported in done.json
        out = {'ok': False, 'error': traceback.format_exc()[-1500:]}
        log(out['error'])
    try:
        cfg = json.load(open(JOB, encoding='utf-8'))
        with open(cfg['done'], 'w', encoding='utf-8') as f:
            json.dump(out, f, indent=1)
    finally:
        sys.exit(0 if out.get('ok') else 1)
