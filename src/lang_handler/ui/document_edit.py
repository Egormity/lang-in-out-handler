"""Replace only changed characters while Qt keeps live cursor anchors attached."""

from difflib import SequenceMatcher

from PySide6.QtGui import QTextCursor


def _utf16_length(text):
    # QTextCursor uses UTF-16 offsets, unlike Python's Unicode string indices.
    return len(text.encode("utf-16-le")) // 2


def _mapped_position(position, edits, *, stick_right):
    delta = 0
    for start, end, inserted in edits:
        if position < start or position == start == end and not stick_right:
            break
        if position >= end:
            delta += inserted - (end - start)
        else:
            return start + delta + min(position - start, inserted)
    return position + delta


def replace_changed_text(editor, value):
    previous = editor.toPlainText()
    if previous == value:
        return False
    prefix = 0
    while prefix < min(len(previous), len(value)) and previous[prefix] == value[prefix]:
        prefix += 1
    suffix = 0
    while (suffix < min(len(previous), len(value)) - prefix
           and previous[len(previous) - suffix - 1] == value[len(value) - suffix - 1]):
        suffix += 1
    old_end, new_end = len(previous) - suffix, len(value) - suffix
    selection = editor.textCursor()
    anchor, position = selection.anchor(), selection.position()
    edit = QTextCursor(editor.document())
    edit.beginEditBlock()
    before, after = previous[prefix:old_end], value[prefix:new_end]
    offset = _utf16_length(previous[:prefix])
    # Match only the changing middle, not the potentially long caption history.
    # Separate edits preserve live selections/reader anchors in unchanged spans.
    changes = SequenceMatcher(
        None, before, after, autojunk=max(len(before), len(after)) > 4096
    ).get_opcodes()
    edits = [
        (offset + _utf16_length(before[:start]), offset + _utf16_length(before[:end]),
         _utf16_length(after[new_start:new_end]))
        for kind, start, end, new_start, new_end in changes if kind != "equal"
    ]
    for kind, start, end, new_start, new_end in reversed(changes):
        if kind == "equal":
            continue
        edit.setPosition(offset + _utf16_length(before[:start]))
        edit.setPosition(offset + _utf16_length(before[:end]), QTextCursor.MoveMode.KeepAnchor)
        edit.insertText(after[new_start:new_end])
    edit.endEditBlock()
    # Keep insertions just outside a selection outside it, including appending
    # new captions immediately after a selected final word.
    selection.setPosition(_mapped_position(anchor, edits, stick_right=anchor < position))
    selection.setPosition(_mapped_position(position, edits, stick_right=position < anchor),
                          QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(selection)
    return True
