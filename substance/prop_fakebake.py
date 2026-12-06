# Prop fake-bake pipeline for Substance 3D Painter (asset chat, DRAFT, 2026-12-04).
#
# Turns a Tripo model + its silver-look base colour into game textures, the way nc did the compass by hand
# (D:\menaworks\Nameless_Gate\compass_automation.zip, compas_02.spp):
#
#   1 setup     new project from the Tripo mesh (its own UVs), Tripo base colour as a fill + anchor
#   2 shape     "FakeHeight" group: fill that references the anchor -> Height, levels, blur, Height To Normal
#               (the dark cavities of the silver look become height = the "high-poly bake" look)
#   3 normal    export that normal (height folded in), re-import it, set it as the Normal mesh map
#   4 bake      bake AO, curvature (from the normal map), world-space normal, position, thickness
#               with the low-poly as its own high-poly; hide the FakeHeight group (the detail now lives in the normal)
#   5 export    Unity URP: AlbedoTransparency, MetallicSmoothness (smoothness in alpha), Normal (OpenGL)
#
# Left by hand on purpose (nc): paint and decal fixes, the final material look. The "Gold Damaged" smart
# material in compas_02.spp was only a test and is not part of this.
# Not here yet: MCP glue. Each stage is a plain function, so an MCP tool (or the Python console) can call them.
#
# Run inside Painter (Python console or as a plugin):
#   import importlib, prop_fakebake as pf; importlib.reload(pf)
#   job = pf.PropJob(mesh="D:/.../compass_low.fbx", basecolor="D:/.../compass_basecolor.png", out_dir="D:/.../out", name="compass")
#   pf.run_all(job)                 # or stage by stage: pf.setup(job); pf.shape(job); pf.normal_pass(job); ...
#
# Painter version: written against 12.2.0 (API sources in
# C:/Program Files/Adobe/Adobe Substance 3D Painter/resources/python/modules/substance_painter).
# nc: the version may change soon. Everything version-sensitive sits in VERSION-SENSITIVE below; the script logs
# the Painter version and the real baker property names on every run, so a new version shows what moved.
# Lines marked VERIFY are unchecked against a live Painter.

import dataclasses
import os

import substance_painter.baking as baking
import substance_painter.event as event
import substance_painter.export as export
import substance_painter.layerstack as ls
import substance_painter.logging as log
import substance_painter.project as project
import substance_painter.resource as resource
import substance_painter.textureset as ts
from substance_painter.levels import LevelsParamsMono

# ---------------------------------------------------------------- VERSION-SENSITIVE
TESTED_VERSION = (12, 2, 0)
# Shelf queries for the starter filters nc used (names seen inside compas_02.spp).
QUERY_BLUR = 'Blur'                       # filter UI name
QUERY_HEIGHT_TO_NORMAL = 'Height To Normal'  # filter UI name
# Baker common-parameter names we try, in order (they changed between versions before).
LOW_AS_HIGH_KEYS = ('LowAsHigh', 'UseLowAsHigh', 'UseLowPolyAsHighPoly')  # VERIFY on 12.2: see the logged keys
OUTPUT_SIZE_KEY = 'OutputSize'
# Export virtual maps.
NORMAL_VIRTUAL = 'Normal_OpenGL'      # normal with height folded in, OpenGL (Unity)
GLOSS_VIRTUAL = 'Glossiness'          # 1 - roughness, for the MetallicSmoothness alpha  # VERIFY
# ----------------------------------------------------------------------------------


@dataclasses.dataclass
class PropJob:
    mesh: str                       # low-poly from Tripo (fbx/obj/glb), with Tripo's UVs
    basecolor: str                  # Tripo silver-look base colour (PNG/JPG)
    out_dir: str
    name: str                       # asset name, ASCII, e.g. "compass"
    size_log2: int = 10             # 1024 by default (mobile); 11 = 2048 for hero props
    work_size_log2: int = 12        # working/bake resolution inside Painter
    # shape stage (values to tune against nc's compass; first guesses)
    height_in_min: float = 0.0      # levels on the luminance-derived height (neutral, as in the tuning variants)
    height_in_max: float = 1.0
    height_gamma: float = 1.0
    blur_intensity: float = 0.6
    height_depth: float = 4.0       # Height To Normal 'Height_Depth__cm_' (16 = first run, too strong; nc to pick 2-4)
    # surface (uniform until nc defines the material rules)
    metallic: float = 1.0
    roughness: float = 0.35
    # bake_high: real high-poly (Tripo HD) baked onto the low-poly (Tripo Smart Mesh)
    high_mesh: str = ''             # high-poly fbx/obj, already aligned to the low (tripo/prepare_pair.py)
    bake_frontal: float = 0.03      # max frontal / rear ray distance, relative to the bounding box
    bake_rear: float = 0.03
    # material (nc's method, branch naci_development 2026-12-05; the app's default material since 2026-12-06)
    smart_material: str = 'MenaProp Oxidized Silver'   # nc's material, saved in Painter as a smart material; '' = built-in
    smart_material_file: str = ''   # the same material as an .spsm file (shared drive / package): imported into the
                                    # project, so it works on computers whose Painter shelf does not have it
    material_layers: list = None    # 'material_custom': the layer recipe Claude wrote for this object (see there)
    id_map: str = ''                # colour-clustered ID PNG (app/idmap.py), set as the ID mesh map after baking
    # filled in while running
    normal_png: str = ''
    files: dict = dataclasses.field(default_factory=dict)
    variants: list = None           # for normal_variants(): list of dicts, see DEFAULT_VARIANTS
    # manual fix loop: open this .spp instead of creating a project; layer maps for designer_layer()
    project: str = ''
    layer_maps: dict = None


ANCHOR_NAME = 'basecolor_anchor'
GROUP_NAME = 'FakeHeight'


def _say(msg):
    log.info('[prop_fakebake] ' + msg)


# Painter keeps event callbacks as WEAK references: a callback that only lives in a local variable can be
# collected before it fires. Every callback we connect is also kept here.
_KEEP = []


def _connect(evt_type, fn):
    _KEEP.append(fn)
    event.DISPATCHER.connect(evt_type, fn)


# ---------------------------------------------------------------- read-back checks
# After every change the result is read back from Painter (or from disk) instead of being assumed.
# Each check goes to <out_dir>/checks.json; the first failed check stops the job with a clear message.
def _check(job, name, ok, detail=''):
    import json as _json
    rec = {'check': name, 'ok': bool(ok), 'detail': str(detail)[:300]}
    job.files.setdefault('checks', []).append(rec)
    try:
        with open(os.path.join(job.out_dir, 'checks.json'), 'w', encoding='utf-8') as f:
            _json.dump(job.files['checks'], f, ensure_ascii=False, indent=1)
    except OSError:
        pass
    _say('check %-28s %s %s' % (name, 'OK  ' if ok else 'FAIL', detail))
    if not ok:
        raise RuntimeError('check failed: %s (%s)' % (name, detail))


