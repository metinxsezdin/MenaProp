"""Version history (app/versions.py) and separate parts (app/parts.py) on throw-away run folders."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app'))
import parts  # noqa: E402
import versions  # noqa: E402

GLB = b'glTF' + b'\x02\x00\x00\x00' + b'\0' * 24


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data if isinstance(data, bytes) else data.encode('utf-8'))


class Base(unittest.TestCase):
    def setUp(self):
        self.out = tempfile.mkdtemp(prefix='menaprop_ver_')
        self.result('A')

    def tearDown(self):
        shutil.rmtree(self.out, ignore_errors=True)

    def result(self, tag):
        """A whole result whose files all carry `tag`."""
        o, s = self.out, os.path.join(self.out, 'substance')
        put(os.path.join(o, 'obj_low.fbx'), 'low ' + tag)
        for k in ('AlbedoTransparency', 'MetallicSmoothness', 'Normal', 'AO', 'Curvature'):
            put(os.path.join(s, 'obj_%s.png' % k), '%s %s' % (k, tag))
        put(os.path.join(o, 'obj_basecolor.png'), 'base ' + tag)
        put(os.path.join(o, 'obj_preview_front.png'), 'front ' + tag)
        put(os.path.join(o, 'pair.json'), json.dumps({'low_faces': tag}))

    def read(self, rel):
        with open(os.path.join(self.out, rel), encoding='utf-8') as f:
            return f.read()


class VersionTests(Base):
    def test_snapshot_list_and_restore(self):
        v1 = versions.snapshot(self.out, 'obj', 'First result', 'app', 'first', {'material': {'oxide_amount': 0.5}})
        self.assertEqual((v1['n'], v1['label'], v1['by']), (1, 'First result', 'app'))
        self.assertIsNone(versions.snapshot(self.out, 'obj', 'same', 'app'))           # nothing changed: no copy
        self.result('B')
        v2 = versions.snapshot(self.out, 'obj', 'Material changed', 'you')
        self.assertEqual(v2['n'], 2)
        self.assertEqual(versions.current(self.out, 'obj'), 2)
        self.assertEqual(self.read('versions/v001/low.fbx'), 'low A')
        self.assertIn('front.png', v1['files'])
        r = versions.restore(self.out, 'obj', 1)
        self.assertEqual(r['state'], {'material': {'oxide_amount': 0.5}})
        self.assertEqual(self.read('obj_low.fbx'), 'low A')
        self.assertEqual(self.read('substance/obj_Normal.png'), 'Normal A')
        self.assertEqual(self.read('pair.json'), json.dumps({'low_faces': 'A'}))
        self.assertEqual(versions.current(self.out, 'obj'), 1)

    def test_no_full_result_no_version(self):
        os.remove(os.path.join(self.out, 'substance', 'obj_Normal.png'))
        self.assertIsNone(versions.snapshot(self.out, 'obj', 'x'))
        self.assertEqual(versions.load(self.out), [])

    def test_old_ones_go_pinned_ones_stay(self):
        for i in range(6):
            self.result('R%d' % i)
            versions.snapshot(self.out, 'obj', 'run %d' % i, keep=4)
            if i == 0:
                versions.pin(self.out, 1, True)
        ns = [v['n'] for v in versions.load(self.out)]
        self.assertEqual(ns, [1, 3, 4, 5, 6])                                # newest 4 + the pinned v001
        self.assertFalse(os.path.isdir(versions.vdir(self.out, 2)))
        with self.assertRaises(ValueError):
            versions.restore(self.out, 'obj', 2)

    def test_parts_travel_with_versions(self):
        put(os.path.join(self.out, 'work', 'glass.glb'), GLB)
        parts.add(self.out, 'glass', 'work/glass.glb', 'glass', 'Glass in the openings')
        v = versions.snapshot(self.out, 'obj', 'Glass added')
        self.assertIn('parts', v['files'])
        parts.remove(self.out, 'glass')
        self.assertEqual(parts.load(parts.pdir(self.out)), [])
        versions.snapshot(self.out, 'obj', 'Glass removed')                  # parts count in the fingerprint
        versions.restore(self.out, 'obj', v['n'])
        self.assertEqual([p['name'] for p in parts.load(parts.pdir(self.out))], ['glass'])


class PartTests(Base):
    def test_add_replace_remove(self):
        put(os.path.join(self.out, 'work', 'g.glb'), GLB)
        e = parts.add(self.out, 'glass', 'work/g.glb', 'glass', 'Glass', 'claude')
        self.assertEqual((e['file'], e['kind'], e['by']), ('glass.glb', 'glass', 'claude'))
        self.assertTrue(os.path.isfile(os.path.join(self.out, 'parts', 'glass.glb')))
        parts.add(self.out, 'glass', 'work/g.glb', 'own', 'Again')            # same name: replaced, not doubled
        self.assertEqual([(p['name'], p['kind']) for p in parts.load(parts.pdir(self.out))], [('glass', 'own')])
        parts.remove(self.out, 'glass')
        self.assertFalse(os.path.isfile(os.path.join(self.out, 'parts', 'glass.glb')))

    def test_refused(self):
        put(os.path.join(self.out, 'work', 'g.glb'), GLB)
        put(os.path.join(self.out, 'work', 'notglb.glb'), b'PK\x03\x04 not a gltf')
        put(os.path.join(self.out, 'work', 'g.fbx'), b'fbx')
        outside = tempfile.mkdtemp(prefix='menaprop_out_')
        put(os.path.join(outside, 'x.glb'), GLB)
        try:
            for name, src, kind in (('bad name', 'work/g.glb', 'own'), ('glass', 'work/g.glb', 'metal'),
                                    ('glass', 'work/notglb.glb', 'own'), ('glass', 'work/g.fbx', 'own'),
                                    ('glass', os.path.join(outside, 'x.glb'), 'own'), ('glass', '../x.glb', 'own'),
                                    ('glass', 'work/missing.glb', 'own')):
                with self.assertRaises(ValueError, msg=(name, src, kind)):
                    parts.add(self.out, name, src, kind)
            with self.assertRaises(ValueError):
                parts.remove(self.out, 'nothing')
        finally:
            shutil.rmtree(outside, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
