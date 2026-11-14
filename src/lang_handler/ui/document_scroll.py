"""Stable reader anchors and a short, interruptible follow animation after layout."""

from contextlib import contextmanager

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QSignalBlocker,
    Qt,
    QTimer,
    QVariantAnimation,
)
from PySide6.QtGui import QTextCursor


class DocumentScroll(QObject):
    def __init__(self, pane):
        super().__init__(pane)
        self.pane = pane
        self.bar = pane.scroll.verticalScrollBar()
        self.following = True
        self._updating = 0
        self._applying = False
        self._settling = False
        self._pending = False
        self._anchor = None
        self._before_value = 0
        self._updates_enabled = True
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._settle)
        self.user_timer = QTimer(self)
        self.user_timer.setSingleShot(True)
        self.user_timer.timeout.connect(self._user_position_settled)
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(150)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.valueChanged.connect(lambda value: self._set_value(round(value)))
        self.bar.rangeChanged.connect(self._range_changed)
        self.bar.valueChanged.connect(self._position_changed)
        self.bar.sliderPressed.connect(self._user_action)
        self.bar.sliderReleased.connect(lambda: self.user_timer.start(0))
        self.bar.actionTriggered.connect(self._scrollbar_action)
        for widget in (pane.scroll.viewport(), pane.text.viewport(), pane.text,
                       pane.pronunciation.text.viewport(), pane.pronunciation.text, self.bar):
            widget.installEventFilter(self)

    def _capture_anchor(self):
        viewport = self.pane.scroll.viewport()
        editor = self.pane.text
        if (self.pane.pronunciation.isVisible()
                and editor.mapTo(viewport, editor.rect().bottomLeft()).y() < 0):
            editor = self.pane.pronunciation.text
        position = editor.viewport().mapFrom(viewport, QPoint())
        cursor = QTextCursor(editor.cursorForPosition(position))
        offset = editor.viewport().mapTo(viewport, editor.cursorRect(cursor).topLeft()).y()
        return editor, cursor, offset

    def _prepare(self):
        self.animation.stop()
        if self._has_selection():
            self.following = False
        if not self._pending:
            self._before_value = self.bar.value()
            self._anchor = None if self.following else self._capture_anchor()
            self._updates_enabled = self.pane.updatesEnabled()
            self.pane.setUpdatesEnabled(False)
            self._pending = True

    @contextmanager
    def update(self):
        self._prepare()
        self._updating += 1
        try:
            yield
        finally:
            self._updating -= 1
            if not self._updating:
                self.timer.start(0)

    def _range_changed(self, *_):
        if not self._updating and not self._settling:
            self._prepare()
            self.timer.start(0)

    def _position_changed(self, value):
        if self._applying or self._updating or self._settling or self._pending:
            return
        self.animation.stop()
        self.following = value >= self.bar.maximum() - 4 and not self._has_selection()

    def _set_value(self, value):
        self._applying = True
        try:
            self.bar.setValue(value)
        finally:
            self._applying = False

    def _settle(self):
        if not self._pending:
            return
        self._settling = True
        try:
            self.pane.layout().activate()
            self.pane.scroll.widget().layout().activate()
            if self.following:
                # Intermediate layout shrinkage must not reset the animation's
                # starting position before the final document height is known.
                self._set_value(min(self._before_value, self.bar.maximum()))
            elif self._anchor is not None:
                editor, cursor, offset = self._anchor
                current = editor.viewport().mapTo(
                    self.pane.scroll.viewport(), editor.cursorRect(cursor).topLeft()
                ).y()
                self._set_value(self.bar.value() + current - offset)
        finally:
            self._settling = False
            self._pending = False
            self._anchor = None
            self.pane.setUpdatesEnabled(self._updates_enabled)
        if self.following and self.bar.value() < self.bar.maximum():
            # A finished QVariantAnimation retains its end time. Updating its
            # endpoints can otherwise emit the new bottom before start() rewinds.
            with QSignalBlocker(self.animation):
                self.animation.setStartValue(self.bar.value())
                self.animation.setEndValue(self.bar.maximum())
                self.animation.setCurrentTime(0)
            self.animation.start()

    def _user_action(self, *_):
        self.animation.stop()
        self.timer.stop()
        self.user_timer.stop()
        if self._pending:
            self._pending = False
            self._anchor = None
            self.pane.setUpdatesEnabled(self._updates_enabled)
        self.following = self.bar.maximum() == 0

    def _user_position_settled(self):
        self.following = self.bar.value() >= self.bar.maximum() - 4 and not self._has_selection()

    def _has_selection(self):
        return (self.pane.text.textCursor().hasSelection()
                or self.pane.pronunciation.isVisible()
                and self.pane.pronunciation.text.textCursor().hasSelection())

    def _scrollbar_action(self, *_):
        self._user_action()
        self.user_timer.start(0)

    def eventFilter(self, watched, event):
        if (event.type() == QEvent.Type.Wheel
                or event.type() == QEvent.Type.MouseButtonPress and watched is self.bar
                or event.type() == QEvent.Type.KeyPress and event.key() in (
                    Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown,
                    Qt.Key.Key_Home, Qt.Key.Key_End,
                )):
            self._user_action()
            if event.type() == QEvent.Type.Wheel:
                # A downward gesture at the existing bottom may not change value.
                self.user_timer.start(0)
        return super().eventFilter(watched, event)

    def reset(self):
        self._user_action()
        self.following = True
        self._set_value(0)
