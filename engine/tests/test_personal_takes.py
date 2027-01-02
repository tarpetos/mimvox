"""A result made under a license with new takes that were made without one."""

import functools

import pytest
import test_part_play
import test_parts
import test_result_settings as speaking
import test_retakes
import test_takes
from mimvox_engine import licensing, parts
from mimvox_engine.i18n import t
from mimvox_engine.registry import EngineError
from test_jobs import TABLE
from test_parts import LICENSED, NUMBER, PERSONAL, listed, made, open_parts, wanted

data, installed = speaking.data, speaking.installed

CLOSED = ("bad_request", "personal_takes")
LABEL = licensing.label(NUMBER)


@pytest.fixture
def licensed(data):
    """The `tts.done` of a result of three parts made under a license."""
    return made(data, LICENSED, LABEL, text="One.\nTwo.\nThree.")


@pytest.fixture
def mixed(data, licensed):
    """`licensed`, whose part 2 got take 2 in Personal mode. The engine runs in Commercial mode now."""
    test_retakes.make(data, licensed, wanted(part=2, text="Dos."))
    licensing.load(NUMBER)
    return licensed


def refusal(method, data, done, **params):
    return test_takes.refusal(method, data, done, **params)


def ask_to_make(data, done):
    return test_retakes.refusal(data, done, wanted(id="c1", part=3))[::2]


def ask_to_play(data, done):
    return refusal(parts.parts_play, data, done, parts=[{"part": 1, "take": 1}])


def ask_to_save(data, done):
    return refusal(parts.parts_save, data, done)


ASKS = [functools.partial(refusal, parts.parts_open), ask_to_make, ask_to_play, ask_to_save]


@pytest.mark.parametrize("ask", ASKS, ids=["open", "make", "play", "save"])
def test_every_request_refuses_a_licensed_result_with_a_personal_take(data, mixed, ask):
    assert ask(data, mixed) == CLOSED


@pytest.mark.parametrize("chosen", [1, 2], ids=["not chosen", "chosen"])
def test_a_licensed_result_does_not_open_beside_a_personal_take(data, mixed, chosen):
    test_retakes.choose(data, mixed, 2, chosen)
    assert refusal(parts.parts_open, data, mixed) == CLOSED


def test_the_refusal_tells_the_user_what_to_do(data, mixed):
    with pytest.raises(EngineError) as refused:
        open_parts(data, mixed)
    assert refused.value.message == t("parts.personal_takes")


def test_it_opens_in_personal_mode(data, mixed):
    licensing.load(None)
    assert open_parts(data, mixed)["parts"] == "ok"


@pytest.fixture
def covered(data, installed):
    """A result made under a license, whose part 2 got take 2 under one too, as the engine is in Commercial mode."""
    installed["chatterbox"] = speaking.Model("chatterbox")
    done = made(data, LICENSED, LABEL, text="One.\nTwo.\nThree.", model="chatterbox")
    test_parts.voice_made_by(data, licensing.RECORDED)
    licensing.load(NUMBER)
    test_retakes.make(data, done, wanted(id="b1", part=2, text="Dos."))
    return done


def test_a_take_made_under_a_license_does_not_close_the_result(data, covered):
    (part,) = open_parts(data, covered)["state"]
    assert [take["licence"] for take in part["takes"]] == [LABEL]


def set_license(data, done, recorded):
    """The state says this of the take of part 2."""
    found = test_retakes.state(data, done)["parts"]
    found["2"]["takes"][0]["licence"] = recorded
    test_retakes.change(data, done, parts=found)


@pytest.mark.parametrize("recorded", ["", "MVX-5", "none", False, 0, [], {}, "MVX-0427193, "], ids=repr)
def test_a_take_whose_license_cannot_be_told_is_personal(data, covered, recorded):
    set_license(data, covered, recorded)
    assert refusal(parts.parts_open, data, covered) == CLOSED


def test_a_result_made_without_a_license_is_refused_for_that_first(data):
    _, done = speaking.speak(data)
    test_retakes.make(data, done)
    licensing.load(NUMBER)
    assert refusal(parts.parts_open, data, done) == ("bad_request", "personal_file")


def deny_state(monkeypatch, data, done):
    test_takes.deny_reading(monkeypatch, test_takes.state_of(data, done), test_takes.DENIED)


def test_a_result_whose_takes_cannot_be_read_does_not_open_in_commercial_mode(data, covered, monkeypatch):
    """Nothing says that all of them were made under a license."""
    deny_state(monkeypatch, data, covered)
    assert refusal(parts.parts_open, data, covered) == CLOSED


