# Painter startup hook for unattended prop jobs (asset chat, 2026-12-04).
# Installed copy: Documents/Adobe/Adobe Substance 3D Painter/python/startup/prop_job_hook.py
#
# Does NOTHING unless Painter was started with the environment variable PROP_JOB = path to a job JSON
# (run_prop.painter_job does that). nc's normal Painter launches are untouched.
#
# Job JSON:
#   {"mesh": "D:/.../model.fbx", "basecolor": "D:/.../bc.png" (optional), "out_dir": "D:/.../out",
#    "name": "compass", "shots": ["front", "side", "top", "persp"], "save": true, "quit": true}
# Output in out_dir: <name>_<shot>.png (viewport grabs), <name>.spp, job_log.txt, done.json
# Stage jobs ("stages": [...]) run prop_fakebake.py; "project": "<x.spp>" with the stage open_project opens that
# project instead of creating one (manual fix loop, 2026-12-05). The opened file is never saved over: every save goes
# to out_dir/<name>.spp ("save": false skips the final one).

import json
import os
import time
import traceback

import substance_painter.application as app
import substance_painter.display as display
import substance_painter.event as event
import substance_painter.layerstack as ls
import substance_painter.project as project
import substance_painter.resource as resource
import substance_painter.textureset as ts
import substance_painter.ui as ui

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError as _e6:  # older Painter
    try:
        from PySide2 import QtCore, QtGui, QtWidgets
    except ImportError:
        raise ImportError('prop_job_hook: neither PySide6 nor PySide2 importable (PySide6 error: %s)' % _e6)

JOB = None
LOG = []
_timers = []


def _log(msg):
    line = time.strftime('%H:%M:%S ') + msg
    LOG.append(line)
    print('[prop_job] ' + line)
    if JOB:
        with open(os.path.join(JOB['out_dir'], 'job_log.txt'), 'a', encoding='utf-8') as f:
            f.write(line + '\n')


def _later(ms, fn):
    t = QtCore.QTimer()
    t.setSingleShot(True)
    t.timeout.connect(fn)
    t.start(ms)
    _timers.append(t)


def _finish(ok, err=''):
    with open(os.path.join(JOB['out_dir'], 'done.json'), 'w', encoding='utf-8') as f:
        checks = []
        try:
            with open(os.path.join(JOB['out_dir'], 'checks.json'), encoding='utf-8') as cf:
                checks = json.load(cf)
        except (OSError, ValueError):
            pass
        failed = [c['check'] for c in checks if not c.get('ok')]
        json.dump({'ok': ok and not failed, 'error': err, 'painter': app.version(),
                   'checks_passed': sum(1 for c in checks if c.get('ok')), 'checks_failed': failed}, f, indent=1)
    if JOB.get('quit', True):
        _later(1500, app.close)


def _guard(fn):
    def run():
        try:
            fn()
        except Exception:  # noqa: BLE001  report everything to done.json, never hang
            _log(traceback.format_exc())
            _finish(False, traceback.format_exc())
    return run


# ------------------------------------------------------------------ steps
def _create():
    if project.is_open():
        raise RuntimeError('a project is already open; the hook never touches it')
    _log('Painter %s, creating project from %s' % (app.version(), JOB['mesh']))
    event.DISPATCHER.connect(event.ProjectEditionEntered, _on_edition)
    project.create(mesh_file_path=JOB['mesh'],
                   settings=project.Settings(normal_map_format=project.NormalMapFormat.OpenGL,
                                             import_cameras=False))


def _on_edition(_evt):
    event.DISPATCHER.disconnect(event.ProjectEditionEntered, _on_edition)
    _later(500, _guard(_setup))


def _setup():
    mw = ui.get_main_window()
    mw.showMaximized()
    if JOB.get('basecolor'):
        stack = ts.all_texture_sets()[0].get_stack()
        tex = resource.import_project_resource(JOB['basecolor'], resource.Usage.TEXTURE).identifier()
        fill = ls.insert_fill(ls.InsertPosition.from_textureset_stack(stack))
        fill.set_name('Tripo_BaseColor')
        fill.active_channels = {ts.ChannelType.BaseColor}
        fill.set_source(ts.ChannelType.BaseColor, tex)
        _log('base colour fill added')
    _wait_idle(_shots)


def _wait_idle(then, tries=0):
    if project.is_busy() and tries < 300:
        _later(1000, _guard(lambda: _wait_idle(then, tries + 1)))
        return
    _later(3000, _guard(then))          # a little extra for the viewport to finish drawing


