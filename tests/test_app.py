# First automated tests of the MenaProp app (2026-12-05). Standard library only, no network, no Claude Code process,
# no Blender / Painter / Prism, no credits. Run from the repo root:
#   python -m unittest discover -s tests -p "test_*.py" -v
# Every path the app computes at import time (jobs.json, master.json, settings.json, hf_auth.bin, hunyuan.json,
# claude_info.json, config.json) is redirected into a temp folder BEFORE the app modules are imported: LOCALAPPDATA is
# set to that folder, and the import is refused if any app path still points elsewhere. The job worker is never
# started, so a created job stays "queued" in the temp state. Safety nets: tripo_agent.find_claude returns None
# (no Claude Code process can start), urllib and the Higgsfield HTTP helper refuse network access.
# Tests marked expectedFailure document a bug / weakness found while writing them (see the docstring).
import sys
sys.dont_write_bytecode = True        # no __pycache__ in app/ (tests may only write under tests/)
import base64  # noqa: E402
import http.client
import io
import atexit
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
import uuid
from http.server import ThreadingHTTPServer
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TMP = tempfile.mkdtemp(prefix='menaprop_test_')
LOCAL = os.path.join(_TMP, 'localappdata')
RUNS = os.path.join(_TMP, 'runs')
os.makedirs(os.path.join(LOCAL, 'PropPipeline', 'app'))
os.makedirs(RUNS)
with open(os.path.join(LOCAL, 'PropPipeline', 'config.json'), 'w', encoding='utf-8') as _f:
    json.dump({'runs': RUNS, 'blender': '', 'painter': '', 'sbsrender': '', 'zbrush': ''}, _f)      # server.config() would search this machine for the programs without it
os.environ['LOCALAPPDATA'] = LOCAL
os.environ['PROP_ROOT'] = ROOT
os.environ.pop('HUNYUAN_API_KEY', None)
sys.path.insert(0, os.path.join(ROOT, 'app'))
sys.path.insert(1, ROOT)

import chat  # noqa: E402
import higgsfield_mcp  # noqa: E402
import hunyuan3d  # noqa: E402
import run_prop  # noqa: E402
import server  # noqa: E402
import tripo_agent  # noqa: E402

for _p in (server.APP_DIR, server.JOBS_FILE, server.CFG, server.SETTINGS, server.MASTER_FILE, server.INSTANCE,
           server.HF_CACHE, server.PRISM_LIB_FILE, chat.INFO_FILE, hunyuan3d.CONFIG, higgsfield_mcp.AUTH_FILE,
           higgsfield_mcp.CLIENT_FILE, run_prop.CFG):
    if not os.path.realpath(_p).startswith(os.path.realpath(_TMP) + os.sep):
        raise RuntimeError('refusing to test: an app path is outside the temp folder: %s' % _p)

# second net: a config written during the tests (server.config() on a missing file) puts its inbox and runs folders in
# <Documents>/MenaProp; in the tests that is a temp folder too, never the user's real runs
import machine  # noqa: E402
machine.documents = lambda: os.path.join(_TMP, 'documents')

_REAL_FIND_CLAUDE = tripo_agent.find_claude
_PATCHES = []


def _no_network(*a, **k):
    raise AssertionError('a test tried to reach the network')


def setUpModule():
    for p in (mock.patch.object(tripo_agent, 'find_claude', lambda: None),
              mock.patch('urllib.request.urlopen', _no_network),
              mock.patch.object(higgsfield_mcp, '_http', _no_network)):
        p.start()
        _PATCHES.append(p)


def tearDownModule():
    for p in reversed(_PATCHES):
        p.stop()
    # not _TMP here: the other test modules (test_setup, test_new_tools, ...) use the same redirected folders after this
    # one. Removed with it, server.config() found no config.json and wrote a new one with this computer's REAL runs
    # folder and programs, and the next test object landed in Documents/MenaProp/runs (2026-12-06).


atexit.register(shutil.rmtree, _TMP, True)            # the temp folder goes when the whole test run ends


PNG = b'\x89PNG\r\n\x1a\n' + b'\0' * 32
PNG_URL = 'data:image/png;base64,' + base64.b64encode(PNG).decode('ascii')


def make_job(**kw):
    jid = uuid.uuid4().hex[:10]
    out = os.path.join(RUNS, 'obj_%s_tripo' % jid)
    os.makedirs(out, exist_ok=True)
    j = {'id': jid, 'name': 'obj', 'mode': 'tripo', 'provider': 'tripo', 'status': 'done', 'step': 'Done', 'created': 0,
         'settings': {'faceLimit': 5000, 'highFaces': 1000000, 'sizeLog2': 10, 'multiview': False},
         'out_dir': out, 'log': [], 'tripo': {'hd_model_id': 'hd-model-1'}, 'chat': [], 'prism_asset': None}
    j.update(kw)
    with server.LOCK:
        server.JOBS.insert(0, j)
    return j


def make_project(folder='Proj'):
    p = os.path.join(_TMP, folder, '00_Pipeline', 'pipeline.json')
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        f.write('{}')
    return p


class AppTest(unittest.TestCase):
    """Fresh app state for every test: no jobs, no settings, empty runs folder, no busy chats."""

    def setUp(self):
        with server.LOCK:
            server.JOBS.clear()
        server.CHAT_BUSY.clear()
        server.CHAT_STOPPED.clear()
        server.WAKE.clear()
        server.MASTER.update(chat=[], session=None, busy=False, thinking=None, trace=[], chat_model=None,
                             chat_effort=None, chat_mode=None, chat_usage=None)
        for f in (server.SETTINGS, server.JOBS_FILE):
            if os.path.exists(f):
                os.remove(f)
        shutil.rmtree(RUNS, ignore_errors=True)
        os.makedirs(RUNS)

    def notes(self, j):
        return [m['text'] for m in j.get('chat', []) if m['role'] == 'note']


# ====================================================================== run_prop.material_values
class MaterialValues(unittest.TestCase):
    def test_scalar_float4_and_float1(self):
        self.assertEqual(run_prop.material_values({'rough_metal': 0.3}), ['rough_metal@0.3000,0.3000,0.3000,0.3000'])
        self.assertEqual(run_prop.material_values({'oxide_amount': 0.5}), ['oxide_amount@0.5000'])
        self.assertEqual(run_prop.material_values({'oxide_amount': '0.25'}), ['oxide_amount@0.2500'])

    def test_colour(self):
        self.assertEqual(run_prop.material_values({'oxide_color': [0.1, 0.2, 0.3]}),
                         ['oxide_color@0.1000,0.2000,0.3000,1.0000'])

    def test_clamping(self):
        self.assertEqual(run_prop.material_values({'oxide_amount': 2}), ['oxide_amount@1.0000'])
        self.assertEqual(run_prop.material_values({'oxide_amount': -1}), ['oxide_amount@0.0000'])
        self.assertEqual(run_prop.material_values({'polish_color': [2, -1, 0.5]}),
                         ['polish_color@1.0000,0.0000,0.5000,1.0000'])
        self.assertEqual(run_prop.material_values({'rough_oxide': float('inf')}), ['rough_oxide@1.0000,1.0000,1.0000,1.0000'])

    def test_empty(self):
        self.assertEqual(run_prop.material_values({}), [])
        self.assertEqual(run_prop.material_values(None), [])

    def test_refused(self):
        with self.assertRaises(SystemExit):
            run_prop.material_values({'not_a_param': 1})
        for bad in ([0.1, 0.2], 'red', 0.5, [0.1, 0.2, 0.3, 0.4]):
            with self.assertRaises(SystemExit, msg=repr(bad)):
                run_prop.material_values({'oxide_color': bad})
        with self.assertRaises(ValueError):
            run_prop.material_values({'oxide_amount': 'abc'})
        with self.assertRaises(TypeError):
            run_prop.material_values({'oxide_amount': [1, 2]})

    def test_nan_is_refused(self):
        """BUG run_prop.material_values: min(max(nan, 0), 1) is nan, so 'nan' (float or the string "nan", e.g. from a chat
        action or a JSON body with NaN, which json.loads accepts) passes validation and reaches sbsrender as 'nan'."""
        with self.assertRaises((SystemExit, ValueError)):
            run_prop.material_values({'oxide_amount': float('nan')})


# ====================================================================== server.prism_validate
class PrismValidate(AppTest):
    def test_good_request_is_normalised(self):
        proj = make_project()
        req = server.prism_validate({'project': proj, 'asset_path': ' /Props\\compass1/ ', 'product': ' compass1_model ',
                                     'comment': '  x' * 200})
        self.assertEqual(req['asset_path'], 'Props/compass1')
        self.assertEqual(req['product'], 'compass1_model')
        self.assertEqual(len(req['comment']), 300)
        self.assertEqual(req['project'], proj)

    def test_bad_project(self):
        proj = make_project()
        other = os.path.join(_TMP, 'other.json')
        with open(other, 'w') as f:
            f.write('{}')
        for p in ('', None, os.path.join(_TMP, 'missing', '00_Pipeline', 'pipeline.json'), other, os.path.dirname(proj)):
            with self.assertRaises(ValueError, msg=repr(p)):
                server.prism_validate({'project': p, 'asset_path': 'Props/a', 'product': 'a_model'})

    def test_bad_asset_path(self):
        proj = make_project()
        for a in ('', 'Props/../x', 'Props/a b', 'Props/ä', 'a/b/c/d/e/f', 'Props//x', '..', 'C:/x'):
            with self.assertRaises(ValueError, msg=repr(a)):
                server.prism_validate({'project': proj, 'asset_path': a, 'product': 'a_model'})
        server.prism_validate({'project': proj, 'asset_path': 'a/b/c/d/e', 'product': 'a_model'})   # 5 levels is fine

    def test_bad_product(self):
        proj = make_project()
        for p in ('', 'a/b', 'a b', 'x' * 61, None):
            with self.assertRaises(ValueError, msg=repr(p)):
                server.prism_validate({'project': proj, 'asset_path': 'Props/a', 'product': p})


# ====================================================================== slash commands, chat settings, usage
class SlashLocal(unittest.TestCase):
    def setUp(self):
        self.h, self.out, self.cleared = {}, [], []

    def run_cmd(self, text):
        return server.slash_local(text, self.h.get, self.h.__setitem__, self.out.append, lambda: self.cleared.append(1))

    def test_model(self):
        self.assertTrue(self.run_cmd('/model'))
        self.assertIn('Model: **sonnet**', self.out[-1])
        for m in chat.MODELS:
            self.assertIn(m, self.out[-1])
        self.assertTrue(self.run_cmd('/model Opus'))
        self.assertEqual(self.h['chat_model'], 'opus')
        self.assertTrue(self.run_cmd('/model claude-opus-5-5'))
        self.assertEqual(self.h['chat_model'], 'claude-opus-5-5')
        for m in ('opusplan', 'default', 'sonnet[1m]', 'opus[1m]', 'claude-opus-4-6[1m]'):
            self.assertTrue(self.run_cmd('/model ' + m))
            self.assertEqual(self.h['chat_model'], m, m)
        self.assertTrue(self.run_cmd('/model claude-opus-5-5'))
        for bad in ('gpt[1m]', 'sonnet[2m]', 'opus;rm'):
            self.assertFalse(chat.valid_model(bad), bad)
        self.assertTrue(self.run_cmd('/model gpt-4'))
        self.assertIn('Unknown model', self.out[-1])
        self.assertEqual(self.h['chat_model'], 'claude-opus-5-5')
        self.assertTrue(self.run_cmd('/model'))
        self.assertIn('**claude-opus-5-5**', self.out[-1])

    def test_effort(self):
        self.assertTrue(self.run_cmd('/effort'))
        self.assertIn('Effort: **auto**', self.out[-1])
        self.assertTrue(self.run_cmd('/effort HIGH'))
        self.assertEqual(self.h['chat_effort'], 'high')
        self.assertTrue(self.run_cmd('/effort turbo'))
        self.assertIn('Unknown effort', self.out[-1])
        self.assertEqual(self.h['chat_effort'], 'high')
        self.assertTrue(self.run_cmd('/effort auto'))
        self.assertIsNone(self.h['chat_effort'])

    def test_plan_toggles_and_stays(self):
        self.assertTrue(self.run_cmd('/plan'))
        self.assertEqual(self.h['chat_mode'], 'plan')
        self.assertIn('Plan mode **on**', self.out[-1])
        for other in ('/model haiku', '/effort low', '/usage', '/cost', '/help', '/model', '/effort'):
            self.run_cmd(other)
            self.assertEqual(self.h['chat_mode'], 'plan', other)
        self.assertTrue(self.run_cmd('/plan'))
        self.assertIsNone(self.h['chat_mode'])
        self.assertIn('Plan mode **off**', self.out[-1])
        self.run_cmd('/model opus')
        self.assertIsNone(self.h['chat_mode'])
        self.assertTrue(self.run_cmd('/PLAN'))
        self.assertEqual(self.h['chat_mode'], 'plan')

    KEY = 'sk-ant-api03-' + 'x' * 40          # a made-up key of the right shape

    def test_machine_key_is_always_removed(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'machine', 'ANTHROPIC_AUTH_TOKEN': 't'}):
            self.assertNotIn('ANTHROPIC_API_KEY', tripo_agent.subscription_env())
            env = tripo_agent.subscription_env(self.KEY)                 # only the chat's own key, never the machine's
            self.assertEqual(env['ANTHROPIC_API_KEY'], self.KEY)
            self.assertNotIn('ANTHROPIC_AUTH_TOKEN', env)

    def test_api_is_per_chat(self):
        try:
            server.anthropic_key(self.KEY)
            self.assertTrue(self.run_cmd('/api on'))
            self.assertEqual(self.h['chat_billing'], 'api')
            self.assertIn('**API credits**', self.out[-1])
            self.assertEqual(server.chat_options(self.h, 'k', None, raw=False)['api_key'], self.KEY)
            self.assertIsNone(server.chat_options({}, 'k2', None, raw=False)['api_key'])   # another chat: Max
            self.run_cmd('/usage')
            self.assertIn('API credits', self.out[-1])
            self.assertTrue(self.run_cmd('/api off'))
            self.assertIsNone(self.h['chat_billing'])
            self.assertIsNone(server.chat_options(self.h, 'k', None, raw=False)['api_key'])
        finally:
            server.anthropic_key('')

    def test_api_chat_without_a_key_stops(self):
        server.anthropic_key('')
        self.run_cmd('/api on')
        self.assertIn('no API key is saved', self.out[-1])
        with self.assertRaises(RuntimeError):
            server.chat_options(self.h, 'k', None, raw=False)

    def test_settings_keeps_the_key_secret(self):
        try:
            r = server.app_settings({'key': self.KEY})
            self.assertTrue(r['key_set'])
            self.assertNotIn(self.KEY, json.dumps(r))                    # the key never goes back to the page
            self.assertNotIn(self.KEY, json.dumps(server.settings_get()))  # encrypted on disk
            self.assertEqual(server.anthropic_key(), self.KEY)
            with self.assertRaises(ValueError):
                server.app_settings({'key': 'not a key'})
            self.assertFalse(server.app_settings({'key': ''})['key_set'])
        finally:
            server.anthropic_key('')

    def test_only_the_pipeline_mcp_servers_stay(self):
        seen = [{'name': n, 'status': 'connected'} for n in (
            'claude.ai Higgsfield', 'claude.ai PubMed', 'claude.ai Claude Docs', 'tripo', 'prism', 'unity-mcp', 'pencil',
            'plugin:cloudflare:cloudflare', 'unreal-mcp')]
        denied = chat.mcp_denied(seen)
        self.assertEqual(set(denied), {'mcp__claude_ai_PubMed', 'mcp__claude_ai_Claude_Docs', 'mcp__pencil',
                                       'mcp__plugin_cloudflare_cloudflare', 'mcp__unreal-mcp'})
        self.assertEqual(chat.mcp_denied([]), ())                     # nothing known yet: nothing extra denied

    def test_servers_seen_once_stay_denied(self):
        listing = ('Checking MCP server health…\n\n'
                   'claude.ai PubMed: https://pubmed.mcp.claude.com/mcp - √ Connected\n'
                   'claude.ai Higgsfield: https://mcp.higgsfield.ai/mcp - √ Connected\n'
                   'unity-mcp: C:\\Users\\x\\.unity/relay\\relay_win.exe --mcp - - Not checked (folder not trusted)\n'
                   'tripo: https://msapi.tripo3d.ai/mcp (HTTP) - √ Connected\n'
                   'pencil: C:\\Program Files\\Pen\\mcp.exe --app desktop - - Not checked\n')
        self.assertEqual(chat.mcp_list_names(listing),
                         ['claude.ai PubMed', 'claude.ai Higgsfield', 'unity-mcp', 'tripo', 'pencil'])
        with mock.patch.dict(chat.INFO, {'mcp_servers': [], 'mcp_seen': []}), \
                mock.patch.object(chat, 'INFO_FILE', os.path.join(_TMP, 'claude_info_test.json')):
            chat.mcp_seen_add(chat.mcp_list_names(listing))
            self.assertEqual(set(chat.mcp_denied()), {'mcp__claude_ai_PubMed', 'mcp__pencil', 'mcp__menaprop'})   # a session that saw none

    def test_long_conversation_is_said_once(self):
        said = []
        self.assertEqual(server.ctx_check(None, {'ctx': 50000}, said.append), 50000)
        self.assertEqual(said, [])
        self.assertEqual(server.ctx_check(50000, {'ctx': chat.CTX_WARN + 1}, said.append), chat.CTX_WARN + 1)
        self.assertEqual(len(said), 1)
        self.assertIn('/compact', said[0])
        server.ctx_check(chat.CTX_WARN + 1, {'ctx': chat.CTX_WARN + 9000}, said.append)    # still big: not again
        self.assertEqual(len(said), 1)
        self.assertIsNone(server.ctx_check(chat.CTX_WARN + 9000, {'ctx': None}, said.append))   # after /compact
        server.ctx_check(None, {'ctx': chat.CTX_WARN + 1}, said.append)                     # big again later: once more
        self.assertEqual(len(said), 2)

    def test_settings_not_allowed_through_the_tunnel(self):
        self.assertFalse(server.remote.allowed('POST', '/api/settings'))

    def test_usage_and_cost(self):
        self.assertTrue(self.run_cmd('/usage'))
        self.assertIn('0 messages, 0 steps, 0.0 min', self.out[-1])
        self.h['chat_usage'] = {'messages': 3, 'turns': 7, 'ms': 90000}
        for c in ('/usage', '/cost'):
            self.assertTrue(self.run_cmd(c))
            self.assertIn('3 messages, 7 steps, 1.5 min', self.out[-1])
            self.assertIn('subscription', self.out[-1])

    def test_clear(self):
        for c in ('/clear', '/reset', '/new'):
            self.assertTrue(self.run_cmd(c))
        self.assertEqual(len(self.cleared), 3)
        self.assertIn('cleared', self.out[-1])

    def test_help(self):
        self.assertTrue(self.run_cmd('/help'))
        self.assertIn('/plan', self.out[-1])

    def test_unknown_goes_to_claude_code(self):
        for c in ('/compact', '/context', '/my-skill do it', '/', '/planx'):
            self.assertFalse(self.run_cmd(c), c)
        self.assertEqual(self.out, [])
        self.assertEqual(self.h, {})
        self.assertEqual(self.cleared, [])