@pytest.mark.parametrize("tag", [PERSONAL, False], ids=["personal", "none"])
def test_a_take_whose_file_names_no_license_does_not_play_in_commercial_mode(data, covered, tag):
    test_part_play.retag_take(data, covered, 2, 2, tag, LABEL)
    assert refusal(parts.parts_play, data, covered, parts=[{"part": 2, "take": 2}]) == CLOSED


def card(said):
    """What an answer, an event or an entry of the list says of the parts of a result."""
    return said["parts"], said["takes"]


def test_the_list_says_that_a_personal_take_keeps_the_result_closed(data, mixed):
    assert card(listed(data)) == ("personal_takes", 1)


def test_the_list_says_that_the_result_opens_in_personal_mode(data, mixed):
    licensing.load(None)
    assert card(listed(data)) == ("ok", 1)


def test_the_list_says_that_a_take_made_under_a_license_does_not_close_the_result(data, covered):
    assert card(listed(data)) == ("ok", 1)


def test_the_list_names_a_result_made_without_a_license_before_its_takes(data):
    _, done = speaking.speak(data)
    test_retakes.make(data, done)
    licensing.load(NUMBER)
    assert card(listed(data)) == ("personal_file", 1)


def test_the_list_says_that_takes_that_cannot_be_read_keep_the_result_closed(data, covered, monkeypatch):
    deny_state(monkeypatch, data, covered)
    assert card(listed(data)) == ("personal_takes", 0)


@test_takes.posix
def test_the_list_says_that_takes_on_a_drive_that_is_away_keep_the_result_closed(data, covered, tmp_path):
    test_takes.linked(data.takes, tmp_path / "drive")
    (tmp_path / "drive").rename(tmp_path / "away")
    assert card(listed(data)) == ("personal_takes", 0)


def ask(method, data, done, **params):
    return test_takes.ask(method, data, done, **params)


@pytest.mark.parametrize(
    "noted",
    [{"edit": {"text": "Due."}}, {"chosen": 1}, {"played": 2}],
    ids=["an edit", "a choice", "a take that was played"],
)
def test_a_note_is_kept_beside_a_personal_take(data, mixed, noted):
    before = test_retakes.state(data, mixed)
    assert card(ask(parts.parts_note, data, mixed, part=2, **noted)) == ("personal_takes", 1)
    assert test_retakes.state(data, mixed) != before


def test_a_result_opens_again_once_its_personal_take_is_deleted(data, mixed):
    assert card(ask(parts.parts_delete_take, data, mixed, part=2, take=2)) == ("ok", 0)
    assert card(open_parts(data, mixed)) == ("ok", 0)


def test_a_result_stays_closed_while_another_personal_take_is_there(data, mixed):
    licensing.load(None)
    test_retakes.make(data, mixed, wanted(id="a2", part=2, text="Due."))
    licensing.load(NUMBER)
    assert card(ask(parts.parts_delete_take, data, mixed, part=2, take=2)) == ("personal_takes", 1)


def test_every_event_says_what_the_takes_of_that_moment_mean_for_the_result(data, licensed, monkeypatch):
    """No personal take can come while the engine is in Commercial mode, but the app shows what each event says."""
    emit = speaking.Ctx.emit

    def then_in_commercial_mode(ctx, event, *args, **kwargs):
        emit(ctx, event, *args, **kwargs)
        licensing.load(NUMBER)

    monkeypatch.setattr(speaking.Ctx, "emit", then_in_commercial_mode)
    events = test_retakes.make(data, licensed, wanted(part=2, text="Dos."))
    assert [(event, *card(said)) for event, said in events] == [
        ("parts.made", "ok", 1),
        ("parts.done", "personal_takes", 1),
    ]


def values_of_parts(form):
    """What the table of methods lets `parts` say, at each place where it can be a reason of Commercial mode."""
    if isinstance(form, dict):
        if "personal_file" in form.get("enum", ()):
            yield form["enum"]
        for value in form.values():
            yield from values_of_parts(value)
    elif isinstance(form, list):
        for value in form:
            yield from values_of_parts(value)


def test_the_table_of_methods_has_the_reason_wherever_the_engine_says_it():
    lists = list(values_of_parts(TABLE))
    assert len(lists) >= 9
    assert [values for values in lists if "personal_takes" not in values] == []
