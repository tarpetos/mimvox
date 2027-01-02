import functools
import random
import time
import unicodedata

import pytest
from mimvox_engine import marks, tts

# Latin, Cyrillic, Greek, Arabic, Hebrew, Devanagari, Chinese, Thai; two of the words are not NFC.
WORDS = [
    "river",
    "Morning",
    "the",
    "I",
    "Dr.",
    "e.g.",
    "snake_case",
    "5",
    "20.",
    "1,5",
    "км",
    "Привіт",
    "шуми",
    "λόγος",
    "مرحبا",
    "שלום",
    "नमस्ते",
    "पानी",
    "你好世界",
    "สวัสดี",
    "cafe\u0301",
    "и\u0306",
    "[note]",
]
SIGNS = ["🙂", "—", "–", "...", "…", "«", "»", "(", ")", '"', ",", ";", ":", "!", "?", ".", "*", "¿", "。", "\u0301"]
SPACES = [" ", " ", " ", " ", "", "  ", "\t", "\u00a0", "\n", "\n\n", " \n ", "\r\n"]


def texts(slices):
    return None if slices is None else [o.text for o in slices]


def marked(slices):
    return [(o.text, o.added) for o in slices]


def originals(text, *spoken, supported=None):
    return texts(marks.originals([{"text": text}], [tts.Segment(s, 0) for s in spoken], supported))


def test_a_style_mark_belongs_to_the_part_that_follows_it():
    assert originals("[whisper] Не шуми. Все уже спят.", "Не шуми.", "Все уже спят.") == [
        "[whisper] Не шуми.",
        " Все уже спят.",
    ]


def test_a_sound_mark_is_found_however_its_letters_are_written():
    assert originals("[LAUGH] Hello world [slow]", "[laugh] Hello world") == ["[LAUGH] Hello world [slow]"]


def test_a_sign_said_after_a_dropped_one_ends_the_part_that_said_it():
    assert originals("Привет. — [fast] — слово", "Привет. —", "слово") == ["Привет. — [fast] —", " слово"]


@pytest.mark.parametrize("dropped", ["🙂.", "?»", ".)", "…", "—\n"])
def test_signs_after_a_mark_that_end_their_sentence_are_passed_over(dropped):
    assert originals(f"Да. [shout] {dropped} Нет.", "Да.", "Нет.") == ["Да.", f" [shout] {dropped} Нет."]


def test_a_sign_left_after_the_last_part_was_said_by_it():
    segs = tts.segment_text("Ok. [fast] —. —\n—", _count)
    slices = marks.originals([{"text": "Ok. [fast] —. —\n—"}], segs)
    assert texts(slices) == ["Ok. [fast] —. —", "\n—"]


def test_a_sign_after_a_mark_at_the_end_of_the_text_is_passed_over():
    assert originals('Да. [shout] "', "Да.") == ['Да. [shout] "']


def test_a_part_of_signs_alone_is_not_found_in_signs_that_were_dropped():
    slices = originals("Да. 🙂 [shout] …\n🙂\nНет.", "Да.", "🙂", "Нет.")
    assert slices == ["Да.", " 🙂 [shout] …\n🙂", "\nНет."]


def test_a_mark_drops_no_sign_of_an_earlier_paragraph():
    assert originals("Да.\n:\n:[shout] Нет.", "Да.", ":", "Нет.") == ["Да.", "\n:", "\n:[shout] Нет."]


def test_a_mark_that_the_model_does_not_read_drops_no_sign():
    slices = originals("[fast] *\n* [whisper] Да.\nНет.", "*", "Да.", "Нет.", supported=frozenset({"whisper"}))
    assert slices == ["[fast] *", "\n* [whisper] Да.", "\nНет."]


def test_a_paragraph_ends_behind_a_sound_mark_that_the_model_does_not_read():
    slices = originals("Да. [shout] » [sigh]\nНет.", "Да.", "Нет.", supported=frozenset({"shout"}))
    assert slices == ["Да.", " [shout] » [sigh]\nНет."]


