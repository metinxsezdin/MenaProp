# Checks before a release (2026-12-07): setup/build_setup.ps1 runs this first and stops on any failure, so a broken
# page (0.33.5: one missing "async" stopped the whole app) or a failing test never reaches the team.
#   python setup/preflight.py                 source checks + the unit tests
#   python setup/preflight.py --packed <dir>  the same files inside a built app (<dir>\_internal\app): what really ships
# Uses node (Node.js) for the JavaScript syntax check; without node it fails rather than skipping the check.
import argparse
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, 'app')
JS = ('app.js', 'ui.js', 'viewer.js', 'onboard.js', 'winctl.js', 'dropdown.js')
JSON_FILES = ('whatsnew.json',)
# the page's own files that build_exe.ps1 copies with --add-data: each must be in the built app and equal to the source
PACKED = JS + JSON_FILES + ('index.html', 'app.css', 'onboard.html', 'onboard.css', 'uninstall.html')
FAILS = []


def fail(msg):
    FAILS.append(msg)
    print('FAIL  ' + msg, flush=True)


def ok(msg):
    print('ok    ' + msg, flush=True)


def node():
    exe = shutil.which('node') or shutil.which('node.exe')
    if not exe:
        fail('node (Node.js) not found: the JavaScript cannot be checked')
    return exe


def check_js(folder, label):
    exe = node()
    if not exe:
        return
    for name in JS:
        p = os.path.join(folder, name)
        if not os.path.isfile(p):
            fail('%s: %s is missing' % (label, name))
            continue
        # viewer.js is a module (import ... from 'three'): node checks its syntax as one
        args = [exe, '--input-type=module', '--check'] if name == 'viewer.js' else [exe, '--check', p]
        r = subprocess.run(args, input=open(p, encoding='utf-8').read() if name == 'viewer.js' else None,
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        if r.returncode:
            fail('%s: %s has a syntax error\n%s' % (label, name, (r.stderr or r.stdout).strip()[:600]))
        else:
            ok('%s: %s' % (label, name))


def check_json(folder, label):
    for name in JSON_FILES:
        try:
            json.load(open(os.path.join(folder, name), encoding='utf-8'))
            ok('%s: %s' % (label, name))
        except (OSError, ValueError) as e:
            fail('%s: %s is not valid JSON (%s)' % (label, name, e))


def check_version():
    ver = open(os.path.join(ROOT, 'VERSION'), encoding='utf-8').read().strip()
    tips = json.load(open(os.path.join(APP, 'whatsnew.json'), encoding='utf-8')).get('versions') or []
    if not tips or tips[0].get('version') != ver:
        fail("VERSION is %s but whatsnew.json's newest entry is %s" % (ver, tips[0].get('version') if tips else None))
    else:
        ok('VERSION %s has its whatsnew entry' % ver)


def check_bom():
    for p in (os.path.join(ROOT, 'setup', 'build_setup.ps1'), os.path.join(APP, 'build_exe.ps1')):
        if open(p, 'rb').read(3) == b'\xef\xbb\xbf':
            fail('%s starts with a UTF-8 BOM (PowerShell Set-Content -Encoding UTF8 adds one)' % os.path.relpath(p, ROOT))
    ok('build scripts have no BOM')


def check_tests():
    r = subprocess.run([sys.executable, '-W', 'ignore', '-m', 'unittest', 'discover', '-s', 'tests'], cwd=ROOT,
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    last = [l for l in (r.stderr or '').splitlines() if l.startswith(('Ran ', 'OK', 'FAILED'))]
    if r.returncode:
        bad = [l for l in (r.stderr or '').splitlines() if l.startswith(('FAIL:', 'ERROR:'))][:10]
        fail('unit tests: %s\n  %s' % (' '.join(last), '\n  '.join(bad)))
    else:
        ok('unit tests: %s' % ' '.join(last))


def check_packed(dist):
    inner = os.path.join(dist, '_internal', 'app')
    if not os.path.isdir(inner):
        return fail('no built app at %s' % inner)
    for name in PACKED:
        a, b = os.path.join(APP, name), os.path.join(inner, name)
        if not os.path.isfile(b):
            fail('packed: %s is missing' % name)
        elif open(a, 'rb').read() != open(b, 'rb').read():
            fail('packed: %s differs from the source (an old build was reused?)' % name)
    if not [f for f in FAILS if f.startswith('packed')]:
        ok('packed: %d page files equal to the source' % len(PACKED))
    check_js(inner, 'packed')
    check_json(inner, 'packed')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--packed', help='a built app folder (with _internal\\app)')
    ap.add_argument('--no-tests', action='store_true')
    a = ap.parse_args()
    if a.packed:
        check_packed(a.packed)
    else:
        check_js(APP, 'source')
        check_json(APP, 'source')
        check_version()
        check_bom()
        if not a.no_tests:
            check_tests()
    print('\n%s' % ('PREFLIGHT FAILED: %d problem(s)' % len(FAILS) if FAILS else 'preflight ok'))
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
