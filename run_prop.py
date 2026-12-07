# Everything after the Tripo steps, in one command (2026-12-05).
#   python -I run_prop.py --name lantern1 --high-url "<textured HD v3.5 model_url>"     (low made from the HD)
#   python -I run_prop.py --name test --high-file high.glb                            (local file, no download)
#   python -I run_prop.py --name x --high-url ... --low-url ...   (old: a separate low, aligned onto the high)
# Manual fix loop (the user's own edits, free):
#   --high-file <run>/source/<name>_high_src.glb --low-file <run>/edit/<name>_low_edit.fbx --edited-low
#                                      the user's Blender edit as the low: its UVs kept, base colour baked from the high
#   --painter-prep <run>/edit/<name>_paint.spp      make the user's Painter copy once (bake project + Designer layer)
#   --painter-project <run>/edit/<name>_paint.spp   the user's painted project -> the three Unity maps (no Designer)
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
        sys.path.insert(0, os.path.join(HERE, 'app'))          # from source; inside MenaProp.exe machine is built in
        import machine
        machine.write_config(HERE)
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
SBSAR_INPUTS = {'basecolor': 'input', 'ao': 'input_1', 'curvature': 'input_2', 'grunge': 'input_3'}
# exposed material parameters (designer/build_prop_material.py) with their defaults and meaning.
# Scalars that are float4 in the graph are given as one number; colours as [r, g, b] (sRGB 0..1).
MATERIAL_PARAMS = {
    'nonmetal_low':   (0.70, 'base colour brightness where a part starts to count as non-metal (pearl, enamel)'),
    'nonmetal_high':  (0.82, 'brightness above which a part is fully non-metal'),
    'nonmetal_sat_low':  (0.03, 'colourfulness where a part starts to count as non-metal (coloured pearls, gems, enamel); '
                                'measured after the prop\'s own metal tint is balanced to grey; 1 = off'),
    'nonmetal_sat_high': (0.05, 'colourfulness above which a part is fully non-metal; 1 = off'),
    'nonmetal_tint':  ([1.0, 1.0, 1.0], 'tint colour of the non-metal parts (dial, pearl, enamel); used with nonmetal_tint_amount'),
    'nonmetal_tint_amount': (0.0, '0 keeps the generator colour on non-metal parts, 1 = fully tinted (brightness, '
                                  'engraving and shading of the original are kept)'),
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
    # grunge (2026-12-07, Naci: slider-driven edge / cavity grunge like his smart material's Oxide_Cavities mask)
    'grunge_amount':  (0.5, 'how much a noise breaks the oxide in the recesses into patches (0 = even oxide everywhere)'),
    'grunge_contrast': (0.5, 'soft cloudy patches (0) to sharp spots (1)'),
    'grunge_scale':   (0.5, 'size of the patches: 0 = big, 1 = fine'),
    'grunge_seed':    (1.0, 'another random pattern (1..100)'),
    'edge_wear':      (0.3, 'chips in the polished edges where the noise is dark (0 = clean edges)'),
    'dirt_amount':    (0.0, 'light dirt over the whole surface where the noise is bright (0 = none)'),
    'dirt_color':     ([0.16, 0.13, 0.10], 'colour of the surface dirt'),
}
FLOAT1 = {'silver_amount', 'oxide_amount', 'polish_amount', 'nonmetal_tint_amount', 'grunge_amount', 'edge_wear', 'dirt_amount'}
# not values of the graph: they choose the noise texture run_prop makes (grunge_png) and its contrast levels
NOISE_PARAMS = {'grunge_scale', 'grunge_seed'}
# set by auto_material per prop, not offered to the user: min/median of the base colour per channel, so the prop's own
# metal tint counts as grey when the graph measures colourfulness (the generator's silver is never neutral)
HIDDEN_PARAMS = {'sat_balance': [1.0, 1.0, 1.0]}
LUMA = (0.299, 0.587, 0.114)                # the weights of the graph's luminance node


def material_values(params):
    """sbsrender --set-value strings for the given overrides (unknown keys and bad values are refused)."""
    out = []
    for k, v in (params or {}).items():
        if k not in MATERIAL_PARAMS and k not in HIDDEN_PARAMS:
            raise SystemExit('unknown material parameter: %s' % k)
        if k in NOISE_PARAMS:
            try:
                float(v)
            except (TypeError, ValueError):
                raise SystemExit('%s must be a number' % k)
            continue
        if k == 'grunge_contrast':                 # one slider -> the noise levels' in-low / in-high around the middle
            try:
                c = min(max(float(v), 0.0), 1.0)
            except (TypeError, ValueError):
                raise SystemExit('grunge_contrast must be a number')
            half = 0.5 * (1.0 - 0.94 * c)
            out.append('grunge_low@%s' % ','.join(['%.4f' % (0.5 - half)] * 4))
            out.append('grunge_high@%s' % ','.join(['%.4f' % (0.5 + half)] * 4))
            continue
        default = MATERIAL_PARAMS[k][0] if k in MATERIAL_PARAMS else HIDDEN_PARAMS[k]
        if isinstance(default, list):
            if not (isinstance(v, (list, tuple)) and len(v) == 3):
                raise SystemExit('%s must be [r, g, b]' % k)
            nums = [float(x) for x in v]
            vals = [min(max(x, 0.0), 1.0) for x in nums] + [1.0]
        else:
            nums = [float(v)]
            x = min(max(nums[0], 0.0), 1.0)
            vals = [x] if k in FLOAT1 else [x] * 4
        if any(n != n for n in nums):          # NaN passes min/max and would reach sbsrender as "nan"
            raise SystemExit('%s must be a number' % k)
        out.append('%s@%s' % (k, ','.join('%.4f' % x for x in vals)))
        if k == 'nonmetal_tint':
            # the graph divides the luminance by this before it multiplies with the tint: the tinted part keeps the
            # brightness of the original (a white dial stays light with a cream tint instead of getting darker)
            norm = max(sum(w * x for w, x in zip(LUMA, vals)), 0.05)
            out.append('nonmetal_tint_norm@%s' % ','.join(['%.4f' % norm] * 4))
    return out