@pytest.mark.parametrize(
    ("text", "supported", "parts"),
    [
        pytest.param(
            "Hi [sad] there.\nBye [laugh].",
            frozenset(marks.SPEEDS),
            ["Hi [sad] there.", "\nBye [laugh]."],
            id="marks that the model does not read",
        ),
        pytest.param("Да.\n🙂 — [slow] нет.", None, ["Да.", "\n🙂 — [slow] нет."], id="only signs before a mark"),
        pytest.param("— [fast] — слово", None, ["— [fast] — слово"], id="a sign before a mark and one after it"),
    ],
)
def test_what_the_cut_leaves_out_stays_in_the_text_of_a_part(text, supported, parts):
    segs = tts.segment_text(text, _count, supported=supported)
    assert texts(marks.originals([{"text": text}], segs, supported)) == parts


def _text(rnd):
    out = []
    for _ in range(rnd.randint(1, 80)):
        r = rnd.random()
        if r < 0.62:
            out.append(rnd.choice(WORDS))
        elif r < 0.82:
            out.append(rnd.choice(SIGNS))
        else:
            name = rnd.choice(marks.ALL)
            out.append(f"[{name.upper() if rnd.random() < 0.2 else name}]")
        out.append(rnd.choice(SPACES))
    return "".join(out)


