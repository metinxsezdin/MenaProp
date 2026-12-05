# Integration test: Prism publish (prism/publish_prism.py) twice + library read (prism/prism_tree.py) on a THROWAWAY
# copy of a Prism project. Uses Prism's own Python, takes about a minute, costs nothing.
#   set MENAPROP_IT=1 && python -m unittest tests.test_prism_it -v
# Skipped unless MENAPROP_IT=1, Prism is installed, the source project's pipeline.json is reachable and the compass1
# test files exist. Only pipeline.json is copied out of the real project (read-only); every write goes to a temp dir.
# Prism's user preferences are redirected with PRISM_USER_PREFS, so the user's Documents\Prism2\Prism.json
# (current project, recent projects) is not changed; the test checks that.
import glob
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_PROJECT = os.environ.get('MENAPROP_IT_PROJECT', r'P:\My Drive\Nameless_Gate\00_Pipeline\pipeline.json')
RUN = os.environ.get('MENAPROP_IT_RUN', r'C:\Users\Ecembik\Documents\MenaProp\runs\compass1_tripo')
NAME = 'compass1'
ASSET = 'Props/it_compass1'
PRODUCT = 'it_compass1_model'
USER_PREFS = os.path.join(os.path.expanduser('~'), 'Documents', 'Prism2', 'Prism.json')


def prism_python():
    base = os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Prism Pipeline')
    for r in sorted(glob.glob(os.path.join(base, 'v*')), reverse=True):
        found = sorted(glob.glob(os.path.join(r, 'Python3*', 'python.exe')))
        if found and os.path.isfile(os.path.join(r, 'Scripts', 'PrismCore.py')):
            return found[-1]
    return None


def inputs():
    sub = os.path.join(RUN, 'substance')
    model = os.path.join(RUN, '%s_low.fbx' % NAME)
    maps = [os.path.join(sub, '%s_%s.png' % (NAME, k)) for k in ('AlbedoTransparency', 'MetallicSmoothness', 'Normal')]
    return model, maps


def _digest(path):
    try:
        with open(path, 'rb') as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def _skip_reason():
    if os.environ.get('MENAPROP_IT') != '1':
        return 'integration test: set MENAPROP_IT=1'
    if not prism_python():
        return 'Prism is not installed'
    if not os.path.isfile(SRC_PROJECT):
        return 'source Prism project not reachable: %s' % SRC_PROJECT
    model, maps = inputs()
    missing = [p for p in [model] + maps if not os.path.isfile(p)]
    if missing:
        return 'test files missing: %s' % missing
    return None


