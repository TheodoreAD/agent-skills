"""Since you left, `skills/plan-conveyor/scripts/desk_news.py`: made from records, there after hours, gone once seen."""

from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills/plan-conveyor/scripts"
HOUR = 3600.0
LEFT = 1_800_000_000.0  # when the person gave their last answer
BACK = LEFT + 9 * HOUR


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


for _name in ("plans", "desk_state"):
    _load(_name)
news = _load("desk_news")


def stamp(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).isoformat()


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    (tmp_path / "plans/_unscoped").mkdir(parents=True)
    return tmp_path / "plans"


def asks(store: Path, *lines: Mapping[str, object]) -> None:
    text = "".join(json.dumps(line) + "\n" for line in lines)
    (store / news.REQUESTS).write_text(text, encoding="utf-8")


def works(store: Path, name: str, closed: float = 0.0, left: int = 0) -> None:
    folder = store.parent / "state/parallel-agents-taudelta/sessions"
    folder.mkdir(parents=True, exist_ok=True)
    record = {"name": name, "started": stamp(LEFT), "state": "closed" if closed else "open", "left": "worktree removed"}
    record |= {"open_items": ["x"] * left}
    (folder / f"{name}.json").write_text(
        json.dumps({**record, "closed": stamp(closed) if closed else None}), encoding="utf-8"
    )


def signs(told: dict[str, list[dict[str, str]]]) -> list[tuple[str, str]]:
    return [(line["title"], line["sign"]) for line in told["lines"]]


def test_what_was_asked_for_is_told_by_how_its_sessions_stand(store: Path):
    jobs: dict[str, list[str]] = {"a tram": ["rails"], "an icon": ["icon"], "a well": [], "a mill": ["mill"]}
    asks(store, *({"id": asked, "at": stamp(LEFT), "asked": asked, "jobs": on} for asked, on in jobs.items()))
    works(store, "rails")
    works(store, "icon", closed=LEFT + HOUR, left=2)
    works(store, "mill", closed=LEFT - HOUR)
    told = news.tell(LEFT, store, [], BACK)
    kinds = [("an icon", "state-done"), ("a tram", "state-doing"), ("a well", "idle"), ("a mill", "state-done")]
    assert signs(told) == kinds
    assert [line["at"] for line in told["lines"]] == [LEFT + HOUR, LEFT, LEFT, LEFT - HOUR]
    assert [line["new"] for line in told["lines"]] == [True, False, False, False]
    assert "2 things left open" in told["lines"][0]["said"]


def test_a_request_that_is_said_to_be_done_is_done_though_its_session_works_on(store: Path):
    works(store, "office")
    asks(
        store,
        {"id": "1", "at": stamp(LEFT - HOUR), "asked": "a tram", "jobs": ["office"]},
        {"id": "2", "at": stamp(LEFT - HOUR), "asked": "a well", "jobs": ["office"]},
        {"id": "3", "at": stamp(LEFT - HOUR), "asked": "a mill", "jobs": ["office"]},
        {"id": "4", "at": stamp(LEFT - HOUR), "asked": "a gate", "jobs": ["office"]},
        {"id": "1", "done": stamp(LEFT + HOUR)},
        {"id": "2", "done": stamp(LEFT + 2 * HOUR), "said": "It holds water."},
        {"id": "3", "done": stamp(LEFT - HOUR / 2)},
        {"id": "4", "done": stamp(LEFT + HOUR)},
        {"id": "4", "jobs": ["smith"]},
    )
    told = news.tell(LEFT, store, [], BACK)
    assert [(line["title"], line["said"]) for line in told["lines"]] == [
        ("a well", "It holds water."),
        ("a tram", "Done."),
        ("a mill", "Done."),
        ("a gate", ""),
    ]


def test_a_job_without_a_record_is_not_called_nobody(store: Path):
    asks(store, {"id": "1", "at": stamp(LEFT), "asked": "a tram", "jobs": ["subagent"]})
    [line] = news.tell(LEFT, store, [], BACK)["lines"]
    assert (line["sign"], line["said"]) == ("state-doing", "")


def test_a_line_gives_a_short_title_what_is_being_done_and_what_is_in_the_way(store: Path):
    works(store, "rails")
    first = {"id": "1", "at": stamp(LEFT), "asked": "i want a tram, a long one", "jobs": ["rails"], "short": "A tram"}
    asks(store, first)
    [line] = news.tell(LEFT, store, [], BACK)["lines"]
    assert (line["title"], line["words"], line["said"]) == ("A tram", "i want a tram, a long one", "")
    asks(store, first, {"id": "1", "trouble": "No steel."})
    [line] = news.tell(LEFT, store, [], BACK)["lines"]
    assert (line["sign"], line["said"]) == ("trouble", "No steel.")
    asks(store, first, {"id": "1", "trouble": "No steel."}, {"id": "1", "doing": "The rails are laid."})
    [line] = news.tell(LEFT, store, [], BACK)["lines"]
    assert (line["sign"], line["said"]) == ("state-doing", "The rails are laid.")


