# Characters (2026-12-09): a four-legged animal or creature through the app, with the quadruped-walk skill's scripts
# (.claude/skills/quadruped-walk in the package). Nothing here is rewritten from the skill: this module only starts its
# Blender / Python scripts in the object's char/ folder and reads what they print.
#
#   model    the object's model: Tripo Smart Mesh P2 (server.py, paid, a card first) or the user's file
#   check    inspect_mesh.py: normalised mesh.blend, ten pictures, CHECK lines (the pose rules), PROF lines (outlines)
#   rig      the object's Claude writes the joints from PROF + pictures and runs build_rig.py + add_ears.py
#            (rigging/CHARACTER.md says how); the app checks the result. A card shows the bone pictures.
#   clips    walk, trot, gallop, pounce from a stand, pounce out of the trot, sit, lie: the fox's measured params and
#            clip files on this rig (walk.py / pose_clip.py), each measured (target miss, paws under the ground,
#            clicks), and one GLB with all of them for the 3D view
#   videos   reference clips of this animal: local (ComfyUI, MiniMax H3, 4-step LoRA, free) or Higgsfield (paid),
#            from sheet4.py's four-view picture of the rig. A card first.
#   unity    the FBX and the run-time scripts into the Unity project; the chase scene is built and tested in batch
#            mode when the project is not open, else the open editor builds it (build_chase.flag). A card first.
#
# Folder: <run>/char/{model,check,rig,clips,videos,unity}. State: job['character'] (see server.py char_* functions).
import json
import os
import re
import shutil
import subprocess
import time

NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

# key, label, script, the skill's asset it is made from (all measured on the fox; units are "body lengths / 2", so
# they carry over to an animal of similar build)
CLIPS = [('walk', 'Walk', 'walk.py', 'params_fox_reference_match.json'),
         ('trot', 'Trot', 'walk.py', 'params_fox_trot_reference_match.json'),
         ('gallop', 'Gallop', 'pose_clip.py', 'clip_fox_gallop.json'),
         ('pounce_stand', 'Pounce', 'pose_clip.py', 'clip_fox_pounce_three_cameras.json'),
         ('pounce_run', 'Pounce from the trot', 'pose_clip.py', 'clip_fox_running_takeoff.json'),
         ('sit', 'Sit', 'pose_clip.py', 'clip_fox_sit.json'),
         ('lie', 'Lie down', 'pose_clip.py', 'clip_fox_lie.json')]
CYCLE = {'walk': 30, 'trot': 30}           # frames of one cycle (pops.py reads one cycle)
# the same measure on the skill's own fox (assets/fox/rig.blend, 2026-12-09): the clips' jerk is theirs, not the rig's
FOX_JERK = {'walk': 18.8, 'trot': 13.8, 'gallop': 19.3, 'pounce_stand': 28.7, 'pounce_run': 58.3, 'sit': 41.5, 'lie': 17.3}

STEPS = ['model', 'check', 'rig', 'clips', 'videos', 'unity']
LABEL = {'model': 'Model', 'check': 'Check', 'rig': 'Rig', 'clips': 'Clips', 'videos': 'Reference videos', 'unity': 'Unity'}


def skill_dir(root):
    return os.path.join(root, '.claude', 'skills', 'quadruped-walk')


def cdir(out_dir, *sub):
    p = os.path.join(out_dir, 'char', *sub)
    os.makedirs(p, exist_ok=True)
    return p


def rel(out_dir, p):
    return os.path.relpath(p, out_dir).replace('\\', '/')