def _png_info(path):
    """(width, height, has_alpha) from a PNG header, or None. No image library needed."""
    import struct
    try:
        with open(path, 'rb') as f:
            head = f.read(33)
    except OSError:
        return None
    if head[:8] != b'\x89PNG\r\n\x1a\n' or head[12:16] != b'IHDR':
        return None
    w, h = struct.unpack('>II', head[16:24])
    return w, h, head[25] in (4, 6)          # colour types 4 and 6 carry alpha


def _check_files(job, files, size, label, need_alpha=()):
    _check(job, label + ': files written', len(files) > 0, '%d file(s)' % len(files))
    for f in files:
        info = _png_info(f)
        _check(job, label + ': ' + os.path.basename(f), info is not None and info[0] == size and info[1] == size,
               'expected %dx%d png, got %s' % (size, size, info))
        if any(tag in os.path.basename(f) for tag in need_alpha):
            _check(job, label + ': alpha in ' + os.path.basename(f), info[2], 'smoothness / opacity lives in alpha')


def _uniform(node, channel):
    try:
        src = node.get_source(channel)
        c = src.get_color()
        # Painter hands the colour back in the channel's working space (linear); we set it as sRGB, so compare in sRGB.
        from substance_painter.colormanagement import GenericColorSpace
        vals = c.convert(GenericColorSpace.sRGB) if getattr(c, 'color_space', None) is not None else c.value_raw
        return tuple(round(v, 3) for v in vals[:3])
    except Exception as e:  # noqa: BLE001
        return 'unreadable: %s' % e


def _version_check():
    try:
        import substance_painter.application as app
        v = app.version_info()
    except Exception:  # noqa: BLE001  version_info is missing in some builds
        v = None
    _say('Painter version %s (tested %s)' % (v, TESTED_VERSION))
    if v and tuple(v[:2]) != TESTED_VERSION[:2]:
        _say('WARNING: untested Painter version, check the VERIFY lines and the logged baker keys')


def _find(name, kind='filter'):
    """Shelf resource by its exact UI name (version-proof: tries a few query forms, then filters by gui_name).
    kind: 'filter', 'smartmask', 'smartmaterial' (the u: token of the shelf query)."""
    for q in ('u:%s %s' % (kind, name), name, 'u:' + kind):
        try:
            hits = resource.search(q)
        except Exception:  # noqa: BLE001
            hits = []
        exact = [h for h in hits if h.gui_name().lower() == name.lower()]
        if kind != 'filter':
            want = {'smartmask': resource.Usage.SMART_MASK, 'smartmaterial': resource.Usage.SMART_MATERIAL}[kind]
            exact = [h for h in exact if want in h.usages()]
        if exact:
            _say('%s %r found via %r: %s' % (kind, name, q, exact[0].identifier().url()))
            return exact[0].identifier()
    raise RuntimeError('shelf %s not found: %s' % (kind, name))


def _stack():
    sets = ts.all_texture_sets()
    if len(sets) != 1:
        _say('WARNING: %d texture sets; the draft only handles the first' % len(sets))
    return sets[0], sets[0].get_stack()


# ---------------------------------------------------------------- 1 setup
def setup(job: PropJob):
    _version_check()
    os.makedirs(job.out_dir, exist_ok=True)
    if project.is_open():
        raise RuntimeError('close the open project first (never touch an open project nc is working in)')
    settings = project.Settings(
        normal_map_format=project.NormalMapFormat.OpenGL,
        default_texture_resolution=2 ** job.work_size_log2,
        import_cameras=False)
    project.create(mesh_file_path=job.mesh, settings=settings)


def setup_layers(job: PropJob):
    """Second half of setup: call after event.ProjectEditionEntered (texture sets exist only then)."""
    tset, stack = _stack()

    tex = resource.import_project_resource(job.basecolor, resource.Usage.TEXTURE).identifier()
    fill = ls.insert_fill(ls.InsertPosition.from_textureset_stack(stack))
    fill.set_name('Tripo_BaseColor')
    fill.active_channels = {ts.ChannelType.BaseColor}
    fill.set_source(ts.ChannelType.BaseColor, tex)
    ls.insert_anchor_point_effect(ls.InsertPosition.inside_node(fill, ls.NodeStack.Content), ANCHOR_NAME)
    src = fill.get_source(ts.ChannelType.BaseColor)
    _check(job, 'base colour is the Tripo bitmap', type(src).__name__ == 'SourceBitmap', type(src).__name__)
    _check(job, 'anchor exists', any(isinstance(e, ls.AnchorPointEffectNode) and e.get_name() == ANCHOR_NAME
                                      for e in fill.content_effects()), ANCHOR_NAME)
    _say('setup done: %s' % tset.name())


def _anchor(stack):
    for node in ls.get_root_layer_nodes(stack):
        for eff in getattr(node, 'content_effects', lambda: [])():
            if isinstance(eff, ls.AnchorPointEffectNode) and eff.get_name() == ANCHOR_NAME:
                return eff
    raise RuntimeError('anchor not found, run setup first')


# ---------------------------------------------------------------- 2 shape
def shape(job: PropJob):
    tset, stack = _stack()
    anchor = _anchor(stack)
    group = ls.insert_group(ls.InsertPosition.from_textureset_stack(stack))
    group.set_name(GROUP_NAME)

    h = ls.insert_fill(ls.InsertPosition.inside_node(group, ls.NodeStack.Substack))
    h.set_name('Height_from_BaseColor')
    h.active_channels = {ts.ChannelType.Height}
    src = h.set_source(ts.ChannelType.Height, anchor)       # SourceReference to the base colour
    src.referenced_channel = ts.ChannelType.BaseColor

    lv = ls.insert_levels_effect(ls.InsertPosition.inside_node(h, ls.NodeStack.Content))
    lv.affected_channel = ts.ChannelType.Height
    lv.set_parameters(LevelsParamsMono(input_min=job.height_in_min, input_max=job.height_in_max,
                                       gamma=job.height_gamma))

    blur = ls.insert_filter_effect(ls.InsertPosition.above_node(lv), _find(QUERY_BLUR))
    blur.get_source().set_parameters({'intensity': job.blur_intensity})   # param name seen in the .spp

    # Mask: white, so nc (or later an auto rule) can paint areas out, like the hand-edited mask on the compass.
    h.add_mask(ls.MaskBackground.White)

    hn = ls.insert_filter_effect(ls.InsertPosition.inside_node(h, ls.NodeStack.Content), _find(QUERY_HEIGHT_TO_NORMAL))
    hn.active_channels = {ts.ChannelType.Normal}   # VERIFY: the compass had it as the top effect of the group
    # Strength knob = Height_Depth__cm_ (filter default 16 over a 300 cm surface was far too strong, nc 2026-12-05).
    # 'intensity' is ignored while switch_world_unit = 1.
    hn.get_source().set_parameters({'Height_Depth__cm_': job.height_depth})
    got = hn.get_source().get_parameters().get('Height_Depth__cm_')
    _check(job, 'normal depth set', got is not None and abs(float(got) - job.height_depth) < 1e-3, 'Height_Depth__cm_=%s' % got)
    _check(job, 'height comes from base colour', type(h.get_source(ts.ChannelType.Height)).__name__ == 'SourceReference',
           type(h.get_source(ts.ChannelType.Height)).__name__)
    _say('shape done; tune levels/blur, paint the mask if needed, then normal_pass()')


