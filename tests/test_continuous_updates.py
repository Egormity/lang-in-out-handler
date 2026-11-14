"""Caption revisions keep one live document and a stable, user-controlled viewport."""

from PySide6.QtCore import QAbstractAnimation, QPoint, QPointF, Qt
from PySide6.QtGui import QTextCursor, QWheelEvent
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication

from lang_handler.ui.continuous_pane import ContinuousPane
from lang_handler.ui.theme import STYLE


def document(qtbot):
    pane = ContinuousPane("Transcript", "")
    qtbot.addWidget(pane)
    pane.setStyleSheet(STYLE)
    pane.resize(420, 280)
    pane.show()
    return pane


def at_bottom(qtbot, pane):
    bar = pane.scroll.verticalScrollBar()
    qtbot.waitUntil(lambda: not pane._scrolling._pending
                   and bar.maximum() > 0 and bar.value() == bar.maximum())


def test_minimal_edit_preserves_document_and_unicode_selection(qtbot, monkeypatch):
    pane = document(qtbot)
    original = "🙂 prefix 選択 suffix"
    pane.append(original, segment_id=1)
    qtbot.wait(20)
    doc = pane.text.document()
    cursor = pane.text.textCursor()
    position = len(original[:original.index("選択")].encode("utf-16-le")) // 2
    cursor.setPosition(position)
    cursor.setPosition(position + 2, QTextCursor.MoveMode.KeepAnchor)
    pane.text.setTextCursor(cursor)
    changes = QSignalSpy(doc.contentsChange)

    def reset_forbidden(*args):
        raise AssertionError("A caption revision must not reset the whole document")

    monkeypatch.setattr(pane.text, "setPlainText", reset_forbidden)
    revised = "🙂 a longer prefix 選択 suffix"
    pane.revise(1, revised)
    assert pane.text.document() is doc
    assert pane.toPlainText() == revised
    assert pane.text.textCursor().selectedText() == "選択"
    assert changes.count() == 1
    _, removed, added = changes.at(0)
    assert removed == 0 and added == len("a longer ")


def test_nested_batches_emit_one_coherent_text_update_and_keep_revisable_fragments(qtbot):
    pane = document(qtbot)
    with pane.batch_update():
        pane.append("I saw her", segment_id=1)
        pane.append("duck nearby.", segment_id=2)
    updates = QSignalSpy(pane.content_changed)
    intermediate = []
    pane.content_changed.connect(lambda: intermediate.append(pane.toPlainText()))
    with pane.batch_update():
        pane.upsert(1, "I saw her duck")
        assert pane.toPlainText() == "I saw her duck nearby."
        with pane.batch_update():
            pane.upsert(2, "near the pond.")
            pane.upsert(3, "It was quiet.")
        assert updates.count() == 0
    assert updates.count() == 1
    assert intermediate == ["I saw her duck near the pond. It was quiet."]
    assert list(pane._fragments) == [1, 2, 3]
    assert pane.revise(2, "by the water.")
    assert pane.toPlainText() == "I saw her duck by the water. It was quiet."


def test_follow_scroll_moves_forward_without_resetting_or_bouncing(qtbot):
    pane = document(qtbot)
    pane.append("\n".join(f"Line {i}: words to read." for i in range(25)), segment_id=1)
    at_bottom(qtbot, pane)
    bar = pane.scroll.verticalScrollBar()
    start = bar.value()
    positions = []
    bar.valueChanged.connect(positions.append)
    with pane.batch_update():
        pane.upsert(2, "A newly recognized sentence that wraps over several lines.")
        pane.upsert(3, "Another complete sentence follows it.")
    at_bottom(qtbot, pane)
    assert bar.value() > start
    assert positions == sorted(positions)
    assert all(start <= value <= bar.maximum() for value in positions)
    assert any(start < value < bar.maximum() for value in positions)


def test_user_scroll_interrupts_follow_and_new_text_does_not_pull_reader_down(qtbot):
    pane = document(qtbot)
    pane.append("\n".join(f"Line {i}: text." for i in range(35)), segment_id=1)
    at_bottom(qtbot, pane)
    bar = pane.scroll.verticalScrollBar()
    pane.append("\n".join("A new sentence." for _ in range(8)), segment_id=2)
    qtbot.wait(35)
    bar.setValue(100)
    qtbot.wait(220)
    assert bar.value() == 100
    pane.append("More new words.", segment_id=3)
    qtbot.wait(220)
    assert bar.value() == 100
    assert not pane._scrolling.following
    bar.setValue(bar.maximum())
    pane.append("Follow the next sentence.", segment_id=4)
    at_bottom(qtbot, pane)
    assert pane._scrolling.following


def test_reader_anchor_and_selection_survive_insertions_before_visible_text(qtbot):
    pane = document(qtbot)
    original = "\n".join(f"Line {i}: distinctive words to read." for i in range(50))
    pane.append(original, segment_id=1)
    at_bottom(qtbot, pane)
    bar = pane.scroll.verticalScrollBar()
    bar.setValue(400)
    viewport = pane.scroll.viewport()
    anchor = QTextCursor(pane.text.cursorForPosition(pane.text.viewport().mapFrom(viewport, QPoint(5, 2))))
    before = pane.text.viewport().mapTo(viewport, pane.text.cursorRect(anchor).topLeft()).y()
    selection = pane.text.textCursor()
    displayed = pane.text.toPlainText()
    start = displayed.index("distinctive", displayed.index("Line 10:"))
    selection.setPosition(start)
    selection.setPosition(start + len("distinctive"), QTextCursor.MoveMode.KeepAnchor)
    pane.text.setTextCursor(selection)
    pane.revise(1, "An inserted introductory paragraph.\n" * 5 + original)
    qtbot.wait(80)
    after = pane.text.viewport().mapTo(viewport, pane.text.cursorRect(anchor).topLeft()).y()
    assert abs(after - before) <= 1
    assert bar.value() > 400
    assert pane.text.textCursor().selectedText() == "distinctive"
    pane.set_text_size(26)
    qtbot.wait(80)
    resized = pane.text.viewport().mapTo(viewport, pane.text.cursorRect(anchor).topLeft()).y()
    assert abs(resized - after) <= 1