class TokenUsage(unittest.TestCase):
    def test_tokens_add_up_and_show(self):
        h = {}
        h['chat_usage'] = server.usage_add(h, {'ms': 1000, 'turns': 2, 'tokens': {'read': 30000, 'written': 5000, 'fresh': 2, 'out': 800}})
        h['chat_usage'] = server.usage_add(h, {'ms': 500, 'turns': 1, 'tokens': {'read': 1200000, 'written': 0, 'fresh': 3, 'out': 200}})
        self.assertEqual(h['chat_usage']['tokens'], {'read': 1230000, 'written': 5000, 'fresh': 5, 'out': 1000})
        h['chat_usage'] = server.usage_add(h, {'ms': 1})                  # an old turn without tokens changes nothing
        self.assertEqual(h['chat_usage']['tokens']['read'], 1230000)
        h['chat_ctx'] = 64000
        out = []
        server.slash_local('/usage', h.get, h.__setitem__, out.append, lambda: None)
        self.assertIn('1.2M tokens in (1.2M read from the cache, 5k written to it, 5 new), 1k out', out[-1])
        self.assertIn('about 64k tokens now', out[-1])


class ChatSetAndUsage(unittest.TestCase):
    def test_chat_set(self):
        h = {}
        server.chat_set({'model': 'Opus'}, h.__setitem__)
        self.assertEqual(h, {'chat_model': 'opus'})
        server.chat_set({'model': 'claude-sonnet-4-5'}, h.__setitem__)
        self.assertEqual(h['chat_model'], 'claude-sonnet-4-5')
        server.chat_set({'model': ''}, h.__setitem__)
        self.assertIsNone(h['chat_model'])
        server.chat_set({'effort': 'max'}, h.__setitem__)
        self.assertEqual(h['chat_effort'], 'max')
        server.chat_set({'effort': None}, h.__setitem__)
        self.assertIsNone(h['chat_effort'])
        server.chat_set({'mode': 'plan'}, h.__setitem__)
        self.assertEqual(h['chat_mode'], 'plan')
        server.chat_set({'effort': 'low'}, h.__setitem__)          # only the given field changes
        self.assertEqual(h['chat_mode'], 'plan')
        for off in ('', None, 'bypassPermissions', 'PLAN'):
            h['chat_mode'] = 'plan'
            server.chat_set({'mode': off}, h.__setitem__)
            self.assertIsNone(h['chat_mode'], repr(off))

    def test_chat_set_refuses(self):
        h = {}
        for d in ({'model': 'gpt-4'}, {'model': 'claude-'}, {'model': 'opus; rm -rf'}, {'effort': 'turbo'}):
            with self.assertRaises(ValueError, msg=repr(d)):
                server.chat_set(d, h.__setitem__)
        self.assertEqual(h, {})

    def test_usage_add(self):
        h = {}
        u = server.usage_add(h, {'ms': 1000, 'turns': 2})
        self.assertEqual(u, {'ms': 1000, 'turns': 2, 'messages': 1})
        self.assertEqual(h, {})                                     # returns a new dict, the holder is unchanged
        h['chat_usage'] = dict(u, cost=1.23)
        u = server.usage_add(h, {'ms': 500, 'turns': None})
        self.assertEqual(u, {'ms': 1500, 'turns': 2, 'messages': 2})
        self.assertNotIn('cost', u)

    def test_chat_options(self):
        o = server.chat_options({}, 'k', None, raw=False)
        self.assertEqual((o['model'], o['effort'], o['mode'], o['raw']), ('sonnet', None, None, False))
        o = server.chat_options({'chat_model': 'opus', 'chat_effort': 'high', 'chat_mode': 'plan'}, 'k', None, raw=True)
        self.assertEqual((o['model'], o['effort'], o['mode'], o['raw']), ('opus', 'high', 'plan', True))
        server.CHAT_STOPPED.discard('k')
        self.assertFalse(o['stopped']())


# ====================================================================== server.new_job (worker never started)
class NewJob(AppTest):
    def test_valid_tripo_job_stays_queued(self):
        j = server.new_job({'name': 'cup1', 'image': PNG_URL, 'prism_asset': '/Props\\Kitchen/cup1/'})
        self.assertEqual(j['status'], 'queued')
        self.assertEqual(j['provider'], 'tripo')
        self.assertEqual(j['prism_asset'], 'Props/Kitchen/cup1')
        self.assertEqual(j['settings'], {'faceLimit': 5000, 'highFaces': 1000000, 'sizeLog2': 12, 'material': 'auto', 'multiview': False, 'approveModel': True})   # the texture question always comes
        self.assertEqual(j['out_dir'], os.path.join(RUNS, 'cup1_tripo'))
        with open(os.path.join(j['out_dir'], j['image']), 'rb') as f:
            self.assertEqual(f.read(), PNG)
        self.assertIs(server.JOBS[0], j)
        with open(server.JOBS_FILE, encoding='utf-8') as f:
            self.assertEqual(json.load(f)[0]['id'], j['id'])
        time.sleep(0.2)
        self.assertEqual(j['status'], 'queued')                       # nothing picked it up

    def test_same_name_gets_a_new_folder(self):
        a = server.new_job({'name': 'cup1', 'image': PNG_URL})
        b = server.new_job({'name': 'cup1', 'image': PNG_URL})
        self.assertEqual(os.path.basename(b['out_dir']), 'cup1_tripo_2')
        self.assertNotEqual(a['id'], b['id'])

    def test_settings_and_multiview(self):
        j = server.new_job({'name': 'x', 'image': PNG_URL, 'faceLimit': '500', 'highFaces': 20000, 'sizeLog2': 11,
                            'multiview': True})
        self.assertEqual(j['settings'], {'faceLimit': 500, 'highFaces': 20000, 'sizeLog2': 11, 'material': 'auto', 'multiview': True, 'approveModel': False})

    def test_clean_image_keeps_the_concept_and_its_cost(self):
        j = server.new_job({'name': 'ship', 'image': PNG_URL, 'concept': PNG_URL,
                            'clean': {'model': 'nano_banana_pro', 'label': 'Nano Banana Pro', 'credits': 2, 'job': 'j1'}})
        self.assertTrue(os.path.isfile(os.path.join(j['out_dir'], 'input', 'ship_concept.png')))
        self.assertEqual(j['clean_image'], {'model': 'nano_banana_pro', 'label': 'Nano Banana Pro', 'job': 'j1'})
        self.assertEqual([(c['kind'], c['credits']) for c in j['costs']], [('higgsfield_image', 2.0)])
        plain = server.new_job({'name': 'ship2', 'image': PNG_URL, 'concept': PNG_URL})      # no clean image: nothing extra
        self.assertFalse(os.path.exists(os.path.join(plain['out_dir'], 'input', 'ship2_concept.png')))
        self.assertFalse(plain.get('costs'))

    def test_clean_image_needs_higgsfield(self):
        with mock.patch.object(server.higgsfield_mcp, 'connected', lambda: False):
            # the redraw needs Higgsfield; the list still comes, with only the free BEN2 cut-out in it
            self.assertEqual([m['id'] for m in server.clean_image({'action': 'price'})['models']], ['ben2'])
            with self.assertRaises(ValueError):
                server.clean_image({'action': 'make', 'model': 'nano_banana_pro', 'image': PNG_URL})

    def test_bad_name(self):
        for n in ('', ' ', 'a b', 'x' * 61, 'ä', 'a/b', '..'):
            with self.assertRaises(ValueError, msg=repr(n)):
                server.new_job({'name': n, 'image': PNG_URL})

    def test_bad_numbers(self):
        for d in ({'faceLimit': 499}, {'faceLimit': 50001}, {'faceLimit': 'abc'}, {'highFaces': 19999},
                  {'highFaces': 2000001}, {'sizeLog2': 13}, {'sizeLog2': 9}):
            with self.assertRaises(ValueError, msg=repr(d)):
                server.new_job(dict({'name': 'x', 'image': PNG_URL}, **d))

    def test_provider(self):
        with self.assertRaises(ValueError):
            server.new_job({'name': 'x', 'image': PNG_URL, 'provider': 'meshy'})
        with mock.patch.object(hunyuan3d, 'configured', return_value=False):
            with self.assertRaises(ValueError):
                server.new_job({'name': 'x', 'image': PNG_URL, 'provider': 'hunyuan'})
        with mock.patch.object(hunyuan3d, 'configured', return_value=True):
            j = server.new_job({'name': 'x', 'image': PNG_URL, 'provider': 'hunyuan', 'multiview': True})
        self.assertEqual(j['provider'], 'hunyuan')
        self.assertFalse(j['settings']['multiview'])                  # four views are Tripo-only

    def test_prism_asset_pattern(self):
        for a in ('Props/a b', 'Props/../x', 'a/b/c/d/e/f', 'Props/ä'):
            with self.assertRaises(ValueError, msg=a):
                server.new_job({'name': 'x', 'image': PNG_URL, 'prism_asset': a})
        self.assertIsNone(server.new_job({'name': 'x', 'image': PNG_URL, 'prism_asset': ''})['prism_asset'])

    def test_image(self):
        for img in ('', 'data:image/gif;base64,R0lGOD', 'https://example.com/a.png', 'data:image/png;base64'):
            with self.assertRaises(ValueError, msg=img):
                server.new_job({'name': 'x', 'image': img})
        big = 'data:image/png;base64,' + base64.b64encode(b'\0' * (20 * 1024 * 1024 + 1)).decode('ascii')
        with self.assertRaises(ValueError):
            server.new_job({'name': 'big', 'image': big})
        with self.assertRaises(ValueError):
            server.new_job({'name': 'x', 'higgsfield_id': 'not-picked'})

    def test_files_mode(self):
        hi = os.path.join(_TMP, 'hi.glb')
        with open(hi, 'wb') as f:
            f.write(b'glTF')
        j = server.new_job({'name': 'own', 'mode': 'files', 'highFile': '"%s"' % hi})
        self.assertEqual((j['mode'], j['provider'], j['high_file'], j['low_file']), ('files', None, hi, ''))
        for d in ({'highFile': os.path.join(_TMP, 'missing.glb')}, {'highFile': server.JOBS_FILE},
                  {'highFile': hi, 'lowFile': os.path.join(_TMP, 'missing.fbx')}):
            with self.assertRaises(ValueError, msg=repr(d)):
                server.new_job(dict({'name': 'own', 'mode': 'files'}, **d))
        with self.assertRaises(ValueError):
            server.new_job({'name': 'x', 'mode': 'script'})

    def test_refused_job_leaves_no_folder(self):
        """WEAKNESS server.new_job: the run folder <runs>/<name>_tripo/input is created before the image / model files
        are checked, so a refused request leaves an empty folder behind and the next try is named <name>_tripo_2."""
        with self.assertRaises(ValueError):
            server.new_job({'name': 'leftover', 'image': 'not an image'})
        self.assertFalse(os.path.exists(os.path.join(RUNS, 'leftover_tripo')))


# ====================================================================== server.apply_actions / schedule
class MaterialOk(AppTest):
    """Claude's material plan waits for the user's OK before Painter runs."""

    def plan(self, **kw):
        return dict({'engine': 'smart', 'smart_material': 'MenaProp Oxidized Silver', 'look': 'silver', 'reason': 'r', 'dropped': []}, **kw)

    def test_the_run_stops_and_asks(self):
        j = make_job(mode='files', high_file='x.glb')
        j['settings']['material'] = 'auto'
        with mock.patch.object(server, 'material_decide', lambda job: self.plan()),                 mock.patch.object(server.subprocess, 'Popen') as po:
            with self.assertRaises(server.MaterialWait):
                server.run_pipeline(j)
        po.assert_not_called()                                    # nothing ran: no Blender, no Painter
        self.assertEqual((j['status'], j['material_wait']), ('waiting', True))
        card = [m for m in j['chat'] if m['role'] == 'confirm'][-1]
        self.assertEqual((card['action']['type'], card['state']), ('material', 'pending'))

    def test_an_ok_on_a_plan_without_a_picture_is_kept(self):
        """Own model files: no picture before the run, so the plan is made without one. After the OK the run must go
        on, not ask Claude again (it looped: OK, new plan, OK, ...)."""
        plan = dict(self.plan(), no_picture=True)
        j = make_job(mode='files', high_file='x.glb', material_plan=plan, status='waiting', material_wait=True)
        j['settings']['material'] = 'auto'
        server.material_approve(j)
        asked = []

        class P:
            stdout, returncode = [], 1

            def __init__(self, cmd, **kw):
                pass

            def wait(self):
                pass
        with mock.patch.object(server, 'material_decide', lambda job: asked.append(1) or self.plan()), \
                mock.patch.object(server.subprocess, 'Popen', P):
            try:
                server.run_pipeline(j)
            except server.MaterialWait:
                self.fail('it asked for the material again after the OK')
            except Exception:  # noqa: BLE001  the fake run fails later; only "no new question" matters
                pass
        self.assertEqual(asked, [])

    def test_ok_goes_on_without_asking_again(self):
        j = make_job(mode='files', high_file='x.glb', material_plan=self.plan(), status='waiting', material_wait=True)
        j['settings']['material'] = 'auto'
        server.material_approve(j)
        self.assertTrue(j['material_plan']['approved'])
        self.assertEqual((j['status'], j['resume'], j['material_wait']), ('queued', 'pipeline', False))
        cmds = []

        class P:
            stdout, returncode = [], 1

            def __init__(self, cmd, **kw):
                cmds.append(cmd)

            def wait(self):
                pass
        with mock.patch.object(server.subprocess, 'Popen', P):
            try:
                server.run_pipeline(j)
            except Exception:  # noqa: BLE001  the fake run fails; only the command matters
                pass
        self.assertIn('--material-plan', cmds[0])

    def test_tripo_object_without_the_hd_asks_tripo_for_the_link_again(self):
        j = make_job(material_plan=self.plan(), status='waiting', material_wait=True)
        server.material_approve(j)
        self.assertIsNone(j['resume'])

    def test_another_choice_closes_the_question(self):
        j = make_job(mode='files', high_file='x.glb', material_plan=self.plan(), status='waiting', material_wait=True)
        j['chat'].append({'id': 'q1', 'role': 'confirm', 'state': 'pending', 'text': 't', 'action': {'type': 'material', 'params': {}}})
        with mock.patch.object(server, 'WAKE'):
            self.assertTrue(server.schedule(j, 'pipeline'))
        self.assertEqual(j['chat'][-1]['state'], 'declined')
        self.assertFalse(j['material_wait'])
        self.assertEqual(j['status'], 'queued')

    def test_another_choice_before_the_download_goes_on_with_the_first_run(self):
        """Tripo done, waiting for the OK on Claude's plan, the HD not downloaded yet; "Naci's silver" is chosen
        instead: the first run goes on (download, low, bake, Painter), not a re-run that finds no model."""
        j = make_job(material_plan=self.plan(), status='waiting', material_wait=True)
        with mock.patch.object(server, 'WAKE'):
            self.assertTrue(server.schedule(j, 'pipeline'))
        self.assertEqual((j['status'], j['resume'], j['material_wait']), ('queued', None, False))
        self.assertEqual(server.versions.load(j['out_dir']), [])            # nothing to keep yet
        os.makedirs(os.path.join(j['out_dir'], 'source'))                  # downloaded: a re-run is right
        open(os.path.join(j['out_dir'], 'source', 'obj_high_src.glb'), 'w').close()
        j.update(status='waiting', material_wait=True)
        with mock.patch.object(server, 'WAKE'):
            server.schedule(j, 'material')
        self.assertEqual(j['resume'], 'material')


class ApplyActions(AppTest):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(server, 'schedule', return_value=True)
        self.schedule = p.start()
        self.addCleanup(p.stop)

    def test_set_material_valid(self):
        j = make_job(material={'rough_metal': 0.3})
        server.apply_actions(j, [{'type': 'set_material', 'params': {'oxide_amount': 0.4}}])
        self.assertEqual(j['material'], {'rough_metal': 0.3, 'oxide_amount': 0.4})
        self.schedule.assert_called_once_with(j, 'material')
        self.assertTrue(self.notes(j)[-1].startswith('Material changing: oxide_amount=0.4'), self.notes(j))

    def test_set_material_moves_a_painter_object_to_designer(self):
        j = make_job()
        j['settings']['material'] = 'painter'
        server.apply_actions(j, [{'type': 'set_material', 'params': {'oxide_amount': 0.4}}])
        self.assertEqual(j['settings']['material'], 'designer')
        self.schedule.assert_called_once_with(j, 'pipeline')          # no mesh maps on disk: the full free run
        self.assertTrue(any('Designer sliders' in n for n in self.notes(j)))

    def test_set_material_reset_and_later_run(self):
        j = make_job(material={'rough_metal': 0.3})
        self.schedule.return_value = False
        server.apply_actions(j, [{'type': 'set_material', 'params': {'reset': True}}])
        self.assertEqual(j['material'], {})
        self.assertIn('resetting', self.notes(j)[-1])
        self.assertIn('will run when the job finishes', self.notes(j)[-1])

    def test_set_material_invalid(self):
        for params in ({'nope': 1}, {'oxide_color': [1, 2]}, {'oxide_amount': 'abc'}, {'oxide_amount': [1]}):
            j = make_job(material={'rough_metal': 0.3})
            server.apply_actions(j, [{'type': 'set_material', 'params': params}])
            self.assertEqual(j['material'], {'rough_metal': 0.3}, params)
            self.assertTrue(self.notes(j)[-1].startswith('Could not apply (set_material)'), self.notes(j))
        self.schedule.assert_not_called()

    def test_rerun_clamps(self):
        j = make_job()
        server.apply_actions(j, [{'type': 'rerun', 'params': {'faceLimit': 99999, 'sizeLog2': 11}}])
        self.assertEqual((j['settings']['faceLimit'], j['settings']['sizeLog2']), (50000, 11))
        server.apply_actions(j, [{'type': 'rerun', 'params': {'faceLimit': 10, 'sizeLog2': 13}}])
        self.assertEqual((j['settings']['faceLimit'], j['settings']['sizeLog2']), (500, 11))
        server.apply_actions(j, [{'type': 'rerun', 'params': {'sizeLog2': 12}}])
        self.assertEqual(j['settings']['sizeLog2'], 12)
        self.assertEqual([c.args[1] for c in self.schedule.call_args_list], ['pipeline', 'pipeline', 'pipeline'])

    def test_paid_action_only_makes_a_pending_card(self):
        j = make_job()
        server.apply_actions(j, [{'type': 'regenerate', 'summary': 'New model, deeper pans',
                                  'params': {'highFaces': 500000, 'multiview': True, 'evil': 1}},
                                 {'type': 'retexture', 'params': {'texture_quality': 'detailed', 'texture_prompt': 'gold'}}])
        cards = [m for m in j['chat'] if m['role'] == 'confirm']
        self.assertEqual(len(cards), 2)
        self.assertEqual(cards[0]['text'], 'New model, deeper pans')
        self.assertEqual(cards[0]['state'], 'pending')
        self.assertEqual(cards[0]['action'], {'type': 'regenerate', 'params': {'highFaces': 500000, 'multiview': True}})
        self.assertEqual(cards[1]['action'], {'type': 'retexture', 'params': {'texture_quality': 'detailed',
                                                                              'texture_prompt': 'gold'}})
        self.schedule.assert_not_called()
        self.assertNotIn('paid_request', j)
        self.assertEqual(j['status'], 'done')
        self.assertIsNone(j.get('tripo_attempt'))

    def test_paid_action_refusals(self):
        j = make_job(mode='files', provider=None)
        server.apply_actions(j, [{'type': 'regenerate', 'params': {}}])
        self.assertIn('own files', self.notes(j)[-1])
        j = make_job(provider='hunyuan', tripo={}, hunyuan={'job_id': 'h1', 'model': 'hy-3d-3.6'})
        server.apply_actions(j, [{'type': 'retexture', 'params': {}}])
        self.assertIn('Hunyuan', self.notes(j)[-1])
        server.apply_actions(j, [{'type': 'regenerate', 'params': {'multiview': True}}])
        self.assertEqual([m for m in j['chat'] if m['role'] == 'confirm'][-1]['action']['params'], {})
        j = make_job(tripo={})
        server.apply_actions(j, [{'type': 'retexture', 'params': {}}])
        self.assertIn('needs an HD model', self.notes(j)[-1])
        self.assertFalse([m for m in j['chat'] if m['role'] == 'confirm' and m['action']['type'] == 'retexture'])
        self.schedule.assert_not_called()

    def test_publish_prism(self):
        j = make_job()
        server.apply_actions(j, [{'type': 'publish_prism', 'params': {'comment': 'v1'}}])
        self.assertIn('No Prism project', self.notes(j)[-1])
        self.assertFalse([m for m in j['chat'] if m['role'] == 'confirm'])
        proj = make_project('Nameless')
        server.settings_set(prism_project=proj)
        server.apply_actions(j, [{'type': 'publish_prism', 'params': {'comment': 'v1'}}])
        card = [m for m in j['chat'] if m['role'] == 'confirm'][-1]
        self.assertEqual(card['state'], 'pending')
        self.assertEqual(card['action']['params'], {'project': proj, 'asset_path': 'Props/obj', 'product': 'obj_model',
                                                    'comment': 'v1', 'lods': False, 'rigged': False})
        self.assertIn('Nameless', card['text'])
        server.apply_actions(j, [{'type': 'publish_prism', 'params': {'asset_path': 'bad path!'}}])
        self.assertTrue(self.notes(j)[-1].startswith('Could not apply (publish_prism)'))
        self.schedule.assert_not_called()

    def test_unknown_action_is_ignored(self):
        j = make_job()
        server.apply_actions(j, [{'type': 'delete_everything', 'params': {}}])
        self.assertEqual(j['chat'], [])
        self.schedule.assert_not_called()

    def test_non_dict_params_give_a_note(self):
        """WEAKNESS server.apply_actions: params that are not an object (e.g. a list, possible on the fallback path of
        chat._claude where the reply text is parsed without the schema) raise AttributeError out of apply_actions;
        chat_turn then reports 'Claude could not reply' and the remaining actions are skipped."""
        j = make_job()
        server.apply_actions(j, [{'type': 'set_material', 'params': [1, 2]}, {'type': 'rerun', 'params': {}}])
        self.assertTrue(self.notes(j))