# ---------------------------------------------------------------- 3 normal
def _export(job, maps, size_log2, suffix):
    tset, stack = _stack()
    cfg = {
        'exportPath': job.out_dir,
        'exportShaderParams': False,
        'defaultExportPreset': 'prop_preset_' + suffix,
        'exportPresets': [{'name': 'prop_preset_' + suffix, 'maps': maps}],
        'exportList': [{'rootPath': tset.name()}],
        'exportParameters': [{'parameters': {'fileFormat': 'png', 'bitDepth': '8', 'dithering': True,
                                             'sizeLog2': size_log2, 'paddingAlgorithm': 'infinite',
                                             'dilationDistance': 16}}],
    }
    res = export.export_project_textures(cfg)
    files = [f for lst in res.textures.values() for f in lst]
    _say('exported %s: %s' % (suffix, files))
    return files


def _map(file_name, channels):
    return {'fileName': file_name, 'channels': channels}


def _ch(dest, src_type, src_name, src_ch='R'):
    return {'destChannel': dest, 'srcChannel': src_ch, 'srcMapType': src_type, 'srcMapName': src_name}


def normal_pass(job: PropJob):
    files = _export(job, [_map(job.name + '_FakeNormal', [
        _ch('R', 'virtualMap', NORMAL_VIRTUAL, 'R'),
        _ch('G', 'virtualMap', NORMAL_VIRTUAL, 'G'),
        _ch('B', 'virtualMap', NORMAL_VIRTUAL, 'B')])], job.work_size_log2, 'fakenormal')
    job.normal_png = files[0]
    tset, _ = _stack()
    nid = resource.import_project_resource(job.normal_png, resource.Usage.TEXTURE).identifier()
    tset.set_mesh_map_resource(ts.MeshMapUsage.Normal, nid)
    _check_files(job, files, 2 ** job.work_size_log2, 'fake normal')
    _check(job, 'normal mesh map assigned', tset.get_mesh_map_resource(ts.MeshMapUsage.Normal) is not None,
           tset.get_mesh_map_resource(ts.MeshMapUsage.Normal))
    _say('fake normal set as the Normal mesh map')


# ---------------------------------------------------------------- 3b normal strength variants (tuning)
# nc 2026-12-05: first normal was exaggerated. One run exports several strengths so nc can pick.
# keys: name, h2n (Height To Normal filter on/off), h2n_params (dict of its real parameters), opacity (Height channel opacity of the fill, 0-1),
#       blur (Blur filter intensity), in_min / in_max (levels on the height)
DEFAULT_VARIANTS = [
    {'name': 'a_first_run', 'h2n': True, 'opacity': 1.0, 'blur': 0.6, 'in_min': 0.05, 'in_max': 0.85},
    {'name': 'b_no_h2n', 'h2n': False, 'opacity': 1.0, 'blur': 0.6, 'in_min': 0.0, 'in_max': 1.0},
    {'name': 'c_half', 'h2n': False, 'opacity': 0.5, 'blur': 0.6, 'in_min': 0.0, 'in_max': 1.0},
    {'name': 'd_quarter', 'h2n': False, 'opacity': 0.25, 'blur': 0.6, 'in_min': 0.0, 'in_max': 1.0},
    {'name': 'e_quarter_soft', 'h2n': False, 'opacity': 0.25, 'blur': 1.5, 'in_min': 0.0, 'in_max': 1.0},
]


def _shape_nodes(stack):
    for node in ls.get_root_layer_nodes(stack):
        if node.get_name() == GROUP_NAME:
            fill = node.sub_layers()[0]
            lv = blur = hn = None
            for eff in fill.content_effects():
                if isinstance(eff, ls.LevelsEffectNode):
                    lv = eff
                elif isinstance(eff, ls.FilterEffectNode):
                    url = eff.get_source().resource_id.url()
                    if 'height_to_normal' in url:
                        hn = eff
                    elif 'blur' in url:
                        blur = eff
            return fill, lv, blur, hn
    raise RuntimeError('FakeHeight group not found, run shape first')


def normal_variants(job: PropJob):
    _, stack = _stack()
    fill, lv, blur, hn = _shape_nodes(stack)
    _say('variant nodes: levels=%s blur=%s h2n=%s' % (bool(lv), bool(blur), bool(hn)))
    job.files['variants'] = []
    try:   # log the real parameter names/values (the 'intensity' key had no effect on Height To Normal, 2026-12-05)
        _say('h2n params: %s' % hn.get_source().get_parameters())
        _say('blur params: %s' % blur.get_source().get_parameters())
    except Exception as e:  # noqa: BLE001
        _say('could not read filter params: %s' % e)
    for v in (job.variants or DEFAULT_VARIANTS):
        hn.set_visible(bool(v.get('h2n', False)))
        if 'h2n_params' in v:      # exact filter parameter names, see the logged 'h2n params'
            hn.get_source().set_parameters(dict(v['h2n_params']))
        fill.set_opacity(float(v.get('opacity', 1.0)), ts.ChannelType.Height)
        blur.get_source().set_parameters({'intensity': float(v.get('blur', job.blur_intensity))})
        lv.set_parameters(LevelsParamsMono(input_min=float(v.get('in_min', 0.0)), input_max=float(v.get('in_max', 1.0)),
                                           gamma=job.height_gamma))
        files = _export(job, [_map('%s_FakeNormal_%s' % (job.name, v['name']), [
            _ch('R', 'virtualMap', NORMAL_VIRTUAL, 'R'),
            _ch('G', 'virtualMap', NORMAL_VIRTUAL, 'G'),
            _ch('B', 'virtualMap', NORMAL_VIRTUAL, 'B')])], job.work_size_log2, 'var_' + v['name'])
        job.files['variants'] += files
        _say('variant %s -> %s' % (v, files))


