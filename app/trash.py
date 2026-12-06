# The Windows Recycle Bin (2026-12-06): a deleted object's working folder goes there, so it can still be restored
# from the desktop's Recycle Bin. Only for folders on this computer's own disks: on a network or cloud drive Windows
# would erase it for good, so that is refused (the caller says where the folder still is).
import ctypes
import os
import sys

DRIVE_FIXED = 3


def local_disk(path):
    if sys.platform != 'win32':
        return False
    root = os.path.splitdrive(os.path.abspath(path))[0] + '\\'
    return ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(root)) == DRIVE_FIXED


def recycle(path):
    """Send a file or folder to the Recycle Bin. Raises OSError when it did not go."""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        return
    if not local_disk(path):
        raise OSError('%s is not on this computer\'s own disk, so it cannot go to the Recycle Bin' % path)
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [('hwnd', wintypes.HWND), ('wFunc', wintypes.UINT), ('pFrom', wintypes.LPCWSTR), ('pTo', wintypes.LPCWSTR),
                    ('fFlags', ctypes.c_ushort), ('fAnyOperationsAborted', wintypes.BOOL), ('hNameMappings', ctypes.c_void_p),
                    ('lpszProgressTitle', wintypes.LPCWSTR)]

    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI, FOF_WANTNUKEWARNING = 3, 0x4, 0x10, 0x40, 0x400, 0x4000
    # WANTNUKEWARNING: if the Recycle Bin cannot take it (turned off, too big), Windows asks before erasing it for good
    op = SHFILEOPSTRUCTW(None, FO_DELETE, path + '\0', None,
                         FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI | FOF_WANTNUKEWARNING, False, None, None)
    r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if r or op.fAnyOperationsAborted or os.path.exists(path):
        raise OSError('Windows did not move %s to the Recycle Bin (code %s)' % (path, r))
