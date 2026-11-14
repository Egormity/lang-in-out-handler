"""Caption updates keep readable translations and one stable content viewport."""

from PySide6.QtTest import QSignalSpy

from lang_handler.results import CaptionRevision, TranslationResult

pytest_plugins = ("test_controller",)


def seed(c, identifier, source, translation):
    c.remember_segment("output", identifier, source, "test", session_id="same-session")
    c._transcript("output", source, identifier)
    c._revisions([CaptionRevision(identifier, source, TranslationResult(translation, "source", "target"))])


def test_source_updates_and_translation_outage_keep_last_readable_result(controller):
    c = controller
    c.start("output", True)
    seed(c, 1, "はし", "chopsticks")
    c.revise_caption_source(1, "はしを渡る")
    c.pipeline.translation_status.emit("Translation temporarily unavailable; retrying.")
    for pane in (c.window.pages["output"].translations, c.overlay.translation):
        assert pane.toPlainText() == "chopsticks"
    saved = c.store.list_history_segments()[0]
    assert saved["source_text"] == "はしを渡る"
    assert saved["translated_text"] == "chopsticks"
    assert saved["translation_pronunciation"] == "target"
    assert saved["source_pronunciation"] == ""
    assert c.captures["output"].is_running
    assert c.accept_audio["output"]
    assert not c.capture_errors["output"]
    c._revisions([CaptionRevision(1, "はしを渡る", TranslationResult("cross the bridge"))])
    c.pipeline.translation_status.emit("")
    for pane in (c.window.pages["output"].translations, c.overlay.translation):
        assert pane.toPlainText() == "cross the bridge"
    assert c.store.list_history_segments()[0]["translated_text"] == "cross the bridge"
    assert not c.translation_status_message
    c.stop("output")


def test_words_moved_between_fragments_never_render_an_empty_intermediate_document(controller):
    c = controller
    seed(c, 1, "はしを", "cross the bridge")
    seed(c, 2, "渡る", "")
    panes = (c.window.pages["output"].translations, c.overlay.translation)
    displays = [[], []]
    for pane, recorded in zip(panes, displays, strict=True):
        pane.text.textChanged.connect(lambda p=pane, values=recorded: values.append(p.toPlainText()))
    c._revisions([
        CaptionRevision(1, "はしを", TranslationResult("")),
        CaptionRevision(2, "渡る", TranslationResult("I crossed the bridge.")),
    ])
    assert displays == [["I crossed the bridge."], ["I crossed the bridge."]]
    assert c.store.list_history()[0]["translated_text"] == "I crossed the bridge."


def test_processing_and_retry_status_do_not_resize_caption_viewports(controller, qtbot):
    overlay = controller.overlay
    overlay.resize(460, 170)
    overlay.show()
    overlay.append_caption("字幕", "Captions")
    qtbot.wait(30)
    geometry = overlay.splitter.geometry()
    sizes = [pane.scroll.viewport().size() for pane in (overlay.transcript, overlay.translation)]
    changed = QSignalSpy(overlay.start_requested)
    for text, warning in (("Processing 1 audio segment(s)…", False), ("", False),
                          ("Translation temporarily unavailable; retrying.", True), ("", False)):
        overlay.set_status(text, warning=warning)
        qtbot.wait(5)
        assert overlay.splitter.geometry() == geometry
        assert [pane.scroll.viewport().size() for pane in (overlay.transcript, overlay.translation)] == sizes
        assert overlay.status.isHidden()
        assert overlay.status_indicator.toolTip() == text
    overlay.start_button.click()
    assert changed.count() == 1
