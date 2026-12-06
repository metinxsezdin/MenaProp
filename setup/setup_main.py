# MenaProp-Setup.exe (2026-12-05): our own installer, one window in the app's look. Built by setup/build_setup.ps1.
# It carries the whole program as payload.zip, unpacks it to %LOCALAPPDATA%\Programs\MenaProp (no administrator rights),
# adds the Start menu and desktop shortcuts and the Installed-apps entry, then opens MenaProp on the first-run
# checklist, so installing and setting up are one flow. Its page is one quiet screen (2026-12-06); the rack of tools is
# only in MenaProp itself. Running a newer Setup over an installation updates it.
#   From source, for the look only (no payload):  python setup/setup_main.py
import ctypes
import json
import os
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RES = getattr(sys, '_MEIPASS', HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'app'))
import installed  # noqa: E402
import winctl  # noqa: E402

PAYLOAD = os.path.join(RES, 'payload.zip')


def version():
    for p in (os.path.join(RES, 'VERSION'), os.path.join(os.path.dirname(HERE), 'VERSION')):
        if os.path.isfile(p):
            return open(p, encoding='utf-8').read().strip()
    return '?'


class Api(winctl.WindowApi):
    # Only methods may be public here: pywebview walks every public attribute of this object to build the page's
    # bridge, and walking a Window object from there froze the window on start. State is underscore-prefixed.
    def __init__(self):
        self._window = None
        self._result = None
        self._busy = False

    def info(self):
        size = os.path.getsize(PAYLOAD) if os.path.isfile(PAYLOAD) else 0
        return {'version': version(), 'target': installed.target(), 'installed': installed.installed_version(),
                'payload': bool(size), 'in_use': installed.in_use()}

    def install(self):
        """Starts the installation; the page is told about progress and the end through window.onProgress / onDone."""
        if self._busy:
            return False
        self._busy = True

        def js(fn, *args):
            import json
            self._window.evaluate_js('%s(%s)' % (fn, ','.join(json.dumps(a) for a in args)))

        def work():
            last = [-1]

            def progress(done, total, label):
                pct = int(done * 100 / total) if total else 0
                if pct != last[0]:
                    last[0] = pct
                    js('onProgress', pct, label)
            try:
                if not os.path.isfile(PAYLOAD):
                    raise RuntimeError('This Setup has no program inside (it was started from source).')
                self._result = installed.install(PAYLOAD, progress)
                js('onDone', '')
            except Exception as e:  # noqa: BLE001  whatever went wrong is shown in the window
                js('onDone', str(e)[:300] or 'The installation did not finish.')
            finally:
                self._busy = False
        threading.Thread(target=work, daemon=True).start()
        return True

    def launch(self):
        """Open the installed app on the first-run checklist and close this window."""
        if self._result:
            subprocess.Popen([self._result['exe'], '--setup'], cwd=self._result['target'], close_fds=True)
        self._window.destroy()


SYNCHRONIZE = 0x00100000


def _wait_pid(pid, timeout=120):
    """Wait until the running MenaProp process has ended; a pid that is already gone is fine."""
    if not pid or int(pid) <= 0:
        return
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k32.WaitForSingleObject.restype = ctypes.c_uint32
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.restype = ctypes.c_int
    h = k32.OpenProcess(SYNCHRONIZE, False, int(pid))
    if not h:
        return
    try:
        k32.WaitForSingleObject(h, int(timeout * 1000))
    finally:
        k32.CloseHandle(h)


def _start_app(exe):
    if exe and os.path.isfile(exe):
        flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
        subprocess.Popen([exe], cwd=os.path.dirname(exe), creationflags=flags, close_fds=True)


def _result_file():
    return os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'PropPipeline', 'app', 'update_result.json')


def auto_update(pid, payload, install=installed.install, start=_start_app, wait=_wait_pid):
    """Silent update started by MenaProp itself: wait for the old process to close, unpack the new version,
    record the outcome for the next start, and open MenaProp again (also on failure, so the old one starts)."""
    if wait:
        wait(pid)
    deadline = time.time() + 60
    while installed.in_use() and time.time() < deadline:
        time.sleep(0.5)
    exe = os.path.join(installed.target(), installed.NAME + '.exe')
    ok, err = False, ''
    try:
        res = install(payload)
        if isinstance(res, dict) and res.get('exe'):
            exe = res['exe']
        ok = True
    except Exception as e:  # noqa: BLE001  recorded for the restarted app to show
        err = str(e)[:300] or 'The update did not finish.'
    rec = {'ok': ok, 'version': version(), 'error': err, 't': int(time.time())}
    try:
        rf = _result_file()
        os.makedirs(os.path.dirname(rf), exist_ok=True)
        tmp = rf + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(rec, f, ensure_ascii=False)
        os.replace(tmp, rf)
    except OSError:
        pass
    if start:
        start(exe)
    return ok


def main():
    if '--auto-update' in sys.argv[1:]:
        i = sys.argv.index('--auto-update')
        pid = int(sys.argv[i + 1]) if i + 1 < len(sys.argv) and sys.argv[i + 1].isdigit() else 0
        sys.exit(0 if auto_update(pid, PAYLOAD) else 1)
    import webview
    winctl.prepare()
    api = Api()
    api._window = webview.create_window('MenaProp Setup', os.path.join(RES, 'setup.html'), width=640, height=460,
                                       min_size=(640, 460), resizable=False, background_color='#FAF9F7', frameless=True,
                                       easy_drag=False, js_api=api)
    api._window.events.shown += lambda: winctl.round_corners(api._window)
    probe = os.environ.get('MP_SETUP_SELFTEST')          # a file path: open, report what the page shows, close
    if probe:
        def check():
            import json
            import time
            time.sleep(4)
            js = ("JSON.stringify({title: document.getElementById('h').textContent, version: document.getElementById('ver').textContent,"
                  " note: document.getElementById('note').textContent, button: document.getElementById('runText').textContent,"
                  " enabled: !document.getElementById('run').disabled, rack: !!document.querySelector('.mod, .bay'),"
                  " frame_buttons: document.body.classList.contains('win') ? [...document.querySelectorAll('#winctl button')].filter(b => b.offsetWidth).length : 0,"
                  " drag_bar: document.querySelector('header').classList.contains('pywebview-drag-region'), bridge: !!(window.pywebview && window.pywebview.api.install),"
                  " size: [innerWidth, innerHeight]})")
            try:
                out = api._window.evaluate_js(js)
            except Exception as e:  # noqa: BLE001
                out = json.dumps({'error': str(e)})
            if os.environ.get('MP_SETUP_SELFTEST_INSTALL') and installed.TAG:      # really install (tagged copy only)
                try:
                    r = installed.install(PAYLOAD, lambda *a: None)
                    out = json.dumps(dict(json.loads(out or '{}'), installed=r, version=installed.installed_version(),
                                          shortcuts=[os.path.isfile(x) for x in installed.shortcuts()],
                                          registered=installed._registered()))
                except Exception as e:  # noqa: BLE001
                    out = json.dumps(dict(json.loads(out or '{}'), install_error=str(e)))
            with open(probe, 'w', encoding='utf-8') as f:
                f.write(out or '{}')
            api._window.destroy()
        threading.Thread(target=check, daemon=True).start()
    webview.start(gui='edgechromium', icon=winctl.icon(RES))


if __name__ == '__main__':
    main()
