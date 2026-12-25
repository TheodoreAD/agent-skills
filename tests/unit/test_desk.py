"""The desk, `skills/plan-conveyor/scripts/desk.py`: which open questions may be put to somebody."""

# The script is loaded by path, so every symbol it exposes is Any by construction.
# pyright: reportAny=false

import importlib.util
import json
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "plan-conveyor" / "scripts"
TODAY = "2026-12-25"


def _load(name: str):
    """A script by its path, after those it imports by name."""
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_load("plans")
decisions = _load("decisions")
desk = _load("desk")

GOOD = """\
---
short: Which oven bakes the bread?
undo: 'easy: Both ovens stay.'
will: Bread moves to the stone oven.
---

# The bread oven

## Asked

Which oven bakes the bread from now on?

## Options

- **A, The stone oven** (Stone): Slower, with a thicker crust.
- **B, The steel oven** (Steel): Faster, with a thin crust.

Recommended: A (sure). The crust is what people come for.

Without an answer: Both are used in turn.
"""
TASTE = GOOD.replace("Recommended: A (sure).", "Recommended: none (taste).")


@pytest.fixture
def shop(tmp_path: Path) -> Path:
    """A project folder with an empty ledger and one picture file."""
    (tmp_path / "ledger").mkdir()
    (tmp_path / "stone.png").write_bytes(b"not looked into")
    return tmp_path


def put(shop: Path, number: str, text: str) -> None:
    (shop / "ledger" / f"{number}.md").write_text(text, encoding="utf-8")


def laid_out(shop: Path, extras: Mapping[str, object] | None = None):
    given = desk.Extras()
    if extras is not None:
        file = shop / "extras.json"
        file.write_text(json.dumps({"schema": "desk/1", **extras}), encoding="utf-8")
        given = desk.read_extras(file, shop)
    return desk.lay_out(decisions.load(shop / "ledger", shop), given, TODAY)


def why_not(shop: Path, text: str, extras: Mapping[str, object] | None = None) -> list[str]:
    put(shop, "7", text)
    return [why for refused in laid_out(shop, extras).refused for why in refused.why]


def test_a_question_with_all_its_parts_is_shown(shop):
    assert why_not(shop, GOOD) == []
    assert [q.id for q in laid_out(shop).shown] == ["7"]


@pytest.mark.parametrize(
    ("was", "becomes", "why"),
    [
        ("short: Which oven bakes the bread?\n", "", "no short question"),
        ("the bread?\nundo", "the bread" + " now" * 12 + "?\nundo", "the question has 17 words, at most 15"),
        (": Faster, with a thin crust.", "", "option B does not say what sets it apart"),
        ("(Steel)", "(Stone)", "two options have the same label"),
        ("(Steel)", "(Not now)", "option B's label cannot be told from another answer"),
        ("A (sure). The crust is what people come for.", "A (sure).", "advice without a reason"),
        ("come for.", "come for. It is also cheaper.", "the reason is more than one sentence"),
        ("Without an answer: Both are used in turn.\n", "", "does not say what happens without an answer"),
        ("undo: 'easy: Both ovens stay.'\n", "", "does not say how hard it is to undo"),
        ("'easy: Both ovens stay.'", "hard", '"probably yes" on something hard to undo'),
        ("will: Bread moves to the stone oven.\n", "", '"probably yes" without what will happen'),
    ],
    ids=lambda value: value[:24] if isinstance(value, str) else None,
)
def test_what_keeps_a_question_from_being_shown(shop, was, becomes, why):
    assert GOOD.count(was) == 1
    assert why_not(shop, GOOD.replace(was, becomes)) == [why]


def test_what_holds_work_up_comes_first_then_taste_then_by_number(shop):
    put(shop, "2", GOOD)
    put(shop, "10", GOOD)
    put(shop, "11", TASTE)
    put(shop, "12", GOOD.replace("will:", "blocks: work (No bread is baked until then.)\nwill:"))
    shown = laid_out(shop).shown
    assert [(q.id, q.heap) for q in shown] == [("12", "blocks"), ("11", "eye"), ("2", "yes"), ("10", "yes")]


