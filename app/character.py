# Characters (2026-12-09): a four-legged animal or creature through the app, with the quadruped-walk skill's scripts
# (.claude/skills/quadruped-walk in the package). Nothing here is rewritten from the skill: this module only starts its
# Blender / Python scripts in the object's char/ folder and reads what they print.
#
#   model    the object's model: Tripo Smart Mesh P2 (server.py, paid, a card first) or the user's file
#   check    inspect_mesh.py: normalised mesh.blend, ten pictures, CHECK lines (the pose rules), PROF lines (outlines)
#   rig      the object's Claude writes the joints from PROF + pictures and runs build_rig.py + add_ears.py
#            (rigging/CHARACTER.md says how); the app checks the result. A card shows the bone pictures.
#   clips    walk, trot, lope, gallop, pounce from a stand, pounce out of the trot, sit, lie: the fox's measured params and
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
         ('lope', 'Lope', 'pose_clip.py', 'clip_fox_lope.json'),      # between trot and gallop (2026-12-09, skill be567f9)
         ('gallop', 'Gallop', 'pose_clip.py', 'clip_fox_gallop.json'),
         ('pounce_stand', 'Pounce', 'pose_clip.py', 'clip_fox_pounce_three_cameras.json'),
         ('pounce_run', 'Pounce from the trot', 'pose_clip.py', 'clip_fox_running_takeoff.json'),
         ('sit', 'Sit', 'pose_clip.py', 'clip_fox_sit.json'),
         ('lie', 'Lie down', 'pose_clip.py', 'clip_fox_lie.json')]
CYCLE = {'walk': 30, 'trot': 30}           # frames of one cycle (pops.py reads one cycle)
# the same measure on the skill's own fox (assets/fox/rig.blend, 2026-12-09): the clips' jerk is theirs, not the rig's
FOX_JERK = {'walk': 18.8, 'trot': 13.8, 'lope': 13.1, 'gallop': 19.3, 'pounce_stand': 28.7, 'pounce_run': 58.3, 'sit': 41.5, 'lie': 17.3}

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


def rig_verify(blender, out_dir, name, scratch, helpers_ok=False):
    """The finished rig the chat turn left: {ok, bones, unweighted, empty_bones, pictures, problems, warnings}.
    helpers_ok: a rig made elsewhere (brought in from Prism) may carry helper bones (twist, clavicle...) that move no
    vertex: a warning then, not a problem; the bones the clips need still must move vertices."""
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
    warnings = []
    empty = info.get('empty_bones') or []
    if helpers_ok:
        helpers = [b for b in empty if b not in need]
        empty = [b for b in empty if b in need]
        if helpers:
            warnings.append('Helper bones that move no vertex (fine for a rig made elsewhere): %s.' % ', '.join(helpers[:12]))
    if empty:
        problems.append('Bones that move no vertex: %s.' % ', '.join(empty[:8]))
    pics = []
    for f in sorted(os.listdir(p['dir'])):
        if f.lower().endswith('.jpg') and ('_bones_' in f or '_pose_' in f):
            pics.append(rel(out_dir, os.path.join(p['dir'], f)))
    ears = sum(1 for b in info['bones'] if b.startswith('ear_'))
    return {'ok': not problems, 'bones': len(info['bones']), 'ears': ears, 'unweighted': info.get('unweighted'),
            'empty_bones': info.get('empty_bones') or [], 'pictures': pics[:8], 'problems': problems, 'warnings': warnings,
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
# what the 3D view shows: the body, the rig and the nearest fur LOD only (not the full coat, the other LODs or the guides)
body = bpy.data.objects["Lion"]; fur = [o for o in bpy.data.objects if o.get("lod") == 0]
if not fur: fur = [o for o in bpy.data.objects if o.get("fur") and o.type == "MESH"][:1]
keep = [body, rig] + fur
for o in list(bpy.data.objects):
    if o not in keep and o.type in ("MESH", "CURVE"): bpy.data.objects.remove(o)
def vc_material(o):          # a plain material that takes the vertex colour, so glTF carries it (the preview nodes do not export)
    me = o.data
    if not me.color_attributes: return
    m = bpy.data.materials.new(o.name + "_view"); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]
    ca = nt.nodes.new("ShaderNodeVertexColor"); ca.layer_name = me.color_attributes.active_color.name if me.color_attributes.active_color else me.color_attributes[0].name
    nt.links.new(ca.outputs["Color"], bs.inputs["Base Color"]); bs.inputs["Roughness"].default_value = .9
    me.materials.clear(); me.materials.append(m)
