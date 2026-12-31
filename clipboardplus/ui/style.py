"""Colors and fonts shared by the UI (Windows 11 clipboard look)."""
from PySide6.QtGui import QColor, QFont
from qfluentwidgets import isDarkTheme, themeColor

UI_FONT = 'Microsoft YaHei UI'
CODE_FONTS = ['Cascadia Mono', 'Consolas', 'Courier New']


def font(size: float = 9.5, weight=QFont.Weight.Normal) -> QFont:
    f = QFont(UI_FONT)
    f.setPointSizeF(size)
    f.setWeight(weight)
    return f


def code_font(size: float = 9.0) -> QFont:
    f = QFont()
    f.setFamilies(CODE_FONTS)
    f.setPointSizeF(size)
    f.setStyleHint(QFont.StyleHint.Monospace)
    return f


def window_bg() -> QColor:
    return QColor(32, 32, 32) if isDarkTheme() else QColor(243, 243, 243)


def window_border() -> QColor:
    return QColor(255, 255, 255, 20) if isDarkTheme() else QColor(0, 0, 0, 25)


def card_bg(hover: bool) -> QColor:
    if isDarkTheme():
        return QColor(50, 50, 50) if hover else QColor(43, 43, 43)
    return QColor(249, 249, 249) if hover else QColor(255, 255, 255)


def card_border() -> QColor:
    return QColor(255, 255, 255, 14) if isDarkTheme() else QColor(0, 0, 0, 15)


def text_color() -> QColor:
    return QColor(255, 255, 255) if isDarkTheme() else QColor(26, 26, 26)


def secondary_text() -> QColor:
    return QColor(255, 255, 255, 140) if isDarkTheme() else QColor(0, 0, 0, 115)


def accent() -> QColor:
    return themeColor()
