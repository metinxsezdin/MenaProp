"""ZBrush in MenaProp (2026-12-06): quad low-poly candidates (ZRemesher) and "Open in ZBrush" (edit by hand).
ZBrush itself never runs here: its job runner and the processes are mocked. Same temp-folder safety as test_app."""
import json
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_app  # noqa: E402  (redirects every app path into a temp folder before the app is imported)
from test_app import AppTest, PipeProc, RUNS, _TMP, make_job  # noqa: E402
import server  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Base(AppTest):
    def setUp(self):
        super().setUp()
        self.exe = os.path.join(_TMP, 'fake_tool.exe')
        open(self.exe, 'wb').close()
        self.cfg = {'runs': RUNS, 'blender': self.exe, 'painter': self.exe, 'zbrush': self.exe}
        for p in (mock.patch.object(server, 'config', side_effect=lambda: self.cfg),
                  mock.patch.object(server.run_prop, 'zbrush_open', return_value=False)):
            p.start()
            self.addCleanup(p.stop)

    def hd_job(self, **kw):
        j = make_job(**kw)
        src = os.path.join(j['out_dir'], 'source')
        os.makedirs(src, exist_ok=True)
        open(os.path.join(src, 'obj_high_src.glb'), 'wb').close()
        open(os.path.join(j['out_dir'], 'obj_low.fbx'), 'wb').close()
        return j


class ZBrushCandidates(Base):
    def test_refused_without_zbrush_when_open_or_with_bad_counts(self):
        j = self.hd_job()
        self.cfg['zbrush'] = ''
        with self.assertRaises(ValueError) as e:
            server.candidates_start(j, {'source': 'zbrush', 'faces': [1000]})
        self.assertIn('ZBrush 2024 or newer was not found', str(e.exception))
        self.cfg['zbrush'] = self.exe
        with mock.patch.object(server.run_prop, 'zbrush_open', return_value=True):
            with self.assertRaises(ValueError) as e:
                server.candidates_start(j, {'source': 'zbrush', 'faces': [1000]})
        self.assertIn('close ZBrush', str(e.exception))                 # a ZBrush the user opened is never used
        for bad in ([100], [60000], [1, 2, 3, 4, 5, 6, 7]):
            with self.assertRaises(ValueError, msg=bad):
                server.candidates_start(j, {'source': 'zbrush', 'faces': bad})
        self.assertNotIn(j['id'], server.CAND_BUSY)

    def test_starts_in_a_thread(self):
        j = self.hd_job()
        with mock.patch.object(server, 'run_zbrush_candidates') as run:
            server.candidates_start(j, {'source': 'zbrush', 'faces': [1000, 3000]})
            for _ in range(50):
                if run.call_count:
                    break
                time.sleep(0.02)
        self.assertEqual(run.call_args[0][2], [1000, 3000])
        server.CAND_BUSY.discard(j['id'])

    def run_fake(self, j, faces, made=None, ok=True, error=None):
        seen = {}

        def fake_run(cmd, **kw):                                         # zbrush/hd_to_obj.py in Blender
            seen['convert'] = cmd
            with open(cmd[cmd.index('--') + 2], 'w') as f:
                f.write('v 0 0 0\n')
            return mock.Mock(returncode=0, stdout='OBJ 995438\n', stderr='')

        def fake_job(script, job, timeout):                              # the hidden ZBrush
            cfg = json.load(open(job, encoding='utf-8'))
            seen.update(job=cfg, script=script, timeout=timeout)
            res = {'ok': ok, 'made': []}
            for t in cfg['targets'][:len(cfg['targets']) if made is None else made]:
                with open(t['out'], 'w') as f:
                    f.write('v 0 0 0\n')
                res['made'].append({'faces': t['faces'], 'got': t['faces'] + 24, 'out': t['out'], 'tries': [[1.0, 2280]]})
            if error:
                res['error'] = error
            with open(cfg['done'], 'w', encoding='utf-8') as f:
                json.dump(res, f)
            return 0 if ok else 1
        with mock.patch.object(server.subprocess, 'run', side_effect=fake_run), \
                mock.patch.object(server.run_prop, 'zbrush_job', side_effect=fake_job), \
                mock.patch.object(server, 'cand_picture', side_effect=lambda b, out, n, path: 1000 + n):
            server.CAND_BUSY.add(j['id'])
            server.run_zbrush_candidates(j, os.path.join(j['out_dir'], 'source', 'obj_high_src.glb'), faces, self.exe)
        return seen

    def test_candidates_come_back_as_quad_files(self):
        j = self.hd_job()
        seen = self.run_fake(j, [1000, 3000])
        self.assertEqual([c['file'] for c in j['candidates']], ['candidates/c1.obj', 'candidates/c2.obj'])
        c = j['candidates'][0]
        self.assertEqual((c['source'], c['faces'], c['tris']), ('zbrush', 1024, 1001))
        self.assertEqual(c['origin'], 'ZBrush · 1,024 quads (1,000 asked)')
        self.assertTrue(seen['script'].endswith(os.path.join('zbrush', 'zb_remesh.py')))
        self.assertEqual(seen['job']['dynamesh'], 256)
        self.assertEqual([t['faces'] for t in seen['job']['targets']], [1000, 3000])
        self.assertTrue(all('\\' not in t['out'] for t in seen['job']['targets']))    # ZBrush file names with / only
        self.assertTrue(seen['convert'][seen['convert'].index('--python') + 1].endswith(os.path.join('zbrush', 'hd_to_obj.py')))
        self.assertEqual(j['chat'][-1]['role'], 'candidates')
        self.assertNotIn(j['id'], server.CAND_BUSY)
        self.run_fake(j, [5000])                                            # the HD OBJ is made once, numbers go on
        self.assertEqual(j['candidates'][-1]['n'], 3)
        with mock.patch.object(server, 'schedule', return_value=True):        # picking it makes the file the low
            server.candidate_pick(j, 1)
        self.assertEqual((j['low_pick'], j['settings']['faceLimit']), ('candidates/c1.obj', 1024))

    def test_a_failure_is_said_in_the_chat(self):
        j = self.hd_job()
        self.run_fake(j, [1000, 3000], made=1, ok=False, error='Traceback (...)\nRuntimeError: the saved shape came back')
        self.assertEqual(len(j['candidates']), 1)                            # what was made is kept
        self.assertIn('RuntimeError: the saved shape came back', self.notes(j)[-1])

    def test_dynamesh_follows_the_largest_target(self):
        self.assertEqual((server.zb_dynamesh([1000, 20000]), server.zb_dynamesh([30000])), (256, 512))

    def test_the_installer_carries_the_zbrush_scripts(self):
        text = open(os.path.join(ROOT, 'setup', 'build_setup.ps1'), encoding='utf-8').read()
        self.assertIn("'rigging', 'zbrush')", text)
        for f in ('zb_remesh.py', 'zb_edit.py', 'hd_to_obj.py'):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, 'zbrush', f)), f)
            self.assertIn('zbrush\\' + f, text)


