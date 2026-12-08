# MenaProp on this computer: install folder, shortcuts, the "Installed apps" entry, uninstall (2026-12-05).
# Used by setup/setup_main.py (MenaProp-Setup.exe) and by "MenaProp.exe --uninstall". Per user, no administrator
# rights: the program goes to %LOCALAPPDATA%\Programs\MenaProp, the registry entry to HKEY_CURRENT_USER.
# The user's own data is never touched here: %LOCALAPPDATA%\PropPipeline (settings, sign-ins) and Documents\MenaProp.
import ctypes
import glob
import os
import shutil
import subprocess
import sys
import time
import zipfile

NAME = 'MenaProp'
REG = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\MenaProp'
# MENAPROP_INSTALL_TAG (or "--tag X" on the exe): a second, separate installation under another name, with its own
# folder, shortcuts and Installed-apps entry. It exists so installing and uninstalling can be tested end to end
# without touching the real installation.
TAG = ''.join(c for c in os.environ.get('MENAPROP_INSTALL_TAG', '') if c.isalnum())[:20]
APP = NAME + (' ' + TAG if TAG else '')
REG += '-' + TAG if TAG else ''
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
# everything Setup puts into the install folder; an update removes exactly these before unpacking the new ones
MANAGED = ('MenaProp.exe', 'MenaProp-MCP.exe', '_internal', 'run_prop.py', 'VERSION', 'tripo', 'substance', 'designer', 'prism')


def target():
    return os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'Programs', NAME + ('-' + TAG if TAG else ''))


def _folder(csidl):
    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf)
    return buf.value


def shortcuts():
    """Start menu and desktop shortcut paths."""
    return [os.path.join(d, APP + '.lnk') for d in (_folder(0x02), _folder(0x10)) if d]     # PROGRAMS, DESKTOPDIRECTORY


def installed_version(tgt=None):
    try:
        with open(os.path.join(tgt or target(), 'VERSION'), encoding='utf-8') as f:
            return f.read().strip()
    except OSError:
        return ''


def in_use(tgt=None):
    """True while the installed MenaProp.exe is running (Windows keeps a running exe locked against writing)."""
    exe = os.path.join(tgt or target(), NAME + '.exe')
    if not os.path.isfile(exe):
        return False
    try:
        with open(exe, 'r+b'):
            return False
    except OSError:
        return True


def _make_shortcut(lnk, exe):
    # Windows has no simple API for .lnk files; its own script host writes them. Paths travel in the environment, so
    # no quoting is needed. Hidden, a second or two.
    env = dict(os.environ, MP_LNK=lnk, MP_EXE=exe, MP_DIR=os.path.dirname(exe))
    cmd = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:MP_LNK);$s.TargetPath=$env:MP_EXE;"
           "$s.WorkingDirectory=$env:MP_DIR;$s.IconLocation=$env:MP_EXE+',0';$s.Description='MenaProp';$s.Save()")
    subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', cmd], env=env, creationflags=NOWIN,
                   capture_output=True, timeout=60, check=False)
    return os.path.isfile(lnk)


def _register(tgt, version, size_kb):
    import winreg
    exe = os.path.join(tgt, NAME + '.exe')
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG) as k:
        for name, val in (('DisplayName', APP), ('DisplayVersion', version), ('Publisher', NAME),
                          ('InstallLocation', tgt), ('DisplayIcon', exe),
                          ('UninstallString', '"%s" --uninstall%s' % (exe, ' --tag ' + TAG if TAG else '')),
                          ('QuietUninstallString', '"%s" --uninstall --quiet%s' % (exe, ' --tag ' + TAG if TAG else ''))):
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, val)
        for name, val in (('NoModify', 1), ('NoRepair', 1), ('EstimatedSize', int(size_kb))):
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, val)


def _registered():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG) as k:
            return str(winreg.QueryValueEx(k, 'InstallLocation')[0])
    except OSError:
        return ''


def _drop_mcp(tgt):
    """Claude Code keeps MenaProp-MCP.exe running, also during an update: Windows does not delete or write a running exe,
    but it may be renamed. The old one is moved aside and removed by a later update; the client gets the new one when it
    starts the server again."""
    for f in glob.glob(os.path.join(tgt, 'MenaProp-MCP.old-*.exe')) + [os.path.join(tgt, 'MenaProp-MCP.exe')]:
        try:
            os.remove(f)
        except FileNotFoundError:
            pass
        except OSError:
            if '.old-' not in os.path.basename(f):
                os.rename(f, os.path.join(tgt, 'MenaProp-MCP.old-%d.exe' % int(time.time())))


