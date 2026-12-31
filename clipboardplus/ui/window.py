"""The popup window: search box, category bar and the item list."""
import ctypes
import logging

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QPainter
from PySide6.QtWidgets import QAbstractItemView, QApplication, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (Action, BodyLabel, CaptionLabel, FluentIcon, InfoBar,
                            InfoBarPosition, ListView, MessageBox, MessageBoxBase, RoundMenu,
                            SearchLineEdit,
                            StrongBodyLabel, Theme, TransparentPushButton, TransparentToolButton,
                            isDarkTheme, setTheme)

from .. import paster, session
from ..storage import Category, Item, Storage
from . import style
from .category_bar import CategoryBar, fit_category_menu
from .delegate import ITEM_ROLE, ItemDelegate, ItemModel
from .dialogs import NEW_CATEGORY, CategoryDialog, NoteDialog, PickCategoryDialog

log = logging.getLogger(__name__)

WIDTH, HEIGHT = 380, 560
POS_KEY = 'window_pos'


def _icon(name: str, fallback: str = 'MORE'):
    return getattr(FluentIcon, name, None) or getattr(FluentIcon, fallback)


def _system_dark() -> bool | None:
    try:
        import darkdetect
        return darkdetect.isDark()
    except Exception:
        return None


def _native_to_logical(x: int, y: int) -> QPoint:
    """Convert a physical-pixel screen point (Win32) into Qt's logical coordinates."""
    for screen in QGuiApplication.screens():
        geo = screen.geometry()
        dpr = screen.devicePixelRatio()
        native = QRect(geo.topLeft(), geo.size() * dpr)
        if native.contains(x, y):
            o = geo.topLeft()
            return QPoint(int(o.x() + (x - o.x()) / dpr), int(o.y() + (y - o.y()) / dpr))
    return QPoint(x, y)


