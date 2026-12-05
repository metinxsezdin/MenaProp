# Everything after the Tripo steps, in one command (2026-12-05).
#   python -I run_prop.py --name lantern1 --high-url "<textured HD v3.5 model_url>"     (low made from the HD)
#   python -I run_prop.py --name test --high-file high.glb                            (local file, no download)
#   python -I run_prop.py --name x --high-url ... --low-url ...   (old: a separate low, aligned onto the high)
# Steps: download -> Blender: low from the high (decimate, UV, colour bake) or align a given low (tripo/prepare_pair.py)
#   -> model picture of the low (shots sheet) -> Substance Painter: setup, bake_high, material, export_unity (hidden,
#   always closed) -> Blender PBR render -> maps sheet -> summary.json.
# Exit code 0 = every step and every Painter read-back check passed. Signed URLs are never printed or written.
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse

# the package folder; inside MenaProp.exe __file__ is in the bundle, so the app passes PROP_ROOT
HERE = os.environ.get('PROP_ROOT') or os.path.dirname(os.path.abspath(__file__))
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)     # the exe has no console: child tools must not open one
CFG = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'PropPipeline', 'config.json')
# model file hosts: Tripo, and Tencent Cloud Object Storage (Hunyuan 3D results)
TRIPO_HOSTS = ('.tripo3d.com', '.tripo3d.ai', '.myqcloud.com', '.tencentcos.cn', '.tencentcos.com', '.tencentcloud.com')
MAX_BYTES = 800_000_000


def say(msg):
    print(time.strftime('%H:%M:%S ') + msg, flush=True)


def config():
    if not os.path.isfile(CFG) or not json.load(open(CFG, encoding='utf-8')).get('blender'):
        subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(HERE, 'install.ps1')],
                       check=False, creationflags=NOWIN)
    with open(CFG, encoding='utf-8') as f:
        return json.load(f)


def download(url, out_dir, stem):
    u = urllib.parse.urlparse(url)
    if u.scheme != 'https' or not (u.hostname or '').endswith(TRIPO_HOSTS):
        raise SystemExit('refused: model host is not a known Tripo / Tencent host (%s)' % u.hostname)
    ext = os.path.splitext(u.path)[1].lower()
    if ext not in ('.glb', '.fbx'):
        raise SystemExit('refused: model URL is not a .glb or .fbx file (%s)' % ext)
    dst = os.path.join(out_dir, stem + ext)
    # curl, not urllib: Tripo's file host answers 403 to Python's urllib (seen 2026-12-05); curl works, as it did in
    # prepare_model.sh. The URL goes only to curl, never to the log.
    curl = shutil.which('curl') or shutil.which('curl.exe')
    if not curl:
        raise SystemExit('curl not found')
    p = subprocess.run([curl, '-s', '-S', '--fail', '-L', '--proto', '=https', '--proto-redir', '=https',
                        '--max-filesize', str(MAX_BYTES), '--retry', '2', '-o', dst, '-w', '%{http_code}', url],
                       capture_output=True, text=True, creationflags=NOWIN)
    if p.returncode != 0:
        code = p.stdout.strip()
        raise SystemExit('download of %s failed (HTTP %s, curl exit %d)%s' % (
            stem, code or '?', p.returncode, ': link expired, run the job again (Devam et)' if code in ('403', '410') else ''))
    n = os.path.getsize(dst)
    say('downloaded %s (%.1f MB)' % (os.path.basename(dst), n / 1e6))
    return dst


def blender(cfg, script, *args, grep=('PAIR', 'STATS', 'DONE', 'rror')):
    cmd = [cfg['blender'], '--background', '--factory-startup', '--python', os.path.join(HERE, 'tripo', script), '--'] + list(args)
    p = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN)
    for line in p.stdout.splitlines() + p.stderr.splitlines():
        if any(g in line for g in grep):
            say('  ' + line.strip())
    if p.returncode != 0:
        raise SystemExit('Blender %s failed (exit %d)' % (script, p.returncode))
    return p.stdout


def magick(*args):
    p = subprocess.run(['magick'] + list(args), capture_output=True, text=True, creationflags=NOWIN)
    if p.returncode != 0:
        raise SystemExit('ImageMagick failed: %s' % p.stderr.strip()[:300])
    return p.stdout.strip()


