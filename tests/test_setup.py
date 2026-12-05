# Tests of the first-run checklist (app/machine.py, server.setup_*) and of the installer's file work
# (app/installed.py). Same safety as test_app.py, which is imported first for its temp-folder redirection: no
# network, no Claude Code process, nothing written outside the temp folder, no registry, no shortcuts.
#   python -m unittest discover -s tests -p "test_*.py" -v
import json
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_app  # noqa: E402,F401  (redirects every app path into a temp folder before the app is imported)
import installed  # noqa: E402
import machine  # noqa: E402
import server  # noqa: E402


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.patches = [mock.patch.object(machine, 'refresh_slow', lambda *a, **k: None),
                        mock.patch.object(machine, 'write_config', lambda root: machine.read_config()),
                        mock.patch.object(server.webbrowser, 'open', lambda *a, **k: True)]
        for p in self.patches:
            p.start()
        machine.SLOW.update(claude='ready', tripo='connected')
        self.jobs, server.JOBS = server.JOBS, []
        if os.path.isfile(server.SETTINGS):
            os.remove(server.SETTINGS)

    def tearDown(self):
        server.JOBS = self.jobs
        for p in self.patches:
            p.stop()
        machine.SLOW.update(claude=None, tripo=None)

    def test_new_user_is_sent_to_setup_and_done_ends_it(self):
        self.assertTrue(server.setup_needed())
        server.setup_act({'id': 'done'}, 0)
        self.assertFalse(server.setup_needed())

    def test_user_with_objects_is_not_sent_to_setup(self):
        server.JOBS = [{'id': 'a' * 10, 'status': 'done'}]
        self.assertFalse(server.setup_needed())

    def test_checklist_rows(self):
        d = server.setup_state()
        self.assertEqual([r['id'] for r in d['required']], ['blender', 'painter', 'designer', 'magick', 'claude', 'generator'])
        self.assertEqual([r['id'] for r in d['optional']], ['prism', 'unity', 'higgsfield'])
        self.assertEqual({r['id']: r['state'] for r in d['required']}['claude'], 'ready')
        self.assertFalse(d['ready'])                      # the test config has no Blender / Painter
        self.assertTrue(all(r['state'] in ('ready', 'off', 'later') for r in d['optional']))

    def test_missing_claude_blocks_the_generator_row(self):
        machine.SLOW.update(claude='missing', tripo='no-claude')
        rows = {r['id']: r for r in server.setup_state()['required']}
        self.assertEqual(rows['claude']['state'], 'missing')
        self.assertNotIn('tripo-connect', [a['id'] for a in rows['generator']['actions']])

    def test_later_is_remembered(self):
        d = server.setup_act({'id': 'later:higgsfield'}, 0)
        self.assertEqual({r['id']: r['state'] for r in d['optional']}['higgsfield'], 'later')

    def test_locate_checks_the_file_and_is_remembered(self):
        d = tempfile.mkdtemp(prefix='menaprop_loc_')
        open(os.path.join(d, 'blender.exe'), 'w').close()
        open(os.path.join(d, 'notes.txt'), 'w').close()
        for key, name in (('blender', 'notes.txt'), ('blender', 'missing.exe'), ('designer', 'blender.exe'), ('zbrush', 'blender.exe')):
            with self.assertRaises(ValueError, msg=(key, name)):
                machine.locate(key, os.path.join(d, name))
        machine.locate('blender', os.path.join(d, 'blender.exe'))
        self.assertEqual(os.path.normpath(machine.find_blender()), os.path.join(d, 'blender.exe'))
        cfg = machine.read_config(); cfg.pop('manual'); json.dump(cfg, open(machine.CFG, 'w'))

    def test_bad_actions_are_refused(self):
        for body in ({'id': 'nope'}, {'id': 'link:evil'}, {'id': 'later:blender'}, {'id': 'hunyuan-key', 'value': 'short'},
                     {'id': 'unity-pick', 'value': ''}, {'id': 'sample'}, {'id': 'locate:blender', 'value': 'nope'}):
            with self.assertRaises(ValueError, msg=body):
                server.setup_act(body, 0)


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='menaprop_inst_')
        self.tgt = os.path.join(self.tmp, 'Programs', 'MenaProp')
        self.patches = [mock.patch.object(installed, '_make_shortcut', lambda lnk, exe: True),
                        mock.patch.object(installed, '_register', lambda *a: None),
                        mock.patch.object(installed, 'shortcuts', lambda: [os.path.join(self.tmp, 'MenaProp.lnk')])]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def payload(self, files):
        p = os.path.join(self.tmp, 'payload.zip')
        with zipfile.ZipFile(p, 'w') as z:
            for name, text in files.items():
                z.writestr(name, text)
        return p

    def test_install_then_update_replaces_only_program_files(self):
        r = installed.install(self.payload({'MenaProp.exe': 'one', 'VERSION': '1.0.0', '_internal/a.dll': 'x', 'tripo/old.py': ''}), tgt=self.tgt)
        self.assertEqual(r['exe'], os.path.join(self.tgt, 'MenaProp.exe'))
        self.assertEqual(installed.installed_version(self.tgt), '1.0.0')
        with open(os.path.join(self.tgt, 'notes.txt'), 'w') as f:      # something the user put there
            f.write('mine')
        installed.install(self.payload({'MenaProp.exe': 'two', 'VERSION': '1.1.0', '_internal/b.dll': 'y'}), tgt=self.tgt)
        self.assertEqual(installed.installed_version(self.tgt), '1.1.0')
        self.assertFalse(os.path.exists(os.path.join(self.tgt, '_internal', 'a.dll')))
        self.assertFalse(os.path.exists(os.path.join(self.tgt, 'tripo')))
        self.assertTrue(os.path.isfile(os.path.join(self.tgt, 'notes.txt')))

    def test_payload_that_writes_outside_is_refused(self):
        with self.assertRaises(RuntimeError):
            installed.install(self.payload({'MenaProp.exe': '', '../outside.txt': 'x'}), tgt=self.tgt)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'Programs', 'outside.txt')))

    def test_payload_without_the_exe_is_refused(self):
        with self.assertRaises(RuntimeError):
            installed.install(self.payload({'VERSION': '1.0.0'}), tgt=self.tgt)

    def test_running_app_blocks_the_update(self):
        installed.install(self.payload({'MenaProp.exe': 'one'}), tgt=self.tgt)
        with mock.patch.object(installed, 'in_use', lambda tgt=None: True):
            with self.assertRaises(RuntimeError):
                installed.install(self.payload({'MenaProp.exe': 'two'}), tgt=self.tgt)


if __name__ == '__main__':
    unittest.main()
