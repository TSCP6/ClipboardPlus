"""Application entry: single instance, tray icon, startup clearing, hotkey and paste flow."""
import faulthandler
import json
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QMimeData, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QSystemTrayIcon
from qfluentwidgets import SystemTrayMenu, Theme, setTheme

from . import paster, session
from .hotkey import GlobalHotkey
from .monitor import OWN_MIME, ClipboardMonitor
from .storage import Item, Storage
from .ui.window import ClipWindow

DATA_DIR = Path(os.environ.get('APPDATA', Path.home())) / 'ClipboardPlus'
SERVER_NAME = f'ClipboardPlus-{os.environ.get("USERNAME", "user")}'

log = logging.getLogger('clipboardplus')


def _setup_logging():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(DATA_DIR / 'log.txt', maxBytes=512_000, backupCount=1, encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(name)s: %(message)s'))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    sys.excepthook = lambda *exc: log.critical('unhandled exception', exc_info=exc)
    # native crashes (access violations inside Qt) bypass logging; dump their tracebacks too
    global _crash_file
    _crash_file = open(DATA_DIR / 'crash.txt', 'a', encoding='utf-8')
    faulthandler.enable(_crash_file)


def _notify_running_instance() -> bool:
    """If another instance is running, ask it to show its window and return True."""
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if not sock.waitForConnected(300):
        return False
    sock.write(b'show')
    sock.flush()
    sock.waitForBytesWritten(300)
    sock.disconnectFromServer()
    return True


def make_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 128, 256):
        pix = QPixmap(size, size)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = size / 32
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 120, 212))
        p.drawRoundedRect(QRectF(5 * s, 4 * s, 22 * s, 26 * s), 4 * s, 4 * s)
        p.setBrush(QColor(255, 255, 255))
        p.drawRoundedRect(QRectF(11 * s, 2 * s, 10 * s, 6 * s), 2 * s, 2 * s)
        p.setPen(QPen(QColor(255, 255, 255), max(1.0, 2 * s), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for y, x2 in ((14, 22), (19, 22), (24, 17)):
            p.drawLine(QPointF(10 * s, y * s), QPointF(x2 * s, y * s))
        p.end()
        icon.addPixmap(pix)
    return icon


class App:
    def __init__(self, qapp: QApplication, show: bool):
        self.qapp = qapp
        self.storage = Storage(DATA_DIR)
        self._clear_after_reboot()

        self.clipboard = qapp.clipboard()
        self.monitor = ClipboardMonitor(self.storage, self.clipboard)

        self.window = ClipWindow(self.storage)
        self.window.pasteRequested.connect(self.paste)
        self.window.quitRequested.connect(self.quit)
        self.monitor.captured.connect(self.window.on_captured)

        self.hotkey = GlobalHotkey()
        self.hotkey.activated.connect(self.on_hotkey)
        label = self.hotkey.register()
        self.window.hotkey_label = label

        self.server = QLocalServer()
        QLocalServer.removeServer(SERVER_NAME)
        self.server.listen(SERVER_NAME)
        self.server.newConnection.connect(self._on_connection)

        self._setup_tray(label)
        if show:
            QTimer.singleShot(200, lambda: self.window.popup(paster.foreground_window()))

    # ----- startup -----
    def _clear_after_reboot(self):
        now = session.current_session()
        if session.is_new_session(self.storage.get_setting('last_session'), now):
            n = self.storage.clear_all()
            log.info('new boot/logon session: cleared %d temporary items', n)
        self.storage.set_setting('last_session', json.dumps(now))

    def _setup_tray(self, label: str):
        self.tray = QSystemTrayIcon(make_icon())
        hint = f'按 {label} 呼出' if label else '快捷键注册失败，请点击托盘图标打开'
        self.tray.setToolTip(f'ClipboardPlus — {hint}')
        menu = SystemTrayMenu(parent=self.window)
        open_act = QAction('打开剪贴板', menu)
        open_act.triggered.connect(lambda: self.window.popup(0))
        self.autostart_act = QAction('开机自启', menu)
        self.autostart_act.triggered.connect(lambda: self._toggle_autostart(not session.is_autostart()))
        data_act = QAction('打开数据文件夹', menu)
        data_act.triggered.connect(lambda: os.startfile(DATA_DIR))
        quit_act = QAction('退出', menu)
        quit_act.triggered.connect(self.quit)
        menu.addActions([open_act, self.autostart_act, data_act])
        menu.addSeparator()
        menu.addAction(quit_act)
        menu.aboutToShow.connect(lambda: self.autostart_act.setText(
            f'开机自启：{"开" if session.is_autostart() else "关"}'))
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray)
        self.tray.show()
        if not label:
            self.tray.showMessage('ClipboardPlus', 'Win+V 与 Ctrl+Alt+V 都被占用，请点击托盘图标打开。',
                                  QSystemTrayIcon.MessageIcon.Warning)

    def _toggle_autostart(self, checked: bool):
        try:
            session.set_autostart(checked)
        except OSError:
            log.exception('autostart')

    def _on_tray(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.window.toggle(0)

    def _on_connection(self):
        conn = self.server.nextPendingConnection()
        if conn is not None:
            conn.disconnected.connect(conn.deleteLater)
            QTimer.singleShot(0, lambda: self.window.popup(paster.foreground_window()))

    # ----- hotkey & paste -----
    def on_hotkey(self):
        fg = paster.foreground_window()
        if fg == int(self.window.winId()):
            self.window.hide()
            return
        self.window.toggle(fg)

    def paste(self, item: Item):
        mime = QMimeData()
        mime.setData(OWN_MIME, b'1')
        if item.kind == 'image':
            image = QImage(str(self.storage.image_file(item)))
            if image.isNull():
                self.window._toast('图片文件丢失', error=True)
                return
            mime.setImageData(image)
        else:
            mime.setText(item.text)
        self.clipboard.setMimeData(mime)

        target = self.window.target_hwnd
        self.window.hide()
        if paster.is_paste_target(target):
            def send():
                paster.activate(target)
                QTimer.singleShot(50, paster.send_ctrl_v)
            QTimer.singleShot(60, send)

    def quit(self):
        log.info('quit requested')
        self.hotkey.unregister()
        self.tray.hide()
        self.server.close()
        self.storage.close()
        self.qapp.quit()


def main():
    _setup_logging()
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    qapp = QApplication(sys.argv)
    qapp.setApplicationName('ClipboardPlus')
    qapp.setQuitOnLastWindowClosed(False)
    if _notify_running_instance():
        return 0
    setTheme(Theme.AUTO)
    qapp.setWindowIcon(make_icon())
    if getattr(sys, 'frozen', False):
        try:
            session.refresh_autostart()
        except OSError:
            log.exception('refresh autostart')
    # started by the user (double-click / shortcut) -> show the window; at logon -> tray only
    app = App(qapp, show=session.AUTOSTART_FLAG not in sys.argv)
    log.info('started, hotkey=%r', app.window.hotkey_label)
    code = qapp.exec()
    log.info('exited with code %s', code)
    return code


if __name__ == '__main__':
    sys.exit(main())
