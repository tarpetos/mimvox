import json
import re
import unicodedata
from pathlib import Path

# The app's Rust tests digest their own copy of these classes and this NFC and compare them with the same values.
EXPECTED = json.loads(Path(__file__).with_name("stress_classes.json").read_text(encoding="utf-8"))
WORD = re.compile(r"\w")
LETTER = re.compile(r"[^\W\d_]")
SPACE = re.compile(r"\s")


def fnv1a(per_character):
    """64-bit FNV-1a over the bytes ``per_character`` gives for each code point, surrogates left out."""
    digest = 0xCBF29CE484222325
    for code in (*range(0xD800), *range(0xE000, 0x110000)):
        for byte in per_character(chr(code)):
            digest = (digest ^ byte) * 0x100000001B3 % 2**64
    return f"{digest:016x}"


def test_the_app_reads_the_same_character_classes():
    def flags(c):
        return bytes([bool(WORD.match(c)) | bool(LETTER.match(c)) << 1 | bool(SPACE.match(c)) << 2])

    assert fnv1a(flags) == EXPECTED["fnv1a"]


def test_the_app_normalizes_every_character_the_same():
    def normalized(c):
        nfd, nfc = unicodedata.normalize("NFD", c), unicodedata.normalize("NFC", c)
        return f"{unicodedata.combining(c)} {nfd} {nfc}\n".encode()

    assert fnv1a(normalized) == EXPECTED["nfc_fnv1a"]