def _viewport_widget(mw):
    # The 3D view is the largest visible child that is not a dock/panel. Logged so we can pin it down later.
    best, area = None, 0
    names = set()
    for w in mw.findChildren(QtWidgets.QWidget):
        if not w.isVisible():
            continue
        names.add(type(w).__name__ + ':' + w.objectName())
        a = w.width() * w.height()
        if a > area and w is not mw and 'Dock' not in type(w).__name__ and w.width() < mw.width():
            best, area = w, a
    _log('widget classes seen: %d' % len(names))
    with open(os.path.join(JOB['out_dir'], 'widgets.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(sorted(names)))
    return best


def _grab(path):
    mw = ui.get_main_window()
    screen = QtGui.QGuiApplication.primaryScreen()
    full = screen.grabWindow(int(mw.winId()))          # screen pixels: works for GPU-drawn views
    full.save(path.replace('.png', '_window.png'))
    vp = _viewport_widget(mw)
    if vp is not None:
        tl = vp.mapTo(mw, QtCore.QPoint(0, 0))
        w, h = vp.width(), vp.height()
        if w > h * 1.3:          # 3D and 2D views side by side: keep the left (3D) half
            w = w // 2
        top = 40                 # skip the tool bar strip at the top of the view
        full.copy(QtCore.QRect(tl.x(), tl.y() + top, w, h - top)).save(path)
        _log('shot %s (viewport %s %dx%d)' % (os.path.basename(path), type(vp).__name__, w, h - top))


SHOTS = {  # rotation in degrees, direction from the centre to the camera
    'front': ([0, 0, 0], (0, 0, 1)),
    'side': ([0, 90, 0], (1, 0, 0)),
    'top': ([-90, 0, 0], (0, 1, 0)),
    'persp': ([-20, 35, 0], (0.55, 0.36, 0.76)),
}


def _shots():
    bb = project.get_scene_bounding_box()
    cam = display.Camera.get_default_camera()
    names = list(JOB.get('shots', ['front', 'side', 'top', 'persp']))
    _log('bbox centre %s radius %.3f' % (bb.center, bb.radius))

    def step():
        if not names:
            _save()
            return
        n = names.pop(0)
        rot, d = SHOTS[n]
        ortho = n != 'persp'
        cam.projection_type = (display.CameraProjectionType.Orthographic if ortho
                               else display.CameraProjectionType.Perspective)
        if ortho:
            cam.orthographic_height = bb.radius * 2.1
            dist = bb.radius * 4.0
        else:
            import math
            dist = bb.radius * 1.15 / math.tan(math.radians(cam.field_of_view) * 0.5)
        cam.rotation = rot
        cam.position = [bb.center[i] + d[i] * dist for i in range(3)]
        _later(2500, _guard(lambda: (_grab(os.path.join(JOB['out_dir'], '%s_%s.png' % (JOB['name'], n))), step())))

    step()


def _save():
    if JOB.get('save', True):
        p = os.path.join(JOB['out_dir'], JOB['name'] + '.spp')
        project.save_as(p)
        _log('saved ' + p)
    _finish(True)


# ------------------------------------------------------------------ fake-bake pipeline
def _run_stages():
    import importlib
    import sys
    # Only from the launcher's environment, never from the job file: a job file must not be able to choose which code runs.
    tools = os.environ.get('PROP_TOOLS')
    if not tools or not os.path.isfile(os.path.join(tools, 'prop_fakebake.py')):
        raise RuntimeError('PROP_TOOLS is not set to the folder with prop_fakebake.py (jobs are started by run_prop.py)')
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import prop_fakebake as pf
    importlib.reload(pf)
    # The stage list, the async stages and the job mapping come from prop_fakebake (repo copy), so this installed hook
    # does not go stale when the pipeline gains a stage. Fallbacks keep older prop_fakebake copies working.
    if hasattr(pf, 'job_from_dict'):
        pj = pf.job_from_dict(JOB)
    else:
        pj = pf.PropJob(mesh=JOB['mesh'], basecolor=JOB['basecolor'], out_dir=JOB['out_dir'], name=JOB['name'],
                        size_log2=JOB.get('size_log2', 10), work_size_log2=JOB.get('work_size_log2', 11),
                        height_depth=float(JOB.get('height_depth', 4.0)))
        pj.variants = JOB.get('variants')
    allowed = getattr(pf, 'STAGES', ('setup', 'shape', 'normal', 'normal_variants', 'bake', 'surface',
                                     'material_oxidized_silver', 'export_unity'))
    async_stages = getattr(pf, 'ASYNC_STAGES', ('bake',))
    funcs = getattr(pf, 'STAGE_FUNCS', {'normal': 'normal_pass'})
    stages = [str(x) for x in JOB['stages']]
    bad = [x for x in stages if x not in allowed]
    if bad:
        raise RuntimeError('unknown stage(s) in the job file: %s' % bad)
    _log('stages %s, Painter %s' % (stages, app.version()))

    def nxt():
        if not stages:
            _wait_idle(_shots)
            return
        st = stages.pop(0)
        _log('stage ' + st)
        if st == 'setup':
            def _entered(_e):
                event.DISPATCHER.disconnect(event.ProjectEditionEntered, _entered)
                _later(500, _guard(lambda: (pf.setup_layers(pj), _log('stage setup ok'), _wait_idle(nxt))))
            _timers.append(_entered)          # Painter holds event callbacks weakly: keep it alive
            event.DISPATCHER.connect(event.ProjectEditionEntered, _entered)
            ui.get_main_window().showMaximized()
            pf.setup(pj)
            return
        elif st in async_stages:
            getattr(pf, funcs.get(st, st))(pj, on_done=lambda: _later(500, _guard(nxt)))
            return
        else:
            getattr(pf, funcs.get(st, st))(pj)
        _log('stage %s ok' % st)
        _wait_idle(nxt)

    nxt()


# ------------------------------------------------------------------ plugin entry points
def _trace(msg):
    import tempfile
    with open(os.path.join(tempfile.gettempdir(), 'prop_job_hook_trace.txt'), 'a', encoding='utf-8') as f:
        f.write(time.strftime('%H:%M:%S ') + msg + '\n')


def _check_job(job):
    """A job file may only name a model, an image, an output folder and known settings. Nothing else is trusted."""
    import re
    if not isinstance(job, dict):
        raise RuntimeError('job file is not a JSON object')
    if not re.fullmatch(r'[A-Za-z0-9_]{1,60}', str(job.get('name', ''))):
        raise RuntimeError('job name must be letters, digits or _')
    mesh = str(job.get('mesh', ''))
    if os.path.splitext(mesh)[1].lower() not in ('.fbx', '.obj', '.glb', '.gltf') or not os.path.isfile(mesh):
        raise RuntimeError('job mesh missing or not a model file')
    hm = job.get('high_mesh')
    if hm and (os.path.splitext(str(hm))[1].lower() not in ('.fbx', '.obj') or not os.path.isfile(str(hm))):
        raise RuntimeError('job high_mesh missing or not an fbx/obj file')
    bc = job.get('basecolor')
    if bc and (os.path.splitext(str(bc))[1].lower() not in ('.png', '.jpg', '.jpeg') or not os.path.isfile(str(bc))):
        raise RuntimeError('job basecolor missing or not an image')
    # manual fix loop: a project to open instead of creating one (stage open_project in prop_fakebake.py), and the
    # material maps put on it as a layer. prop_fakebake checks them again, so an older installed hook stays safe.
    pr = job.get('project')
    if pr and (os.path.splitext(str(pr))[1].lower() != '.spp' or not os.path.isfile(str(pr))):
        raise RuntimeError('job project missing or not an .spp file')
    lm = job.get('layer_maps')
    if lm is not None and (not isinstance(lm, dict) or any(
            os.path.splitext(str(p))[1].lower() != '.png' or not os.path.isfile(str(p)) for p in lm.values())):
        raise RuntimeError('job layer_maps must name existing .png files')
    out = os.path.realpath(str(job.get('out_dir', '')))
    job_dir = os.path.realpath(os.path.dirname(os.environ.get('PROP_JOB', '')))
    if not out or out != job_dir:
        raise RuntimeError('out_dir must be the folder that holds the job file')


def start_plugin():
    global JOB
    path = os.environ.get('PROP_JOB')
    _trace('start_plugin PROP_JOB=%r' % path)
    if not path:
        return                                   # normal launch: do nothing
    with open(path, encoding='utf-8') as f:
        JOB = json.load(f)
    try:
        _check_job(JOB)
    except Exception as e:  # noqa: BLE001  refuse the job, leave Painter usable
        _trace('job refused: %s' % e)
        print('[prop_job] job refused: %s' % e)
        JOB = None
        return
    os.makedirs(JOB['out_dir'], exist_ok=True)
    _log('job ' + path)
    if JOB.get('stages'):
        _later(8000, _guard(_run_stages))        # full fake-bake pipeline (prop_fakebake.py)
    else:
        _later(8000, _guard(_create))            # let the shelf and services start first


def close_plugin():
    pass
