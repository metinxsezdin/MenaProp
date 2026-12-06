# Run one Substance Painter job out of sight, and make sure Painter is closed afterwards.
#   python run_hidden.py --job <job.json> [--timeout-min 15] [--visible]
#   python run_hidden.py --zbrush <script.py> --job <job.json> ...   the same for ZBrush (2026-12-06): ZBrush.exe -script
#     <script.py> <job.json>; the script writes done.json next to job.json and ends ZBrush with sys.exit (zbrush/).
# Called by run_prop.painter_job. Python standard library only (ctypes). The idea of a separate Windows desktop and of
# PrintWindow screenshots comes from the hidden_painter tool in the dcc-mcp Painter adapter (MIT); this is our own code.
#
# What it guarantees:
#   - Painter opens on its own hidden desktop: no window appears on the user's screen, focus is never taken.
#   - Painter and every process it starts are put in a Windows Job Object with KILL_ON_JOB_CLOSE.
#     When this script ends for ANY reason (job done, timeout, error, Ctrl+C, or even this script being killed),
#     Windows closes the job and kills Painter and its children. Nothing can stay running invisibly.
#   - Normal end: the Painter hook writes done.json and closes Painter itself; we wait up to 60 s, then kill.
#   - Timeout (default 15 min): a screenshot of the hidden Painter window is saved as hung_<time>.png for
#     diagnosis, Painter is killed, and done.json records the timeout.
#   - Only the Painter this script started is ever touched. A Painter the user opened is never closed.
import argparse
import ctypes
import json
import os
import struct
import sys
import threading
import time
import zlib
from ctypes import wintypes

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
u32 = ctypes.WinDLL('user32', use_last_error=True)
g32 = ctypes.WinDLL('gdi32', use_last_error=True)

CREATE_SUSPENDED = 0x4
CREATE_UNICODE_ENVIRONMENT = 0x400
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JobObjectBasicAccountingInformation = 1
JobObjectExtendedLimitInformation = 9
GENERIC_ALL = 0x10000000
WAIT_TIMEOUT = 0x102
DESKTOP_NAME = 'MenaPropPainter'


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [('cb', wintypes.DWORD), ('lpReserved', wintypes.LPWSTR), ('lpDesktop', wintypes.LPWSTR),
                ('lpTitle', wintypes.LPWSTR), ('dwX', wintypes.DWORD), ('dwY', wintypes.DWORD),
                ('dwXSize', wintypes.DWORD), ('dwYSize', wintypes.DWORD), ('dwXCountChars', wintypes.DWORD),
                ('dwYCountChars', wintypes.DWORD), ('dwFillAttribute', wintypes.DWORD), ('dwFlags', wintypes.DWORD),
                ('wShowWindow', wintypes.WORD), ('cbReserved2', wintypes.WORD), ('lpReserved2', ctypes.c_void_p),
                ('hStdInput', wintypes.HANDLE), ('hStdOutput', wintypes.HANDLE), ('hStdError', wintypes.HANDLE)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [('hProcess', wintypes.HANDLE), ('hThread', wintypes.HANDLE),
                ('dwProcessId', wintypes.DWORD), ('dwThreadId', wintypes.DWORD)]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ('ReadOperationCount', 'WriteOperationCount', 'OtherOperationCount',
                                                  'ReadTransferCount', 'WriteTransferCount', 'OtherTransferCount')]


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [('PerProcessUserTimeLimit', ctypes.c_longlong), ('PerJobUserTimeLimit', ctypes.c_longlong),
                ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD), ('SchedulingClass', wintypes.DWORD)]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [('BasicLimitInformation', JOBOBJECT_BASIC_LIMIT_INFORMATION), ('IoInfo', IO_COUNTERS),
                ('ProcessMemoryLimit', ctypes.c_size_t), ('JobMemoryLimit', ctypes.c_size_t),
                ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]


