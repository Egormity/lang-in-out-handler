"""A compact, pinnable pair of continuous caption documents."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QSplitter, QVBoxLayout, QWidget

from ..results import TranslationResult
from ..window_pin import WindowPin
from .caption_audio import CaptionAudio
from .common import label, language_value
from .continuous_pane import ContinuousPane
from .icons import icon_button
from .language_selectors import (
    select_language,
    source_language_selector,
    target_language_selector,
)
from .theme import STYLE
from .translucent_window import TRANSLUCENT_CONTENT_STYLE, TranslucentWindow


class CaptionOverlay(TranslucentWindow):
    start_requested = Signal()
    stop_requested = Signal()
    options_changed = Signal(object)
    speech_requested = Signal(str)
    audio_requested = Signal(str, object)
    speech_stop_requested = Signal()
    cleared = Signal()

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.setWindowTitle("Lang In/Out · Captions")
        self.setWindowFlags(Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setStyleSheet(STYLE + TRANSLUCENT_CONTENT_STYLE)
        self.resize(850, 210)
        self.setMinimumSize(460, 130)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 2, 6, 4)
        layout.setSpacing(0)
        self.header = QWidget()
        toolbar = QHBoxLayout(self.header)
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(2)
        layout.addWidget(self.header)
        self.stop_audio_button = icon_button("stop", "Stop audio")
        self.stop_audio_button.clicked.connect(self.speech_stop_requested)
        self.stop_audio_button.hide()
        self.clear_button = icon_button("clear", "Clear captions")
        self.clear_button.clicked.connect(self.clear)
        self.hide_button = icon_button("close", "Hide captions")
        self.hide_button.clicked.connect(self.hide)
        self.start_button = icon_button("play", "Start captions")
        self.start_button.clicked.connect(self.start_requested)
        self.stop_button = icon_button("stop", "Stop captions")
        self.stop_button.clicked.connect(self.stop_requested)
        self.pin_status = label("", True)
        self.pin_status.hide()
        layout.addWidget(self.pin_status)
        self.splitter = QSplitter()
        self.splitter.setChildrenCollapsible(False)
        self.transcript = ContinuousPane(
            "Transcript", "Captions appear here.", compact=True, audio_class=CaptionAudio
        )
        self.translation = ContinuousPane("Translation", "", compact=True, audio_class=CaptionAudio)
        self.source_language = source_language_selector(settings.output_language)
        self.source_language.currentIndexChanged.connect(
            lambda: self.options_changed.emit({"output_language": language_value(self.source_language)})
        )
        self.target = target_language_selector(settings.target_language)
        self.target.currentTextChanged.connect(
            lambda value: self.options_changed.emit({"target_language": value})
        )
        self.source_controls = self._header_controls(self.transcript, self.source_language)
        self.translation_controls = self._header_controls(self.translation, self.target)
        toolbar.addWidget(self.source_controls, 1)
        toolbar.addWidget(self.translation_controls, 1)
        self.status_indicator = QLabel()
        self.status_indicator.setFixedSize(16, 30)
        self.status_indicator.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_indicator.setAccessibleName("Captions ready")
        toolbar.addWidget(self.status_indicator)
        for control in (self.stop_audio_button, self.clear_button, self.start_button,
                        self.stop_button, self.hide_button):
            control.setFixedSize(30, 30)
            toolbar.addWidget(control)
        for pane in (self.transcript, self.translation):
            pane.speech_requested.connect(self.speech_requested)
            pane.audio_requested.connect(self.audio_requested)
            self.splitter.addWidget(pane)
        self.splitter.setSizes([420, 420])
        layout.addWidget(self.splitter, 1)
        self.empty = label("Choose a visible pane in Caption settings.", True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty, 1)
        # Status remains queryable, but never adds/removes a footer while audio
        # requests start and finish. The header reserves a fixed indicator slot.
        self.status = QLabel(self)
        self.status.hide()
        self.pin_control = WindowPin(self)
        self.pin_control.message.connect(self._pin_message)
        self.set_capture_state("idle")
        self.update_settings(settings)

    def _header_controls(self, pane, selector):
        pane.layout().removeWidget(pane.heading)
        pane.heading.hide()
        pane.layout().removeItem(pane.actions)
        pane.actions.removeWidget(pane.copy)
        pane.actions.removeWidget(pane.audio)
        pane.layout().setContentsMargins(0, 0, 0, 0)
        pane.layout().setSpacing(0)
        selector.setMinimumWidth(90)
        selector.setMaximumWidth(160)
        selector.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        selector.setStyleSheet("QComboBox#paneLanguage { padding-right: 0; }")
        pane.copy.setFixedSize(30, 30)
        group = QWidget()
        row = QHBoxLayout(group)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(selector, 1)
        row.addWidget(pane.copy)
        row.addWidget(pane.audio)
        row.addStretch()
        return group

    def _pin_message(self, message):
        self.pin_status.setText(message)
        self.pin_status.setVisible(bool(message))

    def showEvent(self, event):
        super().showEvent(event)
        self.pin_control.on_show()

    def update_settings(self, settings):
        self.settings = settings
        self.transcript.setVisible(settings.transcript_visible)
        self.translation.setVisible(settings.translation_visible)
        self.source_controls.setVisible(settings.transcript_visible)
        self.translation_controls.setVisible(settings.translation_visible)
        select_language(self.source_language, settings.output_language, source=True)
        select_language(self.target, settings.target_language)
        visible = settings.transcript_visible or settings.translation_visible
        self.splitter.setVisible(visible)
        self.empty.setVisible(not visible)
        self.set_background_opacity(settings.overlay_opacity)
        for pane in (self.transcript, self.translation):
            pane.set_text_size(settings.font_size)
            pane.set_pronunciation_visible(settings.caption_pronunciation_visible)
        if not self.pin_control.verified or self.pin_control.desired != settings.overlay_on_top:
            self.pin_control.request(settings.overlay_on_top)

    def set_capture_state(self, state, pending=0):
        if state not in {"idle", "recording", "finishing"}:
            raise ValueError(f"Unknown caption capture state: {state}")
        self.capture_state = state
        self.pending = max(0, int(pending))
        self.start_button.setVisible(state == "idle")
        self.start_button.setEnabled(state == "idle")
        self.stop_button.setVisible(state != "idle")
        self.stop_button.setEnabled(state == "recording")
        self.stop_button.setAccessibleName("Finishing captions" if state == "finishing" else "Stop captions")
        self.stop_button.setToolTip(
            f"Finishing {self.pending} pending request(s)." if state == "finishing" and self.pending
            else "Finishing the remaining audio." if state == "finishing" else "Stop captions"
        )
        self.transcript.text.setPlaceholderText(
            "Listening…" if state == "recording" else "Captions appear here."
        )

    def append_caption(self, text, translation="", *, segment_id=None):
        result = translation if isinstance(translation, TranslationResult) else TranslationResult(translation)
        self.transcript.append(text, result.source_pronunciation, segment_id=segment_id)
        self.translation.append(result.translation, result.translation_pronunciation, segment_id=segment_id)

    def annotate_translation(self, segment_id, result):
        if self.transcript.revise(segment_id, pronunciation=result.source_pronunciation):
            self.translation.upsert(segment_id, result.translation, result.translation_pronunciation)

    def set_status(self, text, *, warning=False):
        self.status.setText(text)
        active = text not in ("", "Ready", "Listening…", "Listening to system audio…")
        self.status_indicator.setText("!" if active and warning else "…" if active else "")
        self.status_indicator.setToolTip(text)
        self.status_indicator.setAccessibleName(text if active else "Captions ready")
        self.status_indicator.setStyleSheet(
            "color: #e5bd78; background: transparent;" if warning else
            "color: #99a59e; background: transparent;"
        )

    def set_speech_active(self, active):
        self.stop_audio_button.setVisible(active)

    def clear(self):
        self.transcript.clear()
        self.translation.clear()
        self.cleared.emit()

    def closeEvent(self, event):
        self.pin_control.stop()
        self.hide()
        event.ignore()