def find_sbsrender(cfg):
    for p in (os.environ.get('PROP_SBSRENDER'), cfg.get('sbsrender'),
              os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Adobe', 'Adobe Substance 3D Designer', 'sbsrender.exe')):
        if p and os.path.isfile(p):
            return p
    return None


def _pixels(path, n=128, bg='black'):
    """An image as a list of (r, g, b) in 0..1, sampled down to n x n. Nearest neighbour on purpose: texels must not
    mix with the empty UV space, and two maps of one prop sampled this way stay aligned pixel by pixel."""
    p = subprocess.run(['magick', path + '[0]', '-background', bg, '-alpha', 'remove', '-alpha', 'off',
                        '-sample', '%dx%d!' % (n, n), '-colorspace', 'sRGB', '-type', 'TrueColor', '-depth', '8', 'rgb:-'],
                       capture_output=True, creationflags=NOWIN)
    d = p.stdout
    if p.returncode != 0 or len(d) != n * n * 3:
        return []
    return [(d[i] / 255.0, d[i + 1] / 255.0, d[i + 2] / 255.0) for i in range(0, len(d), 3)]


def _luma(c):
    return LUMA[0] * c[0] + LUMA[1] * c[1] + LUMA[2] * c[2]


def _concept_image(out_dir):
    d = os.path.join(out_dir, 'input')
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if f.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')):
            return os.path.join(d, f)
    return None


def grunge_png(folder, scale=0.5, seed=1):
    """A tileable grunge noise (fractal value noise, 1024 px, grey) for the material's grunge input; made once per
    scale and seed and kept in the folder. scale 0 = big patches, 1 = fine spots."""
    scale = min(max(float(scale), 0.0), 1.0)
    seed = int(min(max(float(seed), 1), 100))
    path = os.path.join(folder, '_grunge_s%03d_r%03d.png' % (round(scale * 100), seed))
    if os.path.isfile(path):
        return path
    import numpy as np
    from PIL import Image
    n, rnd = 1024, np.random.default_rng(seed)
    cells = int(round(3 + scale * 29))          # noise cells across the texture at the first octave
    img, amp, total = np.zeros((n, n)), 1.0, 0.0
    for octave in range(6):
        c = cells * 2 ** octave
        if c > n // 2:
            break
        grid = rnd.random((c, c))
        t = np.arange(n) * c / n
        i0 = np.floor(t).astype(int) % c
        i1 = (i0 + 1) % c                           # wraps: the noise tiles
        f = t - np.floor(t)
        f = f * f * (3 - 2 * f)
        rows = grid[i0][:, i0] * (1 - f)[None, :] + grid[i0][:, i1] * f[None, :]
        rows2 = grid[i1][:, i0] * (1 - f)[None, :] + grid[i1][:, i1] * f[None, :]
        img += amp * (rows * (1 - f)[:, None] + rows2 * f[:, None])
        total += amp
        amp *= 0.5
    img /= total
    img = (img - img.min()) / max(img.max() - img.min(), 1e-6)
    Image.fromarray((img * 255).astype('uint8'), 'L').save(path)
    return path


def _sbsrender(sbsrender, inputs, out_dir, name, size, values):
    """One render of the three material maps; returns {map: file} or raises."""
    if 'grunge' not in inputs:                         # the grunge noise, next to the bake maps
        v = values or {}
        inputs = dict(inputs, grunge=grunge_png(os.path.dirname(os.path.abspath(inputs['ao'])),
                                               v.get('grunge_scale', MATERIAL_PARAMS['grunge_scale'][0]),
                                               v.get('grunge_seed', MATERIAL_PARAMS['grunge_seed'][0])))
        values = dict(v)
        values.setdefault('grunge_contrast', MATERIAL_PARAMS['grunge_contrast'][0])
    cmd = [sbsrender, 'render', '--input', SBSAR, '--input-graph', 'pkg://PropMaterial',
           '--set-value', '$outputsize@%d,%d' % (size, size), '--output-path', out_dir,
           '--output-name', name + '_{outputNodeName}', '--output-format', 'png']
    outs = {k: os.path.join(out_dir, '%s_%s.png' % (name, k)) for k in ('basecolor', 'roughness', 'metallic')}
    for k in outs:                                    # not the 'nonmetal' check output
        cmd += ['--input-graph-output', k]
    for k, p in inputs.items():
        cmd += ['--set-entry', '%s@%s' % (SBSAR_INPUTS[k], p)]
    for v in material_values(values):
        cmd += ['--set-value', v]
    p = subprocess.run(cmd, capture_output=True, text=True, creationflags=NOWIN)
    if p.returncode != 0 or not all(os.path.isfile(v) for v in outs.values()):
        raise SystemExit('sbsrender failed (exit %d): %s' % (p.returncode, (p.stderr or p.stdout).strip()[-300:]))
    return outs


# what the automatic "lightness" 0..1 moves: (old default = darkest, lightest allowed). Oxide stays at 0.45 or more:
# with less the recesses vanish and the prop looks washed out (compass1 at 0.25).
AUTO_LIGHT = {'oxide_amount': (0.85, 0.45), 'silver_bright': (0.95, 1.0), 'rough_metal': (0.30, 0.45)}


def auto_material(out_dir, name, basecolor, sbsrender=None, inputs=None):
    """Per-prop starting values, so not every prop comes out equally dark (2026-12-05). Returns
    {'values': {parameter: value}, ...what was measured...}; the caller merges the user's own values over them.
      sat_balance      always: the median base colour, so the prop's own metal tint is not taken for a colour
      nonmetal_sat_low / _high   raised when the prop's metal itself is colourful (see below)
      oxide_color      the concept's shadow tone (mean colour of its darkest 2..8 % object pixels, half desaturated)
      oxide_amount, silver_bright, rough_metal   one "lightness" 0..1 between the old defaults and AUTO_LIGHT's light
                       end, chosen so the predicted brightness of the lit prop reaches the concept's mean brightness
    The concept is the first image in <run>/input, its near-white background ignored. No concept image (or no
    sbsrender): only sat_balance is set and the old defaults stay."""
    info = {'values': {}, 'source': 'basecolor'}
    val = info['values']
    base = _pixels(basecolor)
    texel = [_luma(c) > 0.03 for c in base]           # empty UV space is black
    tex = [c for c, t in zip(base, texel) if t]
    if len(tex) < 200:
        return info
    med = [sorted(c[i] for c in tex)[len(tex) // 2] for i in range(3)]
    bal = [min(max(min(med) / max(m, 1e-3), 0.5), 1.0) for m in med]
    val['sat_balance'] = [round(x, 4) for x in bal]
    # Only colour that stands out from the bulk of the prop is non-metal: the threshold goes above 2.2 x the upper
    # quartile of the prop's own colourfulness. scales1 (grey, quartile 0.012) keeps the default 0.03 and its pearls
    # (0.05) are caught; compass1 has warm-tinted metal (quartile 0.038, as colourful as those pearls): 0.03 would turn
    # its compass rose and bezel into non-metal, so it gets 0.08. A gold or painted prop ends up with the test off.
    chroma = sorted(max(c[i] * bal[i] for i in range(3)) - min(c[i] * bal[i] for i in range(3)) for c in tex)
    q75 = chroma[len(chroma) * 3 // 4]
    info['colourfulness_q75'] = round(q75, 3)
    low = round(min(2.2 * q75, 1.0), 3)
    if low > MATERIAL_PARAMS['nonmetal_sat_low'][0]:
        val['nonmetal_sat_low'], val['nonmetal_sat_high'] = low, round(min(low + 0.02, 1.0), 3)

    concept = _concept_image(out_dir)
    obj = [c for c in (_pixels(concept, 256, 'white') if concept else []) if not (min(c) > 0.90 and max(c) - min(c) < 0.06)]
    if not (concept and sbsrender and inputs) or not 0.02 * 65536 < len(obj) < 0.98 * 65536:
        return info                                   # no concept, or its background is not white: nothing to compare
    obj.sort(key=_luma)
    target = sum(_luma(c) for c in obj) / len(obj)
    shadow = obj[len(obj) // 50:len(obj) // 12]
    sh = [sum(c[i] for c in shadow) / len(shadow) for i in range(3)]
    sl = _luma(sh)
    ol = min(max(sl, 0.10), 0.32)                     # never black, never as light as the metal
    val['oxide_color'] = [round(min(max((0.5 * sh[i] + 0.5 * sl) / max(sl, 1e-3) * ol, 0.0), 1.0), 3) for i in range(3)]
    info.update(source='concept', concept=os.path.basename(concept), concept_brightness=round(target, 3),
                concept_shadow=round(sl, 3))

    tmp = os.path.join(os.path.dirname(inputs['ao']), 'material', 'auto'); os.makedirs(tmp, exist_ok=True)

    def light(t):
        return dict(val, **{k: round(a + (b - a) * t, 3) for k, (a, b) in AUTO_LIGHT.items()})

    def predicted(t):
        # Brightness of the lit prop from its maps, fitted on 14 Blender previews of compass1 and scales1 (rms 0.023):
        # non-metal texels count 1.5 x albedo, metal 0.67 x albedo x (0.25 + roughness): a smooth metal mirrors the
        # dark surroundings, which is why an all-metal prop looks much darker than its albedo.
        o = _sbsrender(sbsrender, inputs, tmp, name, 8, light(t))
        alb, met, rough = (_pixels(o[k]) for k in ('basecolor', 'metallic', 'roughness'))
        if not (len(alb) == len(met) == len(rough) == len(base)):
            raise SystemExit('auto material: could not read the test render')
        s = n = 0
        for a, m, r, t_ in zip(alb, met, rough, texel):
            if t_:
                s += _luma(a) * (1.5 * (1.0 - m[0]) + 0.67 * m[0] * (0.25 + r[0])); n += 1
        return s / n

    lo, hi_t = 0.0, 1.0
    p_lo, p_hi = predicted(lo), predicted(hi_t)
    info['predicted_old_defaults'] = round(p_lo, 3)
    t, p = (0.0, p_lo) if p_lo >= target else (1.0, p_hi)
    if p_lo < target < p_hi:
        for _ in range(2):                            # two secant steps: the prediction is close to linear in t
            t = lo + (hi_t - lo) * (target - p_lo) / (p_hi - p_lo)
            p = predicted(t)
            if p < target:
                lo, p_lo = t, p
            else:
                hi_t, p_hi = t, p
    val.update(light(round(t, 3)))
    info.update(lightness=round(t, 3), predicted_brightness=round(p, 3))
    shutil.rmtree(tmp, ignore_errors=True)
    return info


def designer_material(sbsrender, sub, name, basecolor, size_log2, params=None, auto=True):
    """Render the mask material with sbsrender (no Designer window) and pack the Unity URP maps.
    Values: MATERIAL_PARAMS defaults < auto_material (per prop) < params (the user's own, always win).
    Returns what auto_material chose and measured (also written to material/<name>_auto.json), or None."""
    inputs = {'basecolor': basecolor, 'ao': os.path.join(sub, name + '_AO.png'),
              'curvature': os.path.join(sub, name + '_Curvature.png')}
    for k, p in inputs.items():
        if not os.path.isfile(p):
            raise SystemExit('material input missing: %s (%s)' % (k, p))
    mat = os.path.join(sub, 'material'); os.makedirs(mat, exist_ok=True)
    work = min(size_log2 + 1, 12)             # render one step larger (at most 4096), downscale for the Unity files
    info = None
    if auto:
        info = auto_material(os.path.dirname(os.path.abspath(sub)), name, basecolor, sbsrender, inputs)
        info['overridden'] = sorted(k for k in info['values'] if k in (params or {}))
        with open(os.path.join(mat, name + '_auto.json'), 'w', encoding='utf-8') as f:
            json.dump(info, f, indent=1)
        say('automatic material values (%s%s): %s' % (
            info['source'], ', brightness %.2f, old defaults would give %.2f, now %.2f' % (
                info['concept_brightness'], info['predicted_old_defaults'], info['predicted_brightness'])
            if 'predicted_brightness' in info else '',
            ', '.join('%s=%s' % (k, v) for k, v in sorted(info['values'].items()) if k not in info['overridden'])))
    values = dict(info['values'] if info else {}, **(params or {}))
    say('Substance Designer material (sbsrender): basecolor, roughness, metallic from masks%s'
        % (' (changed: %s)' % ', '.join(sorted(params)) if params else ''))
    outs = _sbsrender(sbsrender, inputs, mat, name, work, values)
    size = '%dx%d!' % (2 ** size_log2, 2 ** size_log2)
    magick(outs['basecolor'], '-resize', size, '-alpha', 'opaque', '-define', 'png:color-type=6',
           os.path.join(sub, name + '_AlbedoTransparency.png'))
    magick(outs['metallic'], '-colorspace', 'sRGB', '-type', 'TrueColor', '(', outs['roughness'], '-negate', ')',
           '-alpha', 'off', '-compose', 'CopyOpacity', '-composite', '-resize', size, '-define', 'png:color-type=6',
           os.path.join(sub, name + '_MetallicSmoothness.png'))
    magick(os.path.join(sub, name + '_NormalGL.png'), '-resize', size, os.path.join(sub, name + '_Normal.png'))
    say('Unity maps packed: AlbedoTransparency, MetallicSmoothness (smoothness in alpha), Normal (OpenGL)')
    return info


PAINTER_OPEN = 'Substance Painter is open: save your work there and close Painter, then try again.'


def painter_open():
    """Is a Substance Painter running? A job refuses to start then (it never touches a Painter someone opened)."""
    p = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True, text=True, errors='replace',
                       creationflags=NOWIN)
    return 'substance 3d painter' in (p.stdout or '').lower()


def painter_job(job_path, timeout_min, visible=False):
    """Run one Substance Painter job out of sight and wait for it (this was substance/run_job.ps1). The work is done by
    substance/run_hidden.py: hidden desktop, a Windows Job Object that closes Painter and its children when the run
    ends, timeout with a screenshot of the hung window. Returns the exit code (0 = job OK and all checks passed)."""
    exe = config().get('painter')
    if not exe or not os.path.isfile(exe):
        raise SystemExit('No Substance 3D Painter found on this computer (install it, then "Check again" in the setup).')
    if painter_open():                         # a Painter someone opened by hand is never touched
        raise SystemExit(PAINTER_OPEN)
    job_path = os.path.abspath(job_path)
    out = os.path.dirname(job_path)
    prev = [f for f in os.listdir(out) if f != 'job.json' and os.path.isfile(os.path.join(out, f))]
    if prev:                                   # keep every attempt: the last run's outputs go to attempts/<time>/
        dst = os.path.join(out, 'attempts', time.strftime('%Y%m%d_%H%M%S'))
        os.makedirs(dst, exist_ok=True)
        for f in prev:
            shutil.move(os.path.join(out, f), os.path.join(dst, f))
    args = ['--job', job_path, '--timeout-min', str(timeout_min)] + (['--visible'] if visible else [])
    runner = os.environ.get('PROP_RUNNER')
    if getattr(sys, 'frozen', False):          # inside MenaProp.exe, which carries run_hidden
        cmd = [sys.executable, '--run-hidden'] + args
    elif runner and os.path.isfile(runner):
        cmd = [runner, '--run-hidden'] + args
    else:
        cmd = [sys.executable, os.path.join(HERE, 'substance', 'run_hidden.py')] + args
    return subprocess.run(cmd, creationflags=NOWIN).returncode


ZBRUSH_OPEN = 'ZBrush is open: save your work there and close ZBrush, then try again.'


def zbrush_open():
    """Is a ZBrush running? A ZBrush job refuses to start then: a second ZBrush.exe could hand its script to the one
    the user opened, and that one is never touched."""
    p = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True, text=True, errors='replace',
                       creationflags=NOWIN)
    return '"zbrush.exe"' in (p.stdout or '').lower()


def zbrush_job(script, job_path, timeout_min, visible=False):
    """One ZBrush script job out of sight (2026-12-06): substance/run_hidden.py --zbrush, the same hidden desktop and
    Job Object as Painter. The script reads job.json, writes done.json next to it and ends ZBrush. Returns the exit
    code (0 = the job wrote ok)."""
    exe = config().get('zbrush')
    if not exe or not os.path.isfile(exe):
        raise RuntimeError('ZBrush 2024 or newer was not found on this computer (install it, then "Check again" in the setup).')
    if zbrush_open():
        raise RuntimeError(ZBRUSH_OPEN)
    args = ['--zbrush', os.path.abspath(script), '--job', os.path.abspath(job_path), '--timeout-min', str(timeout_min),
            '--grace-s', '30'] + (['--visible'] if visible else [])
    runner = os.environ.get('PROP_RUNNER')
    if getattr(sys, 'frozen', False):          # inside MenaProp.exe, which carries run_hidden
        cmd = [sys.executable, '--run-hidden'] + args
    elif runner and os.path.isfile(runner):
        cmd = [runner, '--run-hidden'] + args
    else:
        cmd = [sys.executable, os.path.join(HERE, 'substance', 'run_hidden.py')] + args
    return subprocess.run(cmd, creationflags=NOWIN, capture_output=True, text=True, errors='replace').returncode


def run_painter(job, job_dir, timeout_min, visible=False):
    """One hidden Painter job in its own folder; returns (exit code, done.json)."""
    if painter_open():
        raise SystemExit(PAINTER_OPEN)
    os.makedirs(job_dir, exist_ok=True)
    path = os.path.join(job_dir, 'job.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(job, f, indent=1)
    rc = painter_job(path, timeout_min, visible)
    try:
        with open(os.path.join(job_dir, 'done.json'), encoding='utf-8') as f:
            res = json.load(f)
    except (OSError, ValueError):
        res = {}
    return rc, res


def painter_prep(out, name, dst, size_log2, timeout_min, visible=False):
    """The user's Painter copy, made once: the last run's bake project opened hidden, the Designer material added on
    top as one fill layer (with the Designer path Painter only bakes, so the bake project holds just the Tripo colour,
    and a hand-painting session must start from the look the app made), saved as a new file and moved to dst.
    The bake project is only opened, never written; an existing dst is never replaced."""
    if os.path.exists(dst):
        raise SystemExit('refused: %s exists (your edit is never overwritten)' % os.path.basename(dst))
    src = os.path.join(out, 'substance', name + '.spp')
    if not os.path.isfile(src):
        raise SystemExit('this run has no Painter project (substance/%s.spp): run the object again first' % name)
    try:
        with open(os.path.join(out, 'summary.json'), encoding='utf-8') as f:
            kind = json.load(f)['steps']['material']['kind']
    except (OSError, ValueError, KeyError, TypeError):
        kind = 'designer'
    layer = {k: os.path.join(out, 'substance', 'material', '%s_%s.png' % (name, k)) for k in ('basecolor', 'metallic', 'roughness')}
    stages = ['open_project']
    if kind not in ('material_oxidized_silver', 'surface'):       # a Painter material is in the project already
        missing = [k for k, p in layer.items() if not os.path.isfile(p)]
        if missing:
            raise SystemExit('the Designer material maps are missing (%s): change the material once, then try again' % missing)
        stages.append('designer_layer')
    jd = os.path.join(out, 'edit', 'painter_prep')
    job = {'mesh': os.path.join(out, name + '_low.fbx').replace('\\', '/'), 'project': src.replace('\\', '/'),
           'layer_maps': {k: v.replace('\\', '/') for k, v in layer.items()}, 'out_dir': jd.replace('\\', '/'),
           'name': name, 'stages': stages, 'shots': [], 'size_log2': size_log2, 'save': True, 'quit': True}
    say('Substance Painter: preparing your copy (%s, hidden)' % ', '.join(stages))
    rc, res = run_painter(job, jd, timeout_min, visible)
    saved = os.path.join(jd, name + '.spp')
    if rc != 0 or not os.path.isfile(saved):
        raise SystemExit('Painter could not prepare your copy (exit %d): %s' % (rc, (res.get('error') or '').strip()[-300:]))
    os.rename(saved, dst)          # same folder tree; on Windows rename never replaces an existing file
    say('your Painter copy: %s' % dst)


def bake_tex(size_log2):
    """Size of the base colour baked in Blender: one step over the Unity size, 2048 at least, 4096 at most (8192 on the
    CPU takes long and much memory for no gain once Painter works at 4096)."""
    return 2 ** min(max(size_log2 + 1, 11), 12)


def ray_distance(pair, lo=0.01, hi=0.10):
    """Painter's frontal/rear distance from how far apart the aligned models still are (p95, both directions)."""
    a = pair['after']
    p95 = max(a['low_to_high']['p95_pct'], a['high_to_low']['p95_pct']) / 100.0
    return round(min(max(p95 * 1.3, lo), hi), 4)


def model_sheet(cfg, out, name, low_fbx):
    """The low from three sides, shaded and as wire: <out>/shots/<name>_sheet.jpg."""
    shots = os.path.join(out, 'shots'); os.makedirs(shots, exist_ok=True)
    p = os.path.join(shots, name)
    blender(cfg, 'shots_lowpoly.py', low_fbx, p)
    magick(p + '_front.png', p + '_side.png', p + '_top.png', '+append', p + '_r1.png')
    magick(p + '_front_wire.png', p + '_side_wire.png', p + '_top_wire.png', '+append', p + '_r2.png')
    magick(p + '_r1.png', p + '_r2.png', '-append', '-resize', '1800x', '-quality', '88', p + '_sheet.jpg')
    for t in ('_r1.png', '_r2.png'):
        os.remove(p + t)
    return p + '_sheet.jpg'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--name', required=True)
    g = ap.add_argument_group('models')
    g.add_argument('--high-url'); g.add_argument('--low-url')
    g.add_argument('--high-file'); g.add_argument('--low-file')
    ap.add_argument('--out', help='run folder (default <runs>/<name>_tripo)')
    ap.add_argument('--size-log2', type=int, default=12, choices=(10, 11, 12), help='Unity texture size: 10 = 1024, 11 = 2048, 12 = 4096')
    ap.add_argument('--face-limit', type=int, default=5000, help='face budget of the low (500..50000; the app default is 5000)')
    ap.add_argument('--distance', type=float, help='bake ray distance (relative); default: from the alignment')
    ap.add_argument('--material', default='material_oxidized_silver', choices=('designer', 'material_oxidized_silver', 'surface'),
                    help="material_oxidized_silver (default since 2026-12-06) = nc's method in Painter: his smart material "
                         "'MenaProp Oxidized Silver' (or its built-in layers); designer = mask material from "
                         "designer/prop_material.sbsar, tuned with sliders (falls back to Painter if missing)")
    ap.add_argument('--smart-material-file', default='', help="nc's smart material as an .spsm file (imported into the project)")
    ap.add_argument('--material-plan', default='', help="the material Claude chose for this object (app/material_agent.py): "
                                                        "JSON {engine: smart | layers | designer, ...}; overrides --material")
    ap.add_argument('--timeout-min', type=float, default=20)
    ap.add_argument('--no-align', action='store_true')
    ap.add_argument('--uv-method', default='charts', choices=('charts', 'smart'),
                    help='UVs of the low: charts = few large islands (default), smart = Smart UV Project (old)')
    ap.add_argument('--no-thin', action='store_true', help='one plain collapse: no own triangle share for chains / rods')
    ap.add_argument('--lods', action='store_true',
                    help='also write <name>_unity_lods.fbx (LOD0-2 + convex collider) into the run folder')
    ap.add_argument('--visible', action='store_true', help='show Painter while it works (debugging)')
    ap.add_argument('--material-params', default='', help='JSON object of material parameter overrides (MATERIAL_PARAMS)')
    ap.add_argument('--material-only', action='store_true',
                    help='only the Designer material again (reuses the last run: low, bakes, mesh maps); seconds')
    ap.add_argument('--edited-low', action='store_true',
                    help='the --low-file is the user\'s edit of this run\'s low: keep its UVs, bake the colour from the high')
    ap.add_argument('--outside-low', action='store_true',
                    help='the --low-file was not made from this high (a Tripo candidate, a file from the Tripo website): '
                         'fit it onto the high, unwrap it if it has no UVs, bake the colour from the high')
    ap.add_argument('--follow', nargs=2, action='append', default=[], metavar=('BEFORE', 'AFTER'),
                    help='with --edited-low / --outside-low: the low before and after a sculpt; the high moves with it '
                         '(repeat for several sculpts, in order)')
    ap.add_argument('--moved-low', help='the last run\'s low with moved vertices (same UVs, tripo/move_low.py): it becomes '
                                        'the low, the maps stay, nothing is baked')
    ap.add_argument('--painter-project', help='the user\'s painted .spp: its Unity maps replace the material (reuses the last run)')
    ap.add_argument('--painter-prep', help='make the user\'s Painter copy at this .spp path (never replaces one) and stop')
    a = ap.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_]{1,60}', a.name):
        raise SystemExit('name must be letters, digits or _')
    if not (a.high_url or a.high_file or a.material_only or a.painter_project or a.painter_prep or a.moved_low):
        raise SystemExit('give the high model (url or file)')
    if (a.edited_low or a.outside_low) and not a.low_file:
        raise SystemExit('--edited-low / --outside-low need --low-file')
    from_high = not (a.low_url or a.low_file)       # default: the low is made from the high in Blender
    params = json.loads(a.material_params) if a.material_params else {}
    material_values(params)                         # refuse unknown parameters before any work

    cfg = config()
    out = os.path.abspath(a.out or os.path.join(cfg['runs'], a.name + '_tripo'))
    os.makedirs(out, exist_ok=True)
    if a.painter_prep:                              # the run's record and results stay as they are
        try:
            painter_prep(out, a.name, os.path.abspath(a.painter_prep), a.size_log2, a.timeout_min, a.visible)
        except SystemExit as e:
            say('FAILED: %s' % e)
            sys.exit(1)
        say('DONE painter copy')
        return
    summary = {'name': a.name, 'out_dir': out, 'ok': False, 'steps': {}}
    if a.material_only or a.painter_project or a.moved_low:        # keep the earlier steps' record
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
            auto = designer_material(sbsrender, sub, a.name, pair['basecolor'], a.size_log2, params)
            done('material', kind='designer', params=params, auto=auto)
        elif a.moved_low:
            # a sculpt that kept the low's UVs: the new shape under the maps of the last run
            pair = json.load(open(os.path.join(out, 'pair.json'), encoding='utf-8'))
            sub = os.path.join(out, 'substance')
            low_fbx = os.path.join(out, a.name + '_low.fbx')
            if not os.path.isfile(a.moved_low):
                raise SystemExit('the moved low is not there: %s' % a.moved_low)
            say('using your sculpt with the maps it has (no bake)')
            shutil.copyfile(a.moved_low, low_fbx)
            pair['low_fbx'] = low_fbx
            done('sheet', file=model_sheet(cfg, out, a.name, low_fbx))
        elif a.painter_project:
            # the user's painted Painter project gives the three Unity maps; the Designer material is skipped. The hidden
            # Painter works in <run>/edit/painter_run (painter_job moves that folder's old files into attempts/), not in
            # substance/, so the mesh maps a later Material change needs stay where they are. The user's file is only
            # opened: export_unity's save goes to the job folder.
            pair = json.load(open(os.path.join(out, 'pair.json'), encoding='utf-8'))
            sub = os.path.join(out, 'substance')
            spp = os.path.abspath(a.painter_project)
            if not (spp.lower().endswith('.spp') and os.path.isfile(spp)):
                raise SystemExit('Painter project not found: %s' % spp)
            jd = os.path.join(out, 'edit', 'painter_run')
            job = {'mesh': os.path.join(out, a.name + '_low.fbx').replace('\\', '/'), 'project': spp.replace('\\', '/'),
                   'out_dir': jd.replace('\\', '/'), 'name': a.name, 'stages': ['open_project', 'export_unity'],
                   'shots': [], 'size_log2': a.size_log2, 'save': False, 'quit': True}
            say('Substance Painter: your Painter project %s -> Unity maps (hidden)' % os.path.basename(spp))
            rc, res = run_painter(job, jd, a.timeout_min, a.visible)
            done('painter_edit', project=os.path.basename(spp), exit=rc, checks_passed=res.get('checks_passed'),
                 checks_failed=res.get('checks_failed'), error=(res.get('error') or '')[-400:])
            if rc != 0:
                raise SystemExit('Painter could not export your project (exit %d), see edit/painter_run/job_log.txt' % rc)
            for k in ('MetallicSmoothness', 'Normal'):
                shutil.copyfile(os.path.join(jd, '%s_%s.png' % (a.name, k)), os.path.join(sub, '%s_%s.png' % (a.name, k)))
            # without an opacity channel Painter writes RGB only: an opaque alpha like the Designer path's (a painted
            # opacity is kept)
            magick(os.path.join(jd, a.name + '_AlbedoTransparency.png'), '-alpha', 'set', '-define', 'png:color-type=6',
                   os.path.join(sub, a.name + '_AlbedoTransparency.png'))
            done('material', kind='painter_edit', project=os.path.basename(spp))
        else:
            # 1 models
            src = os.path.join(out, 'source'); os.makedirs(src, exist_ok=True)
            high = download(a.high_url, src, a.name + '_high_src') if a.high_url else os.path.abspath(a.high_file)
            if from_high:
                low = 'FROM_HIGH'
            else:
                low = download(a.low_url, src, a.name + '_low_src') if a.low_url else os.path.abspath(a.low_file)
            done('models', high=os.path.basename(high), low=os.path.basename(low))

            follow = [x for b, c in a.follow for x in ('--follow', os.path.abspath(b), os.path.abspath(c))]
            # 2 low from the high (decimate + UV + colour bake) or align a separate low + fbx + base colour
            if from_high:
                say('making the low from the high: decimate to %d tris, UV, base colour bake (Blender)' % a.face_limit)
                blender(cfg, 'prepare_pair.py', high, 'FROM_HIGH', out, a.name, '--faces', str(a.face_limit),
                        '--tex', str(bake_tex(a.size_log2)), '--uv-method', a.uv_method,
                        *(['--no-thin'] if a.no_thin else []))
            elif a.edited_low:
                say('using your edited low: its UVs kept, base colour baked from the high (Blender)')
                blender(cfg, 'prepare_pair.py', high, low, out, a.name, '--edited-low',
                        '--tex', str(bake_tex(a.size_log2)), *(['--no-align'] if a.no_align else []), *follow)
            elif a.outside_low:
                say('using the picked low: fitted onto the high, base colour baked from the high (Blender)')
                blender(cfg, 'prepare_pair.py', high, low, out, a.name, '--outside-low',
                        '--tex', str(bake_tex(a.size_log2)), *(['--no-align'] if a.no_align else []), *follow)
            else:
                say('aligning the low onto the high (Blender)')
                blender(cfg, 'prepare_pair.py', high, low, out, a.name, *(['--no-align'] if a.no_align else []))
            pair = json.load(open(os.path.join(out, 'pair.json'), encoding='utf-8'))
            if not pair.get('basecolor'):
                raise SystemExit('the low model has no base colour texture (was it textured in Tripo?)')
            if not pair.get('low_has_uv'):
                raise SystemExit('the low model has no UVs')
            warn = []
            if (pair.get('low_from_high') or pair.get('outside_low')) and not pair.get('high_textured'):
                warn.append('the high model has no texture: the base colour is flat grey (was the HD made with texture?)')
            if pair['low_faces'] > a.face_limit * 1.1:
                warn.append('low has %d faces, budget %d' % (pair['low_faces'], a.face_limit))
            after = pair['after']
            worst = max(after['low_to_high']['p95_pct'], after['high_to_low']['p95_pct'])
            if pair.get('outside_low') and 1.5 < worst <= 5.0:
                # compass test, 2026-12-06: Tripo's retopology of the HD sat at 0.5%, a Smart Mesh made from the image
                # at 2.7%, and at 2.7% the baked relief and colour were visibly smeared
                warn.append('the picked low has a different shape than the HD (p95 %.1f%% of the size): the baked detail '
                            'is smeared where they differ' % worst)
            if max(after['low_to_high']['p95_pct'], after['high_to_low']['p95_pct']) > 5.0:
                warn.append('models still differ a lot after alignment (p95 > 5%% of the size): the bake will have misses')
            dist = a.distance or ray_distance(pair)
            done('align', faces=pair['low_faces'], tris=pair['low_tris'], high_tris=pair['high_tris'],
                 after=after, icp=pair.get('icp'), fit=pair.get('fit'), fits_tried=pair.get('fits_tried'),
                 low_from_high=pair.get('low_from_high'), geometry=pair.get('geometry'),
                 edited_low=pair.get('edited_low'), distance=dist, warnings=warn)
            for w in warn:
                say('WARNING ' + w)

            # 3 model picture
            done('sheet', file=model_sheet(cfg, out, a.name, pair['low_fbx']))

            # 4 Substance Painter (bake; with the Designer material Painter only bakes and exports the mesh maps)
            plan = {}
            if a.material_plan:
                try:
                    plan = json.load(open(a.material_plan, encoding='utf-8'))
                except (OSError, ValueError) as e:
                    say('WARNING the material plan could not be read (%s): the house silver look' % e)
            material = a.material
            if plan.get('engine') == 'layers' and plan.get('layers'):
                material = 'material_custom'
            elif plan.get('engine') == 'designer':
                material = 'designer'
                params = dict(plan.get('designer_params') or {}, **params)      # the user's own slider values win
                material_values(params)
            elif plan.get('engine') == 'smart':
                material = 'material_oxidized_silver'
            if plan:
                say('material plan: %s (%s)' % (plan.get('engine'), plan.get('look') or ''))
            sbsrender = find_sbsrender(cfg) if material == 'designer' else None
            if material == 'designer' and not (sbsrender and os.path.isfile(SBSAR)):
                material = 'material_oxidized_silver'
                say('WARNING Substance Designer (sbsrender) or designer/prop_material.sbsar not found: Painter material used')
            # the Painter material also exports the mesh maps, so the object can switch to the Designer sliders later
            stages = (['setup', 'bake_high', 'export_meshmaps'] if material == 'designer'
                      else ['setup', 'bake_high', material, 'export_unity', 'export_meshmaps', 'shelf_list'])
            sub = os.path.join(out, 'substance'); os.makedirs(sub, exist_ok=True)
            job = {'mesh': pair['low_fbx'].replace('\\', '/'), 'high_mesh': pair['high_fbx'].replace('\\', '/'),
                   'basecolor': pair['basecolor'].replace('\\', '/'), 'out_dir': sub.replace('\\', '/'), 'name': a.name,
                   'stages': stages, 'shots': [],
                   'size_log2': a.size_log2, 'work_size_log2': max(11, a.size_log2), 'bake_frontal': dist, 'bake_rear': dist, 'quit': True}
            smart_name = plan.get('smart_material') if plan.get('engine') == 'smart' else None
            if material == 'material_oxidized_silver':
                if smart_name and smart_name != 'MenaProp Oxidized Silver':
                    job['smart_material'] = smart_name                  # another shelf smart material Claude chose
                elif a.smart_material_file:
                    job['smart_material_file'] = os.path.abspath(a.smart_material_file).replace('\\', '/')
            if material == 'material_custom':
                job['material_layers'] = plan['layers']
            idp = os.path.join(sub, a.name + '_id.png')          # the colour-clustered ID map (app/idmap.py), if made
            if os.path.isfile(idp):
                job['id_map'] = idp.replace('\\', '/')
            job_path = os.path.join(sub, 'job.json')
            with open(job_path, 'w', encoding='utf-8') as f:
                json.dump(job, f, indent=1)
            say('Substance Painter: %s (hidden)' % ', '.join(stages))
            rc = painter_job(job_path, a.timeout_min, a.visible)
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
            auto = None
            if material == 'designer':
                auto = designer_material(sbsrender, sub, a.name, pair['basecolor'], a.size_log2, params)
            smart = None
            if material == 'material_oxidized_silver':              # which form of nc's material Painter used
                try:
                    checks = json.load(open(os.path.join(sub, 'checks.json'), encoding='utf-8'))
                except (OSError, ValueError):
                    checks = []
                used = any(str(c.get('check', '')).startswith('smart material') and c.get('ok') for c in checks if isinstance(c, dict))
                smart = ('file' if a.smart_material_file and not job.get('smart_material') else 'shelf') if used else 'builtin'
                say('material: nc\'s %s' % {'builtin': 'built-in oxidized silver layers (his smart material is not on this computer)',
                                             'file': 'smart material (from the .spsm file)', 'shelf': 'smart material (Painter shelf)'}[smart])
            if material == 'material_custom':
                smart = 'custom'
            try:                                                     # this computer's shelf, for the next decisions
                shelf_src = os.path.join(sub, 'shelf.json')
                if os.path.isfile(shelf_src):
                    app_dir = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'PropPipeline', 'app')
                    os.makedirs(app_dir, exist_ok=True)
                    shutil.copyfile(shelf_src, os.path.join(app_dir, 'painter_shelf.json'))
            except OSError:
                pass
            done('material', kind=material, params=params if material == 'designer' else None, auto=auto, smart=smart,
                 plan={k: plan.get(k) for k in ('engine', 'look', 'reason', 'smart_material')} if plan else None)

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
        lods_fbx = None
        if a.lods:      # Unity FBX with LOD0-2 + collider (same UVs and material); publishing still makes its own FBX
            lods_fbx = os.path.join(out, a.name + '_unity_lods.fbx')
            try:
                blender(cfg, 'make_unity_fbx.py', pair['low_fbx'], lods_fbx, a.name, maps['AlbedoTransparency'],
                        maps['MetallicSmoothness'], maps['Normal'], '--lods', grep=('LODS', 'FBX', 'rror'))
            except SystemExit as e:
                say('WARNING LOD FBX not made: %s' % e)
                lods_fbx = None
        done('results', preview_front=prev + '_front.png', preview_persp=prev + '_persp.png', maps_sheet=maps_sheet,
             maps=maps, normal_spread_pct=spread, glb=glb if glb and os.path.isfile(glb) else None,
             lods_fbx=lods_fbx if lods_fbx and os.path.isfile(lods_fbx) else None)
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
