"""A header-sized speech action with the existing player in a small popup."""

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QFrame, QHBoxLayout

from .icons import icon
from .inline_audio import InlineAudio
from .theme import STYLE


class CaptionAudio(InlineAudio):
    """Keep captions narrow even when both passages have generated speech."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(30, 30)
        self.speak.setFixedSize(30, 30)
        self.speak.clicked.disconnect(self.requested)
        self.speak.clicked.connect(self._activate)
        self.layout().removeWidget(self.controls)
        self.popup = QFrame(self, Qt.WindowType.Popup)
        self.popup.setObjectName("captionAudioPopup")
        self.popup.setStyleSheet(STYLE + """
            QFrame#captionAudioPopup { background: #252d28; border: 1px solid #4d6153; }
            QFrame#captionAudioPopup QWidget { background: #252d28; }
        """)
        row = QHBoxLayout(self.popup)
        row.setContentsMargins(8, 6, 8, 6)
        row.addWidget(self.controls)
        self.controls.setFixedWidth(270)
        self.popup.hide()

    def sizeHint(self):
        return QSize(30, 30)

    def minimumSizeHint(self):
        return self.sizeHint()

    def _activate(self):
        if not self.path:
            self.requested.emit()
            return
        self.controls.show()
        self.time.show()
        self.popup.adjustSize()
        position = self.mapToGlobal(QPoint(0, self.height() + 3))
        available = self.screen().availableGeometry()
        position.setX(max(available.left(), min(position.x(), available.right() - self.popup.width() + 1)))
        if position.y() + self.popup.height() > available.bottom():
            position.setY(self.mapToGlobal(QPoint()).y() - self.popup.height() - 3)
        self.popup.move(position)
        self.popup.show()

    def set_audio(self, path, *, autoplay=True):
        super().set_audio(path, autoplay=autoplay)
        self.setFixedWidth(30)
        if self.path:
            self.speak.show()
            self._update_launcher()

    def _playback_changed(self, state):
        super()._playback_changed(state)
        self._update_launcher()

    def _update_launcher(self):
        if not self.path:
            return
        playing = self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self.speak.setIcon(icon("pause" if playing else "play"))
        self.speak.setAccessibleName("Open audio player")
        self.speak.setToolTip("Audio player · pause, seek, and change speed")

    def reset(self):
        self.popup.hide()
        super().reset()
        self.setFixedWidth(30)
        self.speak.setIcon(icon("speak"))
        self.speak.setAccessibleName("Read caption text aloud")
        self.speak.setToolTip("Read selected text, or the whole pane.")

    def hideEvent(self, event):
        self.popup.hide()
        super().hideEvent(event)
