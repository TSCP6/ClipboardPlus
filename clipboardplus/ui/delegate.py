"""List model + card delegate that draws items like the Windows 11 clipboard."""
import re
import textwrap
import time
from datetime import datetime, timedelta

from PySide6.QtCore import QAbstractListModel, QEvent, QModelIndex, QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QFontMetrics, QImageReader, QPainter, QPainterPath, QPen, QPixmap,
                           QTextLayout, QTextOption)
from PySide6.QtWidgets import QStyle, QStyledItemDelegate
from qfluentwidgets import FluentIcon

from ..storage import Item, Storage
from . import style

ITEM_ROLE = Qt.ItemDataRole.UserRole + 1

MARGIN_X, MARGIN_Y = 2, 4
PAD = 12
ICON = 16
ICON_COL = ICON + 8
GAP = 6
RADIUS = 8
THUMB_MAX_H = 120
TEXT_LINES = 3
CODE_LINES = 5

CODE_CATEGORY = '代码'
LINE_SEP = ' '  # makes QTextLayout break a line inside one paragraph
ELLIPSIS = '…'


class ItemModel(QAbstractListModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[Item] = []
        self.category_names: dict[int, str] = {}
        self.show_category = False

    def set_items(self, items: list[Item], category_names: dict[int, str], show_category: bool):
        self.beginResetModel()
        self._items = items
        self.category_names = category_names
        self.show_category = show_category
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._items)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        item = self._items[index.row()]
        if role == ITEM_ROLE:
            return item
        if role == Qt.ItemDataRole.DisplayRole:
            return item.text
        return None

    def item(self, row: int) -> Item | None:
        return self._items[row] if 0 <= row < len(self._items) else None


def _ago(ts: float) -> str:
    delta = time.time() - ts
    if delta < 60:
        return '刚刚'
    if delta < 3600:
        return f'{int(delta // 60)} 分钟前'
    t = datetime.fromtimestamp(ts)
    today = datetime.now().date()
    if t.date() == today:
        return t.strftime('%H:%M')
    if t.date() == today - timedelta(days=1):
        return t.strftime('昨天 %H:%M')
    return t.strftime('%m-%d %H:%M')


def _render_icon(painter: QPainter, name: str, rect: QRectF):
    icon = getattr(FluentIcon, name, None)
    if icon is not None:
        icon.render(painter, rect.toRect())


