"""What Crowley's page works out without a page (`desk_logic.js`), asked of Node one call at a time."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

LOGIC = Path(__file__).parents[2] / "skills/plan-conveyor/scripts/desk_logic.js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="needs node")

ITEMS = [{"id": n, "sight": "/s-" in n} for n in ("b/1", "b/2", "b/3", "b/4", "b/s-1")]
STATUS = {
    "questions": {"b/1": "a", "b/2": "b", "b/3": "c"},
    "given": {"b/2": {"kind": "option"}},
    "later": ["b/3"],
    "sights": ["b/s-1"],
    "after": [{"id": "b/2", "state": "sent"}],
    "news": None,
}


def ask(expression: str) -> Any:  # pyrefly: ignore[explicit-any]
    code = f"const l = require({json.dumps(str(LOGIC))}); console.log(JSON.stringify({expression}) ?? 'null')"
    done = subprocess.run(
        [str(NODE), "-e", code], capture_output=True, text=True, encoding="utf-8", check=True, timeout=30
    )
    return json.loads(done.stdout)


def where(unsent: object, status: object) -> dict[str, list[str]]:
    return ask(f"l.places({json.dumps(ITEMS)}, {json.dumps(unsent)}, {json.dumps(status)})")


@needs_node
@pytest.mark.parametrize(
    ("search", "browser", "only_looks"),
    [
        ("", {"userAgent": "Chrome/140", "webdriver": False}, False),
        ("?lookout=1", {"userAgent": "Chrome/140"}, False),
        ("?look", {"userAgent": "Chrome/140"}, True),
        ("?a=1&look&b=2", {"userAgent": "Chrome/140"}, True),
        ("", {"userAgent": "Chrome/140", "webdriver": True}, True),
        ("", {"userAgent": "HeadlessChrome/140"}, True),
    ],
)
def test_a_program_or_a_look_is_not_the_person_reading(search: str, browser: dict[str, object], only_looks: bool):
    assert ask(f"l.looking({json.dumps(search)}, {json.dumps(browser)})") is only_looks


@needs_node
def test_each_thing_stands_in_one_place():
    """Question 4 is on the page and no longer known to the listener: a session took it."""
    found = where({}, STATUS)
    assert found == {"inbox": ["qb/1", "qb/s-1"], "outbox": ["ab/2"], "later": ["qb/3"], "archive": [], "reading": []}


@needs_node
def test_a_shown_thing_that_is_only_read_stands_in_reading():
    items = [{"id": "b/s-1", "sight": True, "kind": "read"}, {"id": "b/s-2", "sight": True, "kind": "keep"}]
    status = {**STATUS, "sights": ["b/s-1", "b/s-2"]}
    found = ask(f"l.places({json.dumps(items)}, {{}}, {json.dumps(status)})")
    assert (found["reading"], found["inbox"]) == (["qb/s-1"], ["qb/s-2"])


@needs_node
def test_a_piece_of_reading_stays_in_reading_whatever_was_said_on_it():
    items = [{"id": "b/r-1", "piece": True}]
    unsent = {"b/r-1": {"kind": "words"}}
    assert ask(f"l.places({json.dumps(items)}, {json.dumps(unsent)}, {json.dumps(STATUS)}).reading") == ["qb/r-1"]


@needs_node
def test_what_is_new_to_read_stands_before_every_label():
    rows = [{"key": "1", "labels": {"repo": "Mill"}}, {"key": "2", "labels": {}, "fresh": True}]
    found = ask(f"l.grouped({json.dumps(rows)}, 'repo').map((g) => [g.title, g.rows.map((r) => r.key).join('')])")
    assert found == [["unread", "2"], ["Mill", "1"]]


@needs_node
def test_a_press_moves_it_at_once_before_it_has_arrived():
    assert where({"b/1": {"kind": "option"}}, STATUS)["outbox"] == ["ab/2", "qb/1"]
    assert where({"b/1": {"kind": "later"}}, STATUS)["later"] == ["qb/1", "qb/3"]


@needs_node
@pytest.mark.parametrize(
    ("state", "place"),
    [
        ("sent", "outbox"),
        ("read", "outbox"),
        ("doing", "outbox"),
        ("loose", "outbox"),
        ("done", "archive"),
        ("question", "inbox"),
    ],
)
def test_where_an_answer_goes_from_state_to_state(state: str, place: str):
    found = where({}, {**STATUS, "after": [{"id": "b/2", "state": state}]})
    assert [name for name, ids in found.items() if "ab/2" in ids] == [place]


@needs_node
def test_the_news_come_first_until_they_are_seen():
    assert where({}, {**STATUS, "news": {"seen": False}})["inbox"][0] == "news"
    assert where({}, {**STATUS, "news": {"seen": True}})["archive"] == ["news"]


@needs_node
def test_what_holds_work_up_stands_before_every_label():
    rows = [
        {"key": "1", "labels": {"repo": "Bakery"}},
        {"key": "2", "labels": {}},
        {"key": "3", "labels": {"repo": "Mill"}, "blocks": True},
        {"key": "4", "labels": {"repo": "Mill"}},
        {"key": "5", "labels": {"repo": "Bakery"}},
        {"key": "6", "labels": {}, "first": True},
        {"key": "7", "labels": {"repo": "Mill"}, "loose": True},
    ]
    found = ask(f"l.grouped({json.dumps(rows)}, 'repo').map((g) => [g.title, g.rows.map((r) => r.key).join('')])")
    assert found == [
        ["", "6"],
        ["head-stopped", "3"],
        ["Bakery", "15"],
        ["Mill", "4"],
        ["none", "2"],
        ["state-loose", "7"],
    ]


@needs_node
@pytest.mark.parametrize(
    ("start", "opens"),
    [("a", "b"), ("c", "a"), ("gone", "a")],
    ids=["the next in the list", "round to the start", "the first, from one that has left the list"],
)
def test_what_opens_next(start: str, opens: str):
    assert ask(f"l.following(['a', 'b', 'c'], {json.dumps(start)})") == opens


@needs_node
@pytest.mark.parametrize(
    ("inbox", "written", "rows"),
    [
        (["q1", "q2", "q3"], "", ["g", "q1", "q2", "q3"]),
        (["q9", "q2", "q3"], "", ["q9", "g", "q2", "q3"]),
        (["q1"], "", ["q1"]),
        (["q1", "q2", "q3"], "1", ["q1", "g", "q2", "q3"]),
    ],
    ids=["before the first", "after what is not one of them", "one alone has no screen", "not where words stand"],
)
def test_the_screen_for_like_questions_stands_before_them(inbox: list[str], written: str, rows: list[str]):
    screens = [{"key": "g", "ids": ["1", "2", "3"]}]
    expression = f"l.gathered({json.dumps(inbox)}, {json.dumps(screens)}, (id) => id === {json.dumps(written)})"
    assert ask(expression) == rows


@needs_node
def test_a_round_keeps_a_question_that_has_words():
    screens = [{"key": "g", "ids": ["1", "2"], "round": True}]
    expression = f"l.gathered(['q1', 'q2'], {json.dumps(screens)}, () => true)"
    assert ask(expression) == ["g", "q1", "q2"]


@needs_node
def test_after_the_last_one_nothing_opens():
    assert ask("l.following(['a'], 'a')") == ""


@needs_node
@pytest.mark.parametrize(
    ("own", "times"),
    [((110, 60), 6), ((110, 200), 3), ((700, 400), 1), ((2000, 900), 1)],
    ids=["as wide as there is room", "as high as there is room", "less than twice", "larger than the room"],
)
def test_a_small_picture_is_drawn_at_a_whole_multiple(own: tuple[int, int], times: int):
    size = {"width": own[0], "height": own[1]}
    assert ask(f"l.timesOf({json.dumps(size)}, {{width: 700, height: 660}})") == times


@needs_node
def test_an_hour_belongs_to_a_part_of_its_day():
    said = ask("[0, 5, 6, 12, 17, 18, 23].map(l.partOf)")
    assert said == ["night", "night", "morning", "afternoon", "afternoon", "evening", "evening"]


@needs_node
def test_a_line_is_never_said_twice_in_a_row():
    assert ask('[0, 0.5, 0.99].map((chance) => l.lineOf(["a", "b"], "a", chance))') == ["b", "b", "b"]


@needs_node
@pytest.mark.parametrize("chart", ["one", "pick"])
def test_a_chart_has_no_dead_end_and_no_send_without_undo(chart: str):
    states: dict[str, dict[str, str]] = ask("l.CHARTS")[chart]
    first = next(iter(states))
    reached, new = {first}, [first]
    while new:
        targets = set(states[new.pop()].values())
        assert targets <= set(states), "a press leads to a state that is not there"
        new += targets - reached
        reached |= targets
    assert reached == set(states)
    assert states["sent"]["undo"], "what is sent can be taken back"
    assert [state for state, on in states.items() if not on] == ["read"]


@needs_node
def test_which_button_shows_is_read_from_the_chart():
    asked = "[l.can('one','open','send'), l.can('one','typed','send'), l.can('pick','empty','all')]"
    assert ask(asked) == [False, True, True]


def test_the_logic_touches_no_page():
    code = re.sub(r"//.*", "", LOGIC.read_text(encoding="utf-8"))
    assert not re.search(r"\b(document|window|fetch|location|localStorage|Date|setTimeout)\b", code)


@needs_node
def test_the_inbox_goes_by_kind_and_keeps_the_rows_of_one_label_together():
    kinds = ["keep", "keep", "start", "keep", "stopped", "keep"]
    repos = ["Mill", "Bakery", "Mill", "Mill", "Mill", "Bakery"]
    rows = [
        {"key": str(n), "kind": k, "labels": {"repo": r}} for n, (k, r) in enumerate(zip(kinds, repos, strict=True), 1)
    ]
    found = ask(f"l.grouped({json.dumps(rows)}, 'repo').map((g) => [g.title, g.rows.map((r) => r.key).join('')])")
    assert found == [["head-stopped", "5"], ["head-start", "3"], ["head-keep", "1426"]]
