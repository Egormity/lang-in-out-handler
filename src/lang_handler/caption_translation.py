"""Bounded, recoverable caption translation independent of audio recognition."""

from collections import deque
from copy import deepcopy
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

from .errors import RetryableServiceError, ServiceError
from .translation_context import next_context, translation_configuration

MAX_PENDING_SEGMENTS = 24
MAX_PENDING_CHARS = 24_000
RETRY_DELAYS_MS = (1000, 2000, 4000)
RECOVERY_DELAY_MS = 30_000


@dataclass(frozen=True)
class TranslationSnapshot:
    segments: tuple
    settings: object
    key: str


@dataclass(frozen=True)
class TranslationFailure:
    message: str
    retryable: bool


class CaptionTranslations(QObject):
    revisions = Signal(object)
    status = Signal(str)
    changed = Signal()

    def __init__(self, jobs, service_factory, parent=None):
        super().__init__(parent)
        self.jobs, self.service_factory = jobs, service_factory
        self.queue = deque()
        self.context = []
        self.sources = {}
        self.untranslated = set()
        self.signature = None
        self.generation = 0
        self.job = None
        self.active = None
        self.active_generation = -1
        self.capture_running = True
        self.degraded = False
        self.blocked = False
        self.missed = False
        self.failures = 0
        self._last_status = ""
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._retry)

    @property
    def busy(self):
        return self.job is not None

    def _status(self, message):
        if message != self._last_status:
            self._last_status = message
            self.status.emit(message)

    def reset(self, signature=None):
        self.generation += 1
        self.timer.stop()
        if self.job is not None:
            self.job.cancelled.set()
        self.queue.clear()
        self.context.clear()
        self.sources.clear()
        self.untranslated.clear()
        self.signature = signature
        self.degraded = self.blocked = self.missed = False
        self.failures = 0
        self._status("")
        self.changed.emit()

    def capture_started(self):
        self.capture_running = True

    def capture_stopped(self):
        self.capture_running = False
        if self.degraded:
            self.timer.stop()
            self.queue.clear()
            self._account_lost()
            self._prune()
            self._status("Translation paused. Some captions may be untranslated; source text is in History.")
            self.changed.emit()

    def _valid(self, snapshot):
        return all(self.sources.get(identifier) == text for identifier, text in snapshot.segments)

    def _coverage(self, snapshots=()):
        covered = {identifier for snapshot in snapshots for identifier, _ in snapshot.segments}
        if (self.active is not None and self.active_generation == self.generation
                and self._valid(self.active)):
            covered.update(identifier for identifier, _ in self.active.segments)
        return covered

    def _account_lost(self):
        lost = self.untranslated - self._coverage(self.queue)
        if lost:
            self.missed = True
            self.untranslated.difference_update(lost)

    def _prune(self):
        keep = {identifier for identifier, _ in self.context} | self._coverage(self.queue)
        self.sources = {identifier: text for identifier, text in self.sources.items()
                        if identifier in keep}

    def _bound_queue(self):
        while self.queue:
            pending = {identifier: text for snapshot in self.queue
                       for identifier, text in snapshot.segments}
            if len(pending) <= MAX_PENDING_SEGMENTS and sum(map(len, pending.values())) <= MAX_PENDING_CHARS:
                break
            discarded = self.queue.popleft()
            # Discard whole snapshots. Splitting a Google aggregate's anchor
            # would duplicate words already displayed under another source ID.
            if not self.queue and list(discarded.segments) == self.context:
                self.context = []
            self._account_lost()
            self._status("Translation backlog is full. Some captions were skipped; source text is in History.")
        self._prune()

    def schedule(self, segment_id, text, settings, key):
        signature = (*translation_configuration(settings),
                     key if settings.translation_provider == "openai" else "")
        if signature != self.signature:
            self.reset(signature)
        if not settings.translation_enabled:
            return
        recent = next_context(self.context, (segment_id, text), settings.translation_provider)
        if recent == self.context:
            return
        self.context = recent
        self.sources.update(recent)
        if self.blocked or (self.degraded and not self.capture_running):
            self.missed = True
            self._prune()
            return
        self.untranslated.add(segment_id)
        snapshot = TranslationSnapshot(tuple(recent), deepcopy(settings), key)
        if self.queue:
            # Replace the newest pending snapshot only if earlier pending work
            # (or a valid active request) still covers every dropped dirty ID.
            older_coverage = self._coverage(tuple(self.queue)[:-1])
            needed = ({identifier for identifier, _ in self.queue[-1].segments}
                      & self.untranslated) - older_coverage
            if needed <= {identifier for identifier, _ in recent}:
                self.queue.pop()
        self.queue.append(snapshot)
        self._bound_queue()
        self._start()
        self.changed.emit()

    def _retry(self):
        if self.failures > len(RETRY_DELAYS_MS):
            self.failures = 0
        self._start()

    def _retain_failed(self, snapshot):
        covered = {identifier for pending in self.queue for identifier, _ in pending.segments}
        needed = {identifier for identifier, _ in snapshot.segments} & self.untranslated
        if needed - covered:
            self.queue.appendleft(snapshot)
        self._bound_queue()

    def _failed(self, snapshot, outcome):
        self.degraded = True
        # A failed request must not count as coverage when bounding its retry.
        self.active = None
        if not outcome.retryable:
            self.blocked = True
        if self.blocked or not self.capture_running:
            self.queue.clear()
            self._account_lost()
            self._status("Translation unavailable: " + outcome.message
                         + " Captions continue; untranslated source text is in History.")
        else:
            self._retain_failed(snapshot)
            self.failures += 1
            delay = (RETRY_DELAYS_MS[self.failures - 1]
                     if self.failures <= len(RETRY_DELAYS_MS) else RECOVERY_DELAY_MS)
            self.timer.start(delay)
            self._status(f"Translation temporarily unavailable; retrying in {delay / 1000:g}s. "
                         "Captions continue." + (" Some earlier captions remain untranslated." if self.missed else ""))
        self._prune()

    def _start(self):
        if self.job is not None or self.timer.isActive() or self.blocked or not self.queue:
            return
        snapshot = self.queue.popleft()
        generation = self.generation
        self.active, self.active_generation = snapshot, generation

        def work(cancel, progress):
            service = None
            try:
                service = self.service_factory(snapshot.settings, snapshot.key)
                if snapshot.settings.translation_provider == "google":
                    return service.revise_translation(list(snapshot.segments), snapshot.settings.target_language)
                return service.revise_captions(
                    list(snapshot.segments), snapshot.settings.translation_model,
                    snapshot.settings.target_language, snapshot.settings.translation_instructions,
                    snapshot.settings.translation_reasoning,
                )
            except ServiceError as error:
                return TranslationFailure(str(error), isinstance(error, RetryableServiceError))
            finally:
                if service is not None:
                    service.close()

        def success(outcome):
            if generation != self.generation:
                return
            if isinstance(outcome, TranslationFailure):
                # A connection outage still needs backoff when ASR revised the
                # source while that request was in flight. Retry the queued
                # latest snapshot, never hammer the endpoint with each revision.
                if outcome.retryable or self._valid(snapshot):
                    self._failed(snapshot, outcome)
                return
            if not self._valid(snapshot):
                return
            self.untranslated.difference_update(item.segment_id for item in outcome)
            self.revisions.emit(outcome)
            self.failures = 0
            self.degraded = False
            self._status("Translation resumed. Some earlier captions remain untranslated in History."
                         if self.missed else "")

        def failed(message):
            if generation == self.generation and self._valid(snapshot):
                self._failed(snapshot, TranslationFailure(message, False))

        def done():
            self.job = None
            self.active = None
            # Completed overlap is context only, not a reason for another call.
            pending = [item for item in self.queue
                       if any(identifier in self.untranslated for identifier, _ in item.segments)]
            self.queue.clear()
            self.queue.extend(pending)
            self._account_lost()
            self._prune()
            self._start()
            self.changed.emit()

        self.job = self.jobs.submit(work, success, failed, finished=done)
        self.changed.emit()