class ZBrushEdit(Base):
    def test_open_refusals(self):
        j = self.hd_job()
        self.cfg['zbrush'] = ''
        with self.assertRaises(ValueError) as e:
            server.edit_action(j, 'zbrush', 'open')
        self.assertIn('ZBrush 2024 or newer not found', str(e.exception))
        self.cfg['zbrush'] = self.exe
        with mock.patch.object(server.run_prop, 'zbrush_open', return_value=True):
            with self.assertRaises(ValueError):
                server.edit_action(j, 'zbrush', 'open')
        with self.assertRaises(ValueError):
            server.edit_action(j, 'zbrush', 'apply')                           # nothing saved from ZBrush yet

    def test_open_makes_the_obj_and_starts_a_visible_zbrush(self):
        j = self.hd_job()
        p = server.edit_paths(j)

        def fake_run(cmd, **kw):
            self.assertEqual(cmd[-1], '--uv')                                    # the low keeps its UVs
            with open(cmd[cmd.index('--') + 2], 'w') as f:
                f.write('v 0 0 0\nvt 0 0\n')
            return mock.Mock(returncode=0, stdout='OBJ 5147\n', stderr='')
        with mock.patch.object(server.subprocess, 'run', side_effect=fake_run) as run, \
                mock.patch.object(server.subprocess, 'Popen') as po:
            server.EDIT_OPENING.add(j['id'])
            server.zbrush_open_edit(j, self.exe)
            server.zbrush_open_edit(j, self.exe)                              # the OBJ is not made again
        self.assertEqual(run.call_count, 1)
        cmd = po.call_args[0][0]
        self.assertEqual(cmd[:2], [self.exe, '-script'])
        self.assertTrue(cmd[2].endswith(os.path.join('zbrush', 'zb_edit.py')))
        job = json.load(open(cmd[3], encoding='utf-8'))
        self.assertEqual(job['out'], os.path.abspath(p['zobj']).replace('\\', '/'))
        self.assertIn('MenaProp Save', self.notes(j)[-1])
        self.assertNotIn(j['id'], server.EDIT_OPENING)

    def test_saved_edit_is_new_and_apply_queues_it(self):
        j = self.hd_job()
        p = server.edit_paths(j)
        os.makedirs(p['dir'], exist_ok=True)
        j['edit'] = {'zobj_made': 0}
        self.assertFalse(server.edit_state(j)['zbrush']['file'])
        with open(p['zobj'], 'w') as f:
            f.write('v 0 0 0\n')
        self.assertEqual(server.edit_state(j)['zbrush'], {'file': True, 'new': True})
        with mock.patch.object(server, 'schedule', return_value=True) as sch:
            self.assertEqual(server.edit_action(j, 'zbrush', 'apply'), 'queued')
        self.assertEqual(sch.call_args[0][1], 'edit_zbrush')

    def run_edit_with(self, text):
        j = self.hd_job(edit={'zobj_made': 0})
        p = server.edit_paths(j)
        os.makedirs(p['dir'], exist_ok=True)
        with open(p['zobj'], 'w') as f:
            f.write(text)
        with mock.patch.object(server, 'run_pipeline') as rp, mock.patch.object(server, 'version_snapshot', create=True):
            server.run_edit(j, 'edit_zbrush')
        return j, p, rp

    def test_with_uvs_it_is_an_edited_low_without_it_is_unwrapped(self):
        j, p, rp = self.run_edit_with('v 0 0 0\nvt 0.5 0.5\nf 1/1 1/1 1/1\n')
        self.assertEqual(rp.call_args[1], {'edit_low': p['zobj']})
        self.assertEqual(j['edit']['mesh']['tool'], 'zbrush')
        self.assertEqual(j['edit']['zobj_used'], os.path.getmtime(p['zobj']))
        self.assertFalse(server.edit_state(j)['zbrush']['new'])                 # used: no second "Use edit"
        j, p, rp = self.run_edit_with('v 0 0 0\nf 1 1 1\n')                      # after a ZRemesher: no UVs
        self.assertEqual(rp.call_args[1], {'outside_low': p['zobj']})

    def test_outside_low_on_the_command_line(self):
        j = self.hd_job()
        with mock.patch.object(server.subprocess, 'Popen', return_value=PipeProc()) as po:
            server.run_pipeline(j, outside_low='E.obj')
        cmd = po.call_args[0][0]
        self.assertEqual(cmd[cmd.index('--low-file') + 1:cmd.index('--low-file') + 3], ['E.obj', '--outside-low'])
        self.assertNotIn('--edited-low', cmd)