class Conversations(AppTest):
    """Several conversations (tabs) in one object, each with its own Claude memory, and what they know of each other."""

    def test_add_rename_delete(self):
        j = make_job(chat_session='s-main')
        r = server.threads_act(j, {'action': 'add', 'title': 'Cam'})
        tid = r['id']
        self.assertEqual([t['title'] for t in server.public(j)['threads']], ['Main', 'Cam'])
        server.threads_act(j, {'action': 'rename', 'id': tid, 'title': 'Glass'})
        self.assertEqual(server.thread_get(j, tid)['title'], 'Glass')
        server.chat_add(j, 'user', 'hi glass', th=tid)
        server.chat_add(j, 'user', 'hi main')
        server.threads_act(j, {'action': 'delete', 'id': tid})
        self.assertEqual([m['text'] for m in j['chat']], ['hi main'])                    # its messages went with it
        for bad in ({'action': 'delete', 'id': 'main'}, {'action': 'rename', 'id': 'main', 'title': 'x'},
                    {'action': 'delete', 'id': 'nope'}, {'action': 'what'}):
            with self.assertRaises(ValueError, msg=bad):
                server.threads_act(j, bad)

    def test_what_shows_where(self):
        j = make_job()
        tid = server.threads_act(j, {'action': 'add', 'title': 'Cam'})['id']
        server.chat_add(j, 'user', 'main q')
        server.chat_add(j, 'user', 'cam q', th=tid)
        server.chat_add(j, 'result', 'Ready.')                                        # the app's own: everywhere
        server.chat_add(j, 'confirm', 'Spend credits?', state='pending', th=tid)       # a card: everywhere
        server.chat_add(j, 'note', 'cam note', th=tid)                                # said in Cam: only there
        main = [m['text'] for m in server.thread_messages(j, 'main')]
        cam = [m['text'] for m in server.thread_messages(j, tid)]
        self.assertEqual(main, ['main q', 'Ready.', 'Spend credits?'])
        self.assertEqual(cam, ['cam q', 'Ready.', 'Spend credits?', 'cam note'])
        with open(os.path.join(j['out_dir'], 'chat', tid + '.md'), encoding='utf-8') as f:
            text = f.read()
        self.assertIn('cam q', text)
        self.assertNotIn('main q', text)

    def test_each_conversation_has_its_own_memory_and_knows_the_others(self):
        j = make_job(chat_session='s-main', chat_rev=99)
        other = make_job(name='lamp')
        server.chat_add(other, 'user', 'make it brass')
        tid = server.threads_act(j, {'action': 'add', 'title': 'Cam'})['id']
        server.chat_add(j, 'user', 'main talk')
        seen = {}

        def fake(view, said, params, progress, opts):
            seen.update(session=view['chat_session'], conv=view['conversation'], here=view['conversations_here'],
                        others=view['other_objects'], msgs=[m['text'] for m in view['chat']])
            return 'ok', [], 's-cam', {}
        with mock.patch.object(server.chat, 'run_turn', fake):
            server.chat_add(j, 'user', 'cam talk', th=tid)
            server.chat_turn(j, 'cam talk', th=tid)
        self.assertEqual((seen['session'], seen['conv']), (None, 'Cam'))                 # a new memory, not Main's
        self.assertEqual(seen['msgs'], ['cam talk'])
        self.assertEqual(seen['here'][0]['conversation'], 'Main')
        self.assertEqual(seen['here'][0]['last'][-1]['text'], 'main talk')
        self.assertEqual([(o['name'], o['conversations'][0]['last'][0]['text']) for o in seen['others']], [('lamp', 'make it brass')])
        self.assertEqual(server.thread_get(j, tid)['session'], 's-cam')
        self.assertEqual(j['chat_session'], 's-main')                                    # Main kept its own
        old = make_job(name='old', chat=[{'id': 'x', 'role': 'user', 'text': 'from before', 't': 1}])
        server.chats_overview(j, tid)                                                   # an older chat gets its file
        with open(os.path.join(old['out_dir'], 'chat', 'main.md'), encoding='utf-8') as f:
            self.assertIn('from before', f.read())
        self.assertEqual([m['text'] for m in server.thread_messages(j, tid) if m['role'] == 'assistant'], ['ok'])

    def test_clear_one_conversation(self):
        j = make_job(chat_session='s-main')
        tid = server.threads_act(j, {'action': 'add', 'title': 'Cam'})['id']
        server.thread_set(j, tid, session='s-cam')
        server.chat_add(j, 'user', 'main q')
        server.chat_add(j, 'user', 'cam q', th=tid)
        server.thread_clear(j, tid)
        self.assertEqual([m['text'] for m in j['chat']], ['main q'])
        self.assertIsNone(server.thread_get(j, tid)['session'])
        self.assertEqual(j['chat_session'], 's-main')


class VersionsAndParts(AppTest):
    """Changes the object's Claude makes (a part with its own material, a changed low) and the version history."""
    GLB = b'glTF' + b'\x02\x00\x00\x00' + b'\0' * 24

    def done_job(self, tag='A', **kw):
        j = make_job(**kw)
        o, s = j['out_dir'], os.path.join(j['out_dir'], 'substance')
        os.makedirs(s, exist_ok=True)
        self.files(j, tag)
        return j

    def files(self, j, tag):
        o, s = j['out_dir'], os.path.join(j['out_dir'], 'substance')
        for p in [os.path.join(o, 'obj_low.fbx')] + [os.path.join(s, 'obj_%s.png' % k) for k in ('AlbedoTransparency', 'MetallicSmoothness', 'Normal')]:
            with open(p, 'w', encoding='utf-8') as f:
                f.write(tag + os.path.basename(p))

    def test_a_part_from_the_chat(self):
        j = self.done_job()
        os.makedirs(os.path.join(j['out_dir'], 'work'))
        with open(os.path.join(j['out_dir'], 'work', 'glass.glb'), 'wb') as f:
            f.write(self.GLB)
        server.apply_actions(j, [{'type': 'add_part', 'summary': 'Cam eklendi',
                                  'params': {'name': 'glass', 'file': 'work/glass.glb', 'kind': 'glass'}}])
        self.assertEqual([p['name'] for p in server.public(j)['parts']], ['glass'])
        self.assertEqual(server.public(j)['parts'][0]['file'], 'parts/glass.glb')
        vs = server.versions.load(j['out_dir'])
        self.assertEqual([(v['label'], v['by']) for v in vs], [('How it was before the history began', 'app'), ('Cam eklendi', 'claude')])
        self.assertEqual(j['versions_n'], 2)
        server.apply_actions(j, [{'type': 'add_part', 'params': {'name': 'glass', 'file': '../../x.glb'}}])
        self.assertIn('Could not apply (add_part)', self.notes(j)[-1])
        server.apply_actions(j, [{'type': 'remove_part', 'params': {'name': 'glass', 'label': 'Cam kaldırıldı'}}])
        self.assertEqual(server.public(j)['parts'], [])
        self.assertEqual(server.versions.load(j['out_dir'])[-1]['label'], 'Cam kaldırıldı')

    def test_a_part_given_as_fbx_is_made_into_a_glb(self):
        j = self.done_job()
        os.makedirs(os.path.join(j['out_dir'], 'work'))
        with open(os.path.join(j['out_dir'], 'work', 'cam.fbx'), 'w') as f:
            f.write('fbx')
        seen = {}

        def fake(job, rel, kind, name):
            seen.update(rel=rel, kind=kind, name=name)
            dst = os.path.join(job['out_dir'], 'work', '_part_%s.glb' % name)
            with open(dst, 'wb') as f:
                f.write(self.GLB)
            return os.path.relpath(dst, job['out_dir'])
        with mock.patch.object(server, 'part_to_glb', fake):
            server.apply_actions(j, [{'type': 'add_part', 'params': {'name': 'cam', 'file': 'work/cam.fbx'}}])
        self.assertEqual(seen, {'rel': 'work/cam.fbx', 'kind': 'glass', 'name': 'cam'})      # no kind given, named glass
        self.assertEqual([(p['name'], p['kind']) for p in server.public(j)['parts']], [('cam', 'glass')])

    def test_add_part_from_a_file_of_this_computer(self):
        j = self.done_job()
        up = 'data:application/octet-stream;base64,' + base64.b64encode(self.GLB).decode()
        server.parts_act(j, {'action': 'add_part', 'name': 'glass', 'kind': 'glass', 'upload': up, 'filename': 'Lantern_1_glass.glb'}, 'you')
        self.assertEqual([(p['name'], p['kind'], p['by']) for p in server.public(j)['parts']], [('glass', 'glass', 'you')])
        for bad in ({'upload': up, 'filename': 'x.png', 'name': 'a'}, {'upload': 'not data', 'filename': 'x.glb', 'name': 'a'},
                    {'upload': up, 'filename': 'x.glb', 'name': 'bad name'}):
            with self.assertRaises(ValueError, msg=bad):
                server.parts_act(j, dict(bad, action='add_part'), 'you')

    def test_an_old_conversation_is_told_what_changed(self):
        j = self.done_job(chat_session='s1')
        notes = chat.update_notes(j)
        self.assertEqual(len(notes), chat.CAP_REV)
        self.assertTrue(any('add_part' in n for n in notes))
        self.assertEqual(chat.update_notes(dict(j, chat_rev=chat.CAP_REV)), [])
        self.assertEqual(chat.update_notes(dict(j, chat_session=None)), [])                  # a new conversation knows it
        seen = {}

        def fake(exe, msg, *a, **k):
            seen['msg'] = msg
            return {'reply': 'ok'}, 's1', {}
        with mock.patch.object(chat, '_claude', fake), mock.patch.object(chat.tripo_agent, 'find_claude', lambda: 'claude'):
            chat.run_turn(j, 'artık yapabiliyorsun', run_prop.MATERIAL_PARAMS, None)
        self.assertTrue(seen['msg'].startswith('[App update since your earlier replies'))
        self.assertIn('artık yapabiliyorsun', seen['msg'])

    def test_a_changed_low_from_the_chat(self):
        j = self.done_job()
        os.makedirs(os.path.join(j['out_dir'], 'work'))
        with open(os.path.join(j['out_dir'], 'work', 'obj_low_new.fbx'), 'w') as f:
            f.write('new low')
        server.apply_actions(j, [{'type': 'use_mesh', 'summary': 'Kulp kaldırıldı', 'params': {'file': 'work/obj_low_new.fbx'}}])
        self.assertEqual((j['status'], j['resume'], j['edit_from_fbx']), ('queued', 'edit_mesh', True))
        self.assertEqual((j['change_label'], j['change_by']), ('Kulp kaldırıldı', 'claude'))
        with open(os.path.join(j['out_dir'], 'edit', 'obj_low_edit.fbx')) as f:
            self.assertEqual(f.read(), 'new low')
        self.assertEqual(len(server.versions.load(j['out_dir'])), 1)                  # how it was before is kept
        k = self.done_job()
        server.apply_actions(k, [{'type': 'use_mesh', 'params': {'file': 'obj_low.png'}}])
        self.assertIn('Could not apply (use_mesh)', self.notes(k)[-1])

    def test_bring_a_version_back(self):
        j = self.done_job('A', material={'oxide_amount': 0.5}, settings={'material': 'designer', 'faceLimit': 5000, 'sizeLog2': 12})
        server.version_snapshot(j, 'First result', 'app')
        self.files(j, 'B')
        j['material'] = {'oxide_amount': 0.9}
        server.version_snapshot(j, 'Material changed', 'you')

        def fake_glb(low, albedo, ms, normal, out):
            with open(out, 'w') as f:
                f.write('glb of ' + open(low).read())
            return out
        with mock.patch.object(server, 'preview_glb', fake_glb):
            v = server.versions_act(j, {'action': 'view', 'n': 1})
            self.assertRegex(v['glb'], r'^versions/store/view_[0-9a-f]{40}\.glb$')
            r = server.versions_act(j, {'action': 'restore', 'n': 1})
        self.assertEqual(r['current'], 1)
        self.assertEqual(r['disk'], server.versions.disk(j['out_dir']))
        self.assertTrue(all(x['thumb'] is None or x['thumb'].startswith('versions/store/') for x in r['versions']))
        with open(os.path.join(j['out_dir'], 'obj_low.fbx')) as f:
            self.assertEqual(f.read(), 'Aobj_low.fbx')
        with open(os.path.join(j['out_dir'], 'obj_preview.glb')) as f:
            self.assertEqual(f.read(), 'glb of Aobj_low.fbx')
        self.assertEqual(j['material'], {'oxide_amount': 0.5})
        self.assertIn('Back to version v001', self.notes(j)[-1])
        self.assertEqual(len(server.versions.load(j['out_dir'])), 2)                   # the newer one is still there
        with self.assertRaises(ValueError):
            server.versions_act(self.done_job(status='pipeline'), {'action': 'restore', 'n': 1})

    def test_the_first_change_keeps_how_it_was(self):
        j = self.done_job()
        server.schedule(j, 'material', from_chat=False)
        self.assertEqual([v['label'] for v in server.versions.load(j['out_dir'])], ['How it was before the history began'])


class Ben2Clean(AppTest):
    """The free BEN2 cut-out in the clean bar: first in the list, also without Higgsfield; asks for the model when it is
    missing; no paid job is recorded for an object made from it."""

    def test_the_cut_out_is_first_and_needs_no_higgsfield(self):
        with mock.patch.object(server.higgsfield_mcp, 'connected', lambda: False), \
                mock.patch.object(server.ben2, 'find', lambda *a: ''):
            r = server.clean_image({'action': 'price'})
            self.assertEqual((r['default'], [m['id'] for m in r['models']]), ('ben2', ['ben2']))
            self.assertEqual((r['models'][0]['credits'], r['models'][0]['ready']), (0, False))
            with self.assertRaises(ValueError):
                server.clean_image({'action': 'make', 'model': 'nano_banana_pro', 'image': PNG_URL})   # the redraw needs Higgsfield
            with self.assertRaises(ValueError) as e:
                server.clean_image({'action': 'make', 'model': 'ben2', 'image': PNG_URL})
            self.assertIn('not on this computer', str(e.exception))

    def test_a_cut_out_comes_back_as_a_free_clean_image(self):
        with mock.patch.object(server.ben2, 'find', lambda *a: 'model.onnx'), \
                mock.patch.object(server.ben2, 'cut', lambda data, m: (PNG, {'seconds': 1.0})):
            r = server.clean_image({'action': 'make', 'model': 'ben2', 'image': PNG_URL})
            self.assertEqual((r['model'], r['credits'], r['job']), ('ben2', 0, None))
            self.assertTrue(r['image'].startswith('data:image/png;base64,'))
            for bad in ('data:image/gif;base64,AAAA', ''):
                with self.assertRaises(ValueError):
                    server.clean_image({'action': 'make', 'model': 'ben2', 'image': bad})
        j = server.new_job({'name': 'cut1', 'image': PNG_URL, 'clean': {'model': 'ben2', 'label': 'BEN2 cut-out', 'credits': 0, 'job': None}})
        self.assertEqual(j['clean_image']['model'], 'ben2')
        self.assertEqual(j.get('costs') or [], [])                                     # nothing paid for it
        k = server.new_job({'name': 'cut2', 'image': PNG_URL, 'clean': {'model': 'nano_banana_pro', 'label': 'Nano Banana Pro', 'credits': 2, 'job': 'j1'}})
        self.assertEqual([c['kind'] for c in k['costs']], ['higgsfield_image'])         # a redraw still counts

    def test_the_model_download_is_started_only_when_missing(self):
        with mock.patch.object(server.ben2, 'find', lambda *a: ''), mock.patch.object(server.ben2, 'start_download') as dl:
            server.clean_image({'action': 'ben2_download'})
        dl.assert_called_once()
        with mock.patch.object(server.ben2, 'find', lambda *a: 'x.onnx'), mock.patch.object(server.ben2, 'start_download') as dl:
            self.assertTrue(server.clean_image({'action': 'ben2_download'})['ready'])
        dl.assert_not_called()


