"""One flowing text document backed by individually revisable audio fragments."""

from collections import OrderedDict
from contextlib import contextmanager

from PySide6.QtCore import Signal

from ..caption_paragraphs import format_caption_paragraphs
from ..text_utils import flowing_text
from .common import TextPane
from .document_edit import replace_changed_text
from .document_scroll import DocumentScroll


class ContinuousPane(TextPane):
    content_changed = Signal()

    def __init__(self, title, placeholder, *, compact=False, audio_class=None):
        super().__init__(title, placeholder, audio_class=audio_class)
        self.text.textChanged.connect(self.content_changed)
        self._fragments = OrderedDict()
        self._anonymous = 0
        self._batch_depth = 0
        self._dirty = False
        self._rendering = False
        self._raw_text = ""
        self.copy.text_provider = self.toPlainText
        self._scrolling = DocumentScroll(self)
        if compact:
            self.layout().setContentsMargins(4, 2, 4, 2)
            self.text.minimum = 48

    def append(self, text, pronunciation="", *, segment_id=None):
        if not text.strip():
            return
        if segment_id is None:
            self._anonymous += 1
            segment_id = ("local", self._anonymous)
        self._fragments[segment_id] = (text.strip(), pronunciation.strip())
        self._render()

    def contains(self, segment_id):
        return segment_id in self._fragments

    def revise(self, segment_id, text=None, pronunciation=""):
        if not self.contains(segment_id):
            return False
        if text is None:
            text = self._fragments[segment_id][0]
        self._fragments[segment_id] = (text.strip(), pronunciation.strip())
        self._render()
        return True

    def upsert(self, segment_id, text, pronunciation=""):
        self._fragments[segment_id] = (text.strip(), pronunciation.strip())
        if all(isinstance(key, int) for key in self._fragments):
            self._fragments = OrderedDict(sorted(self._fragments.items()))
        self._render()

    def set_pronunciation_for(self, segment_id, pronunciation):
        if not self.contains(segment_id):
            return False
        text, _ = self._fragments[segment_id]
        return self.revise(segment_id, text, pronunciation)

    def _render(self):
        if self._batch_depth:
            self._dirty = True
            return
        text = flowing_text(part[0] for part in self._fragments.values())
        pronunciation = flowing_text(part[1] for part in self._fragments.values())
        with self._scrolling.update():
            self._rendering = True
            try:
                self._raw_text = text
                replace_changed_text(self.text, format_caption_paragraphs(text))
                self.set_pronunciation(pronunciation)
            finally:
                self._rendering = False

    def _changed(self):
        super()._changed(reset_pronunciation=not getattr(self, "_rendering", False))

    @contextmanager
    def batch_update(self):
        """Publish a group of fragment revisions as one coherent document edit."""
        self._batch_depth += 1
        try:
            yield self
        finally:
            self._batch_depth -= 1
            if not self._batch_depth and self._dirty:
                self._dirty = False
                self._render()

    def clear(self):
        self._fragments.clear()
        self._scrolling.reset()
        self._render()

    def toPlainText(self):
        return self._raw_text

    def _request_audio(self):
        text = (self.text.textCursor().selectedText().replace("\u2029", "\n")
                or self.toPlainText())
        self.speech_requested.emit(text)
        self.audio_requested.emit(text, self.audio)

    def set_text_size(self, pixels):
        with self._scrolling.update():
            self.text.setStyleSheet(f"font-size: {pixels}px;")
            self.text.fit_content()
