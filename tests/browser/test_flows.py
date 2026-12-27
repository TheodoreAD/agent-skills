"""What a person does on the page, each with the most presses it may take. A change that adds one fails here."""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

import pytest

from .at_the_page import EACH, SUBJECTS, Bakery, Person


def finish(person: Person) -> None:
    person.click("#bar .done")
    person.at("now")
    person.has_sent_all()


def one_answer(person: Person, bakery: Bakery) -> None:
    person.click("a[href='#q1']")
    person.answers("1")
    finish(person)
    assert bakery.sent["1"]["option"] == "A"


def ten_in_a_row(person: Person, bakery: Bakery) -> None:
    person.click(".start")
    for i in range(len(SUBJECTS)):
        if i:
            person.click("#onward .first")
        for _ in range(EACH):
            person.answers("2")
        person.at("check")
        finish(person)
    assert [answer["option"] for answer in bakery.sent.values()] == ["B"] * EACH * len(SUBJECTS)


def own_words(person: Person, bakery: Bakery) -> None:
    person.click("a[href='#q1']")
    person.click(".own textarea")
    person.types("Neither, we stay at home.")
    person.click(".own button")
    finish(person)
    assert (bakery.sent["1"]["kind"], bakery.sent["1"]["words"]) == ("words", "Neither, we stay at home.")


def an_option_is_missing(person: Person, bakery: Bakery) -> None:
    person.click("a[href='#q1']")
    person.click("[data-kind=none]")
    finish(person)
    assert bakery.sent["1"]["why"] == "an option is missing"


def later_from_the_list(person: Person, bakery: Bakery) -> None:
    person.click("li[data-id='1'] .laterone")
    finish_later(person, bakery)


def finish_later(person: Person, bakery: Bakery) -> None:
    person.click("#bar .done")
    for _ in range(100):  # the page forbids Playwright's own way to wait for this
        if "1" in bakery.sent:
            break
        person.page.wait_for_timeout(50)
    assert bakery.sent["1"]["kind"] == "later"


def undo_before_it_is_sent(person: Person, bakery: Bakery) -> None:
    person.click("a[href='#q1']")
    person.answers("1")
    person.key("u")
    person.at("q1")
    person.sees("section.question")
    assert bakery.sent == {}


def another_answer_before_it_is_read(person: Person, bakery: Bakery) -> None:
    one_answer(person, bakery)
    person.presses = 0
    person.click("nav a[href='#']")
    person.click("#answered summary")
    person.click("#answered a[href='#q1']")
    person.answers("2")
    finish(person)
    assert bakery.sent["1"]["option"] == "B"


def what_became_of_it(person: Person, bakery: Bakery) -> None:
    one_answer(person, bakery)
    bakery.crowley("take", "1")
    bakery.crowley("say", "1", "--doing", "The first stones are laid.")
    person.page.goto(bakery.address)
    person.presses = 0
    person.click(".since a")
    person.sees("text=The first stones are laid.")


class Flow(NamedTuple):
    does: Callable[[Person, Bakery], None]
    most: int


FLOWS = (
    Flow(one_answer, 3),
    Flow(ten_in_a_row, 14),
    Flow(own_words, 4),
    Flow(an_option_is_missing, 3),
    Flow(later_from_the_list, 2),
    Flow(undo_before_it_is_sent, 3),
    Flow(another_answer_before_it_is_read, 5),
    Flow(what_became_of_it, 1),
)


@pytest.mark.parametrize("flow", FLOWS, ids=lambda flow: flow.does.__name__)
def test_a_flow_takes_no_more_presses_than_this(person: Person, bakery: Bakery, flow: Flow):
    flow.does(person, bakery)
    assert person.presses <= flow.most