for o in fur: vc_material(o)
if not any(n.type == "TEX_IMAGE" for m in body.data.materials if m and m.use_nodes for n in m.node_tree.nodes): vc_material(body)
for o in keep: o.hide_set(False); o.hide_viewport = False
bpy.ops.object.select_all(action="DESELECT")
for o in keep: o.select_set(True)
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", use_selection=True, export_animation_mode="NLA_TRACKS",
                          export_anim_single_armature=True, export_vertex_color="ACTIVE")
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


# ---------------------------------------------------------------- a finished character from Prism (2026-12-10)
# A character rigged, groomed and animated elsewhere (the P2 blue monkey): its Prism rig product (FBX with body + fur
# skinned to "LionRig", and the .blend the clips were made on) and its anim product (one FBX per clip, a README table
# with the Unity state names). Nothing is made again: the rig is read back, the clips are copied, and one GLB with the
# fur and every clip is made for the 3D view.
def readme_states(readme):
    """{file name: (state, what)} from a Prism anim README table: | file.fbx | State | ... | what |."""
    out = {}
    try:
        with open(readme, encoding='utf-8') as f:
            for line in f:
                cells = [c.strip() for c in line.strip().strip('|').split('|')]
                if len(cells) >= 2 and cells[0].lower().endswith('.fbx'):
                    out[cells[0]] = (cells[1], cells[-1] if len(cells) > 2 else '')
    except OSError:
        pass
    return out


def import_clip_list(anim_dir):
    """The clips of an anim version folder: [{key, label, file, what}] in the README's order (then any other FBX)."""
    states = readme_states(os.path.join(anim_dir, 'README.md'))
    files = sorted(f for f in os.listdir(anim_dir) if f.lower().endswith('.fbx'))
    order = [f for f in states if f in files] + [f for f in files if f not in states]
    out, seen = [], set()
    for f in order:
        label, what = states.get(f, (os.path.splitext(f)[0], ''))
        key = re.sub(r'[^A-Za-z0-9_]+', '_', label).strip('_') or 'clip'
        while key in seen:
            key += '_2'
        seen.add(key)
        out.append({'key': key, 'label': label, 'file': os.path.join(anim_dir, f), 'what': what})
    return out


