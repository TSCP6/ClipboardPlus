"""Render the tray icon (clipboardplus.app.make_icon) into an .ico file for the exe."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

app = QGuiApplication([])

from clipboardplus.app import make_icon  # noqa: E402

out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'build' / 'icon.ico'
out.parent.mkdir(parents=True, exist_ok=True)
pix = make_icon().pixmap(QSize(256, 256))
if not pix.save(str(out), 'ICO'):
    sys.exit(f'failed to write {out}')
print(out)
