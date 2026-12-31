"""Watch the system clipboard and store new content."""
import logging

from PySide6.QtCore import QBuffer, QIODevice, QObject, QTimer, Signal
from PySide6.QtGui import QClipboard

from .storage import Storage

# Marks clipboard data written by ClipboardPlus itself, so it is not captured again.
OWN_MIME = 'application/x-clipboardplus'
# Set by password managers etc. to ask clipboard tools not to record the content.
_EXCLUDE_HINT = 'ExcludeClipboardContentFromMonitorProcessing'

log = logging.getLogger(__name__)


class ClipboardMonitor(QObject):
    captured = Signal()

    def __init__(self, storage: Storage, clipboard: QClipboard, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.clipboard = clipboard
        # Clipboard owners often fire several change notifications; read once after they settle.
        self._timer = QTimer(self, singleShot=True, interval=80)
        self._timer.timeout.connect(self._read)
        clipboard.dataChanged.connect(self._timer.start)

    def _read(self):
        try:
            mime = self.clipboard.mimeData()
            if mime is None or mime.hasFormat(OWN_MIME):
                return
            if any(_EXCLUDE_HINT in f for f in mime.formats()):
                return

            text = mime.text() if mime.hasText() else ''
            if mime.hasImage() and not text.strip():
                png = self._image_png()
                if png:
                    self.storage.capture_image(png)
                    self.captured.emit()
            elif text.strip():
                self.storage.capture_text(text)
                self.captured.emit()
        except Exception:
            log.exception('failed to capture clipboard')

    def _image_png(self) -> bytes:
        image = self.clipboard.image()
        if image.isNull():
            return b''
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buf, 'PNG')
        return bytes(buf.data())
