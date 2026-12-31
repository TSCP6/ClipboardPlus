import sys

import pytest

if sys.platform != 'win32':
    pytest.skip('ClipboardPlus uses Win32 window APIs', allow_module_level=True)

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit
from qfluentwidgets import PillPushButton

from clipboardplus.app import App
from clipboardplus.monitor import ClipboardMonitor
from clipboardplus.storage import Storage
from clipboardplus.ui.dialogs import CategoryDialog, PickCategoryDialog
from clipboardplus.ui.window import ClipWindow


@pytest.fixture(scope='module')
def qt():
    app = QApplication(['ClipboardPlus tests', '-platform', 'offscreen'])
    assert app.platformName() == 'offscreen'
    yield app
    # Release the test clipboard's QMimeData while Qt is still running.
    app.clipboard().clear()


@pytest.fixture
def window(qt, tmp_path):
    storage = Storage(tmp_path)
    panel = ClipWindow(storage)
    panel.show()
    qt.processEvents()
    yield panel
    panel.close()
    panel.deleteLater()
    qt.processEvents()
    storage.close()


def test_paste_preserves_history_order(window, qt):
    app = App.__new__(App)  # Avoid registering the global hotkey and opening the live database.
    app.window = window
    app.storage = window.storage
    app.clipboard = qt.clipboard()
    app.monitor = ClipboardMonitor(app.storage, app.clipboard, window)
    window.pasteRequested.connect(app.paste)
    first = app.storage.capture_text('A')
    second = app.storage.capture_text('B')
    window.refresh()
    QTest.keyClick(window.search, Qt.Key.Key_Down)
    QTest.keyClick(window.search, Qt.Key.Key_Return)
    target = QLineEdit()
    QTest.keyClick(target, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
    QTest.qWait(120)  # Allow the clipboard monitor to process the write.
    assert target.text() == 'A'
    assert app.storage.items() == [second, first]


def test_new_session_keeps_permanent_item(window, monkeypatch):
    app = App.__new__(App)
    app.storage = window.storage
    keep = app.storage.capture_text('keep')
    app.storage.set_pinned(keep.id, True)
    app.storage.capture_text('temporary')
    monkeypatch.setattr('clipboardplus.session.current_session', lambda: {'logon': '1:2', 'boot': 3000})
    app._clear_after_reboot()
    assert [item.id for item in app.storage.items()] == [keep.id]


def test_category_navigation_and_scope(window, monkeypatch):
    bar = window.bar
    storage = window.storage
    builtins = storage.categories()
    assert not bar.area.findChildren(PillPushButton)
    fav = storage.add_category('收藏')
    link = storage.capture_text('https://example.com')
    storage.capture_text('example')
    storage.copy_to(link.id, fav.id)
    window.reload_categories()
    QTest.qWait(30)
    assert bar.keys() == [None, fav.id, *(c.id for c in builtins)]
    assert not bar.left_btn.isVisible()
    QTest.keyClick(window.search, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
    assert window.current_category() == fav
    menus = []
    monkeypatch.setattr(window, '_exec_menu', lambda menu, pos: menus.append(menu))
    bar.builtin_btn.click()
    actions = menus.pop().actions()
    assert [a.text() for a in actions] == ['全部', '图片', '文字', '代码', '链接']
    actions[-1].trigger()
    assert bar.all_btn.text() == '链接' and bar.all_btn.isChecked()
    window.search.setText('example')
    QTest.qWait(160)
    assert window.model.rowCount() == 1 and window.current_item() == link
    window.clear_current()
    assert window.model.rowCount() == 0
    assert len(storage.items(fav.id)) == len(storage.items()) == 1
    bar.all_btn.click()
    assert bar.current is None and bar.all_btn.text() == '全部'
    ctrl = Qt.KeyboardModifier.ControlModifier
    QTest.keyClick(window.search, Qt.Key.Key_Tab, ctrl | Qt.KeyboardModifier.ShiftModifier)
    assert bar.current == link.category_id
    bar.list_btn.click()
    actions = menus.pop().actions()
    assert [a.text() for a in actions] == ['全部', '收藏', '图片', '文字', '代码', '链接']
    assert actions[5].isChecked()
    actions[1].trigger()
    assert window.current_category() == fav
    assert window.current_item().category_id == fav.id


def test_category_menus_fit_labels_and_stay_inside_panel(window, monkeypatch):
    window.storage.add_category('常用回复')
    window.reload_categories()
    menus = []
    monkeypatch.setattr(window, '_exec_menu', lambda menu, pos: menus.append((menu, pos)))
    bar = window.bar
    assert bar.builtin_btn.parentWidget() is bar.all_btn
    assert bar.all_btn.rect().contains(bar.builtin_btn.geometry())
    assert bar.builtin_btn.x() > bar.all_btn.fontMetrics().horizontalAdvance('全部')
    QTest.mouseClick(bar.builtin_btn, Qt.MouseButton.LeftButton)
    menu, pos = menus.pop()
    label_width = menu.view.fontMetrics().horizontalAdvance('全部')
    assert 24 <= menu.view.width() - label_width <= 36
    assert pos.x() == bar.all_btn.mapToGlobal(bar.all_btn.rect().topLeft()).x()
    bar.list_btn.click()
    menu, pos = menus.pop()
    assert pos.x() + menu.view.width() <= window.geometry().right()
    assert menu.view.count() == len(menu.actions()) == 6
    assert menu.view.width() <= menu.view.fontMetrics().horizontalAdvance('常用回复') + 36


def test_new_category_defaults_to_permanent_and_shows_plain_name(window, monkeypatch):
    def enter_name(dialog):
        dialog.name_edit.setText('常用回复')
        return True

    monkeypatch.setattr(window, '_run', enter_name)
    window.new_category()
    saved = window.current_category()
    assert saved.permanent
    button = window.bar.area.findChild(PillPushButton)
    assert button.text() == '常用回复'
    assert dict(window.bar.menu_entries(False))[saved.id] == button.text()
    picker = PickCategoryDialog([saved], window)
    assert picker.combo.currentText() == button.text()
    assert picker.choice().name == '常用回复'
    window.storage.set_permanent(saved.id, False)
    window.reload_categories()
    assert dict(window.bar.menu_entries(False))[saved.id] == '常用回复'


def test_copy_to_new_folder_selects_it(window, monkeypatch):
    item = window.storage.capture_text('sample')
    window.search.setText('sample')
    def accept_dialog(dialog):
        if isinstance(dialog, CategoryDialog):
            dialog.name_edit.setText('回复')
        return True

    monkeypatch.setattr(window, '_run', accept_dialog)
    window.copy_to_category(item)
    assert window.current_category().name == '回复'
    assert window.current_category().permanent
    assert window.current_item().text == item.text
    assert window.current_item().id != item.id
    assert not window.search.text()


def test_new_folder_scrolls_into_view(window, monkeypatch):
    bar = window.bar
    left = bar.all_btn.pos()
    for i in range(10):
        window.storage.add_category(f'文件夹 {i}')
    monkeypatch.setattr(window, '_create_category', lambda: window.storage.add_category('常用回复'))
    window.new_category()
    QTest.qWait(300)
    selected = next(b for b in bar.area.findChildren(PillPushButton) if b.isChecked())
    assert selected.text() == '常用回复'
    assert bar.left_btn.isEnabled() and bar.all_btn.pos() == left
    viewport = bar.area.viewport()
    assert viewport.rect().contains(selected.mapTo(viewport, selected.rect().bottomRight()))
