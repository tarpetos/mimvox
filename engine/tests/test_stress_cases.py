import json
import unicodedata
from pathlib import Path

import pytest
from mimvox_engine.backends import omnivoice_text

# The app's Rust tests read the same file.
CASES = json.loads(Path(__file__).with_name("stress_cases.json").read_text(encoding="utf-8"))


def words_of(piece, lang):
    text = unicodedata.normalize("NFC", piece).replace(omnivoice_text._HELD, "")
    text = omnivoice_text._PHONEMES.sub(omnivoice_text._HELD, text)
    _, words, marks = omnivoice_text._stress.take_marks(text, lang)
    return [{"word": word, "stressed": sorted(marks.get(n, ()))} for n, word in enumerate(words)]


def test_there_are_shared_cases():
    assert CASES


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["kind"])
def test_the_engine_reads_the_words_and_their_stressed_vowels(case):
    text = case["text"].strip()
    pieces = [text]
    if len(text) > omnivoice_text.PIECE:
        pieces = [piece.strip() for piece in omnivoice_text._pieces(text)]
    assert [word for piece in pieces for word in words_of(piece, case["lang"])] == case["words"]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["kind"])
def test_holos_gets_the_text(case):
    assert omnivoice_text.normalize(case["text"].strip(), case["lang"], backend="holos") == case["holos"]
