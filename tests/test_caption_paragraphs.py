"""Display-only segmentation preserves speech while making logical pieces readable."""

import re

import pytest

from lang_handler.caption_paragraphs import format_caption_paragraphs


@pytest.mark.parametrize("text,expected", [
    ("こんにちは。元気ですか？はい！まだ途中の話", "こんにちは。\n\n元気ですか？\n\nはい！\n\nまだ途中の話"),
    ("Hello. Are you ready?! Yes! Unfinished thought", "Hello.\n\nAre you ready?!\n\nYes!\n\nUnfinished thought"),
    ("「こんにちは。」次の話です。", "「こんにちは。」\n\n次の話です。"),
    ('She said, “Hello!” Then left.', 'She said, “Hello!”\n\nThen left.'),
    ('“Hello!” she said. 次に進む。', '“Hello!” she said.\n\n次に進む。'),
    ("彼は「行こう！」と言った。続きです。", "彼は「行こう！」と言った。\n\n続きです。"),
    ("🙂 Done. 日本語も大丈夫。", "🙂 Done.\n\n日本語も大丈夫。"),
    ("Already a paragraph\n\nThen another", "Already a paragraph\n\nThen another"),
    ("  \n ", ""),
])
def test_sentence_boundaries_keep_quotes_punctuation_and_unfinished_tail(text, expected):
    assert format_caption_paragraphs(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("Dr. Smith paid 3.14 dollars. Next item", "Dr. Smith paid 3.14 dollars.\n\nNext item"),
    ("J. R. Smith lives in the U.S. today. Really?", "J. R. Smith lives in the U.S. today.\n\nReally?"),
    ("Use e.g. this example. Then wait... maybe later?", "Use e.g. this example.\n\nThen wait... maybe later?"),
    ("Version 2.0.1 is at example.com. Email a.b@example.com.",
     "Version 2.0.1 is at example.com.\n\nEmail a.b@example.com."),
])
def test_decimal_initial_abbreviation_and_ellipsis_dots_are_not_sentence_breaks(text, expected):
    assert format_caption_paragraphs(text) == expected


def test_long_thought_prefers_a_clause_then_uses_word_boundaries():
    text = "We stayed until the rain stopped, then walked home together with our friends"
    formatted = format_caption_paragraphs(text, max_length=40)
    paragraphs = formatted.split("\n\n")
    assert paragraphs[0] == "We stayed until the rain stopped,"
    assert all(len(paragraph) <= 40 for paragraph in paragraphs)
    assert " ".join(paragraphs) == text


def test_long_japanese_uses_commas_and_never_cuts_an_unpunctuated_character_run():
    text = "今日は友達と一緒に出かけて、駅の近くのお店でコーヒーを飲んで、そのあと家に帰りました"
    formatted = format_caption_paragraphs(text, max_length=24)
    assert formatted.split("\n\n") == [
        "今日は友達と一緒に出かけて、", "駅の近くのお店でコーヒーを飲んで、", "そのあと家に帰りました",
    ]
    unpunctuated = "まだ句読点がない長い話" * 10
    assert format_caption_paragraphs(unpunctuated, max_length=24) == unpunctuated


def test_long_thought_does_not_split_numbers_or_long_words():
    text = "At 12:30 we paid 1,000 for Supercalifragilisticexpialidocious"
    formatted = format_caption_paragraphs(text, max_length=12)
    assert "12:30" in formatted and "1,000" in formatted
    assert "Supercalifragilisticexpialidocious" in formatted
    assert re.sub(r"\s", "", formatted) == re.sub(r"\s", "", text)


def test_formatting_is_idempotent_and_preserves_all_non_whitespace_characters():
    text = "  Dr. 山田 met J. Smith at 12:30, then said『こんにちは！』 Another thought… unfinished 🙂  "
    formatted = format_caption_paragraphs(text, max_length=40)
    assert re.sub(r"\s", "", formatted) == re.sub(r"\s", "", text)
    assert format_caption_paragraphs(formatted, max_length=40) == formatted
    with pytest.raises(ValueError):
        format_caption_paragraphs(text, max_length=0)
