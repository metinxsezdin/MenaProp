"""Quick clip changes without Claude (app/riganim.py, 2026-12-07): retime, remove, reversed copy, undo, on a spec;
the server rebuilds through rig_build.py (Blender is not run here: subprocess is replaced)."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_app  # noqa: E402,F401  (every app path in a temp folder first)
import riganim  # noqa: E402
import server  # noqa: E402

SPEC = {'mesh': '../chest_low.fbx', 'name': 'chest', 'bones': [{'name': 'root'}, {'name': 'lid', 'parent': 'root'}],
        'animations': [{'name': 'Open', 'fps': 30, 'keys': [{'frame': 1, 'rot': {'lid': [0, 0, 0]}},
                                                           {'frame': 11, 'rot': {'lid': [-40, 0, 0]}},
                                                           {'frame': 31, 'rot': {'lid': [-70, 0, 0]}}]}]}


class Changes(unittest.TestCase):
    def test_retime_spreads_the_keys(self):
        s = riganim.change(SPEC, {'action': 'retime', 'clip': 'Open', 'seconds': 2})
        self.assertEqual([k['frame'] for k in s['animations'][0]['keys']], [1, 21, 61])
        self.assertEqual([k['frame'] for k in SPEC['animations'][0]['keys']], [1, 11, 31])     # the original is untouched
        s = riganim.change(SPEC, {'action': 'retime', 'clip': 'Open', 'seconds': 0.1})          # 3 frames for 3 keys
        self.assertEqual([k['frame'] for k in s['animations'][0]['keys']], [1, 2, 4])
        self.assertEqual(riganim.clips(s)[0]['seconds'], 0.1)
        for bad in (0, 61, -1):
            with self.assertRaises(ValueError):
                riganim.change(SPEC, {'action': 'retime', 'clip': 'Open', 'seconds': bad})

    def test_reversed_copy_and_remove(self):
        s = riganim.change(SPEC, {'action': 'copy', 'clip': 'Open', 'name': 'Close', 'reverse': True})
        close = s['animations'][1]
        self.assertEqual([(k['frame'], k['rot']['lid'][0]) for k in close['keys']], [(1, -70), (21, -40), (31, 0)])
        with self.assertRaises(ValueError):
            riganim.change(s, {'action': 'copy', 'clip': 'Open', 'name': 'Close'})                 # the name is taken
        with self.assertRaises(ValueError):
            riganim.change(s, {'action': 'copy', 'clip': 'Open', 'name': '../x'})
        s = riganim.change(s, {'action': 'remove', 'clip': 'Open'})
        self.assertEqual([a['name'] for a in s['animations']], ['Close'])
        with self.assertRaises(ValueError):
            riganim.change(s, {'action': 'remove', 'clip': 'Open'})


class InTheApp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='menaprop_riganim_')
        os.makedirs(os.path.join(self.tmp, 'rig'))
        with open(riganim.spec_path(self.tmp), 'w', encoding='utf-8') as f:
            json.dump(SPEC, f)
        self.job = {'id': 'e' * 10, 'name': 'chest', 'out_dir': self.tmp, 'rig': {'fbx': 'rig/chest_rigged.fbx'}, 'log': []}
        self.blender = os.path.join(self.tmp, 'blender.exe')
        open(self.blender, 'w').close()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_with(self, out):
        built = []

        def run(cmd, **k):
            built.append(json.load(open(cmd[-1], encoding='utf-8')))
            return mock.Mock(stdout=out, stderr='')
        with mock.patch.object(server, 'config', lambda: {'blender': self.blender}), \
                mock.patch.object(server.subprocess, 'run', run), \
                mock.patch.object(server, 'rig_register', lambda j, since: None), \
                mock.patch.object(server, 'log', lambda *a: None):
            return built

    def test_change_rebuild_and_undo(self):
        with mock.patch.object(server, 'config', lambda: {'blender': self.blender}), \
                mock.patch.object(server.subprocess, 'run', lambda cmd, **k: mock.Mock(stdout='RIG DONE 2 bones, 1 clips', stderr='')), \
                mock.patch.object(server, 'rig_register', lambda j, since: None), mock.patch.object(server, 'log', lambda *a: None):
            r = server.rig_clips(self.job, {'action': 'retime', 'clip': 'Open', 'seconds': 2})
            self.assertEqual(r['clips'][0]['seconds'], 2.0)
            self.assertTrue(r['undo'])
            r = server.rig_clips(self.job, {'action': 'undo'})
            self.assertEqual(r['clips'][0]['seconds'], 1.0)
            self.assertFalse(r['undo'])

    def test_a_failed_build_puts_the_spec_back(self):
        with mock.patch.object(server, 'config', lambda: {'blender': self.blender}), \
                mock.patch.object(server.subprocess, 'run', lambda cmd, **k: mock.Mock(stdout='RIG ERROR bad', stderr='')):
            with self.assertRaises(ValueError):
                server.rig_clips(self.job, {'action': 'remove', 'clip': 'Open'})
        self.assertEqual([a['name'] for a in riganim.load(self.tmp)['animations']], ['Open'])

    def test_no_rig_no_change(self):
        with self.assertRaises(ValueError):
            server.rig_clips(dict(self.job, rig=None), {'action': 'list'})
        self.assertFalse(server.remote.allowed('POST', '/api/jobs/0123456789/rigclips'))


if __name__ == '__main__':
    unittest.main()
