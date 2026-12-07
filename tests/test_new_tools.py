"""Material library (looks), variations, turntable files and the texture size re-run (2026-12-06).
Same safety as test_app.py (imported first: every app path in a temp folder, no network, no paid step)."""
import base64
import json
import os
import shutil
import struct
import sys
import unittest
import zlib
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_app  # noqa: E402
from test_app import AppTest, make_job, server  # noqa: E402  (not Http: its tests would run again from here)
import looks  # noqa: E402
import variants  # noqa: E402


def tiny_png(rgb=(200, 120, 40)):
    raw = b'\x00' + bytes(rgb) * 2
    raw = raw * 2
    chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)   # noqa: E731
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 2, 2, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


def finished(j, tag='A'):
    """A finished run folder: low, Unity maps, bake inputs, records with absolute paths, a part, history."""
    o, s, n = j['out_dir'], os.path.join(j['out_dir'], 'substance'), j['name']
    os.makedirs(os.path.join(s, 'material'), exist_ok=True)
    for p in ['%s_low.fbx' % n, '%s_basecolor.png' % n, '%s_preview_front.png' % n, 'input/%s.png' % n,
              'source/%s_high_src.glb' % n, 'versions/store/abc.png', 'chat/main.md', 'parts/glass.glb'] + \
             ['substance/%s_%s.png' % (n, k) for k in ('AlbedoTransparency', 'MetallicSmoothness', 'Normal', 'AO', 'Curvature')]:
        os.makedirs(os.path.dirname(os.path.join(o, p)), exist_ok=True)
        with open(os.path.join(o, p), 'wb') as f:
            f.write((tag + p).encode())
    with open(os.path.join(o, 'pair.json'), 'w', encoding='utf-8') as f:
        json.dump({'low_fbx': os.path.join(o, '%s_low.fbx' % n), 'name': n, 'note': 'objective words stay'}, f)
    with open(os.path.join(s, 'material', '%s_auto.json' % n), 'w', encoding='utf-8') as f:
        json.dump({'values': {'nonmetal_low': 0.61, 'oxide_amount': 0.4}}, f)
    j['summary'] = {'name': n, 'files': {'low': os.path.join(o, '%s_low.fbx' % n)}}
    j['image'] = 'input/%s.png' % n
    return j


class Clean(AppTest):
    def setUp(self):
        super().setUp()
        shutil.rmtree(looks.folder(server.APP_DIR), ignore_errors=True)


class Looks(Clean):
    def test_save_list_apply_delete(self):
        a = finished(make_job(material={'silver_bright': 0.7}))
        r = server.looks_act({'action': 'save', 'job': a['id'], 'name': '  Old   silver '})
        e = looks.load(server.APP_DIR)[0]
        self.assertEqual(e['name'], 'Old silver')
        self.assertEqual((e['values']['silver_bright'], e['values']['oxide_amount']), (0.7, 0.4))     # set by hand / auto
        self.assertFalse(set(looks.DETECT) & set(e['values']))              # each object keeps its own detection
        self.assertEqual(server.looks_act({'action': 'list'})['looks'][0]['name'], 'Old silver')
        server.looks_act({'action': 'save', 'job': a['id'], 'name': 'old silver'})      # same name: replaced
        self.assertEqual(len(looks.load(server.APP_DIR)), 1)
        b = finished(make_job(name='obj'))
        c = make_job(name='fresh')                                           # no material yet
        r = server.looks_act({'action': 'apply', 'id': e['id'], 'jobs': [b['id'], c['id']]})
        self.assertEqual((r['applied'], r['skipped']), (['obj'], ['fresh']))
        self.assertEqual(b['material']['silver_bright'], 0.7)
        self.assertEqual((b['status'], b['resume']), ('queued', 'material'))
        self.assertIn('Material: Look "old silver"', self.notes(b)[-1])
        server.looks_act({'action': 'delete', 'id': e['id']})
        self.assertEqual(looks.load(server.APP_DIR), [])

    def test_refused(self):
        j = finished(make_job(settings={'material': 'painter', 'sizeLog2': 12}))
        with self.assertRaises(ValueError):
            server.looks_act({'action': 'save', 'job': j['id'], 'name': 'x'})       # not a Designer material
        with self.assertRaises(ValueError):
            server.looks_act({'action': 'save', 'job': finished(make_job())['id'], 'name': '   '})
        with self.assertRaises(ValueError):
            server.looks_act({'action': 'apply', 'id': 'nothing', 'jobs': [j['id']]})

    def test_the_chat_knows_the_looks(self):
        import chat
        j = finished(make_job(material={'silver_bright': 0.7}))
        server.looks_act({'action': 'save', 'job': j['id'], 'name': 'Nav silver'})
        st = chat.state_block(dict(j, material_library=looks.load(server.APP_DIR)), {})
        self.assertIn('"material_library": [{"name": "Nav silver"', st)


class Variations(Clean):
    def test_rewrite_only_touches_the_name(self):
        t = variants.rewrite('{"a": "C:\\\\runs\\\\obj_x_tripo\\\\obj_low.fbx", "n": "obj", "w": "objective obj2 obj_low"}',
                             'C:\\runs\\obj_x_tripo', 'C:\\runs\\lamp_tripo', 'obj', 'lamp')
        self.assertEqual(json.loads(t), {'a': 'C:\\runs\\lamp_tripo\\lamp_low.fbx', 'n': 'lamp', 'w': 'objective obj2 lamp_low'})
        self.assertEqual(variants.renamed('obj_low.fbx', 'obj', 'lamp'), 'lamp_low.fbx')
        self.assertEqual(variants.renamed('objective.png', 'obj', 'lamp'), 'objective.png')

    def test_make_a_variation(self):
        j = finished(make_job(prism_asset='Props/Nav/obj', material={'silver_bright': 0.7}))
        r = server.variants_act(j, {'action': 'make', 'items': [{'name': 'obj_worn', 'kind': 'worn'}]})
        self.assertEqual(r['made'], ['obj_worn'])
        v = next(x for x in server.JOBS if x['name'] == 'obj_worn')
        o = v['out_dir']
        self.assertTrue(o.endswith('obj_worn_tripo'))
        for p in ('obj_worn_low.fbx', 'substance/obj_worn_AO.png', 'input/obj_worn.png', 'source/obj_worn_high_src.glb', 'parts/glass.glb'):
            self.assertTrue(os.path.isfile(os.path.join(o, p)), p)
        self.assertFalse(os.path.exists(os.path.join(o, 'chat')))            # its own chats
        self.assertFalse(os.path.exists(os.path.join(o, 'versions', 'store', 'abc.png')))   # and history: only its start
        self.assertEqual([x['label'] for x in server.versions.load(o)], ['How it was before the history began'])
        with open(os.path.join(o, 'pair.json'), encoding='utf-8') as f:
            pair = json.load(f)
        self.assertEqual((pair['low_fbx'], pair['name'], pair['note']), (os.path.join(o, 'obj_worn_low.fbx'), 'obj_worn', 'objective words stay'))
        self.assertEqual(v['summary']['files']['low'], os.path.join(o, 'obj_worn_low.fbx'))
        self.assertEqual((v['image'], v['prism_asset'], v['variant_of']['name']), ('input/obj_worn.png', 'Props/Nav/obj_worn', 'obj'))
        self.assertEqual((v['status'], v['resume']), ('queued', 'material'))
        self.assertEqual((v['material']['silver_bright'], v['material']['oxide_amount']), (0.7, 0.9))   # its own + Worn
        self.assertEqual(v['chat'][-1]['text'], 'Material: Worn (variation of obj)')
        self.assertFalse(v.get('tripo') is j.get('tripo'))
        self.assertEqual(j['status'], 'done')                               # the original is not touched
        self.assertTrue(os.path.isfile(os.path.join(j['out_dir'], 'obj_low.fbx')))

    def test_refused(self):
        j = finished(make_job())
        for items in ([], [{'name': 'bad name', 'kind': 'worn'}], [{'name': 'obj', 'kind': 'worn'}],
                      [{'name': 'x1', 'kind': 'shiny'}], [{'name': 'x2', 'kind': 'worn'}, {'name': 'X2', 'kind': 'dark'}]):
            with self.assertRaises(ValueError, msg=items):
                server.variants_act(j, {'action': 'make', 'items': items})
        self.assertEqual([x['name'] for x in server.JOBS], ['obj'])
        self.assertEqual(sorted(os.listdir(os.path.dirname(j['out_dir']))), [os.path.basename(j['out_dir'])])
        running = finished(make_job(status='pipeline'))
        with self.assertRaises(ValueError):
            server.variants_act(running, {'action': 'make', 'items': [{'name': 'y', 'kind': 'worn'}]})


class Turntable(Clean):
    def test_webm_is_kept_and_checked(self):
        j = make_job()
        data = 'data:video/webm;base64,' + base64.b64encode(b'\x1a\x45\xdf\xa3' + b'\0' * 64).decode()
        rel = server.turntable_save(j, 'webm', data)
        self.assertRegex(rel, r'^shots/obj_turntable_\d{8}-\d{6}\.webm$')
        for bad in ('data:video/webm;base64,' + base64.b64encode(b'not a video').decode(), 'data:image/png;base64,AAAA', None):
            with self.assertRaises(ValueError):
                server.turntable_save(j, 'webm', bad)
        with self.assertRaises(ValueError):
            server.turntable_save(j, 'mp4', data)

    @unittest.skipUnless(shutil.which('magick'), 'ImageMagick is not on this computer')
    def test_gif_from_frames(self):
        j = make_job()
        frames = ['data:image/png;base64,' + base64.b64encode(tiny_png((i * 20, 100, 200))).decode() for i in range(8)]
        rel = server.turntable_save(j, 'gif', frames)
        with open(os.path.join(j['out_dir'], rel), 'rb') as f:
            self.assertEqual(f.read(6), b'GIF89a')
        self.assertEqual(os.listdir(os.path.join(j['out_dir'], 'shots')), [os.path.basename(rel)])      # frames removed
        with self.assertRaises(ValueError):
            server.turntable_save(j, 'gif', frames[:3])
        with self.assertRaises(ValueError):
            server.turntable_save(j, 'gif', frames[:7] + ['data:image/png;base64,' + base64.b64encode(b'nope').decode()])


