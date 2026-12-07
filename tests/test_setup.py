# Tests of the first-run checklist (app/machine.py, server.setup_*) and of the installer's file work
# (app/installed.py). Same safety as test_app.py, which is imported first for its temp-folder redirection: no
# network, no Claude Code process, nothing written outside the temp folder, no registry, no shortcuts.
#   python -m unittest discover -s tests -p "test_*.py" -v
import json
import os
import sys
import tempfile
import time
import types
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
        self.assertEqual([r['id'] for r in d['optional']], ['prism', 'unity', 'higgsfield', 'zbrush'])
        self.assertEqual({r['id']: r['state'] for r in d['required']}['claude'], 'ready')
        self.assertFalse(d['ready'])                      # the test config has no Blender / Painter
        self.assertTrue(all(r['state'] in ('ready', 'off', 'later') for r in d['optional']))

    def test_zbrush_row_locate_and_later(self):
        rows = {r['id']: r for r in server.setup_state()['optional']}
        self.assertEqual(rows['zbrush']['state'], 'off')                       # optional: never blocks the setup
        self.assertIn('locate:zbrush', [a['id'] for a in rows['zbrush']['actions']])
        self.assertEqual({r['id']: r['state'] for r in server.setup_act({'id': 'later:zbrush'}, 0)['optional']}['zbrush'], 'later')
        d = tempfile.mkdtemp(prefix='menaprop_zb_')
        exe = os.path.join(d, 'ZBrush.exe')
        open(exe, 'w').close()
        machine.locate('zbrush', exe)
        self.assertEqual(machine.manual('zbrush').lower(), exe.replace('\\', '/').lower())
        with mock.patch.dict(os.environ, {'PROP_ZBRUSH': exe}):
            self.assertEqual(machine.find_zbrush(), exe)

    def test_missing_claude_blocks_the_generator_row(self):
        machine.SLOW.update(claude='missing', tripo='no-claude')
        rows = {r['id']: r for r in server.setup_state()['required']}
        self.assertEqual(rows['claude']['state'], 'missing')
        self.assertNotIn('tripo-connect', [a['id'] for a in rows['generator']['actions']])

    def prism_project(self):
        root = tempfile.mkdtemp(prefix='menaprop_pp_')
        pj = os.path.join(root, 'Nameless_Gate', '00_Pipeline', 'pipeline.json')
        os.makedirs(os.path.dirname(pj))
        with open(pj, 'w') as f:
            f.write('{}')
        return root, pj

    def test_prism_needs_a_project(self):
        root, pj = self.prism_project()
        with mock.patch.object(machine, 'find_prism', lambda: 'C:/Program Files/Prism Pipeline/v2.1.4.3'):
            row = {r['id']: r for r in server.setup_state()['optional']}['prism']
            self.assertEqual((row['state'], [a['id'] for a in row['actions']]), ('off', ['prism-pick', 'later:prism']))
            for picked in (pj, os.path.dirname(pj), os.path.join(root, 'Nameless_Gate')):    # the file, 00_Pipeline, the project
                self.assertEqual(os.path.normcase(machine.prism_project_file(picked)), os.path.normcase(pj))
            with mock.patch.object(server, 'prism_library', lambda **k: None):
                d = server.setup_act({'id': 'prism-set', 'value': os.path.join(root, 'Nameless_Gate')}, 0)
            row = {r['id']: r for r in d['optional']}['prism']
            self.assertEqual((row['state'], row['detail']), ('ready', 'Nameless_Gate'))
            self.assertEqual(os.path.normcase(server.settings_get()['prism_project']), os.path.normcase(pj))
            with self.assertRaises(ValueError):
                server.setup_act({'id': 'prism-set', 'value': root}, 0)                      # not a project

    def test_library_list_on_a_new_computer(self):
        """Prism's recent list is empty there: the selected project and the ones on the drives are offered too."""
        root, pj = self.prism_project()
        other = os.path.join(root, 'Other', '00_Pipeline', 'pipeline.json')
        os.makedirs(os.path.dirname(other)); open(other, 'w').close()
        done = type('P', (), {'stdout': 'RESULT {"current": null, "projects": []}\n', 'stderr': '', 'returncode': 0})()
        server.PRISM_CACHE['data'] = None
        server.DRIVE_PROJECTS.update(t=time.time(), list=[other, pj], busy=False)
        with mock.patch.object(server, 'prism_python', lambda: 'C:/Prism/Python313/python.exe'), \
                mock.patch.object(server.subprocess, 'run', lambda *a, **k: done), \
                mock.patch.object(server, 'settings_get', lambda: {'prism_project': pj}):
            d = server.prism_projects(force=True)
        self.assertEqual([p['name'] for p in d['projects']], ['Nameless_Gate', 'Other'])          # selected first, no doubles
        self.assertEqual(d['projects'][0]['where'], root)
        self.assertTrue(d['prism_found'] and d['projects'][1]['reachable'])
        server.PRISM_CACHE['data'] = None
        server.DRIVE_PROJECTS.update(t=0, list=[], busy=False)

    def test_prism_prefs_follow_prism(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'prism'))
        import publish_prism
        with mock.patch.dict(os.environ, {'PRISM_USER_PREFS': 'D:/prefs'}):
            self.assertEqual(publish_prism.prism_prefs(), 'D:/prefs')
        import ctypes                                   # Windows' own Documents (machine.documents is a temp folder in tests)
        buf = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)
        self.assertEqual(os.path.normcase(publish_prism.prism_prefs()), os.path.normcase(os.path.join(buf.value, 'Prism2')))

    def test_prism_choices_from_prism_and_the_drives(self):
        root, pj = self.prism_project()
        with mock.patch.object(server, 'prism_projects', lambda force=False: {'projects': [{'config': pj}, {'config': 'X:/gone/00_Pipeline/pipeline.json'}]}), \
                mock.patch.object(machine, 'find_prism_projects', lambda: [pj]):
            d = server.setup_act({'id': 'prism-projects'}, 0)
        self.assertEqual([(c['name'], os.path.normcase(c['path'])) for c in d['prism_choices']], [('Nameless_Gate', os.path.normcase(pj))])

    def test_higgsfield_link_comes_back(self):
        with mock.patch.object(server.higgsfield_mcp, 'connect_url', lambda port: 'https://example.invalid/auth?state=x'):
            d = server.setup_act({'id': 'higgsfield'}, 8766)
        self.assertEqual(d['link'], {'tool': 'higgsfield', 'url': 'https://example.invalid/auth?state=x'})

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


