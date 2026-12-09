"""A character (app/character.py + the char_* functions in server.py, 2026-12-09): making one, the pose-rule check read
from inspect_mesh.py's lines, the cards between the steps, what is refused. Blender, Claude, ComfyUI, Higgsfield and
Unity are never started here. Same temp-folder safety as test_app."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_app  # noqa: E402,F401  (redirects every app path into a temp folder before the app is imported)
from test_app import AppTest, PNG_URL, ROOT, _TMP, make_job  # noqa: E402
import character  # noqa: E402
import server  # noqa: E402

GOOD = """CHECK verts 26065 faces 51650 (quads 0, triangles 51650)
CHECK loose parts [15751, 9982, 463, 4] -> a second big part: LOOK at the pictures.
CHECK ground contacts 4 (want 4): (x 0.50 y -0.06) (x 0.49 y +0.12) (x -0.26 y +0.18) (x -0.26 y -0.18)
CHECK left/right paw offset: front dx 0.009, hind dx 0.000 (want < 0.03: a staggered pair means a walking pose)
CHECK nose tip y -0.007 (want |y| < 0.03: more means the head is turned or tilted)
CHECK head slice x 0.6: y -0.236..+0.236, mean +0.000 (want symmetric, mean near 0)
CHECK head slice x 0.8: y -0.116..+0.117, mean +0.000 (want symmetric, mean near 0)
CHECK tail lowest point z 0.23 (want > 0.10: on the ground or against a leg it fuses and stretches)"""


class Checks(unittest.TestCase):
    def test_the_fox_passes_and_a_second_shell_only_warns(self):
        res = {c['name']: c for c in character.parse_checks(GOOD)}
        self.assertTrue(all(c['ok'] for c in res.values() if c['must']))
        self.assertFalse(res['One body']['ok'])
        self.assertFalse(res['One body']['must'])

    def test_a_walking_pose_a_turned_head_and_a_low_tail_fail(self):
        bad = (GOOD.replace('front dx 0.009', 'front dx 0.140').replace('nose tip y -0.007', 'nose tip y +0.080')
               .replace('tail lowest point z 0.23', 'tail lowest point z 0.02').replace('ground contacts 4', 'ground contacts 3'))
        res = {c['name']: c['ok'] for c in character.parse_checks(bad)}
        for k in ('Paws side by side', 'Head straight', 'Tail free', 'Four paws on the ground'):
            self.assertFalse(res[k], k)

    def test_nothing_measured_is_not_a_pass(self):
        self.assertFalse(all(c['ok'] for c in character.parse_checks('') if c['must']))


class Files(unittest.TestCase):
    def test_every_clip_and_script_the_app_starts_is_in_the_skill(self):
        sk = character.skill_dir(ROOT)
        for _, _, script, asset in character.CLIPS:
            self.assertTrue(os.path.isfile(os.path.join(sk, 'scripts', script)), script)
            self.assertTrue(os.path.isfile(os.path.join(sk, 'assets', asset)), asset)
        for s in ('inspect_mesh.py', 'build_rig.py', 'add_ears.py', 'pawheight.py', 'pops.py', 'sheet4.py', 'h3_local.py'):
            self.assertTrue(os.path.isfile(os.path.join(sk, 'scripts', s)), s)
        self.assertTrue(os.path.isfile(os.path.join(ROOT, 'rigging', 'CHARACTER.md')))

    def test_a_video_prompt_names_the_animal_and_the_reference_picture(self):
        for key, _, _, _ in character.CLIPS:
            p = character.video_prompt(key, 'red fox')
            self.assertIn('<Picture 1>', p)
            self.assertIn('red fox', p)
            self.assertNotIn('{a}', p)

    def test_other_animals_clips_in_the_project_are_found(self):
        proj = os.path.join(_TMP, 'unityproj')
        for d in ('Fox', 'Wolf'):
            os.makedirs(os.path.join(proj, 'Assets', d), exist_ok=True)
        open(os.path.join(proj, 'Assets', 'Fox', 'fox_walk.fbx'), 'w').close()
        open(os.path.join(proj, 'Assets', 'Wolf', 'wolf_walk.fbx'), 'w').close()
        hits = character.unity_others(proj, 'Wolf')
        self.assertEqual([os.path.basename(h) for h in hits], ['fox_walk.fbx'])


class NewCharacter(AppTest):
    def test_from_an_image_it_waits_for_its_paid_card(self):
        j = server.new_job({'name': 'fox1', 'image': PNG_URL, 'kind': 'character', 'animal': 'red fox!', 'video': 'higgsfield'})
        self.assertEqual(j['kind'], 'character')
        self.assertEqual(j['status'], 'waiting')
        self.assertEqual(j['character']['animal'], 'red fox')
        self.assertEqual(j['character']['video'], 'higgsfield')
        self.assertFalse(j['settings']['multiview'])
        card = [m for m in j['chat'] if m['role'] == 'confirm']
        self.assertEqual(card[0]['action']['type'], 'start')
        self.assertIn('Smart Mesh P2', card[0]['text'])

    def test_from_a_file_it_starts_at_once_without_a_low(self):
        f = os.path.join(_TMP, 'fox.glb')
        open(f, 'wb').write(b'glb')
        j = server.new_job({'name': 'fox2', 'mode': 'files', 'highFile': f, 'lowFile': f, 'kind': 'character', 'unity': False})
        self.assertEqual(j['status'], 'queued')
        self.assertEqual(j['low_file'], '')
        self.assertFalse(j['character']['unity'])

    def test_hunyuan_is_refused(self):
        with self.assertRaises(ValueError):
            server.new_job({'name': 'fox3', 'image': PNG_URL, 'kind': 'character', 'provider': 'hunyuan'})

    def test_prop_reruns_are_refused(self):
        j = make_job(kind='character', character={'step': 'rig'})
        with self.assertRaises(ValueError):
            server.schedule(j, 'pipeline')


class Cards(AppTest):
    def char(self, **c):
        return make_job(kind='character', character=dict({'step': 'rig', 'animal': 'red fox', 'video': 'local', 'unity': True}, **c))

    def cards(self, j):
        return [m for m in j['chat'] if m['role'] == 'confirm' and m['state'] == 'pending']

    def test_a_good_rig_gets_the_clips_card_a_bad_one_a_note(self):
        j = self.char()
        with mock.patch.object(character, 'rig_verify', return_value={'ok': True, 'bones': 37, 'ears': 4, 'pictures': []}):
            server.char_after_rig(j)
        self.assertEqual([m['action']['type'] for m in self.cards(j)], ['char_clips'])
        k = self.char()
        with mock.patch.object(character, 'rig_verify', return_value={'ok': False, 'problems': ['Bones missing: head.']}):
            server.char_after_rig(k)
        self.assertEqual(self.cards(k), [])
        self.assertIn('Bones missing: head.', self.notes(k)[-1])

    def test_after_the_clips_come_the_videos_then_unity(self):
        j = self.char(clips=[{'key': 'walk', 'ok': True}])
        server.char_next(j, 'clips')
        self.assertEqual([m['action']['params'].get('source') for m in self.cards(j)], ['local'])
        msg = self.cards(j)[0]
        server.char_confirm(j, msg, False)                   # skipped: the Unity card comes next
        self.assertEqual([m['action']['type'] for m in self.cards(j)], ['char_unity'])
        server.char_confirm(j, self.cards(j)[0], False)
        self.assertEqual(j['character']['step'], 'done')

    def test_no_videos_and_no_unity_end_after_the_clips(self):
        j = self.char(video='none', unity=False)
        server.char_next(j, 'clips')
        self.assertEqual(self.cards(j), [])
        self.assertEqual(j['character']['step'], 'done')

    def test_an_approved_card_runs_its_step_once(self):
        j = self.char(clips=[{'key': 'walk', 'ok': True}])
        server.char_next(j, 'clips')
        ran = []
        with mock.patch.object(server, 'char_thread', lambda j, label, fn: ran.append(label)):
            server.char_confirm(j, self.cards(j)[0], True)
        self.assertEqual(ran, ['Reference videos'])
        self.assertEqual(self.cards(j), [])

    def test_higgsfield_videos_need_a_connection(self):
        j = self.char(clips=[{'key': 'walk', 'ok': True}], video='higgsfield')
        with mock.patch.object(server.higgsfield_mcp, 'connected', return_value=False):
            server.char_next(j, 'clips')
            with self.assertRaises(ValueError):
                server.char_confirm(j, self.cards(j)[0], True)

    def test_options_are_cleaned(self):
        j = self.char()
        server.char_act(j, {'action': 'set', 'animal': 'snow <b>leopard</b>', 'video': 'bogus', 'unity': 0})
        self.assertEqual(j['character']['animal'], 'snow bleopardb')
        self.assertEqual(j['character']['video'], 'local')
        self.assertFalse(j['character']['unity'])


class ComfyCancel(unittest.TestCase):
    def test_only_this_characters_clips_are_stopped(self):
        import io
        import json as _j
        save = lambda pre: {'15': {'class_type': 'SaveVideo', 'inputs': {'filename_prefix': pre}}}
        q = {'queue_running': [[1, 'mine-run', save('h3_local/fox1_ref_walk')]],
             'queue_pending': [[2, 'other', save('h3_local/jump_e')], [3, 'mine-wait', save('h3_local/fox1_ref_trot')],
                               [4, 'fox10', save('h3_local/fox10_ref_walk')]]}
        sent = []

        def fake(req, timeout=0):
            if isinstance(req, str):
                return io.BytesIO(_j.dumps(q).encode())
            sent.append((req.full_url.rsplit('/', 1)[-1], _j.loads(req.data)))
            return io.BytesIO(b'{}')
        with mock.patch('urllib.request.urlopen', fake):
            self.assertEqual(character.comfy_cancel('http://127.0.0.1:8189', 'fox1'), 2)
        self.assertEqual(sent, [('queue', {'delete': ['mine-wait']}), ('interrupt', {'prompt_id': 'mine-run'})])


if __name__ == '__main__':
    unittest.main()


class PrismCharacter(AppTest):
    """A character finished elsewhere (rig + fur + clips in Prism) comes in as it is: nothing rigged or animated again
    (Blender is faked here), the prop import refuses it."""
    def setUp(self):
        super().setUp()
        import shutil
        self.dir = os.path.join(_TMP, 'prismchar')
        shutil.rmtree(self.dir, ignore_errors=True)
        exp = os.path.join(self.dir, 'Assets', 'Characters', 'Blue_Monkey', 'Export')
        rig = os.path.join(exp, 'Blue_Monkey_rig', 'v0001')
        anim = os.path.join(exp, 'Blue_Monkey_anim', 'v0001')
        os.makedirs(rig); os.makedirs(anim)
        self.fbx = os.path.join(rig, 'Blue_Monkey_rig_v0001.fbx')
        for f in (self.fbx, os.path.join(rig, 'rig_p2w.blend'), os.path.join(rig, 'skin.png')):
            open(f, 'wb').close()
        self.states = [('walk_p2w.fbx', 'QuadWalk'), ('walk_p2_back.fbx', 'BackWalk'), ('walk_p2_left.fbx', 'LeftWalk'),
                       ('walk_p2_right.fbx', 'RightWalk'), ('run_p2.fbx', 'QuadRun'), ('run_p2_r.fbx', 'QuadRunR'),
                       ('monkey_p2_biped.fbx', 'BipedWalk'), ('monkey_p2_Rise.fbx', 'Rise'), ('monkey_p2_Drop.fbx', 'Drop')]
        for f, _ in self.states:
            open(os.path.join(anim, f), 'wb').close()
        with open(os.path.join(anim, 'README.md'), 'w', encoding='utf-8') as fh:
            fh.write('# anim\n\n| file | state | loop frames | ground speed m/s | what |\n|---|---|---|---|---|\n')
            for f, s in self.states:
                fh.write('| %s | %s | 35 |  | %s clip |\n' % (f, s, s))
        self.old = dict(server.PRISM_LIB)
        server.PRISM_LIB['tree'] = {'root': self.dir, 'assets': [{'path': 'Characters/Blue_Monkey', 'name': 'Blue_Monkey', 'products': [
            {'name': 'Blue_Monkey_rig', 'latest': 'v0001', 'file': 'Blue_Monkey_rig_v0001.fbx', 'file_path': self.fbx.replace('\\', '/')},
            {'name': 'Blue_Monkey_anim', 'latest': 'v0001', 'file': 'walk_p2w.fbx', 'file_path': os.path.join(anim, 'walk_p2w.fbx').replace('\\', '/')}]}]}

    def tearDown(self):
        server.PRISM_LIB.clear(); server.PRISM_LIB.update(self.old)
        super().tearDown()

    def bring_in(self):
        r = server.import_act({'action': 'character', 'asset_path': 'Characters/Blue_Monkey', 'rig_product': 'Blue_Monkey_rig',
                               'anim_product': 'Blue_Monkey_anim', 'name': 'Blue_Monkey', 'animal': 'monkey'})
        return server.job(r['made'][0]['id'])

    def test_the_clip_names_come_from_the_readme_in_its_order(self):
        clips = character.import_clip_list(os.path.dirname(server.PRISM_LIB['tree']['assets'][0]['products'][1]['file_path']))
        self.assertEqual([c['label'] for c in clips], [s for _, s in self.states])
        self.assertEqual(clips[0]['what'], 'QuadWalk clip')

    def test_it_comes_in_done_with_its_rig_and_nine_clips(self):
        j = self.bring_in()
        self.assertEqual((j['kind'], j['mode'], j['prism_asset'], j['status']), ('character', 'files', 'Characters/Blue_Monkey', 'queued'))
        c = j['character']
        self.assertEqual((c['source'], c['video'], c['unity'], c['animal']), ('prism', 'none', False, 'monkey'))
        self.assertTrue(j['imported']['rig_blend'].endswith('rig_p2w.blend'))
        seen = {}

        def verify(blender, out_dir, name, scratch, helpers_ok=False):
            seen['helpers_ok'] = helpers_ok
            self.assertTrue(os.path.isfile(character.rig_paths(out_dir, name)['rig']))
            return {'ok': True, 'bones': 39, 'warnings': ['Helper bones that move no vertex: arm_left_twist.'], 'problems': []}

        def glb(blender, out_dir, name, rig_fbx, clips, scratch):
            self.assertEqual(len(clips), 9)
            self.assertTrue(all(os.path.isfile(c['path']) for c in clips))
            return {'glb': 'char/clips/Blue_Monkey_clips.glb', 'picture': None, 'frames': {c['key']: 35 for c in clips}, 'failed': [], 'meshes': 3}
        with mock.patch.object(character, 'rig_verify', verify), mock.patch.object(character, 'import_glb', glb):
            server.char_import(j)
        c = j['character']
        self.assertTrue(seen['helpers_ok'])
        self.assertEqual((j['status'], c['step'], c['rig']['ok']), ('done', 'done', True))
        self.assertEqual([x['label'] for x in c['clips']], [s for _, s in self.states])
        self.assertTrue(all(x['ok'] for x in c['clips']))
        self.assertEqual(c['fur'], {'on': True, 'done': True})
        self.assertEqual(j['rig']['clips'][0], 'QuadWalk')
        self.assertEqual(j['prism']['version'], 'v0001')
        self.assertTrue(os.path.isfile(os.path.join(j['out_dir'], 'char', 'model', 'Blue_Monkey_rig_v0001.fbx')))
        # nothing is made again here, and no new Prism version is opened for it
        for a in ('rig', 'next', 'fur'):
            with self.assertRaises(ValueError, msg=a):
                server.char_act(j, {'action': a, 'step': 'clips'})
        with self.assertRaises(ValueError):
            server.schedule(j, 'prism')

    def test_a_rig_that_does_not_pass_fails_the_object(self):
        j = self.bring_in()
        with mock.patch.object(character, 'rig_verify', return_value={'ok': False, 'problems': ['Bones missing: head.']}):
            with self.assertRaises(RuntimeError):
                server.char_import(j)

    def test_the_prop_import_refuses_a_rigged_character(self):
        for a in ('pieces', 'make'):
            with self.assertRaises(ValueError, msg=a) as e:
                server.import_act({'action': a, 'asset_path': 'Characters/Blue_Monkey', 'product': 'Blue_Monkey_rig',
                                   'items': [{'piece': 0, 'name': 'x'}]})
            self.assertIn('as a character', str(e.exception))
        self.assertTrue(server.looks_rigged('Props/statue', 'statue_rig'))
        self.assertFalse(server.looks_rigged('Props/statue', 'statue_model'))


class HelperBones(unittest.TestCase):
    def test_helper_bones_that_move_nothing_only_warn_for_a_rig_from_prism(self):
        need = ['hips', 'spine_a', 'spine_b', 'spine_c', 'neck', 'head', 'tail_a', 'tail_e'] + [
            '%s_%s_%s' % (k, s, x) for s in ('left', 'right') for k, xs in (('arm', 'abc'), ('leg', 'abcd')) for x in xs]
        info = {'bones': need + ['arm_left_twist'], 'mesh': True, 'unweighted': 0, 'empty_bones': ['arm_left_twist']}
        d = os.path.join(_TMP, 'hb'); p = character.rig_paths(d, 'm')
        open(p['rig'], 'wb').close()
        import json
        out = 'RIGINFO ' + json.dumps(info)
        with mock.patch.object(character, 'blender_run', return_value=(0, out)):
            self.assertFalse(character.rig_verify('b', d, 'm', _TMP)['ok'])
            v = character.rig_verify('b', d, 'm', _TMP, helpers_ok=True)
        self.assertTrue(v['ok'])
        self.assertIn('arm_left_twist', v['warnings'][0])