class PrismImport(Clean):
    """A Prism asset into MenaProp: the whole model, or picked pieces (Blender's split is faked here)."""
    def setUp(self):
        super().setUp()
        self.dir = os.path.join(test_app._TMP, 'prismproj')
        shutil.rmtree(self.dir, ignore_errors=True)
        self.fbx = os.path.join(self.dir, 'Assets', 'Props', 'Trees', 'bark_kit', 'Export', 'bark_model', 'v0003', 'bark_kit.fbx')
        os.makedirs(os.path.dirname(self.fbx))
        open(self.fbx, 'wb').close()
        self.old = dict(server.PRISM_LIB)
        server.PRISM_LIB['tree'] = {'root': self.dir, 'assets': [{'path': 'Props/Trees/bark_kit', 'name': 'bark_kit', 'products': [
            {'name': 'bark_model', 'latest': 'v0003', 'file': 'bark_kit.fbx', 'file_path': self.fbx.replace('\\', '/')},
            {'name': 'empty', 'latest': None}]}]}

    def tearDown(self):
        server.PRISM_LIB.clear(); server.PRISM_LIB.update(self.old)
        super().tearDown()

    def fake_split(self, src, out, most=24):
        for n in (1, 2, 3):
            for ext in ('glb', 'jpg'):
                with open(os.path.join(out, 'piece_%02d.%s' % (n, ext)), 'wb') as f:
                    f.write(b'glTF' if ext == 'glb' else b'\xff\xd8')
        return [{'n': n, 'tris': 1000 * n, 'size': [0.1, 0.2, 0.3]} for n in (1, 2, 3)]

    def test_the_whole_model(self):
        r = server.import_act({'action': 'make', 'asset_path': 'Props/Trees/bark_kit', 'product': 'bark_model',
                               'items': [{'piece': 0, 'name': 'bark_kit', 'as_low': True}]})
        j = server.job(r['made'][0]['id'])
        self.assertEqual((j['mode'], j['high_file'], j['low_file'], j['prism_asset']), ('files', self.fbx.replace('\\', '/'), self.fbx.replace('\\', '/'), 'Props/Trees/bark_kit'))
        self.assertEqual(j['imported'], {'asset_path': 'Props/Trees/bark_kit', 'product': 'bark_model', 'file': 'bark_kit.fbx', 'as_low': True})
        with self.assertRaises(ValueError):
            server.import_act({'action': 'make', 'asset_path': 'Props/Trees/bark_kit', 'product': 'empty', 'items': [{'name': 'x'}]})

    def test_picked_pieces(self):
        with mock.patch.object(server, 'split_pieces', self.fake_split):
            p = server.import_act({'action': 'pieces', 'asset_path': 'Props/Trees/bark_kit', 'product': 'bark_model'})
        self.assertEqual([x['n'] for x in p['pieces']], [1, 2, 3])
        self.assertTrue(p['pieces'][0]['pic'].startswith('data:image/jpeg;base64,'))
        r = server.import_act({'action': 'make', 'asset_path': 'Props/Trees/bark_kit', 'product': 'bark_model', 'id': p['id'],
                               'items': [{'piece': 1, 'name': 'bark_01'}, {'piece': 3, 'name': 'bark_03'}]})
        js = [server.job(x['id']) for x in r['made']]
        self.assertEqual([(j['name'], j['prism_asset'], j['low_file']) for j in js], [('bark_01', 'Props/Trees/bark_01', ''), ('bark_03', 'Props/Trees/bark_03', '')])
        self.assertTrue(js[1]['high_file'].endswith('piece_03.glb'))
        for items in ([{'piece': 9, 'name': 'b9'}], [{'piece': 1, 'name': 'bad name'}], []):
            with self.assertRaises(ValueError, msg=items):
                server.import_act({'action': 'make', 'asset_path': 'Props/Trees/bark_kit', 'product': 'bark_model', 'id': p['id'], 'items': items})


class TextureSize(AppTest):
    # the HTTP server of test_app.Http, without running Http's own tests a second time from this module
    setUpClass, tearDownClass, req = test_app.Http.__dict__['setUpClass'], test_app.Http.__dict__['tearDownClass'], test_app.Http.req

    def setUp(self):
        super().setUp()
        test_app._QuietServer.errors = []
        shutil.rmtree(looks.folder(server.APP_DIR), ignore_errors=True)

    def test_texsize_reruns_at_that_size(self):
        j = finished(make_job())
        s, _, d = self.req('POST', '/api/jobs/%s/texsize' % j['id'], {'sizeLog2': 11})
        self.assertEqual(s, 200, d)
        self.assertEqual((j['settings']['sizeLog2'], j['status'], j['resume']), (11, 'queued', 'pipeline'))
        self.assertEqual(j['change_label'], 'Texture size 2K')
        s, _, d = self.req('POST', '/api/jobs/%s/texsize' % j['id'], {'sizeLog2': 9})
        self.assertEqual(s, 400)

    def test_new_actions_are_routed(self):
        j = finished(make_job())
        s, _, d = self.req('POST', '/api/jobs/%s/variants' % j['id'], {'action': 'info'})
        self.assertEqual((s, [p['kind'] for p in d['presets']]), (200, ['clean', 'worn', 'dark']))
        self.assertGreater(d['bytes'], 0)
        s, _, d = self.req('POST', '/api/looks', {'action': 'list'})
        self.assertEqual((s, d), (200, {'looks': []}))


if __name__ == '__main__':
    unittest.main()


class PicturesInTheChat(Clean):
    """A picture in an object's chat (2026-12-06): saved in its folder, shown, read by Claude; from it a new model of this
    object (a revision: regenerate with image) or a new object (a variation: new_object), both paid after the OK."""
    setUpClass, tearDownClass, req = test_app.Http.__dict__['setUpClass'], test_app.Http.__dict__['tearDownClass'], test_app.Http.req

    def setUp(self):
        super().setUp()
        test_app._QuietServer.errors = []

    def test_a_picture_with_a_message(self):
        j = finished(make_job(prism_asset='Props/Nav/obj'))
        asked = []
        with mock.patch.object(server, 'chat_turn', lambda job, text, **kw: asked.append(text)), \
                mock.patch.object(server.threading, 'Thread', lambda target, args=(), kwargs=None, daemon=None:
                                  type('T', (), {'start': lambda self: target(*args, **(kwargs or {}))})()):
            s, _, d = self.req('POST', '/api/jobs/%s/chat' % j['id'], {'text': '', 'image': test_app.PNG_URL})
        self.assertEqual(s, 200, d)
        m = [x for x in j['chat'] if x['role'] == 'user'][-1]
        self.assertTrue(m['image'].startswith('chat/images/') and m['image'].endswith('.png'))
        self.assertTrue(os.path.isfile(os.path.join(j['out_dir'], m['image'])))
        self.assertIn(m['image'], asked[0])                                    # Claude is told where it is
        self.assertIn('new_object', asked[0])
        s, _, d = self.req('POST', '/api/jobs/%s/chat' % j['id'], {'text': '', 'image': 'data:text/plain;base64,aGk='})
        self.assertEqual(s, 400)

    def picture(self, j):
        p = os.path.join(j['out_dir'], 'chat', 'images', 'new.png')
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(tiny_png())
        return 'chat/images/new.png'

    def test_a_revision_from_the_picture(self):
        j = finished(make_job())
        img = self.picture(j)
        server.apply_actions(j, [{'type': 'regenerate', 'params': {'image': img}}])
        card = [m for m in j['chat'] if m['role'] == 'confirm'][-1]
        self.assertEqual((card['action']['params']['image'], card['image']), (img, img))
        self.assertIn('from the picture you shared', card['text'])
        os.makedirs(os.path.join(j['out_dir'], 'multiview'))
        open(os.path.join(j['out_dir'], 'multiview', 'front.jpeg'), 'w').close()
        server.revision_image(j, img)
        self.assertEqual((j['image'], j['image_history']), (img, ['input/obj.png']))
        self.assertFalse(os.path.isdir(os.path.join(j['out_dir'], 'multiview')))          # new views for the new picture
        self.assertTrue(any(d.startswith('multiview_before_') for d in os.listdir(j['out_dir'])))
        server.apply_actions(j, [{'type': 'regenerate', 'params': {'image': '../../outside.png'}}])
        self.assertIn('Could not apply (regenerate)', self.notes(j)[-1])

    def test_a_variation_from_the_picture(self):
        j = finished(make_job(prism_asset='Props/Nav/obj', settings={'faceLimit': 8000, 'highFaces': 1000000, 'sizeLog2': 11, 'material': 'painter'}))
        img = self.picture(j)
        server.apply_actions(j, [{'type': 'new_object', 'params': {'image': img, 'name': 'obj_b'}}])
        card = [m for m in j['chat'] if m['role'] == 'confirm'][-1]
        self.assertEqual(card['action'], {'type': 'new_object', 'params': {'image': img, 'name': 'obj_b', 'multiview': False}})
        s, _, d = self.req('POST', '/api/jobs/%s/confirm' % j['id'], {'msg_id': card['id'], 'accept': True})
        self.assertEqual(s, 200, d)
        n = server.job(d['id'])
        self.assertEqual((n['name'], n['mode'], n['prism_asset'], n['settings']['faceLimit'], n['settings']['material']),
                         ('obj_b', 'tripo', 'Props/Nav/obj_b', 8000, 'painter'))
        self.assertEqual(n['variant_of']['name'], 'obj')
        with open(os.path.join(n['out_dir'], n['image']), 'rb') as f:
            self.assertEqual(f.read(), tiny_png())                              # the picture from the chat
        self.assertEqual(card['state'], 'approved')
        server.apply_actions(j, [{'type': 'new_object', 'params': {'image': img, 'name': 'obj_b'}}])    # the name is taken
        self.assertIn('Could not apply (new_object)', self.notes(j)[-1])


