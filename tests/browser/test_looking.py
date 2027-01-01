"""A program that looks at a piece leaves it new to the person, and the person reading it does not."""

# Playwright is no dependency here, so its types are not either.
# pyrefly: ignore-errors[explicit-any]
from __future__ import annotations

import base64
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


def test_the_pictures_of_options_are_there_to_compare_on_a_round_and_alone(person: Person, bakery: Bakery):
    """A round loads them beside its buttons, and large ones get the card's width."""
    draw = """() => {
        const canvas = Object.assign(document.createElement('canvas'), { width: 900, height: 400 });
        const brush = canvas.getContext('2d');
        brush.fillStyle = '#121314';
        brush.fillRect(0, 0, 900, 400);
        return canvas.toDataURL().split(',')[1];
    }"""
    (bakery.repo / "docs/dark.png").write_bytes(base64.b64decode(person.page.evaluate(draw)))
    table = "|      | A | B |\n| --- | --- | --- |\n| Way | ![One](docs/dark.png) | ![Two](docs/dark.png) |\n\n"
    for number in (1, 2):
        file = bakery.repo / f"docs/decisions/{number}.md"
        text = file.read_text(encoding="utf-8").replace("Recommended:", table + "Recommended:")
        file.write_text(text.replace("topic:", "round: Ways to the mill\ntopic:"), encoding="utf-8")
    bakery.crowley("subjects")
    person.page.goto(bakery.address)
    person.sees("section.round .way img[data-ground]")
    person.until(lambda: person.page.locator("section.round .way img").first.bounding_box()["width"] > 700)
    person.click("section.round a.whole:has-text('by itself')")
    widths = "all => all.map(one => one.getBoundingClientRect().width)"
    cards = person.page.locator("section.question:not([hidden]) .options article")
    person.until(lambda: min(cards.evaluate_all(widths), default=0) > 700)


def test_the_page_brings_its_own_font(person: Person):
    """No computer has to have it installed, and the page's policy lets it in."""
    person.until(
        lambda: person.page.evaluate(
            "[...document.fonts].some(f => f.family.includes('Atkinson') && f.status === 'loaded')"
        )
    )