class JOBOBJECT_BASIC_ACCOUNTING_INFORMATION(ctypes.Structure):
    _fields_ = [('TotalUserTime', ctypes.c_longlong), ('TotalKernelTime', ctypes.c_longlong),
                ('ThisPeriodTotalUserTime', ctypes.c_longlong), ('ThisPeriodTotalKernelTime', ctypes.c_longlong),
                ('TotalPageFaultCount', wintypes.DWORD), ('TotalProcesses', wintypes.DWORD),
                ('ActiveProcesses', wintypes.DWORD), ('TotalTerminatedProcesses', wintypes.DWORD)]


k32.CreateJobObjectW.restype = wintypes.HANDLE
k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
k32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
k32.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL,
                               wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(STARTUPINFOW),
                               ctypes.POINTER(PROCESS_INFORMATION)]
k32.ResumeThread.argtypes = [wintypes.HANDLE]
k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
k32.WaitForSingleObject.restype = wintypes.DWORD
k32.CloseHandle.argtypes = [wintypes.HANDLE]
u32.CreateDesktopW.restype = wintypes.HANDLE
u32.CreateDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
u32.OpenDesktopW.restype = wintypes.HANDLE
u32.OpenDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
u32.CloseDesktop.argtypes = [wintypes.HANDLE]
u32.SetThreadDesktop.argtypes = [wintypes.HANDLE]
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
u32.EnumDesktopWindows.argtypes = [wintypes.HANDLE, WNDENUMPROC, wintypes.LPARAM]
u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
u32.IsWindowVisible.argtypes = [wintypes.HWND]
u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
u32.GetDC.argtypes = [wintypes.HWND]
u32.GetDC.restype = wintypes.HDC
u32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
u32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
g32.CreateCompatibleDC.argtypes = [wintypes.HDC]
g32.CreateCompatibleDC.restype = wintypes.HDC
g32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
g32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
g32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
g32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
g32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
g32.DeleteDC.argtypes = [wintypes.HDC]


def log(msg):
    print(time.strftime('%H:%M:%S ') + msg, flush=True)


def painter_exe():
    p = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'PropPipeline', 'config.json')
    try:
        with open(p, encoding='utf-8-sig') as f:
            exe = json.load(f).get('painter', '')
    except (OSError, ValueError):
        exe = ''
    if not exe or not os.path.isfile(exe):
        sys.exit('run_hidden: Painter not found in %s (open the MenaProp setup and check again)' % p)
    return os.path.normpath(exe)


def zbrush_exe():
    p = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'PropPipeline', 'config.json')
    try:
        with open(p, encoding='utf-8-sig') as f:
            exe = json.load(f).get('zbrush', '')
    except (OSError, ValueError):
        exe = ''
    if not exe or not os.path.isfile(exe):
        sys.exit('run_hidden: ZBrush not found in %s (open the MenaProp setup and check again)' % p)
    return os.path.normpath(exe)


def make_job_object():
    job = k32.CreateJobObjectW(None, None)
    if not job:
        raise OSError(ctypes.get_last_error(), 'CreateJobObject failed')
    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k32.SetInformationJobObject(job, JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info)):
        raise OSError(ctypes.get_last_error(), 'SetInformationJobObject failed')
    return job


def active_processes(job):
    acc = JOBOBJECT_BASIC_ACCOUNTING_INFORMATION()
    if k32.QueryInformationJobObject(job, JobObjectBasicAccountingInformation, ctypes.byref(acc), ctypes.sizeof(acc), None):
        return acc.ActiveProcesses
    return -1


def env_block(extra):
    env = dict(os.environ)
    env.update(extra)
    text = ''.join('%s=%s\0' % (k, v) for k, v in sorted(env.items(), key=lambda kv: kv[0].upper())) + '\0'
    return ctypes.create_unicode_buffer(text, len(text))


