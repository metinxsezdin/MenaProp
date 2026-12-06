"""Archive (app/archive.py: Prism's omit list) and delete everywhere (app/deletes.py: Prism + Unity into the
project's _deleted folder, all or nothing). Runs on throw-away folders shaped like the real projects."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app'))
import archive  # noqa: E402
import deletes  # noqa: E402
import moves  # noqa: E402
import trash  # noqa: E402


def put(path, text=''):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix='menaprop_arch_')
        self.f = archive.omits_file(os.path.join(self.t, '00_Pipeline'))

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def test_the_file_prism_uses(self):
        self.assertEqual(self.f, os.path.join(self.t, '00_Pipeline', 'Configs', 'omits.json'))

    def test_add_and_remove_keep_what_prism_wrote(self):
        put(self.f, json.dumps({'asset': ['Characters\\Beach'], 'shot': {'sq01': ['sh010']}}, indent=4))
        self.assertEqual(archive.load(self.f), ['Characters/Beach'])
        self.assertEqual(archive.change(self.f, ['Props/lotus', 'Props/lotus'], True), ['Characters/Beach', 'Props/lotus'])
        d = json.load(open(self.f, encoding='utf-8'))
        self.assertEqual(d['asset'], ['Characters\\Beach', 'Props\\lotus'])                # the way Prism writes them
        self.assertEqual(d['shot'], {'sq01': ['sh010']})                                    # shots untouched
        self.assertEqual(archive.change(self.f, ['Props/lotus'], True), ['Characters/Beach', 'Props/lotus'])   # once only
        self.assertEqual(archive.change(self.f, ['Characters/Beach'], False), ['Props/lotus'])               # Prism's own entry too
        self.assertEqual(json.load(open(self.f, encoding='utf-8'))['asset'], ['Props\\lotus'])

    def test_no_file_yet_and_a_broken_one(self):
        self.assertEqual(archive.load(self.f), [])
        self.assertEqual(archive.change(self.f, ['Props/a'], True), ['Props/a'])            # made with its Configs folder
        put(self.f, '{not json')
        self.assertEqual(archive.load(self.f), [])
        with self.assertRaises(ValueError):                                                  # never overwritten blindly
            archive.change(self.f, ['Props/b'], True)
        self.assertEqual(open(self.f, encoding='utf-8').read(), '{not json')


class DeleteTests(unittest.TestCase):
    def setUp(self):
        t = self.t = tempfile.mkdtemp(prefix='menaprop_del_')
        self.assets = os.path.join(t, 'Game', '03_Production', 'Assets')
        self.trash = os.path.join(t, 'Game', '00_Pipeline', 'MenaProp', '_deleted')
        put(os.path.join(self.assets, 'Props', 'lotus', 'Export', 'lotus_model', 'v0001', 'lotus.fbx'), 'fbx')
        put(os.path.join(self.assets, 'Props', 'lamp', 'Export', 'lamp_model', 'v0001', 'lamp.fbx'), 'fbx')
        self.unity = os.path.join(t, 'Unity')
        u = os.path.join(self.unity, 'Assets', 'Prism', 'Props', 'lotus')
        put(os.path.join(u, 'lotus_model', 'lotus_model.fbx'), 'fbx')
        put(u + '.meta', 'guid: bbbb')
        self.rec = os.path.join(self.unity, 'ProjectSettings', 'PrismUnity', 'imports')
        put(os.path.join(self.rec, 'Props__lotus__lotus_model.json'), json.dumps({'entity': {'type': 'asset', 'asset_path': 'Props/lotus'}, 'product': 'lotus_model'}))
        put(os.path.join(self.rec, 'Props__lamp__lamp_model.json'), json.dumps({'entity': {'type': 'asset', 'asset_path': 'Props/lamp'}, 'product': 'lamp_model'}))
        self.shared = os.path.join(t, 'shared', 'abc123')
        put(os.path.join(self.shared, 'object.json'), '{}')

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def test_everything_goes_to_the_trash_folder_with_a_record(self):
        p = deletes.plan(self.assets, self.unity, 'Props/lotus', self.trash, [self.shared, ''])
        r = deletes.run(p, {'by': 'me', 't': 1})
        self.assertEqual(r['done'], ['Prism asset', 'Unity folder', 'Unity import record', 'shared record'])
        self.assertFalse(os.path.exists(os.path.join(self.assets, 'Props', 'lotus')))
        self.assertFalse(os.path.exists(os.path.join(self.unity, 'Assets', 'Prism', 'Props', 'lotus.meta')))
        self.assertFalse(os.path.exists(self.shared))
        t = r['trash']
        self.assertTrue(os.path.basename(t).endswith('_Props__lotus') and t.startswith(self.trash))
        self.assertTrue(os.path.isfile(os.path.join(t, 'prism', 'Props', 'lotus', 'Export', 'lotus_model', 'v0001', 'lotus.fbx')))
        self.assertEqual(open(os.path.join(t, 'unity', 'Props', 'lotus.meta')).read(), 'guid: bbbb')
        self.assertTrue(os.path.isfile(os.path.join(t, 'unity_imports', 'Props__lotus__lotus_model.json')))
        self.assertTrue(os.path.isfile(os.path.join(t, 'shared', 'abc123', 'object.json')))
        rec = json.load(open(os.path.join(t, 'deleted.json'), encoding='utf-8'))
        self.assertEqual((rec['asset_path'], rec['by']), ('Props/lotus', 'me'))
        self.assertEqual(len(rec['moved']), 5)                                  # each part: from -> to, to put it back
        self.assertTrue(os.path.isdir(os.path.join(self.assets, 'Props', 'lamp')))                     # others untouched
        self.assertTrue(os.path.isfile(os.path.join(self.rec, 'Props__lamp__lamp_model.json')))
        again = deletes.plan(self.assets, self.unity, 'Props/lotus', self.trash)
        self.assertEqual((again['prism'], again['unity'], again['records']), (None, None, []))

    def test_a_failure_halfway_puts_everything_back(self):
        p = deletes.plan(self.assets, self.unity, 'Props/lotus', self.trash, [self.shared])
        real = moves.shutil.move

        def boom(src, dst):
            if src.endswith('Props__lotus__lotus_model.json'):
                raise OSError('the file is in use')
            return real(src, dst)
        with mock.patch.object(moves.shutil, 'move', boom):
            with self.assertRaises(moves.MoveError) as e:
                deletes.run(p, {})
        self.assertIn('Nothing was deleted', str(e.exception))
        self.assertTrue(os.path.isfile(os.path.join(self.assets, 'Props', 'lotus', 'Export', 'lotus_model', 'v0001', 'lotus.fbx')))
        self.assertTrue(os.path.isfile(os.path.join(self.unity, 'Assets', 'Prism', 'Props', 'lotus.meta')))
        self.assertTrue(os.path.isfile(os.path.join(self.rec, 'Props__lotus__lotus_model.json')))
        self.assertTrue(os.path.isdir(self.shared))
        self.assertFalse(os.path.exists(p['trash']))                              # no half trash folder left

    def test_refuses_a_folder_and_bad_paths(self):
        with self.assertRaises(moves.MoveError):
            deletes.plan(self.assets, None, 'Props', self.trash)                  # a folder of assets, not an asset
        for bad in ('../x', 'a b', '', 'C:/x'):
            with self.assertRaises(moves.MoveError, msg=bad):
                deletes.plan(self.assets, None, bad, self.trash)

    def test_same_second_gets_its_own_trash_folder(self):
        p1 = deletes.plan(self.assets, None, 'Props/lotus', self.trash)
        os.makedirs(p1['trash'])
        p2 = deletes.plan(self.assets, None, 'Props/lotus', self.trash)
        self.assertNotEqual(p1['trash'], p2['trash'])

    def test_recycle_refuses_other_drives(self):
        with mock.patch.object(trash, 'local_disk', lambda p: False):
            with self.assertRaises(OSError):
                trash.recycle(self.shared)
        self.assertTrue(os.path.isdir(self.shared))
        trash.recycle(os.path.join(self.t, 'not-there'))                          # nothing to do: no error


if __name__ == '__main__':
    unittest.main()
