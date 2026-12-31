"""Bring the previously active window back and paste into it."""
import ctypes
from ctypes import wintypes

_user32 = ctypes.WinDLL('user32', use_last_error=True)
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.SetForegroundWindow.argtypes = [wintypes.HWND]
_user32.IsWindow.argtypes = [wintypes.HWND]
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]

VK_CONTROL = 0x11
VK_V = 0x56
KEYEVENTF_KEYUP = 0x0002

# Shell surfaces that are not meaningful paste targets.
_SHELL_CLASSES = {'Shell_TrayWnd', 'Shell_SecondaryTrayWnd', 'Progman', 'WorkerW',
                  'NotifyIconOverflowWindow', 'TopLevelWindowForOverflowXamlIsland'}


def foreground_window() -> int:
    return _user32.GetForegroundWindow() or 0


class _GUITHREADINFO(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('flags', wintypes.DWORD),
                ('hwndActive', wintypes.HWND), ('hwndFocus', wintypes.HWND),
                ('hwndCapture', wintypes.HWND), ('hwndMenuOwner', wintypes.HWND),
                ('hwndMoveSize', wintypes.HWND), ('hwndCaret', wintypes.HWND),
                ('rcCaret', wintypes.RECT)]


_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(_GUITHREADINFO)]
_user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]


def caret_position(hwnd: int) -> tuple[int, int, int] | None:
    """Screen position (x, bottom y, height) of the text caret in hwnd's thread, in physical pixels.

    Only classic Win32 edit controls expose it; browsers/Electron usually return None.
    """
    if not hwnd:
        return None
    info = _GUITHREADINFO(cbSize=ctypes.sizeof(_GUITHREADINFO))
    tid = _user32.GetWindowThreadProcessId(hwnd, None)
    if not _user32.GetGUIThreadInfo(tid, ctypes.byref(info)) or not info.hwndCaret:
        return None
    rc = info.rcCaret
    if rc.right == rc.left and rc.bottom == rc.top:
        return None
    pt = wintypes.POINT(rc.left, rc.bottom)
    _user32.ClientToScreen(info.hwndCaret, ctypes.byref(pt))
    return pt.x, pt.y, rc.bottom - rc.top


def is_paste_target(hwnd: int) -> bool:
    if not hwnd or not _user32.IsWindow(hwnd):
        return False
    buf = ctypes.create_unicode_buffer(256)
    _user32.GetClassNameW(hwnd, buf, 256)
    return buf.value not in _SHELL_CLASSES


def activate(hwnd: int):
    if hwnd:
        _user32.SetForegroundWindow(hwnd)


def send_ctrl_v():
    _user32.keybd_event(VK_CONTROL, 0, 0, 0)
    _user32.keybd_event(VK_V, 0, 0, 0)
    _user32.keybd_event(VK_V, 0, KEYEVENTF_KEYUP, 0)
    _user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
