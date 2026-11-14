"""Readable caption paragraphs derived from complete text, never audio boundaries."""

import re
from bisect import bisect_right

_ENDS = frozenset("。！？.!?")
_CLOSERS = frozenset("\"'”’」』】〕〉》)]}")
_CLAUSES = frozenset(",;:、，；：—")
_ABBREVIATIONS = frozenset({
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc",
    "e.g", "i.e", "a.m", "p.m", "no", "fig", "inc", "ltd", "co", "approx",
})


def _sentence_dot(text, index):
    before = text[index - 1] if index else ""
    after = text[index + 1] if index + 1 < len(text) else ""
    if before == "." or after == ".":
        return False  # Ellipses are pauses, not three sentence boundaries.
    if before.isalnum() and after.isalnum():
        return False  # Decimal numbers, versions, domains and email addresses.
    start = index
    while start and text[start - 1].isascii() and (
        text[start - 1].isalpha() or text[start - 1] == "."
    ):
        start -= 1
    value = text[start:index]
    if value:
        if value.casefold() in _ABBREVIATIONS:
            return False
        if len(value) == 1 and value.isupper():
            return False  # A person's initial, e.g. J. Smith.
        if re.fullmatch(r"(?:[A-Za-z]\.){2,}", value + "."):
            return False  # Initialisms such as U.S. and U.K.
    return True


def _sentences(text):
    start = index = 0
    while index < len(text):
        character = text[index]
        if character not in _ENDS or character == "." and not _sentence_dot(text, index):
            index += 1
            continue
        end = index + 1
        while end < len(text) and text[end] in _ENDS:
            end += 1
        punctuation_end = end
        while end < len(text) and text[end] in _CLOSERS:
            end += 1
        if end > punctuation_end:
            following = text[end:].lstrip()
            # Keep short reporting clauses with their quotation rather than
            # displaying an isolated "she said" or Japanese quotation particle.
            if (following.startswith(("と", "って"))
                    or following and following[0].isascii() and following[0].islower()):
                index = end
                continue
        yield text[start:end]
        start = index = end
    if start < len(text):
        yield text[start:]  # An unfinished thought is still displayed immediately.


def _clause_boundary(text, index):
    if text[index] not in _CLAUSES:
        return False
    # Do not split numeric groups such as 1,000 or 12:30.
    return not (0 < index < len(text) - 1
                and text[index - 1].isdigit() and text[index + 1].isdigit())


def _short_thoughts(text, max_length):
    text = text.strip()
    if len(text) <= max_length:
        if text:
            yield text
        return
    spaces = [index for index, char in enumerate(text) if char.isspace() and index]
    clauses = [index + 1 for index in range(len(text)) if _clause_boundary(text, index)]
    boundaries = sorted(set(spaces + clauses))
    start = 0
    while len(text) - start > max_length:
        limit = start + max_length
        clause = bisect_right(clauses, limit) - 1
        before = bisect_right(boundaries, limit) - 1
        after = before + 1
        if clause >= 0 and clauses[clause] > start + max_length // 2:
            end = clauses[clause]
        elif before >= 0 and boundaries[before] > start:
            end = boundaries[before]
        elif after < len(boundaries):
            end = boundaries[after]
        else:
            break  # A long word or unpunctuated CJK run has no safe break point.
        yield text[start:end].strip()
        start = end
        while start < len(text) and text[start].isspace():
            start += 1
    if start < len(text):
        yield text[start:]


def format_caption_paragraphs(text: str, *, max_length: int = 160) -> str:
    """Format sentence/short-thought paragraphs without rewriting their contents.

    ``max_length`` is a soft character target: long passages break at clauses or
    whitespace, never inside a word or an unpunctuated CJK run. Only whitespace
    at paragraph boundaries changes. Callers retain raw text for copy/TTS/history.
    """
    if max_length < 1:
        raise ValueError("Caption paragraph length must be positive")
    paragraphs = (
        part
        for existing in re.split(r"\n\s*\n", text)
        for sentence in _sentences(existing)
        for part in _short_thoughts(sentence, max_length)
        if part
    )
    return "\n\n".join(paragraphs)
