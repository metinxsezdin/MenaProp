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


class ExportTests(unittest.TestCase):
    """Export to a folder: what is refused before anything is started (no Blender is run here)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='menaprop_exp_')
        self.job = {'id': 'e' * 10, 'name': 'crate1', 'status': 'done', 'out_dir': os.path.join(self.tmp, 'run')}
        os.makedirs(os.path.join(self.job['out_dir'], 'substance'))

    def finish(self):
        d = self.job['out_dir']
        for f in ('crate1_low.fbx', 'substance/crate1_AlbedoTransparency.png', 'substance/crate1_MetallicSmoothness.png',
                  'substance/crate1_Normal.png'):
            open(os.path.join(d, f), 'w').close()

    def test_folder_must_be_a_real_absolute_folder(self):
        self.finish()
        for folder in ('', 'relative/path', os.path.join(self.tmp, 'missing')):
            with self.assertRaises(ValueError, msg=folder):
                server.export_start(self.job, {'folder': folder})
        self.assertNotIn(self.job['id'], server.EXPORT_BUSY)

    def test_unfinished_or_running_object_is_refused(self):
        with self.assertRaises(ValueError):                       # no low-poly, no maps yet
            server.export_start(self.job, {'folder': self.tmp})
        self.finish()
        self.job['status'] = 'pipeline'
        with self.assertRaises(ValueError):
            server.export_start(self.job, {'folder': self.tmp})

    def test_one_export_at_a_time_per_object(self):
        self.finish()
        server.EXPORT_BUSY.add(self.job['id'])
        try:
            with self.assertRaises(ValueError):
                server.export_start(self.job, {'folder': self.tmp})
        finally:
            server.EXPORT_BUSY.discard(self.job['id'])

    def test_export_copies_the_unity_files(self):
        self.finish()
        made = {}

        def fake_fbx(j, low, maps, fbx, lods=False):
            made.update(fbx=fbx, lods=lods)
            open(fbx, 'w').close()
        with mock.patch.object(server, 'unity_fbx', fake_fbx), mock.patch.object(server, 'update', lambda j, **kw: j.update(kw)),                 mock.patch.object(server, 'chat_add', lambda *a, **k: None), mock.patch.object(server, 'log', lambda *a: None):
            server.run_export(self.job, self.tmp, lods=True)
        out = os.path.join(self.tmp, 'crate1')
        self.assertEqual(sorted(os.listdir(out)), ['crate1.fbx', 'crate1_AlbedoTransparency.png', 'crate1_MetallicSmoothness.png', 'crate1_Normal.png'])
        self.assertTrue(made['lods'])
        self.assertTrue(self.job['export']['folder'].endswith('/crate1'))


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

    def test_a_tagged_installation_has_its_own_name_folder_and_entry(self):
        import importlib
        with mock.patch.dict(os.environ, {'MENAPROP_INSTALL_TAG': 'self-test!'}):
            tagged = importlib.reload(installed)
            try:
                self.assertEqual(tagged.TAG, 'selftest')
                self.assertTrue(tagged.target().endswith('MenaProp-selftest'))
                self.assertTrue(tagged.REG.endswith('MenaProp-selftest'))
                self.assertEqual(tagged.APP, 'MenaProp selftest')
            finally:
                os.environ.pop('MENAPROP_INSTALL_TAG', None)
                importlib.reload(installed)
        self.assertTrue(installed.REG.endswith('Uninstall' + chr(92) + 'MenaProp'))

    def test_running_app_blocks_the_update(self):
        installed.install(self.payload({'MenaProp.exe': 'one'}), tgt=self.tgt)
        with mock.patch.object(installed, 'in_use', lambda tgt=None: True):
            with self.assertRaises(RuntimeError):
                installed.install(self.payload({'MenaProp.exe': 'two'}), tgt=self.tgt)


if __name__ == '__main__':
    unittest.main()
