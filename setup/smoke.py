# Smoke test of the page before a release (2026-12-07): the app's own server on a scratch data folder (no real jobs,
# settings or keys; nothing reaches the network), the page opened in headless Edge by setup/smoke_page.js.
#   python setup/smoke.py            exit 1 when a step fails; build_setup.ps1 runs it after the preflight
# Needs Edge, node and puppeteer-core (installed once into %LOCALAPPDATA%\PropPipeline\smoke by npm).
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'PropPipeline', 'smoke')
EDGE = next((p for p in (os.path.join(os.environ.get('ProgramFiles(x86)', ''), r'Microsoft\Edge\Application\msedge.exe'),
                         os.path.join(os.environ.get('ProgramFiles', ''), r'Microsoft\Edge\Application\msedge.exe'))
             if os.path.isfile(p)), None)


def puppeteer():
    """puppeteer-core in its own folder (once): drives the Edge that is installed, downloads no browser."""
    pkg = os.path.join(TOOLS, 'node_modules', 'puppeteer-core')
    if not os.path.isdir(pkg):
        os.makedirs(TOOLS, exist_ok=True)
        npm = shutil.which('npm.cmd') or shutil.which('npm')
        if not npm:
            raise SystemExit('npm not found: install Node.js')
        subprocess.run([npm, 'install', '--prefix', TOOLS, 'puppeteer-core@24', '--no-audit', '--no-fund'], check=True,
                       capture_output=True)
    return pkg


def main():
    if not EDGE:
        raise SystemExit('Microsoft Edge not found')
    node = shutil.which('node')
    if not node:
        raise SystemExit('node not found: install Node.js')
    pkg = puppeteer()
    tmp = tempfile.mkdtemp(prefix='menaprop_smoke_')
    local = os.path.join(tmp, 'localappdata')
    os.makedirs(os.path.join(local, 'PropPipeline', 'app'))
    runs = os.path.join(tmp, 'runs')
    os.makedirs(runs)
    with open(os.path.join(local, 'PropPipeline', 'config.json'), 'w', encoding='utf-8') as f:
        json.dump({'runs': runs, 'blender': '', 'painter': '', 'sbsrender': '', 'zbrush': ''}, f)
    with open(os.path.join(local, 'PropPipeline', 'app', 'settings.json'), 'w', encoding='utf-8') as f:
        # straight to the app; what's new is marked seen at this version (a version key, not any string)
        ver = open(os.path.join(ROOT, 'VERSION'), encoding='utf-8').read().strip()
        json.dump({'onboarded': True, 'whatsnew_seen': ver}, f)
    env = dict(os.environ, LOCALAPPDATA=local, PROP_ROOT=ROOT, MENAPROP_SMOKE='1')
    # the server in its own process: its paths come from LOCALAPPDATA at import, so they all point into tmp
    code = ('import sys, time; sys.path[:0] = [r"%s", r"%s"]; import server, machine, credits, tripo_agent;'
            'tripo_agent.find_claude = lambda: None; machine.find_claude = lambda: None;'
            'server.update_check = lambda force=False: None; server.tripo_status = lambda: None;'
            'server.companion_start = lambda: None; server.companion_loop = lambda: None; credits.loop = lambda *a: None;'
            'url, stop = server.start(); print("URL " + url, flush=True); time.sleep(600)'
            % (os.path.join(ROOT, 'app'), ROOT))
    srv = subprocess.Popen([sys.executable, '-c', code], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding='utf-8', errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        url = None
        for line in srv.stdout:
            if line.startswith('URL '):
                url = line[4:].strip() + '&app=1'
                break
        if not url:
            raise SystemExit('the app server did not start')
        r = subprocess.run([node, os.path.join(ROOT, 'setup', 'smoke_page.js'), url, EDGE, pkg], capture_output=True,
                           text=True, encoding='utf-8', errors='replace', timeout=180)
        line = next((l for l in r.stdout.splitlines() if l.startswith('SMOKE ')), None)
        if not line:
            print(r.stdout[-1500:], r.stderr[-1500:])
            raise SystemExit('the browser test gave no result')
        steps = json.loads(line[6:])
    finally:
        srv.kill()
        shutil.rmtree(tmp, ignore_errors=True)
    for s in steps:
        print('%s  %s%s' % ('ok  ' if s['ok'] else 'FAIL', s['name'], ('  (%s)' % s['detail']) if s['detail'] and not s['ok'] else ''))
    bad = [s for s in steps if not s['ok']]
    print('\n%s' % ('SMOKE FAILED: %d step(s)' % len(bad) if bad else 'smoke ok'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