IMPORT_SCRIPT = r'''
import bpy, sys, os
from mathutils import Vector
a = sys.argv[sys.argv.index("--") + 1:]; rigf, out, pic = a[0], a[1], a[2]; clips = a[3:]
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene; sc.render.fps = 30
def imp(p):
    before = set(bpy.data.objects)
    try: bpy.ops.wm.fbx_import(filepath=p)
    except Exception: bpy.ops.import_scene.fbx(filepath=p)
    return [o for o in bpy.data.objects if o not in before]
objs = imp(rigf)
rig = next(o for o in objs if o.type == "ARMATURE")
meshes = [o for o in objs if o.type == "MESH"]
print("MESHES", len(meshes), flush=True)
for ac in list(bpy.data.actions): bpy.data.actions.remove(ac)
if not rig.animation_data: rig.animation_data_create()
rig.animation_data.action = None
for c in clips:
    key, p = c.split("=", 1)
    old = set(bpy.data.actions)
    new = imp(p)
    act = next((x for x in bpy.data.actions if x not in old), None)
    for o in new: bpy.data.objects.remove(o, do_unlink=True)
    if act is None: print("CLIPFAIL", key, flush=True); continue
    act.name = key; act.use_fake_user = True
    tr = rig.animation_data.nla_tracks.new(); tr.name = key
    st = tr.strips.new(key, int(act.frame_range[0]), act)
    if hasattr(st, "action_slot") and act.slots: st.action_slot = act.slots[0]
    print("CLIP", key, int(round(act.frame_range[1] - act.frame_range[0])) + 1, flush=True)
rig.animation_data.action = None
# fur cards with a "RootUV" (each card's root on the skin): coloured by the skin texture there, as the game shader does;
# their own preview material is plain white in glTF
body = next((o for o in meshes if o.name == "Lion"), meshes[0])
skin = next((n.image for m in body.data.materials if m and m.use_nodes for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
for o in meshes:
    if o is body or not skin or "RootUV" not in o.data.uv_layers: continue
    m = bpy.data.materials.new(o.name + "_view"); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]
    uv = nt.nodes.new("ShaderNodeUVMap"); uv.uv_map = "RootUV"
    tx = nt.nodes.new("ShaderNodeTexImage"); tx.image = skin
    nt.links.new(uv.outputs["UV"], tx.inputs["Vector"]); nt.links.new(tx.outputs["Color"], bs.inputs["Base Color"])
    bs.inputs["Roughness"].default_value = .85
    o.data.materials.clear(); o.data.materials.append(m)
    print("FURVIEW", o.name, flush=True)
for tr in rig.animation_data.nla_tracks: tr.mute = True      # the picture: the rest pose
pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
lo = Vector([min(p[i] for p in pts) for i in range(3)]); hi = Vector([max(p[i] for p in pts) for i in range(3)])
ctr, size = (lo + hi) / 2, max(hi - lo)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = "ORTHO"; cam.data.ortho_scale = size * 1.25
d = Vector((1, -.8, .45)).normalized(); cam.location = ctr + d * size * 4
cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler(); cam.data.clip_end = size * 20
sc.world = bpy.data.worlds.new("bg"); sc.world.color = (.8, .8, .8)
sc.render.engine = "BLENDER_WORKBENCH"; sc.display.shading.light = "STUDIO"; sc.display.shading.color_type = "TEXTURE"
sc.render.resolution_x = sc.render.resolution_y = 900; sc.render.image_settings.file_format = "JPEG"
sc.render.filepath = pic; bpy.ops.render.render(write_still=True)
for tr in rig.animation_data.nla_tracks: tr.mute = False
bpy.data.objects.remove(cam)
bpy.ops.object.select_all(action="DESELECT")
for o in [rig] + meshes: o.select_set(True)
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", use_selection=True, export_animation_mode="NLA_TRACKS",
                          export_anim_single_armature=True)
print("IMPORTGLB", out, flush=True)
'''