def _apply_id_map(job: PropJob, tset):
    """Import the colour-clustered ID PNG and assign it as the ID mesh map. Reported via _check; never stops the run."""
    path = job.id_map or os.path.join(job.out_dir, job.name + '_id.png')
    if not (path and os.path.isfile(path)):
        return
    try:
        rid = resource.import_project_resource(path, resource.Usage.TEXTURE).identifier()
        tset.set_mesh_map_resource(ts.MeshMapUsage.ID, rid)
        got = tset.get_mesh_map_resource(ts.MeshMapUsage.ID)
        _check(job, 'id mesh map assigned', got is not None, got or path)
        _say('ID map set as the ID mesh map: %s' % path)
    except Exception as e:  # noqa: BLE001  report failure, never stop the run
        if not str(e).startswith('check failed:'):
            try:
                _check(job, 'id mesh map assigned', False, str(e)[:200])
            except RuntimeError:
                pass


# ---------------------------------------------------------------- 4 bake
def bake(job: PropJob, on_done=None):
    tset, stack = _stack()
    for node in ls.get_root_layer_nodes(stack):
        if node.get_name() == GROUP_NAME:
            node.set_visible(False)      # the detail is in the normal mesh map now; avoid doubling it

    p = baking.BakingParameters.from_texture_set(tset)
    common = p.common()
    _say('baker common keys: %s' % sorted(common.keys()))   # logged so a new Painter version shows renamed keys
    values = {common[OUTPUT_SIZE_KEY]: (job.work_size_log2, job.work_size_log2)}
    key = next((k for k in LOW_AS_HIGH_KEYS if k in common), None)
    if key:
        values[common[key]] = True
    else:
        _say('WARNING: no low-as-high key found; set "Use Low Poly Mesh as High Poly" by hand')
    baking.BakingParameters.set(values)

    # nc's compass settings: everything except Normal (stays the imported one), Height, Bent normals, Opacity
    usages = [ts.MeshMapUsage.WorldSpaceNormal, ts.MeshMapUsage.ID, ts.MeshMapUsage.AO,
              ts.MeshMapUsage.Curvature, ts.MeshMapUsage.Position, ts.MeshMapUsage.Thickness]
    p.set_textureset_enabled(True)
    p.set_enabled_bakers(usages)
    p.set_curvature_method(baking.CurvatureMethod.FromNormalMap)            # VERIFY enum member name

    def _ended(evt):
        event.DISPATCHER.disconnect(event.BakingProcessEnded, _ended)
        status = str(getattr(evt, 'status', evt))
        _say('bake ended: %s' % status)
        _check(job, 'bake finished', 'Success' in status, status)
        missing = [u.name for u in usages if tset.get_mesh_map_resource(u) is None]
        _check(job, 'baked maps present', not missing, 'missing: %s' % missing if missing else '%d maps' % len(usages))
        _apply_id_map(job, tset)
        if on_done:
            on_done()

    _connect(event.BakingProcessEnded, _ended)
    baking.bake_async(tset)


# ---------------------------------------------------------------- 4b bake from a real high-poly
# 2026-12-05 (Metin): instead of the fake normal from the base colour, Tripo makes the same object twice
# (HD v3.5 = high, Smart Mesh P2 = low) and Painter bakes the high onto the low. The baked tangent normal becomes the
# Normal mesh map, so the Normal_OpenGL export carries the high-poly detail; AO / curvature / thickness read the high too.
HIPOLY_KEYS = ('HipolyMesh', 'HighPolyMesh', 'HighDefinitionMeshes')            # VERIFY: logged every run
FRONTAL_KEYS = ('MaxFrontalDistance', 'FrontalDistance')
REAR_KEYS = ('MaxRearDistance', 'RearDistance')
RELATIVE_KEYS = ('RelativeToBoundingBox', 'Relative')


def _pick(common, keys):
    return next((k for k in keys if k in common), None)


def _prop_value(prop):
    try:
        return prop.value()
    except Exception as e:  # noqa: BLE001
        return 'unreadable: %s' % e


def bake_high(job: PropJob, on_done=None):
    if not job.high_mesh or not os.path.isfile(job.high_mesh):
        raise RuntimeError('bake_high needs high_mesh (the aligned high-poly fbx)')
    tset, _ = _stack()
    p = baking.BakingParameters.from_texture_set(tset)
    common = p.common()
    _say('baker common keys: %s' % sorted(common.keys()))
    hk, fk, rk, relk = (_pick(common, k) for k in (HIPOLY_KEYS, FRONTAL_KEYS, REAR_KEYS, RELATIVE_KEYS))
    _check(job, 'baker has a high-poly setting', hk is not None, 'keys tried %s' % (HIPOLY_KEYS,))
    url = 'file:///' + os.path.abspath(job.high_mesh).replace('\\', '/')
    values = {common[OUTPUT_SIZE_KEY]: (job.work_size_log2, job.work_size_log2), common[hk]: url}
    lk = _pick(common, LOW_AS_HIGH_KEYS)
    if lk:
        values[common[lk]] = False
    if relk:
        values[common[relk]] = True
    if fk:
        values[common[fk]] = float(job.bake_frontal)
    if rk:
        values[common[rk]] = float(job.bake_rear)
    baking.BakingParameters.set(values)
    p = baking.BakingParameters.from_texture_set(tset)
    common = p.common()
    got = str(_prop_value(common[hk]))
    _say('baker settings now: %s' % {k: _prop_value(common[k]) for k in (hk, fk, rk, relk, lk) if k})
    _check(job, 'high-poly set for the bake', os.path.basename(job.high_mesh).lower() in got.lower(), got)
    if lk:
        _check(job, 'low-as-high is off', _prop_value(common[lk]) is False, _prop_value(common[lk]))

    usages = [ts.MeshMapUsage.Normal, ts.MeshMapUsage.WorldSpaceNormal, ts.MeshMapUsage.ID, ts.MeshMapUsage.AO,
              ts.MeshMapUsage.Curvature, ts.MeshMapUsage.Position, ts.MeshMapUsage.Thickness]
    p.set_textureset_enabled(True)
    p.set_enabled_bakers(usages)
    method = getattr(baking.CurvatureMethod, 'FromMesh', None)
    if method is not None:
        p.set_curvature_method(method)                 # real geometry now, not the normal map

    def _ended(evt):
        event.DISPATCHER.disconnect(event.BakingProcessEnded, _ended)
        status = str(getattr(evt, 'status', evt))
        _say('bake ended: %s' % status)
        _check(job, 'bake finished', 'Success' in status, status)
        missing = [u.name for u in usages if tset.get_mesh_map_resource(u) is None]
        _check(job, 'baked maps present', not missing, 'missing: %s' % missing if missing else '%d maps' % len(usages))
        _apply_id_map(job, tset)
        if on_done:
            on_done()

    _connect(event.BakingProcessEnded, _ended)
    baking.bake_async(tset)