class GeminiHelper(unittest.TestCase):
    """Claude decides; it may hand long mechanical work to Gemini (Antigravity's agy) with clear limits."""

    def test_rules_only_when_agy_is_there(self):
        import chat
        self.assertEqual(chat.gemini_rules(''), '')
        r = chat.gemini_rules(r'C:\Users\x\.gemini\bin\agy.exe')
        self.assertIn('"C:/Users/x/.gemini/bin/agy.exe" -p', r)
        self.assertIn('--sandbox', r)
        self.assertIn('--model gemini-4-neon-medium', r)              # the fastest with the fewest tokens, measured
        self.assertNotIn('--mode auto', r)                       # not available on every account
        for must in ('You decide everything', 'NEVER hand it', 'credits', 'CHECK what it did'):
            self.assertIn(must, r)

    def test_fallback_when_gemini_is_used_up(self):
        import chat
        import machine
        text = ('Gemini Models\tWeekly Limit Remaining\t64%\t2026-12-13T20:49:01Z\n'
                'Gemini Models\tFive Hour Limit Remaining\t0%\t2026-12-07T01:49:01Z\n'
                'Claude and GPT models\tWeekly Limit Remaining\t100%\t1970-01-01T00:00:00Z\n')
        q = machine.agy_usage_parse(text)
        self.assertEqual(q, {'gemini': 0.0, 'reset': '2026-12-07T01:49:01Z'})            # the lowest Gemini limit counts
        r = chat.gemini_rules('C:/g/agy.exe', q)
        self.assertIn('used up until 2026-12-07T01:49:01Z', r)
        self.assertIn('do not call agy', r)
        self.assertNotIn('-p "<the whole task>"', r)
        ok = chat.gemini_rules('C:/g/agy.exe', machine.agy_usage_parse(text.replace('\t0%', '\t35%')))
        self.assertIn('-p "<the whole task>"', ok)
        self.assertIn('FALLBACK', ok)                                         # a limit reached during the turn
        self.assertIsNone(machine.agy_usage_parse('not the usage table'))
        self.assertIn('-p "<the whole task>"', chat.gemini_rules('C:/g/agy.exe', None))   # not known yet: offered

    def test_the_chat_command_carries_the_rules(self):
        import chat
        seen = {}

        class P:
            stdout, stderr, returncode = iter([]), iter([]), 0

            def __init__(self, cmd, **kw):
                seen['cmd'] = cmd

            def wait(self, *a):
                return 0

            def kill(self):
                pass
        with mock.patch.object(chat.machine, 'find_agy', lambda: 'C:/g/agy.exe'), mock.patch.object(chat.machine, 'agy_quota', lambda: None), \
                mock.patch.object(chat.subprocess, 'Popen', P):
            try:
                chat._claude('claude', 'hi', 'SYSTEM', {}, '.', None, None, {}, 5)
            except Exception:  # noqa: BLE001  the fake process gives no result; only the command matters
                pass
        system = seen['cmd'][seen['cmd'].index('--append-system-prompt') + 1]
        self.assertIn('GEMINI HELPER', system)
        self.assertIn('"C:/g/agy.exe" -p', system)


class WhatsNew(AppTest):
    """app/whatsnew.json: the tips of the versions newer than the one this computer last saw, shown once."""

    def setUp(self):
        super().setUp()
        if os.path.exists(server.SETTINGS):
            os.remove(server.SETTINGS)

    def test_the_shipped_file_is_valid_and_has_this_version(self):
        with open(os.path.join(os.path.dirname(server.__file__), 'whatsnew.json'), encoding='utf-8') as f:
            d = json.load(f)
        vs = [v['version'] for v in d['versions']]
        self.assertEqual(vs, sorted(vs, key=server.ver_key, reverse=True), 'newest first')
        with open(os.path.join(os.path.dirname(os.path.dirname(server.__file__)), 'VERSION'), encoding='utf-8') as f:
            self.assertIn(f.read().strip(), vs, 'every release adds its notes')
        for v in d['versions']:
            for t in v['tips']:
                self.assertTrue(t['title'] and t['text'])
                self.assertLessEqual(set(t), {'title', 'text', 'target', 'how'})

    def _file(self, versions):
        tmp = os.path.join(server.APP_DIR, 'res')
        os.makedirs(tmp, exist_ok=True)
        with open(os.path.join(tmp, 'whatsnew.json'), 'w', encoding='utf-8') as f:
            json.dump({'versions': versions}, f)
        return mock.patch.multiple(server, RES=tmp, VERSION='0.27.0')

    def test_only_the_versions_since_the_last_look_and_not_the_future(self):
        tip = [{'title': 'T', 'text': 'x', 'target': '#a', 'extra': 'dropped'}]
        vs = [{'version': v, 'tips': tip} for v in ('0.25.0', '0.26.0', '0.27.0', '0.28.0')] + [{'version': 'bad', 'tips': tip}, {'version': '0.26.5', 'tips': []}]
        with self._file(vs):
            p = server.whatsnew_public()
            self.assertEqual(p['seen'], server.WHATSNEW_BASE)
            self.assertEqual(p['unseen'], ['0.27.0', '0.26.0'])
            self.assertEqual([v['version'] for v in p['versions']], ['0.27.0', '0.26.0', '0.25.0'])
            self.assertNotIn('extra', p['versions'][0]['tips'][0])
            p = server.whatsnew_act({'action': 'seen'})
            self.assertEqual((p['seen'], p['unseen']), ('0.27.0', []))
            self.assertEqual(server.settings_get()['whatsnew_seen'], '0.27.0')
        with mock.patch.object(server, 'VERSION', '0.26.0'):
            server.whatsnew_act({'action': 'seen'})                 # an older app does not move it back
            self.assertEqual(server.settings_get()['whatsnew_seen'], '0.27.0')

    def test_a_missing_or_broken_file_shows_nothing(self):
        with mock.patch.object(server, 'RES', os.path.join(server.APP_DIR, 'nowhere')):
            self.assertEqual(server.whatsnew_public()['unseen'], [])
        tmp = os.path.join(server.APP_DIR, 'res')
        os.makedirs(tmp, exist_ok=True)
        with open(os.path.join(tmp, 'whatsnew.json'), 'w', encoding='utf-8') as f:
            f.write('{not json')
        with mock.patch.object(server, 'RES', tmp):
            self.assertEqual(server.whatsnew_public()['versions'], [])

    def test_the_exe_carries_the_file(self):
        with open(os.path.join(os.path.dirname(server.__file__), 'build_exe.ps1'), encoding='utf-8') as f:
            self.assertIn("'whatsnew.json');app", f.read())


class HiggsfieldSource(Clean):
    """The Higgsfield image an object was made from: prompt, settings and references kept in input/source; a new image
    from an edited prompt (paid, mocked here); using it goes through the usual paid card."""

    def _job(self):
        import uuid
        gid, self.ref = str(uuid.uuid4()), str(uuid.uuid4())
        j = make_job(higgsfield={'id': gid})
        os.makedirs(os.path.join(j['out_dir'], 'input'), exist_ok=True)
        self.fake = mock.Mock()
        self.fake.generation.return_value = {'prompt': 'grey primer, pink background', 'model': 'nano_banana_2',
                                             'params': {'aspect_ratio': '1:1', 'resolution': '2k'}, 'credits': 2,
                                             'refs': [{'id': self.ref, 'url': 'https://d1.cloudfront.net/%s.jpg' % self.ref, 'kind': 'media_input'}]}
        return j

    def test_kept_once_in_the_folder(self):
        j = self._job()
        with mock.patch.object(server, 'hf_api', lambda: self.fake), mock.patch.object(server, 'hf_fetch', lambda u: tiny_png()):
            src = server.hf_source_act(j, {'action': 'read'})
            server.hf_source_act(j, {'action': 'read'})
        self.assertEqual(self.fake.generation.call_count, 1)
        self.assertEqual((src['model'], src['params'], src['made']), ('nano_banana_2', {'aspect_ratio': '1:1', 'resolution': '2k'}, []))
        with open(os.path.join(j['out_dir'], 'input', 'source', 'prompt.txt'), encoding='utf-8') as f:
            self.assertEqual(f.read(), 'grey primer, pink background')
        self.assertTrue(os.path.isfile(os.path.join(j['out_dir'], src['refs'][0]['file'])))
        self.assertNotIn('url', json.dumps(j['hf_source']))                          # no links in the record
        with self.assertRaises(ValueError):
            server.hf_source_act(make_job(), {'action': 'read'})                     # not from Higgsfield

    def test_make_uses_the_same_model_settings_and_references(self):
        j = self._job()
        with mock.patch.object(server, 'hf_api', lambda: self.fake), mock.patch.object(server, 'hf_fetch', lambda u: tiny_png()), \
                mock.patch.object(server.higgsfield_mcp, 'connected', lambda: True), \
                mock.patch.object(server.higgsfield_mcp, 'estimate', lambda m, p: 2), \
                mock.patch.object(server.higgsfield_mcp, 'generate', return_value='job-1') as gen, \
                mock.patch.object(server.higgsfield_mcp, 'wait', lambda jid: 'https://d1.cloudfront.net/out.png'), \
                mock.patch.object(server, 'cost_add') as cost:
            self.assertEqual(server.hf_source_act(j, {'action': 'price'})['price'], 2)
            with self.assertRaises(ValueError):
                server.hf_source_act(j, {'action': 'make', 'prompt': '  '})
            src = server.hf_source_act(j, {'action': 'make', 'prompt': 'grey primer, taller cage'})
        gen.assert_called_once_with('nano_banana_2', {'aspect_ratio': '1:1', 'resolution': '2k'}, [self.ref], 'grey primer, taller cage')
        self.assertEqual(src['file'], 'input/source/made_1.png')
        self.assertTrue(os.path.isfile(os.path.join(j['out_dir'], 'input', 'source', 'made_1.png')))
        self.assertEqual(src['made'][0]['prompt'], 'grey primer, taller cage')
        cost.assert_called_once()
        self.assertEqual(server.HF_MAKING, set())

    def test_use_asks_with_the_usual_paid_card(self):
        j = self._job()
        with mock.patch.object(server, 'hf_api', lambda: self.fake), mock.patch.object(server, 'hf_fetch', lambda u: tiny_png()):
            server.hf_source_keep(j)
        made = os.path.join(j['out_dir'], 'input', 'source', 'made_1.png')
        with open(made, 'wb') as f:
            f.write(tiny_png())
        with self.assertRaises(ValueError):                                          # only images made here
            server.hf_source_act(j, {'action': 'use', 'how': 'revise', 'file': 'input/source/prompt.txt'})
        server.hf_source_act(j, {'action': 'use', 'how': 'revise', 'file': 'input/source/made_1.png'})
        card = [m for m in j['chat'] if m.get('role') == 'confirm'][-1]
        self.assertEqual((card['action']['type'], card['action']['params']['image'], card['state']),
                         ('regenerate', 'input/source/made_1.png', 'pending'))
        with self.assertRaises(ValueError):
            server.hf_source_act(j, {'action': 'use', 'how': 'new', 'file': 'input/source/made_1.png', 'name': 'bad name'})
        server.hf_source_act(j, {'action': 'use', 'how': 'new', 'file': 'input/source/made_1.png', 'name': 'obj_tall'})
        card = [m for m in j['chat'] if m.get('role') == 'confirm'][-1]
        self.assertEqual((card['action']['type'], card['action']['params']['name']), ('new_object', 'obj_tall'))

    def test_the_client_keeps_the_settings_and_sends_every_reference(self):
        import higgsfield_mcp
        import uuid
        gid = str(uuid.uuid4())
        resp = {'items': [{'id': gid, 'model': 'nano_banana_2', 'payment': {'credits': 2},
                           'params': {'prompt': 'p', 'aspect_ratio': '1:1', 'resolution': '2k', 'width': 2048, 'input_images': []}}]}
        with mock.patch.object(higgsfield_mcp, 'call', lambda tool, args: resp):
            g = higgsfield_mcp.generation(gid)
        self.assertEqual((g['params'], g['credits']), ({'aspect_ratio': '1:1', 'resolution': '2k'}, 2))
        sent = []
        with mock.patch.object(higgsfield_mcp, 'call_write', lambda t, a: sent.append(a) or {'results': [{'id': gid}]}):
            higgsfield_mcp.generate('m', {'resolution': '2k'}, ['a', 'b'], 'p')
            higgsfield_mcp.generate('m', {}, [], 'p')
            higgsfield_mcp.generate('m', {}, 'one', 'p')
        self.assertEqual([len(x['params'].get('medias', [])) for x in sent], [2, 0, 1])


