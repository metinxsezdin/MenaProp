"""Builds the MenaProp prop material in Substance 3D Designer through the Designer MCP (3d-skills-mcp), 2026-12-05.

    <Substance_MCP>/.venv/Scripts/python.exe designer/build_prop_material.py
        (Designer must run hidden first: 3d-skills-mcp/packages/designer/tools/hidden_designer.py start)

Writes designer/prop_material.sbs (editable) and designer/prop_material.sbsar (what run_prop.py renders per prop).

The material keeps the Tripo base colour and builds everything else from masks of the maps Painter bakes from the HD:
  inputs   basecolor (Tripo colour baked onto the low), ao, curvature (0.5 flat, white convex, black concave)
  masks    nonmetal = bright parts of the base colour (pearl, enamel, paper); metal = the rest
           cavity   = dark AO  max  concave curvature (blurred a little)
           edges    = convex curvature
  base     metal parts lifted towards silver, oxide (dark warm grey, never black) in metal cavities,
           polished brighter edges on metal; non-metal parts keep the Tripo colour
  rough    metal 0.30, non-metal 0.22, oxide 0.68, polished edges 0.14
  metallic metal mask, oxide 0.6
Values are first guesses: tune them here and rebuild.
"""
import json
import os
import sys

TOOLS = os.environ.get('DESIGNER_MCP_TOOLS', r'C:\Users\Ecembik\Desktop\3d-skills-mcp\packages\designer\tools')
sys.path.insert(0, TOOLS)
from mcp_call import Client, endpoint  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SBS = os.path.join(HERE, 'prop_material.sbs')
SBSAR = os.path.join(HERE, 'prop_material.sbsar')

C = Client(endpoint())
if C.call('load_skill', {'skill_name': 'designer-session'}).get('isError'):
    raise SystemExit('load_skill designer-session failed')


def call(tool, **args):
    res = C.call(tool, args)
    body = res.get('structuredContent') or {'content': [c.get('text') for c in res.get('content', [])]}
    if res.get('isError') or body.get('success') is False:
        raise SystemExit('%s %s failed: %s' % (tool, json.dumps(args)[:300], json.dumps(body, ensure_ascii=False)[:1200]))
    return body.get('context', body)


def node(kind, label, x, y, **params):
    ctx = call('create_node', type_url='sbs::compositing::' + kind, node_id=label, position=[x, y])
    nid = ctx.get('node_id') or ctx.get('native_node_id') or ctx.get('id')
    for p, (vt, v) in params.items():
        call('set_parameter', node_id=nid, parameter=p, value_type=vt, value=v)
    return nid


def link(src, dst, port):
    call('connect_nodes', source_node=src, source_property='unique_filter_output', target_node=dst, target_property=port)


def levels(src, label, x, y, inlow, inhigh, outlow=0.0, outhigh=1.0):
    n = node('levels', label, x, y, levelinlow=('float4', [inlow] * 4), levelinhigh=('float4', [inhigh] * 4),
             leveloutlow=('float4', [outlow] * 4), levelouthigh=('float4', [outhigh] * 4))
    link(src, n, 'input1')
    return n


def blend(source, destination, label, x, y, mode=0, opacity=None, mult=1.0):
    n = node('blend', label, x, y, blendingmode=('int', mode), opacitymult=('float', mult))
    link(source, n, 'source')
    link(destination, n, 'destination')
    if opacity:
        link(opacity, n, 'opacity')
    return n


def uniform(label, x, y, rgb=None, grey=None):
    if grey is not None:
        return node('uniform', label, x, y, colorswitch=('bool', False), outputcolor=('colorrgba', [grey, grey, grey, 1.0]))
    return node('uniform', label, x, y, colorswitch=('bool', True), outputcolor=('colorrgba', list(rgb) + [1.0]))


def expose(nid, parameter, exposed_id):
    call('expose_parameter', node_id=nid, parameter=parameter, exposed_id=exposed_id)
    PARAMS.append(exposed_id)


def value(label, x, y, exposed_id, rgb=None, grey=None):
    """A uniform colour / grey that sbsrender can change per prop. Colour inputs cannot be exposed through the MCP
    (no variable reader), so: white uniform -> levels, and the levels' output-high (float4) is the exposed value."""
    white = uniform(label + '_white', x - 150, y, rgb=(1.0, 1.0, 1.0)) if rgb else uniform(label + '_white', x - 150, y, grey=1.0)
    v = list(rgb) + [1.0] if rgb else [grey] * 4
    n = levels(white, label, x, y, 0.0, 1.0, 0.0, 1.0)
    call('set_parameter', node_id=n, parameter='levelouthigh', value_type='float4', value=v)
    expose(n, 'levelouthigh', exposed_id)
    return n


PARAMS = []


def output(src, name, usage, channels, space, x, y):
    ctx = call('add_output', output_id=name, position=[x, y])
    nid = ctx.get('node_id') or ctx.get('native_node_id') or ctx.get('id')
    call('set_output_usage', node_id=nid, usage=usage, channels=channels, color_space=space)
    call('connect_nodes', source_node=src, source_property='unique_filter_output', target_node=nid,
         target_property='inputNodeOutput')
    return nid


