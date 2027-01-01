"""Each press of the two statecharts (`CHARTS` in `desk_logic.js`), pressed on the page: where it leads, and
whether it sends. A press that the charts gain without a test here fails `test_every_press_of_the_charts_is_tried`.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest

from .at_the_page import Bakery, Person
from .test_flows import SIGHT, a_round, line, one_answer, shown

OPEN = "section.question:not([hidden])"
SEND = f"{OPEN} .own [type=submit]"
PIECE_SEND = f"{SIGHT} .sendpieces"


def hidden(person: Person, what: str) -> None:
    person.page.locator(f"{what} >> visible=true").first.wait_for(state="hidden", timeout=10_000)


def nothing_sent(person: Person, bakery: Bakery) -> None:
    person.page.wait_for_timeout(300)
    assert bakery.sent == {}


def sent(person: Person, bakery: Bakery, number: str = "1") -> tuple[str, str, str]:
    person.until(lambda: number in bakery.sent)
    got = bakery.sent[number]
    return got["kind"], got.get("option", ""), got["words"]


def hard(person: Person, bakery: Bakery) -> None:
    record = bakery.repo / "docs/decisions/1.md"
    text = record.read_text(encoding="utf-8")
    record.write_text(text.replace("easy: Both ways stay open.", "hard: The bridge is burnt."), encoding="utf-8")
    bakery.crowley("subjects")
    person.page.reload()
    person.reads("1")


def wordy(person: Person, bakery: Bakery) -> None:
    extras = bakery.repo / "extras.json"
    asked = {"schema": "desk/1", "questions": {"1": {"options": {"A": {"say": "which day"}}}}}
    extras.write_text(json.dumps(asked), encoding="utf-8")
    bakery.crowley("subjects", "--extras", str(extras))
    person.page.reload()
    person.reads("1")


def typed(person: Person, words: str = "On Monday.") -> None:
    person.click(f"{OPEN} .own textarea")
    person.types(words)


def option(person: Person) -> None:
    person.click(f"{OPEN} .choose[data-option=A]")


# ---- one press is the answer ---------------------------------------------------------------------


def open_option(person: Person, bakery: Bakery) -> None:
    option(person)
    assert sent(person, bakery) == ("option", "A", "")


def open_hard(person: Person, bakery: Bakery) -> None:
    hard(person, bakery)
    option(person)
    person.sees(f"{OPEN} .sure")
    nothing_sent(person, bakery)


def open_wordy(person: Person, bakery: Bakery) -> None:
    wordy(person, bakery)
    option(person)
    person.sees(f"{OPEN} .prompt:has-text('which day')")
    nothing_sent(person, bakery)


def open_type(person: Person, bakery: Bakery) -> None:
    assert not person.page.locator(SEND).is_visible()
    typed(person)
    person.sees(SEND)
    nothing_sent(person, bakery)


def typed_option(person: Person, bakery: Bakery) -> None:
    typed(person)
    option(person)
    assert sent(person, bakery) == ("option", "A", "On Monday.")


def typed_send(person: Person, bakery: Bakery) -> None:
    typed(person)
    person.click(SEND)
    assert sent(person, bakery) == ("words", "", "On Monday.")


def typed_hard(person: Person, bakery: Bakery) -> None:
    hard(person, bakery)
    typed(person)
    option(person)
    person.sees(f"{OPEN} .sure")
    nothing_sent(person, bakery)


def typed_clear(person: Person, bakery: Bakery) -> None:
    typed(person)
    person.page.locator(f"{OPEN} .own textarea").fill("")
    hidden(person, SEND)


def again_same(person: Person, bakery: Bakery) -> None:
    open_hard(person, bakery)
    option(person)
    assert sent(person, bakery) == ("option", "A", "")


def again_escape(person: Person, bakery: Bakery) -> None:
    open_hard(person, bakery)
    person.key("Escape")
    assert person.page.locator(".sure").count() == 0
    nothing_sent(person, bakery)


def needs_send(person: Person, bakery: Bakery) -> None:
    open_wordy(person, bakery)
    person.types("On Monday.")
    person.click(SEND)
    assert sent(person, bakery) == ("option", "A", "On Monday.")


def needs_escape(person: Person, bakery: Bakery) -> None:
    open_wordy(person, bakery)
    person.key("Escape")
    hidden(person, f"{OPEN} .prompt")
    typed(person)
    person.click(SEND)
    assert sent(person, bakery) == ("words", "", "On Monday.")


def sent_undo(person: Person, bakery: Bakery) -> None:
    typed(person)
    person.click(SEND)
    sent(person, bakery)
    person.click("#went .undo")
    person.until(lambda: bakery.sent == {})
    person.reads("1")
    assert person.page.locator(f"{OPEN} .own textarea").input_value() == "On Monday."


def sent_taken(person: Person, bakery: Bakery) -> None:
    one_answer(person, bakery)
    person.sees("#went .undo")
    bakery.crowley("take", "1")
    hidden(person, "#went .undo")


# ---- presses pick, and one button sends ----------------------------------------------------------


def two_pieces(person: Person, bakery: Bakery) -> str:
    number = shown(person, bakery, "Cat", "Owl")
    person.sees(f"{PIECE_SEND}:has-text('Accept both')")
    person.sees(f"{SIGHT} .will >> text=Nothing is marked, so both stay.")
    return number


def mark(person: Person, part: int, how: str = "-") -> None:
    person.click(f"{SIGHT} [data-part='{part}'] [data-mark='{how}']")


def says(person: Person, text: str) -> None:
    person.sees(f"{SIGHT} .will li:has-text('{text}')")


def empty_pick(person: Person, bakery: Bakery) -> None:
    two_pieces(person, bakery)
    mark(person, 1)
    says(person, "Cat: rework it.")
    says(person, "Owl: not marked, so it stays.")
    person.sees(f"{PIECE_SEND}:has-text('Send')")
    nothing_sent(person, bakery)


def empty_type(person: Person, bakery: Bakery) -> None:
    two_pieces(person, bakery)
    person.click(f"{SIGHT} textarea")
    person.types("More cats.")
    says(person, "Your words")
    person.sees(f"{PIECE_SEND}:has-text('Send')")
    nothing_sent(person, bakery)


def empty_all(person: Person, bakery: Bakery) -> None:
    number = two_pieces(person, bakery)
    person.click(f"{SIGHT} textarea")
    person.key("Control+Enter")  # no accident: it takes the button
    nothing_sent(person, bakery)
    person.click(PIECE_SEND)
    assert sent(person, bakery, number) == ("fine", "1+,2+", "")
    person.sees("#went >> text=Which animal: Cat accept, Owl accept")


def picked_pick(person: Person, bakery: Bakery) -> None:
    two_pieces(person, bakery)
    mark(person, 1)
    mark(person, 2, "+")
    says(person, "Owl: accept it.")
    nothing_sent(person, bakery)


def picked_unpick(person: Person, bakery: Bakery) -> None:
    two_pieces(person, bakery)
    mark(person, 1)
    mark(person, 1)
    person.sees(f"{PIECE_SEND}:has-text('Accept both')")


def picked_send(person: Person, bakery: Bakery) -> None:
    number = two_pieces(person, bakery)
    mark(person, 1)
    person.click(PIECE_SEND)
    assert sent(person, bakery, number) == ("wrong", "1-", "")
    assert bakery.sent[number]["about"] == "Rework: Cat\nNot marked: Owl"
    person.sees("#went >> text=Which animal: Cat rework, Owl stays")


def bare(person: Person, bakery: Bakery) -> None:
    extras = bakery.repo / "extras.json"
    asked = {"schema": "desk/1", "questions": {"1": {"options": {"A": {"say": "which day"}}}}}
    extras.write_text(json.dumps(asked), encoding="utf-8")
    a_round(person, bakery)
    bakery.crowley("subjects", "--extras", str(extras))
    person.page.reload()
    person.click(line("1", ".give[data-option=A]"))
    person.click("section.round .sendround")
    person.sees(line("1", ".prompt:has-text('which day')"))
    nothing_sent(person, bakery)


def picked_bare(person: Person, bakery: Bakery) -> None:
    bare(person, bakery)


def needs_type(person: Person, bakery: Bakery) -> None:
    bare(person, bakery)
    person.types("Monday.")
    hidden(person, line("1", ".prompt"))
    nothing_sent(person, bakery)


def needs_escape_of_a_round(person: Person, bakery: Bakery) -> None:
    bare(person, bakery)
    person.key("Escape")
    hidden(person, line("1", ".prompt"))
    person.sees(line("1", ".give[data-option=A][aria-pressed=true]"))
    nothing_sent(person, bakery)


def sent_undo_of_pieces(person: Person, bakery: Bakery) -> None:
    number = two_pieces(person, bakery)
    person.click(PIECE_SEND)  # all accepted at once: Undo leaves nothing marked
    sent(person, bakery, number)
    person.click("#went .undo")
    person.until(lambda: bakery.sent == {})
    person.sees(f"{PIECE_SEND}:has-text('Accept both')")
    mark(person, 2)
    person.click(PIECE_SEND)
    sent(person, bakery, number)
    person.click("#went .undo")
    person.until(lambda: bakery.sent == {})
    person.sees(f"{SIGHT} [data-part='2'] [data-mark='-'][aria-pressed=true]")


def sent_taken_of_pieces(person: Person, bakery: Bakery) -> None:
    number = two_pieces(person, bakery)
    person.click(PIECE_SEND)
    sent(person, bakery, number)
    person.sees("#went .undo")
    bakery.crowley("take", number, "--understood", "Both stay.")
    hidden(person, "#went .undo")


PRESSES: dict[tuple[str, str, str], Callable[[Person, Bakery], None]] = {
    ("one", "open", "option"): open_option,
    ("one", "open", "hard"): open_hard,
    ("one", "open", "wordy"): open_wordy,
    ("one", "open", "type"): open_type,
    ("one", "typed", "option"): typed_option,
    ("one", "typed", "send"): typed_send,
    ("one", "typed", "hard"): typed_hard,
    ("one", "typed", "clear"): typed_clear,
    ("one", "again", "same"): again_same,
    ("one", "again", "escape"): again_escape,
    ("one", "needs", "send"): needs_send,
    ("one", "needs", "escape"): needs_escape,
    ("one", "sent", "undo"): sent_undo,
    ("one", "sent", "taken"): sent_taken,
    ("pick", "empty", "pick"): empty_pick,
    ("pick", "empty", "type"): empty_type,
    ("pick", "empty", "all"): empty_all,
    ("pick", "picked", "pick"): picked_pick,
    ("pick", "picked", "unpick"): picked_unpick,
    ("pick", "picked", "send"): picked_send,
    ("pick", "picked", "bare"): picked_bare,
    ("pick", "needs", "type"): needs_type,
    ("pick", "needs", "escape"): needs_escape_of_a_round,
    ("pick", "sent", "undo"): sent_undo_of_pieces,
    ("pick", "sent", "taken"): sent_taken_of_pieces,
}


@pytest.mark.parametrize("press", PRESSES, ids="-".join)
def test_a_press_of_the_charts(person: Person, bakery: Bakery, press: tuple[str, str, str]):
    PRESSES[press](person, bakery)


def test_every_press_of_the_charts_is_tried(person: Person):
    charts = person.page.evaluate("CHARTS")
    found = {(chart, state, press) for chart, states in charts.items() for state, on in states.items() for press in on}
    assert found == set(PRESSES)