class HiggsfieldInTheChat(Clean):
    """The object's Claude edits the Higgsfield prompt (action hf_image): a card with the prompt and price; after the OK
    the image is made and shown in the chat with remake / new object."""

    _job = HiggsfieldSource._job

    def test_claude_sees_the_kept_source_and_knows_the_action(self):
        import chat
        j = self._job()
        self.assertIsNone(chat.hf_state(j))                                      # not kept yet: nothing to show
        with mock.patch.object(server, 'hf_api', lambda: self.fake), mock.patch.object(server, 'hf_fetch', lambda u: tiny_png()):
            server.hf_source_keep(j)
        st = chat.hf_state(j)
        self.assertEqual((st['model'], st['prompt'], st['references']), ('nano_banana_2', 'grey primer, pink background', 1))
        self.assertIn('hf_image', chat.ACTIONS)
        self.assertNotIn('hf_image', chat.PAID)                                  # not a Tripo job
        self.assertIn('"higgsfield_source"', chat.state_block(j, {}))

    def test_the_action_puts_a_card_and_nothing_is_paid_before_the_ok(self):
        j = self._job()
        with mock.patch.object(server, 'hf_api', lambda: self.fake), mock.patch.object(server, 'hf_fetch', lambda u: tiny_png()):
            server.hf_source_keep(j)
        with mock.patch.object(server.higgsfield_mcp, 'connected', lambda: True), \
                mock.patch.object(server.higgsfield_mcp, 'estimate', lambda m, p: 2), \
                mock.patch.object(server.higgsfield_mcp, 'generate') as gen:
            server.apply_actions(j, [{'type': 'hf_image', 'params': {'prompt': 'grey primer, taller cage'}}])
            server.apply_actions(j, [{'type': 'hf_image', 'params': {'prompt': 'grey primer, shorter cage'}}])
        gen.assert_not_called()
        cards = [m for m in j['chat'] if m.get('role') == 'confirm']
        self.assertEqual([c['state'] for c in cards], ['declined', 'pending'])    # the older card is replaced
        self.assertEqual(cards[-1]['action']['params'], {'prompt': 'grey primer, shorter cage', 'price': 2})
        k = make_job()                                                           # not from Higgsfield
        server.apply_actions(k, [{'type': 'hf_image', 'params': {'prompt': 'x'}}])
        self.assertFalse([m for m in k['chat'] if m.get('role') == 'confirm'])

    def test_after_the_ok_the_image_is_shown_with_what_to_do_with_it(self):
        j = self._job()
        with mock.patch.object(server, 'hf_api', lambda: self.fake), mock.patch.object(server, 'hf_fetch', lambda u: tiny_png()), \
                mock.patch.object(server.higgsfield_mcp, 'connected', lambda: True), \
                mock.patch.object(server.higgsfield_mcp, 'estimate', lambda m, p: 2), \
                mock.patch.object(server.higgsfield_mcp, 'generate', return_value='job-1'), \
                mock.patch.object(server.higgsfield_mcp, 'wait', lambda jid: 'https://d1.cloudfront.net/out.png'), \
                mock.patch.object(server, 'cost_add'):
            server.hf_image_run(j, 'grey primer, taller cage')
        m = j['chat'][-1]
        self.assertEqual((m['role'], m['image'], m['prompt']), ('hfimage', 'input/source/made_1.png', 'grey primer, taller cage'))
        with mock.patch.object(server.higgsfield_mcp, 'connected', lambda: False):
            server.hf_image_run(j, 'again')                                       # a failure is said, never retried
        self.assertIn('was not made', j['chat'][-1]['text'])


class NotesPlan(Clean):
    """App notes -> Claude's plan (read-only, mocked here) -> approve / skip / comment per item -> the approved text."""

    def setUp(self):
        super().setUp()
        import notes_plan
        self.np = notes_plan
        for f in (server.app_notes_path(), notes_plan.plan_file(server.app_notes_path())):
            if os.path.exists(f):
                os.remove(f)
        server.PLAN_STATE.update(busy=False, step='', error='')
        a = server.app_notes_change({'action': 'add', 'text': 'Logs tab is cut off', 'kind': 'bug'})['notes'][-1]
        b = server.app_notes_change({'action': 'add', 'text': 'Grunge sliders', 'kind': 'idea'})['notes'][-1]
        server.app_notes_change({'action': 'done', 'id': b['id'], 'done': True})
        c = server.app_notes_change({'action': 'add', 'text': 'ID map', 'kind': 'idea'})['notes'][-1]
        self.a, self.b, self.c = a['id'], b['id'], c['id']

    def _answer(self):
        return {'summary': 'Two items.', 'skipped': [{'note': self.c, 'reason': 'unclear'}, {'note': 'ghost', 'reason': 'x'}],
                'items': [{'title': 'Fix the Logs tab', 'what': 'Let it scroll.', 'why': 'Lines are lost.', 'kind': 'bug',
                           'size': 'small', 'notes': [self.a, 'ghost', self.b], 'questions': []},
                          {'title': '', 'what': 'dropped', 'why': '', 'kind': 'idea', 'size': 'huge', 'notes': [], 'questions': []},
                          {'title': 'ID map', 'what': 'Colour per material.', 'why': '', 'kind': 'idea', 'size': 'huge',
                           'notes': [self.c], 'questions': ['From which mesh parts?']}]}

    def test_claude_plans_read_only_from_the_open_notes(self):
        seen = {}

        def fake(exe, msg, system, schema, cwd, session, on_progress, opts, timeout_s):
            seen.update(msg=msg, opts=opts, schema=schema)
            return self._answer(), None, {}
        with mock.patch.object(server.tripo_agent, 'find_claude', lambda: 'claude.exe'), \
                mock.patch.object(server.chat, '_claude', fake), \
                mock.patch.object(server.threading, 'Thread', lambda target, args, daemon: mock.Mock(start=lambda: target(*args))):
            r = server.app_notes_change({'action': 'plan'})
        self.assertIn('Logs tab is cut off', seen['msg'])
        self.assertNotIn('Grunge sliders', seen['msg'])                              # done notes are not planned
        for t in ('Edit', 'Write', 'Bash', 'PowerShell'):
            self.assertIn(t, seen['opts']['disallow'])                              # it reads, nothing else
        p = r['plan']
        self.assertEqual([i['title'] for i in p['items']], ['Fix the Logs tab', 'ID map'])
        self.assertEqual(p['items'][0]['notes'], [self.a])                         # unknown and done notes dropped
        self.assertEqual(p['items'][1]['size'], 'medium')
        self.assertEqual([x['note'] for x in p['skipped']], [self.c])
        self.assertEqual({i['decision'] for i in p['items']}, {'open'})
        self.assertFalse(r['busy'])

    def test_decisions_comments_and_the_approved_text(self):
        plan = self.np.clean(self._answer(), [n for n in server.app_notes(force=True) if not n['done']], 'PC-A / me')
        self.np.save_new(self.np.plan_file(server.app_notes_path()), plan)
        i1, i2 = plan['items'][0]['id'], plan['items'][1]['id']
        self.assertEqual(server.app_notes_change({'action': 'plan_text'})['text'], '')
        server.app_notes_change({'action': 'plan_decide', 'item': i1, 'decision': 'approved', 'comment': 'also the Log font'})
        r = server.app_notes_change({'action': 'plan_decide', 'item': i2, 'decision': 'skipped'})
        self.assertEqual([i['decision'] for i in r['plan']['items']], ['approved', 'skipped'])
        t = server.app_notes_change({'action': 'plan_text'})['text']
        self.assertIn('1. Fix the Logs tab [bug, small]', t)
        self.assertIn('Team: also the Log font', t)
        self.assertIn('Note: Logs tab is cut off', t)
        self.assertNotIn('ID map', t)
        with self.assertRaises(ValueError):
            server.app_notes_change({'action': 'plan_decide', 'item': i1, 'decision': 'maybe'})
        with self.assertRaises(ValueError):
            server.app_notes_change({'action': 'plan_decide', 'item': 'gone', 'decision': 'approved'})

    def test_a_failed_plan_keeps_the_old_one_and_says_why(self):
        def boom(*a, **k):
            raise RuntimeError('Claude did not reply')
        with mock.patch.object(server.tripo_agent, 'find_claude', lambda: 'claude.exe'), \
                mock.patch.object(server.chat, '_claude', boom), \
                mock.patch.object(server.threading, 'Thread', lambda target, args, daemon: mock.Mock(start=lambda: target(*args))):
            r = server.app_notes_change({'action': 'plan'})
        self.assertIsNone(r['plan'])
        self.assertIn('did not reply', r['error'])
        for n in server.app_notes(force=True):
            server.app_notes_change({'action': 'done', 'id': n['id'], 'done': True})
        with self.assertRaises(ValueError):
            server.app_notes_change({'action': 'plan'})                              # nothing open to plan