COPY, MULTIPLY, MAX = 0, 3, 5
call('create_graph', graph_id='PropMaterial', open_in_editor=True)

# inputs (per prop, set by sbsrender --set-entry)
bc = node('input_color', 'basecolor', 0, 0)
ao = node('input_grayscale', 'ao', 0, 300)
cv = node('input_grayscale', 'curvature', 0, 500)

# masks
lum = node('grayscaleconversion', 'luminance', 200, 0, channelsweights=('float4', [0.299, 0.587, 0.114, 0.0]))
link(bc, lum, 'input1')
nonmetal = levels(lum, 'nonmetal_mask', 400, 0, 0.70, 0.82)
expose(nonmetal, 'levelinlow', 'nonmetal_low')          # base colour brighter than this starts to be non-metal
expose(nonmetal, 'levelinhigh', 'nonmetal_high')        # ... and is fully non-metal above this
metal = levels(nonmetal, 'metal_mask', 600, 0, 0.0, 1.0, 1.0, 0.0)
cav_ao = levels(ao, 'cavity_ao', 200, 300, 0.45, 0.95, 1.0, 0.0)
expose(cav_ao, 'levelinhigh', 'cavity_reach')           # higher = oxide reaches further out of the recesses
concave = levels(cv, 'concave', 200, 500, 0.30, 0.50, 1.0, 0.0)
cav_raw = blend(cav_ao, concave, 'cavity_raw', 400, 400, MAX)
cavity = node('blur', 'cavity_mask', 600, 400, intensity=('float', 0.6))
link(cav_raw, cavity, 'input1')
edges = levels(cv, 'edges_mask', 400, 600, 0.55, 0.75)
expose(edges, 'levelinlow', 'edge_low')                 # lower = more of the raised parts count as edges
cav_metal = blend(cavity, metal, 'cavity_on_metal', 800, 300, MULTIPLY)
edge_metal = blend(edges, metal, 'edges_on_metal', 800, 600, MULTIPLY)

# base colour
silver = levels(bc, 'silver_lift', 400, -200, 0.15, 0.75, 0.45, 0.95)
expose(silver, 'levelouthigh', 'silver_bright')         # brightness of the metal (silver) parts
bc1 = blend(silver, bc, 'metal_to_silver', 1000, -100, COPY, metal)
expose(bc1, 'opacitymult', 'silver_amount')             # 0 = keep the Tripo colour on metal, 1 = full silver
oxide = value('oxide_colour', 1000, 100, 'oxide_color', rgb=(0.11, 0.095, 0.08))
bc2 = blend(oxide, bc1, 'oxide_in_cavities', 1200, 0, COPY, cav_metal, 0.85)
expose(bc2, 'opacitymult', 'oxide_amount')
polish = value('polished_colour', 1200, 200, 'polish_color', rgb=(0.96, 0.96, 0.94))
bc3 = blend(polish, bc2, 'polished_edges', 1400, 100, COPY, edge_metal, 0.5)
expose(bc3, 'opacitymult', 'polish_amount')
output(bc3, 'basecolor', 'baseColor', 'RGB', 'sRGB', 1700, 100)

# roughness
r_metal = value('rough_metal', 1000, 800, 'rough_metal', grey=0.30)
r_nonmetal = value('rough_nonmetal', 1000, 950, 'rough_nonmetal', grey=0.22)
r1 = blend(r_nonmetal, r_metal, 'rough_base', 1200, 850, COPY, nonmetal)
r_ox = value('rough_oxide', 1200, 1000, 'rough_oxide', grey=0.68)
r2 = blend(r_ox, r1, 'rough_oxide_mix', 1400, 900, COPY, cav_metal, 0.9)
r_pol = value('rough_polished', 1400, 1050, 'rough_polish', grey=0.14)
r3 = blend(r_pol, r2, 'rough_edges_mix', 1600, 950, COPY, edge_metal, 0.7)
output(r3, 'roughness', 'roughness', 'L', 'Raw', 1800, 950)

# metallic
m_ox = value('metal_oxide', 1000, 1250, 'metal_oxide', grey=0.6)
m1 = blend(m_ox, metal, 'metallic_mix', 1200, 1200, COPY, cav_metal, 0.8)
output(m1, 'metallic', 'metallic', 'L', 'Raw', 1500, 1200)
print('exposed parameters:', ', '.join(PARAMS))

state = call('export_graph_state', include_parameters=False)
print('graph nodes:', len(state.get('nodes', [])) if isinstance(state.get('nodes'), list) else state.get('node_count'))
for p in (SBS, SBSAR):
    if os.path.exists(p):
        os.remove(p)
call('save_package_as', path=SBS.replace('\\', '/'))
call('export_sbsar', path=SBSAR.replace('\\', '/'))
print('saved', SBS, os.path.getsize(SBS), 'and', SBSAR, os.path.getsize(SBSAR))