def install(payload, progress=lambda done, total, label: None, tgt=None):
    """Unpack payload (a zip of the program folder) into the install folder, then shortcuts and the Installed-apps
    entry. An existing installation is updated in place: only the program's own files are replaced."""
    tgt = tgt or target()
    if in_use(tgt):
        raise RuntimeError('MenaProp is open. Close it, then press Install again.')
    os.makedirs(tgt, exist_ok=True)
    base = os.path.realpath(tgt)
    with zipfile.ZipFile(payload) as z:
        items = [i for i in z.infolist() if not i.is_dir()]
        for i in items:                               # refuse a payload that would write outside the folder
            if not os.path.realpath(os.path.join(base, i.filename)).startswith(base + os.sep):
                raise RuntimeError('The installer file is damaged.')
        progress(0, 1, 'Preparing')
        _drop_mcp(tgt)
        for name in MANAGED:
            p = os.path.join(tgt, name)
            if os.path.isdir(p):
                shutil.rmtree(p)
            elif os.path.isfile(p):
                os.remove(p)
        total, done = sum(i.file_size for i in items) or 1, 0
        for i in items:
            z.extract(i, tgt)
            done += i.file_size
            progress(done, total, 'Copying files')
    exe = os.path.join(tgt, NAME + '.exe')
    if not os.path.isfile(exe):
        raise RuntimeError('The installer file is incomplete (MenaProp.exe is missing).')
    progress(1, 1, 'Adding shortcuts')
    made = [_make_shortcut(lnk, exe) for lnk in shortcuts()]
    _register(tgt, installed_version(tgt), total / 1024)
    try:                                              # Explorer forgets the icons it cached for the old exe and shortcuts
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)        # SHCNE_ASSOCCHANGED
    except (OSError, AttributeError):
        pass
    return {'target': tgt, 'exe': exe, 'shortcuts': all(made) and bool(made)}


def _same_exe_running(exe):
    """How many processes run this very exe (this one included)."""
    try:
        p = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command',
                            '@(Get-Process MenaProp -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $env:MP_EXE }).Count'],
                           env=dict(os.environ, MP_EXE=exe), capture_output=True, text=True, timeout=30, creationflags=NOWIN)
        return int((p.stdout or '1').strip() or 1)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 1


def _here():
    return os.path.dirname(os.path.abspath(sys.executable))


def uninstall_state():
    """'' when this exe is an installation that can be removed now, else the sentence that says why not."""
    here, reg = _here(), _registered()
    if not getattr(sys, 'frozen', False) or not reg or os.path.normcase(os.path.realpath(reg)) != os.path.normcase(os.path.realpath(here)):
        return 'This copy of MenaProp was not installed with MenaProp Setup, so there is nothing to remove.'
    if _same_exe_running(os.path.abspath(sys.executable)) > 1:
        return 'MenaProp is still open. Close it, then remove it again.'
    return ''


def remove_entries():
    """Shortcuts and the Installed-apps entry. The folder goes last, when this exe has ended (remove_folder_later)."""
    for lnk in shortcuts():
        try:
            os.remove(lnk)
        except OSError:
            pass
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG)
    except OSError:
        pass


def remove_folder_later():
    # This exe cannot delete its own folder while it runs: a hidden command waits a few seconds, then removes it.
    subprocess.Popen('taskkill /f /im MenaProp-MCP.exe >nul 2>&1 & ping -n 4 127.0.0.1 >nul & rmdir /s /q "%s"' % _here(), shell=True, cwd=os.environ.get('TEMP') or os.path.expanduser('~'),
                     creationflags=NOWIN | getattr(subprocess, 'DETACHED_PROCESS', 0), close_fds=True)


def uninstall(quiet=False, res_dir=None):
    """MenaProp.exe --uninstall (from Windows' Installed apps): removes the program, keeps the user's data.
    Normally a small window in the app's look asks first (app/uninstall.html in res_dir). quiet: no window and no
    question (QuietUninstallString); the exit code says what happened: 0 removed or cancelled, 1 could not."""
    if quiet:
        if uninstall_state():
            return 1
        remove_entries()
        remove_folder_later()
        return 0
    import webview
    import winctl
    state = {'removed': False, 'error': False}

    class Api(winctl.WindowApi):
        def info(self):
            return {'app': APP, 'blocked': uninstall_state(), 'version': installed_version(_here())}

        def remove(self):
            why = uninstall_state()
            if why:
                state['error'] = True
                return why
            remove_entries()
            state['removed'] = True
            return ''

    winctl.prepare()
    win = webview.create_window('Remove MenaProp', os.path.join(res_dir or _here(), 'uninstall.html'), width=560, height=300,
                                resizable=False, background_color='#FAFAF9', frameless=True, easy_drag=False, js_api=Api())
    win.events.shown += lambda: winctl.round_corners(win)
    probe = os.environ.get('MP_UNINSTALL_SELFTEST')            # a file path: press Remove, report, close (for testing)
    if probe:
        import threading
        import time

        def check():
            time.sleep(4)
            out = win.evaluate_js("(async () => { document.getElementById('go').click(); await new Promise(r => setTimeout(r, 2500));"
                                  " return JSON.stringify({title: document.getElementById('h').textContent, buttons: document.querySelectorAll('#winctl button').length}); })()")
            time.sleep(4)
            out = win.evaluate_js("JSON.stringify({title: document.getElementById('h').textContent, text: document.getElementById('p').textContent})")
            with open(probe, 'w', encoding='utf-8') as f:
                f.write(out or '{}')
            win.destroy()
        threading.Thread(target=check, daemon=True).start()
    webview.start(gui='edgechromium', icon=winctl.icon(res_dir or _here()))
    if state['removed']:
        remove_folder_later()
    return 1 if state['error'] and not state['removed'] else 0