class CleanLooks(Clean):
    """The clean image's looks (white / clay render on pink), each prompt editable and kept; a redraw becomes the
    object's Higgsfield source so its prompt can be edited later."""

    def setUp(self):
        super().setUp()
        server.settings_set(clean_prompts={})

    def test_three_looks_from_the_prompt_files_and_the_edit_is_kept(self):
        ls = {x['id']: x for x in server.clean_looks()}
        self.assertEqual(set(ls), {'white', 'clay', 'flatten'})
        self.assertIn('pale pink', ls['clay']['prompt'])
        self.assertIn('white background', ls['white']['prompt'])
        self.assertIn('Flat modular parts sheet', ls['flatten']['default'])
        self.assertIn('oxidized silver', ls['flatten']['default'].lower())
        clay_flat = server.flatten_prompt_material(ls['flatten']['default'], 'clay')
        self.assertIn('white background', clay_flat.lower())
        self.assertNotIn('oxidized silver', clay_flat.lower())
        self.assertIn('light grey primer', clay_flat.lower())
        self.assertNotIn('pale pink', clay_flat.lower())
        self.assertEqual(server.flatten_prompt_material(clay_flat, 'silver'), ls['flatten']['default'])
        server.clean_image({'action': 'prompt', 'look': 'clay', 'prompt': 'grey clay, pink, taller'})
        self.assertEqual(server.clean_prompt('clay'), 'grey clay, pink, taller')
        self.assertEqual(server.clean_prompt('white'), ls['white']['default'])        # the other look is untouched
        server.clean_image({'action': 'prompt', 'look': 'clay', 'prompt': ''})          # reset
        self.assertEqual(server.clean_prompt('clay'), ls['clay']['default'])
        self.assertNotIn('clay', server.settings_get()['clean_prompts'])
        with self.assertRaises(ValueError):
            server.clean_image({'action': 'prompt', 'look': 'neon', 'prompt': 'x'})
        with mock.patch.object(server.higgsfield_mcp, 'connected', lambda: False):
            self.assertEqual([x['id'] for x in server.clean_image({'action': 'looks'})['looks']], ['white', 'clay', 'flatten'])

    def test_make_sends_the_look_s_edited_prompt(self):
        import uuid
        jid = str(uuid.uuid4())
        with mock.patch.object(server.higgsfield_mcp, 'connected', lambda: True), \
                mock.patch.object(server.higgsfield_mcp, 'estimate', lambda m, p: 2), \
                mock.patch.object(server.higgsfield_mcp, 'upload_image', lambda data, ext: 'media-1'), \
                mock.patch.object(server.higgsfield_mcp, 'generate', return_value=jid) as gen, \
                mock.patch.object(server.higgsfield_mcp, 'wait', lambda j: 'https://d1.cloudfront.net/out.png'), \
                mock.patch.object(server, 'hf_fetch', lambda u: tiny_png()):
            r = server.clean_image({'action': 'make', 'model': 'nano_banana_2', 'look': 'clay', 'prompt': 'my clay prompt',
                                    'image': 'data:image/png;base64,' + base64.b64encode(tiny_png()).decode()})
            self.assertEqual(gen.call_args[0][3], 'my clay prompt')
            self.assertEqual((r['look'], r['job']), ('clay', jid))
            self.assertIn('clay render', r['label'])
            self.assertEqual(server.clean_prompt('clay'), 'my clay prompt')             # kept for next time
            server.clean_image({'action': 'make', 'model': 'nano_banana_2',
                                'image': 'data:image/png;base64,' + base64.b64encode(tiny_png()).decode()})
            self.assertEqual(gen.call_args[0][3], server.clean_prompt('white'))        # no look: the white one
            p = server.clean_image({'action': 'price'})
            self.assertEqual([x['id'] for x in p['looks']], ['white', 'clay', 'flatten'])

    def test_a_redraw_becomes_the_object_s_higgsfield_source(self):
        import uuid
        jid = str(uuid.uuid4())
        img = 'data:image/png;base64,' + base64.b64encode(tiny_png()).decode()
        with mock.patch.object(server, 'cost_add'), mock.patch.object(server.higgsfield_mcp, 'connected', lambda: False):
            j = server.new_job({'mode': 'tripo', 'name': 'claytest', 'image': img, 'provider': 'tripo',
                                'clean': {'model': 'nano_banana_2', 'label': 'Nano Banana 2 · clay render', 'job': jid, 'look': 'clay', 'credits': 2}})
            k = server.new_job({'mode': 'tripo', 'name': 'bentest', 'image': img, 'provider': 'tripo',
                                'clean': {'model': 'ben2', 'label': 'BEN2', 'job': None}})
        self.assertEqual(j['higgsfield'], {'id': jid})
        self.assertEqual(j['clean_image']['look'], 'clay')
        self.assertNotIn('higgsfield', k)                                             # a free cut-out has no prompt


class NotesEdit(Clean):
    """App notes: editing multi-line text and changing kind (Bug / Idea / Note), and adding from chat shortcuts."""

    def setUp(self):
        super().setUp()
        if os.path.exists(server.app_notes_path()):
            os.remove(server.app_notes_path())

    def test_edit_saves_new_kind_and_multiline_text(self):
        n = server.app_notes_change({'action': 'add', 'text': 'First line', 'kind': 'bug'})['notes'][-1]
        self.assertEqual(n['kind'], 'bug')
        r = server.app_notes_change({'action': 'edit', 'id': n['id'], 'text': 'Line one\nLine two', 'kind': 'idea'})
        ed = r['notes'][-1]
        self.assertEqual((ed['text'], ed['kind']), ('Line one\nLine two', 'idea'))
        self.assertTrue(ed.get('edited'))
        # persisted on disk and survives re-read; invalid or missing kind keeps the current one
        server.app_notes_change({'action': 'edit', 'id': n['id'], 'text': 'Still an idea', 'kind': 'unknown'})
        saved = server.app_notes(force=True)[-1]
        self.assertEqual((saved['text'], saved['kind']), ('Still an idea', 'idea'))
        with self.assertRaises(ValueError):
            server.app_notes_change({'action': 'edit', 'id': n['id'], 'text': '   ', 'kind': 'note'})

    def test_chat_shortcut_add_kinds(self):
        for kind, text in (('bug', 'Crash on save (from compass1)'), ('idea', 'Add grid'), ('note', 'Check scale')):
            n = server.app_notes_change({'action': 'add', 'text': text, 'kind': kind})['notes'][-1]
            self.assertEqual((n['kind'], n['text']), (kind, text))
        with self.assertRaises(ValueError):
            server.app_notes_change({'action': 'add', 'text': '  ', 'kind': 'bug'})


class WindowResize(unittest.TestCase):
    """Edge and corner resizing in app/winctl.py with a mocked pywebview window (no real window needed)."""

    def _api(self, x=200, y=100, width=1000, height=700, min_size=(900, 620), maximized=False):
        import winctl

        class FakeWin:
            def __init__(self):
                self.x, self.y, self.width, self.height = x, y, width, height
                self.min_size, self.maximized = min_size, maximized
                self.moves, self.resizes = [], []

            def move(self, nx, ny):
                self.moves.append((nx, ny))
                self.x, self.y = nx, ny

            def resize(self, nw, nh):
                self.resizes.append((nw, nh))
                self.width, self.height = nw, nh

        win = FakeWin()
        api = winctl.WindowApi()
        api._win = lambda: win
        return api, win

    def test_left_edge_keeps_right_edge_and_stops_at_minimum(self):
        api, win = self._api(x=200, y=100, width=1000, height=700)
        self.assertEqual(api.win_bounds(), [200, 100, 1000, 700])
        api.win_set_bounds(250, 100, 950, 700, 'w')                                  # normal shrink: right edge stays 1200
        self.assertEqual((win.x, win.width), (250, 950))
        api.win_set_bounds(450, 100, 750, 700, 'w')                                  # past min 900: stops at x=300, w=900
        self.assertEqual((win.x, win.width), (300, 900))
        win.moves.clear(); win.resizes.clear()
        api.win_set_bounds(360, 100, 840, 700, 'w')                                  # already at min: neither moves nor shrinks
        self.assertEqual((win.x, win.width, win.moves, win.resizes), (300, 900, [], []))

    def test_top_left_corner_and_bottom_right_corner(self):
        api, win = self._api(x=200, y=100, width=950, height=650)
        api.win_set_bounds(300, 200, 850, 550, 'nw')                                 # bottom-right stays (1150, 750)
        self.assertEqual((win.x, win.y, win.width, win.height), (250, 130, 900, 620))
        win.moves.clear(); win.resizes.clear()
        api.win_set_bounds(250, 130, 800, 500, 'se')                                 # already at min: no move, no shrink
        self.assertEqual((win.moves, win.resizes), ([], []))
        api.win_set_bounds(250, 130, 1100, 720, 'se')                                # grow from bottom-right: no move
        self.assertEqual((win.moves, win.resizes), ([], [(1100, 720)]))

    def test_ignored_while_maximised(self):
        api, win = self._api(maximized=True)
        api.win_set_bounds(250, 150, 950, 650, 'nw')
        self.assertEqual((win.moves, win.resizes), ([], []))