def png_bytes(w, h, bgra):
    rows = bytearray()
    for y in range(h):
        row = bgra[y * w * 4:(y + 1) * w * 4]
        rows.append(0)
        for x in range(0, len(row), 4):
            rows += bytes((row[x + 2], row[x + 1], row[x]))
    chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(bytes(rows), 6)) + chunk(b'IEND', b''))


def screenshot(pid, out_png, desktop_name):
    """PrintWindow of the largest visible window of `pid` on the hidden desktop (must run on that desktop)."""
    result = {}

    def run():
        desk = u32.OpenDesktopW(desktop_name, 0, False, GENERIC_ALL) if desktop_name else None
        try:
            if desktop_name and (not desk or not u32.SetThreadDesktop(desk)):
                result['err'] = 'cannot attach to the hidden desktop'
                return
            wins = []

            def cb(hwnd, _):
                owner = wintypes.DWORD()
                u32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                if owner.value == pid and u32.IsWindowVisible(hwnd):
                    r = wintypes.RECT()
                    u32.GetWindowRect(hwnd, ctypes.byref(r))
                    wins.append(((r.right - r.left) * (r.bottom - r.top), hwnd, r.right - r.left, r.bottom - r.top))
                return True
            u32.EnumDesktopWindows(desk, WNDENUMPROC(cb), 0)
            if not wins:
                result['err'] = 'no visible Painter window'
                return
            _, hwnd, w, h = max(wins)
            hdc = u32.GetDC(hwnd)
            mem = g32.CreateCompatibleDC(hdc)
            bmp = g32.CreateCompatibleBitmap(hdc, w, h)
            g32.SelectObject(mem, bmp)
            u32.PrintWindow(hwnd, mem, 2)                      # PW_RENDERFULLCONTENT: includes GPU-drawn viewports
            header = (ctypes.c_uint32 * 10)(40, w, (-h) & 0xFFFFFFFF, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
            buf = ctypes.create_string_buffer(w * h * 4)
            g32.GetDIBits(mem, bmp, 0, h, buf, header, 0)
            g32.DeleteObject(bmp)
            g32.DeleteDC(mem)
            u32.ReleaseDC(hwnd, hdc)
            with open(out_png, 'wb') as f:
                f.write(png_bytes(w, h, buf.raw))
            result['ok'] = '%dx%d' % (w, h)
        finally:
            if desk:
                u32.CloseDesktop(desk)

    t = threading.Thread(target=run)
    t.start()
    t.join(30)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--job', required=True)
    ap.add_argument('--timeout-min', type=float, default=15)
    ap.add_argument('--grace-s', type=float, default=60)
    ap.add_argument('--visible', action='store_true', help='show Painter on the normal desktop (debugging)')
    ap.add_argument('--zbrush', metavar='SCRIPT', help='run ZBrush with this script instead of Painter')
    a = ap.parse_args()
    app = 'ZBrush' if a.zbrush else 'Painter'

    job_path = os.path.abspath(a.job)
    out_dir = os.path.dirname(job_path)
    done = os.path.join(out_dir, 'done.json')
    # folder with prop_fakebake.py for Painter; inside MenaProp.exe __file__ is in the bundle, so use the package root
    root = os.environ.get('PROP_ROOT')
    tools = os.path.join(root, 'substance') if root and os.path.isfile(os.path.join(root, 'substance', 'prop_fakebake.py')) \
        else os.path.dirname(os.path.abspath(__file__))
    exe = zbrush_exe() if a.zbrush else painter_exe()
    started = time.time()

    desk = None
    desktop_name = None
    if not a.visible:
        desktop_name = '%s_%d' % (DESKTOP_NAME, os.getpid())
        desk = u32.CreateDesktopW(desktop_name, None, None, 0, GENERIC_ALL, None)
        if not desk:
            raise OSError(ctypes.get_last_error(), 'CreateDesktop failed')
    job = make_job_object()
    pi = PROCESS_INFORMATION()
    try:
        si = STARTUPINFOW()
        si.cb = ctypes.sizeof(si)
        if desktop_name:
            si.lpDesktop = 'WinSta0\\' + desktop_name
        if a.zbrush:
            cmd = ctypes.create_unicode_buffer('"%s" -script "%s" "%s"' % (exe, os.path.abspath(a.zbrush), job_path))
            env = env_block({})
        else:
            cmd = ctypes.create_unicode_buffer('"%s" --disable-modal-popup --disable-version-checking' % exe)
            env = env_block({'PROP_JOB': job_path, 'PROP_TOOLS': tools})
        # cwd = Painter's own folder (from the package folder Painter would load the repo copy of the hook instead)
        if not k32.CreateProcessW(None, cmd, None, None, False, CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT,
                                  env, os.path.dirname(exe), ctypes.byref(si), ctypes.byref(pi)):
            raise OSError(ctypes.get_last_error(), 'CreateProcess failed')
        if not k32.AssignProcessToJobObject(job, pi.hProcess):          # before it runs: its children inherit the job
            err = ctypes.get_last_error()
            k32.TerminateProcess(pi.hProcess, 1)                           # never leave an unguarded Painter behind
            raise OSError(err, 'AssignProcessToJobObject failed')
        k32.ResumeThread(pi.hThread)
        log('%s started %s (pid %d), job %s' % (app, 'on a hidden desktop' if desktop_name else 'visibly', pi.dwProcessId, job_path))

        outcome = 'timeout'
        deadline = started + a.timeout_min * 60
        while time.time() < deadline:
            if k32.WaitForSingleObject(pi.hProcess, 2000) != WAIT_TIMEOUT:
                outcome = 'exited'
                break
            if os.path.isfile(done) and os.path.getmtime(done) >= started:
                outcome = 'done'
                break

        if outcome == 'done':
            log('job finished, waiting up to %d s for %s to close itself' % (a.grace_s, app))
            if k32.WaitForSingleObject(pi.hProcess, int(a.grace_s * 1000)) == WAIT_TIMEOUT:
                log('%s did not close in time: closing it' % app)
        elif outcome == 'exited':
            log('%s closed by itself' % app)
            if not (os.path.isfile(done) and os.path.getmtime(done) >= started):
                with open(done, 'w', encoding='utf-8') as f:
                    json.dump({'ok': False, 'error': '%s exited before the job finished (crash or refused job)' % app}, f, indent=1)
        else:
            shot = os.path.join(out_dir, time.strftime('hung_%H%M%S.png'))
            r = screenshot(pi.dwProcessId, shot, desktop_name)
            log('TIMEOUT after %s min: screenshot %s %s' % (('%g' % a.timeout_min), shot, r.get('ok') or r.get('err')))
            with open(done, 'w', encoding='utf-8') as f:
                json.dump({'ok': False, 'error': 'timeout after %g min; %s was closed' % (a.timeout_min, app),
                           'screenshot': shot if r.get('ok') else ''}, f, indent=1)
    finally:
        # The guarantee: whatever happened above, nothing started for this job keeps running.
        k32.TerminateJobObject(job, 1)
        for _ in range(50):
            if active_processes(job) == 0:
                break
            time.sleep(0.1)
        left = active_processes(job)
        for h in (pi.hThread, pi.hProcess):
            if h:
                k32.CloseHandle(h)
        k32.CloseHandle(job)
        if desk:
            u32.CloseDesktop(desk)
        log('cleanup: %s' % ('all %s processes closed' % app if left == 0 else 'WARNING %d process(es) still listed' % left))
    try:
        with open(done, encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {'ok': False}
    log('result: %s' % ('OK' if d.get('ok') else 'FAILED %s %s' % (d.get('error', ''), d.get('checks_failed', ''))))
    return 0 if d.get('ok') else 1


if __name__ == '__main__':
    sys.exit(main())