def blender_run(blender, script, args, blend=None, timeout=900, on_proc=None):
    cmd = ([blender, '--background', '--factory-startup', '--python-exit-code', '1'] + ([blend] if blend else [])
           + ['--python', script, '--'] + list(args))          # a Python error ends Blender with 1, not 0
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                         errors='replace', creationflags=NOWIN)
    if on_proc:
        on_proc(p)
    try:
        out, _ = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        out, _ = p.communicate()
        raise RuntimeError('Blender did not finish %s in %d minutes.' % (os.path.basename(script), timeout // 60))
    return p.returncode, out


def tail(out, n=400):
    lines = [l for l in out.splitlines() if 'Error' in l or 'Traceback' in l or l.startswith(('RIG', 'EARS', 'WALK', 'POSE'))]
    return ' | '.join(lines[-4:])[-n:] or out.strip()[-n:]


# ---------------------------------------------------------------- check
def check(blender, root, model, out_dir, on_proc=None):
    """inspect_mesh.py on the model -> {ok, checks: [{name, ok, text}], pictures: [...], blend, faces}."""
    d = cdir(out_dir, 'check')
    rc, out = blender_run(blender, os.path.join(skill_dir(root), 'scripts', 'inspect_mesh.py'), [model, d], timeout=600, on_proc=on_proc)
    with open(os.path.join(d, 'inspect.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(l for l in out.splitlines() if l.startswith(('CHECK', 'PROF'))))
    if rc != 0 or not os.path.isfile(os.path.join(d, 'mesh.blend')):
        raise RuntimeError('The model check failed in Blender: %s' % tail(out))
    checks = parse_checks(out)
    pics = [rel(out_dir, os.path.join(d, f)) for f in ('view_side.jpg', 'view_q.jpg', 'view_front.jpg', 'view_top.jpg',
                                                         'view_back.jpg', 'view_under.jpg', 'head_front.jpg', 'head_top.jpg',
                                                         'head_left.jpg', 'head_right.jpg') if os.path.isfile(os.path.join(d, f))]
    m = re.search(r'CHECK verts (\d+) faces (\d+)', out)
    return {'ok': all(c['ok'] for c in checks if c['must']), 'checks': checks, 'pictures': pics,
            'blend': rel(out_dir, os.path.join(d, 'mesh.blend')), 'faces': int(m.group(2)) if m else None, 't': int(time.time() * 1000)}


def parse_checks(out):
    """The pass rules of references/model.md, read from inspect_mesh.py's CHECK lines."""
    res = []

    def add(name, ok, text, must=True):
        res.append({'name': name, 'ok': bool(ok), 'text': text, 'must': must})
    m = re.search(r'CHECK loose parts \[([^\]]*)\]', out)
    if m:
        parts = [int(x) for x in m.group(1).split(',') if x.strip()]
        second = len(parts) > 1 and parts[1] > 0.2 * parts[0]
        add('One body', not second, 'Loose parts %s%s' % (parts[:4], ': a second big part (a bushy tail as its own shell is fine; a second animal or a base is not), look at the pictures' if second else ''), must=False)
    m = re.search(r'CHECK ground contacts (\d+)', out)
    add('Four paws on the ground', m and int(m.group(1)) == 4, 'Ground contacts %s (want 4)' % (m.group(1) if m else '?'))
    m = re.search(r'front dx ([\d.]+), hind dx ([\d.]+)', out)
    add('Paws side by side', m and float(m.group(1)) < 0.03 and float(m.group(2)) < 0.03,
        'Left/right offset front %s, hind %s (want under 0.03: more is a walking pose)' % (m.group(1), m.group(2)) if m else 'Paw offset not measured')
    m = re.search(r'CHECK nose tip y ([+-][\d.]+)', out)
    add('Head straight', m and abs(float(m.group(1))) < 0.03, 'Nose tip %s from the middle (want under 0.03)' % (m.group(1) if m else '?'))
    means = [abs(float(x)) for x in re.findall(r'CHECK head slice x [\d.]+: .*?mean ([+-][\d.]+)', out)]
    add('Head symmetric', means and max(means) < 0.03, 'Head slices mean %s (want near 0)' % ', '.join('%.3f' % x for x in means) if means else 'Head slices not measured')
    m = re.search(r'CHECK tail lowest point z ([-\d.]+)', out)
    add('Tail free', m and float(m.group(1)) > 0.10, 'Tail lowest point %s (want above 0.10: on the ground or a leg it fuses)' % (m.group(1) if m else '?'))
    return res


PREVIEW_SCRIPT = r'''
import bpy, sys
bpy.ops.object.select_all(action="DESELECT"); bpy.data.objects["Lion"].select_set(True)
bpy.ops.export_scene.gltf(filepath=sys.argv[sys.argv.index("--") + 1], use_selection=True, export_format="GLB")
'''


def preview_glb(blender, out_dir, name, scratch):
    """The checked (normalised) mesh as <name>_preview.glb: the object's plain model in the 3D view."""
    s = os.path.join(scratch, 'char_preview.py')
    with open(s, 'w', encoding='utf-8') as f:
        f.write(PREVIEW_SCRIPT)
    glb = os.path.join(out_dir, name + '_preview.glb')
    rc, out = blender_run(blender, s, [glb], blend=os.path.join(out_dir, 'char', 'check', 'mesh.blend'), timeout=300)
    return glb if rc == 0 and os.path.isfile(glb) else None


# ---------------------------------------------------------------- rig
def rig_paths(out_dir, name):
    d = cdir(out_dir, 'rig')
    return {'dir': d, 'joints': os.path.join(d, 'joints.json'), 'ears': os.path.join(d, 'ears.json'),
            'body': os.path.join(d, name + '_body.blend'), 'rig': os.path.join(d, name + '_rig.blend')}


def rig_brief(root, out_dir, name, blender):
    """What the object's Claude is told for the rig step (rigging/CHARACTER.md has the steps)."""
    p = rig_paths(out_dir, name)
    sk = skill_dir(root)
    j = lambda x: x.replace('\\', '/')
    return ('(From the app: this is the rig step of a CHARACTER, a four-legged animal. Read %s and follow it step by step. '
            'Values for this object: skill folder %s; Blender %s; checked mesh %s; its CHECK / PROF lines %s; its pictures in %s; '
            'write the joints to %s (and the ears to %s); the rig without ears is %s, the finished rig %s. '
            'Look at every check picture before you answer, and end with one short paragraph in plain words.)' % (
                j(os.path.join(root, 'rigging', 'CHARACTER.md')), j(sk), j(blender), j(os.path.join(out_dir, 'char', 'check', 'mesh.blend')),
                j(os.path.join(out_dir, 'char', 'check', 'inspect.txt')), j(os.path.join(out_dir, 'char', 'check')),
                j(p['joints']), j(p['ears']), j(p['body']), j(p['rig'])))


RIG_INFO = r'''
import bpy, json, sys
rig = bpy.data.objects.get("LionRig"); ob = bpy.data.objects.get("Lion")
out = {"bones": [b.name for b in rig.data.bones] if rig else [], "mesh": bool(ob)}
if ob:
    names = set(out["bones"]); vg = {g.index: g.name for g in ob.vertex_groups}
    out["unweighted"] = sum(1 for v in ob.data.vertices if not any(g.weight > 1e-4 and vg.get(g.group) in names for g in v.groups))
    out["empty_bones"] = sorted(names - {vg[g.group] for v in ob.data.vertices for g in v.groups if g.weight > 1e-3 and g.group in vg})
print("RIGINFO " + json.dumps(out))
'''


def rig_verify(blender, out_dir, name, scratch):
    """The finished rig the chat turn left: {ok, bones, unweighted, empty_bones, pictures, problems}."""
    p = rig_paths(out_dir, name)
    if not os.path.isfile(p['rig']):
        return {'ok': False, 'problems': ['No finished rig (%s) was written.' % os.path.basename(p['rig'])]}
    s = os.path.join(scratch, 'rig_info.py')
    with open(s, 'w', encoding='utf-8') as f:
        f.write(RIG_INFO)
    rc, out = blender_run(blender, s, [], blend=p['rig'], timeout=300)
    line = next((l for l in out.splitlines() if l.startswith('RIGINFO ')), None)
    if not line:
        return {'ok': False, 'problems': ['The rig file could not be read: %s' % tail(out)]}
    info = json.loads(line[8:])
    need = {'hips', 'spine_a', 'spine_b', 'spine_c', 'neck', 'head', 'tail_a', 'tail_e'} | {
        '%s_%s_%s' % (k, s_, x) for s_ in ('left', 'right') for k, xs in (('arm', 'abc'), ('leg', 'abcd')) for x in xs}
    problems = []
    if not info.get('mesh'):
        problems.append('The rig has no mesh called Lion.')
    miss = sorted(need - set(info['bones']))
    if miss:
        problems.append('Bones missing: %s.' % ', '.join(miss))
    if info.get('unweighted'):
        problems.append('%d vertices follow no bone.' % info['unweighted'])
    if info.get('empty_bones'):
        problems.append('Bones that move no vertex: %s.' % ', '.join(info['empty_bones'][:8]))
    pics = []
    for f in sorted(os.listdir(p['dir'])):
        if f.lower().endswith('.jpg') and ('_bones_' in f or '_pose_' in f):
            pics.append(rel(out_dir, os.path.join(p['dir'], f)))
    ears = sum(1 for b in info['bones'] if b.startswith('ear_'))
    return {'ok': not problems, 'bones': len(info['bones']), 'ears': ears, 'unweighted': info.get('unweighted'),
            'empty_bones': info.get('empty_bones') or [], 'pictures': pics[:8], 'problems': problems,
            'blend': rel(out_dir, p['rig']), 't': int(time.time() * 1000)}


# ---------------------------------------------------------------- clips
def clips_build(blender, root, out_dir, name, on_step, on_proc=None):
    """Every clip on the finished rig, measured. Returns [{key, label, ok, fbx, blend, frames, miss_cm, sink_cm,
    click_deg, note}]. A clip that fails is reported, the others go on."""
    sk = skill_dir(root)
    rig = rig_paths(out_dir, name)['rig']
    d = cdir(out_dir, 'clips')
    res = []
    for i, (key, label, script, src) in enumerate(CLIPS):
        on_step('Clips: %s (%d of %d)' % (label.lower(), i + 1, len(CLIPS)))
        base = '%s_%s' % (name, key)
        rc, out = blender_run(blender, os.path.join(sk, 'scripts', script), [rig, d, base, os.path.join(sk, 'assets', src)],
                              timeout=900, on_proc=on_proc)
        fbx, blend = os.path.join(d, base + '.fbx'), os.path.join(d, base + '.blend')
        r = {'key': key, 'label': label, 'ok': rc == 0 and os.path.isfile(fbx) and os.path.isfile(blend) and 'Traceback' not in out}
        with open(os.path.join(d, base + '.log'), 'w', encoding='utf-8') as f:
            f.write(out)
        if not r['ok']:
            r['note'] = tail(out)
            res.append(r)
            continue
        r.update(fbx=rel(out_dir, fbx), blend=rel(out_dir, blend))
        m = re.search(r'WALK frames (\d+) .*?planted paw miss ([\d.]+) m, wrist/hock target miss ([\d.]+) m', out)
        if m:
            r['frames'], r['miss_cm'] = int(m.group(1)), round(100 * max(float(m.group(2)), float(m.group(3))), 2)
        m = re.search(r'POSE frames (\d+) \| wrist / hock missed its target by \(m, at frame\): (.*)', out)
        if m:
            r['frames'] = int(m.group(1))
            r['miss_cm'] = round(100 * max([float(x) for x in re.findall(r' ([\d.]+) f\d+', ' ' + m.group(2))] or [0]), 2)
        r.update(measure(blender, sk, blend, r.get('frames') or 60, CYCLE.get(key), on_proc), fox_click_deg=FOX_JERK.get(key))
        res.append(r)
    return res


def measure(blender, sk, blend, frames, cycle, on_proc=None):
    """pawheight.py: the paws' lowest skin point per frame (sink = how far a paw goes under the ground at worst);
    pops.py: the biggest change of turning speed of a leg bone between two frames, both sides (the fox's walk reads
    about 10 at the toes; a click reads much more and stands alone in the per-frame list)."""
    out = {}
    _, txt = _run_with_file(blender, os.path.join(sk, 'scripts', 'pawheight.py'), blend, [str(frames)], on_proc)
    z = {}
    for m in re.finditer(r'PAWZ (\w+) lowest z \(cm\) per frame: (.*)', txt):
        z[m.group(1)] = [float(x) for x in m.group(2).split()]
    if z:
        out['sink_cm'] = max(0.0, round(-min(min(v) for v in z.values()), 1))
    worst = 0.0
    for side in ([], ['right']):
        _, txt = _run_with_file(blender, os.path.join(sk, 'scripts', 'pops.py'), blend, [str(cycle or min(frames, 120))] + side, on_proc)
        for m in re.finditer(r'POP (?:arm|leg)_\w+\s+max turn [\d.]+ deg/frame at f\d+ \| biggest change of speed ([\d.]+)', txt):
            worst = max(worst, float(m.group(1)))
    out['click_deg'] = round(worst, 1)
    return out


def _run_with_file(blender, script, blend, args, on_proc):
    """pawheight.py / pops.py open the .blend given as their first argument after --."""
    return blender_run(blender, script, [blend] + list(args), timeout=600, on_proc=on_proc)


GLB_SCRIPT = r'''
import bpy, sys, os
a = sys.argv[sys.argv.index("--") + 1:]; rigf, out = a[0], a[1]; clips = a[2:]
bpy.ops.wm.open_mainfile(filepath=rigf)
rig = bpy.data.objects["LionRig"]
if not rig.animation_data: rig.animation_data_create()
n = 0
for c in clips:
    key, path = c.split("=", 1)
    with bpy.data.libraries.load(path) as (src, dst):
        dst.actions = list(src.actions)
    for act in dst.actions:
        if act is None: continue
        act.name = key
        tr = rig.animation_data.nla_tracks.new(); tr.name = key
        st = tr.strips.new(key, int(act.frame_range[0]), act)
        if hasattr(st, "action_slot") and act.slots: st.action_slot = act.slots[0]
        n += 1; break
rig.animation_data.action = None
bpy.ops.object.select_all(action="SELECT")
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_animation_mode="NLA_TRACKS", export_anim_single_armature=True)
print("CHARGLB", n, "clips", out)
'''


def clips_glb(blender, out_dir, name, clips, scratch):
    """One GLB with the rig and every clip as its own animation (the 3D view plays them)."""
    s = os.path.join(scratch, 'char_glb.py')
    with open(s, 'w', encoding='utf-8') as f:
        f.write(GLB_SCRIPT)
    glb = os.path.join(cdir(out_dir, 'clips'), name + '_clips.glb')
    args = [rig_paths(out_dir, name)['rig'], glb] + ['%s=%s' % (c['key'], os.path.join(out_dir, c['blend'])) for c in clips if c.get('ok')]
    rc, out = blender_run(blender, s, args, timeout=600)
    if rc != 0 or not os.path.isfile(glb):
        raise RuntimeError('The GLB with the clips was not written: %s' % tail(out))
    return rel(out_dir, glb)


# ---------------------------------------------------------------- reference videos
HEAD = ('Animation reference sheet in motion, made from <Picture 1>. The frame is split into a clean 2 by 2 grid of four equal '
        'panels separated by thin white lines, exactly as in <Picture 1>, and the layout never changes. All four panels show '
        'the same single untextured matte gray clay {a} at the same moment, perfectly synchronized, each from a fixed '
        'orthographic camera: top-left exact side view with the {a} facing right, top-right exact front view, bottom-left '
        'exact top-down view with the head toward the left, bottom-right three-quarter view from slightly above. Same '
        'sculpt and proportions as <Picture 1> in every panel.\n\n')
FOOT = ('\n\nCameras locked, no zoom, no pan, no cut. Plain flat light gray background, no ground texture, no shadows, no '
        'dust, no motion blur, no text, no second animal. Silent, no music.')
ACTION = {
    'walk': 'Action, one continuous take: the {a} walks in place on the spot, never travelling across its panel. Slow relaxed '
            'four-beat walk: left hind, left front, right hind, right front, evenly spaced, constant speed, contact, down, '
            'passing and up poses readable on every leg. Each front paw folds back at the wrist as it lifts and plants softly. '
            'Shoulder blades rise and sink alternately, hips roll, head steady and level, tail sways slowly.\n'
            '[0s-1s] It stands still in the pose of <Picture 1>. [1s-7s] It walks in place. [7s-8s] It stops in the pose of <Picture 1>.',
    'trot': 'Action, one continuous take: the {a} trots in place on the spot, never travelling across its panel. Two-beat trot: '
            'diagonal pairs move together (left front with right hind, right front with left hind), a short moment with all '
            'four paws off the ground between steps, springy, back level, head steady, tail out behind.\n'
            '[0s-1s] It stands still in the pose of <Picture 1>. [1s-7s] It trots in place. [7s-8s] It stops in the pose of <Picture 1>.',
    'gallop': 'Action, one continuous take: the {a} gallops in place on the spot, never travelling across its panel. Rotary '
              'gallop: hind paws land one after the other, then the front paws, the back flexes and stretches with every '
              'stride, a long moment with all four paws off the ground and the legs gathered under the belly.\n'
              '[0s-1s] It stands still in the pose of <Picture 1>. [1s-7s] It gallops in place. [7s-8s] It slows and stops in the pose of <Picture 1>.',
    'pounce_stand': 'Action, one continuous take: the {a} pounces forward from a stand, like a fox jumping onto a mouse.\n'
                    '[0s-2s] It stands still, then crouches low on its hind legs, head forward, eyes on a spot on the ground ahead.\n'
                    '[2s-3s] It springs up and forward in a high arc, front legs stretched forward and down, body diving nose first.\n'
                    '[3s-4s] It lands front paws first on the spot, hind paws come down behind them.\n'
                    '[4s-8s] It rises back to the neutral standing pose of <Picture 1> and stands still. It stays inside its panel with margin.',
    'pounce_run': 'Action, one continuous take: the {a} trots forward a few steps and leaps from the trot onto a spot ahead.\n'
                  '[0s-2s] It trots forward. [2s-3s] It pushes off with both hind legs and flies forward in a long low arc, front legs reaching ahead. '
                  '[3s-4s] It lands front paws first. [4s-8s] It stops and stands still in the pose of <Picture 1>. It stays inside its panel with margin.',
    'sit': 'Action, one continuous take: the {a} sits down and gets up again, on the spot.\n'
           '[0s-1s] It stands still in the pose of <Picture 1>. [1s-3s] It lowers its hindquarters to the ground and sits, front legs '
           'straight, chest up, tail curling beside the hind paws. [3s-6s] It sits still, head turning a little. [6s-8s] It stands up '
           'into the pose of <Picture 1>.',
    'lie': 'Action, one continuous take: the {a} lies down and stands up again, on the spot.\n'
           '[0s-1s] It stands still in the pose of <Picture 1>. [1s-2s] It sits. [2s-4s] It slides its front paws forward and lies down '
           'on its belly, head up, tail along its side. [4s-6s] It lies still. [6s-8s] It gets up into the pose of <Picture 1>.',
}


def video_prompt(key, animal):
    a = (animal or 'animal').strip()[:40] or 'animal'
    return (HEAD + ACTION[key] + FOOT).replace('{a}', a)


def sheet(blender, root, out_dir, name, on_proc=None):
    """sheet4.py: the rig's four-view start picture for the reference clips (free)."""
    d = cdir(out_dir, 'videos')
    png = os.path.join(d, 'sheet4.png')
    rc, out = blender_run(blender, os.path.join(skill_dir(root), 'scripts', 'sheet4.py'), [png], blend=rig_paths(out_dir, name)['rig'],
                          timeout=600, on_proc=on_proc)
    if rc != 0 or not os.path.isfile(png):
        raise RuntimeError('The four-view picture was not made: %s' % tail(out))
    return png


def comfy_up(server):
    import urllib.request
    try:
        with urllib.request.urlopen(server.rstrip('/') + '/system_stats', timeout=4) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def comfy_cancel(server, name):
    """Stop this character's clips in ComfyUI and nothing else: the running one is interrupted, waiting ones are taken
    off the queue (h3_local.py names its output h3_local/<name>_ref_<clip>). Returns how many."""
    import urllib.request
    base, n = server.rstrip('/'), 0
    try:
        with urllib.request.urlopen(base + '/queue', timeout=5) as r:
            q = json.load(r)
    except Exception:  # noqa: BLE001  ComfyUI gone: nothing to stop
        return 0

    def ours(item):
        return any(v.get('class_type') == 'SaveVideo' and str((v.get('inputs') or {}).get('filename_prefix', '')).startswith(
            'h3_local/%s_ref_' % name) for v in (item[2] or {}).values())

    def post(path, body):
        urllib.request.urlopen(urllib.request.Request(base + path, json.dumps(body).encode(), {'Content-Type': 'application/json'}), timeout=5)
    for it in q.get('queue_pending') or []:
        if ours(it):
            post('/queue', {'delete': [it[1]]})
            n += 1
    for it in q.get('queue_running') or []:
        if ours(it):
            post('/interrupt', {'prompt_id': it[1]})
            n += 1
    return n


def video_local(py, root, png, key, animal, out_mp4, server, on_proc=None):
    """h3_local.py: one 8 s clip from ComfyUI on this computer (about 5 minutes on a 12 GB card)."""
    pf = os.path.splitext(out_mp4)[0] + '_prompt.txt'
    with open(pf, 'w', encoding='utf-8') as f:
        f.write(video_prompt(key, animal))
    p = subprocess.Popen([py, '-I', os.path.join(skill_dir(root), 'scripts', 'h3_local.py'), png, pf, out_mp4, '--server', server],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN)
    if on_proc:
        on_proc(p)
    out, _ = p.communicate(timeout=3600)
    if p.returncode != 0 or not os.path.isfile(out_mp4):
        raise RuntimeError('ComfyUI: %s' % (out.strip().splitlines() or ['no answer'])[-1][:300])
    m = re.search(r'H3 done .* (\d+) s', out)
    return int(m.group(1)) if m else None


def unity_exe(project):
    """The editor of the project's version: Unity Hub's install folders."""
    try:
        with open(os.path.join(project, 'ProjectSettings', 'ProjectVersion.txt'), encoding='utf-8') as f:
            ver = re.search(r'm_EditorVersion:\s*(\S+)', f.read()).group(1)
    except (OSError, AttributeError):
        return None
    roots = [os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Unity', 'Hub', 'Editor')]
    try:
        with open(os.path.join(os.environ.get('APPDATA', ''), 'UnityHub', 'secondaryInstallPath.json'), encoding='utf-8') as f:
            sec = json.load(f)
        if isinstance(sec, str) and sec:
            roots.insert(0, sec)
    except (OSError, ValueError):
        pass
    for r in roots:
        p = os.path.join(r, ver, 'Editor', 'Unity.exe')
        if os.path.isfile(p):
            return p
    return None


def unity_open(project):
    """Is an editor holding the project? (Temp/UnityLockfile is locked while it is open.)"""
    lock = os.path.join(project, 'Temp', 'UnityLockfile')
    if not os.path.isfile(lock):
        return False
    try:
        os.rename(lock, lock)                 # fails while the editor holds it
        with open(lock, 'a'):
            pass
        return False
    except OSError:
        return True


def unity_copy(root, out_dir, name, clips, project):
    """The clips' FBX into Assets/<name>, the run-time scripts into Assets/Quadruped. Returns the folder."""
    assets = os.path.join(project, 'Assets')
    if not os.path.isdir(assets):
        raise ValueError('%s has no Assets folder: not a Unity project.' % project)
    dst = os.path.join(assets, name)
    os.makedirs(dst, exist_ok=True)
    n = 0
    for c in clips:
        if c.get('ok') and c.get('fbx'):
            shutil.copy2(os.path.join(out_dir, c['fbx']), os.path.join(dst, os.path.basename(c['fbx'])))
            n += 1
    shutil.copytree(os.path.join(skill_dir(root), 'assets', 'unity'), os.path.join(assets, 'Quadruped'), dirs_exist_ok=True)
    with open(os.path.join(project, 'quadruped_animal.txt'), 'w', encoding='utf-8') as f:
        f.write('Assets/%s\n' % name)            # the scene builder takes this animal's clips, not another's
    return dst, n


def unity_others(project, name):
    """Other animals' clips in the project (shown; quadruped_animal.txt keeps the scene builder on this animal's)."""
    assets = os.path.join(project, 'Assets')
    hits = []
    for dp, _, fs in os.walk(assets):
        if os.path.normcase(os.path.join(assets, name)) == os.path.normcase(dp):
            continue
        hits += [os.path.join(dp, f) for f in fs if f.lower().endswith('.fbx') and re.search(r'walk|trot|gallop|pounce', f, re.I)]
    return hits[:6]


def unity_test(exe, project, out_dir=None, on_proc=None):
    """Batch mode on a project no editor holds: builds the chase scene and runs QuadrupedDemoBuilder's test. Returns
    {ok, text, slide_avg_cm, slide_worst_cm, pounces, turn_deg_s, pictures}. With graphics (no -nographics): the test's
    pictures (chase_shot_*.png) are empty grey without them; they are copied to char/unity."""
    logf = os.path.join(project, 'menaprop_chase.log')
    t0 = time.time() - 1
    p = subprocess.Popen([exe, '-batchmode', '-projectPath', project, '-executeMethod',
                          'QuadrupedDemoBuilder.BuildChaseAndTest', '-logFile', logf],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN)
    if on_proc:
        on_proc(p)
    try:
        p.wait(timeout=1800)
    except subprocess.TimeoutExpired:
        p.kill()
        raise RuntimeError('Unity did not finish the test in 30 minutes.')
    txt = ''
    try:
        with open(os.path.join(project, 'chase_test.txt'), encoding='utf-8') as f:
            txt = f.read()
    except OSError:
        pass
    r = {'ok': p.returncode == 0 and bool(txt), 'text': txt[-4000:]}
    m = None
    for m in re.finditer(r'AS SHIPPED pounces (\d+)', txt):
        r['pounces'] = int(m.group(1))
    sl = re.findall(r'planted paws slide ([\d.]+) cm/frame on average, ([\d.]+) worst .*?fastest turn (\d+) deg/s', txt)
    if sl:
        r['slide_avg_cm'], r['slide_worst_cm'], r['turn_deg_s'] = float(sl[-1][0]), float(sl[-1][1]), int(sl[-1][2])
    if out_dir:
        d = cdir(out_dir, 'unity')
        shots = sorted(f for f in os.listdir(project) if re.fullmatch(r'chase_shot_\d+\.png', f)
                       and os.path.getmtime(os.path.join(project, f)) >= t0)
        r['pictures'] = []
        for f in shots[::3][:8]:
            shutil.copy2(os.path.join(project, f), os.path.join(d, f))
            r['pictures'].append(rel(out_dir, os.path.join(d, f)))
    if not r['ok'] and not txt:
        try:
            with open(logf, encoding='utf-8', errors='replace') as f:
                errs = [l.strip() for l in f if 'error' in l.lower()][-3:]
            r['text'] = ' | '.join(errs)[-600:] or 'Unity ended with code %s.' % p.returncode
        except OSError:
            r['text'] = 'Unity ended with code %s.' % p.returncode
    return r
