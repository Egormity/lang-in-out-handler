"""Translation outages cannot terminate ASR or grow an unlimited retry backlog."""

import threading
from dataclasses import replace

import pytest

from lang_handler.errors import RetryableServiceError, ServiceError
from lang_handler.results import CaptionRevision, TranslationResult
from lang_handler.settings import Settings
from lang_handler.text_utils import flowing_text

pytest_plugins = ("test_pipeline", "test_controller")


class Google:
    def __init__(self, **kwargs):
        pass

    def revise_translation(self, segments, target):
        text = flowing_text(value for _, value in segments)
        return [CaptionRevision(identifier, source, TranslationResult(text if index == 0 else ""))
                for index, (identifier, source) in enumerate(segments)]

    def close(self):
        pass


def settings():
    return Settings(translation_provider="google", output_context_seconds=0)


def finished(pipeline):
    return not pipeline.translations.busy and not pipeline.translations.queue


def test_transient_error_retries_newest_snapshot_and_clears_warning(pipeline, qtbot, monkeypatch):
    calls, revisions, statuses, errors = [], [], [], []

    class Flaky(Google):
        def revise_translation(self, segments, target):
            calls.append(list(segments))
            if len(calls) == 1:
                raise RetryableServiceError("Cannot connect to Google.")
            return super().revise_translation(segments, target)

    monkeypatch.setattr("lang_handler.pipeline.GoogleService", Flaky)
    monkeypatch.setattr("lang_handler.caption_translation.RETRY_DELAYS_MS", (80, 100, 150))
    pipeline.revisions.connect(revisions.append)
    pipeline.translation_status.connect(statuses.append)
    pipeline.error.connect(lambda *args: errors.append(args))
    queue = pipeline.translations
    queue.schedule(1, "earlier", settings(), "")
    qtbot.waitUntil(queue.timer.isActive)
    queue.schedule(1, "corrected", settings(), "")
    queue.schedule(2, "latest", settings(), "")
    assert len(queue.queue) == 1
    qtbot.waitUntil(lambda: finished(pipeline))
    assert calls == [[(1, "earlier")], [(1, "corrected"), (2, "latest")]]
    assert revisions[-1][0].result.translation == "corrected latest"
    assert any("retrying" in message for message in statuses) and statuses[-1] == ""
    assert not errors and not queue.untranslated


def test_stale_transient_failure_still_backs_off_before_retrying_latest_source(
    pipeline, qtbot, monkeypatch,
):
    started, release = threading.Event(), threading.Event()
    calls = []

    class Flaky(Google):
        def revise_translation(self, segments, target):
            calls.append(list(segments))
            if len(calls) == 1:
                started.set()
                assert release.wait(4)
                raise RetryableServiceError("Cannot connect.")
            return super().revise_translation(segments, target)

    monkeypatch.setattr("lang_handler.pipeline.GoogleService", Flaky)
    monkeypatch.setattr("lang_handler.caption_translation.RETRY_DELAYS_MS", (150,))
    queue = pipeline.translations
    queue.schedule(1, "old", settings(), "")
    try:
        qtbot.waitUntil(started.is_set)
        queue.schedule(1, "new", settings(), "")
        release.set()
        qtbot.waitUntil(queue.timer.isActive)
        assert len(calls) == 1
        qtbot.waitUntil(lambda: finished(pipeline))
        assert calls == [[(1, "old")], [(1, "new")]]
    finally:
        release.set()


def test_pending_google_batches_preserve_all_words_without_duplicate_anchors(
    pipeline, qtbot, monkeypatch,
):
    started, release = threading.Event(), threading.Event()
    calls, displayed = [], {}

    class Slow(Google):
        def revise_translation(self, segments, target):
            calls.append(list(segments))
            if len(calls) == 1:
                started.set()
                assert release.wait(4)
            return super().revise_translation(segments, target)

    monkeypatch.setattr("lang_handler.pipeline.GoogleService", Slow)
    pipeline.revisions.connect(lambda revisions: displayed.update(
        (item.segment_id, item.result.translation) for item in revisions
    ))
    queue = pipeline.translations
    queue.schedule(1, "1", settings(), "")
    try:
        qtbot.waitUntil(started.is_set)
        for number in range(2, 14):
            queue.schedule(number, str(number), settings(), "")
        assert len(queue.queue) == 3
        release.set()
        qtbot.waitUntil(lambda: finished(pipeline))
        assert [len(batch) for batch in calls] == [1, 6, 6, 1]
        assert flowing_text(displayed[key] for key in sorted(displayed)) == " ".join(map(str, range(1, 14)))
        assert not queue.untranslated and not queue.missed
    finally:
        release.set()


