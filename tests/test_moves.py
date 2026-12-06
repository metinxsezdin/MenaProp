"""Moving an asset to another folder (app/moves.py): Prism folder, Prism links, Unity folder + .meta, Unity import
records and asset definition, all or nothing. Runs on throw-away folders shaped like the real projects."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app'))
import moves  # noqa: E402

DEF = """%YAML 1.1
--- !u!114 &11400000
MonoBehaviour:
  m_Name: compass1_model
  entityPath: Props/compass1
  product: compass1_model
  addressableKey: Props/compass1/compass1_model
"""


def put(path, text=''):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


class MoveTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.mkdtemp(prefix='menaprop_move_')
        self.proj = os.path.join(t, 'Game')
        self.assets = os.path.join(self.proj, '03_Production', 'Assets')
        self.pipe = os.path.join(self.proj, '00_Pipeline')
        v = os.path.join(self.assets, 'Props', 'compass1', 'Export', 'compass1_model', 'v0001')
        put(os.path.join(v, 'compass1_compass1_model_v0001.fbx'), 'fbx')
        put(os.path.join(v, 'versioninfo.json'), json.dumps({'product': 'compass1_model', 'version': 'v0001'}))
        os.makedirs(os.path.join(self.assets, 'Props', 'Nav'))
        put(os.path.join(self.pipe, 'Assetinfo', 'assetInfo.json'), json.dumps({'assets': {
            'Hall': {'connectedEntities': [{'type': 'asset', 'asset_path': 'Props/compass1'}, {'type': 'asset', 'asset_path': 'Props/lamp'}]}}}))
        self.unity = os.path.join(t, 'Unity')
        u = os.path.join(self.unity, 'Assets', 'Prism', 'Props', 'compass1')
        put(os.path.join(u, 'compass1_model', 'compass1_model.fbx'), 'fbx')
        put(os.path.join(u, 'compass1_model', 'compass1_model.fbx.meta'), 'guid: aaaa')
        put(os.path.join(u, 'compass1_model', 'compass1_model.asset'), DEF)
        put(u + '.meta', 'guid: bbbb')
        self.rec_dir = os.path.join(self.unity, 'ProjectSettings', 'PrismUnity', 'imports')
        put(os.path.join(self.rec_dir, 'Props__compass1__compass1_model.json'), json.dumps({
            'id': 'Props__compass1__compass1_model', 'entity': {'type': 'asset', 'asset_path': 'Props/compass1'},
            'product': 'compass1_model', 'version': 'master',
            'sourcePath': 'P:/Drive/Game/03_Production/Assets/Props/compass1/Export/compass1_model/master/x.fbx',
            'assetPath': 'Assets/Prism/Props/compass1/compass1_model/compass1_model.fbx',
            'textures': ['Assets/Prism/Props/compass1/compass1_model/Textures/a.png']}))
        put(os.path.join(self.rec_dir, 'Props__lamp__lamp_model.json'), json.dumps({
            'id': 'Props__lamp__lamp_model', 'entity': {'type': 'asset', 'asset_path': 'Props/lamp'}, 'product': 'lamp_model'}))

    def test_paths(self):
        self.assertEqual(moves.target_path('Props/compass1', 'Props/Nav'), 'Props/Nav/compass1')
        self.assertEqual(moves.target_path('Props/compass1', ''), 'compass1')
        for old, folder in (('Props/compass1', 'Props'), ('Props/compass1', 'Props/compass1/x'), ('Props/compass1', 'a b'),
                            ('../x', 'Props'), ('Props/compass1', 'a/b/c/d/e')):
            with self.assertRaises(moves.MoveError, msg=(old, folder)):
                moves.target_path(old, folder)

    def test_a_move_takes_everything_along(self):
        p = moves.plan(self.assets, self.unity, 'Props/compass1', 'Props/Nav')
        r = moves.run(p, self.pipe)
        self.assertEqual(r['new'], 'Props/Nav/compass1')
        self.assertFalse(os.path.exists(os.path.join(self.assets, 'Props', 'compass1')))
        self.assertTrue(os.path.isfile(os.path.join(self.assets, 'Props', 'Nav', 'compass1', 'Export', 'compass1_model', 'v0001', 'versioninfo.json')))
        info = json.load(open(os.path.join(self.pipe, 'Assetinfo', 'assetInfo.json'), encoding='utf-8'))
        self.assertEqual([e['asset_path'] for e in info['assets']['Hall']['connectedEntities']], ['Props/Nav/compass1', 'Props/lamp'])
        u = os.path.join(self.unity, 'Assets', 'Prism', 'Props', 'Nav', 'compass1')
        self.assertEqual(open(u + '.meta').read(), 'guid: bbbb')                                   # GUIDs travel
        self.assertEqual(open(os.path.join(u, 'compass1_model', 'compass1_model.fbx.meta')).read(), 'guid: aaaa')
        d = open(os.path.join(u, 'compass1_model', 'compass1_model.asset'), encoding='utf-8').read()
        self.assertIn('entityPath: Props/Nav/compass1\n', d)
        self.assertIn('addressableKey: Props/compass1/compass1_model\n', d)                       # the address stays
        self.assertFalse(os.path.exists(os.path.join(self.rec_dir, 'Props__compass1__compass1_model.json')))
        rec = json.load(open(os.path.join(self.rec_dir, 'Props__Nav__compass1__compass1_model.json'), encoding='utf-8'))
        self.assertEqual(rec['id'], 'Props__Nav__compass1__compass1_model')
        self.assertEqual(rec['entity']['asset_path'], 'Props/Nav/compass1')
        self.assertIn('/Assets/Props/Nav/compass1/Export/', rec['sourcePath'])
        self.assertEqual(rec['assetPath'], 'Assets/Prism/Props/Nav/compass1/compass1_model/compass1_model.fbx')
        self.assertEqual(rec['textures'], ['Assets/Prism/Props/Nav/compass1/compass1_model/Textures/a.png'])
        self.assertTrue(os.path.isfile(os.path.join(self.rec_dir, 'Props__lamp__lamp_model.json')))   # others untouched
        back = moves.run(moves.plan(self.assets, self.unity, 'Props/Nav/compass1', 'Props'), self.pipe)   # and back
        self.assertEqual(back['new'], 'Props/compass1')
        self.assertTrue(os.path.isfile(os.path.join(self.rec_dir, 'Props__compass1__compass1_model.json')))

    def test_a_failure_halfway_undoes_everything(self):
        p = moves.plan(self.assets, self.unity, 'Props/compass1', 'Props/Nav')
        real_remove = os.remove

        def boom(path):
            if path.endswith('Props__compass1__compass1_model.json'):
                raise OSError('the file is in use')
            return real_remove(path)
        with mock.patch.object(moves.os, 'remove', boom):
            with self.assertRaises(moves.MoveError) as e:
                moves.run(p, self.pipe)
        self.assertIn('Nothing was moved', str(e.exception))
        self.assertTrue(os.path.isdir(os.path.join(self.assets, 'Props', 'compass1')))
        self.assertFalse(os.path.exists(os.path.join(self.assets, 'Props', 'Nav', 'compass1')))
        self.assertTrue(os.path.isdir(os.path.join(self.unity, 'Assets', 'Prism', 'Props', 'compass1')))
        self.assertTrue(os.path.isfile(os.path.join(self.unity, 'Assets', 'Prism', 'Props', 'compass1.meta')))
        self.assertFalse(os.path.exists(os.path.join(self.rec_dir, 'Props__Nav__compass1__compass1_model.json')))
        info = json.load(open(os.path.join(self.pipe, 'Assetinfo', 'assetInfo.json'), encoding='utf-8'))
        self.assertEqual(info['assets']['Hall']['connectedEntities'][0]['asset_path'], 'Props/compass1')
        d = open(os.path.join(self.unity, 'Assets', 'Prism', 'Props', 'compass1', 'compass1_model', 'compass1_model.asset'), encoding='utf-8').read()
        self.assertIn('entityPath: Props/compass1\n', d)

    def test_refuses_to_overwrite_or_to_move_a_folder(self):
        put(os.path.join(self.assets, 'Props', 'Nav', 'compass1', 'Export', 'x'), '')
        with self.assertRaises(moves.MoveError):
            moves.plan(self.assets, self.unity, 'Props/compass1', 'Props/Nav')
        with self.assertRaises(moves.MoveError):                    # Props/Nav is a folder, not an asset
            moves.plan(self.assets, None, 'Props/Nav', '')

    def test_without_prism_or_unity_only_the_plan_is_empty(self):
        p = moves.plan(None, None, 'Props/compass1', 'Props/Nav')
        self.assertEqual((p['prism'], p['unity'], p['records']), (None, None, []))
        self.assertEqual(moves.run(p)['done'], [])


if __name__ == '__main__':
    unittest.main()
