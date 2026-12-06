# Tests of the shared-drive storage (app/shared.py) and of how the server uses it. Same safety as test_app.py, which is
# imported first for its temp-folder redirection; the "drive" is a temp folder, Claude Code's conversation store is
# redirected into the temp folder too, and no Claude process is started.
#   python -m unittest discover -s tests -p "test_*.py" -v
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_app  # noqa: E402,F401
import server  # noqa: E402
import shared  # noqa: E402


def make_job(tmp, name='lamp1', jid='a1b2c3d4e5'):
    out = os.path.join(tmp, 'runs', name + '_tripo')
    os.makedirs(os.path.join(out, 'substance'))
    os.makedirs(os.path.join(out, 'source'))
    for f in ('%s_low.fbx' % name, '%s_preview_persp.png' % name, 'substance/%s_Normal.png' % name, 'source/%s_high_src.glb' % name):
        with open(os.path.join(out, f), 'w') as fh:
            fh.write(f)
    return {'id': jid, 'name': name, 'mode': 'tripo', 'status': 'done', 'step': 'Done', 'created': 1000, 'updated': 2000,
            'out_dir': out, 'settings': {'faceLimit': 5000, 'sizeLog2': 10}, 'log': ['made'],
            'chat': [{'role': 'user', 'text': 'less oxide'}, {'role': 'assistant', 'text': 'Done, oxide is at 0.3.'}],
            'chat_session': '11111111-2222-3333-4444-555555555555',
            'summary': {'steps': {'results': {'preview_persp': os.path.join(out, '%s_preview_persp.png' % name)}}}}


class SharedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='menaprop_share_')
        self.drive = os.path.join(self.tmp, 'drive')
        os.makedirs(self.drive)
        self.projects = os.path.join(self.tmp, 'claude_projects')
        self.p = mock.patch.object(shared, 'claude_projects', lambda: self.projects)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_sharing_is_off_until_turned_on(self):
        self.assertEqual(shared.root({'prism_project': 'P:/x/00_Pipeline/pipeline.json'}), '')
        self.assertEqual(shared.available({}), 'off')
        self.assertTrue(shared.root({'share': True, 'prism_project': os.path.join('P:', 'x', '00_Pipeline', 'pipeline.json')}).endswith(os.path.join('00_Pipeline', 'MenaProp', 'objects')))
        self.assertEqual(shared.available({'share': True, 'share_dir': self.drive}), '')
        self.assertIn('not connected', shared.available({'share': True, 'share_dir': os.path.join(self.tmp, 'gone', 'x')}))

    def test_record_has_no_local_paths_and_comes_back_on_another_folder(self):
        j = make_job(self.tmp)
        sdir = shared.push(j, self.drive)
        text = open(os.path.join(sdir, 'object.json'), encoding='utf-8').read()
        self.assertNotIn(self.tmp.replace('\\', '/'), text.replace('\\\\', '/'))
        self.assertIn('{OUT}', text)
        self.assertTrue(os.path.isfile(os.path.join(sdir, 'files', 'lamp1_low.fbx')))
        self.assertFalse(os.path.exists(os.path.join(sdir, 'files', 'source')))            # the heavy files stay home
        there = os.path.join(self.tmp, 'other_pc', 'lamp1_tripo')
        back = shared.from_record(shared.read(sdir), there)
        self.assertEqual(back['chat'], j['chat'])
        self.assertTrue(back['summary']['steps']['results']['preview_persp'].startswith(there.replace('\\', '/')))
        self.assertEqual(shared.pull_files(sdir, there), 3)
        self.assertEqual(shared.pull_files(sdir, there), 0)                                 # nothing newer the second time

    def test_bad_folders_on_the_drive_are_ignored(self):
        os.makedirs(os.path.join(self.drive, 'not-an-object'))
        os.makedirs(os.path.join(self.drive, 'ffffffffff'))
        with open(os.path.join(self.drive, 'ffffffffff', 'object.json'), 'w') as f:
            f.write('{broken')
        self.assertEqual(list(shared.listing(self.drive)), ['ffffffffff'])
        self.assertIsNone(shared.read(os.path.join(self.drive, 'ffffffffff')))

    def test_conversation_file_travels_and_only_the_newer_one_wins(self):
        j = make_job(self.tmp)
        sdir = os.path.join(self.drive, j['id'])
        sid = j['chat_session']
        self.assertFalse(shared.session_out(sid, sdir))                                     # this computer has none yet
        home = os.path.join(self.projects, 'C--somewhere')
        os.makedirs(home)
        with open(os.path.join(home, sid + '.jsonl'), 'w') as f:
            f.write('turn 1\n')
        self.assertTrue(shared.session_out(sid, sdir))
        os.remove(os.path.join(home, sid + '.jsonl'))                                       # "another computer"
        self.assertEqual(shared.local_session(sid), '')
        self.assertTrue(shared.session_in(sid, sdir, j['out_dir']))
        got = shared.local_session(sid)
        self.assertTrue(got and open(got).read() == 'turn 1\n')
        self.assertFalse(shared.session_in(sid, sdir, j['out_dir']))                        # already up to date
        self.assertFalse(shared.session_in('../../evil', sdir, j['out_dir']))
        self.assertEqual(shared.local_session('../../evil'), '')

    def test_busy_mark_is_for_the_others_and_goes_stale(self):
        sdir = os.path.join(self.drive, 'a1b2c3d4e5')
        with mock.patch.object(shared, 'me', lambda: 'PC-A / x'):
            shared.set_busy(sdir, 'chat')
            self.assertIsNone(shared.busy_elsewhere(sdir))
        with mock.patch.object(shared, 'me', lambda: 'PC-B / y'):
            self.assertEqual(shared.busy_elsewhere(sdir), {'who': 'PC-A / x', 'what': 'chat'})
            shared.clear_busy(sdir)                                                         # not ours: stays
            self.assertTrue(os.path.isfile(os.path.join(sdir, 'busy.json')))
            later = time.time() + shared.BUSY_FRESH_S + 5
            with mock.patch.object(shared.time, 'time', lambda: later):
                self.assertIsNone(shared.busy_elsewhere(sdir))
        with mock.patch.object(shared, 'me', lambda: 'PC-A / x'):
            shared.clear_busy(sdir)
        self.assertFalse(os.path.isfile(os.path.join(sdir, 'busy.json')))

    def test_working_files_go_to_the_asker_and_leave_the_drive(self):
        j = make_job(self.tmp)
        os.makedirs(os.path.join(j['out_dir'], 'substance', 'attempts', 'old1'))
        open(os.path.join(j['out_dir'], 'substance', 'attempts', 'old1', 'junk.png'), 'w').close()
        sdir = shared.push(j, self.drive)
        with mock.patch.object(shared, 'me', lambda: 'PC-B / y'):
            self.assertIsNone(shared.want(sdir))
            shared.ask(sdir)
        with mock.patch.object(shared, 'me', lambda: 'PC-A / x'):
            self.assertEqual(shared.want(sdir)['who'], 'PC-B / y')
            shared.unask(sdir)                                                               # not A's request: stays
            self.assertIsNotNone(shared.want(sdir))
            n, size = shared.hand_over(j, sdir, 'PC-B / y')
        self.assertEqual(n, 4)                                                               # attempts/ is left out
        self.assertIsNone(shared.want(sdir))
        self.assertEqual(shared.handover(sdir)['to'], 'PC-B / y')
        self.assertTrue(os.path.isfile(os.path.join(sdir, 'full', 'source', 'lamp1_high_src.glb')))
        there = os.path.join(self.tmp, 'pc_b', 'lamp1_tripo')
        self.assertEqual(shared.take_over(sdir, there), 4)
        self.assertTrue(os.path.isfile(os.path.join(there, 'source', 'lamp1_high_src.glb')))
        self.assertFalse(os.path.exists(os.path.join(sdir, 'full')))                         # the drive is small again
        self.assertIsNone(shared.handover(sdir))

    def test_conflict_copies_of_a_synced_drive_are_not_taken(self):
        j = make_job(self.tmp)
        sdir = shared.push(j, self.drive)
        for name in ('lamp1_low (1).fbx', 'lamp1_low (conflicted copy 2026-12-06).fbx'):
            open(os.path.join(sdir, 'files', name), 'w').close()
        there = os.path.join(self.tmp, 'pc_b', 'lamp1_tripo')
        shared.pull_files(sdir, there)
        self.assertEqual(sorted(f for f in os.listdir(there) if 'low' in f), ['lamp1_low.fbx'])

    def test_history_block_keeps_the_latest_and_fits(self):
        chat = [{'role': 'user', 'text': 'msg %d ' % i + 'x' * 400} for i in range(40)] + [{'role': 'confirm', 'text': 'card'}]
        block = shared.history_block(chat, limit=3000)
        self.assertLess(len(block), 3400)
        self.assertIn('msg 39', block)
        self.assertNotIn('msg 0 ', block)
        self.assertNotIn('card', block)
        self.assertEqual(shared.history_block([]), '')


class ServerSharingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='menaprop_share2_')
        self.jobs, server.JOBS = server.JOBS, []
        self.patches = [mock.patch.object(shared, 'claude_projects', lambda: os.path.join(self.tmp, 'cp')),
                        mock.patch.object(server, 'save_jobs', lambda: None)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        server.JOBS = self.jobs
        for p in self.patches:
            p.stop()

    def test_partial_object_refuses_the_pipeline_but_not_prism(self):
        j = dict(make_job(self.tmp), home='PC-A / x')            # its working files are on another computer
        for kind in ('material', 'pipeline', 'paid', 'edit_mesh'):
            with self.assertRaises(ValueError, msg=kind) as e:
                server.schedule(j, kind)
            self.assertIn('PC-A / x', str(e.exception))
        with self.assertRaises(ValueError):
            server.edit_action(j, 'blender', 'open')
        j['home'] = shared.me()                                   # taken over: this computer may run it
        self.assertFalse(server.away(j))
        with mock.patch.object(server, 'update', lambda j, **kw: j.update(kw)), mock.patch.object(server, 'log', lambda *a: None):
            server.schedule(j, 'material')

    def test_take_over_needs_sharing_and_an_object_that_is_elsewhere(self):
        j = dict(make_job(self.tmp), home='PC-A / x')
        with self.assertRaises(ValueError) as e:
            server.takeover_ask(j)                                # sharing is off in the tests
        self.assertIn('Share on the project drive', str(e.exception))
        drive = os.path.join(self.tmp, 'drive'); os.makedirs(drive)
        with mock.patch.dict(server.SHARE, {'on': True, 'dir': drive}):
            self.assertIn('asked PC-A / x', server.takeover_ask(j))                 # no backup on the drive yet
            self.assertEqual(shared.want(os.path.join(drive, j['id']))['who'], shared.me())
            j['home'] = shared.me()
            with self.assertRaises(ValueError):
                server.takeover_ask(j)

    def test_taken_from_the_backup_when_the_home_computer_is_off(self):
        """B (2026-12-06): the home computer keeps a backup of the working files on the drive; another computer takes
        the object from it without asking anyone, and the backup stays."""
        drive = os.path.join(self.tmp, 'drive'); os.makedirs(drive)
        home = make_job(self.tmp)
        sdir = os.path.join(drive, home['id'])
        with mock.patch.object(shared, 'me', lambda: 'PC-A / x'):
            n, size = shared.backup(home, sdir, home['updated'])
        self.assertEqual((n, shared.backup_info(sdir)['complete'], shared.backup_info(sdir)['upd']), (4, True, 2000))
        os.remove(os.path.join(home['out_dir'], 'substance', 'lamp1_Normal.png'))      # removed at home: gone from the copy
        with mock.patch.object(shared, 'me', lambda: 'PC-A / x'):
            shared.backup(home, sdir, 2500)
        self.assertFalse(os.path.exists(os.path.join(sdir, 'full', 'substance', 'lamp1_Normal.png')))
        self.assertEqual(shared.backup_info(sdir)['upd'], 2500)

        there = os.path.join(self.tmp, 'pc_b', 'lamp1_tripo')
        os.makedirs(there)
        b = dict(home, out_dir=there, home='PC-A / x', chat=[])                 # the partial object on computer B

        class Now:
            def __init__(self, target, args=(), daemon=None):
                self.t, self.a = target, args

            def start(self):
                self.t(*self.a)
        with mock.patch.dict(server.SHARE, {'on': True, 'dir': drive}), mock.patch.object(server.threading, 'Thread', Now), \
                mock.patch.object(server, 'update', lambda j, **kw: j.update(kw)), mock.patch.object(server, 'log', lambda *a: None), \
                mock.patch.object(server, 'chat_note', lambda j, t: j['chat'].append({'role': 'note', 'text': t})):
            note = server.takeover_ask(b)
        self.assertIn('from its backup', note)
        self.assertEqual(b['home'], shared.me())
        self.assertTrue(os.path.isfile(os.path.join(there, 'source', 'lamp1_high_src.glb')))
        self.assertTrue(os.path.isdir(os.path.join(sdir, 'full')))                       # the backup stays on the drive
        self.assertIn('from its backup on the drive', b['chat'][-1]['text'])

    def test_backup_is_due_after_a_change_and_not_too_often(self):
        drive = os.path.join(self.tmp, 'drive'); os.makedirs(drive)
        j = make_job(self.tmp)
        sdir = os.path.join(drive, j['id'])
        with mock.patch.dict(server.BACKUP, {'busy': None, 'last': {}, 'info': {}}):
            self.assertTrue(server.backup_due(j, sdir))                                  # never backed up
            server.backup_run(j, sdir, j['updated'])
            self.assertFalse(server.backup_due(j, sdir))                                 # up to date
            j['updated'] = 9999
            self.assertFalse(server.backup_due(j, sdir))                                 # changed, but just backed up
            server.BACKUP['last'][j['id']] = 0
            self.assertTrue(server.backup_due(j, sdir))
            with mock.patch.dict(server.SHARE, {'on': True, 'dir': drive}):
                self.assertEqual(server.backup_public(j)['state'], 'behind')

    def test_chat_without_the_conversation_file_gets_the_written_history(self):
        j = make_job(self.tmp)
        j['chat'].append({'role': 'user', 'text': 'and the roughness?'})
        server.JOBS = [j]
        seen = {}

        def fake_turn(view, text, params, progress, opts):
            seen.update(session=view.get('chat_session'), text=text)
            return 'ok', [], 'new-session-id-0001', {}
        with mock.patch.object(server.chat, 'run_turn', fake_turn), mock.patch.object(server, 'chat_options', lambda *a, **k: {}), \
                mock.patch.object(server, 'usage_add', lambda j, m: {}):
            server.chat_turn(j, 'and the roughness?')
        self.assertIsNone(seen['session'])                       # the old session is not on this computer
        self.assertIn('less oxide', seen['text'])
        self.assertIn('Done, oxide is at 0.3.', seen['text'])
        self.assertTrue(seen['text'].rstrip().endswith('and the roughness?'))
        self.assertEqual(seen['text'].count('and the roughness?'), 1)
        self.assertEqual(j['chat_session'], 'new-session-id-0001')

    def test_chat_with_the_conversation_file_resumes_it(self):
        j = make_job(self.tmp)
        d = os.path.join(self.tmp, 'cp', 'C--x')
        os.makedirs(d)
        open(os.path.join(d, j['chat_session'] + '.jsonl'), 'w').close()
        j['chat'].append({'role': 'user', 'text': 'hello again'})
        seen = {}

        def fake_turn(view, text, params, progress, opts):
            seen.update(session=view.get('chat_session'), text=text)
            return 'ok', [], view.get('chat_session'), {}
        with mock.patch.object(server.chat, 'run_turn', fake_turn), mock.patch.object(server, 'chat_options', lambda *a, **k: {}), \
                mock.patch.object(server, 'usage_add', lambda j, m: {}):
            server.chat_turn(j, 'hello again')
        self.assertEqual(seen['session'], j['chat_session'])
        self.assertEqual(seen['text'], 'hello again')


if __name__ == '__main__':
    unittest.main()
