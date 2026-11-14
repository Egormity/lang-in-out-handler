"""One compact header leaves the caption document usable at small window sizes."""

import wave
from dataclasses import replace

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication

from lang_handler.results import TranslationResult
from lang_handler.settings import Settings
from lang_handler.ui.overlay import CaptionOverlay


@pytest.fixture
def overlay(qtbot):
    widget = CaptionOverlay(Settings(overlay_on_top=False))
    qtbot.addWidget(widget)
    widget.resize(460, 130)
    widget.show()
    qtbot.wait(10)
    yield widget
    widget.clear()


def silent_wav(path):
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
        output.writeframes(bytes(16_000 * 2 * 2))
    return path


def test_one_header_contains_all_controls_and_document_uses_remaining_height(overlay, qtbot):
    overlay.set_speech_active(True)
    overlay.set_capture_state("recording")
    qtbot.wait(10)
    assert overlay.size().width() == 460 and overlay.height() == 130
    assert overlay.header.height() <= 34
    controls = (
        overlay.source_language, overlay.target, overlay.transcript.copy, overlay.transcript.audio,
        overlay.translation.copy, overlay.translation.audio, overlay.stop_audio_button,
        overlay.clear_button, overlay.stop_button, overlay.hide_button,
    )
    rectangles = []
    for control in controls:
        assert overlay.header.isAncestorOf(control)
        assert control.isVisible()
        rect = control.rect().translated(control.mapTo(overlay.header, QPoint()))
        assert overlay.header.rect().contains(rect)
        assert all(not rect.intersects(other) for other in rectangles)
        rectangles.append(rect)
    assert overlay.splitter.y() <= overlay.header.geometry().bottom() + 1
    for pane in (overlay.transcript, overlay.translation):
        assert pane.heading.isHidden()
        assert pane.layout().count() == 1
        assert pane.layout().itemAt(0).widget() is pane.scroll
        assert pane.scroll.height() >= overlay.height() - overlay.header.height() - 8


@pytest.mark.parametrize("transcript,translation", [(True, False), (False, True), (False, False)])
def test_hidden_panes_hide_their_header_group_without_reserving_space(overlay, transcript, translation):
    overlay.update_settings(replace(overlay.settings, transcript_visible=transcript,
                                    translation_visible=translation))
    assert overlay.source_controls.isVisible() == transcript
    assert overlay.translation_controls.isVisible() == translation
    assert overlay.transcript.isVisible() == transcript
    assert overlay.translation.isVisible() == translation
    assert overlay.empty.isVisible() == (not transcript and not translation)


def test_header_copy_and_speech_actions_keep_their_corresponding_text(overlay):
    overlay.append_caption("日本語", "Japanese")
    requested = QSignalSpy(overlay.audio_requested)
    for pane, text in ((overlay.transcript, "日本語"), (overlay.translation, "Japanese")):
        pane.copy.click()
        assert QApplication.clipboard().text() == text
        pane.speak.click()
    assert requested.count() == 2
    assert requested.at(0) == ["日本語", overlay.transcript.audio]
    assert requested.at(1) == ["Japanese", overlay.translation.audio]


def test_generated_players_open_in_popups_without_widening_overlay_and_reset_on_edit(
    overlay, qtbot, tmp_path,
):
    overlay.append_caption("日本語", "Japanese", segment_id=1)
    path = silent_wav(tmp_path / "silence.wav")
    for pane in (overlay.transcript, overlay.translation):
        pane.audio.set_audio(path, autoplay=False)
    qtbot.wait(20)
    assert overlay.width() == 460
    assert overlay.minimumSizeHint().width() <= 460
    audio = overlay.transcript.audio
    assert audio.width() == 30
    assert audio.speak.isVisible()
    audio.speak.click()
    qtbot.wait(10)
    assert audio.popup.isVisible()
    assert audio.popup.width() <= 320
    assert audio.speed.isVisible() and audio.progress.isVisible()
    assert audio.time.isVisible()
    assert audio.popup.grab().toImage().pixelColor(2, 2).alpha() == 255
    generated = QSignalSpy(overlay.audio_requested)
    audio.speed.setCurrentIndex(audio.speed.findData(1.5))
    assert audio.player.playbackRate() == 1.5
    assert generated.count() == 0
    audio.audio_output.setMuted(True)
    audio.play()
    qtbot.waitUntil(lambda: audio.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState)
    audio.popup.hide()
    assert audio.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
    audio.speak.click()
    assert audio.popup.isVisible()
    overlay.transcript.revise(1, "新しい言葉")
    assert not audio.popup.isVisible()
    assert not audio.path
    assert audio.player.playbackState() == QMediaPlayer.PlaybackState.StoppedState


def test_optional_pronunciation_remains_hidden_across_revisions_and_can_be_shown(overlay):
    result = TranslationResult("Hello", "konnichiwa", "hello")
    overlay.append_caption("こんにちは", result, segment_id=1)
    assert overlay.transcript.pronunciation.isHidden()
    assert overlay.translation.pronunciation.isHidden()
    overlay.update_settings(replace(overlay.settings, caption_pronunciation_visible=True))
    assert overlay.transcript.pronunciation.isVisible()
    assert overlay.translation.pronunciation.isVisible()
    overlay.update_settings(replace(overlay.settings, caption_pronunciation_visible=False))
    overlay.annotate_translation(1, result)
    assert overlay.transcript.pronunciation.isHidden()
    assert overlay.translation.pronunciation.isHidden()
    assert overlay.transcript.pronunciation.text.toPlainText() == "konnichiwa"