@pytest.mark.parametrize("text_size,count", [(1, 40), (4000, 12)])
def test_backlog_caps_whole_batches_and_reports_skipped_translations(
    pipeline, qtbot, monkeypatch, text_size, count,
):
    started, release = threading.Event(), threading.Event()
    statuses, errors = [], []

    class Slow(Google):
        def revise_translation(self, segments, target):
            if not started.is_set():
                started.set()
                assert release.wait(4)
            return super().revise_translation(segments, target)

    monkeypatch.setattr("lang_handler.pipeline.GoogleService", Slow)
    pipeline.translation_status.connect(statuses.append)
    pipeline.error.connect(lambda *args: errors.append(args))
    queue = pipeline.translations
    queue.schedule(1, "a" * text_size, settings(), "")
    try:
        qtbot.waitUntil(started.is_set)
        for number in range(2, count + 1):
            queue.schedule(number, str(number) * text_size, settings(), "")
            pending = {identifier: text for snapshot in queue.queue
                       for identifier, text in snapshot.segments}
            assert len(pending) <= 24 and sum(map(len, pending.values())) <= 24_000
        assert queue.missed and any("skipped" in message for message in statuses)
        release.set()
        qtbot.waitUntil(lambda: finished(pipeline))
        assert "earlier captions remain untranslated" in statuses[-1]
        assert not errors and not queue.untranslated
    finally:
        release.set()


def test_retry_budget_enters_cooldown_and_stop_cancels_without_pending_forever(
    pipeline, qtbot, monkeypatch,
):
    calls = []

    class Offline(Google):
        def revise_translation(self, segments, target):
            calls.append(list(segments))
            raise RetryableServiceError("offline")

    monkeypatch.setattr("lang_handler.pipeline.GoogleService", Offline)
    monkeypatch.setattr("lang_handler.caption_translation.RETRY_DELAYS_MS", (5, 10, 15))
    monkeypatch.setattr("lang_handler.caption_translation.RECOVERY_DELAY_MS", 10_000)
    queue = pipeline.translations
    queue.schedule(1, "source", settings(), "")
    qtbot.waitUntil(lambda: len(calls) == 4 and queue.timer.isActive() and not queue.busy)
    assert queue.timer.interval() == 10_000
    pipeline.capture_stopped()
    assert not queue.timer.isActive()
    assert finished(pipeline) and pipeline.pending_count("output") == 0
    queue.schedule(2, "final ASR words", settings(), "")
    assert finished(pipeline) and pipeline.pending_count("output") == 0
    qtbot.wait(30)
    assert len(calls) == 4


def test_cooldown_automatically_recovers_when_capture_remains_active(pipeline, qtbot, monkeypatch):
    calls, statuses = [], []

    class Recovering(Google):
        def revise_translation(self, segments, target):
            calls.append(list(segments))
            if len(calls) <= 4:
                raise RetryableServiceError("temporary outage")
            return super().revise_translation(segments, target)

    monkeypatch.setattr("lang_handler.pipeline.GoogleService", Recovering)
    monkeypatch.setattr("lang_handler.caption_translation.RETRY_DELAYS_MS", (5, 10, 15))
    monkeypatch.setattr("lang_handler.caption_translation.RECOVERY_DELAY_MS", 30)
    pipeline.translation_status.connect(statuses.append)
    queue = pipeline.translations
    queue.schedule(1, "recover me", settings(), "")
    qtbot.waitUntil(lambda: len(calls) == 5 and finished(pipeline))
    assert not queue.timer.isActive() and not queue.untranslated
    assert not queue.degraded and statuses[-1] == ""