def import_glb(blender, out_dir, name, rig_fbx, clips, scratch):
    """The 3D view's GLB (rig, body, fur, every clip) and a 3/4 picture: {glb, picture, frames: {key: n}, failed, meshes}."""
    s = os.path.join(scratch, 'char_import.py')
    with open(s, 'w', encoding='utf-8') as f:
        f.write(IMPORT_SCRIPT)
    glb = os.path.join(cdir(out_dir, 'clips'), name + '_clips.glb')
    pic = os.path.join(cdir(out_dir, 'model'), name + '_q.jpg')
    rc, out = blender_run(blender, s, [rig_fbx, glb, pic] + ['%s=%s' % (c['key'], c['path']) for c in clips], timeout=1200)
    if rc != 0 or not os.path.isfile(glb):
        raise RuntimeError('The GLB with the clips was not written: %s' % tail(out))
    frames = {m.group(1): int(m.group(2)) for m in re.finditer(r'^CLIP (\S+) (\d+)\s*$', out, re.M)}
    failed = re.findall(r'^CLIPFAIL (\S+)', out, re.M)
    m = re.search(r'^MESHES (\d+)', out, re.M)
    return {'glb': rel(out_dir, glb), 'picture': rel(out_dir, pic) if os.path.isfile(pic) else None, 'frames': frames,
            'failed': failed, 'meshes': int(m.group(1)) if m else 0}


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
    'lope': 'Action, one continuous take: the {a} lopes in place on the spot, never travelling across its panel. Easy '
            'canter, three beats: one hind paw, then the other hind paw together with the diagonal front paw, then the last '
            'front paw, a short moment with all four paws off the ground, the back rocking gently, head steady, tail out behind.\n'
            '[0s-1s] It stands still in the pose of <Picture 1>. [1s-7s] It lopes in place. [7s-8s] It stops in the pose of <Picture 1>.',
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
        hits += [os.path.join(dp, f) for f in fs if f.lower().endswith('.fbx') and re.search(r'walk|trot|lope|gallop|pounce', f, re.I)]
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
    rp = os.path.join(project, 'chase_test.txt')
    try:
        if os.path.getmtime(rp) >= t0:            # an old report from an earlier run is not this run's result
            with open(rp, encoding='utf-8') as f:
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


# ---------------------------------------------------------------- fur (2026-12-09): hair cards on the rig
# fur-card-groom skill, scripts/quadruped: fur_sheet.py (the four views), shrink.py (the furless body measured from a
# furless picture), groom.py (the cards; the object's Claude writes its params), lods.py (phone LODs). The cards are
# skinned to the rig, so the clips and Unity take them along.
def fur_scripts(root):
    return os.path.join(root, '.claude', 'skills', 'fur-card-groom', 'scripts', 'quadruped')


def fur_paths(out_dir):
    d = cdir(out_dir, 'fur')
    return {'dir': d, 'sheet': os.path.join(d, 'sheet'), 'furry': os.path.join(d, 'sheet', 'furry_sheet.png'),
            'bare': os.path.join(d, 'bare_sheet.png'), 'guide': os.path.join(d, 'guide_sheet.png'),
            'views': os.path.join(d, 'bare_views'), 'shrink': os.path.join(d, 'shrink'), 'params': os.path.join(d, 'params.json'),
            'groom': os.path.join(d, 'groom'), 'lods': os.path.join(d, 'lods')}


VIEWS_TEXT = ('a clean 2 by 2 grid of four equal square panels separated by thin white lines: top-left the front view (the animal '
              'looks at the camera), top-right the left side view (nose to the left), bottom-left the back view, bottom-right the '
              'right side view (nose to the right)')


def fur_prompt_bare(animal):
    a = (animal or 'animal').strip()[:40] or 'animal'
    return ('Use the attached image as the exact base. It shows ONE %s as an untextured grey clay sculpt in %s. Keep exactly the same '
            'layout, the same four views, the same scale, the same camera angles, the same ground line, the same lighting, background '
            'and white lines. Remove all the fur completely and reveal only the body underneath: a clean, smooth, furless %s body '
            'sculpt with natural, correct anatomy for this animal. The body is slimmer than the furry silhouette, because the fur volume '
            'is gone: thinner neck, chest, body, legs and tail, clear cheeks and jaw, soft readable muscle and bone forms at the '
            'shoulders, elbows, ribcage, hips and knees. Eyes, nose, ears and paws stay exactly the same and in the same place; joints '
            'and paws stay in the same position. Surface is smooth matte medium-gray clay, no fur, no hair, no stubble, no fur texture, '
            'no wrinkled skin. Identical body in all four views. No text, no labels, nothing cropped.') % (a, VIEWS_TEXT, a)


