"""Windows session helpers: reboot detection and autostart."""
import ctypes
import json
import struct
import sys
import time
import winreg
from ctypes import wintypes
from pathlib import Path

_kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
_advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)

_kernel32.GetTickCount64.restype = ctypes.c_uint64
_kernel32.GetCurrentProcess.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
_advapi32.GetTokenInformation.argtypes = [
    wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]

_TOKEN_QUERY = 0x0008
_TOKEN_STATISTICS = 10
_BOOT_TOLERANCE = 120  # seconds

RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
APP_NAME = 'ClipboardPlus'


def _logon_id() -> str:
    """LUID of the current logon session; changes on every sign-in.

    Needed because with Fast Startup a shutdown does not reset the tick count.
    """
    token = wintypes.HANDLE()
    if not _advapi32.OpenProcessToken(_kernel32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)):
        return ''
    try:
        buf = ctypes.create_string_buffer(64)
        size = wintypes.DWORD()
        if not _advapi32.GetTokenInformation(token, _TOKEN_STATISTICS, buf, len(buf), ctypes.byref(size)):
            return ''
        low, high = struct.unpack_from('<Il', buf.raw, 8)  # TOKEN_STATISTICS.AuthenticationId
        return f'{high:x}:{low:x}'
    finally:
        _kernel32.CloseHandle(token)


def current_session() -> dict:
    return {'logon': _logon_id(), 'boot': time.time() - _kernel32.GetTickCount64() / 1000}


def is_new_session(stored: str, now: dict) -> bool:
    """True if the machine rebooted (or the user signed in again) since `stored` was saved."""
    try:
        old = json.loads(stored)
    except (ValueError, TypeError):
        return True
    return old.get('logon') != now['logon'] or abs(old.get('boot', 0) - now['boot']) > _BOOT_TOLERANCE


AUTOSTART_FLAG = '--autostart'


def autostart_command() -> str:
    if getattr(sys, 'frozen', False):          # packaged ClipboardPlus.exe
        return f'"{sys.executable}" {AUTOSTART_FLAG}'
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    script = Path(__file__).resolve().parents[1] / 'run.pyw'
    return f'"{pythonw}" "{script}" {AUTOSTART_FLAG}'


def _autostart_value() -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, APP_NAME)[0]
    except OSError:
        return None


def is_autostart() -> bool:
    return _autostart_value() is not None


def refresh_autostart():
    """The exe was moved or replaced the python launcher: point the existing Run entry at it."""
    value = _autostart_value()
    if value is not None and value != autostart_command():
        set_autostart(True)


def set_autostart(enabled: bool):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except OSError:
                pass
