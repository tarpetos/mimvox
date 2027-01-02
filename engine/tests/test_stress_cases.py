import json
import re
import unicodedata
from pathlib import Path

import pytest
from mimvox_engine import textlang, tts
from mimvox_engine.backends import omnivoice_text
from mimvox_engine.backends.holos import HOLOS

# The app's Rust tests read the same file.
CASES = json.loads(Path(__file__).with_name("stress_cases.json").read_text(encoding="utf-8"))


def spoken(case):
    """The texts a model gets one by one. ``marks`` are those it uses, in the cases that are cut for it first."""
    text = case["text"].strip()
    if "marks" not in case:
        return [text]
    return [segment.text for segment in tts.segment_text(text, HOLOS.count_tokens, supported=frozenset(case["marks"]))]


def words_of(piece, lang):
    text = unicodedata.normalize("NFC", piece).replace(omnivoice_text._HELD, "")
    text = omnivoice_text._PHONEMES.sub(omnivoice_text._HELD, text)
    _, words, marks = omnivoice_text._stress.take_marks(text, lang)
    return [{"word": word, "stressed": sorted(marks.get(n, ()))} for n, word in enumerate(words)]


def test_there_are_shared_cases():
    assert CASES


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["kind"])
def test_the_engine_reads_the_words_and_their_stressed_vowels(case):
    pieces = []
    for text in spoken(case):
        long = len(text) > omnivoice_text.PIECE
        pieces += [piece.strip() for piece in omnivoice_text._pieces(text)] if long else [text]
    assert [word for piece in pieces for word in words_of(piece, case["lang"])] == case["words"]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["kind"])
def test_holos_gets_the_text(case):
    texts = [omnivoice_text.normalize(text, case["lang"], backend="holos") for text in spoken(case)]
    assert " ".join(texts) == case["holos"]


def test_every_word_after_which_a_sentence_goes_on_is_in_a_case():
    """The app has these lists too, and only a case tells that it lacks a word."""
    may_end = tts._MAY_END.pattern.partition("(?:")[2].rpartition(")")[0].split("|")
    months = re.findall(r"[A-Z]\w+", textlang.ORDINAL)
    assert "atd" in may_end and "Mai" in months
    begins = [rf"{word}\." for word in [*tts._ABBREV, *may_end]] + [rf"5\. {month}" for month in months]
    lines = [line for case in CASES for line in case["text"].split("\n")]
    of_none = [
        begin for begin in begins if not any(re.fullmatch(rf"\[slow\] {begin} \w+ \[slow\] ЛьОд", x) for x in lines)
    ]
    assert of_none == []