class TextureImage(AppTest):
    """The image a Tripo texture is made from: the concept by default, or one chosen after the model is made (the
    source image's Higgsfield references, any Higgsfield image, a file); also for a paid re-texture later."""

    def tripo_job(self, **kw):
        j = make_job(**dict({'image': 'input/obj.png', 'status': 'waiting', 'tripo': {'high_model_id': 'geo-1'}}, **kw))
        os.makedirs(os.path.join(j['out_dir'], 'input'), exist_ok=True)
        with open(os.path.join(j['out_dir'], 'input', 'obj.png'), 'wb') as f:
            f.write(PNG)
        return j

    def test_every_tripo_object_asks(self):
        j = server.new_job({'name': 'a1', 'image': PNG_URL})
        self.assertTrue(j['settings']['approveModel'])
        mv = server.new_job({'name': 'a2', 'image': PNG_URL, 'multiview': True})
        self.assertFalse(mv['settings']['approveModel'])                       # the four-views route stays as it was

    def test_choose_a_file_a_higgsfield_image_or_the_concept(self):
        j = self.tripo_job()
        r = server.texture_image_set(j, {'image': PNG_URL})
        self.assertEqual((r['texture_image'], j['texture_from']['label']), ('input/obj_texture1.png', 'your file'))
        self.assertTrue(os.path.isfile(os.path.join(j['out_dir'], 'input', 'obj_texture1.png')))
        gid = str(uuid.uuid4())
        server.HF['urls'][gid] = {'id': gid, 'url': 'https://d1.cloudfront.net/hf_x_%s.jpeg' % gid, 'thumb': '', 'ref': True}
        with mock.patch.object(server, 'hf_fetch', lambda url: PNG):
            r = server.texture_image_set(j, {'higgsfield_id': gid})
        self.assertEqual((r['texture_image'], j['texture_from']['label']), ('input/obj_texture2.jpg', 'a Higgsfield reference'))
        server.texture_image_set(j, {'source': 'concept'})
        self.assertIsNone(j['texture_image'])
        for bad in ({'higgsfield_id': 'nope'}, {'image': 'data:image/gif;base64,AAAA'}, {}):
            with self.assertRaises(ValueError, msg=bad):
                server.texture_image_set(j, bad)
        with self.assertRaises(ValueError):
            server.texture_image_set(self.tripo_job(status='tripo'), {'image': PNG_URL})       # running
        with self.assertRaises(ValueError):
            server.texture_image_set(self.tripo_job(mode='files'), {'image': PNG_URL})          # not a Tripo object

    def test_a_finished_object_gets_a_paid_card(self):
        j = self.tripo_job(status='done', tripo={'hd_model_id': 'hd-1'})
        server.texture_image_set(j, {'image': PNG_URL, 'retexture': True})
        c = [m for m in j['chat'] if m['role'] == 'confirm'][-1]
        self.assertEqual((c['state'], c['action']['type']), ('pending', 'retexture'))
        self.assertEqual(c['action']['params'], {'texture_image': 'input/obj_texture1.png', 'texture_label': 'your file'})
        self.assertIsNone(j.get('texture_image'))                                # the job's own choice is not touched
        with self.assertRaises(ValueError):
            server.texture_image_set(self.tripo_job(), {'image': PNG_URL, 'retexture': True})   # no textured model yet

    def run_with(self, j, **kw):
        got = {}

        def fake(image, *a, **k):
            got.update(image=os.path.normpath(image), align=k.get('texture_align'), paid=k.get('paid'), geometry=k.get('geometry_only'))
            return {'ok': True, 'hd_model_id': 'hd-2', 'high_model_id': 'geo-1', 'high_url': 'https://x/y.glb'}
        with mock.patch.object(server.tripo_agent, 'run', fake):
            server.run_tripo(j, **kw)
        return got

    def test_the_texture_step_uses_the_chosen_image(self):
        j = self.tripo_job()
        g = self.run_with(j)                                                     # nothing chosen: the concept
        self.assertTrue(g['image'].endswith(os.path.join('input', 'obj.png')))
        self.assertEqual(g['align'], 'original_image')
        j = self.tripo_job()
        server.texture_image_set(j, {'image': PNG_URL})
        self.assertTrue(self.run_with(j, geometry_only=True)['image'].endswith('obj.png'))   # the model is made from the concept
        g = self.run_with(j)
        self.assertTrue(g['image'].endswith(os.path.join('input', 'obj_texture1.png')))
        self.assertEqual(g['align'], 'geometry')
        self.assertIn('Texture from your file', ' '.join(j['log']))
        k = self.tripo_job(tripo={'hd_model_id': 'hd-1'})
        server.texture_image_set(k, {'image': PNG_URL})                         # a re-texture takes the image in its card
        g = self.run_with(k, paid={'action': 'retexture', 'attempt': 2, 'texture_image': 'input/obj_texture1.png', 'texture_label': 'your file'})
        self.assertTrue(g['image'].endswith(os.path.join('input', 'obj_texture1.png')))
        self.assertEqual(g['align'], 'geometry')
        g = self.run_with(k, paid={'action': 'retexture', 'attempt': 3, 'texture_image': '../../etc/x.png'})
        self.assertEqual(g['align'], 'original_image')                           # a path outside the object is never used

    def test_references_are_read_once_and_kept(self):
        gid = str(uuid.uuid4())
        j = self.tripo_job(higgsfield={'id': gid})
        ref = str(uuid.uuid4())
        fake = mock.Mock()
        fake.generation.return_value = {'prompt': 'p <<<image_1>>>', 'model': 'nano_banana_2',
                                        'refs': [{'id': ref, 'url': 'https://d1.cloudfront.net/hf_a_%s.png' % ref, 'thumb': 'https://d1.cloudfront.net/hf_a_%s_min.webp' % ref, 'kind': 'image_job'}]}
        with mock.patch.object(server, 'hf_api', lambda: fake):
            r = server.hf_refs(j)
            server.hf_refs(j)
        self.assertEqual(fake.generation.call_count, 1)
        self.assertEqual((r['refs'], r['prompt']), ([{'id': ref, 'kind': 'image_job'}], 'p <<<image_1>>>'))
        self.assertTrue(server.HF['urls'][ref]['ref'])
        self.assertEqual(server.hf_refs(self.tripo_job())['source'], False)        # not from Higgsfield: nothing to read

    def test_the_client_reads_references_from_a_generation(self):
        gid, a, b = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        resp = {'items': [{'id': gid, 'model': 'nano_banana_2', 'params': {'prompt': 'hello', 'input_images': [
            {'id': a, 'type': 'nano_banana_2_job', 'url': 'https://d8.cloudfront.net/u/hf_2026_%s.png' % a},
            {'id': b, 'type': 'media_input', 'url': 'https://d2.cloudfront.net/u/%s_resize.jpg' % b},
            {'id': str(uuid.uuid4()), 'type': 'image_job', 'url': 'https://evil.example/x.png'},
            {'id': a, 'type': 'image_job', 'url': 'https://d8.cloudfront.net/u/hf_dup_%s.png' % a}]}}]}
        with mock.patch.object(higgsfield_mcp, 'call', lambda tool, args: resp):
            g = higgsfield_mcp.generation(gid)
        self.assertEqual([r['id'] for r in g['refs']], [a, b])                    # foreign host and the repeat dropped
        self.assertTrue(g['refs'][0]['thumb'].endswith('%s_min.webp' % a))        # a generated image has a small one
        self.assertEqual(g['refs'][1]['thumb'], g['refs'][1]['url'])                # an upload has none
        with self.assertRaises(higgsfield_mcp.HfError):
            higgsfield_mcp.generation('not-a-uuid')


class DesignerPreview(AppTest):
    """The Designer sliders made small by the real sbsrender before Apply: same values as a real run, nothing of the
    object changes, refused where it cannot work."""

    def make(self, **kw):
        j = make_job(**dict({'settings': {'material': 'designer', 'sizeLog2': 12}, 'material': {'oxide_amount': 0.5}}, **kw))
        sub = os.path.join(j['out_dir'], 'substance')
        os.makedirs(os.path.join(sub, 'material'))
        for f in ('obj_BaseColor.png', 'obj_AO.png', 'obj_Curvature.png'):
            with open(os.path.join(sub, f), 'wb') as fh:
                fh.write(PNG)
        with open(os.path.join(j['out_dir'], 'pair.json'), 'w', encoding='utf-8') as f:
            json.dump({'basecolor': os.path.join(sub, 'obj_BaseColor.png')}, f)
        with open(os.path.join(sub, 'material', 'obj_auto.json'), 'w', encoding='utf-8') as f:
            json.dump({'values': {'sat_balance': [0.9, 0.95, 1.0], 'oxide_amount': 0.7, 'silver_bright': 0.97}}, f)
        return j

    def fake(self, sbs, inputs, dst, name, size, values):
        self.calls.append((inputs, dst, size, values))
        return {k: os.path.join(dst, '%s_%s.png' % (name, k)) for k in ('basecolor', 'roughness', 'metallic')}

    def setUp(self):
        super().setUp()
        self.calls = []
        for p in (mock.patch.object(server.run_prop, '_sbsrender', self.fake),
                  mock.patch.object(server.run_prop, 'find_sbsrender', lambda cfg: __file__)):
            p.start()
            self.addCleanup(p.stop)

    def test_values_in_the_order_of_a_real_run(self):
        j = self.make()
        r = server.material_preview(j, {'params': {'polish_amount': 0.9, 'oxide_amount': 0.2}})
        inputs, dst, size, values = self.calls[0]
        self.assertEqual(size, 10)                                                 # 1024 px
        self.assertEqual(values, {'sat_balance': [0.9, 0.95, 1.0], 'silver_bright': 0.97, 'oxide_amount': 0.2, 'polish_amount': 0.9})
        self.assertEqual(dst, os.path.join(j['out_dir'], 'substance', 'material', 'preview'))
        self.assertEqual(r['files']['basecolor'], 'substance/material/preview/obj_basecolor.png')
        self.assertEqual(j['material'], {'oxide_amount': 0.5})                    # nothing saved
        server.material_preview(j, {'params': {}})
        self.assertEqual(self.calls[1][3]['oxide_amount'], 0.5)                    # the saved value over the automatic one

    def test_the_designer_file_is_found_from_the_package_folder(self):
        # MenaProp.exe imports a bundled run_prop whose own folder has no designer/: the server must hand it the package
        # folder (PROP_ROOT) first, or the preview says "sbsrender is not on this computer" (0.19.1 - 0.20.0)
        self.assertEqual(os.environ.get('PROP_ROOT'), server.ROOT)
        self.assertEqual(os.path.normcase(server.run_prop.SBSAR), os.path.normcase(os.path.join(server.ROOT, 'designer', 'prop_material.sbsar')))
        self.assertTrue(os.path.isfile(server.run_prop.SBSAR))

    def test_refused_where_it_cannot_work(self):
        j = self.make()
        for bad in ({'nope': 1}, {'oxide_amount': 'x'}, {'oxide_color': [1, 2]}):
            with self.assertRaises(ValueError, msg=bad):
                server.material_preview(j, {'params': bad})
        for kw in ({'status': 'pipeline'}, {'settings': {'material': 'painter'}}):
            with self.assertRaises(ValueError, msg=kw):
                server.material_preview(self.make(**kw), {'params': {}})
        os.remove(os.path.join(j['out_dir'], 'substance', 'obj_AO.png'))
        with self.assertRaises(ValueError):
            server.material_preview(j, {'params': {}})
        self.assertEqual(self.calls, [])

    def test_one_at_a_time(self):
        j = self.make()
        server.PREVIEW_LOCKS.setdefault(j['id'], threading.Lock()).acquire()
        try:
            with self.assertRaises(ValueError):
                server.material_preview(j, {'params': {}})
        finally:
            server.PREVIEW_LOCKS[j['id']].release()
        server.material_preview(j, {'params': {}})
        self.assertEqual(len(self.calls), 1)


class ArchiveAndDelete(AppTest):
    """Archive: the app's list + Prism's omit list. Delete: Prism + Unity into the project's _deleted, the working
    folder to the Recycle Bin, the object out of the app here and on the other computers."""

    def setUp(self):
        super().setUp()
        self.proj = make_project('ProjAD')
        self.root = os.path.dirname(os.path.dirname(self.proj))
        shutil.rmtree(os.path.join(self.root, '03_Production'), ignore_errors=True)
        shutil.rmtree(os.path.join(self.root, '00_Pipeline', 'Configs'), ignore_errors=True)
        shutil.rmtree(os.path.join(self.root, '00_Pipeline', 'MenaProp'), ignore_errors=True)
        self.asset = os.path.join(self.root, '03_Production', 'Assets', 'Props', 'obj')
        os.makedirs(os.path.join(self.asset, 'Export', 'obj_model', 'v0001'))
        server.settings_set(prism_project=self.proj)
        server.PRISM_LIB.update(project=None, tree={'assets': [{'path': 'Props/obj'}, {'path': 'Props/lamp'}], 'folders': ['Props']})
        server.ARCH_CACHE.update(t=0, path=None, list=[])
        self.lib = mock.patch.object(server, 'prism_library', lambda **k: None)
        self.lib.start()
        self.addCleanup(self.lib.stop)
        self.addCleanup(server.SHARE.update, on=False, dir='')

    def omits(self):
        with open(os.path.join(self.root, '00_Pipeline', 'Configs', 'omits.json'), encoding='utf-8') as f:
            return json.load(f)['asset']

    def test_archive_writes_prisms_omit_list(self):
        j = make_job()
        r = server.archive_set({'asset_paths': ['Props/obj'], 'on': True})
        self.assertEqual((r['archived'], r['prism']), (['Props/obj'], True))
        self.assertEqual(self.omits(), ['Props\\obj'])
        self.assertIn('Archived', j['log'][-1])
        self.assertEqual(server.archive_set({'asset_paths': ['Props/obj'], 'on': False})['archived'], [])
        self.assertEqual(self.omits(), [])
        for bad in ([], None, ['../x'], ['a b']):
            with self.assertRaises(ValueError, msg=bad):
                server.archive_set({'asset_paths': bad, 'on': True})

    def test_archive_without_a_prism_project_stays_in_the_app(self):
        server.settings_set(prism_project=None)
        r = server.archive_set({'asset_paths': ['Props/obj'], 'on': True})
        self.assertEqual((r['archived'], r['prism']), (['Props/obj'], False))
        self.assertEqual(server.settings_get()['archived'], ['Props/obj'])
        self.assertFalse(os.path.exists(os.path.join(self.root, '00_Pipeline', 'Configs', 'omits.json')))

    def test_a_moved_asset_stays_archived(self):
        make_job()
        server.archive_set({'asset_paths': ['Props/obj'], 'on': True})
        server.asset_move({'asset_path': 'Props/obj', 'folder': 'Props/Nav'})
        self.assertEqual(self.omits(), ['Props\\Nav\\obj'])

    def test_delete_everywhere(self):
        j = make_job()
        server.archive_set({'asset_paths': ['Props/obj'], 'on': True})
        dry = server.asset_delete({'asset_path': 'Props/obj', 'dry': True})
        self.assertEqual((dry['prism'], dry['unity'], dry['objects'], dry['local']), (True, False, ['obj'], 1))
        self.assertTrue(os.path.isdir(self.asset) and server.job(j['id']))                     # a dry run changes nothing
        with mock.patch.object(server.trash, 'recycle') as rb:
            r = server.asset_delete({'asset_path': 'Props/obj'})
        rb.assert_called_once_with(j['out_dir'])
        self.assertEqual(r['done'], ['Prism asset', 'app', 'Recycle Bin'])
        self.assertFalse(os.path.exists(self.asset))
        self.assertTrue(r['trash'].startswith(os.path.join(self.root, '00_Pipeline', 'MenaProp', '_deleted')))
        self.assertTrue(os.path.isdir(os.path.join(r['trash'], 'prism', 'Props', 'obj', 'Export')))
        self.assertIsNone(server.job(j['id']))
        self.assertEqual([a['path'] for a in server.PRISM_LIB['tree']['assets']], ['Props/lamp'])
        self.assertEqual(self.omits(), [])                                                      # not left in Prism's list
        with self.assertRaises(ValueError):
            server.asset_delete({'asset_path': 'Props/obj'})                                    # nothing left there

    def test_a_recycle_bin_failure_is_reported_not_hidden(self):
        make_job()
        with mock.patch.object(server.trash, 'recycle', side_effect=OSError('no')):
            r = server.asset_delete({'asset_path': 'Props/obj'})
        self.assertNotIn('Recycle Bin', r['done'])
        self.assertIn('still there', r['warnings'][0])

    def test_busy_objects_are_not_deleted(self):
        make_job(status='pipeline')
        with self.assertRaises(ValueError):
            server.asset_delete({'asset_path': 'Props/obj'})
        self.assertTrue(os.path.isdir(self.asset))

    def test_the_other_computers_drop_a_deleted_object(self):
        sroot = os.path.join(self.root, '00_Pipeline', 'MenaProp', 'objects')
        os.makedirs(sroot)
        server.SHARE.update(on=True, dir=sroot)
        j = make_job()
        server.share_tomb_add([j['id']])
        self.assertEqual(server.share_tombs(sroot), {j['id']})
        with mock.patch.object(server.shared, 'available', lambda s: ''), mock.patch.object(server.shared, 'root', lambda s: sroot):
            server.share_sync()
        self.assertIsNone(server.job(j['id']))
        self.assertTrue(os.path.isdir(j['out_dir']))                                            # its files are not touched

    def test_only_objects_put_in_the_cloud_go_to_the_drive(self):
        """2026-12-06: the drive being on does not share every object; the cloud symbol does, one object at a time."""
        sroot = os.path.join(self.root, '00_Pipeline', 'MenaProp', 'objects')
        os.makedirs(sroot)
        a, b = make_job(name='mine'), make_job(name='shareme')
        patches = (mock.patch.object(server.shared, 'available', lambda s: ''), mock.patch.object(server.shared, 'root', lambda s: sroot),
                   mock.patch.object(server, 'backup_due', lambda j, sdir: False))
        with patches[0], patches[1], patches[2]:
            server.share_sync()
            self.assertEqual(os.listdir(sroot), [])                                              # nothing shared by itself
            self.assertEqual(server.public(a)['cloud'], 'off')
            server.settings_set(prism_project=os.path.join(self.root, '00_Pipeline', 'pipeline.json'))
            self.assertEqual(server.cloud_share(b), {'ok': True})
            self.assertTrue(server.settings_get().get('share'))                                 # the drive was turned on
            server.share_sync()
        self.assertEqual(os.listdir(sroot), [b['id']])
        self.assertEqual((b['cloud'], server.public(b)['cloud']), (True, 'on'))
        self.assertNotIn('cloud', a)
        os.makedirs(os.path.join(sroot, a['id']))                                               # on the drive from before 0.25
        with open(os.path.join(sroot, a['id'], 'object.json'), 'w') as f:
            json.dump({'id': a['id'], 'name': 'mine', 'updated': 1}, f)
        with patches[0], patches[1], patches[2]:
            server.share_sync()
        self.assertTrue(a.get('cloud'))                                                          # already shared: shown as in the cloud
        server.SHARE.update(on=False, dir='')


class Schedule(AppTest):
    def test_idle_job_is_queued(self):
        j = make_job()
        self.assertTrue(server.schedule(j, 'material'))
        self.assertEqual((j['status'], j['resume'], j['from_chat']), ('queued', 'material', True))
        self.assertTrue(server.WAKE.is_set())

    def test_running_job_gets_one_followup_bigger_wins(self):
        j = make_job(status='pipeline')
        self.assertFalse(server.schedule(j, 'material'))
        self.assertEqual(j['followup'], 'material')
        server.schedule(j, 'prism')
        self.assertEqual(j['followup'], 'material')
        server.schedule(j, 'paid')
        self.assertEqual(j['followup'], 'paid')
        server.schedule(j, 'pipeline')
        self.assertEqual(j['followup'], 'paid')
        self.assertEqual(j['status'], 'pipeline')


