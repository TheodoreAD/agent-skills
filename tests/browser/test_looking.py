"""A program that looks at a piece leaves it new to the person, and the person reading it does not."""

# Playwright is no dependency here, so its types are not either.
# pyrefly: ignore-errors[explicit-any]
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from .at_the_page import Bakery, Person, as_a_person


@pytest.mark.parametrize(
    ("persons_own", "query", "marked"),
    [(False, "", False), (True, "?look", False), (True, "", True)],
    ids=["driven", "look", "person"],
)
def test_only_the_person_starts_a_piece_and_opening_reads_none(
    browser: Any, bakery: Bakery, persons_own: bool, query: str, marked: bool
) -> None:
    bakery.piece("Two ways compared", "The second one has a bench.")
    bakery.crowley("open", "--no-browser")
    page = as_a_person(browser) if persons_own else browser.new_page()
    page.goto(f"{bakery.address}{query}#qr-1")
    page.locator("section.piece:not([hidden])").wait_for()
    page.wait_for_timeout(1000)
    page.close()

    opened = Path(bakery.env["XDG_STATE_HOME"]).glob("plan-conveyor/desk/*/opened/*.json")
    assert bool(list(opened)) is marked
    assert not list(Path(bakery.env["XDG_STATE_HOME"]).glob("plan-conveyor/desk/*/read/*"))  # that takes a press


def test_the_page_brings_its_own_font(person: Person):
    """No computer has to have it installed, and the page's policy lets it in."""
    person.until(
        lambda: person.page.evaluate(
            "[...document.fonts].some(f => f.family.includes('Atkinson') && f.status === 'loaded')"
        )
    )