class Rename(Clean):
    """Renaming an object in place: folder, files, records and job dict; Prism links stay when already published."""

    def test_rename_finished_object(self):
        j = finished(make_job(prism_asset='Props/Nav/obj'))
        old_dir = j['out_dir']
        # extra files in shots/, parts/, chat/, material json with paths, and extra job fields
        for rel in ('shots/obj_sheet.jpg', 'parts/obj_trim.glb', 'chat/obj_notes.md', 'input/obj_texture1.png'):
            p = os.path.join(old_dir, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, 'wb') as f:
                f.write(b'x')
        with open(os.path.join(old_dir, 'substance', 'material', 'obj_auto.json'), 'w', encoding='utf-8') as f:
            json.dump({'name': 'obj', 'low': os.path.join(old_dir, 'obj_low.fbx'), 'values': {'oxide_amount': 0.4}}, f)
        j['texture_image'] = 'input/obj_texture1.png'
        j['files'] = {'low': 'obj_low.fbx', 'sheet': 'shots/obj_sheet.jpg'}
        j['hf_source'] = {'model': 'nano_banana_2', 'refs': [{'id': '1', 'file': 'input/source/ref_1.png'}],
                          'made': [{'file': 'input/source/obj_made.png', 'prompt': 'p'}]}
        r = server.rename_job(j, 'lantern')
        self.assertTrue(r['ok'])
        new_dir = j['out_dir']
        self.assertFalse(os.path.exists(old_dir))
        self.assertTrue(os.path.isdir(new_dir))
        self.assertEqual(os.path.basename(new_dir), 'lantern_%s_tripo' % j['id'])
        for p in ('lantern_low.fbx', 'substance/lantern_AO.png', 'input/lantern.png', 'source/lantern_high_src.glb',
                  'shots/lantern_sheet.jpg', 'parts/lantern_trim.glb', 'parts/glass.glb', 'chat/lantern_notes.md',
                  'input/lantern_texture1.png', 'versions/store/abc.png'):
            self.assertTrue(os.path.isfile(os.path.join(new_dir, p)), p)
        with open(os.path.join(new_dir, 'pair.json'), encoding='utf-8') as f:
            pair = json.load(f)
        self.assertEqual((pair['low_fbx'], pair['name'], pair['note']),
                         (os.path.join(new_dir, 'lantern_low.fbx'), 'lantern', 'objective words stay'))
        with open(os.path.join(new_dir, 'substance', 'material', 'lantern_auto.json'), encoding='utf-8') as f:
            mat = json.load(f)
        self.assertEqual((mat['name'], mat['low']), ('lantern', os.path.join(new_dir, 'lantern_low.fbx')))
        self.assertEqual(j['name'], 'lantern')
        self.assertEqual(j['image'], 'input/lantern.png')
        self.assertEqual(j['texture_image'], 'input/lantern_texture1.png')
        self.assertEqual(j['files'], {'low': 'lantern_low.fbx', 'sheet': 'shots/lantern_sheet.jpg'})
        self.assertEqual(j['hf_source']['made'][0]['file'], 'input/source/lantern_made.png')
        self.assertEqual(j['summary']['files']['low'], os.path.join(new_dir, 'lantern_low.fbx'))
        self.assertEqual(j['prism_asset'], 'Props/Nav/lantern')
        self.assertIn('Renamed from obj to lantern', j['log'][-1])
        self.assertEqual(self.notes(j)[-1], 'Renamed from obj to lantern')

    def test_prism_kept_when_published_and_updated_when_not(self):
        pub = finished(make_job(name='compass', prism_asset='Props/Nav/compass',
                                prism={'asset_path': 'Props/Nav/compass', 'product': 'compass_model', 'version': 'v0001'},
                                prism_defaults={'asset_path': 'Props/Nav/compass', 'product': 'compass_model'}))
        server.rename_job(pub, 'brass_compass')
        self.assertEqual(pub['name'], 'brass_compass')
        self.assertEqual(pub['prism_asset'], 'Props/Nav/compass')
        self.assertEqual(pub['prism']['asset_path'], 'Props/Nav/compass')
        self.assertEqual(pub['prism']['product'], 'compass_model')
        self.assertEqual(pub['prism_defaults'], {'asset_path': 'Props/Nav/compass', 'product': 'compass_model'})
        unpub = finished(make_job(name='bell', prism_asset='Props/Nav/bell',
                                  prism_defaults={'asset_path': 'Props/Nav/bell', 'product': 'bell_model'}))
        server.rename_job(unpub, 'ship_bell')
        self.assertEqual(unpub['prism_asset'], 'Props/Nav/ship_bell')
        self.assertEqual(unpub['prism_defaults'], {'asset_path': 'Props/Nav/ship_bell', 'product': 'ship_bell_model'})

    def test_refused(self):
        j = finished(make_job(name='obj'))
        other = finished(make_job(name='Taken'))
        for bad in ('', 'bad name', 'a' * 61, 'obj', 'taken', 'TAKEN'):
            with self.assertRaises(ValueError, msg=bad):
                server.rename_job(j, bad)
        for st in ('queued', 'tripo', 'pipeline'):
            busy = finished(make_job(name='busy_' + st, status=st))
            with self.assertRaises(ValueError, msg=st):
                server.rename_job(busy, 'new_' + st)
        away_j = finished(make_job(name='remote_obj', home='OTHER-PC / alice'))
        with self.assertRaises(ValueError):
            server.rename_job(away_j, 'local_obj')
        target = variants.rename_dir(j['out_dir'], 'obj', 'collide')
        os.makedirs(target, exist_ok=True)
        with self.assertRaises(ValueError):
            server.rename_job(j, 'collide')
        # if moving the folder fails (e.g. a file open in another program on Windows), nothing is changed
        old_dir = j['out_dir']
        with mock.patch.object(variants.os, 'rename', side_effect=PermissionError('file in use')):
            with self.assertRaises(ValueError) as ctx:
                server.rename_job(j, 'locked_name')
        self.assertIn('open in another program', str(ctx.exception))
        self.assertEqual((j['name'], j['out_dir']), ('obj', old_dir))
        self.assertTrue(os.path.isdir(old_dir))
        self.assertEqual(other['name'], 'Taken')


    def test_pieces_calls_claude_read_only_and_cleans_up_temp_image(self):
        import re as _re
        seen = {}
        reply = 'Pieces of this object (exactly 3): 1. the frame (front view), 2. the crest (front view), 3. one foot (front view).'

        def fake(exe, msg, system, schema, cwd, session, on_progress, opts, timeout_s):
            m = _re.search(r'Read the image file at ([^\n]+) first', msg)
            seen['path'] = m.group(1) if m else ''
            seen['exists_during'] = bool(seen['path'] and os.path.isfile(seen['path']))
            seen['opts'] = opts
            seen['schema'] = schema
            return {'line': reply}, None, {}

        img = 'data:image/png;base64,' + base64.b64encode(tiny_png()).decode()
        with mock.patch.object(server.tripo_agent, 'find_claude', lambda: 'claude.exe'), \
                mock.patch.object(server.chat, '_claude', fake):
            r = server.clean_image({'action': 'pieces', 'image': img})
        self.assertEqual(r, {'line': reply})
        self.assertTrue(seen['exists_during'])
        self.assertFalse(os.path.exists(seen['path']))                                # temp file removed after
        for t in ('Edit', 'Write', 'NotebookEdit', 'Bash', 'PowerShell', 'Agent', 'Task'):
            self.assertIn(t, seen['opts']['disallow'])
        self.assertIn('line', seen['schema']['properties'])

        def bad(*a, **k):
            return {'line': 'Here are three pieces: frame, crest, foot.'}, None, {}

        with mock.patch.object(server.tripo_agent, 'find_claude', lambda: 'claude.exe'), \
                mock.patch.object(server.chat, '_claude', bad):
            with self.assertRaisesRegex(ValueError, 'Pieces of this object'):
                server.clean_image({'action': 'pieces', 'image': img})

    def test_pieces_job_file_stays_inside_object_folder(self):
        j = finished(make_job())
        # write a real PNG into the object's input folder and an outside file next to it
        with open(os.path.join(j['out_dir'], j['image']), 'wb') as f:
            f.write(tiny_png())
        outside = os.path.join(os.path.dirname(j['out_dir']), 'escape.png')
        with open(outside, 'wb') as f:
            f.write(tiny_png())
        reply = 'Pieces of this object (exactly 2): 1. the body (front view), 2. the lid (unrolled).'
        with mock.patch.object(server.tripo_agent, 'find_claude', lambda: 'claude.exe'), \
                mock.patch.object(server.chat, '_claude', lambda *a, **k: ({'line': reply}, None, {})):
            self.assertEqual(server.clean_image({'action': 'pieces', 'job': j['id'], 'file': j['image']}), {'line': reply})
            with self.assertRaises(ValueError):
                server.clean_image({'action': 'pieces', 'job': j['id'], 'file': '../escape.png'})