SBSAR = os.path.join(HERE, 'designer', 'prop_material.sbsar')
# graph inputs of prop_material.sbsar (Designer named them by creation order; see designer/build_prop_material.py)
SBSAR_INPUTS = {'basecolor': 'input', 'ao': 'input_1', 'curvature': 'input_2'}
# exposed material parameters (designer/build_prop_material.py) with their defaults and meaning.
# Scalars that are float4 in the graph are given as one number; colours as [r, g, b] (sRGB 0..1).
MATERIAL_PARAMS = {
    'nonmetal_low':   (0.70, 'base colour brightness where a part starts to count as non-metal (pearl, enamel)'),
    'nonmetal_high':  (0.82, 'brightness above which a part is fully non-metal'),
    'cavity_reach':   (0.95, 'how far oxide reaches out of the recesses (AO level, 0.6 = only deep, 1 = wide)'),
    'edge_low':       (0.55, 'curvature where polished edges start (lower = more edges)'),
    'silver_bright':  (0.95, 'brightness of the metal parts'),
    'silver_amount':  (1.0, '0 keeps the Tripo colour on metal, 1 = full silver'),
    'oxide_color':    ([0.11, 0.095, 0.08], 'oxide colour in recesses (dark warm grey, never pure black)'),
    'oxide_amount':   (0.85, 'oxide strength 0..1'),
    'polish_color':   ([0.96, 0.96, 0.94], 'colour of polished raised edges'),
    'polish_amount':  (0.5, 'polish strength 0..1'),
    'rough_metal':    (0.30, 'roughness of metal'),
    'rough_nonmetal': (0.22, 'roughness of non-metal parts'),
    'rough_oxide':    (0.68, 'roughness of oxide'),
    'rough_polish':   (0.14, 'roughness of polished edges'),
    'metal_oxide':    (0.6, 'metallic value of oxide'),
}
FLOAT1 = {'silver_amount', 'oxide_amount', 'polish_amount'}


def material_values(params):
    """sbsrender --set-value strings for the given overrides (unknown keys and bad values are refused)."""
    out = []
    for k, v in (params or {}).items():
        if k not in MATERIAL_PARAMS:
            raise SystemExit('unknown material parameter: %s' % k)
        default = MATERIAL_PARAMS[k][0]
        if isinstance(default, list):
            if not (isinstance(v, (list, tuple)) and len(v) == 3):
                raise SystemExit('%s must be [r, g, b]' % k)
            vals = [min(max(float(x), 0.0), 1.0) for x in v] + [1.0]
        else:
            x = min(max(float(v), 0.0), 1.0)
            vals = [x] if k in FLOAT1 else [x] * 4
        out.append('%s@%s' % (k, ','.join('%.4f' % x for x in vals)))
    return out