def _count(text):
    return max(1, len(text) // 3)


@functools.cache
def _random_results():
    """Random texts, cut as Speak cuts them for a model that reads some of the marks."""
    out = []
    for seed in range(3000):
        rnd = random.Random(seed)
        text, supported = _text(rnd), frozenset(rnd.sample(marks.ALL, rnd.randint(0, len(marks.ALL))))
        if segs := tts.segment_text(text, _count, supported=supported):
            out.append((text, supported, segs, marks.originals([{"text": text}], segs, supported)))
    return out


def _letters(segs):
    return "".join("".join(s.text for s in segs).split())


def _as_written(original):
    return original.text.replace("".join(f"[{name}] " for name in original.added), "", 1)


def _parts():
    """Each part of the random results: its segment, the cut of its text on its own, and whether the part before it
    ends with its sentence."""
    for text, supported, segs, slices in _random_results():
        ends, at = {0}, 0
        for paragraph in unicodedata.normalize("NFC", text).splitlines():
            for sentence in tts._split_sentences(" ".join(paragraph.split())):
                at += len("".join(sentence.split()))
                ends.add(at)
        before = ""
        for seg, original in zip(segs, slices, strict=True):
            cut = tts.segment_text(original.text, _count, fixed=tts.LATER_TOKENS, supported=supported)
            yield original.text, seg, cut, len("".join(before.split())) in ends
            before += _as_written(original)


def test_the_texts_of_the_parts_are_the_whole_text_of_any_result():
    for text, _, _, slices in _random_results():
        assert slices is not None, repr(text)
        assert "".join(map(_as_written, slices)) == unicodedata.normalize("NFC", text), repr(text)


def test_the_text_of_any_part_cut_on_its_own_gives_its_letters():
    for part, seg, cut, _ in _parts():
        assert _letters(cut) == _letters([seg]), repr(part)


def test_the_text_of_any_part_cut_on_its_own_gives_its_style_and_speed():
    met = set()
    for part, seg, cut, starts_a_sentence in _parts():
        got = {(c.style, c.speed) for c in cut}
        met.add((starts_a_sentence, seg.style is not None))
        assert got == {(seg.style, seg.speed)}, repr(part)
    assert len(met) == 4, f"the random texts no longer make every kind of part: {met}"


def test_a_later_part_of_a_whispered_sentence_begins_with_the_mark():
    segs = [tts.Segment("Не шуми,", 0, "whisper"), tts.Segment("все уже спят.", 0, "whisper")]
    slices = marks.originals([{"text": "[whisper] Не шуми, все уже спят."}], segs)
    assert marked(slices) == [("[whisper] Не шуми,", ()), (" [whisper] все уже спят.", ("whisper",))]


def test_a_later_part_of_a_slow_sentence_begins_with_the_mark():
    segs = [tts.Segment("Не шуми,", 0, speed="slow"), tts.Segment("все уже спят.", 0, speed="slow")]
    slices = marks.originals([{"text": "[slow] Не шуми, все уже спят."}], segs)
    assert marked(slices) == [("[slow] Не шуми,", ()), (" [slow] все уже спят.", ("slow",))]


def test_a_later_part_gets_only_the_mark_that_the_user_did_not_repeat_there():
    segs = [tts.Segment("Не шуми,", 0, "whisper", "slow"), tts.Segment("все уже спят.", 0, "whisper", "slow")]
    slices = marks.originals([{"text": "[whisper] [slow] Не шуми, [slow] все уже спят."}], segs)
    assert marked(slices) == [("[whisper] [slow] Не шуми,", ()), (" [whisper] [slow] все уже спят.", ("whisper",))]


def test_a_part_without_a_spoken_word_gets_no_mark():
    segs = [tts.Segment("Тс,", 0, "whisper"), tts.Segment("🙂 🙂", 0, "whisper")]
    slices = marks.originals([{"text": "[whisper] Тс, 🙂 🙂"}], segs)
    assert marked(slices) == [("[whisper] Тс,", ()), (" 🙂 🙂", ())]


def test_a_part_that_is_a_sound_alone_begins_with_the_mark():
    segs = [tts.Segment("Тс,", 0, "whisper"), tts.Segment("[laugh]", 0, "whisper")]
    slices = marks.originals([{"text": "[whisper] Тс, [laugh]"}], segs)
    assert marked(slices) == [("[whisper] Тс,", ()), (" [whisper] [laugh]", ("whisper",))]


def test_a_sound_that_the_model_does_not_read_is_no_spoken_word():
    segs = [tts.Segment("Тс,", 0, "whisper"), tts.Segment("все.", 0, "whisper")]
    slices = marks.originals([{"text": "[whisper] Тс, [sigh] [whisper] все."}], segs, frozenset({"whisper"}))
    assert marked(slices) == [("[whisper] Тс,", ()), (" [sigh] [whisper] все.", ())]


def cpu_seconds(pieces, spoken):
    start = time.process_time()
    marks.originals(pieces, [tts.Segment(spoken, 0)])
    return time.process_time() - start


def test_the_walk_over_a_long_part_of_signs_takes_time_in_proportion_to_it():
    # A search of the whole part for each of its signs takes over 20 s here; one search per part, under 0.5 s.
    assert cpu_seconds([{"text": "!" * 60_000}], "!" * 60_000) < 5


def test_a_letter_with_a_piece_for_each_of_its_marks_takes_time_in_proportion_to_them():
    # Looking at the whole letter for each of its pieces takes over 20 s here; once for the letter, under 0.1 s.
    pieces = [{"text": "e"}, *[{"text": "\u0316"}] * 20_000, {"text": "\u0301"}]
    assert cpu_seconds(pieces, "é" + "\u0316" * 20_000) < 5


def dashes_on_both_sides_of_a_mark(n):
    """The cut drops the dashes before the mark, so every share of the two runs has to be tried."""
    text = f"{'—' * n} [slow] {'—' * n} Hello."
    return text, marks.originals([{"text": text}], tts.segment_text(text, _count))


def test_a_walk_that_goes_back_often_still_finds_the_texts():
    text, slices = dashes_on_both_sides_of_a_mark(100)
    assert texts(slices) == [text]


def test_a_walk_with_too_much_to_try_gives_no_original_texts():
    assert dashes_on_both_sides_of_a_mark(800)[1] is None


def test_words_that_no_part_says_give_no_original_texts():
    assert originals("Да. Нет.", "Да.") is None


def test_a_place_that_is_read_differently_keeps_what_the_user_wrote():
    pieces = [{"text": "До реки "}, {"text": "пять километров", "was": "5 км"}, {"text": "."}]
    slices = marks.originals(pieces, [tts.Segment("До реки пять километров.", 0)])
    assert texts(slices) == ["До реки 5 км."]


def test_places_of_both_readings_that_overlap_become_one():
    first = [{"text": "about five", "was": "~5"}, {"text": " km."}]
    then = [{"text": "about "}, {"text": "five kilometers", "was": "five km"}, {"text": "."}]
    assert marks.chained(first, then) == [{"text": "about five kilometers", "was": "~5 km"}, {"text": "."}]


def test_a_place_that_the_first_reading_does_not_say_stays_where_it_was():
    silent = {"text": "", "was": "***"}
    first = [{"text": "Yes. "}, silent, {"text": " 3 km."}]
    then = [{"text": "Yes.  "}, {"text": "three kilometers", "was": "3 km"}, {"text": "."}]
    assert marks.chained(first, then) == [
        {"text": "Yes. "},
        silent,
        {"text": " "},
        {"text": "three kilometers", "was": "3 km"},
        {"text": "."},
    ]


def test_a_silent_place_within_a_place_of_the_second_reading_joins_it():
    first = [{"text": "5 "}, {"text": "", "was": "*"}, {"text": "km"}]
    then = [{"text": "five kilometers", "was": "5 km"}]
    assert marks.chained(first, then) == [{"text": "five kilometers", "was": "5 *km"}]


def _read(rnd, words):
    """``words`` cut at random places and read by random pieces."""
    pieces, at = [], 0
    while at < len(words) or rnd.random() < 0.2:
        here = words[at : at + rnd.randint(0, 3)]
        at += len(here)
        other = "".join(rnd.choices("ABC ", k=rnd.randint(0, 3)))
        pieces.append((here, other) if rnd.random() < 0.4 else (here, None))
    return pieces


def test_two_readings_in_one_keep_every_word_of_both_ends():
    for seed in range(3000):
        rnd = random.Random(seed)
        between = "".join(rnd.choices("abc ", k=rnd.randint(0, 20)))
        first = [{"text": w} if o is None else {"text": w, "was": o} for w, o in _read(rnd, between)]
        then = [{"text": w} if o is None else {"text": o, "was": w} for w, o in _read(rnd, between)]
        out = marks.chained(first, then)
        written = "".join(p.get("was", p["text"]) for p in first)
        said = "".join(p["text"] for p in then)
        assert "".join(p.get("was", p["text"]) for p in out) == written, seed
        assert "".join(p["text"] for p in out) == said, seed


@pytest.mark.parametrize(
    ("pieces", "written"),
    [
        pytest.param([{"text": "cafe"}, {"text": "\u0301"}], "café", id="a letter and its accent"),
        pytest.param([{"text": "cafe"}, {"text": "\u0316"}, {"text": "\u0301"}], "café\u0316", id="three pieces"),
        pytest.param([{"text": "\u1100"}, {"text": "\u1161"}], "가", id="two letters that join"),
        pytest.param([{"text": "cafe"}, {"text": "\u0301", "was": "'"}], "cafe'", id="only what is spoken joins"),
        pytest.param([{"text": "x", "was": "e"}, {"text": "\u0301"}], "é", id="only what is written joins"),
        pytest.param(
            [{"text": "cafe"}, {"text": "", "was": "*"}, {"text": "\u0301"}], "cafe*\u0301", id="around a silent place"
        ),
        pytest.param([{"text": "e" + "\u0316" * 32}, {"text": "\u0301"}], "é" + "\u0316" * 32, id="32 marks between"),
    ],
)
def test_a_letter_that_two_pieces_share_is_found(pieces, written):
    said = unicodedata.normalize("NFC", "".join(p["text"] for p in pieces))
    assert texts(marks.originals(pieces, [tts.Segment(said, 0)])) == [written]


def test_letters_shared_by_any_pieces_keep_every_word_of_the_text():
    # Latin, Tibetan, Bengali and Korean, whose letters NFC orders and composes in different ways.
    letters = "eaA .\u0301\u0316\u0323\u0344\u212b\u0f71\u0f72\u0f73\u09c7\u09be\u1100\u1161\u11a8"
    for seed in range(3000):
        rnd = random.Random(seed)
        some = rnd.sample(letters, 5)
        pieces = []
        for _ in range(rnd.randint(1, 6)):
            words = ["".join(rnd.choices(some, k=rnd.randint(0, 3))) for _ in range(2)]
            pieces.append(dict(zip(("text", "was"), words[: rnd.randint(1, 2)], strict=False)))
        said, written = ("".join(p.get(k, p["text"]) for p in pieces) for k in ("text", "was"))
        if said.strip():
            slices = marks.originals(pieces, [tts.Segment(unicodedata.normalize("NFC", said), 0)])
            assert texts(slices) == [unicodedata.normalize("NFC", written)], pieces


def test_a_place_takes_in_no_more_of_its_neighbors_than_the_letter_it_shares():
    pieces = [{"text": "Да.\nCafe"}, {"text": "\u0301", "was": ""}, {"text": "\u0316s.\nНет."}]
    segs = [tts.Segment(s, 0) for s in ("Да.", "Cafe\u0301\u0316s.", "Нет.")]
    segs = [s._replace(text=unicodedata.normalize("NFC", s.text)) for s in segs]
    assert [(o.text, o.pieces) for o in marks.originals(pieces, segs)] == [
        ("Да.", None),
        ("\nCafe\u0316s.", [{"text": "\nCaf"}, {"text": "é\u0316", "was": "e\u0316"}, {"text": "s."}]),
        ("\nНет.", None),
    ]


def test_only_a_part_with_a_place_read_differently_has_its_pieces():
    place = {"text": "пять километров", "was": "5 км"}
    pieces = [{"text": "Да. До реки "}, place, {"text": ". Нет."}]
    segs = [tts.Segment(s, 0) for s in ("Да.", "До реки пять километров.", "Нет.")]
    assert [o.pieces for o in marks.originals(pieces, segs)] == [
        None,
        [{"text": " До реки "}, place, {"text": "."}],
        None,
    ]


def test_a_later_part_that_begins_with_a_sign_read_as_a_word_gets_the_mark():
    place = {"text": "параграф", "was": "§"}
    pieces = [{"text": "[whisper] Тс, "}, place, {"text": "."}]
    segs = [tts.Segment("Тс,", 0, "whisper"), tts.Segment("параграф.", 0, "whisper")]
    later = marks.originals(pieces, segs)[1]
    assert later == (" [whisper] §.", ("whisper",), [{"text": " [whisper] "}, place, {"text": "."}], True)


def test_a_place_that_is_cut_in_two_is_recorded_as_its_spoken_words():
    pieces = [{"text": "До реки "}, {"text": "пять километров", "was": "5 км"}, {"text": "."}]
    slices = marks.originals(pieces, [tts.Segment("До реки пять", 0), tts.Segment("километров.", 0)])
    assert slices == [("До реки пять", (), None, False), (" километров.", (), None, True)]


def test_only_the_place_that_is_cut_loses_what_the_user_wrote():
    house, stay, steps = {"text": "два", "was": "2"}, {"text": "пяти", "was": "5"}, {"text": "три", "was": "3"}
    cut = {"text": "пять километров", "was": "5 км"}
    pieces = [{"text": "[whisper] Дом "}, house, {"text": ", из "}, stay, {"text": " до реки "}, cut]
    pieces += [{"text": " и "}, steps, {"text": " шага."}]
    said = ["Дом два, из пяти до реки пять", "километров и три шага."]
    first, later = marks.originals(pieces, [tts.Segment(s, 0, "whisper") for s in said])
    assert first == (
        "[whisper] Дом 2, из 5 до реки пять",
        (),
        [{"text": "[whisper] Дом "}, house, {"text": ", из "}, stay, {"text": " до реки "}, {"text": "пять"}],
        False,
    )
    assert later == (
        " [whisper] километров и 3 шага.",
        ("whisper",),
        [{"text": " [whisper] километров"}, {"text": " и "}, steps, {"text": " шага."}],
        True,
    )


def test_a_place_that_ends_with_the_space_after_its_part_keeps_what_the_user_wrote():
    pieces = [{"text": "Пять. ", "was": "5. "}, {"text": "Шесть.\n", "was": "6.\n"}, {"text": "Семь.", "was": "7."}]
    slices = marks.originals(pieces, [tts.Segment(s, 0) for s in ("Пять.", "Шесть.", "Семь.")])
    assert [(o.text, o.pieces) for o in slices] == [("5. ", pieces[:1]), ("6.\n", pieces[1:2]), ("7.", pieces[2:])]


def test_the_break_before_a_mark_is_no_letter_that_two_places_share():
    pieces = [{"text": "Пять.\n", "was": "5.\n"}, {"text": "\u0301\u0316да", "was": "\u0301да"}]
    slices = marks.originals(pieces, [tts.Segment("Пять.", 0), tts.Segment("\u0316\u0301да", 0)])
    assert texts(slices) == ["5.\n", "\u0301да"]


def test_a_place_that_is_read_as_nothing_stays_in_the_text_of_a_part():
    pieces = [{"text": "Да.\n"}, {"text": "", "was": "***"}, {"text": "\nНет."}]
    slices = marks.originals(pieces, [tts.Segment("Да.", 0), tts.Segment("Нет.", 0)])
    assert texts(slices) == ["Да.", "\n***\nНет."]