def _rsa_test_key(bits=1024):
    """A throwaway RSA key for signing test tokens (standard library only)."""
    import random
    rnd = random.Random(7)

    def prime(b):
        while True:
            c = rnd.getrandbits(b) | (1 << (b - 1)) | 1
            if all(c % q for q in (3, 5, 7, 11, 13, 17, 19, 23, 29)) and all(
                    pow(a, c - 1, c) == 1 for a in (2, 3, 5, 7, 11, 13, 17, 19, 23)):
                return c
    e = 65537
    while True:
        p, q = prime(bits // 2), prime(bits // 2)
        phi = (p - 1) * (q - 1)
        if p != q and phi % e:
            return p * q, e, pow(e, -1, phi)


class Companion(Clean):
    """Companion mode (app/remote.py): through the tunnel only Cloudflare Access + a paired device + follow-and-approve
    calls get in; the PC's own token never works through the tunnel; pairing codes are one-time and limited."""

    @classmethod
    def setUpClass(cls):
        import http.client  # noqa: F401
        import threading
        from http.server import ThreadingHTTPServer
        cls.srv = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        super().setUp()
        import remote
        self.remote = remote
        server.settings_set(companion={'on': True, 'host': 'pc1.example.com', 'team': 'mteam', 'aud': 'a' * 64})
        if not hasattr(Companion, 'KEY'):
            Companion.KEY = _rsa_test_key()
        n, e, _ = Companion.KEY
        remote.CERTS.clear()
        self._certs = mock.patch.object(remote, 'fetch_certs', lambda team: {'k1': (n, e)} if team == 'mteam' else {})
        self._certs.start()
        if os.path.exists(server.devices_path()):
            os.remove(server.devices_path())
        remote.PAIR.update(code=None, until=0, tries=0)
        self.j = make_job()

    def tearDown(self):
        self._certs.stop()
        server.settings_set(companion={})
        super().tearDown()

    def jwt(self, **over):
        """A token signed the way Cloudflare Access signs it (RS256), for the test key."""
        import time as _t
        n, e, d = Companion.KEY
        enc = lambda o: base64.urlsafe_b64encode(json.dumps(o).encode()).rstrip(b'=').decode()   # noqa: E731
        claims = dict({'aud': ['a' * 64], 'iss': 'https://mteam.cloudflareaccess.com', 'exp': _t.time() + 600,
                       'email': 'someone@example.com'}, **over)
        h, p = enc({'alg': 'RS256', 'kid': over.pop('kid', 'k1') if 'kid' in over else 'k1'}), enc(claims)
        import hashlib as _h
        k = (n.bit_length() + 7) // 8
        t = self.remote.SHA256_INFO + _h.sha256((h + '.' + p).encode()).digest()
        em = b'\x00\x01' + b'\xff' * (k - len(t) - 3) + b'\x00' + t
        sig = pow(int.from_bytes(em, 'big'), d, n).to_bytes(k, 'big')
        return h + '.' + p + '.' + base64.urlsafe_b64encode(sig).rstrip(b'=').decode()

    def req(self, method, path, body=None, headers=None, far=True, access=True, cookie=None):
        import http.client
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=15)
        h = {'Host': 'pc1.example.com' if far else '127.0.0.1:%d' % self.port}
        if far and access:
            h['Cf-Access-Jwt-Assertion'] = access if isinstance(access, str) else self.jwt()
        if cookie:
            h['Cookie'] = '%s=%s' % (self.remote.COOKIE, cookie)
        h.update(headers or {})
        data = json.dumps(body).encode('utf-8') if body is not None else None
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        raw = r.read()
        try:
            return r.status, json.loads(raw), dict(r.getheaders())
        except ValueError:
            return r.status, raw.decode('utf-8', 'replace'), dict(r.getheaders())

    def pair(self):
        code = self.remote.pair_start()['code']
        st, body, hd = self.req('POST', '/api/pair', {'code': code, 'name': 'iPad'})
        self.assertEqual(st, 200, body)
        ck = hd.get('Set-Cookie', '')
        self.assertIn('HttpOnly', ck)
        self.assertIn('Secure', ck)
        return ck.split(';')[0].split('=', 1)[1]

    def test_without_access_or_pairing_nothing_but_the_pair_page(self):
        self.assertEqual(self.req('GET', '/api/state', access=False)[0], 403)            # no Cloudflare Access
        st, body, _ = self.req('GET', '/')
        self.assertEqual(st, 200)
        self.assertIn('Pair this device', body)
        self.assertEqual(self.req('GET', '/api/state')[0], 403)                          # not paired
        st, _, _ = self.req('GET', '/api/state', headers={'X-Token': server.TOKEN})       # the PC's token is not a key here
        self.assertEqual(st, 403)
        self.assertEqual(self.req('GET', '/api/state', cookie='x' * 64)[0], 403)         # a made-up key

    def test_a_paired_device_may_follow_and_approve_only(self):
        key = self.pair()
        st, body, _ = self.req('GET', '/api/state', cookie=key)
        self.assertEqual(st, 200)
        self.assertTrue(body['companion']['remote'])
        st, page, _ = self.req('GET', '/', cookie=key)
        self.assertIn('window.MP_REMOTE = true', page)
        self.assertNotIn(server.TOKEN, page)                                             # the PC's token never leaves
        for path, b in (('/api/jobs', {'mode': 'tripo'}), ('/api/setup', {'id': 'x'}), ('/api/update', {}),
                        ('/api/jobs/%s/delete' % self.j['id'], {}), ('/api/jobs/%s/open' % self.j['id'], {}),
                        ('/api/companion', {'action': 'pair'}), ('/api/jobs/%s/rename' % self.j['id'], {'name': 'x'})):
            self.assertEqual(self.req('POST', path, b, cookie=key)[0], 403, path)
        self.assertNotEqual(self.req('POST', '/api/jobs/%s/confirm' % self.j['id'], {'msg_id': 'none', 'accept': False}, cookie=key)[0], 403)
        devs = self.remote.load(server.devices_path())
        self.assertEqual(len(devs), 1)
        self.assertNotIn(key, json.dumps(devs))                                          # only the hash is kept
        server.companion_act({'action': 'remove', 'id': devs[0]['id']})
        self.assertEqual(self.req('GET', '/api/state', cookie=key)[0], 403)              # removed: locked out

    def test_android_can_install_it(self):
        st, m, hd = self.req('GET', '/manifest.json')
        self.assertEqual(st, 200)
        self.assertIn('manifest', hd.get('Content-Type', ''))
        self.assertEqual((m['display'], m['start_url'], m['scope']), ('fullscreen', '/', '/'))
        self.assertEqual(m['display_override'], ['fullscreen', 'standalone'])
        sizes = {(i['sizes'], i['purpose']) for i in m['icons']}
        self.assertTrue({('192x192', 'any'), ('512x512', 'any'), ('512x512', 'maskable')} <= sizes)
        self.assertTrue(all(i['src'].startswith('data:image/png;base64,') for i in m['icons']))   # no fetch of its own
        st, sw, _ = self.req('GET', '/sw.js')
        self.assertEqual(st, 200)
        self.assertIn("addEventListener('fetch'", sw)
        key = self.pair()
        st, page, _ = self.req('GET', '/', cookie=key)
        self.assertIn('rel="manifest" href="/manifest.json" crossorigin="use-credentials"', page)
        self.assertEqual(self.req('GET', '/manifest.json', access=False)[0], 403)        # still behind Access

    def test_a_new_pc_gets_the_team_s_access_settings_from_the_drive(self):
        import tempfile
        drive = tempfile.mkdtemp(dir=server.APP_DIR)
        with mock.patch.dict(server.SHARE, {'on': True, 'dir': drive}):
            server.settings_set(companion={})
            server.companion_act({'action': 'set', 'host': 'mp1.example.com', 'team': 'mteam', 'aud': 'a' * 64,
                                  'token': 'eyJ' + 'b' * 60, 'on': False})
            with open(os.path.join(drive, 'companion_team.json'), encoding='utf-8') as f:
                shared_text = f.read()
            self.assertIn('mteam', shared_text)
            self.assertNotIn('eyJ' + 'b' * 60, shared_text)                     # never the tunnel token
            with open(os.path.join(drive, 'companion_pcs.json'), 'w', encoding='utf-8') as f:
                json.dump({'pcs': [{'machine': 'PC-A', 'host': 'mp1.example.com', 't': 0}]}, f)
            server.settings_set(companion={})                                    # another PC: nothing of its own
            c = server.companion_settings()
            self.assertEqual((c['team'], c['aud'], c['team_from_drive']), ('mteam', 'a' * 64, True))
            pub = server.companion_public()
            self.assertEqual(pub['suggest_host'], 'mp2.example.com')
            self.assertTrue(pub['team_from_drive'])
            server.settings_set(companion={'team': 'other', 'aud': 'c' * 64})    # its own values win
            self.assertEqual(server.companion_settings()['team'], 'other')
        server.settings_set(companion={})
        self.assertNotIn('team', server.companion_settings())                     # sharing off: nothing from a drive

    def test_the_android_app_can_be_downloaded_through_access_only(self):
        import tempfile
        folder = tempfile.mkdtemp(dir=server.APP_DIR)
        with mock.patch.object(server, 'update_source', lambda: folder),                 mock.patch.object(server, 'ROOT', os.path.join(server.APP_DIR, 'no_install')):
            self.assertEqual(self.req('GET', '/MenaProp-Companion.apk')[0], 404)            # not there yet
            with open(os.path.join(folder, 'MenaProp-Companion.apk'), 'wb') as f:
                f.write(b'PKapk')
            st, body, hd = self.req('GET', '/MenaProp-Companion.apk')
            self.assertEqual(st, 200)
            self.assertEqual(hd.get('Content-Type'), 'application/vnd.android.package-archive')
            self.assertIn('attachment', hd.get('Content-Disposition', ''))
            self.assertEqual(self.req('GET', '/MenaProp-Companion.apk', access=False)[0], 403)  # still behind Access
            key = self.pair()
            self.assertTrue(self.req('GET', '/api/state', cookie=key)[1]['companion']['apk'])
            self.assertEqual(self.req('GET', '/MenaProp-Companion.json')[0], 404)            # no version file yet
            with open(os.path.join(folder, 'MenaProp-Companion.json'), 'w', encoding='utf-8') as f:
                json.dump({'versionCode': 5, 'versionName': '1.4', 'sha256': 'a' * 64}, f)
            st, info, _ = self.req('GET', '/MenaProp-Companion.json')
            self.assertEqual((st, info['versionCode']), (200, 5))                           # what the app checks
            self.assertEqual(self.req('GET', '/MenaProp-Companion.json', access=False)[0], 403)

    def test_pairing_codes_are_one_time_and_limited(self):
        self.assertEqual(self.req('POST', '/api/pair', {'code': '123456'})[0], 400)       # no code open
        code = self.remote.pair_start()['code']
        wrong = '%06d' % ((int(code) + 1) % 1000000)
        for _ in range(self.remote.PAIR_TRIES):
            self.assertEqual(self.req('POST', '/api/pair', {'code': wrong})[0], 400)
        self.assertEqual(self.req('POST', '/api/pair', {'code': code})[0], 400)           # closed after too many tries
        code = self.remote.pair_start()['code']
        self.assertEqual(self.req('POST', '/api/pair', {'code': code})[0], 200)
        self.assertEqual(self.req('POST', '/api/pair', {'code': code})[0], 400)           # used once

    def test_only_a_real_access_token_for_this_application_gets_in(self):
        key = self.pair()
        self.assertEqual(self.req('GET', '/api/state', cookie=key)[0], 200)
        bad = [self.jwt(aud=['b' * 64]),                                       # another Access application
               self.jwt(iss='https://other.cloudflareaccess.com'),            # another team
               self.jwt(exp=1),                                               # expired
               self.jwt()[:-6] + 'AAAAAA',                                    # signature changed
               'eyJhbGciOiJub25lIn0.eyJhdWQiOiJ4In0.',                        # "alg none"
               'eyJ.signed.by-cloudflare']                                    # any text (only present, before)
        for tok in bad:
            self.assertEqual(self.req('GET', '/api/state', cookie=key, access=tok)[0], 403, tok[:40])
        server.settings_set(companion={'on': True, 'host': 'pc1.example.com'})  # team / AUD not set: nothing gets in
        self.assertEqual(self.req('GET', '/api/state', cookie=key)[0], 403)

    def test_off_means_no_tunnel_requests_at_all(self):
        server.settings_set(companion={'on': False, 'host': 'pc1.example.com'})
        self.assertEqual(self.req('GET', '/')[0], 403)                                   # a foreign host again
        self.assertEqual(self.req('GET', '/api/state', far=False, headers={'X-Token': server.TOKEN})[0], 200)

    def test_settings_keep_the_token_encrypted(self):
        server.companion_act({'action': 'set', 'host': 'PC2.Example.com', 'token': 'eyJ' + 'a' * 60, 'on': False})
        c = server.companion_settings()
        self.assertEqual(c['host'], 'pc2.example.com')
        self.assertNotIn('eyJ' + 'a' * 60, json.dumps(server.settings_get()))
        self.assertEqual(server.companion_token(), 'eyJ' + 'a' * 60)
        with self.assertRaises(ValueError):
            server.companion_act({'action': 'set', 'host': 'not a host'})