# ---------------------------------------------------------------- export the baked mesh maps (for the Designer material)
# 2026-12-05: the material is made in Substance Designer from masks (cavity, edges, ...), so Painter only bakes and
# hands over the maps. Grey maps are written as single-channel PNGs, the normal as OpenGL RGB.
MESHMAPS = [  # file suffix, Painter mesh map name, grey?
    ('AO', 'ambient_occlusion', True),
    ('Curvature', 'curvature', True),
    ('Thickness', 'thickness', True),
    ('Position', 'position', False),
    ('WorldNormal', 'world_space_normals', False),
]


def export_meshmaps(job: PropJob):
    maps = []
    for suffix, src, grey in MESHMAPS:
        if grey:
            maps.append(_map('%s_%s' % (job.name, suffix), [_ch('L', 'meshMap', src, 'L')]))
        else:
            maps.append(_map('%s_%s' % (job.name, suffix), [_ch(c, 'meshMap', src, c) for c in 'RGB']))
    maps.append(_map(job.name + '_NormalGL', [_ch(c, 'virtualMap', NORMAL_VIRTUAL, c) for c in 'RGB']))
    files = _export(job, maps, job.size_log2 + 1 if job.size_log2 < 12 else job.size_log2, 'meshmaps')
    job.files['meshmaps'] = files
    names = sorted(os.path.basename(f) for f in files)
    want = [s for s, _, _ in MESHMAPS] + ['NormalGL']
    _check(job, 'mesh maps: all exported', all(any('_%s.' % w in n for n in names) for w in want), names)
    for f in files:
        info = _png_info(f)
        _check(job, 'mesh maps: ' + os.path.basename(f), info is not None and info[0] == info[1] and info[0] >= 512, info)
    spp = os.path.join(job.out_dir, job.name + '.spp')
    project.save_as(spp)
    _check(job, 'project saved', os.path.isfile(spp) and os.path.getsize(spp) > 0, spp)
    return files


# ---------------------------------------------------------------- stage registry (read by prop_job_hook.py)
# The hook only dispatches: which stages exist, which are asynchronous and how a job file maps to PropJob live here,
# so updating the repo is enough and the copy in Painter's startup folder rarely has to change.
STAGES = ('setup', 'shape', 'normal', 'normal_variants', 'bake', 'bake_high', 'surface', 'material_oxidized_silver',
          'export_unity', 'export_meshmaps', 'open_project', 'designer_layer', 'material_custom', 'shelf_list')
ASYNC_STAGES = ('bake', 'bake_high', 'open_project')   # called with on_done
STAGE_FUNCS = {'normal': 'normal_pass'}


def job_from_dict(d):
    j = PropJob(mesh=d['mesh'], basecolor=d.get('basecolor', ''), out_dir=d['out_dir'], name=d['name'],
                size_log2=int(d.get('size_log2', 10)), work_size_log2=int(d.get('work_size_log2', 11)),
                height_depth=float(d.get('height_depth', 4.0)), high_mesh=d.get('high_mesh', ''),
                bake_frontal=float(d.get('bake_frontal', 0.03)), bake_rear=float(d.get('bake_rear', 0.03)))
    j.variants = d.get('variants')
    j.project = str(d.get('project') or '')
    j.layer_maps = d.get('layer_maps') if isinstance(d.get('layer_maps'), dict) else None
    if 'smart_material' in d:
        j.smart_material = str(d.get('smart_material') or '')
    j.smart_material_file = str(d.get('smart_material_file') or '')
    j.id_map = str(d.get('id_map') or '')
    if isinstance(d.get('material_layers'), list):
        j.material_layers = d['material_layers'][:12]
    return j


# ---------------------------------------------------------------- the shelf and a material Claude wrote (2026-12-06)
def shelf_list(job: PropJob):
    """Names of the smart materials and smart masks on this Painter's shelf, into <out_dir>/shelf.json: the app gives
    them to Claude when it writes a material for an object."""
    out = {}
    for kind, usage in (('smart_materials', resource.Usage.SMART_MATERIAL), ('smart_masks', resource.Usage.SMART_MASK)):
        names = set()
        tok = 'u:' + ('smartmaterial' if kind == 'smart_materials' else 'smartmask')
        words = ('metal', 'steel', 'iron', 'gold', 'silver', 'copper', 'bronze', 'brass', 'chrome', 'aluminium', 'rust',
                 'wood', 'plastic', 'rubber', 'stone', 'rock', 'concrete', 'marble', 'paint', 'glass', 'ceramic', 'fabric',
                 'leather', 'skin', 'bone', 'gem', 'crystal', 'dirt', 'dust', 'moss', 'sand', 'edge', 'scratch', 'old',
                 'worn', 'damage', 'MenaProp', 'oxid', 'carbon', 'armor', 'gun', 'sci', 'car', 'tile', 'brick')
        # one search returns at most a page of hits (30 smart materials on 2026-12-06): ask by words and add them up
        for q in (tok,) + tuple('%s %s' % (tok, w) for w in words):
            try:
                for h in resource.search(q):
                    if usage in h.usages():
                        names.add(h.gui_name())
            except Exception as e:  # noqa: BLE001
                _say('shelf search %s failed: %s' % (q, e))
        out[kind] = sorted(names)
    import json as _json
    with open(os.path.join(job.out_dir, 'shelf.json'), 'w', encoding='utf-8') as f:
        _json.dump(out, f, ensure_ascii=False, indent=1)
    _check(job, 'shelf listed', bool(out.get('smart_masks')), '%d smart materials, %d smart masks' % (
        len(out.get('smart_materials') or []), len(out.get('smart_masks') or [])))