# ====================================================================== chat.py
class ChatModule(unittest.TestCase):
    def test_tool_detail(self):
        self.assertEqual(chat.tool_detail('Bash', {'command': 'ls\n-la', 'file_path': 'x'}), 'ls -la')
        self.assertEqual(chat.tool_detail('Read', {'file_path': 'C:\\runs\\obj\\obj_preview_front.png'}), 'obj_preview_front.png')
        self.assertEqual(chat.tool_detail('Glob', {'path': 'C:/runs/obj/'}), 'obj')
        self.assertEqual(chat.tool_detail('WebSearch', {'query': 'q' * 300}), 'q' * 120)
        self.assertEqual(chat.tool_detail('X', None), '')
        self.assertEqual(chat.tool_detail('X', {'other': 1}), '')
        self.assertEqual(chat.tool_detail('Skill', {'skill': 'pdf'}), 'pdf')

    @staticmethod
    def state(s):
        prefix = '[App state, not from the user: '
        assert s.startswith(prefix) and s.endswith(']')
        return json.loads(s[len(prefix):-1])

    def test_state_block_model_source(self):
        base = {'name': 'cup', 'status': 'done', 'settings': {'faceLimit': 5000}}
        st = self.state(chat.state_block(dict(base, mode='tripo', provider='tripo', tripo={'hd_model_id': 'm'}), {'a': 1}))
        self.assertEqual(st['model_source'], 'Tripo')
        self.assertTrue(st['has_hd_model'])
        self.assertEqual(st['material_now'], {'a': 1})
        st = self.state(chat.state_block(dict(base, mode='tripo', provider='hunyuan', hunyuan={'model': 'hy-3d-3.6'}), {}))
        self.assertEqual(st['model_source'], 'Hunyuan 3D (hy-3d-3.6)')
        self.assertTrue(st['has_hd_model'])
        st = self.state(chat.state_block(dict(base, mode='files', provider=None), {}))
        self.assertEqual(st['model_source'], 'own files')
        self.assertFalse(st['has_hd_model'])
        self.assertIsNone(st['prism_last'])
        st = self.state(chat.state_block(dict(base, mode='tripo', prism={'project_name': 'NG', 'asset_path': 'Props/cup',
                                                                         'product': 'cup_model', 'version': 'v0003',
                                                                         'history': []}), {}))
        self.assertEqual(st['prism_last'], {'project_name': 'NG', 'asset_path': 'Props/cup', 'product': 'cup_model',
                                            'version': 'v0003'})

    def test_master_state(self):
        runs = os.path.join(_TMP, 'runs_ms')
        jobs = [{'name': 'a', 'mode': 'tripo', 'provider': 'tripo', 'out_dir': os.path.join(runs, 'a_tripo'), 'status': 'done',
                 'chat': [{'role': 'user', 'text': 'hi'}, {'role': 'note', 'text': 'n'},
                          {'role': 'confirm', 'text': 'New model', 'state': 'pending'},
                          {'role': 'assistant', 'text': 'x' * 900}, {'role': 'user', 'text': 'cam?', 'th': 't1'}],
                 'threads': [{'id': 't1', 'title': 'Cam'}], 'prism': {'version': 'v0002'}},
                {'name': 'b', 'mode': 'tripo', 'provider': 'hunyuan', 'out_dir': os.path.join(runs, 'b_tripo')},
                {'name': 'c', 'mode': 'files', 'provider': None, 'out_dir': os.path.join(runs, 'sub', 'c_tripo')}]
        st = self.state(chat.master_state(jobs, {'oxide_amount': 0.85}, runs))
        objs = {o['name']: o for o in st['objects']}
        self.assertEqual((objs['a']['model_source'], objs['b']['model_source'], objs['c']['model_source']),
                         ('Tripo', 'Hunyuan 3D', 'own files'))
        self.assertEqual(objs['c']['folder'], 'sub/c_tripo')
        self.assertEqual(objs['a']['pending_confirmations'], ['New model'])
        self.assertEqual(objs['a']['prism_last'], 'v0002')
        conv = {c['conversation']: c for c in objs['a']['conversations']}           # every conversation, notes left out
        self.assertEqual([m['from'] for m in conv['Main']['last_messages']], ['user', 'assistant'])
        self.assertEqual(len(conv['Main']['last_messages'][-1]['text']), 400)
        self.assertEqual([m['text'] for m in conv['Cam']['last_messages']], ['cam?'])
        self.assertTrue(conv['Cam']['transcript'].endswith(os.path.join('a_tripo', 'chat', 't1.md')))
        self.assertEqual(st['material_defaults'], {'oxide_amount': 0.85})

    def test_paid_tools(self):
        for t in ('mcp__tripo__tripo_image_to_model', 'mcp__tripo__tripo_multiview_to_model',
                  'mcp__tripo__tripo_generate_multiview_images', 'mcp__tripo__tripo_texture_model',
                  'mcp__tripo__tripo_text_to_model', 'mcp__tripo__tripo_smart_low_poly_model',
                  'mcp__claude_ai_Higgsfield__generate_image', 'mcp__claude_ai_Higgsfield__generate_video',
                  'mcp__claude_ai_Higgsfield__generate_3d', 'mcp__claude_ai_Higgsfield__media_upload',
                  'mcp__claude_ai_Higgsfield__delete_project'):
            self.assertIn(t, chat.PAID_TOOLS)
        for t in ('list_projects', 'show_generation_by_ids', 'list_workspaces', 'list_project_assets', 'balance',
                  'show_generations'):
            self.assertNotIn('mcp__claude_ai_Higgsfield__' + t, chat.PAID_TOOLS)
        for t in ('mcp__tripo__tripo_get_model_task', 'mcp__tripo__tripo_get_model_asset',
                  'mcp__tripo__tripo_list_model_tasks'):
            self.assertNotIn(t, chat.PAID_TOOLS)
        self.assertEqual(len(set(chat.PAID_TOOLS)), len(chat.PAID_TOOLS))

    def test_actions_and_paid(self):
        self.assertEqual(set(chat.PAID), {'regenerate', 'retexture', 'new_object'})
        self.assertTrue(set(chat.PAID) <= set(chat.ACTIONS))
        self.assertEqual(chat.SCHEMA['properties']['actions']['items']['properties']['type']['enum'], list(chat.ACTIONS))


class FakeProc:
    def __init__(self, events, rc=0, stderr=''):
        self.stdout = iter([json.dumps(e) + '\n' for e in events] + ['not json\n'])
        self.stderr = io.StringIO(stderr)
        self.returncode = rc
        self.pid = 0

    def wait(self):
        return self.returncode

    def poll(self):
        return self.returncode

    def kill(self):
        pass


class ClaudeCommandLine(unittest.TestCase):
    """chat._claude and tripo_agent.run build the Claude Code command line; Popen is faked, nothing is started."""

    def popen(self, events, rc=0):
        self.cmds = []

        def fake(cmd, **kw):
            self.cmds.append((cmd, kw))
            return FakeProc(events, rc)
        p = mock.patch('subprocess.Popen', fake)
        p.start()
        self.addCleanup(p.stop)

    @staticmethod
    def arg(cmd, flag):
        return cmd[cmd.index(flag) + 1] if flag in cmd else None

    def test_chat_plan_mode_and_blocked_tools(self):
        tools = []
        self.popen([{'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'name': 'Read', 'input': {'file_path': 'C:/r/x.png'}},
            {'type': 'tool_use', 'name': 'StructuredOutput', 'input': {}}]}},
            {'type': 'result', 'duration_ms': 1200, 'num_turns': 3,
             'structured_output': {'reply': 'ok', 'actions': []}, 'session_id': 'S2'}])
        progress = []
        out, session, meta = chat._claude('claude', 'msg', 'sys', chat.SCHEMA, _TMP, 'S1', progress.append,
                                          {'mode': 'plan', 'model': 'opus', 'effort': 'high', 'on_tool': tools.append}, 5)
        cmd, kw = self.cmds[0]
        self.assertEqual(self.arg(cmd, '--permission-mode'), 'plan')
        self.assertEqual(self.arg(cmd, '--resume'), 'S1')
        self.assertEqual(self.arg(cmd, '--model'), 'opus')
        self.assertEqual(self.arg(cmd, '--effort'), 'high')
        self.assertIsNotNone(self.arg(cmd, '--json-schema'))
        blocked = self.arg(cmd, '--disallowedTools').split(',')
        self.assertEqual(set(blocked), set(chat.PAID_TOOLS) | {'mcp__menaprop'})       # the app's own MCP server: never in its chats
        self.assertEqual(kw['cwd'], _TMP)
        self.assertNotIn('ANTHROPIC_API_KEY', kw['env'])
        self.assertEqual(out, {'reply': 'ok', 'actions': []})
        self.assertEqual(session, 'S2')
        self.assertEqual((meta['ms'], meta['turns']), (1200, 3))
        self.assertEqual(tools, [{'name': 'Read', 'detail': 'x.png'}])
        self.assertIn('is looking at files', progress)

    def test_chat_other_modes_fall_back_to_bypass(self):
        for mode in (None, 'dontAsk', 'acceptEdits', 'bypassPermissions'):
            self.popen([{'type': 'result', 'result': '{"reply": "r"}'}])
            out, _, _ = chat._claude('claude', 'm', 's', chat.SCHEMA, _TMP, None, lambda *_: None,
                                     {'mode': mode, 'effort': 'bogus'}, 5)
            cmd = self.cmds[0][0]
            self.assertEqual(self.arg(cmd, '--permission-mode'), 'bypassPermissions', mode)
            self.assertNotIn('--effort', cmd)
            self.assertNotIn('--resume', cmd)
            self.assertEqual(out, {'reply': 'r'})

    def test_chat_raw_slash_command(self):
        self.popen([{'type': 'result', 'result': 'plain text'}])
        out, _, _ = chat._claude('claude', '/compact', 's', chat.SCHEMA, _TMP, None, lambda *_: None, {'raw': True}, 5)
        self.assertNotIn('--json-schema', self.cmds[0][0])
        self.assertEqual(out, {'reply': 'plain text'})

    def test_chat_no_result(self):
        self.popen([], rc=1)
        with self.assertRaises(RuntimeError):
            chat._claude('claude', 'm', 's', chat.SCHEMA, _TMP, None, lambda *_: None, {}, 5)

    def allowed(self, cmd):
        i = cmd.index('--allowedTools') + 1
        out = []
        while not cmd[i].startswith('--'):
            out.append(cmd[i])
            i += 1
        return out

    def tripo_run(self, image, **kw):
        res = {'type': 'result', 'structured_output': {'ok': True, 'hd_model_id': 'm2', 'high_url': 'https://x/y.glb'}}
        self.popen([res])
        with mock.patch.object(tripo_agent, 'find_claude', return_value='claude'):
            out = tripo_agent.run(image, 'mp-cup-abc', 1000000, os.path.join(_TMP, 'agent'), lambda *a: None, **kw)
        self.assertEqual(out['hd_model_id'], 'm2')
        cmd = self.cmds[0][0]
        return cmd[cmd.index('-p') + 1], self.allowed(cmd)

    def image(self):
        img = os.path.join(_TMP, 'concept.png')
        with open(img, 'wb') as f:
            f.write(PNG)
        return img

    def test_tripo_resume_with_model_is_free(self):
        text, allowed = self.tripo_run(self.image(), existing={'hd_model_id': 'm1'})
        self.assertEqual(allowed, tripo_agent.ASSETS_ONLY)
        self.assertIn('do NOT start any\nmodel, texture or image task', text)
        self.assertNotIn('tripo_image_to_model', text)
        # 2026-12-10: tripo_get_model_asset gives no model_url any more; the file comes from an export of that model
        self.assertIn('tripo_export_model(source_model_id=<m1>, format="glb"', text)
        self.assertIn('idempotency_key="mp-export-glb-<m1>"', text)
        self.assertIn('tripo_get_model_export(export_id=<task.export_id', text)
        uid = '01a260b0-a3bc-7336-bc43-0ad432ef98f2'
        t2 = tripo_agent.assets_prompt(uid, 'fbx')
        self.assertIn('source_model_id="%s", format="fbx", texture_packaging="embedded"' % uid, t2)
        self.assertIn('idempotency_key="mp-export-fbx-%s"' % uid, t2)

    def test_every_new_model_is_exported_not_read_from_the_asset(self):
        img = self.image()
        for kw in ({}, {'geometry_only': True}, {'character': True}):
            text, allowed = self.tripo_run(img, **kw)
            self.assertNotIn('model_url', text, kw)
            self.assertIn('tripo_export_model(', text, kw)
            self.assertIn('format="fbx"' if kw.get('character') else 'format="glb"', text, kw)
            for t in tripo_agent.EXPORT_TOOLS:
                self.assertIn(t, allowed, kw)
        for kind in ('p1', 'p2', 'remesh'):
            c = tripo_agent.candidates_prompt(kind, [(1, 3000)], 'k', 1, 'C:/x.png', 10, 'image/png', 'm9')
            self.assertNotIn('model_url', c)
            self.assertIn('format="fbx"' if kind == 'p2' else 'format="glb"', c)

    def test_tripo_new_and_paid(self):
        img = self.image()
        text, allowed = self.tripo_run(img)
        self.assertEqual(allowed, tripo_agent.ALLOWED)
        self.assertIn('idempotency_key="mp-cup-abc-hdtex-01"', text)
        text, allowed = self.tripo_run(img, existing={'hd_model_id': 'm1'},
                                       paid={'action': 'retexture', 'attempt': 3, 'texture_prompt': 'gold'})
        self.assertIn('source_model_id="m1"', text)
        self.assertIn('-retex-03', text)
        self.assertIn('prompt_text="gold"', text)
        text, allowed = self.tripo_run(img, paid={'action': 'regenerate', 'attempt': 4, 'highFaces': 30000})
        self.assertIn('-hdtex-04', text)
        self.assertIn('face_limit=30000', text)

    def test_tripo_multiview_first_run(self):
        views = os.path.join(_TMP, 'views_new')
        text, allowed = self.tripo_run(self.image(), multiview=True, views_dir=views)
        self.assertTrue(set(tripo_agent.MULTIVIEW_TOOLS) <= set(allowed))
        self.assertIn('-views-01', text)
        self.assertIn('-mvhd-01', text)
        self.assertTrue(os.path.isdir(views))

    def test_tripo_retexture_without_model(self):
        self.popen([])
        with mock.patch.object(tripo_agent, 'find_claude', return_value='claude'):
            with self.assertRaises(RuntimeError):
                tripo_agent.run(self.image(), 'k', 1000, os.path.join(_TMP, 'agent'), lambda *a: None,
                                existing={}, paid={'action': 'retexture'})
        self.assertEqual(self.cmds, [])

    def test_tripo_no_claude(self):
        with self.assertRaises(RuntimeError):
            tripo_agent.run(self.image(), 'k', 1000, os.path.join(_TMP, 'agent'), lambda *a: None)


# ====================================================================== tripo_agent prompts
class TripoPrompts(unittest.TestCase):
    def test_prompt_keys_change_with_attempt(self):
        a = tripo_agent.prompt('C:\\x\\a.png', 10, 'image/png', 'mp-cup-1', 1000000)
        b = tripo_agent.prompt('C:\\x\\a.png', 10, 'image/png', 'mp-cup-1', 1000000, mode='regenerate', attempt=2)
        self.assertIn('idempotency_key="mp-cup-1-hdtex-01"', a)
        self.assertIn('idempotency_key="mp-cup-1-hdtex-02"', b)
        self.assertNotIn('hdtex-01', b)
        for t in (a, b):
            self.assertIn('tripo_image_to_model(', t)
            self.assertNotIn('tripo_texture_model(', t)
            self.assertIn('C:/x/a.png', t)
            self.assertIn('face_limit=1000000', t)

    def test_texture_and_retexture(self):
        t = tripo_agent.prompt('a.png', 10, 'image/png', 'k', 1000, untextured_hd='hd1', mode='texture')
        self.assertIn('tripo_texture_model(source_model_id="hd1"', t)
        self.assertIn('-hdtexture-01', t)
        self.assertNotIn('tripo_image_to_model(', t)
        r1 = tripo_agent.prompt('a.png', 10, 'image/png', 'k', 1000, untextured_hd='hd1', mode='retexture', attempt=2,
                                texture_quality='detailed')
        r2 = tripo_agent.prompt('a.png', 10, 'image/png', 'k', 1000, untextured_hd='hd1', mode='retexture', attempt=3)
        self.assertIn('-retex-02', r1)
        self.assertIn('-retex-03', r2)
        self.assertIn('texture_quality="detailed"', r1)
        self.assertIn('image_key=<object_key>', r1)
        q = tripo_agent.prompt('a.png', 10, 'image/png', 'k', 1000, untextured_hd='hd1', mode='retexture',
                               texture_quality='ultra', texture_prompt='brass "body"')
        self.assertIn('texture_quality="standard"', q)                 # unknown quality falls back
        self.assertIn('no upload needed', q)
        self.assertIn('prompt_text="brass \\"body\\""', q)

    def views(self, names):
        d = tempfile.mkdtemp(dir=_TMP)
        for n in names:
            with open(os.path.join(d, n + '.jpeg'), 'wb') as f:
                f.write(b'x' * (10 + len(n)))
        return d

    def test_multiview_generates_views_when_missing(self):
        d = self.views(['front', 'left', 'back'])           # only three: the views are made again
        t = tripo_agent.multiview_prompt('C:\\c.png', 10, 'image/png', 'k', 500000, d, attempt=2)
        self.assertIn('tripo_generate_multiview_images(image_key=<object_key>, idempotency_key="k-views-02")', t)
        self.assertIn('tripo_multiview_to_model(', t)
        self.assertIn('idempotency_key="k-mvhd-02"', t)
        self.assertIn('tripo_create_image_upload_grant', t)

    def test_multiview_skips_generation_with_four_views(self):
        d = self.views(['front', 'left', 'back', 'right'])
        t = tripo_agent.multiview_prompt('C:\\c.png', 10, 'image/png', 'k', 500000, d, attempt=3)
        self.assertNotIn('tripo_generate_multiview_images', t)
        self.assertIn('tripo_multiview_to_model(', t)
        self.assertIn('idempotency_key="k-mvhd-03"', t)
        self.assertNotIn('-views-', t)
        for v, size in (('front', 15), ('left', 14), ('back', 14), ('right', 15)):
            self.assertIn('%s/%s.jpeg" (%d bytes)' % (d.replace('\\', '/'), v, size), t)
        self.assertNotIn('C:/c.png', t)                                # the concept image is not uploaded again

    def test_paid_tools_blocked_in_chats_are_the_ones_the_agent_uses(self):
        for t in ('tripo_image_to_model', 'tripo_texture_model', 'tripo_multiview_to_model',
                  'tripo_generate_multiview_images'):
            self.assertIn('mcp__tripo__' + t, chat.PAID_TOOLS)
            self.assertIn('mcp__tripo__' + t, tripo_agent.ALLOWED + tripo_agent.MULTIVIEW_TOOLS)
        # a resume only exports the model that exists: no paid tool on its list
        self.assertEqual(tripo_agent.ASSETS_ONLY, ['mcp__tripo__tripo_get_model_task', 'Bash(sleep:*)',
                                                   'mcp__tripo__tripo_export_model', 'mcp__tripo__tripo_get_model_export'])
        self.assertFalse(set(tripo_agent.ASSETS_ONLY) & {'mcp__tripo__' + t for t in (
            'tripo_image_to_model', 'tripo_texture_model', 'tripo_multiview_to_model', 'tripo_generate_multiview_images')})


