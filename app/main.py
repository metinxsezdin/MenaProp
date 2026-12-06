# MenaProp desktop app entry (2026-12-05): MenaProp.exe, or python app/main.py.
# Opens the app in its own window (pywebview on Microsoft Edge WebView2, no browser, no console).
# The same exe also runs the pipeline steps the app starts, so a machine needs no separate Python:
#   MenaProp.exe --run-prop <run_prop.py arguments>     (one job after the Tripo step)
#   MenaProp.exe --run-hidden <run_hidden.py arguments> (Substance Painter on a hidden desktop)
#   MenaProp.exe --ben2 <image> <out.png>              (one BEN2 cut-out, a check; app/ben2.py)
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FROZEN = bool(getattr(sys, 'frozen', False))


def _with_root():
    """Make run_prop / run_hidden importable when running from source."""
    sys.path.insert(0, HERE)
    import server  # noqa: F401  (finds the package root)
    sys.path.insert(0, server.ROOT)
    sys.path.insert(0, os.path.join(server.ROOT, 'substance'))
    return server


def dispatch():
    for flag, module in (('--run-prop', 'run_prop'), ('--run-hidden', 'run_hidden'), ('--ben2', 'ben2')):
        if len(sys.argv) > 1 and sys.argv[1] == flag:
            server = _with_root()
            os.environ.setdefault('PROP_ROOT', server.ROOT)
            server.fix_streams()
            mod = __import__(module)
            sys.argv = [module] + sys.argv[2:]
            sys.exit(mod.main())
    return False


def main():
    dispatch()
    if len(sys.argv) > 1 and sys.argv[1] == '--uninstall':
        if '--tag' in sys.argv[:-1]:               # a separately named test installation (see app/installed.py)
            os.environ['MENAPROP_INSTALL_TAG'] = sys.argv[sys.argv.index('--tag') + 1]
        sys.path.insert(0, HERE)
        import installed
        res = os.path.join(getattr(sys, '_MEIPASS', ''), 'app') if FROZEN else HERE
        sys.exit(installed.uninstall(quiet='--quiet' in sys.argv, res_dir=res))
    server = _with_root()
    server.fix_streams()
    inst = server.running_instance()
    import webview
    import winctl
    winctl.prepare()
    if inst:                                   # already running: open one more window on the same app
        url, stop = 'http://127.0.0.1:%d/?t=%s' % (inst['port'], inst['token']), (lambda: None)
    else:
        url, stop = server.start()
    if '--setup' in sys.argv[1:]:              # opened by MenaProp-Setup.exe: go on with the first-run checklist
        url += '&setup=1'
    # no Windows title bar: the page draws its own minimise / maximise / close buttons (app/winctl.py, winctl.js)
    win = webview.create_window('MenaProp %s' % server.VERSION, url, width=1360, height=920, min_size=(900, 620),
                                background_color='#ECECEC', text_select=True, frameless=True, easy_drag=False,
                                js_api=winctl.WindowApi())
    win.events.shown += lambda: winctl.round_corners(win)
    try:
        webview.start(gui='edgechromium', private_mode=False, icon=winctl.icon(server.RES),
                      storage_path=os.path.join(server.APP_DIR, 'webview'))
    finally:
        stop()


if __name__ == '__main__':
    main()
