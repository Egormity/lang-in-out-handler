"""Selectable handwriting candidates with an action for each reading."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from .common import label
from .copy_button import CopyButton
from .icons import icon_button
from .inline_audio import InlineAudio


class CandidateRow(QWidget):
    speech_requested = Signal(str)
    audio_requested = Signal(str, object)

    def __init__(self, text: str, index: int):
        super().__init__()
        self.text = text
        self.setObjectName("candidateRow")
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 5, 4, 5)
        row.setSpacing(6)
        reading = QLabel(text)
        reading.setWordWrap(True)
        reading.setMinimumWidth(0)
        reading.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        reading.setStyleSheet("font-size: 20px;")
        reading.setTextFormat(Qt.TextFormat.PlainText)
        reading.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        reading.setAccessibleName(f"Candidate {index}: {text}")
        row.addWidget(reading, 1)
        self.copy = CopyButton(f"Copy candidate {index}", lambda: self.text)
        self.copy.setObjectName("quiet")
        self.copy.setAccessibleName(f"Copy candidate {index}")
        row.addWidget(self.copy)
        self.audio = InlineAudio()
        self.speak = self.audio.speak
        self.speak.setObjectName("quiet")
        self.speak.setAccessibleName(f"Speak candidate {index}")
        self.audio.requested.connect(self._request_audio)
        row.addWidget(self.audio)

    def _request_audio(self):
        self.speech_requested.emit(self.text)
        self.audio_requested.emit(self.text, self.audio)


class DrawingCandidates(QWidget):
    speech_requested = Signal(str)
    audio_requested = Signal(str, object)
    speech_stop_requested = Signal()

    def __init__(self):
        super().__init__()
        self.rows = []
        self.items = []
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        header = QHBoxLayout()
        header.addStretch()
        self.stop = icon_button("stop", "Stop audio")
        self.stop.setObjectName("quiet")
        self.stop.clicked.connect(self.speech_stop_requested)
        self.stop.hide()
        header.addWidget(self.stop)
        layout.addLayout(header)
        self.rows_layout = QVBoxLayout()
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(2)
        layout.addLayout(self.rows_layout)
        self.empty = label("Recognized readings will appear here.", True)
        self.rows_layout.insertWidget(0, self.empty)

    def set_items(self, items: list[str]):
        layout = self.layout()
        # Publish the new layout as a batch so the outer scroll area keeps its range.
        layout.setEnabled(False)
        try:
            self.clear()
            self.items = list(items)
            if not self.items:
                self.empty.setText("No readable handwriting found.")
            self.empty.setVisible(not self.items)
            for index, text in enumerate(self.items, 1):
                row = CandidateRow(text, index)
                row.speech_requested.connect(self.speech_requested)
                row.audio_requested.connect(self.audio_requested)
                self.rows.append(row)
                self.rows_layout.addWidget(row)
                row.show()
        finally:
            layout.setEnabled(True)

    def clear(self):
        self.items = []
        for row in self.rows:
            row.audio.reset()
            self.rows_layout.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.rows.clear()
        self.empty.setText("Recognized readings will appear here.")
        self.empty.show()

    def set_speech_active(self, active):
        self.stop.setVisible(active)
