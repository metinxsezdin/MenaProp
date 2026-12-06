"""MenaProp: "Open in ZBrush" (edit by hand), run inside a visible ZBrush (2026-12-06).

    ZBrush.exe -script zb_edit.py <job.json>        (started by server.py; ZBrush stays open for the user)

job.json: {"in": <the object's low as .obj, with its UVs>, "out": <edit/<name>_low_zb.obj>, "done": <opened.json>}
The low is imported, drawn on the canvas in Edit mode, and a button "ZScript > MenaProp Save" is added: it exports
the current mesh to "out" (the next Export also proposes that file). Then "Use edit" in MenaProp takes it back: with
its UVs as an edited low (colour baked from the HD), without UVs (after a ZRemesher or DynaMesh) unwrapped again.
opened.json says the mesh is on the canvas (or why not); MenaProp only reads it for the chat.
"""
import json
import os
import sys
import traceback

from zbrush import commands as zbc

JOB = sys.argv[sys.argv.index('-script') + 2] if '-script' in sys.argv and len(sys.argv) > sys.argv.index('-script') + 2 else ''


def faces():
    try:
        return int(zbc.query_mesh3d(1)[0])
    except Exception:  # noqa: BLE001
        return 0


def main(cfg):
    out = cfg['out']

    def save(sender=''):
        zbc.set_next_filename(out)
        zbc.press('Tool:Export')
        if os.path.isfile(out):
            zbc.message_ok('Saved for MenaProp:\n%s\n\nGo back to MenaProp and press "Use edit".' % out, 'MenaProp')
        else:
            zbc.message_ok('Could not save %s' % out, 'MenaProp')

    zbc.set_next_filename(cfg['in'])
    zbc.press('Tool:Import')
    n = faces()
    if not n:
        raise RuntimeError('the low could not be imported')
    w, h = float(zbc.get('Document:Width')), float(zbc.get('Document:Height'))
    zbc.canvas_click(w * 0.5, h * 0.5, w * 0.6, h * 0.6)             # draw the tool on the canvas
    zbc.set('Transform:Edit', True)
    # framing it (the F key) has no working script call in 2026.2 (press_key "does not work", Transform:Fit did
    # nothing): the note bar says it
    zbc.add_button('ZScript:MenaProp Save', 'Save this mesh for MenaProp, then press "Use edit" in MenaProp', save)
    zbc.set_next_filename(out)                                        # a plain Tool > Export proposes the same file
    zbc.set_notebar_text('MenaProp: F frames the low-poly. Edit it, then ZScript > MenaProp Save', 0)
    return {'ok': True, 'faces': n, 'edit': bool(zbc.is_enabled('Transform:Edit'))}


if JOB:
    try:
        cfg = json.load(open(JOB, encoding='utf-8'))
        res = main(cfg)
    except Exception:  # noqa: BLE001
        res = {'ok': False, 'error': traceback.format_exc()[-1500:]}
        cfg = cfg if 'cfg' in dir() else {}
    if cfg.get('done'):
        with open(cfg['done'], 'w', encoding='utf-8') as f:
            json.dump(res, f, indent=1)
