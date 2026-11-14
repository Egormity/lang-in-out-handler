"""Mixed-script documents must not scroll invisibly inside their outer pane."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor

from lang_handler.results import TranslationResult
from lang_handler.settings import Settings
from lang_handler.ui.common import TextPane
from lang_handler.ui.overlay import CaptionOverlay
from lang_handler.ui.theme import STYLE

JAPANESE = (
    "今日はいい天気ですね。日本語の文字とEnglishが混ざる文章です。"
    "窓の下まで正しく表示されることを確認します。"
)


def assert_complete(editor, qtbot):
    qtbot.wait(1)  # Let outer layouts apply queued geometry changes before inspecting the viewport.
    qtbot.waitUntil(lambda: editor.verticalScrollBar().maximum() == 0)
    end = QTextCursor(editor.document())
    end.movePosition(QTextCursor.MoveOperation.End)
    assert editor.cursorRect(end).bottom() < editor.viewport().height()
    assert editor.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff


def make_pane(qtbot):
    pane = TextPane("Transcript", "")
    pane.setStyleSheet(STYLE)
    pane.resize(420, 300)
    qtbot.addWidget(pane)
    pane.show()
    return pane


@pytest.mark.parametrize("text", [
    JAPANESE * 8,
    ("Latin line followed by 日本語。\n" + JAPANESE + "\n\n") * 12,
    ("日本語🙂 English العربية 한글。\n" + JAPANESE + "\n") * 50,
])
def test_fallback_font_and_paragraph_heights_leave_all_text_visible(qtbot, text):
    pane = make_pane(qtbot)
    pane.text.setPlainText(text + "終わり")
    assert_complete(pane.text, qtbot)
    assert pane.scroll.verticalScrollBar().maximum() > 0


def test_wrapping_refits_after_narrowing_and_widening(qtbot):
    pane = make_pane(qtbot)
    pane.text.setPlainText(JAPANESE * 8)
    heights = []
    for width in (420, 750, 300, 950):
        pane.resize(width, 300)
        qtbot.waitUntil(lambda width=width: pane.width() == width)
        assert_complete(pane.text, qtbot)
        heights.append(pane.text.height())
    assert heights[1] < heights[0] < heights[2]
    assert heights[3] < heights[1]


def test_font_and_style_changes_remeasure_actual_pixels(qtbot):
    pane = make_pane(qtbot)
    pane.text.setPlainText(JAPANESE * 4)
    heights = []
    for pixels in (14, 32, 18):
        pane.text.setStyleSheet(f"font-size: {pixels}px; padding: 11px 3px;")
        assert_complete(pane.text, qtbot)
        heights.append(pane.text.height())
    assert heights[1] > heights[2] > heights[0]
    # A font change without new wrapping must also update the fixed height.
    pane.text.setPlainText("日本語")
    pane.text.setStyleSheet("font-size: 18px;")
    assert_complete(pane.text, qtbot)
    small = pane.text.height()
    pane.text.setStyleSheet("font-size: 48px;")
    assert_complete(pane.text, qtbot)
    assert pane.text.height() > small


def test_shorter_replacement_shrinks_without_internal_scrolling(qtbot):
    pane = make_pane(qtbot)
    pane.text.setPlainText(JAPANESE * 12)
    assert_complete(pane.text, qtbot)
    previous = pane.text.height()
    pane.text.setPlainText("最後の一行。")
    assert_complete(pane.text, qtbot)
    assert pane.text.height() < previous
    pane.text.clear()
    assert_complete(pane.text, qtbot)
    assert pane.text.height() >= pane.text.minimum


def test_caption_source_and_romaji_share_one_outer_scrollbar_without_clipping(qtbot):
    overlay = CaptionOverlay(Settings(
        overlay_on_top=False, font_size=21, caption_pronunciation_visible=True,
    ))
    qtbot.addWidget(overlay)
    overlay.resize(850, 400)
    overlay.show()
    overlay.append_caption(
        JAPANESE * 8,
        TranslationResult("Translation. " * 30, "Kyō wa ii tenki desu ne. " * 35),
        segment_id=1,
    )
    try:
        for pane in (overlay.transcript, overlay.translation):
            assert_complete(pane.text, qtbot)
        pronunciation = overlay.transcript.pronunciation
        assert_complete(pronunciation.text, qtbot)
        assert pronunciation.y() >= overlay.transcript.text.geometry().bottom()
        assert overlay.transcript.scroll.verticalScrollBar().maximum() > 0
        for pixels in (14, 32, 21):
            overlay.transcript.set_text_size(pixels)
            assert_complete(overlay.transcript.text, qtbot)
            assert_complete(pronunciation.text, qtbot)
    finally:
        overlay.pin_control.stop()