class ClipWindow(QWidget):
    pasteRequested = Signal(object)   # Item
    quitRequested = Signal()

    def __init__(self, storage: Storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.target_hwnd = 0
        self._busy = 0
        self.hotkey_label = ''

        self.setWindowTitle('ClipboardPlus')
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.resize(WIDTH, HEIGHT)

        # --- top row: search + more
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText('搜索内容或备注')
        self.search.setClearButtonEnabled(True)
        self.search.installEventFilter(self)
        self._search_timer = QTimer(self, singleShot=True, interval=120)
        self._search_timer.timeout.connect(self.refresh)
        self.search.textChanged.connect(lambda _: self._search_timer.start())

        # --- title bar: drag area + more + close
        self.title = StrongBodyLabel('剪贴板', self)
        self.title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self.more_btn = TransparentToolButton(FluentIcon.MORE, self)
        self.more_btn.setFixedSize(32, 32)
        self.more_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.more_btn.setToolTip('更多')
        self.more_btn.clicked.connect(self._show_more_menu)

        self.close_btn = TransparentToolButton(FluentIcon.CLOSE, self)
        self.close_btn.setFixedSize(32, 32)
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_btn.setToolTip('关闭')
        self.close_btn.clicked.connect(self.hide)

        title_row = QHBoxLayout()
        title_row.setSpacing(2)
        title_row.setContentsMargins(4, 0, 0, 0)
        title_row.addWidget(self.title)
        title_row.addStretch(1)
        title_row.addWidget(self.more_btn)
        title_row.addWidget(self.close_btn)
        self._title_h = 36

        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self.search, 1)

        # --- category bar
        self.bar = CategoryBar(self)
        self.bar.selected.connect(lambda _: self.refresh(reset_selection=True))
        self.bar.contextRequested.connect(self._show_category_menu)
        self.bar.addRequested.connect(self.new_category)
        self.bar.listRequested.connect(self._show_category_list)

        # --- status row: item count + permanent toggle + clear buttons
        self.info = CaptionLabel(self)

        self.perm_btn = TransparentToolButton(FluentIcon.PIN, self)
        self.perm_btn.setFixedSize(28, 28)
        self.perm_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.perm_btn.clicked.connect(
            lambda: (cat := self.current_category()) and self._toggle_category_permanent(cat))

        self.clear_btn = TransparentPushButton(FluentIcon.BROOM, '清空本组', self)
        self.clear_btn.setFixedHeight(28)
        self.clear_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clear_btn.clicked.connect(self.clear_current)

        self.clear_all_btn = TransparentPushButton(FluentIcon.DELETE, '清空全部', self)
        self.clear_all_btn.setFixedHeight(28)
        self.clear_all_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clear_all_btn.clicked.connect(self.clear_all)

        status = QHBoxLayout()
        status.setContentsMargins(4, 0, 4, 0)
        status.setSpacing(2)
        status.addWidget(self.info)
        status.addWidget(self.perm_btn)
        status.addStretch(1)
        status.addWidget(self.clear_btn)
        status.addWidget(self.clear_all_btn)

        # --- list
        self.model = ItemModel(self)
        self.view = ListView(self)
        self.delegate = ItemDelegate(storage, self.view)
        self.view.setItemDelegate(self.delegate)
        self.view.setModel(self.model)
        self.view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.view.setMouseTracking(True)
        self.view.viewport().setMouseTracking(True)
        self.view.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        # At three lines per notch, move about one short card regardless of the row heights.
        self.view.verticalScrollBar().setSingleStep(20)
        scroll = self.view.scrollDelegate.verticalSmoothScroll
        for engine in (scroll.fixedStepScrollEngine, scroll.adaptiveScrollEngine):
            engine.stepRatio = 1.0
            engine.acceleration = 0
            engine.duration = 200
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.setResizeMode(ListView.ResizeMode.Adjust)
        self.view.setUniformItemSizes(False)
        self.view.setStyleSheet('ListView, QListView { background: transparent; border: none; }')
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(
            lambda pos: self._show_item_menu(self.view.indexAt(pos), self.view.viewport().mapToGlobal(pos)))
        self.delegate.itemClicked.connect(lambda idx: self.paste_item(self.model.item(idx.row())))
        self.delegate.moreClicked.connect(lambda idx, pos: self._show_item_menu(idx, pos))

        self.empty = BodyLabel(self.view)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 4, 8, 8)
        root.setSpacing(8)
        top.setContentsMargins(0, 0, 4, 0)
        root.addLayout(title_row)
        root.addLayout(top)
        root.addWidget(self.bar)
        root.addLayout(status)
        root.addWidget(self.view, 1)

        self.reload_categories()

    # ------------------------------------------------------------------ data
    def reload_categories(self, created: Category | None = None):
        if created:
            self.search.clear()
        current = created.id if created else self.bar.current
        self.bar.set_categories(self.storage.categories(), current)
        self.refresh(reset_selection=created is not None)

    def refresh(self, reset_selection: bool = False):
        selected = None if reset_selection else self.current_item()
        key = self.bar.current
        cats = self.storage.categories()
        items = self.storage.items(key, self.search.text())
        self.delegate.invalidate()
        self.model.set_items(items, {c.id: c.name for c in cats}, key is None)
        row = 0
        if selected is not None:
            row = next((i for i, it in enumerate(items) if it.id == selected.id), 0)
        self._select_row(row)
        if not items:
            self.empty.setText('没有匹配的内容' if self.search.text().strip()
                               else '这里还没有内容\n复制点什么试试吧')
        self.empty.setVisible(not items)
        self._place_empty_label()
        self._update_status(len(items))

    def _update_status(self, count: int):
        cat = self.current_category()
        text = f'匹配 {count} 条' if self.search.text().strip() else f'{count} 条'
        self.info.setText(text)
        self.perm_btn.setVisible(cat is not None)
        if cat is not None:
            self.perm_btn.setIcon(FluentIcon.UNPIN if cat.permanent else FluentIcon.PIN)
            self.perm_btn.setToolTip('设为临时' if cat.permanent else '设为永久')

    def on_captured(self, _item=None):
        if self.isVisible():
            self.refresh()

    def current_item(self) -> Item | None:
        idx = self.view.currentIndex()
        return self.model.item(idx.row()) if idx.isValid() else None

    def current_category(self) -> Category | None:
        return None if self.bar.current is None else self.storage.category(self.bar.current)

    def _select_row(self, row: int):
        if self.model.rowCount() == 0:
            return
        row = max(0, min(row, self.model.rowCount() - 1))
        idx = self.model.index(row, 0)
        self.view.setCurrentIndex(idx)
        self.view.scrollTo(idx)

    # ------------------------------------------------------------------ show / hide
    def popup(self, target_hwnd: int):
        self.target_hwnd = target_hwnd
        dark = _system_dark()
        if dark is not None and dark != isDarkTheme():
            setTheme(Theme.AUTO)
        self.search.clear()
        self.refresh(reset_selection=True)
        self.view.scrollToTop()
        if not self._move_to_saved_pos():
            self._move_near_anchor(target_hwnd)
        self.show()
        self.raise_()
        self.activateWindow()
        paster.activate(int(self.winId()))
        self.search.setFocus()

    def toggle(self, target_hwnd: int):
        if self.isVisible() and self.isActiveWindow():
            self.hide()
        else:
            self.popup(target_hwnd)

    def _move_near_anchor(self, hwnd: int):
        caret = paster.caret_position(hwnd)
        if caret:
            anchor = _native_to_logical(caret[0], caret[1])
            line_h = max(16, int(caret[2] / max(1.0, self.devicePixelRatioF())))
        else:
            anchor, line_h = QCursor.pos(), 16
        screen = QGuiApplication.screenAt(anchor) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = anchor.x()
        y = anchor.y() + 6
        if y + self.height() > area.bottom():     # not enough room below: open above
            y = anchor.y() - line_h - 6 - self.height()
        x = max(area.left() + 8, min(x, area.right() - self.width() - 8))
        y = max(area.top() + 8, min(y, area.bottom() - self.height() - 8))
        self.move(x, y)

    def _move_to_saved_pos(self) -> bool:
        """Use the position the user dragged the window to last time, if any."""
        try:
            x, y = map(int, self.storage.get_setting(POS_KEY).split(','))
        except ValueError:
            return False
        screen = QGuiApplication.screenAt(QPoint(x + 40, y + 20))
        if screen is None:            # that monitor is gone
            return False
        area = screen.availableGeometry()
        x = max(area.left(), min(x, area.right() - self.width()))
        y = max(area.top(), min(y, area.bottom() - self.height()))
        self.move(x, y)
        return True

    # ------------------------------------------------------------------ dragging
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and e.position().y() <= self._title_h:
            handle = self.windowHandle()
            if handle is not None and handle.startSystemMove():
                self._dragged = True
                e.accept()
                return
        super().mousePressEvent(e)

    def hideEvent(self, e):
        super().hideEvent(e)
        if getattr(self, '_dragged', False):
            self._dragged = False
            self.storage.set_setting(POS_KEY, f'{self.x()},{self.y()}')

    def reset_position(self):
        self.storage.set_setting(POS_KEY, '')
        self._dragged = False
        self._toast('下次将在光标附近弹出')

    def showEvent(self, e):
        super().showEvent(e)
        self._round_corners()

    def _round_corners(self):
        try:
            pref = ctypes.c_int(2)   # DWMWCP_ROUND
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(int(self.winId())), 33, ctypes.byref(pref), ctypes.sizeof(pref))
        except Exception:
            pass

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.Type.ActivationChange and not self.isActiveWindow():
            QTimer.singleShot(0, self._hide_if_inactive)

    def _hide_if_inactive(self):
        if self._busy or self.isActiveWindow():
            return
        if QApplication.activePopupWidget() or QApplication.activeModalWidget():
            return
        self.hide()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), style.window_bg())
        p.setPen(style.window_border())
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_empty_label()

    def _place_empty_label(self):
        self.empty.setGeometry(0, 40, self.view.width(), 80)

    # ------------------------------------------------------------------ keyboard
    def eventFilter(self, obj, e):
        if obj is self.search and e.type() == QEvent.Type.KeyPress:
            if self._handle_key(e):
                return True
        return super().eventFilter(obj, e)

    def _handle_key(self, e) -> bool:
        key, mods = e.key(), e.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        row = self.view.currentIndex().row()

        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and not ctrl:
            self._select_row(row + (1 if key == Qt.Key.Key_Down else -1))
        elif key in (Qt.Key.Key_PageDown, Qt.Key.Key_PageUp) and not ctrl:
            self._select_row(row + (5 if key == Qt.Key.Key_PageDown else -5))
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.paste_item(self.current_item())
        elif key == Qt.Key.Key_Escape:
            if self.search.text():
                self.search.clear()
            else:
                self.hide()
        elif ctrl and key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self.bar.step(-1 if shift or key == Qt.Key.Key_Backtab else 1)
        elif ctrl and key in (Qt.Key.Key_PageDown, Qt.Key.Key_Right) and (
                key == Qt.Key.Key_PageDown or not self.search.text()):
            self.bar.step(1)
        elif ctrl and key in (Qt.Key.Key_PageUp, Qt.Key.Key_Left) and (
                key == Qt.Key.Key_PageUp or not self.search.text()):
            self.bar.step(-1)
        elif ctrl and shift and key == Qt.Key.Key_Delete:
            self.clear_current()
        elif ctrl and shift and key == Qt.Key.Key_N:
            self.new_category()
        elif ctrl and key == Qt.Key.Key_P:
            self.toggle_pin(self.current_item())
        elif ctrl and key == Qt.Key.Key_E:
            self.edit_note(self.current_item())
        elif ctrl and key == Qt.Key.Key_S:
            self.copy_to_category(self.current_item())
        elif key == Qt.Key.Key_Delete and not self.search.text():
            self.delete_item(self.current_item())
        else:
            return False
        return True

    # ------------------------------------------------------------------ helpers
    def _run(self, dialog) -> bool:
        """Run a modal dialog without the window auto-hiding underneath it."""
        self._busy += 1
        try:
            return bool(dialog.exec())
        finally:
            self._busy -= 1
            self.activateWindow()
            self.search.setFocus()

    def _confirm(self, title: str, content: str) -> bool:
        box = MessageBox(title, content, self)
        box.yesButton.setText('确定')
        box.cancelButton.setText('取消')
        return self._run(box)

    def _toast(self, text: str, error: bool = False):
        fn = InfoBar.error if error else InfoBar.success
        fn('', text, duration=1800, position=InfoBarPosition.BOTTOM, parent=self)

    def _exec_menu(self, menu: RoundMenu, pos: QPoint):
        self._busy += 1
        try:
            menu.exec(pos)
        finally:
            self._busy -= 1
            QTimer.singleShot(0, self._refocus)

    def _refocus(self):
        if self.isVisible():
            self.activateWindow()
            self.search.setFocus()

    def _action(self, menu: RoundMenu, icon: str, text: str, slot, enabled: bool = True):
        act = Action(_icon(icon), text, menu)
        act.triggered.connect(slot)
        act.setEnabled(enabled)
        menu.addAction(act)
        return act

    # ------------------------------------------------------------------ item actions
    def paste_item(self, item: Item | None):
        if item is not None:
            self.pasteRequested.emit(item)

    def toggle_pin(self, item: Item | None):
        if item is None:
            return
        self.storage.set_pinned(item.id, not item.pinned)
        self.refresh()
        self._toast('已取消永久保存' if item.pinned else '已永久保存')

    def edit_note(self, item: Item | None):
        if item is None:
            return
        dlg = NoteDialog(item.note, self)
        if self._run(dlg):
            self.storage.set_note(item.id, dlg.note())
            self.refresh()

    def copy_to_category(self, item: Item | None):
        if item is None:
            return
        custom = [c for c in self.storage.categories() if not c.builtin and c.id != item.category_id]
        dlg = PickCategoryDialog(custom, self)
        if not self._run(dlg):
            return
        target = dlg.choice()
        creating = target is NEW_CATEGORY
        if creating:
            target = self._create_category()
            if target is None:
                return
        self.storage.copy_to(item.id, target.id)
        if creating:
            self.reload_categories(created=target)
        else:
            self.refresh()
        self._toast(f'已复制到「{target.name}」')

    def delete_item(self, item: Item | None):
        if item is None:
            return
        row = self.view.currentIndex().row()
        self.storage.delete_item(item.id)
        self.refresh(reset_selection=True)
        self._select_row(row)

    def _show_item_menu(self, index, pos: QPoint):
        if not index.isValid():
            return
        self.view.setCurrentIndex(index)
        item: Item = index.data(ITEM_ROLE)
        menu = RoundMenu(parent=self)
        self._action(menu, 'PASTE', '粘贴', lambda: self.paste_item(item))
        menu.addSeparator()
        self._action(menu, 'UNPIN' if item.pinned else 'PIN',
                     '取消永久保存' if item.pinned else '永久保存', lambda: self.toggle_pin(item))
        self._action(menu, 'EDIT', '编辑备注…', lambda: self.edit_note(item))
        self._action(menu, 'FOLDER_ADD', '复制到分类…', lambda: self.copy_to_category(item))
        menu.addSeparator()
        self._action(menu, 'DELETE', '删除', lambda: self.delete_item(item))
        self._exec_menu(menu, pos)

    # ------------------------------------------------------------------ category actions
    def _create_category(self) -> Category | None:
        dlg = CategoryDialog(self)
        while self._run(dlg):
            try:
                return self.storage.add_category(dlg.name(), dlg.permanent())
            except ValueError as err:
                self._toast(str(err), error=True)
                dlg = CategoryDialog(self, dlg.name(), permanent=dlg.permanent())
        return None

    def new_category(self):
        cat = self._create_category()
        if cat is not None:
            self.reload_categories(created=cat)

    def _show_category_menu(self, cat: Category, pos: QPoint):
        menu = RoundMenu(parent=self)
        self._action(menu, 'UNPIN' if cat.permanent else 'PIN',
                     '设为临时' if cat.permanent else '设为永久',
                     lambda: self._toggle_category_permanent(cat))
        if not cat.builtin:
            self._action(menu, 'EDIT', '重命名…', lambda: self._rename_category(cat))
        self._action(menu, 'BROOM', '清空此分组', lambda: self._clear_category(cat))
        if not cat.builtin:
            menu.addSeparator()
            self._action(menu, 'DELETE', '删除分类', lambda: self._delete_category(cat))
        self._exec_menu(menu, pos)

    def _toggle_category_permanent(self, cat: Category):
        self.storage.set_permanent(cat.id, not cat.permanent)
        self.reload_categories()
        self._toast(f'「{cat.name}」已设为' + ('临时' if cat.permanent else '永久'))

    def _rename_category(self, cat: Category):
        dlg = CategoryDialog(self, cat.name, rename=True)
        if self._run(dlg):
            try:
                self.storage.rename_category(cat.id, dlg.name())
            except ValueError as err:
                self._toast(str(err), error=True)
            self.reload_categories()

    def _clear_category(self, cat: Category):
        if cat.permanent and not self._confirm('清空永久分组', f'确定清空「{cat.name}」吗？'):
            return
        n = self.storage.clear_category(cat.id)
        self.refresh(reset_selection=True)
        self._toast(f'已清空 {n} 条')

    def _delete_category(self, cat: Category):
        if self._confirm('删除分类', f'确定删除分类「{cat.name}」及其中的全部内容吗？'):
            self.storage.delete_category(cat.id)
            self.reload_categories()

    def clear_current(self):
        cat = self.current_category()
        if cat is not None:
            self._clear_category(cat)
            return
        if not self._confirm('清空「全部」', '确定清空「全部」吗？'):
            return
        n = self.storage.clear_category(None)
        self.refresh(reset_selection=True)
        self._toast(f'已清空 {n} 条')

    def clear_all(self):
        if not self._confirm('清空全部分组', '确定清空所有临时分组吗？'):
            return
        n = self.storage.clear_all()
        self.refresh(reset_selection=True)
        self._toast(f'已清空 {n} 条')

    # ------------------------------------------------------------------ more menu
    def _show_category_list(self, pos: QPoint, builtins_only: bool):
        menu = RoundMenu(parent=self)
        menu.setItemHeight(30)
        for key, text in self.bar.menu_entries(builtins_only):
            act = Action(text, menu)
            act.setCheckable(True)
            act.setChecked(key == self.bar.current)
            act.triggered.connect(lambda _=False, k=key: self.bar.select(k))
            menu.addAction(act)
        fit_category_menu(menu)
        if not builtins_only:
            pos.setX(pos.x() - menu.view.width())
        self._exec_menu(menu, pos)

    def _show_more_menu(self):
        menu = RoundMenu(parent=self)
        self._action(menu, 'HELP', '使用说明', self.show_help)
        menu.addSeparator()
        self._action(menu, 'SYNC', '恢复跟随光标弹出', self.reset_position,
                     enabled=bool(self.storage.get_setting(POS_KEY) or getattr(self, '_dragged', False)))
        on = session.is_autostart()
        self._action(menu, 'POWER_BUTTON', f'开机自启：{"开" if on else "关"}',
                     lambda: self._set_autostart(not on))
        menu.addSeparator()
        self._action(menu, 'CLOSE', '退出 ClipboardPlus', self.quitRequested.emit)
        btn = self.more_btn
        self._exec_menu(menu, btn.mapToGlobal(QPoint(btn.width() - 200, btn.height())))

    def show_help(self):
        hotkey = self.hotkey_label or 'Win+V'
        text = (
            '【分类】\n'
            '· 点「全部」内的箭头选分类，点文字回到全部\n'
            '· 中间滚动查看自建分类，右侧菜单可选全部分类\n'
            '· Ctrl+Tab 循环切换全部 → 自建 → 内置\n'
            '· 右键分类可管理，Ctrl+Shift+N 新建分类\n'
            '\n'
            '【保存与清空】\n'
            '· 按复制时间排序，粘贴和永久保存不改变顺序\n'
            '· 新建分类默认永久保存，右键可改为临时\n'
            '· 重启或注销后保留永久分类和永久条目\n'
            '· 清空分组时保留 📌 条目\n'
            '\n'
            '【快捷键】\n'
            f'· {hotkey} 呼出　↑↓ 选择　Enter 粘贴　Esc 关闭\n'
            '· Ctrl+PgUp / PgDn 切换分类\n'
            '· Ctrl+P 永久保存或取消　Ctrl+E 备注\n'
            '· Ctrl+S 复制到分类　Delete 删除条目\n'
            '· Ctrl+Shift+Delete 清空本组'
        )
        box = MessageBoxBase(self)
        box.viewLayout.addWidget(StrongBodyLabel('使用说明', box))
        body = BodyLabel(text, box)
        body.setWordWrap(True)
        box.viewLayout.addWidget(body)
        box.widget.setMinimumWidth(340)
        box.yesButton.setText('知道了')
        box.hideCancelButton()
        self._run(box)

    def _set_autostart(self, enabled: bool):
        try:
            session.set_autostart(enabled)
            self._toast('已开启开机自启' if enabled else '已关闭开机自启')
        except OSError as err:
            log.exception('autostart')
            self._toast(f'设置失败：{err}', error=True)