@pytest.mark.parametrize("operation", ["clear_translation_context", "shutdown"])
def test_reset_cancels_backoff_without_later_network_request(pipeline, qtbot, monkeypatch, operation):
    calls = []

    class Offline(Google):
        def revise_translation(self, segments, target):
            calls.append(list(segments))
            raise RetryableServiceError("offline")

    monkeypatch.setattr("lang_handler.pipeline.GoogleService", Offline)
    monkeypatch.setattr("lang_handler.caption_translation.RETRY_DELAYS_MS", (60,))
    queue = pipeline.translations
    queue.schedule(1, "source", settings(), "")
    qtbot.waitUntil(lambda: queue.timer.isActive() and not queue.busy)
    getattr(pipeline, operation)()
    assert not queue.timer.isActive()
    qtbot.wait(80)
    assert len(calls) == 1 and finished(pipeline)


def test_stop_during_failed_request_skips_retry_and_healthy_stop_can_finish_once(
    pipeline, qtbot, monkeypatch,
):
    started, release = threading.Event(), threading.Event()
    calls = []

    class Offline(Google):
        def revise_translation(self, segments, target):
            calls.append(list(segments))
            started.set()
            assert release.wait(4)
            raise RetryableServiceError("offline")

    monkeypatch.setattr("lang_handler.pipeline.GoogleService", Offline)
    queue = pipeline.translations
    queue.schedule(1, "source", settings(), "")
    try:
        qtbot.waitUntil(started.is_set)
        pipeline.capture_stopped()
        release.set()
        qtbot.waitUntil(lambda: finished(pipeline))
        assert len(calls) == 1 and not queue.timer.isActive()
        assert pipeline.pending_count("output") == 0
        queue.reset()
        monkeypatch.setattr("lang_handler.pipeline.GoogleService", Google)
        queue.schedule(2, "healthy final", settings(), "")
        qtbot.waitUntil(lambda: finished(pipeline))
        assert not queue.untranslated
    finally:
        release.set()


def test_permanent_error_is_nonfatal_but_not_retried_until_configuration_changes(
    pipeline, qtbot, monkeypatch,
):
    calls, statuses, errors = [], [], []

    class Denied(Google):
        def revise_translation(self, segments, target):
            calls.append(target)
            if target == "English":
                raise ServiceError("Google denied this request.")
            return super().revise_translation(segments, target)

    monkeypatch.setattr("lang_handler.pipeline.GoogleService", Denied)
    pipeline.translation_status.connect(statuses.append)
    pipeline.error.connect(lambda *args: errors.append(args))
    queue = pipeline.translations
    queue.schedule(1, "source", settings(), "")
    qtbot.waitUntil(lambda: finished(pipeline))
    queue.schedule(2, "more source", settings(), "")
    assert calls == ["English"] and not queue.timer.isActive()
    assert any("denied" in message for message in statuses) and not errors
    queue.schedule(3, "new configuration", replace(settings(), target_language="Japanese"), "")
    qtbot.waitUntil(lambda: finished(pipeline))
    assert calls == ["English", "Japanese"] and statuses[-1] == ""


def test_real_controller_keeps_capture_running_and_preserves_target_during_outage(
    controller, qtbot, monkeypatch,
):
    c = controller
    c.save_settings(replace(c.settings, translation_provider="google", output_context_seconds=0))
    calls = []

    class Flaky(Google):
        def revise_translation(self, segments, target):
            calls.append(list(segments))
            if len(calls) == 2:
                raise RetryableServiceError("Cannot connect to Google.")
            return super().revise_translation(segments, target)

    monkeypatch.setattr("lang_handler.pipeline.GoogleService", Flaky)
    monkeypatch.setattr("lang_handler.caption_translation.RETRY_DELAYS_MS", (150,))
    c.start("output", True)
    c.captures["output"].chunk.emit(b"first")
    qtbot.waitUntil(lambda: not c.pipeline_busy("output"))
    c.captures["output"].chunk.emit(b"second")
    qtbot.waitUntil(c.pipeline.translations.timer.isActive)
    assert c.captures["output"].is_running and c.capture_phases["output"] == "recording"
    assert c.window.pages["output"].translations.toPlainText() == "first"
    assert len(c.store.list_history_segments()) == 2
    assert not c.capture_errors["output"]
    c.captures["output"].chunk.emit(b"third")
    qtbot.waitUntil(lambda: not c.pipeline_busy("output"))
    assert c.window.pages["output"].translations.toPlainText() == "first second third"
    assert c.store.list_history()[0]["source_text"] == "first second third"
    assert c.captures["output"].is_running and not c.capture_errors["output"]
    c.stop("output")