def find_sbsrender(cfg):
    for p in (os.environ.get('PROP_SBSRENDER'), cfg.get('sbsrender'),
              os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Adobe', 'Adobe Substance 3D Designer', 'sbsrender.exe')):
        if p and os.path.isfile(p):
            return p
    return None


def designer_material(sbsrender, sub, name, basecolor, size_log2, params=None):
    """Render the mask material with sbsrender (no Designer window) and pack the Unity URP maps."""
    inputs = {'basecolor': basecolor, 'ao': os.path.join(sub, name + '_AO.png'),
              'curvature': os.path.join(sub, name + '_Curvature.png')}
    for k, p in inputs.items():
        if not os.path.isfile(p):
            raise SystemExit('material input missing: %s (%s)' % (k, p))
    mat = os.path.join(sub, 'material'); os.makedirs(mat, exist_ok=True)
    work = size_log2 + 1                      # render one step larger, downscale for the Unity files
    cmd = [sbsrender, 'render', '--input', SBSAR, '--input-graph', 'pkg://PropMaterial',
           '--set-value', '$outputsize@%d,%d' % (work, work), '--output-path', mat,
           '--output-name', name + '_{outputNodeName}', '--output-format', 'png']
    for k, p in inputs.items():
        cmd += ['--set-entry', '%s@%s' % (SBSAR_INPUTS[k], p)]
    for v in material_values(params):
        cmd += ['--set-value', v]
    say('Substance Designer material (sbsrender): basecolor, roughness, metallic from masks%s'
        % (' (changed: %s)' % ', '.join(sorted(params)) if params else ''))
    p = subprocess.run(cmd, capture_output=True, text=True, creationflags=NOWIN)
    outs = {k: os.path.join(mat, '%s_%s.png' % (name, k)) for k in ('basecolor', 'roughness', 'metallic')}
    if p.returncode != 0 or not all(os.path.isfile(v) for v in outs.values()):
        raise SystemExit('sbsrender failed (exit %d): %s' % (p.returncode, (p.stderr or p.stdout).strip()[-300:]))
    size = '%dx%d!' % (2 ** size_log2, 2 ** size_log2)
    magick(outs['basecolor'], '-resize', size, '-alpha', 'opaque', '-define', 'png:color-type=6',
           os.path.join(sub, name + '_AlbedoTransparency.png'))
    magick(outs['metallic'], '-colorspace', 'sRGB', '-type', 'TrueColor', '(', outs['roughness'], '-negate', ')',
           '-alpha', 'off', '-compose', 'CopyOpacity', '-composite', '-resize', size, '-define', 'png:color-type=6',
           os.path.join(sub, name + '_MetallicSmoothness.png'))
    magick(os.path.join(sub, name + '_NormalGL.png'), '-resize', size, os.path.join(sub, name + '_Normal.png'))
    say('Unity maps packed: AlbedoTransparency, MetallicSmoothness (smoothness in alpha), Normal (OpenGL)')


def ray_distance(pair, lo=0.01, hi=0.10):
    """Painter's frontal/rear distance from how far apart the aligned models still are (p95, both directions)."""
    a = pair['after']
    p95 = max(a['low_to_high']['p95_pct'], a['high_to_low']['p95_pct']) / 100.0
    return round(min(max(p95 * 1.3, lo), hi), 4)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--name', required=True)
    g = ap.add_argument_group('models')
    g.add_argument('--high-url'); g.add_argument('--low-url')
    g.add_argument('--high-file'); g.add_argument('--low-file')
    ap.add_argument('--out', help='run folder (default <runs>/<name>_tripo)')
    ap.add_argument('--size-log2', type=int, default=10, help='Unity texture size: 10 = 1024, 11 = 2048')
    ap.add_argument('--face-limit', type=int, default=5000, help='face budget of the low (rule: 5000)')
    ap.add_argument('--distance', type=float, help='bake ray distance (relative); default: from the alignment')
    ap.add_argument('--material', default='designer', choices=('designer', 'material_oxidized_silver', 'surface'),
                    help='designer = mask material from designer/prop_material.sbsar (falls back to Painter if missing)')
    ap.add_argument('--timeout-min', type=float, default=20)
    ap.add_argument('--no-align', action='store_true')
    ap.add_argument('--visible', action='store_true', help='show Painter while it works (debugging)')
    ap.add_argument('--material-params', default='', help='JSON object of material parameter overrides (MATERIAL_PARAMS)')
    ap.add_argument('--material-only', action='store_true',
                    help='only the Designer material again (reuses the last run: low, bakes, mesh maps); seconds')
    a = ap.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_]{1,60}', a.name):
        raise SystemExit('name must be letters, digits or _')
    if not (a.high_url or a.high_file or a.material_only):
        raise SystemExit('give the high model (url or file)')
    from_high = not (a.low_url or a.low_file)       # default: the low is made from the high in Blender
    params = json.loads(a.material_params) if a.material_params else {}
    material_values(params)                         # refuse unknown parameters before any work

    cfg = config()
    out = os.path.abspath(a.out or os.path.join(cfg['runs'], a.name + '_tripo'))
    os.makedirs(out, exist_ok=True)
    summary = {'name': a.name, 'out_dir': out, 'ok': False, 'steps': {}}
    if a.material_only:                             # keep the earlier steps' record
        try:
            summary['steps'] = json.load(open(os.path.join(out, 'summary.json'), encoding='utf-8')).get('steps', {})
        except (OSError, ValueError):
            pass

    def done(step, **kw):
        summary['steps'][step] = kw or True
        with open(os.path.join(out, 'summary.json'), 'w', encoding='utf-8') as f:
            json.dump(summary, f, indent=1)

    try:
        if a.material_only:
            # only the material again (new values): reuse the low, the bakes and the mesh maps of the last run
            pair = json.load(open(os.path.join(out, 'pair.json'), encoding='utf-8'))
            sub = os.path.join(out, 'substance')
            sbsrender = find_sbsrender(cfg)
            if not (sbsrender and os.path.isfile(SBSAR)):
                raise SystemExit('material-only needs Substance Designer (sbsrender) and designer/prop_material.sbsar')
            designer_material(sbsrender, sub, a.name, pair['basecolor'], a.size_log2, params)
            done('material', kind='designer', params=params)
        else:
            # 1 models
            src = os.path.join(out, 'source'); os.makedirs(src, exist_ok=True)
            high = download(a.high_url, src, a.name + '_high_src') if a.high_url else os.path.abspath(a.high_file)
            if from_high:
                low = 'FROM_HIGH'
            else:
                low = download(a.low_url, src, a.name + '_low_src') if a.low_url else os.path.abspath(a.low_file)
            done('models', high=os.path.basename(high), low=os.path.basename(low))

            # 2 low from the high (decimate + UV + colour bake) or align a separate low + fbx + base colour
            if from_high:
                say('making the low from the high: decimate to %d tris, UV, base colour bake (Blender)' % a.face_limit)
                blender(cfg, 'prepare_pair.py', high, 'FROM_HIGH', out, a.name, '--faces', str(a.face_limit),
                        '--tex', str(2 ** max(a.size_log2 + 1, 11)))
            else:
                say('aligning the low onto the high (Blender)')
                blender(cfg, 'prepare_pair.py', high, low, out, a.name, *(['--no-align'] if a.no_align else []))
            pair = json.load(open(os.path.join(out, 'pair.json'), encoding='utf-8'))
            if not pair.get('basecolor'):
                raise SystemExit('the low model has no base colour texture (was it textured in Tripo?)')
            if not pair.get('low_has_uv'):
                raise SystemExit('the low model has no UVs')
            warn = []
            if pair.get('low_from_high') and not pair.get('high_textured'):
                warn.append('the high model has no texture: the base colour is flat grey (was the HD made with texture?)')
            if pair['low_faces'] > a.face_limit * 1.1:
                warn.append('low has %d faces, budget %d' % (pair['low_faces'], a.face_limit))
            after = pair['after']
            if max(after['low_to_high']['p95_pct'], after['high_to_low']['p95_pct']) > 5.0:
                warn.append('models still differ a lot after alignment (p95 > 5%% of the size): the bake will have misses')
            dist = a.distance or ray_distance(pair)
            done('align', faces=pair['low_faces'], tris=pair['low_tris'], high_tris=pair['high_tris'],
                 after=after, icp=pair.get('icp'), fit=pair.get('fit'), fits_tried=pair.get('fits_tried'),
                 low_from_high=pair.get('low_from_high'),
                 distance=dist, warnings=warn)
            for w in warn:
                say('WARNING ' + w)

            # 3 model picture
            shots = os.path.join(out, 'shots'); os.makedirs(shots, exist_ok=True)
            blender(cfg, 'shots_lowpoly.py', pair['low_fbx'], os.path.join(shots, a.name))
            p = os.path.join(shots, a.name)
            magick(p + '_front.png', p + '_side.png', p + '_top.png', '+append', p + '_r1.png')
            magick(p + '_front_wire.png', p + '_side_wire.png', p + '_top_wire.png', '+append', p + '_r2.png')
            sheet = p + '_sheet.jpg'
            magick(p + '_r1.png', p + '_r2.png', '-append', '-resize', '1800x', '-quality', '88', sheet)
            for t in ('_r1.png', '_r2.png'):
                os.remove(p + t)
            done('sheet', file=sheet)

            # 4 Substance Painter (bake; with the Designer material Painter only bakes and exports the mesh maps)
            sbsrender = find_sbsrender(cfg) if a.material == 'designer' else None
            material = a.material
            if material == 'designer' and not (sbsrender and os.path.isfile(SBSAR)):
                material = 'material_oxidized_silver'
                say('WARNING Substance Designer (sbsrender) or designer/prop_material.sbsar not found: Painter material used')
            stages = (['setup', 'bake_high', 'export_meshmaps'] if material == 'designer'
                      else ['setup', 'bake_high', material, 'export_unity'])
            sub = os.path.join(out, 'substance'); os.makedirs(sub, exist_ok=True)
            job = {'mesh': pair['low_fbx'].replace('\\', '/'), 'high_mesh': pair['high_fbx'].replace('\\', '/'),
                   'basecolor': pair['basecolor'].replace('\\', '/'), 'out_dir': sub.replace('\\', '/'), 'name': a.name,
                   'stages': stages, 'shots': [],
                   'size_log2': a.size_log2, 'work_size_log2': 11, 'bake_frontal': dist, 'bake_rear': dist, 'quit': True}
            job_path = os.path.join(sub, 'job.json')
            with open(job_path, 'w', encoding='utf-8') as f:
                json.dump(job, f, indent=1)
            say('Substance Painter: %s (hidden)' % ', '.join(stages))
            cmd = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(HERE, 'substance', 'run_job.ps1'),
                   '-Job', job_path, '-TimeoutMin', str(a.timeout_min)] + (['-Visible'] if a.visible else [])
            rc = subprocess.run(cmd, creationflags=NOWIN).returncode
            res = {}
            try:
                res = json.load(open(os.path.join(sub, 'done.json'), encoding='utf-8'))
            except (OSError, ValueError):
                pass
            done('painter', exit=rc, checks_passed=res.get('checks_passed'), checks_failed=res.get('checks_failed'),
                 error=(res.get('error') or '')[-400:])
            if rc != 0:
                raise SystemExit('Painter job failed (exit %d), see substance/done.json and job_log.txt' % rc)

            # 4b Designer material from masks (designer/prop_material.sbsar) + Unity packing
            if material == 'designer':
                designer_material(sbsrender, sub, a.name, pair['basecolor'], a.size_log2, params)
            done('material', kind=material, params=params if material == 'designer' else None)

        # 5 render + maps sheet
        maps = {k: os.path.join(sub, '%s_%s.png' % (a.name, k)) for k in ('AlbedoTransparency', 'MetallicSmoothness', 'Normal')}
        missing = [k for k, v in maps.items() if not os.path.isfile(v)]
        if missing:
            raise SystemExit('Unity maps missing: %s' % missing)
        prev = os.path.join(out, a.name + '_preview')
        blender(cfg, 'preview_pbr.py', pair['low_fbx'], prev, maps['AlbedoTransparency'], maps['MetallicSmoothness'], maps['Normal'])
        maps_sheet = os.path.join(out, a.name + '_maps.jpg')
        magick(maps['AlbedoTransparency'], maps['MetallicSmoothness'], '-alpha', 'off', maps['Normal'], '+append',
               '-resize', '2400x', '-quality', '88', maps_sheet)
        # how much detail the baked normal carries: spread of the red/green channels (flat normal = 0)
        spread = magick(maps['Normal'], '-format', '%[fx:standard_deviation.r*100] %[fx:standard_deviation.g*100]', 'info:')
        # textured GLB for the app's 3D view: glTF metal/rough map = G roughness (1 - smoothness), B metallic
        glb = os.path.join(out, a.name + '_preview.glb')
        mr = os.path.join(sub, a.name + '_gltf_metalrough.png')
        magick('-size', '%dx%d' % (2 ** a.size_log2, 2 ** a.size_log2), 'xc:black',                    # R unused
               '(', maps['MetallicSmoothness'], '-alpha', 'extract', '-negate', ')',                      # G roughness
               '(', maps['MetallicSmoothness'], '-alpha', 'off', '-channel', 'R', '-separate', '+channel', ')',  # B metallic
               '-combine', '-define', 'png:color-type=2', mr)
        try:
            blender(cfg, 'make_preview_glb.py', pair['low_fbx'], glb, maps['AlbedoTransparency'], mr, maps['Normal'],
                    grep=('GLB', 'rror'))
        except SystemExit as e:
            say('WARNING preview GLB not made: %s' % e)
            glb = None
        done('results', preview_front=prev + '_front.png', preview_persp=prev + '_persp.png', maps_sheet=maps_sheet,
             maps=maps, normal_spread_pct=spread, glb=glb if glb and os.path.isfile(glb) else None)
        summary['ok'] = True
        done('finished')
        say('DONE %s -> %s' % (a.name, out))
    except SystemExit as e:
        summary['error'] = str(e)
        done('failed')
        say('FAILED: %s' % e)
        sys.exit(1)


if __name__ == '__main__':
    main()