@unittest.skipIf(_skip_reason(), _skip_reason() or '')
class PrismPublishAndLibrary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='menaprop_prism_it_')
        cls.project = os.path.join(cls.tmp, 'IT_Project', '00_Pipeline', 'pipeline.json')
        os.makedirs(os.path.dirname(cls.project))
        shutil.copy2(SRC_PROJECT, cls.project)
        prefs = os.path.join(cls.tmp, 'prism_prefs')
        os.makedirs(prefs)
        try:                                   # keep the user's name (Prism stores it in every version), nothing else
            with open(USER_PREFS, encoding='utf-8') as f:
                g = (json.load(f).get('globals') or {})
            user, abbr = g.get('username') or 'MenaPropTest', g.get('username_abbreviation') or 'mpt'
        except (OSError, ValueError):
            user, abbr = 'MenaPropTest', 'mpt'
        with open(os.path.join(prefs, 'Prism.json'), 'w', encoding='utf-8') as f:
            json.dump({'globals': {'username': user, 'username_abbreviation': abbr, 'showonstartup': False,
                                   'checkForUpdates': False, 'send_error_reports': False}}, f)
        cls.env = dict(os.environ, PYTHONIOENCODING='utf-8', PRISM_USER_PREFS=prefs)
        cls.py = prism_python()
        cls.user_prefs_before = _digest(USER_PREFS)
        cls.real_project_before = _digest(SRC_PROJECT)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _run(self, script, *args, timeout=600):
        p = subprocess.run([self.py, os.path.join(ROOT, 'prism', script)] + list(args), capture_output=True, text=True,
                           encoding='utf-8', errors='replace', timeout=timeout, env=self.env,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        line = next((x for x in p.stdout.splitlines() if x.startswith('RESULT ')), None)
        self.assertEqual(p.returncode, 0, (p.stdout + p.stderr)[-1500:])
        self.assertIsNotNone(line, (p.stdout + p.stderr)[-1500:])
        return json.loads(line[7:])

    def test_publish_twice_then_tree(self):
        model, maps = inputs()
        preview = os.path.join(RUN, '%s_preview_persp.png' % NAME)
        extra = ['--preview', preview] if os.path.isfile(preview) else []
        results = []
        for comment in ('IT first publish', 'IT second publish'):
            args = ['--project', self.project, '--asset-path', ASSET, '--product', PRODUCT, '--model', model,
                    '--comment', comment] + sum((['--file', m] for m in maps), []) + extra
            results.append(self._run('publish_prism.py', *args))
        r1, r2 = results
        self.assertEqual((r1['version'], r2['version']), ('v0001', 'v0002'))
        self.assertTrue(r1['created_asset'])
        self.assertFalse(r2['created_asset'])
        for r in results:
            self.assertEqual(r['asset_path'], ASSET)
            self.assertEqual(r['product'], PRODUCT)
            self.assertTrue(r.get('master'), r)
            self.assertEqual(sorted(r['files']), sorted(os.path.basename(m) for m in maps))
            self.assertTrue(os.path.realpath(r['model']).startswith(os.path.realpath(self.tmp)), r['model'])
            self.assertTrue(os.path.isfile(r['model']), r['model'])
            self.assertTrue(r['model'].endswith('_%s.fbx' % r['version']), r['model'])
            vdir = os.path.dirname(r['model'])
            for m in maps:
                self.assertTrue(os.path.isfile(os.path.join(vdir, os.path.basename(m))))

        tree = self._run('prism_tree.py', '--project', self.project)
        self.assertTrue(os.path.realpath(tree['root']).startswith(os.path.realpath(self.tmp)), tree['root'])
        # Prism's getAssetPaths(returnFolders=True) lists only folders WITHOUT assets (empty leaves), so "Props" is
        # not in tree['folders'] although prism_tree.py's header shows it there; the app builds folders from asset paths.
        self.assertIsInstance(tree['folders'], list)
        self.assertNotIn(ASSET, tree['folders'])
        asset = next((a for a in tree['assets'] if a['path'] == ASSET), None)
        self.assertIsNotNone(asset, [a['path'] for a in tree['assets']])
        prod = next((p for p in asset['products'] if p['name'] == PRODUCT), None)
        self.assertIsNotNone(prod, asset['products'])
        self.assertEqual(prod['versions'], ['v0001', 'v0002'])
        self.assertEqual(prod['latest'], 'v0002')
        self.assertTrue(prod['master'])
        self.assertEqual([h['version'] for h in prod['history']], ['v0002', 'v0001'])     # newest first
        self.assertEqual([h['comment'] for h in prod['history']], ['IT second publish', 'IT first publish'])
        self.assertEqual(prod['comment'], 'IT second publish')
        self.assertTrue(prod['file'].endswith('_v0002.fbx'), prod['file'])
        if extra:
            self.assertTrue(asset['preview'] and os.path.isfile(asset['preview']), asset['preview'])

        # nothing outside the temp project changed
        self.assertEqual(_digest(USER_PREFS), self.user_prefs_before, "the user's Prism.json was changed")
        self.assertEqual(_digest(SRC_PROJECT), self.real_project_before, 'the real pipeline.json was changed')


if __name__ == '__main__':
    unittest.main()
