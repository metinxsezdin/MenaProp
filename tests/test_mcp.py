"""MenaProp as an MCP server (app/mcp_server.py, 2026-12-08): the protocol over a real pipe, and the tools against the
app's real HTTP server with its work mocked. Nothing paid, no Claude, no network. Same temp-folder safety as test_app."""
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_app  # noqa: E402,F401  (redirects every app path into a temp folder before the app is imported)
from test_app import AppTest, _TMP, make_job  # noqa: E402
import chat  # noqa: E402
import machine  # noqa: E402
import mcp_server  # noqa: E402
import server  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def png(path, size=(40, 30)):
    from PIL import Image
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new('RGBA', size, (200, 100, 50, 128)).save(path)
    return path


class Protocol(unittest.TestCase):
    def test_over_a_real_pipe(self):
        """The way a client does it: the process, its stdin and stdout; MenaProp itself is not opened for the list."""
        msgs = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 't'}}},
                {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}, {'jsonrpc': '2.0', 'id': 'x', 'method': 'resources/list'},
                {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'get_object', 'arguments': {}}}]
        p = subprocess.run([sys.executable, os.path.join(ROOT, 'app', 'mcp_server.py')], input='\n'.join(json.dumps(m) for m in msgs) + '\nnot json\n',
                           capture_output=True, text=True, encoding='utf-8', timeout=60)
        out = {r.get('id'): r for r in map(json.loads, p.stdout.splitlines())}              # every line is a message
        self.assertEqual(set(out), {1, 2, 3, 'x', None}, p.stderr)
        self.assertEqual(out[1]['result']['protocolVersion'], '2025-06-18')
        self.assertEqual(out[1]['result']['serverInfo']['version'], server.VERSION)
        self.assertGreater(len(out[2]['result']['tools']), 25)
        self.assertEqual(out['x']['error']['code'], -32601)
        self.assertTrue(out[3]['result']['isError'])
        self.assertIn('missing: object', out[3]['result']['content'][0]['text'])

    def test_tools_are_well_formed(self):
        for t in mcp_server.TOOLS:
            s = t['inputSchema']
            self.assertRegex(t['name'], r'^[a-z_]{3,40}$')
            self.assertTrue(set(s['required']) <= set(s['properties']), t['name'])
            self.assertFalse(t['annotations']['readOnlyHint'] and t['annotations']['destructiveHint'], t['name'])
            self.assertEqual(t['description'].startswith('PAID. '), t['annotations']['openWorldHint'], t['name'])
        risky = {t['name'] for t in mcp_server.TOOLS if t['annotations']['destructiveHint']}
        self.assertLessEqual({'create_object', 'make_model_again', 'answer_card', 'delete_object', 'publish_to_prism', 'menaprop_api'}, risky)

    def test_a_slow_tool_does_not_hold_up_the_rest(self):
        go, out = threading.Event(), io.BytesIO()
        r, w = os.pipe()
        with mock.patch.dict(mcp_server.CALLS, {'app_status': lambda a: go.wait(10) and {'slow': True}}), os.fdopen(r, 'rb') as inp:
            t = threading.Thread(target=mcp_server.serve, args=(inp, out))
            t.start()
            with os.fdopen(w, 'wb') as pipe:
                for m in ({'id': 1, 'method': 'tools/call', 'params': {'name': 'app_status'}}, {'id': 2, 'method': 'ping'}):
                    pipe.write(json.dumps(m).encode() + b'\n'); pipe.flush()
                for _ in range(100):
                    if b'"id": 2' in out.getvalue():
                        break
                    threading.Event().wait(0.05)
                self.assertNotIn(b'"id": 1', out.getvalue())
                go.set()
            t.join(10)
        self.assertIn(b'"id": 1', out.getvalue())


