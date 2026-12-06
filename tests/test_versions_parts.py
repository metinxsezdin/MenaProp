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
        with open(versions.sources(self.out, 1)['low.fbx'], encoding='utf-8') as f:
            self.assertEqual(f.read(), 'low A')
        self.assertIn('front.png', v1['files'])
        self.assertEqual(versions.thumb(self.out, v1), 'versions/store/%s.png' % v1['blobs']['front.png'])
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
        with self.assertRaises(ValueError):
            versions.restore(self.out, 'obj', 2)
        kept = set(os.listdir(versions.store(self.out)))                      # v002's own files are gone from the store
        used = {h + versions._ext(k) for v in versions.load(self.out) for k, h in v['blobs'].items()}
        self.assertEqual(kept, used)

    def test_same_file_is_kept_once(self):
        v1 = versions.snapshot(self.out, 'obj', 'First')
        self.assertGreater(v1['size'], 0)
        put(os.path.join(self.out, 'work', 'glass.glb'), GLB)
        parts.add(self.out, 'glass', 'work/glass.glb', 'glass', 'Glass')
        v2 = versions.snapshot(self.out, 'obj', 'Glass added')              # only the part (and parts.json) is new
        self.assertEqual(v2['blobs'], v1['blobs'])
        self.assertLess(v2['size'], 2000)
        self.assertEqual(v2['total'], v1['total'] + sum(os.path.getsize(os.path.join(self.out, 'parts', f))
                                                         for f in os.listdir(os.path.join(self.out, 'parts'))))
        names = os.listdir(versions.store(self.out))
        self.assertEqual(len(names), len(set(v1['blobs'].values()) | set(v2['parts'].values())))
        self.assertEqual(versions.glb_path(self.out, 1), versions.glb_path(self.out, 2))   # one viewer GLB for both

    def test_only_the_last_viewer_glbs_stay(self):
        for i in range(4):
            self.result('G%d' % i)
            versions.snapshot(self.out, 'obj', 'run %d' % i)
        for i in range(4):
            put(versions.glb_path(self.out, i + 1), GLB)                       # each looked at, the oldest first
            os.utime(versions.glb_path(self.out, i + 1), (1000 + i, 1000 + i))
        os.utime(versions.glb_path(self.out, 1))                              # v001 looked at again just now
        versions.gc(self.out, versions.load(self.out))
        kept = [n for n in range(1, 5) if os.path.isfile(versions._glb_path(self.out, versions.load(self.out)[n - 1]['blobs']))]
        self.assertEqual(kept, [1, 4])

    def test_old_copies_move_into_the_store(self):
        """Histories from before 0.22.1 (a whole copy per version) are moved in once; nothing is lost, doubles go."""
        for i, tag in enumerate(('A', 'A', 'B'), 1):
            d = versions.vdir(self.out, i)
            put(os.path.join(d, 'low.fbx'), 'low A')                         # the low stays the same in all three
            for k in versions.NEEDED[1:]:
                put(os.path.join(d, k), '%s %s' % (k, tag))
            put(os.path.join(d, 'preview.glb'), GLB + tag.encode())
            if i == 3:
                put(os.path.join(d, 'parts', 'glass.glb'), GLB)
        olds = [{'n': i, 't': i, 'label': 'old %d' % i, 'files': list(versions.NEEDED), 'size': 100, 'fp': 'f%d' % i}
                for i in (1, 2, 3)]
        versions._save(self.out, olds)
        vd = os.path.join(self.out, 'versions')
        before = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(vd) for f in fs if f != 'index.json')
        freed = versions.migrate(self.out)
        sd = versions.store(self.out)
        self.assertEqual(sum(os.path.getsize(os.path.join(sd, f)) for f in os.listdir(sd)), before - freed)
        doubles = 5 + 5 + sum(len('%s A' % k) for k in versions.NEEDED[1:]) + len(GLB) + 1   # v002's copies, v003's low
        self.assertEqual(freed, doubles)
        self.assertFalse(any(n.startswith('v0') for n in os.listdir(os.path.join(self.out, 'versions'))))
        with open(versions.sources(self.out, 3)['AlbedoTransparency.png'], encoding='utf-8') as f:
            self.assertEqual(f.read(), 'AlbedoTransparency.png B')
        self.assertEqual([fn for fn, _ in versions.part_files(self.out, 3)], ['glass.glb'])
        self.assertTrue(os.path.isfile(versions.glb_path(self.out, 1)))      # its viewer GLB came along
        self.assertEqual(versions.glb_path(self.out, 1), versions.glb_path(self.out, 2))
        self.assertEqual(len({versions.sources(self.out, n)['low.fbx'] for n in (1, 2, 3)}), 1)
        self.assertEqual(versions.migrate(self.out), 0)                       # once only
        self.assertEqual([v['size'] > 0 for v in versions.load(self.out)], [True, False, True])   # v002 added nothing
        versions.restore(self.out, 'obj', 3)
        self.assertEqual(versions.current(self.out, 'obj'), 3)              # fingerprints are made the new way
        self.assertEqual(self.read('substance/obj_Normal.png'), 'Normal.png B')
        self.assertTrue(os.path.isfile(os.path.join(self.out, 'parts', 'glass.glb')))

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
