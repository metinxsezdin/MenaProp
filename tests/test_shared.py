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
import versions  # noqa: E402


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

    def test_working_files_go_to_the_asker_and_stay_as_its_backup(self):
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
        self.assertEqual(shared.bring(sdir, there, j['name']), 4)
        self.assertTrue(os.path.isfile(os.path.join(there, 'source', 'lamp1_high_src.glb')))
        self.assertTrue(os.path.isdir(os.path.join(sdir, 'full')))                           # its backup stays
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
        self.assertEqual(server.TAKING, {})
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


class Now:
    """A thread that runs at once."""
    def __init__(self, target, args=(), daemon=None):
        self.t, self.a = target, args

    def start(self):
        self.t(*self.a)


class BringTests(unittest.TestCase):
    """"Work on it here" (2026-12-08): the size is shown before anything is copied, only the chosen versions come, the
    rest stays on the drive and is not lost there, and every version has a small picture."""
    def setUp(self):
        from PIL import Image
        self.tmp = tempfile.mkdtemp(prefix='menaprop_bring_')
        self.drive = os.path.join(self.tmp, 'drive')
        os.makedirs(self.drive)
        self.home = h = make_job(self.tmp)
        self.sdir = os.path.join(self.drive, h['id'])
        out = h['out_dir']
        self.write(out, 'substance/lamp1.spp', 'p' * 5000)
        self.write(out, 'lamp1_high.assbin', 'c' * 4000)
        for i, col in enumerate(('red', 'green', 'blue'), 1):                                # v1..v3, each with its own maps
            for k in ('AlbedoTransparency', 'MetallicSmoothness'):
                self.write(out, 'substance/lamp1_%s.png' % k, k + str(i) * (1000 + i))
            Image.new('RGBA', (1100, 1100), col).save(os.path.join(out, 'lamp1_preview_persp.png'))
            versions.snapshot(out, 'lamp1', 'Change %d' % i)
        with mock.patch.object(shared, 'me', lambda: 'PC-A / x'):
            shared.backup(h, self.sdir, h['updated'])
        self.there = os.path.join(self.tmp, 'pc_b', 'lamp1_tripo')
        os.makedirs(self.there)
        self.b = dict(h, out_dir=self.there, home='PC-A / x', chat=[], log=[])
        self.patches = [mock.patch.object(server, 'save_jobs', lambda: None), mock.patch.dict(server.SHARE, {'on': True, 'dir': self.drive}),
                        mock.patch.object(server.threading, 'Thread', Now)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        server.TAKING.clear()

    @staticmethod
    def write(out, rel, text):
        with open(os.path.join(out, rel), 'w') as f:
            f.write(text)

    def has(self, rel):
        return os.path.isfile(os.path.join(self.there, rel))

    def test_a_nomad_sculpt_is_still_followed_on_the_other_computer(self):
        os.makedirs(os.path.join(self.home['out_dir'], 'edit'))
        for f in ('b.obj', 'a.obj'):
            self.write(self.home['out_dir'], 'edit/' + f, f)
        self.home.update(edit={'mesh': {'t': 1, 'tool': 'nomad'}, 'follow': [['b.obj', 'a.obj']]}, updated=3000)
        with mock.patch.object(shared, 'me', lambda: 'PC-A / x'):
            shared.push(self.home, self.drive)
            shared.backup(self.home, self.sdir, 3000)
        self.b['nomad'] = {'mesh_id': 'old'}
        server.share_take(self.b, shared.read(self.sdir), self.sdir, False)
        self.assertIsNone(self.b['nomad'])
        server.takeover_ask(self.b)
        self.assertEqual(self.b['home'], shared.me())
        self.assertEqual(server.edit_follow(self.b), [['b.obj', 'a.obj']])                   # with its files: a bake here is right
        # an older MenaProp writes a record without it: what is known here stays
        rec = {k: v for k, v in shared.read(self.sdir).items() if k != 'edit'}
        self.b['home'] = 'PC-A / x'
        server.share_take(self.b, rec, self.sdir, False)
        self.assertEqual(self.b['edit']['follow'], [['b.obj', 'a.obj']])

    def test_looking_at_the_size_and_saying_no_changes_nothing(self):
        """The bug: the copy started first and its size was told afterwards; the object was here and the menu item gone."""
        p = server.takeover_act(self.b, {'action': 'plan'})
        self.assertTrue(p['backup'])
        self.assertEqual([v['n'] for v in p['versions']], [3, 2, 1])
        self.assertEqual(p['painter'], 5000)
        self.assertGreater(p['object'], 2000)
        self.assertEqual(os.listdir(self.there), [])                                         # nothing was copied
        pub = server.public(self.b)
        self.assertEqual((self.b['home'], pub['away'], pub['asked'], pub['taking'], self.b.get('takeover')),
                         ('PC-A / x', True, '', None, None))                                 # the menu item stays as it was

    def test_only_the_chosen_versions_come(self):
        server.takeover_act(self.b, {'action': 'bring', 'versions': [1], 'painter': False})
        self.assertFalse(server.away(self.b))
        for f in ('lamp1_low.fbx', 'substance/lamp1_AlbedoTransparency.png', 'source/lamp1_high_src.glb'):
            self.assertTrue(self.has(f), f)                                                  # the current result and its sources
        self.assertFalse(self.has('substance/lamp1.spp'))
        self.assertFalse(self.has('lamp1_high.assbin'))                                      # Painter makes it again
        vs = versions.load(self.there)
        self.assertEqual([(v['n'], bool(versions.missing(self.there, v))) for v in vs], [(1, False), (2, True), (3, True)])
        with self.assertRaises(ValueError) as e:
            versions.get(self.there, 2)
        self.assertIn('project drive', str(e.exception))
        rows = {v['n']: v for v in server.versions_act(self.b, {'action': 'list'})['versions']}
        self.assertEqual((rows[1]['here'], rows[2]['here'], rows[3]['current']), (True, False, True))
        self.assertEqual(rows[1]['fetch'], 0)
        self.assertGreater(rows[2]['fetch'], 2000)
        with mock.patch.dict(server.SHARE, {'on': False}):
            self.assertIsNone(next(v for v in server.versions_act(self.b, {'action': 'list'})['versions'] if v['n'] == 2)['fetch'])
        self.assertIn('versions/thumbs/', rows[2]['thumb'])                                  # seen without its files
        self.assertIn('stayed on the drive', self.b['chat'][-1]['text'])

    def test_what_stayed_on_the_drive_survives_the_next_backup_and_can_come_later(self):
        server.takeover_act(self.b, {'action': 'bring', 'versions': [3]})
        size = shared.backup_info(self.sdir)['bytes']
        shared.backup(self.b, self.sdir, 9999)                                               # this computer mirrors its folder now
        self.assertEqual(shared.backup_info(self.sdir)['bytes'], size)
        self.assertTrue(shared.on_drive(self.sdir, 'substance/lamp1.spp'))
        rows = server.versions_act(self.b, {'action': 'fetch', 'n': 1})['versions']
        self.assertEqual({v['n']: v['here'] for v in rows}, {1: True, 2: False, 3: True})
        self.assertEqual(versions.get(self.there, 1)['label'], 'Change 1')
        self.assertTrue(shared.fetch_painter(self.sdir, self.there, 'lamp1'))
        self.assertTrue(self.has('substance/lamp1.spp'))
        versions._save(self.there, [v for v in versions.load(self.there) if v['n'] != 2])    # v2 left the history: gone there too
        gone = [f for f in os.listdir(os.path.join(self.sdir, 'full', 'versions', 'store'))]
        shared.backup(self.b, self.sdir, 10000)
        self.assertLess(len(os.listdir(os.path.join(self.sdir, 'full', 'versions', 'store'))), len(gone))

    def test_files_that_are_here_or_shared_are_not_counted(self):
        p = server.takeover_act(self.b, {'action': 'plan'})
        v3, v2 = p['versions'][0], p['versions'][1]
        self.assertEqual(sum(v3['files'].values()), 0)                                       # the same as the current result
        self.assertGreater(sum(v2['files'].values()), 2000)
        plan = shared.bring_plan(self.sdir, self.there, 'lamp1')
        both = sum(shared.bring_list(plan, [2, 1]).values())
        one = [sum(shared.bring_list(plan, [n]).values()) - p['object'] for n in (1, 2)]
        self.assertLessEqual(both, p['object'] + sum(one))
        server.takeover_act(self.b, {'action': 'bring'})                                     # no choice: the newest, no Painter project
        self.assertFalse(versions.missing(self.there, versions.load(self.there)[-1]))
        self.assertFalse(self.has('substance/lamp1.spp'))
        again = shared.bring_plan(self.sdir, self.there, 'lamp1')
        self.assertEqual(sum(shared.bring_list(again).values()), 0)

    def test_a_big_file_of_the_same_size(self):
        """Times differ on a synced drive: a big picture is not copied again, a model is (a sculpt keeps its size)."""
        full, n = os.path.join(self.sdir, 'full'), shared.SAME_SIZE
        for rel in ('substance/lamp1_AO.png', 'lamp1_preview.glb'):
            os.makedirs(os.path.dirname(os.path.join(self.there, rel)), exist_ok=True)
            self.write(full, rel, 'n' * n)
            self.write(self.there, rel, 'o' * n)
            os.utime(os.path.join(self.there, rel), (1000, 1000))
        plan = shared.bring_plan(self.sdir, self.there, 'lamp1')['object']
        self.assertEqual((plan['substance/lamp1_AO.png'], plan['lamp1_preview.glb']), (0, n))
        server.takeover_act(self.b, {'action': 'bring'})
        with open(os.path.join(self.there, 'lamp1_preview.glb')) as f:
            self.assertEqual(f.read(1), 'n')

    def test_stopping_leaves_the_object_where_it_is(self):
        real, seen = shared._fetch, []

        def fetch(sdir, out, rel):
            real(sdir, out, rel)
            seen.append(rel)
            self.assertTrue(server.public(self.b)['taking'])
            with self.assertRaises(ValueError):
                server.takeover_ask(self.b)                                                  # not twice at the same time
            server.takeover_act(self.b, {'action': 'stop'})
        with mock.patch.object(shared, '_fetch', fetch):
            server.takeover_act(self.b, {'action': 'bring', 'versions': [1, 2, 3]})
        self.assertEqual(len(seen), 1)
        self.assertEqual((self.b['home'], self.b['takeover'], server.TAKING), ('PC-A / x', None, {}))
        self.assertTrue(server.public(self.b)['away'])
        self.assertFalse(self.has('versions/index.json'))
        self.assertIsNone(json_or_none(os.path.join(self.sdir, 'busy.json')))

    def test_changed_at_home_while_it_was_copied(self):
        real = shared.bring

        def bring(*a):
            n = real(*a)
            with mock.patch.object(shared, 'me', lambda: 'PC-A / x'), mock.patch.object(shared.time, 'time', lambda: 5e9):
                shared.backup(self.home, self.sdir, 3000)
            return n
        with mock.patch.object(shared, 'bring', bring):
            server.takeover_act(self.b, {'action': 'bring', 'versions': []})
        self.assertTrue(server.away(self.b))
        self.assertIn('changed it meanwhile', self.b['chat'][-1]['text'])

    def test_a_question_to_the_home_computer_can_be_taken_back(self):
        os.remove(os.path.join(self.sdir, 'backup.json'))
        self.assertFalse(server.takeover_act(self.b, {'action': 'plan'})['backup'])
        server.takeover_act(self.b, {'action': 'bring'})
        self.assertTrue(server.public(self.b)['asked_me'])
        server.takeover_act(self.b, {'action': 'stop'})
        self.assertEqual((shared.want(self.sdir), server.public(self.b)['asked']), (None, ''))

    def test_a_small_picture_per_version(self):
        from PIL import Image
        v = versions.load(self.home['out_dir'])[0]
        f = os.path.join(self.sdir, 'full', versions.thumb_rel(v))                           # made when kept, on the drive too
        with Image.open(f) as im:
            self.assertEqual((im.format, im.size), ('JPEG', (160, 160)))
            self.assertGreater(im.getpixel((80, 80))[0], 200)                                # v1 is the red one
        self.assertLess(os.path.getsize(f), 8000)
        os.remove(f)                                                                         # an older version without one
        self.assertFalse(server.takeover_act(self.b, {'action': 'plan'})['versions'][2]['thumb'])
        rel = server.takeover_act(self.b, {'action': 'thumb', 'n': 1})['file']
        self.assertTrue(self.has(rel))
        self.assertTrue(os.path.isfile(f))                                                   # kept beside the version
        self.assertFalse(self.has('versions/store'))                                         # the version itself was not copied

    def test_small_pictures_of_older_versions_are_made_at_home(self):
        out = self.home['out_dir']
        self.home['home'] = shared.me()
        for v in versions.load(out):
            os.remove(os.path.join(out, versions.thumb_rel(v)))
        with mock.patch.dict(server.BACKUP, {'busy': None, 'last': {}, 'info': {}, 'thumbs': set()}):
            self.assertTrue(server.backup_due(self.home, self.sdir))                         # once, though nothing changed
            server.backup_run(self.home, self.sdir, self.home['updated'])
            self.assertEqual(server.thumbs_missing(self.home), [])
            self.assertFalse(server.backup_due(self.home, self.sdir))

    def test_a_version_with_glass_is_rendered_with_it(self):
        from PIL import Image
        out, calls = self.home['out_dir'], []
        os.makedirs(os.path.join(out, 'parts'))
        self.write(out, 'parts/glass.glb', 'glTF')
        e = versions.snapshot(out, 'lamp1', 'Glass')
        self.assertFalse(os.path.isfile(os.path.join(out, versions.thumb_rel(e))))           # the plain render has no glass

        def run(cmd, **kw):
            calls.append((cmd, kw['env']['PREVIEW_SHOTS']))
            Image.new('RGBA', (320, 320), 'white').save(cmd[cmd.index('--') + 2] + '_persp.png')
        with mock.patch.object(server.subprocess, 'run', run), mock.patch.object(server, 'config', lambda: {'blender': sys.executable}):
            self.assertEqual(server.thumbs_fill(self.home), 1)
        self.assertTrue(calls[0][0][-1].endswith('.glb'))
        self.assertEqual(calls[0][1], 'persp')
        self.assertTrue(os.path.isfile(os.path.join(out, versions.thumb_rel(e))))

    def test_renamed_here_while_its_painter_project_is_on_the_drive(self):
        server.takeover_act(self.b, {'action': 'bring'})
        with mock.patch.object(server, 'JOBS', [self.b]):
            server.rename_job(self.b, 'lamp2')
        shared.backup(self.b, self.sdir, 9999)
        self.assertTrue(shared.on_drive(self.sdir, 'substance/lamp2.spp'))
        self.assertFalse(shared.on_drive(self.sdir, 'substance/lamp1.spp'))


def json_or_none(path):
    return shared._json(path)


if __name__ == '__main__':
    unittest.main()