class OldConfig(unittest.TestCase):
    def test_a_config_without_zbrush_looks_it_up_once(self):
        cfg = os.path.join(_TMP, 'old_config.json')
        with open(cfg, 'w', encoding='utf-8') as f:
            json.dump({'runs': RUNS, 'blender': ''}, f)
        with mock.patch.object(server, 'CFG', cfg), \
                mock.patch.object(server.machine, 'find_zbrush', return_value='C:\\Program Files\\Maxon ZBrush 2026\\ZBrush.exe') as fz:
            self.assertEqual(server.config()['zbrush'], 'C:/Program Files/Maxon ZBrush 2026/ZBrush.exe')
            server.config()
        self.assertEqual(fz.call_count, 1)                                       # written back: not looked up again
        self.assertEqual(json.load(open(cfg, encoding='utf-8'))['runs'], RUNS)    # the rest is kept


class Runner(unittest.TestCase):
    def test_zbrush_job_refuses_when_zbrush_is_open_or_missing(self):
        import run_prop
        with mock.patch.object(run_prop, 'config', return_value={'zbrush': ''}):
            with self.assertRaises(RuntimeError):
                run_prop.zbrush_job('s.py', 'job.json', 5)
        with mock.patch.object(run_prop, 'config', return_value={'zbrush': __file__}), \
                mock.patch.object(run_prop, 'zbrush_open', return_value=True), \
                mock.patch.object(run_prop.subprocess, 'run') as run:
            with self.assertRaises(RuntimeError) as e:
                run_prop.zbrush_job('s.py', 'job.json', 5)
        self.assertEqual(str(e.exception), run_prop.ZBRUSH_OPEN)
        run.assert_not_called()

    def test_zbrush_job_command(self):
        import run_prop
        with mock.patch.object(run_prop, 'config', return_value={'zbrush': __file__}), \
                mock.patch.object(run_prop, 'zbrush_open', return_value=False), \
                mock.patch.object(run_prop.subprocess, 'run', return_value=mock.Mock(returncode=0)) as run:
            self.assertEqual(run_prop.zbrush_job('s.py', 'job.json', 7), 0)
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[cmd.index('--zbrush') + 1], os.path.abspath('s.py'))
        self.assertEqual(cmd[cmd.index('--timeout-min') + 1], '7')
        self.assertTrue(cmd[1].endswith(os.path.join('substance', 'run_hidden.py')) or cmd[1] == '--run-hidden')


if __name__ == '__main__':
    unittest.main()