class CandidateTests(unittest.TestCase):
    """Low-poly candidates and finals: what is refused, and what a pick and a final mark do (no Blender is run)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='menaprop_cand_')
        out = os.path.join(self.tmp, 'run')
        os.makedirs(os.path.join(out, 'source'))
        os.makedirs(os.path.join(out, 'substance'))
        self.job = {'id': 'c' * 10, 'name': 'urn1', 'mode': 'tripo', 'status': 'done', 'out_dir': out,
                    'settings': {'faceLimit': 5000, 'sizeLog2': 10}, 'chat': []}

    def test_candidates_need_an_hd_model_and_sane_face_counts(self):
        with self.assertRaises(ValueError) as e:
            server.candidates_start(self.job, {'faces': [1000, 3000]})
        self.assertIn('no HD model', str(e.exception))
        open(os.path.join(self.job['out_dir'], 'source', 'urn1_high_src.glb'), 'w').close()
        for faces in ([100], [60000], list(range(500, 4500, 500)), 'x'):
            with self.assertRaises((ValueError, TypeError), msg=faces):
                server.candidates_start(self.job, {'faces': faces})
        self.job['status'] = 'pipeline'
        with self.assertRaises(ValueError):
            server.candidates_start(self.job, {'faces': [1000]})
        self.assertNotIn(self.job['id'], server.CAND_BUSY)

    def test_pick_sets_the_face_limit_and_runs_the_free_part_again(self):
        self.job['candidates'] = [{'n': 1, 'faces': 1000, 'tris': 980, 'pic': 'candidates/c1.jpg', 'batch': 1}]
        queued = []
        with mock.patch.object(server, 'update', lambda j, **kw: j.update(kw)), mock.patch.object(server, 'chat_note', lambda *a: None),                 mock.patch.object(server, 'schedule', lambda j, kind, from_chat=True: queued.append(kind) or True):
            with self.assertRaises(ValueError):
                server.candidate_pick(self.job, 7)
            server.candidate_pick(self.job, 1)
        self.assertEqual(self.job['settings']['faceLimit'], 1000)
        self.assertEqual(self.job['picked'], 1)
        self.assertEqual(queued, ['pipeline'])

    def test_final_copies_the_unity_files_and_never_deletes(self):
        d = self.job['out_dir']
        with mock.patch.object(server, 'update', lambda j, **kw: j.update(kw)), mock.patch.object(server, 'chat_note', lambda *a: None),                 mock.patch.object(server, 'config', lambda: {'runs': os.path.join(self.tmp, 'runs')}):
            with self.assertRaises(ValueError):                   # nothing finished yet
                server.final_set(self.job, True)
            for f in ('urn1_low.fbx', 'substance/urn1_AlbedoTransparency.png', 'substance/urn1_MetallicSmoothness.png', 'substance/urn1_Normal.png'):
                open(os.path.join(d, f), 'w').close()
            server.final_set(self.job, True)
            folder = os.path.join(self.tmp, 'runs', '_final', 'urn1')
            self.assertEqual(len(os.listdir(folder)), 4)
            self.assertTrue(self.job['final']['t'])
            server.final_set(self.job, False)
            self.assertIsNone(self.job['final'])
            self.assertEqual(len(os.listdir(folder)), 4)


class PaidCandidateTests(unittest.TestCase):
    """Tripo-made candidates, candidates from files and the stop before the texture. No Tripo, Claude or Blender runs:
    the agent and the picture are replaced, so what is checked is what gets asked for and what is recorded."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='menaprop_paid_')
        out = os.path.join(self.tmp, 'run')
        os.makedirs(os.path.join(out, 'source'))
        os.makedirs(os.path.join(out, 'input'))
        open(os.path.join(out, 'source', 'urn1_high_src.glb'), 'w').close()
        with open(os.path.join(out, 'input', 'urn1.png'), 'wb') as f:
            f.write(b'png')
        self.blender = os.path.join(self.tmp, 'blender.exe')
        open(self.blender, 'w').close()
        self.job = {'id': 'd' * 10, 'name': 'urn1', 'mode': 'tripo', 'status': 'done', 'out_dir': out, 'image': 'input/urn1.png',
                    'settings': {'faceLimit': 5000, 'sizeLog2': 10}, 'chat': [], 'tripo': {'hd_model_id': 'H' * 36}}
        self.notes = []
        self.patches = [mock.patch.object(server, 'update', lambda j, **kw: j.update(kw)),
                        mock.patch.object(server, 'chat_note', lambda j, t: self.notes.append(t)),
                        mock.patch.object(server, 'chat_add', lambda j, role, text, **kw: j['chat'].append(dict(kw, role=role, text=text, id='m%d' % len(j['chat'])))),
                        mock.patch.object(server, 'log', lambda *a: None),
                        mock.patch.object(server, 'save_jobs', lambda: None),
                        mock.patch.object(server, 'config', lambda: {'blender': self.blender, 'runs': self.tmp}),
                        mock.patch.object(server, 'COSTS_FILE', os.path.join(self.tmp, 'costs.json')),
                        mock.patch.object(server.tripo_agent, 'find_claude', lambda: 'claude')]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        server.CAND_BUSY.discard(self.job['id'])

    def start(self, d):
        """candidates_start with the worker thread run inline; returns the thread's (function, arguments)."""
        got = []

        class T:
            def __init__(self, target, args, daemon=None):
                got.append((target, args))

            def start(self):
                pass
        with mock.patch.object(server.threading, 'Thread', T):
            server.candidates_start(self.job, d)
        return got[0]

    def test_paid_candidates_need_the_approval_flag(self):
        for src in ('p1', 'p2', 'retopo'):
            with self.assertRaises(ValueError) as e:
                server.candidates_start(self.job, {'source': src, 'faces': [1000]})
            self.assertIn('approve', str(e.exception))
            with self.assertRaises(ValueError):
                server.candidates_start(self.job, {'source': src, 'faces': [1000], 'paid': 'yes'})
        self.assertNotIn(self.job['id'], server.CAND_BUSY)
        self.assertNotIn('cand_pending', self.job)

    def test_tripo_candidates_keep_to_what_tripo_accepts(self):
        for src in ('p1', 'p2'):
            with self.assertRaises(ValueError) as e:
                server.candidates_start(self.job, {'source': src, 'faces': [25000], 'paid': True})
            self.assertIn('20000', str(e.exception))
        self.assertNotIn('cand_pending', self.job)

    def test_what_each_paid_kind_needs(self):
        with self.assertRaises(ValueError):
            server.candidates_start(self.job, {'source': 'nope', 'faces': [1000], 'paid': True})
        self.job['tripo'] = {}
        with self.assertRaises(ValueError) as e:
            server.candidates_start(self.job, {'source': 'retopo', 'faces': [1000], 'paid': True})
        self.assertIn('not on Tripo', str(e.exception))
        self.job['image'] = None
        with self.assertRaises(ValueError) as e:
            server.candidates_start(self.job, {'source': 'p1', 'faces': [1000], 'paid': True})
        self.assertIn('concept image', str(e.exception))

    def test_retopo_uses_the_untextured_model_when_there_is_one(self):
        fn, args = self.start({'source': 'retopo', 'faces': [1000], 'paid': True})
        self.assertEqual((args[1], args[2], args[7]), ('retopo', 'smart', 'H' * 36))
        server.CAND_BUSY.discard(self.job['id'])
        self.job['tripo']['high_model_id'] = 'U' * 36
        self.job['cand_pending'] = None
        fn, args = self.start({'source': 'retopo', 'faces': [1000], 'paid': True})
        self.assertEqual((args[2], args[7]), ('remesh', 'U' * 36))

    def test_the_same_request_again_keeps_its_numbers_and_keys(self):
        self.job['candidates'] = [{'n': 1, 'faces': 1000, 'tris': 900, 'batch': 1}, {'n': 2, 'faces': 2000, 'tris': 1900, 'batch': 1}]
        fn, a1 = self.start({'source': 'p1', 'faces': [1000, 3000], 'paid': True})
        self.assertEqual((a1[4], a1[5]), (3, 2))                        # first number, batch
        server.CAND_BUSY.discard(self.job['id'])
        fn, a2 = self.start({'source': 'p1', 'faces': [1000, 3000], 'paid': True})        # it stopped half way: asked again
        self.assertEqual((a2[4], a2[5]), (3, 2))
        server.CAND_BUSY.discard(self.job['id'])
        fn, a3 = self.start({'source': 'p1', 'faces': [1500], 'paid': True})              # something else: new numbers
        self.assertEqual((a3[4], a3[5]), (5, 3))
        k = server.tripo_agent.candidate_key
        self.assertEqual(k('mp-urn1-x', 'p1', 2, 3, 1000), k('mp-urn1-x', 'p1', 2, 3, 1000))
        self.assertNotEqual(k('mp-urn1-x', 'p1', 2, 3, 1000), k('mp-urn1-x', 'p1', 3, 3, 1000))

    def test_a_tripo_batch_records_models_costs_and_failures(self):
        fn, args = self.start({'source': 'p1', 'faces': [1000, 3000], 'paid': True})
        out = os.path.join(self.job['out_dir'], 'candidates')

        def agent(kind, items, key_prefix, batch, work_dir, on_step, on_proc=None, image=None, source_model=None):
            self.assertEqual((kind, items, batch), ('p1', [(1, 1000), (2, 3000)], 1))
            self.assertTrue(os.path.isfile(image))
            for n, f in items:
                key = {'idempotency_key': server.tripo_agent.candidate_key(key_prefix, kind, batch, n, f)}
                on_step('Tripo: model task started', 'tripo_image_to_model', key)
                on_step('Tripo: model task started', 'tripo_image_to_model', key)      # a replay is not a second charge
            on_step('Tripo: waiting for the task', 'tripo_get_model_task', {})
            return {'ok': True, 'candidates': [{'n': 1, 'model_id': 'M1', 'url': 'https://x.tripo3d.com/a/c1.glb?sig=1'},
                                               {'n': 2, 'error': 'the task failed on Tripo'}, {'n': 9, 'url': 'https://evil/x.glb'}]}

        def fetch(url, out_dir, stem):
            self.assertIn('tripo3d.com', url)
            os.makedirs(out_dir, exist_ok=True)
            open(os.path.join(out_dir, stem + '.glb'), 'w').close()
            return os.path.join(out_dir, stem + '.glb')
        with mock.patch.object(server.tripo_agent, 'candidates', agent), mock.patch.object(server, 'fetch_model', fetch), \
                mock.patch.object(server, 'cand_picture', lambda b, o, n, p: 1234):
            fn(*args)
        c = self.job['candidates']
        self.assertEqual(len(c), 1)
        self.assertEqual((c[0]['n'], c[0]['source'], c[0]['file'], c[0]['tris'], c[0]['faces'], c[0]['model']),
                         (1, 'p1', 'candidates/c1.glb', 1234, 1000, 'M1'))
        self.assertTrue(os.path.isfile(os.path.join(out, 'c1.glb')))
        self.assertEqual([x['kind'] for x in self.job['costs']], ['tripo_candidate', 'tripo_candidate'])
        self.assertIsNone(self.job['cand_pending'])
        self.assertTrue(any('#2' in n and 'failed on Tripo' in n for n in self.notes))
        self.assertNotIn(self.job['id'], server.CAND_BUSY)
        self.assertFalse(any('sig=' in json.dumps(self.job) for _ in [0]))          # no signed link in the record

    def test_a_stopped_batch_keeps_its_request_for_the_next_try(self):
        fn, args = self.start({'source': 'p2', 'faces': [1000], 'paid': True})

        def agent(*a, **kw):
            raise RuntimeError('Claude Code gave no result')
        with mock.patch.object(server.tripo_agent, 'candidates', agent):
            fn(*args)
        self.assertEqual(self.job['cand_pending']['kind'], 'p2')
        self.assertTrue(any('without paying twice' in n for n in self.notes))
        self.assertNotIn(self.job['id'], server.CAND_BUSY)

    def test_model_links_must_be_tripo_https_models(self):
        for url in ('http://x.tripo3d.com/a.glb', 'https://evil.example/a.glb', 'https://x.tripo3d.com/a.exe', 'file:///c:/a.glb'):
            with self.assertRaises(RuntimeError, msg=url):
                server.fetch_model(url, self.tmp, 'c1')

    def test_files_become_candidates_and_a_pick_makes_the_file_the_low(self):
        good = os.path.join(self.tmp, 'web.glb')
        open(good, 'w').close()
        for files in ([], [os.path.join(self.tmp, 'missing.glb')], [__file__], [good] * 7, 'x'):
            with self.assertRaises(ValueError, msg=files):
                server.candidates_start(self.job, {'source': 'file', 'files': files})
        fn, args = self.start({'source': 'file', 'files': [good]})
        with mock.patch.object(server, 'cand_picture', lambda b, o, n, p: 8200):
            fn(*args)
        c = self.job['candidates'][0]
        self.assertEqual((c['n'], c['source'], c['file'], c['origin']), (1, 'file', 'candidates/c1.glb', 'web.glb'))
        self.assertFalse(self.job.get('costs'))
        queued = []
        with mock.patch.object(server, 'schedule', lambda j, kind, from_chat=True: queued.append(kind) or True):
            server.candidate_pick(self.job, 1)
        self.assertEqual((self.job['low_pick'], self.job['picked'], self.job['settings']['faceLimit']), ('candidates/c1.glb', 1, 8200))
        self.assertEqual(server.low_pick(self.job), os.path.join(self.job['out_dir'], 'candidates/c1.glb'))
        self.job['candidates'].append({'n': 2, 'faces': 1000, 'tris': 990, 'batch': 2, 'source': 'blender'})
        with mock.patch.object(server, 'schedule', lambda j, kind, from_chat=True: True):
            server.candidate_pick(self.job, 2)                                   # back to one the pipeline makes itself
        self.assertIsNone(self.job['low_pick'])
        self.assertIsNone(server.low_pick(self.job))

    def test_the_pipeline_is_told_about_a_picked_low(self):
        os.makedirs(os.path.join(self.job['out_dir'], 'candidates'))
        open(os.path.join(self.job['out_dir'], 'candidates', 'c3.fbx'), 'w').close()
        self.job['low_pick'] = 'candidates/c3.fbx'
        cmds = []

        class P:
            stdout, returncode = [], 1

            def __init__(self, cmd, **kw):
                cmds.append(cmd)

            def wait(self):
                pass
        with mock.patch.object(server.subprocess, 'Popen', P):
            for kw in ({}, {'material_only': True}, {'edit_low': 'x.fbx'}):
                try:
                    server.run_pipeline(self.job, **kw)
                except Exception:  # noqa: BLE001  the fake run "fails"; only the command matters here
                    pass
        self.assertIn('--outside-low', cmds[0])
        self.assertEqual(cmds[0][cmds[0].index('--low-file') + 1], os.path.join(self.job['out_dir'], 'candidates/c3.fbx'))
        self.assertNotIn('--outside-low', cmds[1])
        self.assertNotIn('--outside-low', cmds[2])
        self.assertIn('--edited-low', cmds[2])

    def test_the_stop_before_the_texture(self):
        j = self.job
        j['tripo'] = {}
        self.assertFalse(server.model_gate(j))                       # the setting is off: nothing changes
        j['settings']['approveModel'] = True
        calls = []

        def run_tripo(job, paid=None, geometry_only=False):
            calls.append(geometry_only)
            job['tripo'] = dict(job.get('tripo') or {}, high_model_id='U' * 36)
            return 'https://x.tripo3d.com/a/geo.glb?sig=1'
        with mock.patch.object(server, 'run_tripo', run_tripo), mock.patch.object(server, 'fetch_model', lambda u, d, s: os.path.join(d, s + '.glb')), \
                mock.patch.object(server.subprocess, 'run', lambda *a, **kw: mock.Mock(stdout='', returncode=1)):
            self.assertTrue(server.model_gate(j))
            self.assertEqual(calls, [True])
            self.assertEqual(j['status'], 'waiting')
            ask = [m for m in j['chat'] if m['role'] == 'confirm']
            self.assertEqual((len(ask), ask[0]['action']['type'], ask[0]['state']), (1, 'texture', 'pending'))
            self.assertTrue(server.model_gate(j))                    # run again before an answer: asked again, never textured
            self.assertEqual(calls, [True, True])
            self.assertEqual([m['state'] for m in j['chat'] if m['role'] == 'confirm'], ['declined', 'pending'])
            j['model_ok'] = True                                     # what the approval sets
            self.assertFalse(server.model_gate(j))
            j['model_ok'] = False
            j['tripo']['hd_model_id'] = 'H' * 36                     # textured already
            self.assertFalse(server.model_gate(j))
        self.assertFalse(any('sig=' in json.dumps(m) for m in j['chat']))

    def test_the_agent_never_textures_from_the_geometry_step(self):
        ta = server.tripo_agent
        seen = []
        with mock.patch.object(ta, '_agent', lambda text, allowed, *a, **kw: seen.append((text, allowed)) or {'ok': True}):
            img = os.path.join(self.job['out_dir'], 'input', 'urn1.png')
            ta.run(img, 'k', 1000000, self.tmp, None, geometry_only=True)
            ta.run(img, 'k', 1000000, self.tmp, None, geometry_only=True, existing={'high_model_id': 'U' * 36})
            ta.run(img, 'k', 1000000, self.tmp, None, existing={'high_model_id': 'U' * 36})
        self.assertIn('texture=false', seen[0][0])
        self.assertNotIn('tripo_texture_model(', seen[0][0])
        self.assertEqual(seen[1][1], ta.ASSETS_ONLY)                 # the model exists: only its link is read
        self.assertNotIn('tripo_texture_model', seen[1][0])
        self.assertIn('tripo_texture_model(source_model_id="%s"' % ('U' * 36), seen[2][0])      # after the approval

    def test_candidate_prompts_allow_only_their_own_paid_tool(self):
        ta = server.tripo_agent
        seen = []
        with mock.patch.object(ta, '_agent', lambda text, allowed, *a, **kw: seen.append((text, allowed)) or {'ok': True}):
            img = os.path.join(self.job['out_dir'], 'input', 'urn1.png')
            ta.candidates('p1', [(1, 1000)], 'k', 1, self.tmp, None, image=img)
            ta.candidates('p2', [(1, 1000)], 'k', 1, self.tmp, None, image=img)
            ta.candidates('remesh', [(1, 1000), (2, 2000)], 'k', 1, self.tmp, None, source_model='U' * 36)
            ta.candidates('smart', [(1, 1000)], 'k', 1, self.tmp, None, source_model='H' * 36)
            with self.assertRaises(RuntimeError):
                ta.candidates('remesh', [(1, 1000)], 'k', 1, self.tmp, None)
        paid = ('mcp__tripo__tripo_image_to_model', 'mcp__tripo__tripo_remesh_model', 'mcp__tripo__tripo_smart_low_poly_model',
                'mcp__tripo__tripo_texture_model', 'mcp__tripo__tripo_multiview_to_model')
        want = ['mcp__tripo__tripo_image_to_model'] * 2 + ['mcp__tripo__tripo_remesh_model', 'mcp__tripo__tripo_smart_low_poly_model']
        for (text, allowed), tool in zip(seen, want):
            self.assertEqual([t for t in allowed if t in paid], [tool])
        self.assertIn('Nexus-v1.0-20260214', seen[0][0])
        self.assertIn('quad=true', seen[1][0])
        self.assertEqual(seen[2][0].count('tripo_remesh_model(source_model_id='), 2)
        self.assertIn('k-cand-remesh-b1-c2-2000', seen[2][0])
        self.assertIn('parts_known', seen[3][0])