def fur_prompt_guide(animal):
    a = (animal or 'animal').strip()[:40] or 'animal'
    return ('Image 1 is the furless %s body, image 2 is the same %s with fur. Keep image 1 exactly the same: same body, pose, the same '
            'four views in %s, same layout, scale, lighting and background. On top of the gray body, draw XGen-style fur grooming '
            'guides that describe the fur of image 2: sparse, evenly spaced, thin, clean, single guide curves, each rooted on the skin '
            'and rising slightly off the surface, then bending along the fur direction. Match the fur flow and length of image 2: from '
            'the nose back over the head, outward and down on the cheeks, down and back on the neck and chest, backward along the back, '
            'down and backward on the sides and belly, down the legs toward the paws, and along the tail toward its tip. Longer guides '
            'where image 2 has long fur (usually the neck ruff, chest, back and tail); short guides on the face, lower legs and paws. '
            'No guides on the nose, eyes and paw pads. Guides never cross each other, neighbouring guides flow smoothly in similar '
            'directions, left and right sides are symmetrical. Colour the guides by region in flat bright colours: head and cheeks '
            'orange, neck and chest yellow, back and sides cyan, belly green, legs magenta, tail red. The same region has the same colour '
            'in every view. The gray body stays clearly visible between the guides. Not dense fur, no fur clumps, no arrows, no text, '
            'no labels, nothing cropped.') % (a, a, VIEWS_TEXT)


def _fur_run(blender, root, script, args, blend=None, timeout=1800, on_proc=None, tag=''):
    rc, out = blender_run(blender, os.path.join(fur_scripts(root), script), args, blend=blend, timeout=timeout, on_proc=on_proc)
    line = next((l for l in reversed(out.splitlines()) if l.startswith(tag + ' DONE') or l.startswith('FURSHEET')), None)
    if rc != 0 or not line:
        raise RuntimeError('%s failed in Blender: %s' % (script, tail(out)))
    return line, out


def fur_sheet(blender, root, out_dir, name, on_proc=None):
    """The four views of the rigged model (front, left, back, right) for the furless and guide pictures."""
    p = fur_paths(out_dir)
    _fur_run(blender, root, 'fur_sheet.py', [rig_paths(out_dir, name)['rig'], p['sheet']], on_proc=on_proc, tag='FURSHEET')
    return p['furry']


def fur_split(sheet_png, views_dir):
    """A 2 by 2 sheet -> front / left / back / right PNG files (Tripo's multiview takes them)."""
    from PIL import Image
    os.makedirs(views_dir, exist_ok=True)
    im = Image.open(sheet_png).convert('RGB'); w, h = im.size; hw, hh = w // 2, h // 2
    for n, (c, r) in {'front': (0, 0), 'left': (1, 0), 'back': (0, 1), 'right': (1, 1)}.items():
        box = (c * hw + 4, r * hh + 4, (c + 1) * hw - 4, (r + 1) * hh - 4)       # leave the white lines out
        im.crop(box).save(os.path.join(views_dir, n + '.png'))
    return views_dir


def fur_shrink(blender, root, out_dir, name, on_proc=None):
    """Measured shrink of the rigged mesh to the furless picture (shrink.py --save); the old mesh stays as *_furry.blend."""
    p = fur_paths(out_dir)
    line, _ = _fur_run(blender, root, 'shrink.py', [rig_paths(out_dir, name)['rig'], p['sheet'], p['bare'], p['shrink'], '--save'],
                       on_proc=on_proc, tag='SHRINK')
    r = json.loads(line.split(' ', 2)[2])
    r['picture'] = rel(out_dir, os.path.join(p['shrink'], 'shrink_check.png'))
    return r


def fur_brief(root, out_dir, name, blender, animal):
    p = fur_paths(out_dir)
    j = lambda x: x.replace('\\', '/')
    pc = os.path.join(p['dir'], 'paint', 'body_colour.png')
    note = (' The body HAS its own colours (Tripo, unlit; picture %s): the cards take them, so leave "color" out and use "color_over" '
            'only for a region that must differ.' % j(pc)) if os.path.isfile(pc) else ''
    return ('(From the app: this is the FUR step of a character, a %s. Read %s and follow it. Values for this object: groom script %s; '
            'Blender %s; the rig %s; the furry four-view picture %s; the furless one %s; the guide picture %s; write the params to %s '
            'and the groom output to %s.%s Look at every check picture before you answer and end with one short paragraph in plain '
            'words.)' % (animal or 'animal', j(os.path.join(root, 'rigging', 'FUR.md')), j(os.path.join(fur_scripts(root), 'groom.py')),
                         j(blender), j(rig_paths(out_dir, name)['rig']), j(p['furry']), j(p['bare']), j(p['guide']), j(p['params']), j(p['groom']), note))


