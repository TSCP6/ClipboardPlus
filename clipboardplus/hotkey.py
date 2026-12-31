"""System-wide hotkey via RegisterHotKey, delivered through a Qt native event filter."""
import ctypes
import logging
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

_user32 = ctypes.WinDLL('user32', use_last_error=True)
_user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
_user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
VK_V = 0x56

# Tried in order; the first one Windows lets us register wins.
CANDIDATES = [
    ('Win+V', MOD_WIN, VK_V),
    ('Ctrl+Alt+V', MOD_CONTROL | MOD_ALT, VK_V),
]
_HOTKEY_ID = 0xC1B0

log = logging.getLogger(__name__)


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def nativeEventFilter(self, event_type, message):
        # RegisterHotKey(NULL, ...) posts a thread message, which Qt reports as
        # "windows_dispatcher_MSG"; window messages arrive as "windows_generic_MSG".
        if bytes(event_type) in (b'windows_dispatcher_MSG', b'windows_generic_MSG'):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == _HOTKEY_ID:
                self.callback()
                return True, 0
        return False, 0


class GlobalHotkey(QObject):
    activated = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.label = ''
        self._filter = _Filter(self.activated.emit)
        QCoreApplication.instance().installNativeEventFilter(self._filter)

    def register(self) -> str:
        """Register the first available hotkey; returns its label ('' if none worked)."""
        for label, mods, vk in CANDIDATES:
            if _user32.RegisterHotKey(None, _HOTKEY_ID, mods | MOD_NOREPEAT, vk):
                self.label = label
                return label
            log.warning('RegisterHotKey %s failed: %s', label, ctypes.get_last_error())
        return ''

    def unregister(self):
        if self.label:
            _user32.UnregisterHotKey(None, _HOTKEY_ID)
            self.label = ''