def material_custom(job: PropJob):
    """A layer recipe Claude wrote after looking at the object (app/material_agent.py), bottom to top above the base
    colour layer. Each layer: {name, smart_material} (a shelf smart material, its base colours bound to this model) or a
    fill: {name, color: [r, g, b] | "basecolor", metallic, roughness, opacity, mask: {smart_mask, invert} | null}.
    A smart mask or smart material that is not on this shelf skips that layer and fails a check (never silently)."""
    layers = job.material_layers or []
    if not layers:
        raise RuntimeError('material_custom: the job has no material_layers')
    tset, stack = _stack()
    anchor = _anchor(stack)
    chans = [ts.ChannelType.BaseColor, ts.ChannelType.Metallic, ts.ChannelType.Roughness]
    for n, L in enumerate(layers):
        name = ''.join(c if c.isalnum() or c in '_-' else '_' for c in str(L.get('name') or 'Layer_%d' % n))[:40]
        if L.get('smart_material'):
            try:
                rid = _find(str(L['smart_material']), 'smartmaterial')
            except RuntimeError as e:
                _check(job, 'layer %s: smart material %s' % (name, L['smart_material']), False, str(e))
                continue
            g = ls.insert_smart_material(ls.InsertPosition.from_textureset_stack(stack), rid)
            g.set_name(name)
            _bind_base_colour(job, stack, g)
            if isinstance(L.get('opacity'), (int, float)) and L['opacity'] < 1:
                for c in chans:
                    try:
                        g.set_opacity(float(L['opacity']), c)
                    except Exception:  # noqa: BLE001  groups without that channel
                        pass
            _check(job, 'layer %s: smart material %s' % (name, L['smart_material']), len(g.sub_layers()) > 0, '%d layer(s)' % len(g.sub_layers()))
            continue
        f = ls.insert_fill(ls.InsertPosition.from_textureset_stack(stack))
        f.set_name(name)
        f.active_channels = set(chans)
        col = L.get('color', 'basecolor')
        if col == 'basecolor':                       # this model's own base colour (the anchor), like nc's Basecolor2
            ref = f.set_source(ts.ChannelType.BaseColor, anchor)
            ref.referenced_channel = ts.ChannelType.BaseColor
        else:
            _set_color(f, ts.ChannelType.BaseColor, tuple(max(0.0, min(1.0, float(x))) for x in list(col)[:3]))
        _set_color(f, ts.ChannelType.Metallic, (max(0.0, min(1.0, float(L.get('metallic', 0)))),) * 3, colour=False)
        _set_color(f, ts.ChannelType.Roughness, (max(0.0, min(1.0, float(L.get('roughness', 0.5)))),) * 3, colour=False)
        m = L.get('mask') or None
        mask_desc = None
        if m and m.get('id_color') is not None:
            try:
                from substance_painter import colormanagement as cm
                rgb = [max(0, min(255, int(round(float(x))))) for x in list(m['id_color'])[:3]]
                if len(rgb) != 3:
                    raise ValueError('id_color must have 3 values')
                id_rid = tset.get_mesh_map_resource(ts.MeshMapUsage.ID)
                if id_rid is None:
                    raise RuntimeError('no ID mesh map on texture set')
                f.add_mask(ls.MaskBackground.Black)
                cs = ls.insert_color_selection_effect(ls.InsertPosition.inside_node(f, ls.NodeStack.Mask))
                params = cs.get_parameters()
                params.id_mask = id_rid
                params.output_value = 1.0
                params.hardness = 1.0
                params.tolerance = 0.05
                params.background_color = ls.ColorSelectionBackgroundColor.Black
                rgb01 = tuple(v / 255.0 for v in rgb)
                params.colors = [cm.Color(*rgb01, cm.GenericColorSpace.sRGB)]
                try:
                    cs.set_parameters(params)
                except ValueError:
                    params.colors = [cm.Color(*rgb01)]
                    cs.set_parameters(params)
                got = cs.get_parameters()
                _check(job, 'layer %s: id_color mask' % name, got.id_mask is not None and len(got.colors) == 1,
                       'rgb=%s id_mask=%s' % (rgb, got.id_mask))
                mask_desc = 'id_color %s' % rgb
            except Exception as e:  # noqa: BLE001  never leave an unmasked layer on the whole object
                try:
                    ls.delete_node(f)
                except Exception:  # noqa: BLE001
                    pass
                if not str(e).startswith('check failed:'):
                    try:
                        _check(job, 'layer %s: id_color mask' % name, False, str(e)[:200])
                    except RuntimeError:
                        pass
                continue
        elif m and m.get('smart_mask'):
            try:
                mid = _find(str(m['smart_mask']), 'smartmask')
                f.add_mask(ls.MaskBackground.Black)
                ls.insert_smart_mask(ls.InsertPosition.inside_node(f, ls.NodeStack.Mask), mid)
                if m.get('invert'):
                    ls.insert_filter_effect(ls.InsertPosition.inside_node(f, ls.NodeStack.Mask), _find('Invert', 'filter'))
                mask_desc = m.get('smart_mask')
            except Exception as e:  # noqa: BLE001  never leave an unmasked layer on the whole object
                try:
                    ls.delete_node(f)
                except Exception:  # noqa: BLE001
                    pass
                try:
                    _check(job, 'layer %s: mask %s' % (name, m.get('smart_mask')), False, str(e)[:200])
                except RuntimeError:
                    pass
                continue
        op = float(L.get('opacity', 1.0))
        if op < 1.0:
            for c in chans:
                f.set_opacity(max(0.0, op), c)
        _check(job, 'layer %s' % name, True, 'color %s, metallic %s, roughness %s, opacity %s, mask %s' % (
            col if col == 'basecolor' else [round(float(x), 3) for x in col], L.get('metallic', 0), L.get('roughness', 0.5),
            op, mask_desc))
    job.files['material'] = 'custom'


# ---------------------------------------------------------------- surface (placeholder until nc's material rules)
def surface(job: PropJob):
    _, stack = _stack()
    f = ls.insert_fill(ls.InsertPosition.from_textureset_stack(stack))
    f.set_name('Surface_MetalRough')
    f.active_channels = {ts.ChannelType.Metallic, ts.ChannelType.Roughness}
    _set_color(f, ts.ChannelType.Metallic, (job.metallic,) * 3, colour=False)
    _set_color(f, ts.ChannelType.Roughness, (job.roughness,) * 3, colour=False)
    # TODO (nc): part-based rules (dial = nacre, glass, letters = brass ...) via ID map or Tripo part list.


# ---------------------------------------------------------------- material: oxidized silver (smart masks)
# nc 2026-12-05: "oxidized silver with smart masks". Layers, bottom to top (all above the Tripo base colour):
#   Silver_Base     bright silver, metallic 1
#   Oxide_Cavities  dark tarnish in the recesses      smart mask "Dirt Cavities"  (reads baked AO / curvature)
#   Tarnish_Surface thin uneven darkening             smart mask "Oxydation", low opacity
#   Polished_Edges  brighter, smoother raised parts   smart mask "Edges Strong"   (reads baked curvature)
# Tarnish is a dark warm grey, never pure black (project rule: shading is never black).
OXIDIZED_SILVER = [
    # name, base colour, metallic, roughness, smart mask (None = no mask), layer opacity
    ('Silver_Base', (0.83, 0.83, 0.80), 1.0, 0.30, None, 1.0),
    ('Oxide_Cavities', (0.085, 0.075, 0.07), 0.80, 0.62, 'Dirt Cavities', 1.0),
    ('Tarnish_Surface', (0.20, 0.18, 0.16), 0.90, 0.50, 'Oxydation', 0.35),
    ('Polished_Edges', (0.93, 0.93, 0.91), 1.0, 0.16, 'Edges Strong', 0.8),
]