class RigTests(unittest.TestCase):
    """Rigging: what the app asks Claude for and what it records afterwards (no Claude and no Blender run)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='menaprop_rig_')
        out = os.path.join(self.tmp, 'run')
        os.makedirs(os.path.join(out, 'substance'))
        os.makedirs(os.path.join(out, 'rig'))
        for f in ('chest_low.fbx', 'substance/chest_AlbedoTransparency.png', 'substance/chest_MetallicSmoothness.png', 'substance/chest_Normal.png'):
            open(os.path.join(out, f), 'w').close()
        self.job = {'id': 'f' * 10, 'name': 'chest', 'mode': 'tripo', 'status': 'done', 'out_dir': out, 'settings': {}, 'chat': []}
        self.patches = [mock.patch.object(server, 'update', lambda j, **kw: j.update(kw)),
                        mock.patch.object(server, 'chat_add', lambda j, role, text, **kw: j['chat'].append(dict(kw, role=role, text=text))),
                        mock.patch.object(server.tripo_agent, 'find_claude', lambda: 'claude')]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        server.CHAT_BUSY.discard(self.job['id'])

    def test_the_tools_ship_with_the_program(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for f in ('rigging/SKILL.md', 'rigging/rig_inspect.py', 'rigging/rig_build.py', 'rigging/rig_common.py', '.claude/skills/rig-prop/SKILL.md'):
            self.assertTrue(os.path.isfile(os.path.join(root, f)), f)
        self.assertTrue(os.path.isfile(server.rig_help()))
        self.assertIn("'rigging'", open(os.path.join(root, 'setup', 'build_setup.ps1'), encoding='utf-8').read())

    def test_rig_request_goes_to_the_objects_claude_with_the_instructions(self):
        got = []

        class T:
            def __init__(self, target, args, daemon=None):
                got.append((target, args))

            def start(self):
                pass
        with mock.patch.object(server.threading, 'Thread', T):
            server.rig_start(self.job, {'text': 'the lid opens'})
        fn, (j, shown, full, model) = got[0]
        self.assertIs(fn, server.chat_turn)
        self.assertEqual(shown, 'Rig this object: the lid opens')
        self.assertIn('rigging/SKILL.md', full)
        self.assertEqual(model, 'fable')
        self.assertEqual(self.job['chat'][-1]['text'], shown)             # the chat shows the short text only
        with self.assertRaises(ValueError):                                # one turn at a time
            server.rig_start(self.job, {'text': 'again'})

    def test_rig_is_refused_before_the_object_is_finished(self):
        self.job['status'] = 'pipeline'
        with self.assertRaises(ValueError):
            server.rig_start(self.job, {})
        self.job['status'] = 'done'
        os.remove(os.path.join(self.job['out_dir'], 'chest_low.fbx'))
        with self.assertRaises(ValueError):
            server.rig_start(self.job, {})
        self.assertNotIn(self.job['id'], server.CHAT_BUSY)

    def test_a_new_report_is_recorded_and_an_old_one_is_not(self):
        rig = os.path.join(self.job['out_dir'], 'rig')
        with open(os.path.join(rig, 'rig_report.json'), 'w', encoding='utf-8') as f:
            json.dump({'fbx': 'chest_rigged.fbx', 'bones': [{'name': 'root'}, {'name': 'lid'}], 'clips': [{'name': 'Open'}],
                       'warnings': [], 'pictures': {'pose_open_a': 'pose_open_a.jpg', 'gone': 'missing.jpg', 'x': '../../evil.jpg'}}, f)
        server.rig_register(self.job, time_now() - 5)
        self.assertNotIn('rig', self.job)                                  # the FBX it names does not exist
        open(os.path.join(rig, 'chest_rigged.fbx'), 'w').close()
        open(os.path.join(rig, 'pose_open_a.jpg'), 'w').close()
        server.rig_register(self.job, time_now() + 60)
        self.assertNotIn('rig', self.job)                                  # written before this turn
        server.rig_register(self.job, time_now() - 5)
        r = self.job['rig']
        self.assertEqual((r['fbx'], r['bones'], r['clips'], r['pictures']), ('rig/chest_rigged.fbx', ['root', 'lid'], ['Open'], ['pose_open_a.jpg']))
        self.assertIsNone(r['glb'])                                         # an older report: no GLB, the view stays as it is
        self.assertEqual(self.job['chat'][-1]['role'], 'rig')

    def test_prism_gets_the_rigged_fbx_as_it_is(self):
        rig_fbx = os.path.join(self.job['out_dir'], 'rig', 'chest_rigged.fbx')
        open(rig_fbx, 'w').close()
        self.job['rig'] = {'fbx': 'rig/chest_rigged.fbx', 'bones': ['root', 'lid'], 'clips': ['Open']}
        sent, made = [], []

        class P:
            stdout = iter(['RESULT ' + json.dumps({'version': 'v0003', 'project': 'P', 'asset_path': 'Props/chest', 'product': 'chest_model'})])
            returncode = 0

            def wait(self):
                return 0
        req = {'project': 'x/pipeline.json', 'asset_path': 'Props/chest', 'product': 'chest_model', 'rigged': True, 'lods': True}
        with mock.patch.object(server, 'unity_fbx', lambda *a, **k: made.append(1)), \
                mock.patch.object(server, 'prism_cmd', lambda *a: list(a)), \
                mock.patch.object(server.subprocess, 'Popen', lambda cmd, **k: (sent.append(cmd), P())[1]), \
                mock.patch.object(server, 'log', lambda *a: None), mock.patch.object(server, 'settings_set', lambda **k: None), \
                mock.patch.object(server, 'prism_library', lambda **k: None):
            server.run_prism(self.job, req)
        self.assertEqual(made, [])                                          # no plain Unity FBX was made
        self.assertEqual(sent[0][sent[0].index('--model') + 1], rig_fbx)
        self.job['rig'] = None
        with self.assertRaises(RuntimeError):
            server.run_prism(self.job, req)

    def test_the_rig_glb_is_kept_for_the_view(self):
        rig = os.path.join(self.job['out_dir'], 'rig')
        for f in ('chest_rigged.fbx', 'chest_rigged.glb'):
            open(os.path.join(rig, f), 'w').close()
        with open(os.path.join(rig, 'rig_report.json'), 'w', encoding='utf-8') as f:
            json.dump({'fbx': 'chest_rigged.fbx', 'glb': '../../chest_rigged.glb', 'bones': [], 'clips': []}, f)
        server.rig_register(self.job, time_now() - 5)
        self.assertEqual(self.job['rig']['glb'], 'rig/chest_rigged.glb')   # the folder name in the report is dropped


def time_now():
    import time
    return time.time()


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


class MagickInstallTests(unittest.TestCase):
    """"Install" for ImageMagick: the right file from its GitHub release, checked by SHA-256, run once; no network here,
    nothing is really downloaded or installed."""
    SHA = 'ab' * 32
    ASSETS = [{'name': 'ImageMagick-7.1.2-36-Q16-x64-dll.exe', 'digest': 'sha256:' + 'cd' * 32,
               'browser_download_url': machine.MAGICK_DL + '7.1.2-36/ImageMagick-7.1.2-36-Q16-x64-dll.exe', 'size': 5},
              {'name': 'ImageMagick-7.1.2-36-portable-Q16-HDRI-x64.7z', 'digest': 'sha256:' + 'ef' * 32,
               'browser_download_url': machine.MAGICK_DL + '7.1.2-36/x.7z', 'size': 5},
              {'name': 'ImageMagick-7.1.2-36-Q16-HDRI-x64-dll.exe', 'digest': 'sha256:' + SHA,
               'browser_download_url': machine.MAGICK_DL + '7.1.2-36/ImageMagick-7.1.2-36-Q16-HDRI-x64-dll.exe', 'size': 4}]

    def setUp(self):
        machine.INSTALLS.clear()
        self.dl = tempfile.mkdtemp(prefix='menaprop_im_')

    def http(self, body):
        import io
        return mock.patch.object(machine, '_http', lambda url, timeout=60: io.BytesIO(body))

    def release(self, assets):
        with self.http(json.dumps({'tag_name': '7.1.2-36', 'assets': assets}).encode()):
            return machine.magick_release()

    def test_the_hdri_dll_installer_is_picked(self):
        r = self.release(self.ASSETS)
        self.assertEqual((r['name'], r['sha256'], r['version']), ('ImageMagick-7.1.2-36-Q16-HDRI-x64-dll.exe', self.SHA, '7.1.2-36'))

    def test_no_checksum_or_another_host_is_refused(self):
        a = dict(self.ASSETS[2], digest='')
        with self.assertRaises(ValueError):
            self.release([a])
        a = dict(self.ASSETS[2], browser_download_url='https://example.com/ImageMagick-7.1.2-36-Q16-HDRI-x64-dll.exe')
        with self.assertRaises(ValueError):
            self.release([a])
        with self.assertRaises(ValueError):
            self.release(self.ASSETS[:2])

    def test_a_download_that_differs_is_not_kept(self):
        import hashlib
        dst = os.path.join(self.dl, 'im.exe')
        good = {'url': 'u', 'size': 4, 'version': 'v', 'sha256': hashlib.sha256(b'MZok').hexdigest()}
        with self.http(b'MZok'):
            machine._download(good, dst, lambda t: None)
        self.assertTrue(os.path.isfile(dst))
        with self.http(b'evil'), self.assertRaises(ValueError):
            machine._download(good, os.path.join(self.dl, 'bad.exe'), lambda t: None)
        self.assertEqual(sorted(os.listdir(self.dl)), ['im.exe'])

    def run_install(self, code, found='C:/Program Files/ImageMagick-7.1.2-Q16-HDRI/magick.exe', signed=True):
        class Now:                                     # the background thread runs right away
            def __init__(self, target, daemon=None):
                self.target = target

            def start(self):
                self.target()
        ran = []

        def fake_download(rel, dst, progress):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, 'wb').close()
        with mock.patch.object(machine, 'BASE', self.dl), mock.patch.object(machine.threading, 'Thread', Now), \
                mock.patch.object(machine, 'magick_release', lambda: {'name': 'im.exe', 'version': '7.1.2-36'}), \
                mock.patch.object(machine, '_download', fake_download), \
                mock.patch.object(machine, '_signed_by_imagemagick', lambda exe: signed), \
                mock.patch.object(machine, '_run_elevated', lambda exe, args: ran.append((exe, args)) or code), \
                mock.patch.object(machine, 'magick_on_path', lambda: found):
            machine.install_magick()
        self.assertEqual(len(ran), 1 if signed else 0)
        if not signed:
            return machine.INSTALLS['magick']
        self.assertIn('/VERYSILENT', ran[0][1])
        self.assertFalse(os.path.isfile(os.path.join(self.dl, 'downloads', 'im.exe')))   # the installer is removed after
        return machine.INSTALLS['magick']

    def test_install_outcomes(self):
        self.assertEqual(self.run_install(0)['state'], 'done')
        r = self.run_install(None)                                            # "No" on Windows' question
        self.assertEqual(r['state'], 'failed')
        self.assertIn('answer Yes', r['detail'])
        self.assertEqual(self.run_install(1)['state'], 'failed')
        self.assertEqual(self.run_install(0, found='')['state'], 'failed')
        r = self.run_install(0, signed=False)                                 # not ImageMagick's signature: not run
        self.assertEqual(r['state'], 'failed')
        self.assertIn('not signed', r['detail'])
        self.assertFalse(os.path.isfile(os.path.join(self.dl, 'downloads', 'im.exe')))

    def test_checklist_row(self):
        with mock.patch.object(machine, 'refresh_slow', lambda *a, **k: None), \
                mock.patch.object(machine, 'write_config', lambda root: machine.read_config()), \
                mock.patch.object(machine, 'magick_on_path', lambda: ''):
            row = lambda: {r['id']: r for r in server.setup_state()['required']}['magick']    # noqa: E731
            self.assertEqual([a['id'] for a in row()['actions']], ['install:magick', 'link:magick'])
            self.assertFalse(row()['error'])
            machine.INSTALLS['magick'] = {'state': 'running', 'detail': 'Downloading ImageMagick 7.1.2-36… 40%'}
            self.assertEqual((row()['state'], row()['detail'], row()['actions']), ('installing', 'Downloading ImageMagick 7.1.2-36… 40%', []))
            machine.INSTALLS['magick'] = {'state': 'failed', 'detail': 'The download stopped.'}
            self.assertEqual((row()['state'], row()['detail'], row()['error']), ('missing', 'The download stopped.', True))
        with mock.patch.object(machine, 'magick_on_path', lambda: 'C:/x/magick.exe'), \
                mock.patch.object(machine, 'refresh_slow', lambda *a, **k: None), \
                mock.patch.object(machine, 'write_config', lambda root: machine.read_config()):
            self.assertEqual({r['id']: r for r in server.setup_state()['required']}['magick']['state'], 'ready')

    def test_found_in_its_install_folder(self):
        d = os.path.join(self.dl, 'ImageMagick-7.1.2-Q16-HDRI')
        os.makedirs(d)
        open(os.path.join(d, 'magick.exe'), 'w').close()
        with mock.patch.object(machine.shutil, 'which', lambda n: None), mock.patch.object(machine, 'PF', self.dl), \
                mock.patch.object(machine, '_installed', lambda m: []), mock.patch.dict(os.environ, {'PATH': 'C:/nothing'}):
            self.assertEqual(os.path.normcase(machine.magick_on_path()), os.path.normcase(os.path.join(d, 'magick.exe')))
            self.assertTrue(os.environ['PATH'].startswith(d + os.pathsep))

    def test_blender_release_is_the_newest_patch_with_its_checksum(self):
        import io
        page = b'<a href="blender-5.2.3-windows-x64.zip">x</a><a href="blender-5.2.10-windows-x64.zip">x</a>' \
               b'<a href="blender-5.20.1-windows-x64.zip">other series</a><a href="blender-5.2.11-linux-x64.tar.xz">x</a>'
        sums = ('%s  blender-5.2.10-windows-x64.msi\n%s  blender-5.2.10-windows-x64.zip\n' % ('11' * 32, '22' * 32)).encode()
        seen = []

        def http(url, timeout=60):
            seen.append(url)
            r = io.BytesIO(page if url.endswith('/') else sums if url.endswith('.sha256') else b'')
            r.headers = {'Content-Length': '400'}
            return r
        with mock.patch.object(machine, '_http', http):
            r = machine.blender_release('5.2')
        self.assertEqual((r['version'], r['name'], r['sha256'], r['size']), ('5.2.10', 'blender-5.2.10-windows-x64.zip', '22' * 32, 400))
        self.assertTrue(r['url'].startswith('https://download.blender.org/release/Blender5.2/'))
        self.assertIn('https://download.blender.org/release/Blender5.2/blender-5.2.10.sha256', seen)

    def test_blender_is_unpacked_into_the_tools_folder(self):
        zp = os.path.join(self.dl, 'src.zip')
        with zipfile.ZipFile(zp, 'w') as z:
            z.writestr('blender-5.2.9-windows-x64/blender.exe', b'MZ')
            z.writestr('blender-5.2.9-windows-x64/5.2/readme.txt', b'x')

        class Now:
            def __init__(self, target, daemon=None):
                self.target = target

            def start(self):
                self.target()
        tools = os.path.join(self.dl, 'tools')
        written = []

        def write_config(root):
            written.append(machine.find_blender())
            cfg = dict(machine.read_config(), blender=written[-1])
            with open(machine.CFG, 'w', encoding='utf-8') as f:
                json.dump(cfg, f)
        import shutil as sh
        with mock.patch.object(machine, 'BASE', self.dl), mock.patch.object(machine, 'TOOLS', tools), \
                mock.patch.object(machine.threading, 'Thread', Now), mock.patch.object(machine, 'PF', self.dl), \
                mock.patch.object(machine, 'STEAM', []), mock.patch.object(machine, 'manual', lambda k: ''), \
                mock.patch.dict(os.environ, {'PROP_BLENDER': ''}), mock.patch.object(machine.shutil, 'which', lambda n: None), \
                mock.patch.object(machine, 'blender_release', lambda: {'name': 'blender-5.2.9-windows-x64.zip', 'version': '5.2.9'}), \
                mock.patch.object(machine, '_download', lambda rel, dst, say, what='': (os.makedirs(os.path.dirname(dst), exist_ok=True), sh.copyfile(zp, dst))), \
                mock.patch.object(machine, 'write_config', write_config):
            machine.install_blender('root')
        exe = os.path.join(tools, 'blender-5.2.9-windows-x64', 'blender.exe')
        self.assertEqual(machine.INSTALLS['blender'], {'state': 'done', 'detail': 'Installed'})
        self.assertEqual(os.path.normcase(written[0]), os.path.normcase(exe))
        self.assertFalse(os.path.exists(os.path.join(tools, '_unpack')))
        self.assertFalse(os.path.isfile(os.path.join(self.dl, 'downloads', 'blender-5.2.9-windows-x64.zip')))  # zip removed

    def test_blender_row_offers_install(self):
        with mock.patch.object(machine, 'refresh_slow', lambda *a, **k: None), \
                mock.patch.object(machine, 'write_config', lambda root: machine.read_config()), \
                mock.patch.object(machine, 'read_config', lambda: {'runs': 'x', 'sbsrender': '', 'zbrush': '', 'blender': ''}):
            row = lambda: {r['id']: r for r in server.setup_state()['required']}['blender']    # noqa: E731
            self.assertEqual([a['id'] for a in row()['actions']], ['install:blender', 'locate:blender', 'link:blender'])
            machine.INSTALLS['blender'] = {'state': 'running', 'detail': 'Downloading Blender 5.2.5… 10%'}
            self.assertEqual(row()['state'], 'installing')

    def prism_state(self, installed, latest):
        machine.PRISM_STATE.update(t=0, data=None, busy=False)

        class Now:
            def __init__(self, target, daemon=None):
                self.target = target

            def start(self):
                self.target()
        with mock.patch.object(machine, 'threading', types.SimpleNamespace(Thread=Now)), \
                mock.patch.object(machine, 'prism_installed_version', lambda root=None: installed), \
                mock.patch.object(machine, 'prism_latest_version', lambda: (latest, 'installer')):
            return machine.prism_update_state(force=True)

    def test_prism_update_notice(self):
        self.assertEqual(self.prism_state('2.1.4.3', '2.1.4.3')['available'], False)
        st = self.prism_state('2.1.4.3', '2.1.5')
        self.assertEqual((st['available'], st['untested'], st['latest']), (True, True, '2.1.5'))
        self.assertEqual(self.prism_state('2.1.4.10', '2.1.4.9')['available'], False)            # numbers, not text
        root, pj = SetupTests.prism_project(self)
        with mock.patch.object(machine, 'find_prism', lambda: 'C:/Program Files/Prism Pipeline/v2.1.4'), \
                mock.patch.object(machine, 'prism_update_state', lambda force=False: st), \
                mock.patch.object(server, 'settings_get', lambda: {'prism_project': pj}),                 mock.patch.object(machine, 'refresh_slow', lambda *a, **k: None),                 mock.patch.object(machine, 'write_config', lambda root: machine.read_config()):
            row = {r['id']: r for r in server.setup_state()['optional']}['prism']
        self.assertEqual(row['actions'][0]['id'], 'install:prism')
        self.assertIn('Prism v2.1.5 is out (this computer has v2.1.4.3); not tried with MenaProp yet', row['detail'])
        machine.PRISM_STATE.update(t=0, data=None, busy=False)

    def test_prism_update_runs_the_signed_installer(self):
        class Now:
            def __init__(self, target, daemon=None):
                self.target = target

            def start(self):
                self.target()
        ran, after = [], {'v': '2.1.4.3'}

        def fake_download(rel, dst, say, what=''):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, 'wb').close()

        def run(exe, args, timeout_ms=0, verb='runas', show=False):
            ran.append((os.path.basename(exe), verb, show))
            after['v'] = '2.1.5'
            return 0
        for signed, expect in ((False, 'failed'), (True, 'done')):
            machine.INSTALLS.clear(); ran.clear()
            with mock.patch.object(machine, 'BASE', self.dl), mock.patch.object(machine, 'threading', types.SimpleNamespace(Thread=Now)), \
                    mock.patch.object(machine, 'prism_latest_version', lambda: ('2.1.5', 'installer')), \
                    mock.patch.object(machine, '_http', side_effect=OSError('no size')), \
                    mock.patch.object(machine, '_download', fake_download), \
                    mock.patch.object(machine, '_signed_by', lambda exe, org: signed and org == 'Prism Software GmbH'), \
                    mock.patch.object(machine, '_run_elevated', run), \
                    mock.patch.object(machine, 'prism_installed_version', lambda root=None: after['v']), \
                    mock.patch.object(machine, 'prism_update_state', lambda force=False: None):
                machine.install_prism()
            self.assertEqual(machine.INSTALLS['prism']['state'], expect)
            self.assertEqual(ran, [('Prism_v2.1.5.exe', 'open', True)] if signed else [])          # shown, not hidden
            self.assertFalse(os.path.isfile(os.path.join(self.dl, 'downloads', 'Prism_v2.1.5.exe')))
        machine.INSTALLS.clear()

    def test_the_setup_screen_starts_it(self):
        with mock.patch.object(machine, 'install_magick') as go, \
                mock.patch.object(machine, 'refresh_slow', lambda *a, **k: None), \
                mock.patch.object(machine, 'write_config', lambda root: machine.read_config()):
            server.setup_act({'id': 'install:magick'}, 0)
        go.assert_called_once_with()


class AutoUpdateTests(unittest.TestCase):
    """Automatic update: prepare + sha256, update_install, setup_main.auto_update, auto timer, update_result.json."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='menaprop_upd_')
        self.jobs, server.JOBS = server.JOBS, []
        server.CHAT_BUSY.clear()
        server.UNITY_BUSY.clear()
        server.EXPORT_BUSY.clear()
        server.MASTER['busy'] = False
        server._auto_cancel()
        self.old_update = dict(server.UPDATE)
        server.UPDATE.update(t=0, data={'available': False}, busy=False,
                             auto=None, postponed=False, result=None, timer=None, started=time.time())
        if os.path.isfile(server.SETTINGS):
            os.remove(server.SETTINGS)
        self.res_file = os.path.join(server.APP_DIR, 'update_result.json')
        if os.path.isfile(self.res_file):
            os.remove(self.res_file)
        self.dl_dir = os.path.join(os.path.dirname(server.APP_DIR), 'downloads')

    def tearDown(self):
        server._auto_cancel()
        server.UPDATE.clear()
        server.UPDATE.update(self.old_update)
        server.JOBS = self.jobs
        server.CHAT_BUSY.clear()
        if os.path.isfile(self.res_file):
            os.remove(self.res_file)
        if os.path.isfile(server.SETTINGS):
            os.remove(server.SETTINGS)

    def make_release(self, ver='9.9.9', content=b'MZfake-setup', sha=None, name='MenaProp-Setup-9.9.9.exe'):
        import hashlib
        src = os.path.join(self.tmp, 'rel_' + ver)
        os.makedirs(src, exist_ok=True)
        with open(os.path.join(src, name), 'wb') as f:
            f.write(content)
        if sha is None:
            sha = hashlib.sha256(content).hexdigest()
        with open(os.path.join(src, 'latest.json'), 'w', encoding='utf-8') as f:
            json.dump({'version': ver, 'file': name, 'sha256': sha, 'notes': 'fix', 'page': ''}, f)
        server.settings_set(update_source=src)
        return src, name

    def test_update_prepare_copies_and_verifies_sha256(self):
        import hashlib
        body = b'MZfake-setup-bytes'
        self.make_release(content=body, sha=hashlib.sha256(body).hexdigest().upper())    # case-insensitive match
        with mock.patch.object(server, 'VERSION', '1.0.0'):
            server.update_read()
        with mock.patch.object(server, 'FROZEN', True):
            dst = server.update_prepare()
        self.assertEqual(os.path.normcase(os.path.dirname(dst)), os.path.normcase(self.dl_dir))
        self.assertTrue(os.path.isfile(dst))
        self.assertFalse(os.path.exists(dst + '.part'))
        with open(dst, 'rb') as f:
            self.assertEqual(f.read(), body)

    def test_update_prepare_wrong_sha256_deletes_copy_and_raises(self):
        _, name = self.make_release(content=b'MZtampered', sha='0' * 64)
        with mock.patch.object(server, 'VERSION', '1.0.0'):
            server.update_read()
        with mock.patch.object(server, 'FROZEN', True):
            with self.assertRaises(ValueError) as ctx:
                server.update_prepare()
        self.assertIn('not the one latest.json describes', str(ctx.exception))
        self.assertFalse(os.path.exists(os.path.join(self.dl_dir, name)))

    def test_update_prepare_refusals(self):
        self.make_release()
        with mock.patch.object(server, 'VERSION', '1.0.0'):
            server.update_read()
        with mock.patch.object(server, 'FROZEN', False):
            with self.assertRaises(ValueError) as ctx:
                server.update_prepare()
            self.assertIn('installed app', str(ctx.exception))
        with mock.patch.object(server, 'FROZEN', True):
            for st in ('queued', 'tripo', 'pipeline'):
                server.JOBS = [{'id': 'j1', 'status': st}]
                with self.assertRaises(ValueError, msg=st):
                    server.update_prepare()
            server.JOBS = []
            server.CHAT_BUSY.add('j1')
            with self.assertRaises(ValueError):
                server.update_prepare()
            server.CHAT_BUSY.clear()
            server.UPDATE['data'] = {'available': True, 'latest': '9.9.9', 'source': 'https://example.invalid/latest.json', 'file': 'x.exe'}
            with self.assertRaises(ValueError) as ctx:
                server.update_prepare()
            self.assertIn('page', str(ctx.exception).lower())

    def test_update_install_runs_setup_detached_and_quits(self):
        import threading
        self.make_release()
        with mock.patch.object(server, 'VERSION', '1.0.0'):
            server.update_read()
        quit_hit = threading.Event()
        with mock.patch.object(server, 'FROZEN', True), \
                mock.patch.object(server, 'UPDATE_QUIT_DELAY', 0.01), \
                mock.patch.object(server, '_quit', quit_hit.set), \
                mock.patch.object(server.subprocess, 'Popen') as po:
            res = server.update_install()
        self.assertEqual(res, {'ok': True, 'version': '9.9.9'})
        po.assert_called_once()
        cmd = po.call_args.args[0]
        self.assertEqual(cmd[1:], ['--auto-update', str(os.getpid())])
        self.assertTrue(os.path.isfile(cmd[0]))
        self.assertTrue(po.call_args.kwargs.get('close_fds'))
        want_flags = getattr(server.subprocess, 'DETACHED_PROCESS', 0) | getattr(server.subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
        self.assertEqual(po.call_args.kwargs.get('creationflags'), want_flags)
        self.assertTrue(quit_hit.wait(2), '_quit was not called by the exit timer')

    def test_setup_main_auto_update_ok_and_failure(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        setup_dir = os.path.join(root, 'setup')
        if setup_dir not in sys.path:
            sys.path.insert(0, setup_dir)
        import setup_main
        waited, started = [], []
        fake_exe = os.path.join(self.tmp, 'MenaProp.exe')
        with mock.patch.object(installed, 'in_use', lambda tgt=None: False):
            ok = setup_main.auto_update(
                4242, 'payload.zip',
                install=lambda p: {'exe': fake_exe, 'target': self.tmp},
                start=started.append,
                wait=waited.append,
            )
        self.assertTrue(ok)
        self.assertEqual(waited, [4242])
        self.assertEqual(started, [fake_exe])
        with open(self.res_file, encoding='utf-8') as f:
            rec = json.load(f)
        self.assertTrue(rec['ok'])
        self.assertEqual(rec['version'], setup_main.version())
        self.assertEqual(rec['error'], '')
        self.assertIsInstance(rec['t'], int)

        # server loads and deletes update_result.json on start, exposing it in update_check()
        server.update_result_load()
        self.assertFalse(os.path.exists(self.res_file))
        st = server.update_check()
        self.assertIn('auto', st)
        self.assertEqual(st['result']['ok'], True)
        self.assertEqual(st['result']['version'], setup_main.version())

        # failing install writes ok=False with the error and STILL starts the existing exe
        started.clear()
        def boom(p):
            raise RuntimeError('disk full')
        with mock.patch.object(installed, 'in_use', lambda tgt=None: False):
            ok2 = setup_main.auto_update(99, 'payload.zip', install=boom, start=started.append, wait=waited.append)
        self.assertFalse(ok2)
        self.assertEqual(started, [os.path.join(installed.target(), installed.NAME + '.exe')])
        with open(self.res_file, encoding='utf-8') as f:
            rec2 = json.load(f)
        self.assertFalse(rec2['ok'])
        self.assertIn('disk full', rec2['error'])

    def test_update_is_read_at_start_without_the_page(self):
        """0.33.5 broke app.js, so no /api/state ran and no update was looked for: the server reads it by itself."""
        import threading
        self.make_release()
        fired = threading.Event()
        server.UPDATE.update(auto=None, postponed=False, result=None, started=time.time(), t=0, busy=False, data=None)
        with mock.patch.object(server, 'VERSION', '1.0.0'), \
                mock.patch.object(server, 'FROZEN', True), \
                mock.patch.object(server, 'UPDATE_AUTO_DELAY', 0.05), \
                mock.patch.object(server.time, 'sleep', lambda s: None), \
                mock.patch.object(server, 'update_install', lambda: fired.set()):
            server.update_watch()                                   # no page, no /api/state
            self.assertTrue(server.UPDATE['data']['available'])
            self.assertTrue(fired.wait(2), 'the update was not installed without the page')

    def test_auto_update_timer_postponed_and_idle(self):
        import threading
        self.make_release()
        # postponed -> no install
        called = []
        with mock.patch.object(server, 'VERSION', '1.0.0'), \
                mock.patch.object(server, 'FROZEN', True), \
                mock.patch.object(server, 'UPDATE_AUTO_DELAY', 0.05), \
                mock.patch.object(server, 'update_install', lambda: called.append(1)):
            server.update_read()
            self.assertIsNotNone(server.UPDATE['auto'])
            self.assertEqual(server.UPDATE['auto']['version'], '9.9.9')
            server.update_postpone()
            self.assertIsNone(server.UPDATE['auto'])
            time.sleep(0.12)
        self.assertEqual(called, [])

        # idle and auto_update on -> update_install is called when timer elapses
        server.UPDATE.update(auto=None, postponed=False, result=None, started=time.time())
        fired = threading.Event()
        with mock.patch.object(server, 'VERSION', '1.0.0'), \
                mock.patch.object(server, 'FROZEN', True), \
                mock.patch.object(server, 'UPDATE_AUTO_DELAY', 0.05), \
                mock.patch.object(server, 'update_install', lambda: (called.append(1), fired.set())):
            server.update_read()
            self.assertIsNotNone(server.update_check()['auto'])
            self.assertTrue(fired.wait(2), 'auto-update timer did not call update_install')
        self.assertEqual(len(called), 1)

        # auto_update off -> no timer armed
        server.settings_set(auto_update=False)
        server.UPDATE.update(auto=None, postponed=False, result=None, started=time.time())
        with mock.patch.object(server, 'VERSION', '1.0.0'), \
                mock.patch.object(server, 'FROZEN', True), \
                mock.patch.object(server, 'UPDATE_AUTO_DELAY', 0.05):
            server.update_read()
            self.assertIsNone(server.UPDATE['auto'])


if __name__ == '__main__':
    unittest.main()
