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