def test_clear_cancels_smooth_follow_and_hidden_pronunciation_stays_hidden(qtbot):
    pane = document(qtbot)
    pane.set_pronunciation_visible(False)
    pane.append("\n".join("Many words to read." for _ in range(40)), "a pronunciation", segment_id=1)
    qtbot.wait(35)
    pane.clear()
    qtbot.wait(220)
    assert pane.toPlainText() == ""
    assert pane.scroll.verticalScrollBar().value() == 0
    assert pane.scroll.verticalScrollBar().maximum() == 0
    assert pane.pronunciation.isHidden()
    assert pane.updatesEnabled()


def test_page_up_key_stops_an_active_follow_animation(qtbot):
    pane = document(qtbot)
    pane.append("\n".join(f"Line {i}." for i in range(50)), segment_id=1)
    at_bottom(qtbot, pane)
    pane.append("\n".join("Extra words." for _ in range(10)), segment_id=2)
    qtbot.wait(35)
    qtbot.keyClick(pane.text, Qt.Key.Key_PageUp)
    assert not pane._scrolling.following
    assert pane._scrolling.animation.state() == QAbstractAnimation.State.Stopped


def test_disjoint_corrections_preserve_an_unchanged_interior_selection(qtbot):
    pane = document(qtbot)
    pane.append("old prefix 🙂 SELECT old suffix", segment_id=1)
    cursor = pane.text.textCursor()
    cursor.setPosition(len("old prefix 🙂 ".encode("utf-16-le")) // 2)
    cursor.setPosition(cursor.position() + 6, QTextCursor.MoveMode.KeepAnchor)
    pane.text.setTextCursor(cursor)
    pane.revise(1, "new prefix 🙂 SELECT new suffix")
    assert pane.text.textCursor().selectedText() == "SELECT"


def test_reading_inside_pronunciation_survives_source_and_guide_updates(qtbot):
    pane = document(qtbot)
    pronunciation = "\n".join(f"Reading {i}: pronunciation." for i in range(50))
    pane.append("日本語", pronunciation, segment_id=1)
    at_bottom(qtbot, pane)
    bar = pane.scroll.verticalScrollBar()
    bar.setValue(500)
    viewport, editor = pane.scroll.viewport(), pane.pronunciation.text
    anchor = QTextCursor(editor.cursorForPosition(editor.viewport().mapFrom(viewport, QPoint(5, 2))))
    before = editor.viewport().mapTo(viewport, editor.cursorRect(anchor).topLeft()).y()
    pane.append("追加", "extra reading", segment_id=2)
    qtbot.wait(80)
    after = editor.viewport().mapTo(viewport, editor.cursorRect(anchor).topLeft()).y()
    assert abs(after - before) <= 1
    assert bar.value() == 500


def test_wheel_down_at_bottom_keeps_following_when_scroll_value_does_not_change(qtbot):
    pane = document(qtbot)
    pane.append("\n".join(f"Line {i}: words." for i in range(35)), segment_id=1)
    at_bottom(qtbot, pane)
    viewport = pane.scroll.viewport()
    wheel = QWheelEvent(
        QPointF(20, 20), QPointF(viewport.mapToGlobal(QPoint(20, 20))),
        QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase, False,
    )
    QApplication.sendEvent(viewport, wheel)
    qtbot.wait(10)
    assert pane._scrolling.following
    pane.append("New words that continue below the earlier paragraph.", segment_id=2)
    at_bottom(qtbot, pane)


def test_logical_paragraphs_cross_audio_chunks_while_copy_and_speech_keep_raw_text(qtbot):
    pane = document(qtbot)
    with pane.batch_update():
        pane.append("Today", segment_id=1)
        pane.append("is sunny. Tomorrow", segment_id=2)
        pane.append("it rains.", segment_id=3)
    raw = "Today is sunny. Tomorrow it rains."
    assert pane.toPlainText() == raw
    assert pane.text.toPlainText() == "Today is sunny.\n\nTomorrow it rains."
    pane.copy.click()
    assert QApplication.clipboard().text() == raw
    spoken = QSignalSpy(pane.speech_requested)
    pane.speak.click()
    assert spoken.count() == 1 and spoken.at(0) == [raw]
    pane.revise(2, "is cloudy. Tomorrow")
    assert pane.text.toPlainText() == "Today is cloudy.\n\nTomorrow it rains."


def test_selecting_last_word_suspends_follow_without_expanding_selection_on_append(qtbot):
    pane = document(qtbot)
    pane.append("\n".join(f"Line {i}: text" for i in range(35)), segment_id=1)
    at_bottom(qtbot, pane)
    bar = pane.scroll.verticalScrollBar()
    position = bar.value()
    cursor = pane.text.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    cursor.movePosition(QTextCursor.MoveOperation.PreviousWord, QTextCursor.MoveMode.KeepAnchor)
    pane.text.setTextCursor(cursor)
    selected = cursor.selectedText()
    pane.append("More newly recognized words.", segment_id=2)
    qtbot.wait(220)
    assert bar.value() == position
    assert pane.text.textCursor().selectedText() == selected
    assert not pane._scrolling.following
    cursor = pane.text.textCursor()
    cursor.clearSelection()
    pane.text.setTextCursor(cursor)
    bar.setValue(bar.maximum())
    assert pane._scrolling.following
