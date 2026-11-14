"""A quiet pronunciation guide immediately below its text."""

from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget

from .document_edit import replace_changed_text
from .text_edit import GrowingTextEdit


class PronunciationGuide(QWidget):
    def __init__(self):
        super().__init__()
        self._display_visible = True
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(4)
        self.text = GrowingTextEdit(minimum=38)
        self.text.setObjectName("pronunciationText")
        self.text.setReadOnly(True)
        self.text.setAccessibleName("Pronunciation guide")
        layout.addWidget(self.text, 1)
        self.hide()

    def set_text(self, text):
        replace_changed_text(self.text, text)
        self._update_visibility()

    def set_display_visible(self, visible: bool):
        """Keep a display preference across new text without deleting the guide."""
        self._display_visible = bool(visible)
        self._update_visibility()

    def _update_visibility(self):
        self.setVisible(self._display_visible and bool(self.text.toPlainText().strip()))