def test_a_question_put_off_to_a_day_comes_back_on_that_day(shop):
    for number, until in (("1", "2026-12-25"), ("2", "2026-12-26"), ("3", "the oven is mended")):
        put(shop, number, GOOD.replace("will:", f"put-off: {until}\nwill:"))
    found = laid_out(shop)
    assert [q.id for q in found.shown] == ["1"]
    assert [q.id for q in found.later] == ["2", "3"]


def test_an_answered_question_is_not_on_the_desk(shop):
    put(shop, "7", GOOD + "\n## Answered 2026-12-24 by the user: A\n\n> stone\n")
    found = laid_out(shop)
    assert (found.shown, found.refused, found.later) == ((), (), ())


STONE = {"pictures": {"stone": {"file": "stone.png", "alt": "A loaf with a thick crust"}}}


def test_a_look_needs_a_picture_in_sight(shop):
    one_step_down = {**STONE, "questions": {"7": {"look": True, "figures": ["stone"]}}}
    assert why_not(shop, GOOD, one_step_down) == ["about a look, with no picture"]
    beside_an_option = {**STONE, "questions": {"7": {"look": True, "options": {"A": {"picture": "stone"}}}}}
    assert why_not(shop, GOOD, beside_an_option) == []


def test_a_record_can_show_files_of_its_repo_without_extras(shop):
    row = "\n|  | A | B |\n| --- | --- | --- |\n| The loaf | ![A thick crust](stone.png) | {} |\n\nRecommended"
    look = {"questions": {"7": {"look": True}}}
    assert why_not(shop, GOOD.replace("\nRecommended", row.format("none yet")), look) == []
    (question,) = laid_out(shop).shown
    assert question.beside_options() == ["stone.png", ""]
    (shop.parent / "outside.png").write_bytes(b"")
    assert why_not(shop, GOOD.replace("\nRecommended", row.format("![x](../outside.png)"))) == [
        "no such picture, in the extras or as a file of the repo: ../outside.png"
    ]


def test_extras_that_point_at_nothing_are_named(shop):
    extras = {
        "pictures": {"stone": {"file": "gone.png"}},
        "questions": {"7": {"show": ["stone", "steel"], "options": {"C": {}}}, "99": {}},
    }
    assert why_not(shop, GOOD, extras) == [
        "the extras name option C, which is not there",
        "no such picture, in the extras or as a file of the repo: steel",
        "picture 'stone' has no alt text",
        f"{(shop / 'gone.png').resolve()} is not there",
    ]
    assert laid_out(shop, extras).faults == ("the extras name 99, which has no record",)


@pytest.mark.parametrize(
    ("extras", "said"),
    [
        ({"pictures": {"x": {"file": "../secret.png", "alt": "x"}}}, "is outside"),
        ({"questions": {"7": {"show": "stone"}}}, "is no list"),
        ({"pictures": {"x": {"alt": "x"}}}, "not in the form"),
        ({"schema": "desk/9"}, "does not say"),
    ],
)
def test_extras_in_the_wrong_form_are_refused(shop, extras, said):
    with pytest.raises(decisions.DecisionError, match=said):
        laid_out(shop, extras)


def test_check_says_it_and_exits_1_while_one_cannot_be_shown(shop, capsys):
    put(shop, "7", GOOD)
    assert desk.main(["check", "--dir", str(shop / "ledger")]) == 0
    put(shop, "8", GOOD.replace("short: Which oven bakes the bread?\n", ""))
    put(shop, "9", GOOD.replace(": Faster, with a thin crust.", ""))
    assert desk.main(["check", "--dir", str(shop / "ledger")]) == 1
    assert capsys.readouterr().out.splitlines()[-4:] == [
        "7     probably yes: Which oven bakes the bread?",
        "9     NOT SHOWN: option B does not say what sets it apart",
        "NOT SHOWN, no short question yet (--json has every reason): 8",
        "1 can be shown, 2 cannot, 0 put off or waiting",
    ]