def test_what_waits_its_turn_is_not_in_trouble(store: Path):
    works(store, "rails")
    first = {"id": "1", "at": stamp(LEFT), "asked": "a tram", "jobs": ["rails"], "trouble": "No steel."}
    asks(store, first, {"id": "1", "waits": "After the bridge."}, {"id": "1", "short": "A tram"})
    [line] = news.tell(LEFT, store, [], BACK)["lines"]
    assert (line["sign"], line["said"]) == ("idle", "After the bridge.")
    asks(store, first, {"id": "1", "waits": "After the bridge."}, {"id": "1", "doing": "The rails are laid."})
    [line] = news.tell(LEFT, store, [], BACK)["lines"]
    assert (line["sign"], line["said"]) == ("state-doing", "The rails are laid.")


def test_it_goes_back_a_day_and_marks_what_is_new(store: Path):
    done = {"early": LEFT - 2 * HOUR, "late": LEFT + HOUR, "last week": LEFT - 100 * HOUR}
    asks(
        store,
        *({"id": n, "at": stamp(at), "asked": n} for n, at in done.items()),
        *({"id": n, "done": stamp(at)} for n, at in done.items()),
    )
    told = news.tell(LEFT, store, [], BACK)
    assert [(line["title"], line["new"]) for line in told["lines"]] == [("late", True), ("early", False)]
    news.seen()
    # What comes after that is told at once to whoever looks, though it is no reason to come back.
    asks(store, {"id": "now", "at": stamp(BACK), "asked": "now"}, {"id": "now", "done": stamp(BACK + 120)})
    told = news.tell(BACK, store, [], BACK + 180)
    assert (told["seen"], [(line["title"], line["new"]) for line in told["lines"]]) == (True, [("now", True)])


def test_answers_and_requests_stand_in_one_order_the_newest_first(store: Path):
    asks(
        store,
        *({"id": f"{i}", "at": stamp(LEFT), "asked": f"tram {i}", "done": stamp(LEFT)} for i in (1, 2)),
        {"id": "1", "done": stamp(LEFT + HOUR)},
        {"id": "2", "done": stamp(LEFT + 3 * HOUR)},
    )
    reply = {"at": stamp(LEFT + 2 * HOUR), "doing": "The oven stands.", "understood": ""}
    after = [{"id": "b/1", "short": "Which oven?", "state": "done", "reply": reply}]
    told = news.tell(LEFT, store, after, BACK)
    assert [line["title"] for line in told["lines"]] == ["tram 2", "Which oven?", "tram 1"]


def test_a_later_line_adds_sessions_and_a_broken_one_is_passed_over(store: Path):
    asks(store, {"id": "1", "asked": "a tram", "jobs": ["rails"]}, {"id": "1", "jobs": ["stops"]})
    with (store / news.REQUESTS).open("a", encoding="utf-8", newline="\n") as file:
        file.write('{"id": "2", "ask\n[1]\n')
    [asked] = news.requests(store)
    assert asked.jobs == ("rails", "stops")
    assert news.request_of([asked], "stops") == "a tram"
    assert news.request_of([asked], "") == ""


def test_it_comes_after_three_hours_and_stays_until_it_is_seen(store: Path):
    asks(store, {"id": "1", "asked": "a tram", "jobs": []})
    assert news.tell(LEFT, store, [], LEFT + 2 * HOUR) == {}
    assert news.tell(LEFT, store, [], BACK)["seen"] is False
    # An answer given meanwhile does not take it away.
    assert news.tell(BACK, store, [], BACK + 60)["from"] == LEFT
    news.seen()
    assert news.tell(BACK, store, [], BACK + 120)["seen"] is True
    # The next absence counts from there.
    assert news.tell(BACK, store, [], BACK + 5 * HOUR)["from"] == BACK + 60


def test_an_answer_that_was_carried_out_is_told_with_the_way_to_it(store: Path):
    reply = {"at": stamp(LEFT + HOUR), "doing": "The oven stands.", "understood": ""}
    after = [
        {"id": "b/1", "short": "Which oven?", "state": "done", "reply": reply},
        {"id": "b/2", "short": "Which flour?", "state": "doing", "reply": reply},
        {"id": "b/3", "short": "Which salt?", "state": "done", "reply": {**reply, "at": stamp(LEFT - 24 * HOUR)}},
    ]
    [line] = news.tell(LEFT, store, after, BACK)["lines"]
    assert (line["title"], line["said"], line["go"]) == ("Which oven?", "The oven stands.", "ab/1")
    assert line["sign"] == "carried"


def test_with_nothing_to_tell_there_is_no_such_item(store: Path):
    assert news.tell(LEFT, store, [], BACK) == {}
    assert news.tell(LEFT, None, [], BACK) == {}
    assert news.tell(0.0, store, [], BACK) == {}