# ====================================================================== hunyuan3d (call is always patched)
class FakeTime:
    def __init__(self):
        self.t, self.sleeps = 1000.0, []

    def time(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


class Hunyuan(unittest.TestCase):
    CFG = {'api_key': 'k-test', 'model': 'hy-3d-3.6', 'tex_res': '4k', 'base': 'https://example.invalid'}

    def setUp(self):
        self.cfg_file = os.path.join(tempfile.mkdtemp(dir=_TMP), 'hunyuan.json')
        for p in (mock.patch.object(hunyuan3d, 'CONFIG', self.cfg_file), mock.patch.dict(os.environ)):
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop('HUNYUAN_API_KEY', None)

    def write(self, d):
        with open(self.cfg_file, 'w', encoding='utf-8') as f:
            json.dump(d, f)

    def test_settings_without_key(self):
        self.assertFalse(hunyuan3d.configured())
        self.assertEqual(hunyuan3d.settings()['model'], 'hy-3d-3.6')
        self.write({'api_key': '', 'model': '', 'secret': 'x'})
        self.assertFalse(hunyuan3d.configured())
        self.assertEqual(hunyuan3d.settings()['model'], 'hy-3d-3.6')
        self.assertNotIn('secret', hunyuan3d.settings())

    def test_settings_with_key(self):
        self.write({'api_key': 'abc', 'tex_res': '8k'})
        self.assertTrue(hunyuan3d.configured())
        self.assertEqual(hunyuan3d.settings()['tex_res'], '8k')
        os.environ['HUNYUAN_API_KEY'] = 'env-key'
        self.assertEqual(hunyuan3d.settings()['api_key'], 'env-key')

    def test_ensure_template_keeps_a_key(self):
        hunyuan3d.ensure_template()
        with open(self.cfg_file, encoding='utf-8') as f:
            self.assertEqual(json.load(f)['api_key'], '')
        self.write({'api_key': 'keep-me'})
        hunyuan3d.ensure_template()
        with open(self.cfg_file, encoding='utf-8') as f:
            self.assertEqual(json.load(f)['api_key'], 'keep-me')

    def test_call_refuses_before_network(self):
        with self.assertRaises(hunyuan3d.HunyuanError):
            hunyuan3d.call('/v1/api/3d/query', {}, dict(self.CFG, api_key=''))
        with self.assertRaises(hunyuan3d.HunyuanError):
            hunyuan3d.call('/v1/api/3d/query', {}, dict(self.CFG, base='http://example.invalid'))

    def image(self, n=100):
        p = os.path.join(os.path.dirname(self.cfg_file), 'img.png')
        with open(p, 'wb') as f:
            f.write(b'\x89PNG' + b'a' * n)
        return p

    def test_submit_body(self):
        img = self.image()
        with mock.patch.object(hunyuan3d, 'call', return_value={'id': 'job-1', 'status': 'queued'}) as c:
            self.assertEqual(hunyuan3d.submit(img, 500, cfg=self.CFG), 'job-1')
        path, body, cfg = c.call_args.args[:3]
        self.assertEqual(path, '/v1/api/3d/submit')
        self.assertEqual(base64.b64decode(body['image_base64']), b'\x89PNG' + b'a' * 100)
        self.assertEqual({k: v for k, v in body.items() if k != 'image_base64'},
                         {'model': 'hy-3d-3.6', 'generate_type': 'Normal', 'face_count': 1000, 'enable_pbr': True,
                          'tex_res': '4k', 'tex_fmt': 'png'})
        with mock.patch.object(hunyuan3d, 'call', return_value={'id': 'j'}) as c:
            hunyuan3d.submit(img, 5000000, pbr=False, cfg=self.CFG)
        self.assertEqual(c.call_args.args[1]['face_count'], 2000000)
        self.assertFalse(c.call_args.args[1]['enable_pbr'])

    def test_submit_refusals(self):
        with mock.patch.object(hunyuan3d, 'call', return_value={'status': 'queued'}):
            with self.assertRaises(hunyuan3d.HunyuanError):
                hunyuan3d.submit(self.image(), 1000, cfg=self.CFG)
        with mock.patch.object(hunyuan3d, 'call') as c:
            with self.assertRaises(hunyuan3d.HunyuanError):
                hunyuan3d.submit(self.image(6 * 1024 * 1024), 1000, cfg=self.CFG)
            c.assert_not_called()

    def test_wait_completed(self):
        ft, steps = FakeTime(), []
        replies = [{'status': 'queued'}, {'status': 'in_progress'}, {'status': 'in_progress'},
                   {'status': 'completed', 'data': [{'type': 'obj', 'url': 'u-obj'}, {'type': 'GLB', 'url': 'u-glb'}]}]
        with mock.patch.object(hunyuan3d, 'call', side_effect=replies) as c, mock.patch.object(hunyuan3d, 'time', ft):
            self.assertEqual(hunyuan3d.wait('job-1', on_step=steps.append, cfg=self.CFG), ('u-glb', 'glb'))
        self.assertEqual(c.call_args.args[:2], ('/v1/api/3d/query', {'model': 'hy-3d-3.6', 'id': 'job-1'}))
        self.assertEqual(steps, ['Hunyuan: queued', 'Hunyuan: making the model', 'Hunyuan: model ready'])
        self.assertEqual(ft.sleeps, [10, 10, 10])

    def test_wait_failed(self):
        for err in ('bad image', {'message': 'bad image'}):
            with mock.patch.object(hunyuan3d, 'call', return_value={'status': 'failed', 'error': err}), \
                    mock.patch.object(hunyuan3d, 'time', FakeTime()):
                with self.assertRaisesRegex(hunyuan3d.HunyuanError, 'bad image'):
                    hunyuan3d.wait('job-1', cfg=self.CFG)

    def test_wait_completed_without_model(self):
        with mock.patch.object(hunyuan3d, 'call', return_value={'status': 'completed', 'data': [{'type': 'obj', 'url': 'u'}]}), \
                mock.patch.object(hunyuan3d, 'time', FakeTime()):
            with self.assertRaisesRegex(hunyuan3d.HunyuanError, 'obj'):
                hunyuan3d.wait('job-1', cfg=self.CFG)

    def test_wait_timeout_and_stop(self):
        ft = FakeTime()
        with mock.patch.object(hunyuan3d, 'call', return_value={'status': 'in_progress'}) as c, \
                mock.patch.object(hunyuan3d, 'time', ft):
            with self.assertRaisesRegex(hunyuan3d.HunyuanError, 'timed out'):
                hunyuan3d.wait('job-1', timeout_s=60, poll_s=10, cfg=self.CFG)
        self.assertEqual(c.call_count, 6)
        with mock.patch.object(hunyuan3d, 'call') as c, mock.patch.object(hunyuan3d, 'time', FakeTime()):
            with self.assertRaisesRegex(hunyuan3d.HunyuanError, 'cancelled'):
                hunyuan3d.wait('job-1', cfg=self.CFG, stop=lambda: True)
            c.assert_not_called()

    def test_result_url_prefers_glb(self):
        self.assertEqual(hunyuan3d.result_url({'data': [{'type': 'fbx', 'url': 'f'}, {'type': 'glb', 'url': 'g'}]}), ('g', 'glb'))
        self.assertEqual(hunyuan3d.result_url({'data': [{'type': 'fbx', 'url': 'f'}, {'type': 'glb', 'url': ''}]}), ('f', 'fbx'))
        self.assertEqual(hunyuan3d.result_url({'data': [{'type': 'obj', 'url': 'o'}, {'type': 'usdz'}]}), (None, 'obj,usdz'))
        self.assertEqual(hunyuan3d.result_url({}), (None, ''))


# ====================================================================== higgsfield_mcp (no network: call / _http patched)
class Higgsfield(unittest.TestCase):
    WS = '11111111-1111-1111-1111-111111111111'
    FOLDER = '22222222-2222-2222-2222-222222222222'

    def setUp(self):
        self.auth = os.path.join(tempfile.mkdtemp(dir=_TMP), 'hf_auth.bin')
        for p in (mock.patch.object(higgsfield_mcp, 'AUTH_FILE', self.auth),
                  mock.patch.dict(higgsfield_mcp.SESSION, {'id': None, 't': 0})):
            p.start()
            self.addCleanup(p.stop)

    def test_ok_url(self):
        for u in ('https://d1abc.cloudfront.net/u/a.png', 'https://d1.cloudfront.net/a.JPG', 'https://d1.cloudfront.net/a.jpeg',
                  'https://d1.cloudfront.net/a.webp', 'https://d1.cloudfront.net/a.png?Signature=x&e=.exe',
                  'https://cdn.higgsfield.ai/a.png'):
            self.assertTrue(higgsfield_mcp.ok_url(u), u)
        for u in ('http://d1.cloudfront.net/a.png', 'https://example.com/a.png', 'https://cloudfront.net.evil.com/a.png',
                  'https://evilcloudfront.net/a.png', 'https://cloudfront.net/a.png', 'https://d1.cloudfront.net/a.svg',
                  'https://d1.cloudfront.net/a.png.exe', 'https://d1.cloudfront.net/', 'https://d1.cloudfront.net@evil.com/a.png',
                  'file:///C:/a.png', 'ftp://d1.cloudfront.net/a.png', None, '', 'https://[::1/a.png'):
            self.assertFalse(higgsfield_mcp.ok_url(u), u)

    def test_call_refuses_non_read_tools(self):
        with mock.patch.object(higgsfield_mcp, '_session', side_effect=AssertionError('no session')), \
                mock.patch.object(higgsfield_mcp, '_rpc', side_effect=AssertionError('no rpc')):
            for t in ('generate_image', 'generate_video', 'media_upload', 'delete_project', 'select_workspace', ''):
                with self.assertRaises(higgsfield_mcp.HfError, msg=t):
                    higgsfield_mcp.call(t, {})
        self.assertEqual(set(higgsfield_mcp.READ), {'list_workspaces', 'list_projects', 'list_folders',
                                                    'list_project_assets', 'job_display', 'balance'})

    def test_call_parses_results(self):
        with mock.patch.object(higgsfield_mcp, '_session'), mock.patch.object(higgsfield_mcp, '_rpc') as rpc:
            rpc.return_value = {'structuredContent': {'a': 1}}
            self.assertEqual(higgsfield_mcp.call('list_workspaces', {}), {'a': 1})
            rpc.return_value = {'content': [{'type': 'text', 'text': '{"b": '}, {'type': 'text', 'text': '2}'}]}
            self.assertEqual(higgsfield_mcp.call('list_workspaces', {}), {'b': 2})
            rpc.return_value = {'isError': True, 'content': [{'type': 'text', 'text': 'nope'}]}
            with self.assertRaisesRegex(higgsfield_mcp.HfError, 'nope'):
                higgsfield_mcp.call('list_workspaces', {})
            rpc.return_value = {'content': [{'type': 'text', 'text': 'not json'}]}
            with self.assertRaises(higgsfield_mcp.HfError):
                higgsfield_mcp.call('list_workspaces', {})

    def fake_call(self, replies):
        self.calls = []

        def call(tool, args):
            self.calls.append((tool, args))
            r = replies[tool]
            if callable(r):
                return r(args)
            return r.pop(0) if isinstance(r, list) else r
        for p in (mock.patch.object(higgsfield_mcp, 'call', call), mock.patch.object(higgsfield_mcp, '_session')):
            p.start()
            self.addCleanup(p.stop)

    def test_projects(self):
        self.fake_call({'list_workspaces': {'workspaces': [{'id': 'w1', 'is_selected': False}, {'id': self.WS, 'is_selected': True}]},
                        'list_projects': [{'items': [{'project_id': 'p1', 'name': 'Props'}, {'name': 'no id'}], 'has_more': True, 'cursor': 'c2'},
                                          {'items': [{'project_id': 'p2', 'name': None}], 'has_more': False}]})
        r = higgsfield_mcp.projects()
        self.assertEqual(r, {'workspace_id': self.WS, 'projects': [{'id': 'p1', 'name': 'Props'}, {'id': 'p2', 'name': '?'}]})
        self.assertEqual(self.calls[1], ('list_projects', {'workspace_id': self.WS, 'size': 50}))
        self.assertEqual(self.calls[2], ('list_projects', {'workspace_id': self.WS, 'size': 50, 'cursor': 'c2'}))

    def test_projects_without_selected_workspace(self):
        self.fake_call({'list_workspaces': {'workspaces': [{'id': 'w1'}]}})
        with self.assertRaises(higgsfield_mcp.HfError):
            higgsfield_mcp.projects()

    def test_images(self):
        cf = 'https://d1.cloudfront.net/'
        g1, g2, g3, g4 = ('%08d-0000-4000-8000-000000000000' % n for n in range(1, 5))
        jobs = {g2: {'id': g2, 'liked': True, 'results': {'rawUrl': cf + 'g2.png', 'minUrl': 'https://evil.com/t.png'}},
                g1: {'id': g1, 'results': {'rawUrl': cf + 'g1.jpg', 'minUrl': cf + 'g1_min.webp'}},
                g3: {'id': g3, 'results': {'rawUrl': 'http://d1.cloudfront.net/g3.png'}}}

        def job(args):
            if args['id'] == g4:
                raise higgsfield_mcp.HfError('Higgsfield: not found')
            return {'results': [jobs[args['id']]]}
        self.fake_call({
            'list_folders': {'items': [{'folder_id': self.FOLDER, 'name': 'Concepts'}, {'folder_id': '../x', 'name': 'bad'}]},
            'list_project_assets': {'items': [{'item_id': g1, 'folder_id': self.FOLDER}, {'item_id': g2, 'folder_id': self.FOLDER},
                                              {'item_id': g3}, {'item_id': g4}, {'item_id': '../x'}, {}],
                                    'has_more': True, 'cursor': 'next'},
            'job_display': job})
        r = higgsfield_mcp.images(self.WS, 'proj', folder_id=self.FOLDER)
        self.assertEqual(r['folders'], [{'id': self.FOLDER, 'name': 'Concepts'}])
        self.assertEqual(r['cursor'], 'next')
        self.assertEqual(r['images'], [
            {'id': g1, 'url': cf + 'g1.jpg', 'thumb': cf + 'g1_min.webp', 'liked': False, 'folder': self.FOLDER},
            {'id': g2, 'url': cf + 'g2.png', 'thumb': cf + 'g2.png', 'liked': True, 'folder': self.FOLDER}])   # bad thumb host -> full image
        self.assertEqual(self.calls[0], ('list_folders', {'workspace_id': self.WS, 'project_id': 'proj', 'size': 50,
                                                          'parent_folder_id': self.FOLDER}))
        self.assertEqual(self.calls[1][1]['folder_id'], self.FOLDER)
        asked = sorted((a['id'], a.get('folder_id')) for t, a in self.calls if t == 'job_display')
        self.assertEqual(asked, [(g1, self.FOLDER), (g2, self.FOLDER), (g3, None), (g4, None)])   # every image by its folder

    def test_a_teammates_image_in_a_shared_folder(self):
        """2026-12-10: the Mirror folder of Nameless Gate showed "No generated images here": its images were made on
        another account, which show_generation_by_ids does not find. job_display with the folder finds them."""
        cf, gid = 'https://d8j0ntlcm91z4.cloudfront.net/user_other/', '32c4bac7-eb19-4966-9ccc-07c5c4261582'
        self.fake_call({'list_folders': {'items': []},
                        'list_project_assets': {'items': [{'item_id': gid, 'folder_id': self.FOLDER}]},
                        'job_display': lambda a: {'results': [{'id': gid, 'params': {'prompt': ''}, 'model': 'nano_banana_2',
                                                               'results': {'rawUrl': cf + 'hf_x.png', 'minUrl': cf + 'hf_x_min.webp'}}]}
                        if a.get('folder_id') == self.FOLDER else {'results': []}})
        r = higgsfield_mcp.images(self.WS, 'proj', folder_id=self.FOLDER)
        self.assertEqual([i['url'] for i in r['images']], [cf + 'hf_x.png'])
        g = higgsfield_mcp.generation(gid, self.FOLDER)
        self.assertEqual((g['prompt'], g['model'], g['refs']), ('', 'nano_banana_2', []))
        with self.assertRaises(higgsfield_mcp.HfError):
            higgsfield_mcp.generation(gid)                          # without its folder it is not found

    def test_images_next_page_and_empty(self):
        self.fake_call({'list_project_assets': {'items': [], 'has_more': False, 'cursor': 'zzz'}})
        r = higgsfield_mcp.images(self.WS, 'proj', cursor='c1')
        self.assertEqual(r, {'images': [], 'cursor': None, 'folders': []})
        self.assertEqual([c[0] for c in self.calls], ['list_project_assets'])        # no folders, no generations
        self.assertEqual(self.calls[0][1]['cursor'], 'c1')

    def test_dpapi_round_trip(self):
        data = b'secret \x00\xff bytes' * 10
        enc = higgsfield_mcp._dpapi(data, True)
        self.assertNotEqual(enc, data)
        self.assertNotIn(b'secret', enc)
        self.assertEqual(higgsfield_mcp._dpapi(enc, False), data)
        with self.assertRaises(higgsfield_mcp.HfError):
            higgsfield_mcp._dpapi(b'not a dpapi blob', False)

    def test_tokens_file(self):
        self.assertFalse(higgsfield_mcp.connected())
        higgsfield_mcp._save_tokens({'access_token': 'AT-1', 'refresh_token': 'RT-1', 'expires': time.time() + 600})
        with open(self.auth, 'rb') as f:
            self.assertNotIn(b'AT-1', f.read())
        self.assertTrue(higgsfield_mcp.connected())
        self.assertEqual(higgsfield_mcp._tokens()['refresh_token'], 'RT-1')
        higgsfield_mcp.disconnect()
        self.assertFalse(os.path.exists(self.auth))
        self.assertFalse(higgsfield_mcp.connected())

    def test_access_and_refresh(self):
        higgsfield_mcp._save_tokens({'access_token': 'AT-1', 'refresh_token': 'RT-1', 'expires': time.time() + 600})
        with mock.patch.object(higgsfield_mcp, '_client', side_effect=AssertionError('no refresh needed')):
            self.assertEqual(higgsfield_mcp._access(), 'AT-1')
        client = {'client_id': 'c', 'token_endpoint': 'https://example.invalid/token'}
        with mock.patch.object(higgsfield_mcp, '_client', return_value=client), \
                mock.patch.object(higgsfield_mcp, '_http', return_value=(200, {}, json.dumps({'access_token': 'AT-2', 'expires_in': 3600}))) as h:
            self.assertEqual(higgsfield_mcp._access(force_refresh=True), 'AT-2')
        self.assertEqual(h.call_args.args[1]['refresh_token'], 'RT-1')
        self.assertEqual(higgsfield_mcp._tokens()['refresh_token'], 'RT-1')      # kept when the server sends none
        with mock.patch.object(higgsfield_mcp, '_client', return_value=client), \
                mock.patch.object(higgsfield_mcp, '_http', return_value=(400, {}, '{"error": "invalid_grant"}')):
            with self.assertRaises(higgsfield_mcp.HfError):
                higgsfield_mcp._access(force_refresh=True)
        self.assertFalse(higgsfield_mcp.connected())                             # a refused refresh signs out

    def test_temporary_refresh_error_keeps_the_sign_in(self):
        """WEAKNESS higgsfield_mcp._access: ANY non-200 answer of the token endpoint (also 429 / 500 / 503, a
        temporary server problem) calls disconnect(), which deletes hf_auth.bin: the user must sign in again."""
        higgsfield_mcp._save_tokens({'access_token': 'AT-1', 'refresh_token': 'RT-1', 'expires': 0})
        with mock.patch.object(higgsfield_mcp, '_client', return_value={'client_id': 'c', 'token_endpoint': 'https://e/t'}), \
                mock.patch.object(higgsfield_mcp, '_http', return_value=(503, {}, 'busy')):
            with self.assertRaises(higgsfield_mcp.HfError):
                higgsfield_mcp._access()
        self.assertTrue(higgsfield_mcp.connected())


# ====================================================================== HTTP layer (Handler on an ephemeral port, no worker)
class _QuietServer(ThreadingHTTPServer):
    errors = []

    def handle_error(self, request, client_address):
        self.errors.append(sys.exc_info()[1])


class Http(AppTest):
    @classmethod
    def setUpClass(cls):
        cls.srv = _QuietServer(('127.0.0.1', 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        super().setUp()
        _QuietServer.errors = []

    def req(self, method, path, body=None, token=True, headers=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=15)
        h = {'Host': '127.0.0.1:%d' % self.port}
        if token:
            h['X-Token'] = server.TOKEN
        h.update(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body).encode('utf-8')
            h['Content-Type'] = 'application/json'
        try:
            c.request(method, path, body=data, headers=h)
            r = c.getresponse()
            raw = r.read()
            ctype = r.getheader('Content-Type') or ''
            return r.status, ctype, (json.loads(raw) if ctype.startswith('application/json') else raw)
        except (http.client.RemoteDisconnected, ConnectionError):
            return None, '', None
        finally:
            c.close()

    def test_token_required(self):
        self.assertEqual(self.req('GET', '/api/state', token=False)[0], 403)
        self.assertEqual(self.req('GET', '/api/state', headers={'X-Token': 'wrong'})[0], 403)
        self.assertEqual(self.req('POST', '/api/jobs', {'name': 'x'}, token=False)[0], 403)
        self.assertEqual(self.req('GET', '/api/ping', token=False)[0], 403)

    def test_state(self):
        j = make_job(paid_request={'action': 'regenerate'}, log=['l%d' % i for i in range(200)])
        st, ctype, d = self.req('GET', '/api/state')
        self.assertEqual(st, 200)
        self.assertEqual(d['version'], server.VERSION)
        self.assertEqual([x['id'] for x in d['jobs']], [j['id']])
        pj = d['jobs'][0]
        self.assertNotIn('paid_request', pj)
        self.assertEqual(len(pj['log']), 80)
        self.assertFalse(pj['chat_busy'])
        self.assertEqual(pj['prism_defaults']['asset_path'], 'Props/obj')
        self.assertIn('material_params', d)
        self.assertFalse(d['higgsfield_direct'])
        self.assertEqual(self.req('GET', '/api/state?t=' + server.TOKEN, token=False)[0], 200)

    def test_viewer_shot(self):
        """The full viewer's camera button: a PNG into <object>/shots/, never anything that is not a PNG."""
        j = make_job()
        os.makedirs(j['out_dir'], exist_ok=True)
        png = base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'\0' * 32).decode()
        path = '/api/jobs/%s/shot' % j['id']
        st, _, d = self.req('POST', path, {'png': 'data:image/png;base64,' + png})
        self.assertEqual(st, 200, d)
        self.assertTrue(d['file'].startswith('shots/obj_') and d['file'].endswith('.png'), d)
        with open(os.path.join(j['out_dir'], *d['file'].split('/')), 'rb') as f:
            self.assertTrue(f.read().startswith(b'\x89PNG'))
        d2 = self.req('POST', path, {'png': 'data:image/png;base64,' + png})[2]
        self.assertNotEqual(d2['file'], d['file'])                     # same second: its own name, nothing overwritten
        for bad in ('data:image/jpeg;base64,' + png, 'data:image/png;base64,' + base64.b64encode(b'GIF89a....').decode(),
                    'data:image/png;base64,@@@', None, 5):
            self.assertEqual(self.req('POST', path, {'png': bad})[0], 400, bad)
        self.assertEqual(len(os.listdir(os.path.join(j['out_dir'], 'shots'))), 2)

    def test_wrong_host_refused(self):
        for host in ('evil.example', 'localhost.evil.example', '127.0.0.1.nip.io', ''):
            self.assertEqual(self.req('GET', '/api/state', headers={'Host': host})[0], 403, host)
            self.assertEqual(self.req('GET', '/app.js', headers={'Host': host})[0], 403, host)
            self.assertEqual(self.req('POST', '/api/jobs', {}, headers={'Host': host})[0], 403, host)
        self.assertEqual(self.req('GET', '/api/ping', headers={'Host': 'localhost:1234'})[0], 200)

    def test_page_code_is_served(self):
        st, ctype, body = self.req('GET', '/app.js', token=False)
        self.assertEqual((st, ctype), (200, 'text/javascript; charset=utf-8'))
        self.assertIn(b'composerState', body)
        st, ctype, body = self.req('GET', '/app.css', token=False)
        self.assertEqual((st, ctype), (200, 'text/css; charset=utf-8'))
        self.assertTrue(body)
        self.assertEqual(self.req('GET', '/server.py', token=False)[0], 403)        # anything else needs the token
        self.assertEqual(self.req('GET', '/vendor/../server.py', token=False)[0], 404)
        self.assertEqual(self.req('GET', '/vendor/%2e%2e/server.py', token=False)[0], 404)

    def test_files_and_traversal(self):
        j = make_job()
        with open(os.path.join(j['out_dir'], 'obj_preview_front.png'), 'wb') as f:
            f.write(PNG)
        with open(os.path.join(j['out_dir'], 'summary.json'), 'w') as f:
            f.write('{}')
        secret = os.path.join(RUNS, 'secret.png')
        with open(secret, 'wb') as f:
            f.write(b'SECRET')
        st, ctype, body = self.req('GET', '/files/%s/obj_preview_front.png' % j['id'])
        self.assertEqual((st, ctype, body), (200, 'image/png', PNG))
        for p in ('../secret.png', '%2e%2e/secret.png', '..%5csecret.png', '%2e%2e%5csecret.png', 'sub/../../secret.png',
                  secret.replace('\\', '/'), '%s' % urlquote(secret)):
            st, _, body = self.req('GET', '/files/%s/%s' % (j['id'], p))
            self.assertEqual(st, 404, p)
            self.assertNotEqual(body, b'SECRET')
        self.assertEqual(self.req('GET', '/files/%s/summary.json' % j['id'])[0], 404)     # only images / glb
        self.assertEqual(self.req('GET', '/files/0000000000/x.png')[0], 404)
        self.assertEqual(self.req('GET', '/files/%s/obj_preview_front.png' % j['id'], token=False)[0], 403)

    def test_new_job_over_http_stays_queued(self):
        st, _, d = self.req('POST', '/api/jobs', {'name': 'httpjob', 'image': PNG_URL})
        self.assertEqual(st, 200)
        self.assertEqual(d['status'], 'queued')
        st, _, d = self.req('POST', '/api/jobs', {'name': 'bad name'})
        self.assertEqual(st, 400)
        self.assertIn('letters', d['error'])
        time.sleep(0.2)
        self.assertEqual(server.JOBS[0]['status'], 'queued')

    def test_wrong_types_give_400(self):
        """WEAKNESS server.Handler.do_POST turns only ValueError into a 400. A TypeError / AttributeError
        (faceLimit null, a JSON list as body) escapes the handler: no answer is sent, the connection is dropped and
        the page shows a network error instead of the message."""
        for body in ({'name': 'x', 'image': PNG_URL, 'faceLimit': None}, ['not', 'an', 'object']):
            st, _, d = self.req('POST', '/api/jobs', body)
            self.assertEqual(st, 400, body)

    def test_chatset_and_slash_over_http(self):
        j = make_job()
        url = '/api/jobs/%s/' % j['id']
        self.assertEqual(self.req('POST', url + 'chatset', {'model': 'opus'})[0], 200)
        self.assertEqual(j['chat_model'], 'opus')
        st, _, d = self.req('POST', url + 'chatset', {'model': 'gpt'})
        self.assertEqual((st, d['error']), (400, 'Unknown model.'))
        self.assertEqual(self.req('POST', url + 'chat', {'text': '/effort high'})[0], 200)
        self.assertEqual(j['chat_effort'], 'high')
        self.assertEqual(self.req('POST', url + 'chat', {'text': ''})[0], 400)
        self.assertEqual(self.req('POST', '/api/master/chatset', {'mode': 'plan'})[0], 200)
        self.assertEqual(server.MASTER['chat_mode'], 'plan')
        self.assertEqual(self.req('POST', '/api/master/chat', {'text': '/plan'})[0], 200)
        self.assertIsNone(server.MASTER['chat_mode'])

    def test_plan_mode_survives_a_chat_turn(self):
        """The reported '/plan turned plan mode on again after one turn in plan mode' does not happen inside one
        server process: /plan on -> a (faked) Claude turn -> /plan turns it off."""
        j = make_job()
        url = '/api/jobs/%s/chat' % j['id']
        self.assertEqual(self.req('POST', url, {'text': '/plan'})[0], 200)
        self.assertEqual(j.get('chat_mode'), 'plan')
        seen = []

        def fake_turn(view, text, mp, progress, opts):
            seen.append((text, opts['mode'], opts['raw']))
            progress('is looking at files')
            return 'Here is the plan.', [], 'sess-1', {'ms': 3000, 'turns': 2, 'model': 'sonnet'}
        with mock.patch.object(chat, 'run_turn', fake_turn):
            self.assertEqual(self.req('POST', url, {'text': 'Make the dial brighter'})[0], 200)
            for _ in range(100):
                if j['id'] not in server.CHAT_BUSY and j.get('chat_thinking') is None:
                    break
                time.sleep(0.05)
        self.assertEqual(seen, [('Make the dial brighter', 'plan', False)])
        self.assertEqual(j['chat_session'], 'sess-1')
        self.assertEqual(j['chat_usage']['messages'], 1)
        self.assertEqual(j['chat'][-1]['role'], 'assistant')
        self.assertEqual(j.get('chat_mode'), 'plan')
        with open(server.JOBS_FILE, encoding='utf-8') as f:
            self.assertEqual(json.load(f)[0]['chat_mode'], 'plan')
        self.assertEqual(self.req('POST', url, {'text': '/plan'})[0], 200)
        self.assertIsNone(j.get('chat_mode'))
        self.assertIn('Plan mode **off**', self.notes(j)[-1])

    def test_chat_busy_refuses_slash_too(self):
        j = make_job(chat_mode='plan')
        server.CHAT_BUSY.add(j['id'])
        st, _, d = self.req('POST', '/api/jobs/%s/chat' % j['id'], {'text': '/plan'})
        self.assertEqual(st, 400)
        self.assertEqual(j['chat_mode'], 'plan')

    def test_material_endpoint(self):
        j = make_job()
        url = '/api/jobs/%s/material' % j['id']
        self.assertEqual(self.req('POST', url, {'params': {'oxide_amount': 0.5}})[0], 400)   # no substance folder yet
        os.makedirs(os.path.join(j['out_dir'], 'substance'))
        with mock.patch.object(server, 'schedule', return_value=True) as sch:
            for params in ({'nope': 1}, {'oxide_amount': 'x'}, {'oxide_amount': [1]}, {}):
                self.assertEqual(self.req('POST', url, {'params': params})[0], 400, params)
            sch.assert_not_called()
            self.assertEqual(self.req('POST', url, {'params': {'oxide_amount': 0.5}})[0], 200)
            sch.assert_called_once()
        self.assertEqual(j['material'], {'oxide_amount': 0.5})

    def test_unknown_job_and_path(self):
        self.assertEqual(self.req('POST', '/api/jobs/0123456789/chat', {'text': 'x'})[0], 404)
        self.assertEqual(self.req('POST', '/api/nothing', {})[0], 404)
        self.assertEqual(self.req('GET', '/api/nothing')[0], 404)

    def tearDown(self):
        self.assertEqual([e for e in _QuietServer.errors if self._testMethodName != 'test_wrong_types_give_400'], [])


def urlquote(p):
    import urllib.parse
    return urllib.parse.quote(p.replace('\\', '/'))


# ====================================================================== several images at once: held objects
class HeldObjects(Http):
    def held(self, **kw):
        return server.new_job(dict({'name': 'lamp', 'image': PNG_URL, 'hold': True}, **kw))

    def card(self, j):
        return [m for m in j['chat'] if m['role'] == 'confirm'][-1]

    def test_held_object_waits_with_a_start_card(self):
        j = self.held()
        self.assertEqual(j['status'], 'waiting')
        c = self.card(j)
        self.assertEqual((c['state'], c['action']['type']), ('pending', 'start'))
        self.assertIn('its texture after you choose its image (two paid jobs)', c['text'])
        self.assertIn('two paid jobs', self.card(self.held(name='lamp2', multiview=True))['text'])

    def test_hold_is_only_for_paid_starts(self):
        hf = os.path.join(_TMP, 'h.glb')
        open(hf, 'wb').close()
        j = server.new_job({'name': 'own', 'mode': 'files', 'highFile': hf, 'hold': True})
        self.assertEqual(j['status'], 'queued')

    def test_approve_starts_it(self):
        j = self.held()
        st, _, _ = self.req('POST', '/api/jobs/%s/confirm' % j['id'], {'msg_id': self.card(j)['id'], 'accept': True})
        self.assertEqual((st, j['status'], self.card(j)['state']), (200, 'queued', 'approved'))

    def test_decline_never_starts_it(self):
        j = self.held()
        st, _, _ = self.req('POST', '/api/jobs/%s/confirm' % j['id'], {'msg_id': self.card(j)['id'], 'accept': False})
        self.assertEqual((st, j['status'], self.card(j)['state']), (200, 'canceled', 'declined'))

    def test_nothing_else_can_start_a_waiting_object(self):
        j = self.held()
        for act in ('resume', 'rerun'):
            st, _, body = self.req('POST', '/api/jobs/%s/%s' % (j['id'], act), {})
            self.assertEqual(st, 400, body)
        with self.assertRaises(ValueError):
            server.schedule(j, 'paid')
        server.apply_actions(j, [{'type': 'set_material', 'params': {'oxide_amount': 0.4}}])
        self.assertEqual(j['status'], 'waiting')
        server.chat_add(j, 'confirm', 'x', action={'type': 'regenerate', 'params': {}}, state='pending')
        st, _, _ = self.req('POST', '/api/jobs/%s/confirm' % j['id'], {'msg_id': self.card(j)['id'], 'accept': True})
        self.assertEqual((st, j['status'], j.get('paid_request')), (400, 'waiting', None))


# ====================================================================== Prism review marks
class PrismReview(AppTest):
    def setUp(self):
        super().setUp()
        self.proj = make_project('Rev')
        server.settings_set(prism_project=self.proj)
        hist = [{'version': 'v0002', 'review': ''}, {'version': 'v0001', 'review': ''}]
        server.PRISM_LIB.update(project=self.proj, tree={'assets': [{'path': 'Props/obj', 'products': [
            {'name': 'obj_model', 'latest': 'v0002', 'history': hist}]}]})
        self.addCleanup(lambda: server.PRISM_LIB.update(project=None, tree=None))

    def run_review(self, d, out):
        done = mock.Mock(stdout=out, stderr='', returncode=0)
        with mock.patch.object(server, 'prism_cmd', lambda *a: list(a)), mock.patch.object(server.subprocess, 'run', return_value=done) as run:
            return server.prism_review(d), run

    def test_bad_requests(self):
        ok = {'asset_path': 'Props/obj', 'product': 'obj_model', 'version': 'v0002', 'status': 'approved'}
        for bad in ({'version': 'master'}, {'version': '../x'}, {'status': 'great'}, {'asset_path': 'a b'}, {'product': ''}):
            with self.assertRaises(ValueError, msg=bad):
                server.prism_review(dict(ok, **bad))

    def test_mark_is_sent_to_prism_and_shown_at_once(self):
        res = {'asset_path': 'Props/obj', 'product': 'obj_model', 'version': 'v0002', 'review': 'changes',
               'review_note': 'less rust', 'review_by': 'u', 'review_date': 'd'}
        r, run = self.run_review({'asset_path': 'Props/obj', 'product': 'obj_model', 'version': 'v0002', 'status': 'changes',
                                  'note': ' less\n rust '}, 'noise\nRESULT ' + json.dumps(res))
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[cmd.index('--review') + 1], 'changes')
        self.assertEqual(cmd[cmd.index('--note') + 1], 'less rust')
        pr = server.PRISM_LIB['tree']['assets'][0]['products'][0]
        self.assertEqual((pr['review'], pr['history'][0]['review_note'], pr['history'][1]['review']), ('changes', 'less rust', ''))

    def test_prism_error_is_reported(self):
        with self.assertRaises(ValueError) as c:
            self.run_review({'asset_path': 'Props/obj', 'product': 'obj_model', 'version': 'v0009', 'status': 'approved'},
                            'ERROR version not found: Props/obj obj_model v0009')
        self.assertIn('version not found', str(c.exception))


# ====================================================================== update check
class UpdateCheck(AppTest):
    def source(self, version):
        d = os.path.join(_TMP, 'upd_%s' % uuid.uuid4().hex[:6])
        os.makedirs(d)
        with open(os.path.join(d, 'latest.json'), 'w', encoding='utf-8') as f:
            json.dump({'version': version, 'file': 'C:/x/MenaProp-%s.zip' % version, 'notes': 'n', 'page': 'file:///c:/evil'}, f)
        server.settings_set(update_source=d)
        return d

    def test_version_order(self):
        self.assertGreater(server.ver_key('0.10.0'), server.ver_key('0.9.9'))
        self.assertEqual(server.ver_key('junk'), (0, 0, 0))

    def test_newer_version_is_announced(self):
        with mock.patch.object(server, 'VERSION', '0.14.0'):
            self.source('0.15.0')
            d = server.update_read()
            self.assertTrue(d['available'])
            self.assertEqual((d['latest'], d['file'], d['page']), ('0.15.0', 'MenaProp-0.15.0.zip', ''))
            self.source('0.14.0')
            self.assertFalse(server.update_read()['available'])

    def test_no_source_or_broken_file_is_quiet(self):
        self.assertFalse(server.update_read()['available'])
        d = self.source('1.0.0')
        with open(os.path.join(d, 'latest.json'), 'w') as f:
            f.write('{not json')
        r = server.update_read()
        self.assertFalse(r['available'])
        self.assertIn('error', r)

    def test_default_source_is_the_prism_project_folder(self):
        proj = make_project('Upd')
        server.settings_set(prism_project=proj)
        self.assertEqual(server.update_source(), os.path.join(os.path.dirname(proj), 'MenaProp'))

    def test_source_must_be_a_folder_or_https(self):
        for bad in ('http://example.com/latest.json', 'ftp://x/y', os.path.join(_TMP, 'no_such_folder')):
            with self.assertRaises(ValueError, msg=bad):
                server.update_set(bad)


# ====================================================================== manual fix loop (edit by hand: Blender / Painter)
class PipeProc:
    """A run_prop.py process for run_pipeline: plain output lines, an exit code."""
    def __init__(self, lines=(), rc=0):
        self.stdout = iter([l + '\n' for l in lines])
        self.returncode = rc
        self.pid = 0

    def wait(self):
        return self.returncode

    def poll(self):
        return self.returncode


class EditByHand(Http):
    def setUp(self):
        super().setUp()
        self.exe = os.path.join(_TMP, 'fake_tool.exe')
        open(self.exe, 'wb').close()
        self.cfg = {'runs': RUNS, 'blender': self.exe, 'painter': self.exe}

    def finished(self, **kw):
        j = make_job(**kw)
        open(os.path.join(j['out_dir'], 'obj_low.fbx'), 'wb').close()
        return j

    def touch(self, p, t=None):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'wb').close()
        if t:
            os.utime(p, (t, t))
        return p

    def edit(self, j, tool, action):
        return self.req('POST', '/api/jobs/%s/edit' % j['id'], {'tool': tool, 'action': action})

    def test_refusals(self):
        j = self.finished()
        for tool, action in (('maya', 'open'), ('blender', 'delete'), (None, None)):
            self.assertEqual(self.edit(j, tool, action)[0], 400, (tool, action))
        st, _, d = self.edit(j, 'blender', 'open')               # config has no Blender
        self.assertEqual((st, d['error']), (400, 'Blender not found on this computer.'))
        for status in ('queued', 'pipeline', 'failed', 'waiting'):
            j['status'] = status
            self.assertEqual(self.edit(j, 'painter', 'open')[0], 400, status)
        nolow = make_job()
        st, _, d = self.edit(nolow, 'blender', 'open')
        self.assertEqual((st, d['error']), (400, 'This object has no finished result.'))

    def test_state_in_public(self):
        j = self.finished()
        self.assertEqual(server.public(j)['edit'], {'mesh': False, 'paint': False, 'blender': {'file': False, 'new': False},
                                                    'painter': {'file': False, 'new': False}, 'zbrush': {'file': False, 'new': False},
                                                    'nomad': {'file': False, 'new': False, 'linked': False}})
        p = server.edit_paths(j)
        self.assertEqual(p['blend'], os.path.join(j['out_dir'], 'edit', 'obj_low_edit.blend'))
        t = time.time() - 100
        self.touch(p['blend'], t)
        j['edit'] = {'blend_made': t}
        self.assertEqual(server.edit_state(j)['blender'], {'file': True, 'new': False})   # made, not saved yet
        os.utime(p['blend'], (t + 50, t + 50))                                         # the user saved
        self.assertTrue(server.edit_state(j)['blender']['new'])
        j['edit']['blend_used'] = t + 50                                               # and it was used
        self.assertFalse(server.edit_state(j)['blender']['new'])
        j['edit'].update(mesh={'t': 1}, paint={'t': 1})
        st, _, d = self.req('GET', '/api/state')
        self.assertTrue(d['jobs'][0]['edit']['mesh'] and d['jobs'][0]['edit']['paint'])

    def test_open_blender_runs_in_a_thread_once(self):
        j = self.finished()
        started = threading.Event()
        with mock.patch.object(server, 'config', return_value=self.cfg), \
                mock.patch.object(server, 'blender_open', side_effect=lambda *a: started.wait(5)) as bo:
            self.assertEqual(self.edit(j, 'blender', 'open')[2]['state'], 'opening')
            self.assertEqual(self.edit(j, 'blender', 'open')[2]['state'], 'opening')   # second click while busy
            started.set()
            for _ in range(50):
                if bo.call_count:
                    break
                time.sleep(0.02)
        self.assertEqual(bo.call_count, 1)
        server.EDIT_OPENING.discard(j['id'])

    def test_blender_file_is_made_once_then_only_opened(self):
        j = self.finished()
        p = server.edit_paths(j)

        def fake_run(cmd, **kw):
            self.assertEqual(cmd[cmd.index('--') + 1:][0], 'make')
            self.touch(cmd[-1])
            return mock.Mock(returncode=0, stdout='EDIT made', stderr='')
        with mock.patch.object(server.subprocess, 'run', side_effect=fake_run) as run, \
                mock.patch.object(server, 'edit_launch') as launch:
            server.EDIT_OPENING.add(j['id'])
            server.blender_open(j, self.exe)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(launch.call_args[0][1], p['blend'])
            self.assertEqual(j['edit']['blend_made'], os.path.getmtime(p['blend']))
            self.assertNotIn(j['id'], server.EDIT_OPENING)
            server.blender_open(j, self.exe)                     # exists now: never made again
            self.assertEqual((run.call_count, launch.call_count), (1, 2))

    def test_blender_make_error_goes_to_the_chat(self):
        j = self.finished()
        with mock.patch.object(server.subprocess, 'run', return_value=mock.Mock(
                returncode=1, stdout='EDIT ERROR no mesh in x.fbx\n', stderr='')), mock.patch.object(server, 'edit_launch') as launch:
            server.blender_open(j, self.exe)
        launch.assert_not_called()
        self.assertEqual(self.notes(j)[-1], 'Could not open Blender: no mesh in x.fbx')

    def test_open_painter(self):
        j = self.finished()
        p = server.edit_paths(j)
        with mock.patch.object(server, 'config', return_value=self.cfg), \
                mock.patch.object(server, 'schedule', return_value=True) as sch, \
                mock.patch.object(server, 'edit_launch') as launch, \
                mock.patch.object(server, 'painter_open', return_value=False) as popen:
            st, _, d = self.edit(j, 'painter', 'open')          # no bake project in this run
            self.assertEqual((st, d['error']), (400, 'This object has no Painter project; run it again first.'))
            self.touch(os.path.join(j['out_dir'], 'substance', 'obj.spp'))
            popen.return_value = True
            st, _, d = self.edit(j, 'painter', 'open')          # the copy needs a hidden Painter
            self.assertEqual((st, d['error']), (400, server.PAINTER_OPEN))
            popen.return_value = False
            self.assertEqual(self.edit(j, 'painter', 'open')[2]['state'], 'queued')
            self.assertEqual(sch.call_args[0][1], 'edit_prep')
            launch.assert_not_called()
            self.touch(p['spp'])
            popen.return_value = True                           # a copy exists: only opened (Painter may be open)
            self.assertEqual(self.edit(j, 'painter', 'open')[2]['state'], 'opened')
            self.assertEqual(launch.call_args[0], (self.exe, p['spp']))
            self.assertEqual(sch.call_count, 1)

    def test_apply(self):
        j = self.finished()
        p = server.edit_paths(j)
        with mock.patch.object(server, 'config', return_value=self.cfg), \
                mock.patch.object(server, 'schedule', return_value=True) as sch, \
                mock.patch.object(server, 'painter_open', return_value=False) as popen:
            st, _, d = self.edit(j, 'blender', 'apply')
            self.assertEqual((st, d['error']), (400, 'Open it in Blender first.'))
            self.touch(p['blend'])
            self.assertEqual(self.edit(j, 'blender', 'apply')[0], 200)
            self.assertEqual(sch.call_args[0][1], 'edit_mesh')
            self.touch(p['spp'])
            popen.return_value = True
            st, _, d = self.edit(j, 'painter', 'apply')
            self.assertEqual((st, d['error']), (400, server.PAINTER_OPEN))
            popen.return_value = False
            self.assertEqual(self.edit(j, 'painter', 'apply')[0], 200)
            self.assertEqual(sch.call_args[0][1], 'edit_paint')

    def test_revert(self):
        j = self.finished()
        with mock.patch.object(server, 'schedule', return_value=True) as sch:
            self.assertEqual(self.edit(j, 'painter', 'revert')[0], 400)
            self.assertEqual(self.edit(j, 'blender', 'revert')[0], 400)
            j['edit'] = {'mesh': {'t': 1}, 'paint': {'t': 1}}
            self.assertEqual(self.edit(j, 'painter', 'revert')[0], 200)
            self.assertEqual(sch.call_args[0][1], 'material')
            self.assertEqual(self.edit(j, 'blender', 'revert')[0], 200)
            self.assertEqual(sch.call_args[0][1], 'pipeline')

    def test_schedule_ranks_edit_runs(self):
        j = self.finished(status='pipeline')
        server.schedule(j, 'edit_paint')
        server.schedule(j, 'edit_prep')                         # smaller: the paint run stays the follow-up
        self.assertEqual(j['followup'], 'edit_paint')
        server.schedule(j, 'edit_mesh')
        self.assertEqual(j['followup'], 'edit_mesh')
        j['status'] = 'done'
        self.assertTrue(server.schedule(j, 'edit_mesh'))
        self.assertEqual((j['status'], j['resume']), ('queued', 'edit_mesh'))

    def test_mesh_edit_refused_leaves_the_object_alone(self):
        j = self.finished()
        self.touch(server.edit_paths(j)['blend'])
        with mock.patch.object(server, 'config', return_value=self.cfg), \
                mock.patch.object(server.subprocess, 'run', return_value=mock.Mock(
                    returncode=1, stdout='EDIT ERROR obj_low has no UVs: unwrap it\n', stderr='')), \
                mock.patch.object(server, 'run_pipeline') as rp:
            server.run_edit(j, 'edit_mesh')
        rp.assert_not_called()
        self.assertEqual(j['status'], 'done')
        self.assertEqual(self.notes(j)[-1], 'Your Blender edit was not used: obj_low has no UVs: unwrap it')
        self.assertFalse((j.get('edit') or {}).get('mesh'))

    def test_mesh_edit_used(self):
        j = self.finished(edit={'paint': {'t': 1}, 'spp_made': 5})
        p = server.edit_paths(j)
        self.touch(p['blend'], time.time() - 30)
        self.touch(p['spp'])
        with mock.patch.object(server, 'blender_export') as be, mock.patch.object(server, 'run_pipeline') as rp:
            server.run_edit(j, 'edit_mesh')
        be.assert_called_once()
        self.assertEqual(rp.call_args[1], {'edit_low': p['fbx']})
        self.assertEqual(j['status'], 'done')
        self.assertTrue(j['edit']['mesh'])
        self.assertNotIn('paint', j['edit'])                    # the maps are the Designer material again
        self.assertEqual(j['edit']['blend_used'], os.path.getmtime(p['blend']))
        self.assertFalse(os.path.exists(p['spp']))              # the Painter copy holds the old low: kept in edit/old
        self.assertEqual(len(os.listdir(os.path.join(p['dir'], 'old'))), 1)
        self.assertNotIn('spp_made', j['edit'])
        self.assertEqual(j['chat'][-1]['role'], 'result')

    def test_paint_edit(self):
        j = self.finished()
        p = server.edit_paths(j)
        self.touch(p['spp'])
        with mock.patch.object(server, 'painter_open', return_value=True), mock.patch.object(server, 'run_pipeline') as rp:
            server.run_edit(j, 'edit_paint')                    # Painter opened again meanwhile
        rp.assert_not_called()
        self.assertEqual((j['status'], self.notes(j)[-1]), ('done', server.PAINTER_OPEN))
        with mock.patch.object(server, 'painter_open', return_value=False), mock.patch.object(server, 'run_pipeline') as rp:
            server.run_edit(j, 'edit_paint')
        self.assertEqual(rp.call_args[1], {'painter_project': p['spp']})
        self.assertTrue(j['edit']['paint'])
        self.assertEqual(j['edit']['spp_used'], os.path.getmtime(p['spp']))
        with mock.patch.object(server, 'painter_open', return_value=False), \
                mock.patch.object(server, 'run_pipeline', side_effect=RuntimeError('Painter could not export your project')):
            server.run_edit(j, 'edit_paint')                    # a failure after the start is a failed run
        self.assertEqual((j['status'], j['error']), ('failed', 'Painter could not export your project'))

    def test_prep_then_painter_opens(self):
        j = self.finished()
        p = server.edit_paths(j)
        with mock.patch.object(server, 'config', return_value=self.cfg), mock.patch.object(server, 'edit_launch') as launch, \
                mock.patch.object(server, 'run_pipeline', side_effect=lambda j, **kw: self.touch(kw['painter_prep'])) as rp:
            server.run_edit(j, 'edit_prep')
        self.assertEqual(rp.call_args[1], {'painter_prep': p['spp']})
        self.assertEqual(launch.call_args[0], (self.exe, p['spp']))
        self.assertEqual((j['status'], j['edit']['spp_made']), ('done', os.path.getmtime(p['spp'])))
        self.assertFalse(server.edit_state(j)['painter']['new'])
        with mock.patch.object(server, 'run_pipeline', side_effect=RuntimeError('this run has no Painter project')):
            server.run_edit(j, 'edit_prep')
        self.assertEqual(j['status'], 'done')                   # nothing of the object changed
        self.assertIn('no Painter project', self.notes(j)[-1])

    def test_automatic_runs_replace_hand_edits(self):
        j = self.finished(edit={'mesh': {'t': 1}, 'paint': {'t': 1}, 'blend_made': 1, 'spp_used': 2})
        p = server.edit_paths(j)
        self.touch(p['blend'])
        self.touch(p['spp'])
        server.edit_after_run(j, 'material')                    # a Material change: the paint is gone, the mesh stays
        self.assertEqual(set(j['edit']), {'mesh', 'blend_made', 'spp_used'})
        self.assertTrue(os.path.isfile(p['spp']))
        server.edit_after_run(j, 'pipeline')                    # a new automatic low: edit files moved aside
        self.assertEqual(j['edit'], {})
        self.assertFalse(os.path.exists(p['blend']) or os.path.exists(p['spp']))
        self.assertEqual(len(os.listdir(os.path.join(p['dir'], 'old'))), 2)

    def test_pipeline_command_lines(self):
        j = self.finished()
        src = os.path.join(j['out_dir'], 'source')
        self.touch(os.path.join(src, 'obj_high_src.glb'))
        p = server.edit_paths(j)
        with mock.patch.object(server.subprocess, 'Popen', return_value=PipeProc()) as po:
            server.run_pipeline(j, edit_low=p['fbx'])
            cmd = po.call_args[0][0]
            self.assertEqual(cmd[cmd.index('--high-file') + 1], os.path.join(src, 'obj_high_src.glb'))
            self.assertEqual(cmd[cmd.index('--low-file') + 1:cmd.index('--low-file') + 3], [p['fbx'], '--edited-low'])
            server.run_pipeline(j, painter_project=p['spp'])
            cmd = po.call_args[0][0]
            self.assertEqual(cmd[cmd.index('--painter-project') + 1], p['spp'])
            self.assertNotIn('--high-file', cmd)
        own = self.finished(mode='files', high_file='C:/h.glb', low_file='C:/l.fbx')
        with mock.patch.object(server.subprocess, 'Popen', return_value=PipeProc()) as po:
            server.run_pipeline(own, edit_low='E.fbx')
            cmd = po.call_args[0][0]
            self.assertEqual(cmd.count('--low-file'), 1)        # the user's edit replaces the job's own low
            self.assertEqual(cmd[cmd.index('--low-file') + 1], 'E.fbx')
        with mock.patch.object(server.subprocess, 'Popen', return_value=PipeProc(
                ['22:00:00 FAILED: refused: obj_paint.spp exists (your edit is never overwritten)'], rc=1)):
            with self.assertRaises(RuntimeError) as c:
                server.run_pipeline(j, painter_prep=p['spp'])
        self.assertEqual(str(c.exception), 'refused: obj_paint.spp exists (your edit is never overwritten)')