FUR_INFO = r'''
import bpy, json
f = bpy.data.objects.get("Fur"); lods = sorted(o.name for o in bpy.data.objects if o.get("lod") is not None)
print("FURINFO " + json.dumps({"fur": bool(f), "cards": (len(f.data.vertices) // 7) if f else 0,
      "skinned": bool(f and any(m.type == "ARMATURE" for m in f.modifiers)), "lods": lods}))
'''


def fur_state(blender, out_dir, name, scratch):
    """What the rig file holds: {fur, cards, skinned, lods}."""
    s = os.path.join(scratch, 'fur_info.py')
    with open(s, 'w', encoding='utf-8') as f:
        f.write(FUR_INFO)
    rc, out = blender_run(blender, s, [], blend=rig_paths(out_dir, name)['rig'], timeout=300)
    line = next((l for l in out.splitlines() if l.startswith('FURINFO ')), None)
    return json.loads(line[8:]) if line else {'fur': False, 'cards': 0, 'skinned': False, 'lods': []}


def fur_last_groom(out_dir):
    """The newest groom version's report and sheet picture."""
    d = fur_paths(out_dir)['groom']
    vers = sorted((f[:-5] for f in os.listdir(d) if re.fullmatch(r'v\d+\.json', f)), key=lambda x: int(x[1:])) if os.path.isdir(d) else []
    if not vers:
        return None
    v = vers[-1]
    try:
        with open(os.path.join(d, v + '.json'), encoding='utf-8') as f:
            r = json.load(f)
    except (OSError, ValueError):
        return None
    pic = os.path.join(d, 'renders', v + '_sheet.png')
    return {'version': v, 'cards': r.get('cards'), 'tris': r.get('tris'), 'regions': r.get('regions'),
            'picture': rel(out_dir, pic) if os.path.isfile(pic) else None, 'versions': len(vers)}


def fur_lods(blender, root, out_dir, name, on_proc=None):
    """Phone LODs (lods.py) on the groomed rig, written into it. Returns the report + picture."""
    p = fur_paths(out_dir); rig = rig_paths(out_dir, name)['rig']
    line, _ = _fur_run(blender, root, 'lods.py', [rig, p['lods'], 'lod', '--save', rig], timeout=3600, on_proc=on_proc, tag='LOD')
    r = json.loads(line.split(' ', 2)[2])
    pic = os.path.join(p['lods'], 'renders', 'lod_lods.png')
    r['picture'] = rel(out_dir, pic) if os.path.isfile(pic) else None
    return r


def fur_body_export(blender, root, out_dir, name):
    """The rig's body alone, rest pose, as a GLB for Tripo's texture (body_color.py export)."""
    d = cdir(out_dir, 'fur', 'paint'); glb = os.path.join(d, name + '_body.glb')
    _fur_run(blender, root, 'body_color.py', ['export', rig_paths(out_dir, name)['rig'], glb], tag='BODYCOLOR')
    return glb


def fur_body_colour(blender, root, out_dir, name, textured):
    """The textured copy's colours onto the rig's body ("albedo"), saved into the rig."""
    d = cdir(out_dir, 'fur', 'paint')
    line, _ = _fur_run(blender, root, 'body_color.py', ['apply', rig_paths(out_dir, name)['rig'], textured, d, '--save'], tag='BODYCOLOR')
    r = json.loads(line.split(' ', 2)[2])
    r['picture'] = rel(out_dir, os.path.join(d, 'body_colour.png'))
    return r
