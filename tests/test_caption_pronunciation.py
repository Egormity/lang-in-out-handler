"""Caption readings can stay hidden without discarding live pronunciation data."""

from dataclasses import replace

from PySide6.QtTest import QSignalSpy

from lang_handler.settings import Settings
from lang_handler.storage import Store
from lang_handler.ui.capture_page import CapturePage
from lang_handler.ui.history import HistoryPage
from lang_handler.ui.pronunciation import PronunciationGuide
from lang_handler.ui.text_pages import TranslatePage
from lang_handler.ui.tool_settings import ToolSettings


def test_caption_pronunciation_defaults_hidden_and_choice_survives_restart(tmp_path):
    assert Settings().caption_pronunciation_visible is False
    assert Settings.from_dict({"font_size": 28}).caption_pronunciation_visible is False
    for visible in (True, False):
        store = Store(tmp_path)
        store.save_settings(Settings(caption_pronunciation_visible=visible))
        store.close()
        reopened = Store(tmp_path)
        assert reopened.load_settings().caption_pronunciation_visible is visible
        reopened.close()


def test_caption_setting_is_scoped_and_reset_is_a_discardable_draft(qtbot):
    settings = Settings(caption_pronunciation_visible=True)
    panel = ToolSettings("output", settings)
    qtbot.addWidget(panel)
    saved = QSignalSpy(panel.saved)
    assert panel.caption_pronunciation_visible.isChecked()
    panel.reset_buttons["caption_pronunciation_visible"].click()
    assert panel.collect()["caption_pronunciation_visible"] is False
    assert settings.caption_pronunciation_visible is True
    assert saved.count() == 0
    panel.discard_changes()
    assert panel.caption_pronunciation_visible.isChecked()
    panel.caption_pronunciation_visible.setChecked(False)
    panel.save_button.click()
    assert saved.at(0)[0]["caption_pronunciation_visible"] is False
    for mode in ("input", "translate", "drawing"):
        other = ToolSettings(mode, settings)
        qtbot.addWidget(other)
        assert "caption_pronunciation_visible" not in other.collect()


def test_hidden_caption_guides_keep_latest_chunks_and_reappear_on_enable(qtbot):
    settings = Settings()
    page = CapturePage("output", settings)
    qtbot.addWidget(page)
    for pane in (page.results, page.translations):
        pane.append("日本語", "nihongo", segment_id=1)
        assert pane.pronunciation.isHidden()
        assert pane.pronunciation.text.toPlainText() == "nihongo"
    page.apply_settings(replace(settings, caption_pronunciation_visible=True))
    for pane in (page.results, page.translations):
        assert not pane.pronunciation.isHidden()
        assert pane.pronunciation.text.toPlainText() == "nihongo"
    page.apply_settings(settings)
    for pane in (page.results, page.translations):
        pane.append("です", "desu", segment_id=2)
        pane.set_pronunciation_for(1, "Nihongo")
        assert pane.pronunciation.isHidden()
        assert pane.pronunciation.text.toPlainText() == "Nihongo desu"
    page.apply_settings(replace(settings, caption_pronunciation_visible=True))
    for pane in (page.results, page.translations):
        assert not pane.pronunciation.isHidden()
        assert pane.pronunciation.text.toPlainText() == "Nihongo desu"
    page.apply_settings(settings)
    page.clear()
    page.results.append("新しい", "atarashii", segment_id=3)
    assert page.results.pronunciation.isHidden()
    page.apply_settings(replace(settings, caption_pronunciation_visible=True))
    assert not page.results.pronunciation.isHidden()
    assert page.results.pronunciation.text.toPlainText() == "atarashii"
    assert page.translations.pronunciation.isHidden()  # Empty guides never reserve a row.


def test_pronunciation_policy_defaults_visible_but_does_not_show_blank_text(qtbot):
    guide = PronunciationGuide()
    qtbot.addWidget(guide)
    guide.set_text("reading")
    assert not guide.isHidden()
    guide.set_display_visible(False)
    guide.set_text("revised reading")
    assert guide.isHidden()
    assert guide.text.toPlainText() == "revised reading"
    guide.set_text("  ")
    guide.set_display_visible(True)
    assert guide.isHidden()


def test_caption_option_does_not_hide_dictation_translation_or_history_guides(qtbot):
    settings = Settings(caption_pronunciation_visible=False)
    dictate = CapturePage("input", settings)
    translate = TranslatePage(settings)
    history = HistoryPage()
    for page in (dictate, translate, history):
        qtbot.addWidget(page)
    dictate.results.append("日本語", "nihongo")
    assert not dictate.results.entries[0].pronunciation.isHidden()
    for pane in (translate.source, translate.result, history.detail, history.translation):
        pane.set_pronunciation("nihongo")
        assert not pane.pronunciation.isHidden()