class RunPropEdit(unittest.TestCase):
    def test_argument_checks(self):
        for argv in (['--name', 'x', '--edited-low', '--high-file', 'h.glb'],):
            with mock.patch.object(sys, 'argv', ['run_prop.py'] + argv), self.assertRaises(SystemExit) as c:
                run_prop.main()
            self.assertIn('need --low-file', str(c.exception))

    def test_painter_prep_refusals(self):
        out = tempfile.mkdtemp(dir=_TMP)
        dst = os.path.join(out, 'edit', 'x_paint.spp')
        os.makedirs(os.path.dirname(dst))
        open(dst, 'wb').close()
        with self.assertRaises(SystemExit) as c:
            run_prop.painter_prep(out, 'x', dst, 10, 1)
        self.assertIn('never overwritten', str(c.exception))
        os.remove(dst)
        with self.assertRaises(SystemExit) as c:
            run_prop.painter_prep(out, 'x', dst, 10, 1)
        self.assertIn('no Painter project', str(c.exception))
        os.makedirs(os.path.join(out, 'substance'))
        open(os.path.join(out, 'substance', 'x.spp'), 'wb').close()
        with self.assertRaises(SystemExit) as c:                 # Designer material: its maps are needed for the layer
            run_prop.painter_prep(out, 'x', dst, 10, 1)
        self.assertIn('Designer material maps are missing', str(c.exception))

    def test_painter_prep_job(self):
        out = tempfile.mkdtemp(dir=_TMP)
        os.makedirs(os.path.join(out, 'substance', 'material'))
        open(os.path.join(out, 'substance', 'x.spp'), 'wb').close()
        for k in ('basecolor', 'metallic', 'roughness'):
            open(os.path.join(out, 'substance', 'material', 'x_%s.png' % k), 'wb').close()
        dst = os.path.join(out, 'edit', 'x_paint.spp')
        seen = {}

        def fake_painter(job, jd, timeout, visible=False):
            seen.update(job)
            os.makedirs(jd, exist_ok=True)
            open(os.path.join(jd, 'x.spp'), 'wb').close()
            return 0, {'ok': True}
        with mock.patch.object(run_prop, 'run_painter', side_effect=fake_painter):
            run_prop.painter_prep(out, 'x', dst, 10, 1)
        self.assertEqual(seen['stages'], ['open_project', 'designer_layer'])
        self.assertTrue(seen['project'].endswith('substance/x.spp'))
        self.assertTrue(seen['save'])
        self.assertTrue(os.path.isfile(dst))
        with open(os.path.join(out, 'summary.json'), 'w') as f:                       # a Painter material run
            json.dump({'steps': {'material': {'kind': 'material_oxidized_silver'}}}, f)
        os.remove(dst)
        seen.clear()
        with mock.patch.object(run_prop, 'run_painter', side_effect=fake_painter):
            run_prop.painter_prep(out, 'x', dst, 10, 1)
        self.assertEqual(seen['stages'], ['open_project'])        # the material is in the project already

    def test_painter_open(self):
        rows = '"Adobe Substance 3D Painter.exe","123","Console","1","900,000 K"\n'
        with mock.patch.object(run_prop.subprocess, 'run', return_value=mock.Mock(stdout=rows)):
            self.assertTrue(run_prop.painter_open())
        with mock.patch.object(run_prop.subprocess, 'run', return_value=mock.Mock(stdout='"blender.exe","1"\n')):
            self.assertFalse(run_prop.painter_open())
            with self.assertRaises(SystemExit):
                with mock.patch.object(run_prop, 'painter_open', return_value=True):
                    run_prop.run_painter({}, _TMP, 1)


if __name__ == '__main__':
    unittest.main()