class Tools(AppTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.srv = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        inst = os.path.join(_TMP, 'mcp_instance.json')
        with open(inst, 'w') as f:
            json.dump({'port': self.srv.server_address[1], 'token': server.TOKEN}, f)
        for p in (mock.patch.object(mcp_server, 'INSTANCE', inst), mock.patch.object(mcp_server.subprocess, 'Popen', side_effect=AssertionError('opened the app'))):
            p.start(); self.addCleanup(p.stop)

    def add(self, **kw):
        j = make_job(**kw)
        if j not in server.JOBS:
            server.JOBS.insert(0, j)
        return j

    def call(self, tool, **a):
        r = mcp_server.call_tool(tool, a)
        self.assertFalse(r.get('isError'), r['content'][0].get('text'))
        return json.loads(r['content'][0]['text']) if len(r['content']) == 1 and r['content'][0]['type'] == 'text' and r['content'][0]['text'][:1] == '{' else r['content']

    def err(self, tool, **a):
        r = mcp_server.call_tool(tool, a)
        self.assertTrue(r.get('isError'), r)
        return r['content'][0]['text']

    def test_objects_by_name_and_id(self):
        j = self.add(chat=[{'id': 'c1', 'role': 'confirm', 'state': 'pending', 'text': 'Texture it?', 'action': {'type': 'texture', 'params': {}}}])
        line = self.call('list_objects')['objects'][0]
        self.assertEqual((line['name'], line['asks']), ('obj', 1))
        self.assertEqual(self.call('list_objects', search='zzz')['objects'], [])
        for key in (j['id'], 'OBJ'):
            d = self.call('get_object', object=key)
            self.assertEqual((d['id'], d['waiting_for_an_answer'][0]['card_id']), (j['id'], 'c1'))
        self.assertIn('There is no object', self.err('get_object', object='nothing'))
        self.assertIn('unknown: colour', self.err('get_object', object='obj', colour='red'))

    def test_pictures_come_small_and_only_from_the_folder(self):
        j = self.add(image='input/obj.png')
        png(os.path.join(j['out_dir'], 'input', 'obj.png'), (3000, 1500))
        text, img, none = self.call('show_object', object='obj', pictures=['concept', 'render'])
        from PIL import Image
        with Image.open(io.BytesIO(base64.b64decode(img['data']))) as im:
            self.assertEqual((im.size[0], im.format), (mcp_server.PICTURE_PX, 'JPEG'))
        self.assertIn('has none', none['text'])
        png(os.path.join(_TMP, 'secret.png'))
        self.assertIn('has none', self.call('show_object', object='obj', file='../../secret.png')[0]['text'])

    def test_new_object_starts_with_the_choices(self):
        img = png(os.path.join(_TMP, 'concept.png'))
        with mock.patch.object(server, 'hf_source_keep_later'):
            r = self.call('create_object', name='lamp', image=img, faces=3000, texture_size=2048, ask_before_texture=False)
        j = server.job(r['id'])
        self.assertEqual((j['status'], j['settings']['faceLimit'], j['settings']['sizeLog2'], j['settings']['approveModel']), ('queued', 3000, 11, False))
        self.assertIn('exactly one', self.err('create_object', name='lamp2'))
        self.assertIn('not PNG', self.err('create_object', name='lamp2', image='C:/nope.png'))
        with mock.patch.object(server, 'hf_source_keep_later'):
            self.assertTrue(server.job(self.call('create_object', name='lamp3', image=img)['id'])['settings']['approveModel'])      # asks, as in the window

    def test_a_paid_step_runs_without_another_question(self):
        j = self.add(provider='tripo', tripo={'hd_model_id': 'hd', 'high_model_id': 'h'})
        with mock.patch.object(server, 'schedule', return_value=True) as sch:
            r = self.call('make_model_again', object='obj', image=png(os.path.join(_TMP, 'new.png')))
        self.assertEqual(len(r['started']), 1)
        self.assertEqual(sch.call_args[0][1], 'paid')
        self.assertEqual(j['paid_request']['action'], 'regenerate')
        self.assertTrue(os.path.isfile(os.path.join(j['out_dir'], j['paid_request']['image'])))               # copied into the object's folder
        self.assertEqual([m['state'] for m in j['chat'] if m['role'] == 'confirm'], ['approved'])
        self.assertIn('already waiting', self.err('make_texture_again', object='obj', prompt='gold'))           # never a second one on top

    def test_only_the_new_card_is_approved(self):
        j = self.add(provider='tripo', tripo={'hd_model_id': 'hd'}, chat=[{'id': 'old', 'role': 'confirm', 'state': 'pending', 'text': 'Send to Prism', 'action': {'type': 'publish_prism', 'params': {}}}])
        with mock.patch.object(server, 'schedule', return_value=True):
            self.call('make_texture_again', object='obj', prompt='gold')
        self.assertEqual(next(m for m in j['chat'] if m['id'] == 'old')['state'], 'pending')

    def test_answer_card(self):
        j = self.add(status='waiting', chat=[{'id': 'c1', 'role': 'confirm', 'state': 'pending', 'text': 'Start it?', 'action': {'type': 'start', 'params': {}}}])
        self.assertEqual(self.call('answer_card', object='obj', accept=True)['answer'], 'yes')
        self.assertEqual(j['status'], 'queued')
        self.assertIn('no such question', self.err('answer_card', object='obj', accept=True))

    def test_run_again_and_what_the_app_refuses(self):
        j = self.add()
        with mock.patch.object(server, 'schedule', return_value=True) as sch:
            self.call('run_again', object='obj', faces=2000)
        self.assertEqual((sch.call_args[0][1], j['settings']['faceLimit']), ('pipeline', 2000))
        self.assertIn('unknown material parameter', self.err('change_material', object='obj', values={'shine': 1}) if os.makedirs(os.path.join(j['out_dir'], 'substance'), exist_ok=True) is None else '')
        self.assertIn('The type is one of', self.err('menaprop_api', path='/api/jobs/%s/action' % j['id'], body={'type': 'format_disk'}))

    def test_delete_from_the_list_and_everywhere(self):
        a, b = self.add(), self.add(name='obj2')
        r = self.call('delete_object', object=a['id'])
        self.assertNotIn(a, server.JOBS)
        self.assertTrue(os.path.isdir(r['files_kept']))
        with mock.patch.object(server, 'asset_delete', return_value={'done': ['app']}) as gone:
            self.call('delete_object', object=b['id'], everywhere=True)
        self.assertEqual(gone.call_args[0][0], {'asset_path': server.prism_defaults(b)['asset_path']})

    def test_wait_ends_on_a_question_or_after_its_time(self):
        j = self.add(status='tripo')
        self.assertTrue(self.call('wait_object', object='obj', seconds=1)['still_running'])
        j['chat'] = [{'id': 'c', 'role': 'confirm', 'state': 'pending', 'text': 'ok?', 'action': {'type': 'texture'}}]
        self.assertIn('waiting_for_an_answer', self.call('wait_object', object='obj', seconds=30))

    def test_the_whole_api_is_there_but_nothing_else(self):
        self.assertIn('version', self.call('menaprop_api', method='GET', path='/api/state'))
        self.assertIn('starts with /api/', self.err('menaprop_api', path='/files/x'))
        self.assertIn('rig', self.err('rig_clips', object=self.add()['id']))            # the route exists (it was missing: "not found")
        self.assertNotIn('does not know', self.err('rig_clips', object=server.JOBS[0]['id']))

    def test_not_through_the_tunnel(self):
        for m, p in (('GET', '/api/objects'), ('GET', '/api/jobs/0123456789'), ('POST', '/api/mcp'), ('POST', '/api/jobs/0123456789/action')):
            self.assertFalse(server.remote.allowed(m, p), p)

    def test_opens_the_app_when_it_is_closed(self):
        started = []
        with mock.patch.object(mcp_server, '_alive', side_effect=lambda i: bool(started)), mock.patch.object(mcp_server.time, 'sleep'), \
                mock.patch.object(mcp_server.subprocess, 'Popen', side_effect=lambda cmd, **kw: started.append(cmd)):
            mcp_server.app()
        self.assertEqual(len(started), 1)
        self.assertTrue(started[0][-1].endswith('main.py'))


class Update(unittest.TestCase):
    def test_a_running_mcp_server_does_not_stop_an_update(self):
        import installed
        tgt = os.path.join(_TMP, 'inst_mcp')
        os.makedirs(tgt, exist_ok=True)
        exe = os.path.join(tgt, 'MenaProp-MCP.exe')
        shutil.copyfile(os.path.join(os.environ['SystemRoot'], 'System32', 'PING.EXE'), exe)
        p = subprocess.Popen([exe, '-n', '30', '127.0.0.1'], stdout=subprocess.DEVNULL, creationflags=installed.NOWIN)
        try:
            with self.assertRaises(OSError):
                os.remove(exe)                                                 # Windows holds it while it runs
            installed._drop_mcp(tgt)
            self.assertFalse(os.path.exists(exe))                              # its place is free for the new one
            self.assertEqual(len(os.listdir(tgt)), 1)
            self.assertIsNone(p.poll())
        finally:
            p.kill(); p.wait()
        installed._drop_mcp(tgt)                                               # the next update cleans up
        self.assertEqual(os.listdir(tgt), [])


class Connect(AppTest):
    def test_into_claude_code(self):
        home, calls = os.path.join(_TMP, 'home_mcp'), []
        os.makedirs(home, exist_ok=True)

        def claude(args, timeout=60):
            calls.append(args)
            d = {'mcpServers': {}} if args[1] == 'remove' else {'mcpServers': {'menaprop': {'command': args[args.index('--') + 1], 'args': args[args.index('--') + 2:]}}}
            with open(os.path.join(home, '.claude.json'), 'w') as f:
                json.dump(d, f)
            return mock.Mock(returncode=0, stdout='', stderr='')
        with mock.patch.dict(os.environ, {'USERPROFILE': home}), mock.patch.object(machine, '_claude', claude), mock.patch.object(machine, 'find_claude', return_value='claude'):
            self.assertFalse(server.mcp_act({})['connected'])
            d = server.mcp_act({'action': 'connect'})
            self.assertTrue(d['connected'])
            self.assertTrue(json.loads(d['config'])['mcpServers']['menaprop']['args'][-1].endswith('mcp_server.py'))
            self.assertEqual(calls[-1][:5], ['mcp', 'add', '--scope', 'user', 'menaprop'])
            self.assertFalse(server.mcp_act({'action': 'remove'})['connected'])
        self.assertIn('mcp__menaprop', chat.mcp_denied())


if __name__ == '__main__':
    unittest.main()
