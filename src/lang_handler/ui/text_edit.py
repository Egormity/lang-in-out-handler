"""Text editors that use their content height inside a shared scrolling pane."""

import math

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QPlainTextEdit


class GrowingTextEdit(QPlainTextEdit):
    def __init__(self, *, minimum=90):
        super().__init__()
        self.minimum = minimum
        self._sizing = False
        self.setMinimumWidth(0)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.document().documentLayout().documentSizeChanged.connect(self.fit_content)
        self.textChanged.connect(self.fit_content)

    def fit_content(self, *_):
        if self._sizing:
            return
        self._sizing = True
        try:
            document = self.document()
            layout = document.documentLayout()
            # QPlainTextDocumentLayout.documentSize().height() counts lines,
            # not pixels. Font fallback (especially CJK) can make those lines
            # taller than this widget's primary font metrics.
            height = document.documentMargin()
            block = document.begin()
            while block.isValid():
                layout.ensureBlockLayout(block)
                height += layout.blockBoundingRect(block).height()
                block = block.next()
            # Block bounds include the final bottom document margin. Add the
            # viewport's frame/style padding, measured rather than assumed.
            # Qt's scrollbar range treats an exact bottom edge as overflowing.
            height += self.height() - self.viewport().height() + 1
            self.setFixedHeight(max(self.minimum, min(16_000_000, math.ceil(height))))
        finally:
            self._sizing = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_content()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.ApplicationFontChange,
                            QEvent.Type.StyleChange):
            self.fit_content()