class IdMap(Clean):
    """Colour-clustered ID map (app/idmap.py), server act, chat/material_agent wiring and prop_fakebake.job_from_dict."""
    setUpClass, tearDownClass, req = test_app.Http.__dict__['setUpClass'], test_app.Http.__dict__['tearDownClass'], test_app.Http.req

    def setUp(self):
        super().setUp()
        test_app._QuietServer.errors = []

    def _synthetic_basecolor(self, path, with_alpha=False):
        import numpy as np
        from PIL import Image
        rng = np.random.default_rng(42)
        h, w = 64, 64
        arr = np.zeros((h, w, 4 if with_alpha else 3), dtype=np.uint8)
        # 3 clearly different blocks: 50% (rows 0..31), 31.25% (rows 32..51), 18.75% (rows 52..63)
        arr[:32, :, :3] = (200, 195, 185)     # light silver
        arr[32:52, :, :3] = (180, 130, 40)    # brass
        arr[52:, :, :3] = (40, 80, 160)       # blue enamel
        noise = rng.integers(-4, 5, size=(h, w, 3))
        arr[:, :, :3] = np.clip(arr[:, :, :3].astype(np.int16) + noise, 0, 255).astype(np.uint8)
        if with_alpha:
            arr[:, :, 3] = 255
            arr[0:8, 0:8, 3] = 0              # transparent corner -> must become black
        Image.fromarray(arr, 'RGBA' if with_alpha else 'RGB').save(path)

    def test_idmap_make_blocks_deterministic_and_alpha(self):
        import idmap
        import numpy as np
        from PIL import Image
        d = os.path.join(test_app._TMP, 'idmap_unit')
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
        src = os.path.join(d, 'base.png')
        out1, out2 = os.path.join(d, 'id1.png'), os.path.join(d, 'id2.png')
        self._synthetic_basecolor(src, with_alpha=False)
        r1 = idmap.make(src, out1, count=3)
        r2 = idmap.make(src, out2, count=3)
        self.assertEqual(r1['size'], [64, 64])
        self.assertEqual(len(r1['regions']), 3)
        self.assertEqual([r['color'] for r in r1['regions']], [list(c) for c in idmap.PALETTE[:3]])
        shares = [r['share'] for r in r1['regions']]
        for got, want in zip(shares, (0.5, 20 / 64, 12 / 64)):
            self.assertAlmostEqual(got, want, delta=0.03)
        im1 = np.asarray(Image.open(out1))
        for sl, col in ((slice(1, 31), idmap.PALETTE[0]), (slice(33, 51), idmap.PALETTE[1]), (slice(53, 63), idmap.PALETTE[2])):
            self.assertTrue(np.all(im1[sl, :] == np.array(col, dtype=np.uint8)))
        self.assertTrue(os.path.isfile(idmap.preview_path(out1)))
        with open(out1, 'rb') as f1, open(out2, 'rb') as f2:
            self.assertEqual(f1.read(), f2.read())
        self.assertEqual(r1['regions'], r2['regions'])

        # Transparent pixels (alpha == 0) become black
        src_a = os.path.join(d, 'base_a.png')
        out_a = os.path.join(d, 'id_a.png')
        self._synthetic_basecolor(src_a, with_alpha=True)
        idmap.make(src_a, out_a, count=3)
        ima = np.asarray(Image.open(out_a))
        self.assertTrue(np.all(ima[0:8, 0:8] == 0))

    def test_server_idmap_act_and_clear(self):
        import chat
        import material_agent
        j = finished(make_job())
        bc = os.path.join(j['out_dir'], 'obj_basecolor.png')
        self._synthetic_basecolor(bc)
        with open(os.path.join(j['out_dir'], 'pair.json'), 'w', encoding='utf-8') as f:
            json.dump({'low_fbx': os.path.join(j['out_dir'], 'obj_low.fbx'), 'basecolor': bc, 'name': 'obj'}, f)

        s, _, d = self.req('POST', '/api/jobs/%s/idmap' % j['id'], {'count': 3})
        self.assertEqual(s, 200, d)
        idm = j['idmap']
        self.assertEqual((idm['file'], idm['preview'], idm['count']),
                         ('substance/obj_id.png', 'substance/obj_id_preview.jpg', 3))
        self.assertTrue(os.path.isfile(os.path.join(j['out_dir'], idm['file'])))
        self.assertTrue(os.path.isfile(os.path.join(j['out_dir'], idm['preview'])))
        pub = server.public(j)
        self.assertEqual((pub['files']['idmap'], pub['files']['idmap_preview']), (idm['file'], idm['preview']))
        self.assertIn('ID map made: 3 regions', self.notes(j)[-1])
        self.assertIn('"id_map": [', chat.state_block(j, {}))
        cl = material_agent.clean({'engine': 'layers', 'look': 'mixed', 'reason': 'ok', 'layers': [
            {'name': 'Dial', 'color': [0.9, 0.9, 0.8], 'metallic': 0.0, 'roughness': 0.2, 'opacity': 1.0,
             'mask': {'id_color': idm['regions'][0]['color']}}]},
            {'smart_materials': [material_agent.NACI], 'smart_masks': ['Dirt Cavities']}, {}, id_map=idm)
        self.assertEqual(cl['layers'][0]['mask'], {'id_color': idm['regions'][0]['color']})

        # Refused while running, away, or without a base colour
        running = finished(make_job(status='pipeline'))
        with self.assertRaises(ValueError):
            server.idmap_act(running, {'count': 3})
        with mock.patch.object(server, 'away', lambda job: True):
            with self.assertRaises(ValueError):
                server.idmap_act(j, {'count': 3})
        no_bc = make_job(name='nobc')
        with self.assertRaises(ValueError):
            server.idmap_act(no_bc, {'count': 3})

        # Clear removes the record and files
        s, _, d = self.req('POST', '/api/jobs/%s/idmap' % j['id'], {'action': 'clear'})
        self.assertEqual(s, 200, d)
        self.assertIsNone(j['idmap'])
        self.assertFalse(os.path.exists(os.path.join(j['out_dir'], 'substance', 'obj_id.png')))
        self.assertFalse(os.path.exists(os.path.join(j['out_dir'], 'substance', 'obj_id_preview.jpg')))

    def test_prop_fakebake_job_from_dict_id_map(self):
        import types
        sub_dir = os.path.join(server.ROOT, 'substance')
        stubs = {}
        for mod in ('substance_painter', 'substance_painter.baking', 'substance_painter.event',
                    'substance_painter.export', 'substance_painter.layerstack', 'substance_painter.logging',
                    'substance_painter.project', 'substance_painter.resource', 'substance_painter.textureset',
                    'substance_painter.levels'):
            m = types.ModuleType(mod)
            if mod.endswith('.levels'):
                m.LevelsParamsMono = object
            stubs[mod] = m
        with mock.patch.dict(sys.modules, stubs):
            if sub_dir not in sys.path:
                sys.path.insert(0, sub_dir)
            import importlib
            pf = importlib.import_module('prop_fakebake')
            job = pf.job_from_dict({'mesh': 'a.fbx', 'out_dir': 'out', 'name': 'obj', 'id_map': 'C:/x/obj_id.png'})
            self.assertEqual(job.id_map, 'C:/x/obj_id.png')
            job2 = pf.job_from_dict({'mesh': 'a.fbx', 'out_dir': 'out', 'name': 'obj'})
            self.assertEqual(job2.id_map, '')


class Grunge(Clean):
    """The Designer material's grunge: a tileable noise made per scale / seed, one contrast slider for two levels."""

    def test_noise_is_tileable_cached_and_seeded(self):
        import numpy as np
        from PIL import Image
        import run_prop
        d = os.path.join(server.APP_DIR, 'gr')
        os.makedirs(d, exist_ok=True)
        p = run_prop.grunge_png(d, 0.5, 1)
        self.assertEqual(run_prop.grunge_png(d, 0.5, 1), p)                       # made once
        a = np.asarray(Image.open(p), dtype=float)
        self.assertEqual(a.shape, (1024, 1024))
        self.assertLess(abs(a[0] - a[-1]).mean(), 12)                             # the edges meet: it tiles
        self.assertLess(abs(a[:, 0] - a[:, -1]).mean(), 12)
        self.assertGreater(a.std(), 20)                                           # not flat
        q = np.asarray(Image.open(run_prop.grunge_png(d, 0.5, 2)), dtype=float)
        self.assertGreater(abs(a - q).mean(), 10)                                 # another seed, another pattern

    def test_contrast_becomes_levels_and_noise_values_are_not_sent(self):
        import run_prop
        out = run_prop.material_values({'grunge_contrast': 1.0, 'grunge_scale': 0.3, 'grunge_seed': 7, 'edge_wear': 0.5})
        self.assertIn('grunge_low@0.4700,0.4700,0.4700,0.4700', out)
        self.assertIn('grunge_high@0.5300,0.5300,0.5300,0.5300', out)
        self.assertIn('edge_wear@0.5000', out)
        self.assertFalse([x for x in out if x.startswith(('grunge_scale', 'grunge_seed'))])
        self.assertEqual(run_prop.SBSAR_INPUTS['grunge'], 'input_3')