def _set_color(fill, channel, rgb, colour=True):
    """Uniform colour on a fill. Painter 12.2 refuses a Color without (or with a generic) colour space in a legacy
    colour-managed project ("Can't use a non legacy color space ..."), 11.x took any: try each form in turn."""
    from substance_painter import colormanagement as cm
    if colour:
        spaces = (None, cm.GenericColorSpace.sRGB, cm.LegacyColorSpace.sRGB)
    else:
        spaces = (None, cm.GenericColorSpace.Raw)
    errors = []
    for sp in spaces:
        try:
            fill.set_source(channel, cm.Color(*rgb, sp) if sp is not None else cm.Color(*rgb))
            return sp
        except ValueError as e:
            errors.append('%s: %s' % (sp, e))
    # Fallback (Painter 12.2, legacy colour management refuses every uniform colour): a tiny solid-colour PNG as the
    # fill's bitmap. Base colour bitmaps are read as sRGB, metallic / roughness as data: the same meaning as above.
    _say('uniform colour refused (%s); using a solid-colour bitmap' % ' | '.join(errors))
    png = _solid_png(rgb)
    rid = resource.import_project_resource(png, resource.Usage.TEXTURE).identifier()
    fill.set_source(channel, rid)
    return 'bitmap ' + os.path.basename(png)


_SOLID_DIR = None


def _solid_png(rgb):
    """4x4 PNG of one colour (0-1 floats), written with zlib only (no image library inside Painter)."""
    import struct, tempfile, zlib
    global _SOLID_DIR
    if _SOLID_DIR is None:
        _SOLID_DIR = tempfile.mkdtemp(prefix='prop_solids_')
    px = bytes(max(0, min(255, int(round(v * 255)))) for v in rgb[:3])
    path = os.path.join(_SOLID_DIR, 'solid_%02x%02x%02x.png' % tuple(px))
    if not os.path.isfile(path):
        raw = b''.join(b'\x00' + px * 4 for _ in range(4))

        def chunk(tag, data):
            return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
        with open(path, 'wb') as f:
            f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 4, 4, 8, 2, 0, 0, 0))
                    + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
    return path


def material_oxidized_silver(job: PropJob):
    """nc's method: his smart material "MenaProp Oxidized Silver" (an .spsm next to the job, or on the Painter shelf),
    with every base colour inside it bound to THIS model; without it the built-in oxidized silver layers below."""
    rid = None
    if job.smart_material_file and os.path.isfile(job.smart_material_file):
        try:
            rid = resource.import_project_resource(job.smart_material_file, resource.Usage.SMART_MATERIAL).identifier()
            _say('smart material imported from %s' % job.smart_material_file)
        except Exception as e:  # noqa: BLE001  fall back to the shelf, then to the built-in layers
            _say('smart material file could not be imported (%s)' % e)
    if rid is None and job.smart_material:
        try:
            rid = _find(job.smart_material, 'smartmaterial')
        except RuntimeError:
            _say('smart material %r not on the shelf: using the built-in oxidized silver layers' % job.smart_material)
    if rid is not None:
        _, stack = _stack()
        g = ls.insert_smart_material(ls.InsertPosition.from_textureset_stack(stack), rid)
        _check(job, 'smart material %s' % (job.smart_material or os.path.basename(job.smart_material_file)),
               isinstance(g, ls.GroupLayerNode) and len(g.sub_layers()) > 0, '%d layer(s)' % len(g.sub_layers()))
        _bind_base_colour(job, stack, g)
        job.files['material'] = 'smart'
        return
    _material_builtin(job)
    job.files['material'] = 'builtin'


def _walk(node):
    """Every layer and effect under node (layers, content effects, mask effects, sub layers)."""
    out = [node]
    for k in ('content_effects', 'mask_effects', 'sub_layers'):
        if hasattr(type(node), k):
            try:
                kids = getattr(node, k)()
            except Exception:  # noqa: BLE001
                kids = []
            for kid in kids:
                out += _walk(kid)
    return out


def _bind_base_colour(job: PropJob, stack, g):
    """nc 2026-12-05: base colour is the most important input and is used at the top of the material too. A smart
    material is saved from one model, so every base colour it uses is bound again to THIS model: references go to this
    model's anchor, bitmaps named *_basecolor become this model's base colour. Nothing of another model may remain."""
    anchor = _anchor(stack)
    own = None
    for node in ls.get_root_layer_nodes(stack):
        if node.get_name() == 'Tripo_BaseColor':
            own = node.get_source(ts.ChannelType.BaseColor)
    own_url = own.resource_id.url() if own is not None and hasattr(own, 'resource_id') else ''
    tex = own.resource_id if own_url else None
    refs = maps = 0
    foreign = []
    for n in _walk(g):
        try:
            chans = sorted(n.active_channels, key=lambda c: c.name)
        except Exception:  # noqa: BLE001
            chans = []
        slots = chans if chans else ([None] if hasattr(type(n), 'get_source') and not isinstance(n, (ls.FilterEffectNode, ls.GeneratorEffectNode)) else [])
        for ch in slots:
            try:
                src = n.get_source(ch)
            except Exception:  # noqa: BLE001
                continue
            kind = type(src).__name__
            try:
                if kind == 'SourceReference':
                    new = n.set_source(ch, anchor)
                    new.referenced_channel = ts.ChannelType.BaseColor
                    refs += 1
                elif kind == 'SourceBitmap' and '_basecolor' in src.resource_id.url():
                    if tex is None:
                        foreign.append(n.get_name())
                    else:
                        n.set_source(ch, tex)
                        maps += 1
            except Exception as e:  # noqa: BLE001  report it, the check below fails the job
                foreign.append('%s (%s)' % (n.get_name(), e))
    # a smart material that carries its own height layer replaces the pipeline's, or the height would double
    if any(x.get_name() == GROUP_NAME for x in g.sub_layers()):
        for node in ls.get_root_layer_nodes(stack):
            if node.get_name() == GROUP_NAME:
                ls.delete_node(node)
    left = []
    for n in _walk(g):
        try:  # active_channels raises on single-channel nodes ("Only valid in multi channel context")
            chans = list(n.active_channels) if hasattr(type(n), 'active_channels') else []
        except Exception:  # noqa: BLE001
            chans = [None] if hasattr(type(n), 'get_source') else []
        for ch in chans:
            try:
                src = n.get_source(ch)
            except Exception:  # noqa: BLE001
                continue
            if type(src).__name__ == 'SourceBitmap' and '_basecolor' in src.resource_id.url() and src.resource_id.url() != own_url:
                left.append(n.get_name())
    _check(job, "material uses this model's base colour", not foreign and not left,
           '%d reference(s) and %d base colour bitmap(s) bound to this model; foreign: %s' % (refs, maps, foreign + left))