class ItemDelegate(QStyledItemDelegate):
    itemClicked = Signal(QModelIndex)
    moreClicked = Signal(QModelIndex, QPoint)

    def __init__(self, storage: Storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self._layout_cache: dict = {}
        self._pixmaps: dict = {}
        self.text_font = style.font(10)
        self.code_font = style.code_font(9.5)
        self.small_font = style.font(8.5)

    def invalidate(self):
        """Drop cached layouts (call after items/categories change or theme switches)."""
        self._layout_cache.clear()

    # qfluentwidgets' ListView pushes hover/press/selection state into its delegate;
    # we read that state from QStyleOptionViewItem instead.
    def setHoverRow(self, row: int):
        pass

    def setPressedRow(self, row: int):
        pass

    def setSelectedRows(self, indexes):
        pass

    # ----- layout -----
    def _is_code(self, item: Item, model: ItemModel) -> bool:
        return model.category_names.get(item.category_id) == CODE_CATEGORY

    def _wrap_text(self, text: str, width: float) -> list[str]:
        snippet = text[:3000].replace('\r\n', '\n').replace('\r', '\n').strip()
        snippet = re.sub(r'\n{3,}', '\n\n', snippet).replace('\t', '    ').replace('\n', LINE_SEP)
        layout = QTextLayout(snippet, self.text_font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        lines, truncated = [], False
        layout.beginLayout()
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(width)
            if len(lines) == TEXT_LINES:
                truncated = True
                break
            start = line.textStart()
            lines.append(snippet[start:start + line.textLength()].replace(LINE_SEP, '').rstrip())
        layout.endLayout()
        if truncated and lines:
            lines[-1] = QFontMetrics(self.text_font).elidedText(
                lines[-1] + ELLIPSIS * 2, Qt.TextElideMode.ElideRight, int(width))
        return lines or ['']

    def _code_lines(self, text: str, width: float) -> tuple[list[str], int]:
        raw = textwrap.dedent(text.replace('\r\n', '\n').replace('\r', '\n').expandtabs(4)).strip('\n')
        all_lines = raw.split('\n')
        fm = QFontMetrics(self.code_font)
        shown = [fm.elidedText(l.rstrip(), Qt.TextElideMode.ElideRight, int(width))
                 for l in all_lines[:CODE_LINES]]
        return shown, len(all_lines)

    def _thumb_size(self, item: Item, width: float) -> QSize:
        size = QImageReader(str(self.storage.image_file(item))).size()
        if not size.isValid() or size.isEmpty():
            return QSize(int(width), 40)
        if size.width() > width or size.height() > THUMB_MAX_H:
            return size.scaled(QSize(int(width), THUMB_MAX_H), Qt.AspectRatioMode.KeepAspectRatio)
        return size

    def _layout(self, item: Item, model: ItemModel, width: int) -> dict:
        key = (item.id, item.text if item.kind == 'text' else item.image_path, width,
               model.category_names.get(item.category_id))
        cached = self._layout_cache.get(key)
        if cached:
            return cached
        content_w = max(40, width - 2 * MARGIN_X - 2 * PAD - ICON_COL)
        if item.kind == 'image':
            thumb = self._thumb_size(item, content_w)
            data = {'kind': 'image', 'thumb': thumb, 'content_h': thumb.height(), 'extra': ''}
        elif self._is_code(item, model):
            lines, total = self._code_lines(item.text, content_w)
            lh = QFontMetrics(self.code_font).lineSpacing()
            extra = f'{total} 行' if total > len(lines) else ''
            data = {'kind': 'code', 'lines': lines, 'line_h': lh, 'content_h': lh * len(lines), 'extra': extra}
        else:
            lines = self._wrap_text(item.text, content_w)
            lh = QFontMetrics(self.text_font).lineSpacing()
            data = {'kind': 'text', 'lines': lines, 'line_h': lh, 'content_h': lh * len(lines), 'extra': ''}
        if len(self._layout_cache) > 3000:
            self._layout_cache.clear()
        self._layout_cache[key] = data
        return data

    def _footer_h(self) -> int:
        return QFontMetrics(self.small_font).height()

    def _view_width(self, option) -> int:
        view = self.parent()
        w = option.rect.width()
        if view is not None and hasattr(view, 'viewport'):
            w = view.viewport().width()
        return max(w, 120)

    def sizeHint(self, option, index):
        item = index.data(ITEM_ROLE)
        width = self._view_width(option)
        lay = self._layout(item, index.model(), width)
        h = 2 * MARGIN_Y + 2 * PAD + max(lay['content_h'], ICON) + GAP + self._footer_h()
        return QSize(width, int(h))

    def _card_rect(self, rect) -> QRectF:
        return QRectF(rect).adjusted(MARGIN_X, MARGIN_Y, -MARGIN_X, -MARGIN_Y)

    def _more_rect(self, rect) -> QRectF:
        card = self._card_rect(rect)
        return QRectF(card.right() - PAD - ICON - 4, card.top() + PAD - 4, ICON + 8, ICON + 8)

    # ----- painting -----
    def paint(self, p: QPainter, option, index):
        item: Item = index.data(ITEM_ROLE)
        model: ItemModel = index.model()
        lay = self._layout(item, model, self._view_width(option))
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)

        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        card = self._card_rect(option.rect)
        if selected:
            p.setPen(QPen(style.accent(), 1.6))
        else:
            p.setPen(QPen(style.card_border(), 1))
        p.setBrush(style.card_bg(hover or selected))
        p.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)

        inner = card.adjusted(PAD, PAD, -PAD, -PAD)
        content = QRectF(inner.left(), inner.top(), inner.width() - ICON_COL, lay['content_h'])

        p.setPen(style.text_color())
        if lay['kind'] == 'image':
            self._paint_image(p, item, content, lay['thumb'])
        else:
            p.setFont(self.code_font if lay['kind'] == 'code' else self.text_font)
            y = content.top()
            for line in lay['lines']:
                p.drawText(QRectF(content.left(), y, content.width(), lay['line_h']),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, line)
                y += lay['line_h']

        # right column: "more" button on hover, pin marker
        icon_x = inner.right() - ICON
        icon_y = inner.top()
        if hover:
            _render_icon(p, 'MORE', QRectF(icon_x, icon_y, ICON, ICON))
            icon_y += ICON + 6
        if item.pinned:
            _render_icon(p, 'PIN', QRectF(icon_x, icon_y, ICON, ICON))

        # footer: note on the left, category/time on the right
        fh = self._footer_h()
        footer = QRectF(inner.left(), inner.bottom() - fh, inner.width(), fh)
        p.setFont(self.small_font)
        right_parts = []
        if model.show_category:
            right_parts.append(model.category_names.get(item.category_id, ''))
        if lay['extra']:
            right_parts.append(lay['extra'])
        right_parts.append(_ago(item.created_at))
        right = ' · '.join(x for x in right_parts if x)
        fm = p.fontMetrics()
        right_w = fm.horizontalAdvance(right)
        p.setPen(style.secondary_text())
        p.drawText(footer, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, right)
        if item.note:
            note_w = int(footer.width() - right_w - 12)
            note = fm.elidedText('✎ ' + item.note.replace('\n', ' '), Qt.TextElideMode.ElideRight, note_w)
            p.setPen(style.accent())
            p.drawText(QRectF(footer.left(), footer.top(), note_w, fh),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, note)
        p.restore()

    def _paint_image(self, p: QPainter, item: Item, content: QRectF, thumb: QSize):
        key = (item.image_path, thumb.width(), thumb.height())
        pix = self._pixmaps.get(key)
        if pix is None:
            pix = QPixmap(str(self.storage.image_file(item)))
            if not pix.isNull():
                pix = pix.scaled(thumb, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            if len(self._pixmaps) > 200:
                self._pixmaps.clear()
            self._pixmaps[key] = pix
        if pix.isNull():
            p.setPen(style.secondary_text())
            p.drawText(content, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, '[图片丢失]')
            return
        target = QRectF(content.left(), content.top(), pix.width(), pix.height())
        path = QPainterPath()
        path.addRoundedRect(target, 4, 4)
        p.save()
        p.setClipPath(path)
        p.drawPixmap(target.toRect(), pix)
        p.restore()

    # ----- interaction -----
    def editorEvent(self, event, model, option, index):
        if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            if self._more_rect(option.rect).contains(event.position()):
                self.moreClicked.emit(index, event.globalPosition().toPoint())
            else:
                self.itemClicked.emit(index)
            return True
        return super().editorEvent(event, model, option, index)
