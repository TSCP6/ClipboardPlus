"""Fixed history selector, scrollable custom categories, full list and add button."""
from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QScrollArea, QStyle, QToolButton, QWidget
from qfluentwidgets import (FluentIcon, MenuItemDelegate, PillPushButton, RoundMenu, Theme,
                            TransparentToolButton, isDarkTheme, setCustomStyleSheet)

from ..storage import ALL, Category
from . import style


class _CategoryMenuDelegate(MenuItemDelegate):
    """Use the row itself for selection, leaving equal space around the text."""

    def paint(self, painter, option, index):
        action = index.data(Qt.ItemDataRole.UserRole)
        if action is None:
            return super().paint(painter, option, index)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        row = option.rect.adjusted(4, 1, -4, -1)
        checked = action.isChecked()
        hovered = option.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected)
        if checked or hovered:
            background = QColor(style.accent() if checked else style.text_color())
            background.setAlpha((26 if checked else 0) + (16 if hovered else 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(background)
            painter.drawRoundedRect(row, 5, 5)
        if checked:
            painter.setBrush(style.accent())
            painter.drawRoundedRect(row.left(), row.center().y() - 7, 3, 15, 1.5, 1.5)

        painter.setPen(style.text_color())
        painter.setFont(option.font)
        label = row.adjusted(9, 0, -9, 0)
        text = painter.fontMetrics().elidedText(action.text(), Qt.TextElideMode.ElideMiddle, label.width())
        painter.drawText(label, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
        painter.restore()


def fit_category_menu(menu: RoundMenu):
    view = menu.view
    view.setItemDelegate(_CategoryMenuDelegate(view))
    view.ensurePolished()
    metrics = view.fontMetrics()
    width = min(250, max(metrics.horizontalAdvance(a.text()) for a in menu.actions()) + 28)
    for i in range(view.count()):
        item = view.item(i)
        item.setSizeHint(QSize(width, item.sizeHint().height()))
        if metrics.horizontalAdvance(item.text()) > width - 26:
            item.setToolTip(item.text())
    # RoundMenu fixes the width while actions are added. Recompute it with the compact padding.
    view.setMinimumWidth(0)
    menu.setMaxVisibleItems(10)


def _tool_button(icon, tip: str, parent, width: int = 30) -> TransparentToolButton:
    btn = TransparentToolButton(icon, parent)
    btn.setFixedSize(width, 30)
    btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    btn.setToolTip(tip)
    return btn


class _HistoryArrow(QToolButton):
    """Separate hit target inside the history pill, sharing its background."""

    def __init__(self, pill: PillPushButton):
        super().__init__(pill)
        self.setFixedSize(26, 30)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAccessibleName('内置分类')
        self.setToolTip('内置分类')
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        pill.toggled.connect(self.update)

    def paintEvent(self, event):
        painter = QPainter(self)
        light_icon = isDarkTheme() != self.parentWidget().isChecked()
        rect = QRect(5, 10 + int(self.isDown()), 10, 10)
        FluentIcon.ARROW_DOWN.render(painter, rect, Theme.DARK if light_icon else Theme.LIGHT)


class _PillArea(QScrollArea):
    """Scroll area without scrollbars; the mouse wheel scrolls horizontally."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet('QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }')
        self._anim = QPropertyAnimation(self.horizontalScrollBar(), b'value', self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def scroll_to(self, value: int):
        bar = self.horizontalScrollBar()
        value = max(bar.minimum(), min(value, bar.maximum()))
        self._anim.stop()
        self._anim.setStartValue(bar.value())
        self._anim.setEndValue(value)
        self._anim.start()

    def page(self, direction: int):
        running = self._anim.state() == QPropertyAnimation.State.Running
        start = int(self._anim.endValue()) if running else self.horizontalScrollBar().value()
        self.scroll_to(start + direction * max(60, int(self.viewport().width() * 0.7)))

    def wheelEvent(self, e):
        delta = e.angleDelta().y() or e.angleDelta().x()
        bar = self.horizontalScrollBar()
        self._anim.stop()
        bar.setValue(bar.value() - delta)
        e.accept()


class CategoryBar(QWidget):
    """Emits the selected key: None for "全部", otherwise the category id."""
    selected = Signal(object)
    contextRequested = Signal(object, QPoint)   # Category, global pos
    addRequested = Signal()
    listRequested = Signal(QPoint, bool)        # global pos, builtins only

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(36)

        self.current = None
        self._categories: dict[int, Category] = {}
        self._buttons: dict[int, PillPushButton] = {}
        self._group = QButtonGroup(self)
        self.all_btn = PillPushButton(ALL, self)
        self.all_btn.setFixedHeight(30)
        self.all_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.all_btn.clicked.connect(lambda: self.select(None))
        self.all_btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.all_btn.customContextMenuRequested.connect(self._builtin_context)
        self._group.addButton(self.all_btn)
        self.all_btn.setObjectName('historyPill')
        pill_style = '#historyPill { padding: 0px 30px 0px 12px; }'
        setCustomStyleSheet(self.all_btn, pill_style, pill_style)
        self.builtin_btn = _HistoryArrow(self.all_btn)
        self.builtin_btn.clicked.connect(lambda: self._request_list(True))
        pill_layout = QHBoxLayout(self.all_btn)
        pill_layout.setContentsMargins(0, 0, 0, 0)
        pill_layout.addWidget(self.builtin_btn, alignment=Qt.AlignmentFlag.AlignRight)

        self.area = _PillArea(self)
        self._inner = QWidget()
        self._layout = QHBoxLayout(self._inner)
        self._layout.setContentsMargins(0, 2, 0, 2)
        self._layout.setSpacing(6)
        self.area.setWidget(self._inner)

        self.left_btn = _tool_button(FluentIcon.CARE_LEFT_SOLID, '向左滚动', self, 22)
        self.right_btn = _tool_button(FluentIcon.CARE_RIGHT_SOLID, '向右滚动', self, 22)
        self.left_btn.clicked.connect(lambda: self.area.page(-1))
        self.right_btn.clicked.connect(lambda: self.area.page(1))
        self.list_btn = _tool_button(FluentIcon.MENU, '全部分类', self)
        self.list_btn.clicked.connect(lambda: self._request_list(False))
        self.add_btn = _tool_button(FluentIcon.ADD, '新建分类', self)
        self.add_btn.clicked.connect(self.addRequested)

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 4, 0)
        row.setSpacing(2)
        row.addWidget(self.all_btn)
        row.addSpacing(2)
        row.addWidget(self.left_btn)
        row.addWidget(self.area, 1)
        row.addWidget(self.right_btn)
        row.addSpacing(2)
        row.addWidget(self.list_btn)
        row.addWidget(self.add_btn)

        bar = self.area.horizontalScrollBar()
        bar.rangeChanged.connect(self._range_changed)
        bar.valueChanged.connect(self._update_arrows)

        self._update_arrows()

    def _request_list(self, builtins_only: bool):
        button = self.all_btn if builtins_only else self.list_btn
        x = 0 if builtins_only else button.width()
        self.listRequested.emit(button.mapToGlobal(QPoint(x, button.height())), builtins_only)

    def _builtin_context(self, pos: QPoint):
        category = self._categories.get(self.current)
        if category and category.builtin:
            self.contextRequested.emit(category, self.all_btn.mapToGlobal(pos))

    def _range_changed(self):
        self._update_arrows()
        # Adding a folder and showing the arrows can each resize the viewport.
        QTimer.singleShot(0, self._reveal)

    def _update_arrows(self):
        bar = self.area.horizontalScrollBar()
        overflow = bar.maximum() > 0
        self.left_btn.setVisible(overflow)
        self.right_btn.setVisible(overflow)
        self.left_btn.setEnabled(bar.value() > bar.minimum())
        self.right_btn.setEnabled(bar.value() < bar.maximum())

    def set_categories(self, categories: list[Category], current=None):
        while self._layout.count():
            w = self._layout.takeAt(0).widget()
            if w:
                self._group.removeButton(w)
                w.hide()
                w.deleteLater()
        self._buttons.clear()

        # Stable grouping preserves the order within each set of categories.
        self._categories = {c.id: c for c in sorted(categories, key=lambda c: c.builtin)}
        for category in self._categories.values():
            if not category.builtin:
                self._add_button(category)
        self._layout.addStretch(1)
        self.select(current, emit=False)

    def menu_entries(self, builtins_only: bool):
        yield None, ALL
        for category in self._categories.values():
            if category.builtin or not builtins_only:
                yield category.id, category.name

    def _add_button(self, category: Category):
        btn = PillPushButton(category.name, self._inner)
        btn.setFixedHeight(30)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.clicked.connect(lambda: self.select(category.id))
        btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        btn.customContextMenuRequested.connect(
            lambda pos: self.contextRequested.emit(category, btn.mapToGlobal(pos)))
        self._group.addButton(btn)
        self._layout.addWidget(btn)
        self._buttons[category.id] = btn

    def keys(self) -> list:
        return [None, *self._categories]

    def select(self, key, emit: bool = True):
        category = self._categories.get(key)
        self.current = category.id if category else None
        if category and category.builtin:
            self.all_btn.setText(category.name)
            self.all_btn.setToolTip('返回全部')
        else:
            self.all_btn.setText(ALL)
            self.all_btn.setToolTip('全部历史')
        self._buttons.get(self.current, self.all_btn).setChecked(True)
        if self.current in self._buttons:
            QTimer.singleShot(0, self._reveal)
        if emit:
            self.selected.emit(self.current)

    def _reveal(self):
        """Scroll so the button is fully visible."""
        btn = self._buttons.get(self.current)
        if btn is None:
            return
        x, w = btn.x(), btn.width()
        vp = self.area.viewport().width()
        margin = max(0, min(24, (vp - w) // 2))
        value = self.area.horizontalScrollBar().value()
        if x - margin < value or w > vp:
            self.area.scroll_to(x - margin)
        elif x + w + margin > value + vp:
            self.area.scroll_to(x + w + margin - vp)

    def step(self, delta: int):
        keys = self.keys()
        if not keys:
            return
        i = keys.index(self.current) if self.current in keys else 0
        self.select(keys[(i + delta) % len(keys)])
