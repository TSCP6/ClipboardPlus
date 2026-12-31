"""Small Fluent dialogs: note editor, new/rename category, pick category."""
from qfluentwidgets import (BodyLabel, CheckBox, ComboBox, LineEdit, MessageBoxBase, PlainTextEdit,
                            SubtitleLabel)

NEW_CATEGORY = object()


class NoteDialog(MessageBoxBase):
    def __init__(self, note: str, parent=None):
        super().__init__(parent)
        self.viewLayout.addWidget(SubtitleLabel('编辑备注', self))
        self.edit = PlainTextEdit(self)
        self.edit.setPlaceholderText('给这条内容写点说明，方便以后搜索…')
        self.edit.setPlainText(note)
        self.edit.setFixedHeight(110)
        self.viewLayout.addWidget(self.edit)
        self.yesButton.setText('保存')
        self.cancelButton.setText('取消')
        self.widget.setMinimumWidth(320)
        self.edit.setFocus()

    def note(self) -> str:
        return self.edit.toPlainText().strip()


class CategoryDialog(MessageBoxBase):
    """New category (with the permanent checkbox) or rename (name only)."""

    def __init__(self, parent=None, name: str = '', rename: bool = False, permanent: bool = True):
        super().__init__(parent)
        self.viewLayout.addWidget(SubtitleLabel('重命名分类' if rename else '新建分类', self))
        self.name_edit = LineEdit(self)
        self.name_edit.setPlaceholderText('分类名称')
        self.name_edit.setText(name)
        self.name_edit.setClearButtonEnabled(True)
        self.viewLayout.addWidget(self.name_edit)
        self.permanent_box = None
        if not rename:
            self.permanent_box = CheckBox('永久保存此分类', self)
            self.permanent_box.setChecked(permanent)
            self.viewLayout.addWidget(self.permanent_box)
        self.yesButton.setText('确定')
        self.cancelButton.setText('取消')
        self.widget.setMinimumWidth(320)
        self.yesButton.setEnabled(bool(name.strip()))
        self.name_edit.textChanged.connect(lambda t: self.yesButton.setEnabled(bool(t.strip())))
        self.name_edit.setFocus()

    def name(self) -> str:
        return self.name_edit.text().strip()

    def permanent(self) -> bool:
        return bool(self.permanent_box and self.permanent_box.isChecked())


class PickCategoryDialog(MessageBoxBase):
    """Choose a target category; returns a Category or NEW_CATEGORY."""

    def __init__(self, categories, parent=None):
        super().__init__(parent)
        self.viewLayout.addWidget(SubtitleLabel('复制到分类', self))
        self.combo = ComboBox(self)
        self._choices = list(categories) + [NEW_CATEGORY]
        for c in categories:
            self.combo.addItem(c.name)
        self.combo.addItem('+ 新建分类…')
        self.viewLayout.addWidget(self.combo)
        if not categories:
            self.viewLayout.addWidget(BodyLabel('还没有自建分类，选择“新建分类”创建一个。', self))
        self.yesButton.setText('复制')
        self.cancelButton.setText('取消')
        self.widget.setMinimumWidth(320)

    def choice(self):
        return self._choices[self.combo.currentIndex()]
