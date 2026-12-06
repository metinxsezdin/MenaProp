# The app's own window frame (2026-12-06): the windows have no Windows title bar, so the page draws the minimise /
# maximise / close buttons and a resize corner, and asks the window for them through this object (window.pywebview.api).
# Used by app/main.py (MenaProp.exe) and setup/setup_main.py (MenaProp-Setup.exe).
# Only methods may be public: pywebview walks every public attribute of a js_api object, and walking a Window object
# from there froze the window on start.
import ctypes
import os


def prepare():
    """Before the first window is made: only the bar itself drags the window, not the buttons inside it."""
    import webview
    webview.settings['DRAG_REGION_DIRECT_TARGET_ONLY'] = True
    try:                       # our own taskbar identity, so Windows never shows an icon it remembered for the exe path
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('MenaProp.App')
    except (OSError, AttributeError):
        pass


def icon(res_dir):
    """The app's .ico for webview.start(icon=...): every size, instead of the one size taken from the exe."""
    p = os.path.join(res_dir, 'menaprop.ico')
    return p if os.path.isfile(p) else None


def round_corners(window):
    """Windows 11 draws a borderless window with square corners and no shadow unless asked. Older Windows ignores it."""
    try:
        hwnd = int(str(window.native.Handle))
        pref = ctypes.c_int(2)                                    # DWMWCP_ROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 33, ctypes.byref(pref), ctypes.sizeof(pref))
    except Exception:  # noqa: BLE001  cosmetic only
        pass


def clamp_bounds(x, y, width, height, edge='', min_w=640, min_h=480):
    """Fit a resized window rectangle to the minimum size, keeping the opposite edge fixed on left / top drags."""
    min_w, min_h = max(int(min_w), 640), max(int(min_h), 480)
    x, y, w, h = int(x), int(y), int(width), int(height)
    nw, nh = max(w, min_w), max(h, min_h)
    nx = (x + w) - nw if 'w' in edge else x
    ny = (y + h) - nh if 'n' in edge else y
    return nx, ny, nw, nh


class WindowApi:
    def _win(self):
        import webview
        return webview.windows[0]

    def _on_ui(self, fn):
        """Run fn on the window's own thread (WinForms objects may only be touched there)."""
        from System import Action
        form = self._win().native
        form.Invoke(Action(fn))

    def _has_form(self, win):
        return getattr(win, 'native', None) is not None and hasattr(win.native, 'Invoke')

    def win_minimize(self):
        self._win().minimize()

    def win_close(self):
        self._win().destroy()

    def win_toggle_max(self):
        """Maximise to the work area (a borderless window would otherwise cover the taskbar), or restore.
        Returns True when the window is maximised afterwards."""
        state = {}

        def work():
            from System.Drawing import Rectangle
            from System.Windows.Forms import FormWindowState, Screen
            form = self._win().native
            if form.WindowState == FormWindowState.Maximized:
                form.WindowState = FormWindowState.Normal
                state['max'] = False
            else:
                scr = Screen.FromHandle(form.Handle)
                wa, b = scr.WorkingArea, scr.Bounds
                form.MaximizedBounds = Rectangle(wa.X - b.X, wa.Y - b.Y, wa.Width, wa.Height)
                form.WindowState = FormWindowState.Maximized
                state['max'] = True
        self._on_ui(work)
        return bool(state.get('max'))

    def win_rect(self):
        """[width, height] of the window in the units win_resize takes."""
        b = self.win_bounds()
        return [b[2], b[3]]

    def win_bounds(self):
        """[x, y, width, height] of the window in the units win_set_bounds takes."""
        win = self._win()
        if not self._has_form(win):
            return [int(win.x), int(win.y), int(win.width), int(win.height)]
        out = {}

        def work():
            form = win.native
            out['b'] = [int(form.Left), int(form.Top), int(form.Width), int(form.Height)]
        self._on_ui(work)
        return out.get('b') or [0, 0, 0, 0]

    def win_resize(self, width, height):
        """The resize corner: set the window's size (never under the window's minimum size)."""
        b = self.win_bounds()
        self.win_set_bounds(b[0], b[1], width, height, 'se')

    def win_set_bounds(self, x, y, width, height, edge=''):
        """Move and resize the window from any edge or corner, clamped to its minimum size. Ignored while maximised."""
        win = self._win()
        if not self._has_form(win):
            if getattr(win, 'maximized', False):
                return
            ms = getattr(win, 'min_size', None) or (0, 0)
            nx, ny, nw, nh = clamp_bounds(x, y, width, height, edge, ms[0], ms[1])
            if (nx, ny) != (int(win.x), int(win.y)):
                win.move(nx, ny)
            if (nw, nh) != (int(win.width), int(win.height)):
                win.resize(nw, nh)
            return

        def work():
            from System.Drawing import Rectangle
            from System.Windows.Forms import FormWindowState
            form = win.native
            if form.WindowState == FormWindowState.Maximized:
                return
            m = form.MinimumSize
            nx, ny, nw, nh = clamp_bounds(x, y, width, height, edge, m.Width, m.Height)
            if (nx, ny, nw, nh) != (int(form.Left), int(form.Top), int(form.Width), int(form.Height)):
                form.Bounds = Rectangle(nx, ny, nw, nh)            # one call so the opposite edge never jitters
        self._on_ui(work)

    def pick_folder(self):
        """Windows' folder picker. Returns the path, or '' when the user closed it."""
        import webview
        dialog = getattr(getattr(webview, 'FileDialog', None), 'FOLDER', None) or webview.FOLDER_DIALOG
        got = self._win().create_file_dialog(dialog)
        return (got[0] if got else '') or ''

    def pick_models(self):
        """Windows' file picker for model files (.glb / .fbx), several at once. Returns a list of paths."""
        import webview
        dialog = getattr(getattr(webview, 'FileDialog', None), 'OPEN', None) or webview.OPEN_DIALOG
        got = self._win().create_file_dialog(dialog, allow_multiple=True, file_types=('3D models (*.glb;*.fbx)',))
        return [str(p) for p in (got or [])]

    def pick_file(self):
        """Windows' file picker for a program (.exe). Returns the path, or '' when the user closed it."""
        import webview
        dialog = getattr(getattr(webview, 'FileDialog', None), 'OPEN', None) or webview.OPEN_DIALOG
        got = self._win().create_file_dialog(dialog, file_types=('Programs (*.exe)',))
        return (got[0] if got else '') or ''