def _material_builtin(job: PropJob):
    """nc's built-in oxidized silver layers (used when his smart material is not available)."""
    _, stack = _stack()
    chans = [ts.ChannelType.BaseColor, ts.ChannelType.Metallic, ts.ChannelType.Roughness]
    for name, col, metal, rough, mask, opacity in OXIDIZED_SILVER:
        f = ls.insert_fill(ls.InsertPosition.from_textureset_stack(stack))     # inserted on top
        f.set_name(name)
        f.active_channels = set(chans)
        sp = _set_color(f, ts.ChannelType.BaseColor, col)
        _set_color(f, ts.ChannelType.Metallic, (metal,) * 3, colour=False)
        _set_color(f, ts.ChannelType.Roughness, (rough,) * 3, colour=False)
        _say('colour space used for %s: %s' % (name, sp))
        if mask:
            f.add_mask(ls.MaskBackground.Black)
            ls.insert_smart_mask(ls.InsertPosition.inside_node(f, ls.NodeStack.Mask), _find(mask, 'smartmask'))
        if opacity < 1.0:
            for c in chans:
                f.set_opacity(opacity, c)
        if str(sp).startswith('bitmap'):
            src = f.get_source(ts.ChannelType.BaseColor)
            _check(job, 'material %s colour' % name, type(src).__name__ == 'SourceBitmap', '%s (%s)' % (sp, type(src).__name__))
        else:
            got = _uniform(f, ts.ChannelType.BaseColor)
            _check(job, 'material %s colour' % name, isinstance(got, tuple) and all(abs(a - b) < 0.02 for a, b in zip(got, col)),
                   'set %s, read %s' % (col, got))
        if mask:
            _check(job, 'material %s mask' % name, f.has_mask() and len(f.mask_effects()) > 0, '%d mask effect(s)' % len(f.mask_effects()))
        _say('material layer %s (mask %s)' % (name, mask))


# ---------------------------------------------------------------- manual fix loop (2026-12-05)
# The user paints a copy of the bake project by hand; these stages open such a project instead of creating one (an
# asynchronous stage, so the installed prop_job_hook.py needs no change) and put the Designer material on it as a layer.
def open_project(job: PropJob, on_done=None):
    _version_check()
    p = job.project
    if not (p and p.lower().endswith('.spp') and os.path.isfile(p)):
        raise RuntimeError('project to open missing or not an .spp: %s' % p)
    if project.is_open():
        raise RuntimeError('a project is already open; the job never touches it')

    def _entered(_e):
        event.DISPATCHER.disconnect(event.ProjectEditionEntered, _entered)
        _say('project opened: %s' % p)
        if on_done:
            on_done()
    _connect(event.ProjectEditionEntered, _entered)
    project.open(p)


def designer_layer(job: PropJob):
    """The Designer material (base colour, metallic, roughness at work size) as one fill layer on top of the stack:
    the bake project only holds the Tripo colour, and hand-painting must start from the look the app made."""
    m = job.layer_maps or {}
    _, stack = _stack()
    chans = {'basecolor': ts.ChannelType.BaseColor, 'metallic': ts.ChannelType.Metallic,
             'roughness': ts.ChannelType.Roughness}
    for k, ch in chans.items():
        p = str(m.get(k) or '')
        if not (p.lower().endswith('.png') and os.path.isfile(p)):
            raise RuntimeError('designer layer: %s map missing: %s' % (k, p))
        if not stack.has_channel(ch):
            stack.add_channel(ch, ts.ChannelFormat.L8 if k != 'basecolor' else ts.ChannelFormat.sRGB8)
    f = ls.insert_fill(ls.InsertPosition.from_textureset_stack(stack))
    f.set_name('Designer_Material')
    f.active_channels = set(chans.values())
    for k, ch in chans.items():
        f.set_source(ch, resource.import_project_resource(m[k], resource.Usage.TEXTURE).identifier())
        _check(job, 'designer layer: %s' % k, type(f.get_source(ch)).__name__ == 'SourceBitmap', type(f.get_source(ch)).__name__)


# ---------------------------------------------------------------- 5 export for Unity URP
def export_unity(job: PropJob):
    maps = [
        _map(job.name + '_AlbedoTransparency', [
            _ch('R', 'documentMap', 'basecolor', 'R'), _ch('G', 'documentMap', 'basecolor', 'G'),
            _ch('B', 'documentMap', 'basecolor', 'B'), _ch('A', 'documentMap', 'opacity', 'L')]),
        _map(job.name + '_MetallicSmoothness', [
            _ch('R', 'documentMap', 'metallic', 'L'), _ch('G', 'documentMap', 'metallic', 'L'),
            _ch('B', 'documentMap', 'metallic', 'L'), _ch('A', 'virtualMap', GLOSS_VIRTUAL, 'L')]),
        _map(job.name + '_Normal', [
            _ch('R', 'virtualMap', NORMAL_VIRTUAL, 'R'), _ch('G', 'virtualMap', NORMAL_VIRTUAL, 'G'),
            _ch('B', 'virtualMap', NORMAL_VIRTUAL, 'B')]),
    ]
    job.files['unity'] = _export(job, maps, job.size_log2, 'unity')
    _check_files(job, job.files['unity'], 2 ** job.size_log2, 'unity export', need_alpha=('MetallicSmoothness',))
    names = sorted(os.path.basename(f) for f in job.files['unity'])
    _check(job, 'unity export: all three maps', all(any(t in n for n in names) for t in ('AlbedoTransparency', 'MetallicSmoothness', '_Normal')), names)
    spp = os.path.join(job.out_dir, job.name + '.spp')
    project.save_as(spp)
    _check(job, 'project saved', os.path.isfile(spp) and os.path.getsize(spp) > 0, spp)
    return job.files['unity']


# ---------------------------------------------------------------- all at once
def run_all(job: PropJob):
    """Whole chain without stops (Python console). The unattended runner is prop_job_hook.py."""
    def _after_bake():
        surface(job)
        export_unity(job)
        _say('DONE %s -> %s' % (job.name, job.out_dir))

    def _go(_e):
        event.DISPATCHER.disconnect(event.ProjectEditionEntered, _go)
        setup_layers(job)
        shape(job)
        normal_pass(job)
        bake(job, on_done=_after_bake)

    _connect(event.ProjectEditionEntered, _go)
    setup(job)
