"""The desk, `skills/plan-conveyor/scripts/desk.py`: which open questions may be put to somebody."""

import html
import http.client
import importlib.util
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import zlib
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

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
state = _load("desk_state")
desk_ground = _load("desk_ground")
desk_news = _load("desk_news")
desk_reading = _load("desk_reading")
_load("desk_branch")
_load("desk_done")
_load("desk_notes")
questions = _load("desk_questions")
desk_screens = _load("desk_screens")
desk_words = _load("desk_words")
desk = _load("desk")
desk_voice = _load("desk_voice")
desk_page = _load("desk_page")
desk_listen = _load("desk_listen")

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


def png(*rows: bytes, colour: int = 0, extra: tuple[bytes, bytes] = (b"", b""), interlaced: int = 0) -> bytes:
    """A PNG from its rows as they are stored, each with its filter first; 8 bits for each value."""

    def part(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    width = (len(rows[0]) - 1) // desk_ground.CHANNELS[colour]
    head = struct.pack(">IIBBBBB", width, len(rows), 8, colour, 0, 0, interlaced)
    palette = b"".join(part(kind, data) for kind, data in zip((b"PLTE", b"tRNS"), extra, strict=True) if data)
    body = part(b"IHDR", head) + palette + part(b"IDAT", zlib.compress(b"".join(rows))) + part(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + body


def plain(shade: int) -> bytes:
    return png(*[bytes([0]) + bytes([shade] * 8)] * 8)


OVENS = {"A": plain(30), "B": plain(40)}


@pytest.fixture
def shop(tmp_path: Path) -> Path:
    """A project folder with an empty ledger and one picture file."""
    (tmp_path / "ledger").mkdir()
    (tmp_path / "stone.png").write_bytes(b"not looked into")
    return tmp_path


def put(shop: Path, number: str, text: str) -> None:
    (shop / "ledger" / f"{number}.md").write_text(text, encoding="utf-8")


def laid_out(shop: Path, extras: Mapping[str, object] | None = None):
    given = questions.Extras()
    if extras is not None:
        file = shop / "extras.json"
        file.write_text(json.dumps({"schema": "desk/1", **extras}), encoding="utf-8")
        given = questions.read_extras(file, shop)
    return questions.lay_out(decisions.load(shop / "ledger", shop), given, TODAY)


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
    (subject,) = laid_out(shop).subjects
    assert [(q.id, q.heap) for q in subject.questions] == [("12", "blocks"), ("11", "eye"), ("2", "yes"), ("10", "yes")]


def test_a_question_put_off_to_a_day_comes_back_on_that_day(shop):
    for number, until in (("1", "2026-12-25"), ("2", "2026-12-26"), ("3", "the oven is mended")):
        put(shop, number, GOOD.replace("will:", f"put-off: {until}\nwill:"))
    found = laid_out(shop)
    assert [q.id for q in found.shown] == ["1"]
    assert [q.id for q in found.later] == ["2", "3"]


def test_an_answered_question_is_not_on_the_desk(shop):
    put(shop, "7", GOOD + "\n## Answered 2026-12-24 by the user: A\n\n> stone\n")
    found = laid_out(shop)
    assert (found.subjects, found.refused) == ((), ())


def about(topic: str, **front: str) -> str:
    """The good question under a subject, with more in its frontmatter."""
    lines = "".join(f"{key.replace('_', '-')}: {value}\n" for key, value in front.items())
    return GOOD.replace("will:", f"topic: {topic}\n{lines}will:")


def test_subjects_come_whole_and_what_holds_work_up_first(shop):
    put(shop, "1", about("flour"))
    put(shop, "2", about("ovens"))
    put(shop, "3", about("flour"))
    put(shop, "4", about("yeast", blocks="work (No dough is made until then.)"))
    put(shop, "5", about("ovens", put_off="the oven is mended"))
    put(shop, "6", GOOD)
    (shop / "ledger" / "ovens.md").write_text("# The two ovens\n\nOne is stone, one is steel.\n", encoding="utf-8")
    found = laid_out(shop).subjects
    assert [(s.title, [q.id for q in s.questions], [q.id for q in s.later]) for s in found] == [
        ("Yeast", ["4"], []),
        ("Flour", ["1", "3"], []),
        ("The two ovens", ["2"], ["5"]),
        ("No subject", ["6"], []),
    ]
    assert [s.intro for s in found] == ["", "", "One is stone, one is steel.", ""]


def test_a_project_can_say_which_subject_comes_first(shop):
    for number, topic in (("1", "flour"), ("2", "ovens"), ("3", "yeast"), ("4", "apples")):
        put(shop, number, about(topic))
        put(shop, f"1{number}", about(topic))
    put(shop, "5", about("zest", blocks="work (No cake until then.)"))
    (shop / "ledger" / "ovens.md").write_text("---\norder: 2\n---\n\n# Ovens\n", encoding="utf-8")
    first = {"subjects": {"yeast": {"title": "Yeast", "order": 1}}}
    assert [s.title for s in laid_out(shop, first).subjects] == ["Zest", "Yeast", "Ovens", "Apples", "Flour"]


def test_a_question_comes_after_the_one_it_rests_on(shop):
    put(shop, "1", about("ovens", depends_on="3"))
    put(shop, "2", about("ovens", depends_on="1", blocks="work (No bread until then.)"))
    put(shop, "3", about("ovens"))
    put(shop, "4", about("ovens", depends_on="5"))
    put(shop, "5", about("ovens", depends_on="4"))
    (subject,) = laid_out(shop).subjects
    assert [q.id for q in subject.questions] == ["3", "1", "2", "4", "5"]


LOOK = """\
---
short: What do you see in this loaf?
topic: ovens
---

# The first loaf

## Asked

Look at the loaf and say what you see.

![A loaf with a dark crust](stone.png)

## Options

Without an answer: The next one is baked the same way.
"""


def test_a_question_may_only_ask_what_one_sees(shop):
    assert why_not(shop, LOOK) == []
    (question,) = laid_out(shop).shown
    assert (question.heap, question.in_sight()) == ("eye", ["stone.png"])
    without = LOOK.replace("![A loaf with a dark crust](stone.png)\n\n", "")
    assert "no options, and no picture to look at" in why_not(shop, without)


def test_not_now_wakes_when_the_question_is_reworded(shop):
    put(shop, "7", GOOD)
    ledger = decisions.load(shop / "ledger", shop)
    mark = decisions.fingerprint(ledger, ledger.by_id["7"])
    put(shop, "7", GOOD.replace("will:", f"put-off: unchanged {mark}\nwill:"))
    assert [q.id for q in laid_out(shop).later] == ["7"]
    put(shop, "7", GOOD.replace("will:", f"put-off: unchanged {mark}\nwill:").replace("bakes the bread?", "is hotter?"))
    assert [q.id for q in laid_out(shop).shown] == ["7"]


def test_what_is_old_or_too_much_is_noted_and_still_shown(shop):
    (shop / "plans").mkdir()
    (shop / "plans" / "bread.md").write_text("---\nstatus: landed\n---\n\n# Bread\n", encoding="utf-8")
    for number in range(1, 9):
        put(shop, str(number), about("ovens"))
    put(shop, "9", about("flour", asked="2026-12-10", blocks="plans/bread.md (The bread.)"))
    put(shop, "10", about("flour", asked="2026-12-11"))
    found = laid_out(shop)
    assert len(found.shown) == 10
    assert found.notes == (
        "ovens has 8 open questions: decide the small ones yourself, or split it",
        "9 was asked 15 days ago: does the work still need it?",
        "9 holds up plans/bread.md, which is landed",
    )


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
    assert capsys.readouterr().out.splitlines()[-6:] == [
        "No subject: 1, about 1 min",
        "  7     probably yes: Which oven bakes the bread?",
        "9     NOT SHOWN: option B does not say what sets it apart",
        "NOT SHOWN, no short question yet (--json has every reason): 8",
        "NOTE without a subject: 7, 8, 9",
        "1 can be shown, 2 cannot, 0 put off or waiting",
    ]


# ---------------------------------------------------------------- what a sidebar reads


def git(folder: Path, *args: str) -> None:
    who = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
    subprocess.run(["git", *who, *args], cwd=folder, check=True, capture_output=True)


@pytest.fixture
def bakery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repo under a personal root, on a computer of its own: state, config and projects are all in `tmp_path`."""
    projects = tmp_path / "projects"
    config = tmp_path / "config.toml"
    config.write_text(
        f'projects_root = "{projects.as_posix()}"\nstore = "{(tmp_path / "plans").as_posix()}"\n'
        'activities = ["public", "contractor"]\n\n[activity]\nmine = "public"\nclient = "contractor"\n\n'
        '[roots]\nmine = "repo"\nclient = "repo"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("PLAN_CONVEYOR_CONFIG", str(config))
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    monkeypatch.setenv("PLANS_HOME", str(tmp_path / "plans"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    return _new_repo(projects / "mine" / "bakery")


def _new_repo(repo: Path) -> Path:
    (repo / "docs" / "decisions").mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    (repo / "docs" / "decisions" / "1.md").write_text(about("ovens", asked_by="ovens-job"), encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "start")
    return repo


def test_one_reading_of_a_desk_asks_git_each_thing_about_a_repo_once(bakery: Path, monkeypatch: pytest.MonkeyPatch):
    """An open page has this run every half minute for every desk: 64 git processes each, once."""
    git(bakery, "worktree", "add", "-q", str(bakery / ".claude/worktrees/oven"))
    assert desk.main(["subjects", "--path", str(bakery)]) == 0
    asked: list[tuple[str, str]] = []
    run = subprocess.run

    def seen(args: list[str], *rest: Any, **options: Any) -> Any:  # pyrefly: ignore[explicit-any] - run's own
        if args[0] == "git" and any(tuple(args[1 : 1 + len(one)]) == one for one in desk.plans.REMEMBERED):
            asked.append((" ".join(args[1:]), str(options.get("cwd"))))
        return run(args, *rest, **options)

    monkeypatch.setattr(desk.plans.subprocess, "run", seen)
    assert desk.main(["subjects", "--path", str(bakery)]) == 0
    assert asked
    assert sorted(asked) == sorted(set(asked))


def files_of(repo: Path) -> tuple[dict[str, object], dict[str, object]]:
    home = desk_screens.project_of(repo).home
    return tuple(json.loads((home / name).read_text(encoding="utf-8")) for name in ("desk.json", "waiting.json"))


def test_subjects_says_what_waits_and_writes_it_down(bakery: Path, capsys: pytest.CaptureFixture[str]):
    blocked = about("ovens", blocks="work (No bread is baked until then.)")
    (bakery / "docs/decisions/2.md").write_text(blocked, encoding="utf-8")
    assert desk.main(["subjects", "--path", str(bakery), "--json"]) == 0

    about_it, waits = files_of(bakery)
    assert json.loads(capsys.readouterr().out) == waits
    assert (about_it["repo"], about_it["title"], about_it["private"]) == (str(bakery), "bakery", False)
    assert about_it["run"] == [sys.executable, str(SCRIPTS / "crowley.py")]
    assert waits["subjects"] == [
        {
            "topic": "ovens",
            "title": "Ovens",
            "questions": 2,
            "blocking": 1,
            "holds_up": ["No bread is baked until then."],
            "minutes": 1,
            "put_off": 0,
            "sessions": ["ovens-job"],
            "last": {},
        }
    ]


LIKE: dict[str, object] = {
    "options": [{"picture": "", "say": ""}, {"picture": "", "say": ""}],
    "advice": {"option": "A", "sure": "sure"},
    "undo": {"how": "easy"},
    **{name: [] for name in ("show", "compare", "figures", "explains", "switch", "rows", "tables", "said_before")},
}


@pytest.mark.parametrize(
    ("other", "why"),
    [
        ({}, ""),
        ({"options": []}, "no options"),
        ({"undo": {"how": "hard"}}, "hard to undo"),
        ({"advice": {"option": "", "sure": "taste"}}, "no advice"),
        ({"advice": {"option": "A", "sure": "leaning"}}, ""),
        ({"options": [{"picture": "loaf", "say": ""}]}, "a picture"),
        ({"compare": [{}]}, "a picture"),
        ({"rows": [{}]}, "a table"),
        ({"options": [{"picture": "", "say": "Which one?"}]}, "needs words"),
        ({"said_before": [{}]}, "it came back"),
    ],
)
def test_what_can_be_answered_from_one_line(other: dict[str, object], why: str):
    assert desk_screens.unlike(LIKE | other) == why


@pytest.mark.parametrize(("count", "together"), [(3, ["1", "2", "3"]), (2, [])], ids=["three", "two are too few"])
def test_like_questions_of_one_subject_go_together(bakery: Path, count: int, together: list[str]):
    for number in range(1, count + 1):
        text = about("ovens").replace("(sure)", "(leaning)" if number == 2 else "(sure)")
        (bakery / f"docs/decisions/{number}.md").write_text(text, encoding="utf-8")
    assert desk.main(["subjects", "--path", str(bakery)]) == 0
    home = desk_screens.project_of(bakery).home
    drawn = json.loads((home / "screens.json").read_text(encoding="utf-8"))
    assert [subject["together"] for subject in drawn["subjects"]] == [together]
    if together:
        lines = desk_page._together_screen(drawn, drawn["subjects"][0]).split("<li ")[1:]
        assert ["Unsure" in line for line in lines] == [False, True, False]
        assert 'data-option="A" data-said="Stone" aria-pressed="true"' in lines[1]


def screens_of(repo: Path):
    assert desk.main(["subjects", "--path", str(repo)]) == 0
    home = desk_screens.project_of(repo).home
    return json.loads((home / "screens.json").read_text(encoding="utf-8"))


def test_the_questions_of_a_round_share_one_screen_whatever_they_are(bakery: Path):
    """Over two subjects, one of them hard to undo and one a matter of taste; nothing is picked on it."""
    hard = about("ovens", round="This week").replace("'easy: Both ovens stay.'", "'hard: The oven is sold.'")
    hard = hard.replace("Recommended: A (sure).", "Recommended: none (taste).")
    for number, text in enumerate((about("ovens", round="This week"), hard, about("flour", round="this week")), 1):
        (bakery / f"docs/decisions/{number}.md").write_text(text, encoding="utf-8")
    drawn = screens_of(bakery)
    assert drawn["rounds"] == [{"key": "round-this-week", "title": "This week", "questions": ["1", "2", "3"]}]
    assert [subject["together"] for subject in drawn["subjects"]] == [[]] * len(drawn["subjects"])
    [screen] = desk_page.together(drawn)
    assert (screen["title"], screen["round"], len(screen["ids"])) == ("This week", True, 3)
    page = desk_page._round_screen(drawn, drawn["rounds"][0])
    assert page.count("<li ") == 3
    assert "aria-pressed=true" not in page
    assert "The oven is sold." in page


def pictured(repo: Path, width: int, height: int = 8, **front: str) -> None:
    """Question 1 with a picture for each option, `width` points wide, and one thing to know with its own."""
    for name, shade in (("stone", 30), ("steel", 40), ("crust", 50)):
        (repo / f"docs/{name}.png").write_bytes(png(*[bytes([0]) + bytes([shade] * width)] * height))
    table = "|      | A | B |\n| --- | --- | --- |\n| Oven | ![Stone](docs/stone.png) | ![Steel](docs/steel.png) |\n\n"
    text = about("ovens", **front).replace("Recommended:", table + "Recommended:")
    text = text.replace("## Options", "### The crust\n\nIt is thick.\n\n![Crust](docs/crust.png)\n\n## Options")
    (repo / "docs/decisions/1.md").write_text(text, encoding="utf-8")


def test_a_round_shows_the_picture_of_each_option_with_its_button(bakery: Path):
    pictured(bakery, 700, round="This week")
    (bakery / "docs/decisions/2.md").write_text(about("ovens", round="This week"), encoding="utf-8")
    drawn = screens_of(bakery)
    first, second = desk_page._round_screen(drawn, drawn["rounds"][0]).split("<li ")[1:]
    ways = first.split("<div class=way>")
    assert ['alt="Stone"' in ways[1], 'alt="Steel"' in ways[2]] == [True, True]
    assert "class='ways pictured stacked'" in first
    assert "<img " not in second


@pytest.mark.parametrize(
    ("width", "height", "kind"),
    [(700, 8, "options stacked"), (700, 900, "options pairs"), (64, 8, "options")],
    ids=["a wide screen", "an upright one", "a sprite"],
)
def test_large_pictures_of_options_take_the_cards_width_and_more_comes_after(
    bakery: Path, width: int, height: int, kind: str
):
    pictured(bakery, width, height)
    drawn = screens_of(bakery)
    page = desk_page.question_screen(drawn, drawn["subjects"][0], drawn["questions"]["1"])
    assert f"class='{kind}'" in page
    assert page.index('alt="Stone"') < page.index('alt="Crust"')


@pytest.mark.parametrize(
    "front",
    [{"blocks": "work (No bread is baked until then.)"}, {"new": "The oven has cracked."}],
    ids=["holds work up", "came back"],
)
def test_what_is_asked_by_itself_is_in_no_round(bakery: Path, front: dict[str, str]):
    for number, extra in enumerate(({}, {}, front), 1):
        text = about("ovens", round="This week", **extra)
        (bakery / f"docs/decisions/{number}.md").write_text(text, encoding="utf-8")
    assert screens_of(bakery)["rounds"][0]["questions"] == ["1", "2"]


def test_a_sixth_question_of_a_round_is_not_shown(bakery: Path):
    for number in range(1, 7):
        (bakery / f"docs/decisions/{number}.md").write_text(about("ovens", round="This week"), encoding="utf-8")
    drawn = screens_of(bakery)
    assert drawn["rounds"][0]["questions"] == ["1", "2", "3", "4", "5"]
    assert list(drawn["refused"]) == ["6"]


def test_new_refuses_the_sixth_question_of_a_round(bakery: Path, capsys: pytest.CaptureFixture[str]):
    ask = ["new", "Which oven?", "--ask", "Which one?", "--round", "This week", "--anyway", "--path", str(bakery)]
    for _ in range(5):
        decisions.main(ask)
    capsys.readouterr()
    assert decisions.main(ask) != 0
    assert "is full, 5 at most: 2, 3, 4, 5, 6" in capsys.readouterr().err
    assert not (bakery / "docs/decisions/7.md").exists()
    assert decisions.main(["set", "1", "--round", "this week", "--path", str(bakery)]) != 0
    assert decisions.main(["set", "2", "--blocks", "work", "--path", str(bakery)]) != 0


def test_a_long_title_is_cut_at_a_word():
    assert desk_screens._shorter("Ovens") == "Ovens"
    assert desk_screens._shorter("Which ovens the new bakery gets") == "Which ovens the new…"
    assert len(desk_screens._shorter("x" * 60)) == 24


@pytest.fixture
def office(bakery: Path) -> Path:
    """The plans store of the bakery's computer, with one card in it."""
    store = bakery.parents[2] / "plans"
    (store / "_unscoped").mkdir(parents=True)
    git(store, "init", "-q", "-b", "main")
    options = ("--choice", "A: Done | It is done. | Done", "--choice", "B: Drop it | Nobody needs it. | Drop it")
    why = ("--recommend", "A: The sign has to hang.", "--sure", "leaning", "--otherwise", "It hangs crooked.")
    asked = ("--ask", "Has the shop sign been hung?", "--short", "Is the sign up?", "--topic", "only-you")
    linked = ("--evidence", "/bakery-1a2b3c/#q1 (Which oven bakes the bread?)", "--undo", "easy: It can hang again.")
    then = ("--will", "It leaves the list.", "--path", str(store))
    assert decisions.main(["new", "The shop sign", *asked, *options, *why, *linked, *then]) == 0
    return store


def test_the_plans_store_has_a_desk_of_its_own(bakery: Path, office: Path, capsys: pytest.CaptureFixture[str]):
    path = office / "_unscoped/decisions/1.md"
    assert path.is_file()
    capsys.readouterr()
    assert desk.main(["check", "--path", str(office)]) == 0
    assert "1 can be shown, 0 cannot" in capsys.readouterr().out
    assert [fault.what for fault in decisions.load(path.parent, office).faults] == []

    assert give(office, "1", capsys, kind="option", option="A")[0] == 0
    assert take(office / "_unscoped") == 0
    assert "plans.py commit" in capsys.readouterr().out
    assert desk.main(["say", "1", "--state", "done", "--path", str(office)]) == 0
    record = decisions.load(path.parent, office).by_id["1"]
    assert record.answers[-1].option == "A"
    assert on_desk(bakery)[1].taken("1") is None


def test_an_answer_is_kept_on_a_desk_that_an_older_version_wrote(bakery: Path):
    drawn, store = on_desk(bakery)
    del drawn["first"]
    desk.keep_answer(store.home, state.Given("1", "option", "A", to=drawn["questions"]["1"]["to"]), drawn)
    assert store.untaken()["1"].option == "A"
    assert files_of(bakery)[1]["first"] is False


def test_the_head_office_stands_first(bakery: Path, office: Path, capsys: pytest.CaptureFixture[str]):
    import desk_page  # noqa: PLC0415 - as the scripts do

    blocked = about("ovens", blocks="work (No bread is baked until then.)")
    (bakery / "docs/decisions/1.md").write_text(blocked, encoding="utf-8")
    listed = [desk_screens.refresh(repo) for repo in (bakery, office)]
    assert [desk_of["private"] for desk_of in listed] == [False, False]
    capsys.readouterr()
    assert desk.main(["subjects", "--all"]) == 0
    said = capsys.readouterr().out
    assert said.index("Head office:") < said.index("bakery:")
    page = desk_page.page([on_desk(bakery)[0], on_desk(office)[0]])
    repos = [item["labels"]["repo"] for item in listed_on(page)]
    assert repos == sorted(repos, key=lambda repo: "Head office" not in repo)
    assert len(set(repos)) == 2


def test_a_question_of_another_project_is_a_way_to_its_page(office: Path):
    import desk_page  # noqa: PLC0415 - as the scripts do

    page = desk_page.project_page(on_desk(office)[0])
    assert '<a href="/bakery-1a2b3c/#q1">Which oven bakes the bread?</a>' in page


def test_not_now_can_hold_until_a_day(
    office: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    give(office, "1", capsys, kind="later", words="after the holidays")
    assert take(office, "--until", "soon") == 1
    assert take(office, "--until", "2199-01-02") == 0
    on_desk(office)
    assert subjects_of(office)[0]["questions"] == 0
    monkeypatch.setattr(desk.plans, "today", lambda: "2199-01-02")
    on_desk(office)
    assert subjects_of(office)[0]["questions"] == 1


def test_a_card_is_committed_and_scanned_by_the_stores_own_way(
    office: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    _new_repo(office.parent / "projects/client/secret-shop")
    card = office / "_unscoped/decisions/1.md"
    monkeypatch.chdir(office)
    config = Path(os.environ["PLAN_CONVEYOR_CONFIG"])
    config.write_text('onboarded = "2026-01-01"\n' + config.read_text(encoding="utf-8"), encoding="utf-8")
    for name, value in (("user.name", "t"), ("user.email", "t@example.invalid")):
        git(office, "config", name, value)
    assert desk.plans.main(["scan", "--path", str(office)]) == 0
    card.write_text(card.read_text(encoding="utf-8").replace("shop sign", "sign of secret-shop"), encoding="utf-8")
    assert desk.plans.main(["commit", str(card), "-m", "A card"]) == 0
    assert "file:      _unscoped/decisions/1.md" in capsys.readouterr().out
    assert desk.plans.main(["scan", "--mode", "history", "--path", str(office)]) == 1


def test_a_clients_project_is_marked(bakery: Path):
    client = _new_repo(bakery.parents[1] / "client" / "shop")
    assert desk_screens.project_of(client).private
    assert not desk_screens.project_of(bakery).private


def test_a_changed_record_is_in_the_list_at_once_where_there_is_a_desk(bakery: Path):
    answer = ["answer", "1", "--words", "stone", "--option", "A", "--path", str(bakery)]
    assert decisions.main([*answer[:-2], "--dir", str(bakery / "docs/decisions")]) == 0
    assert not state.desks_home().exists()

    git(bakery, "checkout", "-q", "--", ".")
    desk_screens.refresh(bakery)
    assert decisions.main(answer) == 0
    assert files_of(bakery)[1]["subjects"] == []


def test_the_list_that_cannot_be_written_stops_no_decision(
    bakery: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    desk_screens.refresh(bakery)

    def full(*_args: object, **_kwargs: object) -> None:
        raise OSError("no space left")

    monkeypatch.setattr(desk_screens, "write_json", full)
    # test_decisions.py loads a copy of its own, and `decisions` imports whichever came last.
    monkeypatch.setitem(sys.modules, "desk", desk)
    assert decisions.main(["set", "1", "--topic", "bread", "--path", str(bakery)]) == 0
    assert "was not brought up to date: no space left" in capsys.readouterr().err


def test_an_answer_that_is_written_is_no_failure_when_git_is_gone_for_a_moment(
    bakery: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    give(bakery, "1", capsys, kind="option", option="A")

    def gone(_path: Path) -> None:
        raise desk.plans.NeedsDecision("not inside a git repository")

    monkeypatch.setattr(desk, "refresh", gone)
    assert take(bakery, "--understood", "Stone.") == 0
    assert "was not brought up to date: not inside a git repository" in capsys.readouterr().err
    assert len(answers_in(bakery)) == 1


def test_a_question_that_drops_off_the_page_says_so_once(bakery: Path, capsys: pytest.CaptureFixture[str]):
    desk_screens.refresh(bakery)
    folder = bakery / "docs/decisions"
    (folder / "2.md").write_text(about("flour").replace("undo: 'easy: Both ovens stay.'\n", ""), encoding="utf-8")

    def after_a_change(topic: str) -> str:
        capsys.readouterr()
        assert decisions.main(["set", "1", "--topic", topic, "--path", str(bakery)]) == 0
        return capsys.readouterr().err

    assert after_a_change("bread") == ""  # it was like this before anybody kept count
    (folder / "3.md").write_text(about("salt").replace("undo: 'easy: Both ovens stay.'\n", ""), encoding="utf-8")
    said = after_a_change("ovens")
    assert said.startswith("3 is not on the page: ")
    assert "how hard it is to undo" in said
    assert after_a_change("bread") == ""


def test_a_question_asked_in_a_worktree_waits_before_it_is_merged(bakery: Path, tmp_path: Path):
    other = bakery.parent / "other"
    git(bakery, "worktree", "add", "-q", "-b", "other", str(other))
    asked = ["--ask", "Which flour?", "--topic", "flour", "--anyway", "--path", str(other)]
    assert decisions.main(["new", "The flour", *asked]) == 0
    (other / "docs/decisions/2.md").write_text(about("flour"), encoding="utf-8")

    for place in (bakery, other):
        assert [s["topic"] for s in desk_screens.refresh(place)["subjects"]] == ["flour", "ovens"]

    assert decisions.main(["answer", "1", "--words", "stone", "--option", "A", "--path", str(other)]) == 0
    assert [s["topic"] for s in desk_screens.refresh(bakery)["subjects"]] == ["flour"]


def test_every_desk_at_once(bakery: Path, capsys: pytest.CaptureFixture[str]):
    second = bakery.parent / "dairy"
    git(bakery, "clone", "-q", str(bakery), str(second))  # a clone is the same project, and a desk of its own
    for repo in (bakery, second):
        desk_screens.refresh(repo)
    gone = state.desks_home() / "gone"
    gone.mkdir()
    (gone / "desk.json").write_text(json.dumps({"repo": str(bakery.parent / "gone")}), encoding="utf-8")
    capsys.readouterr()
    assert desk.main(["subjects", "--all", "--json"]) == 0
    assert [d["title"] for d in json.loads(capsys.readouterr().out)["desks"]] == ["bakery", "dairy"]


def test_the_projects_file_is_remembered(bakery: Path):
    extras = {"schema": "desk/1", "title": "The bakery", "questions": {"1": {"look": True}}}
    file = bakery / "desk-extras.json"
    file.write_text(json.dumps(extras), encoding="utf-8")
    assert desk_screens.refresh(bakery, str(file))["not_shown"] == 1
    again = desk_screens.refresh(bakery)
    assert (again["title"], again["not_shown"]) == ("The bakery", 1)


# ---------------------------------------------------------------- giving, waiting, taking


def subjects_of(repo: Path) -> list[dict[str, object]]:
    return cast("list[dict[str, object]]", files_of(repo)[1]["subjects"])


LONG = "Not the stone one alone.\n\nBread there, and cake in the steel one.\n" + "And a third for pies. " * 90


def on_desk(repo: Path):
    """What the pages draw, and the store behind it."""
    desk_screens.refresh(repo)
    home = desk_screens.project_of(repo).home
    return json.loads((home / "screens.json").read_text(encoding="utf-8")), state.Store(home)


def give(repo: Path, number: str, capsys: pytest.CaptureFixture[str], **answer: str) -> tuple[int, dict[str, object]]:
    """An answer as a page sends it: to the text on the desk, unless it says otherwise."""
    drawn, _ = on_desk(repo)
    seen = drawn["questions"].get(number, {}).get("to", "")
    file = repo.parent / "answer.json"
    file.write_text(json.dumps({"to": seen, "front": "page", **answer}), encoding="utf-8")
    capsys.readouterr()
    code = desk.main(["give", number, "--from", str(file), "--desk", desk_screens.project_of(repo).home.name])
    said = capsys.readouterr().out
    return code, json.loads(said) if said.startswith("{") else {}


def answers_in(repo: Path, number: str = "1"):
    return decisions.load(repo / "docs/decisions", repo).by_id[number].answers


def take(repo: Path, *flags: str, number: str = "1") -> int:
    return desk.main(["take", number, "--path", str(repo), *flags])


def mended(repo: Path, number: str = "1", new: str = "The price is in the table now.") -> tuple[str, ...]:
    """Changes the card as a session does before it asks again, and says so to `take`."""
    path = repo / f"docs/decisions/{number}.md"
    text = path.read_text(encoding="utf-8")
    assert "will: " in text
    path.write_text(text.replace("will: ", "will: Then: ", 1), encoding="utf-8")
    return "--still-open", "--new", new


def test_an_answer_is_kept_while_no_session_is_there(bakery: Path, capsys: pytest.CaptureFixture[str]):
    code, said = give(bakery, "1", capsys, kind="option", option="A")
    assert code == 0
    drawn, store = on_desk(bakery)
    assert store.untaken()["1"].key == said["kept"]
    assert drawn["questions"]["1"]["given"]["option"] == "A"
    assert files_of(bakery)[1]["subjects"] == []
    assert files_of(bakery)[1]["not_picked_up"] == 1

    assert take(bakery) == 0
    [answer] = answers_in(bakery)
    assert (answer.option, answer.by, answer.given) == ("A", "user", said["kept"])
    assert store.untaken() == {}
    assert decisions.load(bakery / "docs/decisions", bakery).faults == []


def test_words_are_read_by_an_agent_before_they_settle_anything(bakery: Path, capsys: pytest.CaptureFixture[str]):
    give(bakery, "1", capsys, kind="option", option="A", words=LONG)
    assert take(bakery) == 1
    told = capsys.readouterr()
    assert "  | Bread there, and cake in the steel one." in told.out
    assert "Nothing is written yet" in told.err
    assert answers_in(bakery) == ()

    wishes = ["--point", "A third oven for pies", "--point", "Look at the crust"]
    assert take(bakery, "--understood", "Bread in the stone oven, cake in the steel one.", "--changed", *wishes) == 0
    [answer] = answers_in(bakery)
    assert answer.words == decisions.spoken(LONG)
    assert not answer.exact
    assert [point.text for point in questions.points(answer.effect)] == ["A third oven for pies", "Look at the crust"]


def test_a_wish_ends_in_a_plan_or_in_a_no(bakery: Path, capsys: pytest.CaptureFixture[str]):
    give(bakery, "1", capsys, kind="words", words="stone, and two more things")
    assert take(bakery, "--understood", "Stone.", "--option", "A", "--point", "Pies", "--point", "Flags") == 0
    path = str(bakery)
    assert desk.main(["say", "1", "--path", path, "--point", "1", "--went-to", "plans/pies.md"]) == 0
    assert desk.main(["say", "1", "--path", path, "--point", "2", "--no", "the wind takes them"]) == 0
    assert questions.points(answers_in(bakery)[0].effect) == [
        questions.Point("Pies: plans/pies.md", closed=True),
        questions.Point("Flags: no, the wind takes them", closed=True),
    ]


def test_a_wish_that_goes_nowhere_is_noted_the_next_day(bakery: Path, monkeypatch: pytest.MonkeyPatch):
    text = (bakery / "docs/decisions/1.md").read_text(encoding="utf-8")
    answered = "\n## Answered 2026-12-20 by the user: A\n\nStone.\n\n- [ ] A long wish that goes on\n  over two lines\n"
    (bakery / "docs/decisions/1.md").write_text(text + answered, encoding="utf-8")
    monkeypatch.setattr(desk.plans, "today", lambda: TODAY)
    [note] = desk_screens.look(bakery)[2].notes
    assert note == "1 has 1 wish(es) that name no plan and no commit: A long wish that goes on over two lines"


def test_a_long_wish_stands_as_a_formatter_writes_it_before_and_after_it_is_ended(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    start = "Pies are baked on the top shelf of the oven on every second Friday, and their crusts stay thin"
    give(bakery, "1", capsys, kind="option", option="A")
    assert take(bakery, "--point", f"{start} and brown", "--point", "Flags on the roof") == 0
    wrapped = f"{start}\n      and brown"
    assert f"- [ ] {wrapped}\n- [ ] Flags" in (bakery / "docs/decisions/1.md").read_text(encoding="utf-8")

    path = str(bakery)
    assert desk.main(["say", "1", "--path", path, "--point", "1", "--went-to", "plans/2027-01-02-the-pies.md"]) == 0
    record = (bakery / "docs/decisions/1.md").read_text(encoding="utf-8")
    assert f"- [x] {wrapped}: plans/2027-01-02-the-pies.md\n- [ ] Flags" in record
    assert max(map(len, record.splitlines())) <= 100
    # The other one is ended afterwards, and the first stays wrapped.
    assert desk.main(["say", "1", "--path", path, "--point", "2", "--no", "the wind takes them"]) == 0
    assert f"- [x] {wrapped}" in (bakery / "docs/decisions/1.md").read_text(encoding="utf-8")


def test_an_answer_to_a_text_that_has_changed_is_not_kept(bakery: Path, capsys: pytest.CaptureFixture[str]):
    code, said = give(bakery, "1", capsys, kind="option", option="A", to="0000000000")
    drawn, store = on_desk(bakery)
    assert (code, said) == (4, {"changed": True, "to": drawn["questions"]["1"]["to"]})
    assert store.untaken() == {}


def test_a_click_on_a_text_that_changes_before_it_is_taken_is_read_first(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    give(bakery, "1", capsys, kind="option", option="A")
    assert decisions.main(["set", "1", "--short", "Which oven for cake?", "--path", str(bakery)]) == 0
    assert take(bakery) == 1
    assert "reads differently now" in capsys.readouterr().err
    assert answers_in(bakery) == ()


def test_a_stop_after_writing_and_before_the_mark_writes_nothing_twice(
    bakery: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    give(bakery, "1", capsys, kind="option", option="A")
    with monkeypatch.context() as patched:

        def stopped(*_args: object) -> None:
            raise KeyboardInterrupt

        patched.setattr(state.Store, "finish", stopped)
        with pytest.raises(KeyboardInterrupt):
            take(bakery)
    assert len(answers_in(bakery)) == 1
    assert "1" in on_desk(bakery)[1].untaken()

    assert take(bakery) == 0
    assert len(answers_in(bakery)) == 1
    assert on_desk(bakery)[1].untaken() == {}


def test_a_change_of_mind_replaces_an_answer_until_it_is_taken_and_follows_it_after(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    give(bakery, "1", capsys, kind="option", option="A")
    give(bakery, "1", capsys, kind="option", option="B")
    assert take(bakery) == 0
    assert [answer.option for answer in answers_in(bakery)] == ["B"]
    assert take(bakery) == 0  # nothing new: said, and no fault


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ({"kind": "option", "option": "Z"}, "has no option 'Z'"),
        ({"kind": "fine"}, "is no answer to 1"),
        ({"kind": "words", "words": "  "}, "in words, without any"),
    ],
)
def test_a_page_cannot_send_what_is_no_answer(bakery: Path, capsys: pytest.CaptureFixture[str], answer, why):
    file = bakery.parent / "answer.json"
    drawn, store = on_desk(bakery)
    file.write_text(json.dumps({"to": drawn["questions"]["1"]["to"], **answer}), encoding="utf-8")
    assert desk.main(["give", "1", "--from", str(file), "--path", str(bakery)]) == 1
    assert why in capsys.readouterr().err
    assert store.untaken() == {}


def test_not_now_counts_at_once_and_goes_into_the_record(bakery: Path, capsys: pytest.CaptureFixture[str]):
    give(bakery, "1", capsys, kind="later")
    [subject] = subjects_of(bakery)
    assert (subject["questions"], subject["put_off"]) == (0, 1)
    assert take(bakery) == 0
    record = decisions.load(bakery / "docs/decisions", bakery).by_id["1"]
    assert record.front["put-off"].startswith("unchanged ")
    assert record.answers == ()


@pytest.mark.parametrize(
    ("kind", "words", "settles"),
    [("more", "", False), ("more", "What does stone cost?", False), ("none", "", False), ("none", "Buy it.", True)],
)
def test_a_wish_for_more_or_a_bare_no_settles_nothing(
    bakery: Path, capsys: pytest.CaptureFixture[str], kind: str, words: str, *, settles: bool
):
    why = "an option is missing" if kind == "none" else ""
    give(bakery, "1", capsys, kind=kind, words=words, why=why)
    assert take(bakery, "--understood", "They buy the bread.") == (0 if settles else 1)
    assert bool(answers_in(bakery)) is settles
    if not settles:
        assert "settles nothing" in capsys.readouterr().err
        assert take(bakery, "--understood", "They need the price.", *mended(bakery)) == 0
        assert answers_in(bakery) == ()


def test_what_settles_nothing_leaves_the_question_open_and_asks_it_as_another(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    give(bakery, "1", capsys, kind="more", words="What does stone cost?")
    assert files_of(bakery)[1]["subjects"] == []
    assert take(bakery, "--understood", "The price is in the table now.", *mended(bakery)) == 0
    record = decisions.load(bakery / "docs/decisions", bakery).by_id["1"]
    assert "What does stone cost?" in record.context
    assert record.front["new"] == "The price is in the table now."
    assert record.answers == ()
    assert in_the_inbox(bakery) == 1
    drawn, store = on_desk(bakery)
    assert store.receipt("1").doing == ""
    page = desk_page.project_page(drawn)
    top = page.split("<div class=again>")[1]
    assert top.index("The price is in the table now.") < top.index("What does stone cost?") < top.index("class=stakes")


def test_what_a_session_took_them_to_mean_is_not_part_of_the_question(bakery: Path, capsys: pytest.CaptureFixture[str]):
    give(bakery, "1", capsys, kind="more", words="What does stone cost?")
    assert take(bakery, "--understood", "They are after the price.", *mended(bakery)) == 0
    assert "They are after the price." not in decisions.load(bakery / "docs/decisions", bakery).by_id["1"].context
    assert on_desk(bakery)[1].receipt("1").understood == "They are after the price."


def test_check_brings_the_page_up_to_date_after_an_edit_by_hand(bakery: Path):
    assert in_the_inbox(bakery) == 1
    record = bakery / "docs/decisions/1.md"
    record.write_text(record.read_text(encoding="utf-8").replace("## Options", "Ovens run hot.\n\n## Options"), "utf-8")
    assert desk.main(["check", "--path", str(bakery)]) == 0
    # Read as it lies: `on_desk` would bring the page up to date itself.
    drawn = (desk_screens.project_of(bakery).home / "screens.json").read_text(encoding="utf-8")
    assert "Ovens run hot." in drawn


@pytest.mark.parametrize(
    ("mend", "new"), [(False, True), (True, False), (False, False)], ids=["as it was", "nothing said", "neither"]
)
def test_a_question_that_was_not_settled_is_not_taken_until_it_is_mended(
    bakery: Path, capsys: pytest.CaptureFixture[str], *, mend: bool, new: bool
):
    give(bakery, "1", capsys, kind="words", words="none of these, draw others")
    if mend:
        mended(bakery)
    flags = ["--still-open", *(["--new", "Drawn anew."] if new else [])]
    assert take(bakery, "--understood", "Other pictures are wanted.", *flags) == 1
    assert "is not settled, so it is asked again as another question" in capsys.readouterr().err
    assert "none of these" not in (bakery / "docs/decisions/1.md").read_text(encoding="utf-8")
    assert on_desk(bakery)[1].untaken()["1"].words == "none of these, draw others"


def test_what_waits_for_something_comes_back_only_with_what_is_new(bakery: Path, capsys: pytest.CaptureFixture[str]):
    give(bakery, "1", capsys, kind="more", words="Show me a photo.")
    there = ["--path", str(bakery)]
    assert decisions.main(["set", "1", "--waiting-for", "the photo", *there]) == 0
    assert take(bakery, "--understood", "A photo is wanted.", "--still-open") == 0
    assert in_the_inbox(bakery) == 0
    assert on_desk(bakery)[1].receipt("1").doing == desk.RESTS

    assert decisions.main(["set", "1", "--drop", "waiting-for", *there]) == 0
    assert in_the_inbox(bakery) == 0
    assert "does not say what is new" in on_desk(bakery)[0]["refused"]["1"][0]

    assert decisions.main(["set", "1", "--new", "The photo is under the question.", *there]) == 0
    assert in_the_inbox(bakery) == 1


def test_what_was_not_settled_can_be_ended(bakery: Path, capsys: pytest.CaptureFixture[str]):
    give(bakery, "1", capsys, kind="more", words="why ask me")
    assert decisions.main(["set", "1", "--withdrawn", "the work went another way", "--path", str(bakery)]) == 0
    assert take(bakery, "--understood", "Nobody has to.", "--still-open") == 0
    assert in_the_inbox(bakery) == 0


def test_new_goes_with_still_open_alone(bakery: Path, capsys: pytest.CaptureFixture[str]):
    give(bakery, "1", capsys, kind="option", option="A")
    assert take(bakery, "--new", "Nothing.") == 1
    assert "--new goes with --still-open" in capsys.readouterr().err


def test_what_was_put_off_in_a_worktree_is_not_asked_until_the_question_changes(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    tree = bakery / ".claude/worktrees/oven"
    git(bakery, "worktree", "add", "-q", str(tree))
    give(bakery, "1", capsys, kind="later")
    assert take(tree) == 0
    path = bakery / "docs/decisions/1.md"
    text = path.read_text(encoding="utf-8")
    assert "put-off" not in text
    on_desk(bakery)
    assert subjects_of(bakery)[0]["questions"] == 0

    path.write_text(text.replace("short: ", "short: Really, ", 1), encoding="utf-8")
    on_desk(bakery)
    assert subjects_of(bakery)[0]["questions"] == 1


def in_the_inbox(repo: Path) -> object:
    on_desk(repo)
    return sum(cast("int", subject["questions"]) for subject in subjects_of(repo))


def test_an_answer_to_what_it_rests_on_does_not_ask_again_what_waits_for_more(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    """Both asked in side worktrees, neither in the main checkout, and the first of those worktrees has them as
    they were asked."""
    first, taker = bakery / ".claude/worktrees/aaa", bakery / ".claude/worktrees/voices"
    git(bakery, "worktree", "add", "-q", str(taker))
    ask = ["--topic", "flour", "--anyway", "--path", str(taker)]
    assert decisions.main(["new", "The flour", "--ask", "Which flour?", *ask]) == 0
    assert decisions.main(["new", "The water", "--ask", "Which water?", *ask]) == 0
    folder = taker / "docs/decisions"
    ground, rests_on_it = sorted(folder.glob("*.md"), key=lambda file: int(file.stem))[-2:]
    for file in (ground, rests_on_it):
        file.write_text(about("flour"), encoding="utf-8")
    text = rests_on_it.read_text(encoding="utf-8").replace("---\n", f"---\ndepends-on: {ground.stem}\n", 1)
    rests_on_it.write_text(text, encoding="utf-8")
    git(taker, "add", ".")
    git(taker, "commit", "-qm", "asked")
    git(bakery, "worktree", "add", "-q", "-b", "aaa", str(first), "voices")
    number = rests_on_it.stem

    desk_screens.refresh(bakery)
    give(bakery, number, capsys, kind="words", words="are there larger ones")
    flags = mended(taker, number, "There are larger ones.")
    assert take(taker, "--understood", "Larger ones are looked for.", *flags, number=number) == 0
    assert number not in [n for subject in on_desk(bakery)[0]["subjects"] for n in subject["questions"]]
    git(taker, "commit", "-aqm", "taken")
    git(first, "merge", "-q", "voices")  # the first worktree now has what was taken
    answered = ["answer", ground.stem, "--by", "user", "--option", "A", "--effect", "so", "--path", str(taker)]
    assert decisions.main(answered) == 0

    drawn, _ = on_desk(bakery)
    assert number in [n for subject in drawn["subjects"] for n in subject["questions"]]
    assert drawn["questions"][number]["new"] == "There are larger ones."


def test_a_wait_ends_when_crowley_is_updated_under_it(
    bakery: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    marks = iter(["old", "", "new"])
    monkeypatch.setattr(desk, "_code", lambda: next(marks))
    monkeypatch.setattr(desk, "CODE_LOOK", 0.0)
    assert desk.main(["wait", "--every", "0.01", "--seconds", "30", "--path", str(bakery)]) == 4
    assert "start the same wait again" in capsys.readouterr().err


def test_what_a_newer_version_wrote_is_read_without_its_new_keys(bakery: Path, capsys: pytest.CaptureFixture[str]):
    number = shown_and_said(bakery, capsys, ("words", "yes"))
    home = desk_screens.project_of(bakery).home
    for file in (*(home / "given").glob("*.json"), home / "sights" / f"{number}.json"):
        file.write_text(json.dumps({**json.loads(file.read_text(encoding="utf-8")), "later_key": 1}), encoding="utf-8")
    store = state.Store(home)
    assert [one.words for one in store.all_given(number)] == ["yes"]
    assert [one.id for one in store.sights()] == [number]


def test_an_answer_taken_in_a_worktree_is_not_asked_for_again_before_the_merge(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    tree = bakery / ".claude/worktrees/oven"
    git(bakery, "worktree", "add", "-q", str(tree))
    give(bakery, "1", capsys, kind="words", words="i need more about the heat of it")
    assert take(tree, "--understood", "Tell more about the heat.", *mended(tree)) == 0
    assert "comes back on the page when" in capsys.readouterr().out
    there, here = tree / "docs/decisions/1.md", bakery / "docs/decisions/1.md"
    assert in_the_inbox(bakery) == 0
    assert desk.main(["say", "1", "--path", str(tree), "--state", "doing"]) == 0
    assert in_the_inbox(bakery) == 0
    here.touch()  # a checkout may write the same file anew
    assert in_the_inbox(bakery) == 0

    here.write_bytes(there.read_bytes())  # the merge
    assert in_the_inbox(bakery) == 1


def test_asked_again_in_the_checkout_of_the_page_it_is_back_at_once(bakery: Path, capsys: pytest.CaptureFixture[str]):
    give(bakery, "1", capsys, kind="more")
    assert take(bakery, "--understood", "The price.", *mended(bakery)) == 0
    assert in_the_inbox(bakery) == 1


def test_an_answer_from_before_this_was_kept_rests_while_its_file_is_older(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    tree = bakery / ".claude/worktrees/oven"
    git(bakery, "worktree", "add", "-q", str(tree))
    here = bakery / "docs/decisions/1.md"
    # Written long before the answer: git tells the time in whole seconds.
    git(bakery, "commit", "-q", "--amend", "--no-edit", "--date", "2026-01-01T00:00:00")
    give(bakery, "1", capsys, kind="words", words="more")
    assert take(tree, "--understood", "More.", *mended(tree)) == 0
    (desk_screens.project_of(bakery).home / "rests/1.json").unlink()
    assert in_the_inbox(bakery) == 0
    os.utime(here, (time.time() + 60, time.time() + 60))  # another branch and back gives it a new time
    assert in_the_inbox(bakery) == 0
    here.write_text(here.read_text(encoding="utf-8").replace("short: ", "new: Hot.\nshort: Hot, ", 1), encoding="utf-8")
    assert in_the_inbox(bakery) == 1


def test_a_branch_with_an_older_record_does_not_ask_an_answered_question_again(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    here = bakery / "docs/decisions/1.md"
    git(bakery, "branch", "older")
    here.write_text(here.read_text(encoding="utf-8").replace("short: ", "short: Really, ", 1), encoding="utf-8")
    git(bakery, "commit", "-aqm", "mended")
    tree = bakery / ".claude/worktrees/oven"
    git(bakery, "worktree", "add", "-q", str(tree))
    time.sleep(1.1)  # git tells the time in whole seconds
    give(bakery, "1", capsys, kind="words", words="more")
    assert take(tree, "--understood", "More.", *mended(tree)) == 0
    assert in_the_inbox(bakery) == 0
    git(bakery, "checkout", "-q", "older")
    assert in_the_inbox(bakery) == 0


def test_a_question_of_a_worktree_brings_the_pictures_it_has_there(bakery: Path, capsys: pytest.CaptureFixture[str]):
    tree = bakery / ".claude/worktrees/oven"
    git(bakery, "worktree", "add", "-q", str(tree))
    asked = ["--ask", "Which flour?", "--topic", "flour", "--anyway", "--path", str(tree)]
    assert decisions.main(["new", "The flour", *asked]) == 0
    (tree / "docs/decisions/2.md").write_text(about("flour"), encoding="utf-8")
    here = {"schema": "desk/1", "pictures": {"loaf": {"file": "loaf.png", "alt": "here"}}, "questions": {}}
    (bakery / "loaf.png").write_bytes(b"here")
    extras = bakery / "extras.json"
    extras.write_text(json.dumps(here), encoding="utf-8")
    desk_screens.refresh(bakery, str(extras))
    drawn, _ = on_desk(bakery)
    assert "2" not in drawn["questions"]
    assert "asked in a worktree" in drawn["refused"]["2"][0]

    there = {**here, "pictures": {"loaf": {"file": "loaf.png", "alt": "there"}}, "questions": {"2": {"show": ["loaf"]}}}
    (tree / "loaf.png").write_bytes(b"there")
    (tree / "extras.json").write_text(json.dumps(there), encoding="utf-8")
    drawn, _ = on_desk(bakery)
    [name] = drawn["questions"]["2"]["show"]
    assert Path(drawn["pictures"][name]["views"][""]["file"]).read_bytes() == b"there"


def test_what_was_shown_for_an_answer_stands_on_the_question_that_comes_back(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    (bakery / "result.png").write_bytes(plain(30))
    give(bakery, "1", capsys, kind="words", words="show me the heat")
    assert take(bakery, "--understood", "Shown.", *mended(bakery)) == 0
    shown = ["--show", str(bakery / "result.png"), "--state", "done"]
    assert desk.main(["say", "1", "--path", str(bakery), *shown]) == 0
    page = desk_page.project_page(on_desk(bakery)[0])
    before = page.split("<div class=before>")[1].split("<div class=answers>")[0]
    assert "result?id=1&amp;at=" in before


def test_a_question_that_comes_back_shows_all_that_was_said_on_it(bakery: Path, capsys: pytest.CaptureFixture[str]):
    first = "The stone one, but " + "with a wide door and " * 30 + "no smoke."
    for words in (first, "i think i have answered this"):
        give(bakery, "1", capsys, kind="words", words=words)
        assert take(bakery, "--understood", "Not yet.", *mended(bakery)) == 0
    drawn, _ = on_desk(bakery)
    assert [one["words"] for one in drawn["questions"]["1"]["said_before"]] == ["i think i have answered this", first]
    name = desk_screens.project_of(bakery).home.name
    with listening() as server:
        page = ask(server, f"/{name}/")[1].decode("utf-8")
    assert page.index("i think i have answered this") < page.index("<div class=before>") < page.index(first)


def test_a_question_that_the_main_checkout_lacks_is_taken_in_one_of_several_worktrees(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    first, second = (bakery / f".claude/worktrees/{name}" for name in ("a", "b"))
    git(bakery, "worktree", "add", "-q", str(first))
    asked = ["--ask", "Which flour?", "--topic", "flour", "--anyway", "--path", str(first)]
    assert decisions.main(["new", "The flour", *asked]) == 0
    (first / "docs/decisions/2.md").write_text(about("flour"), encoding="utf-8")
    git(bakery, "worktree", "add", "-q", str(second))
    (second / "docs/decisions/2.md").write_text(about("flour"), encoding="utf-8")
    give(bakery, "2", capsys, kind="option", option="A")
    assert take(second, number="2") == 0
    on_desk(bakery)
    assert [subject["topic"] for subject in subjects_of(bakery)] == ["ovens"]


def pushed_from_a_worktree_that_is_gone(bakery: Path, tmp_path: Path, text: str) -> Path:
    """Question 2, asked in a worktree, pushed to the default branch, and the worktree removed: the main
    checkout is behind and no checkout holds the record. Gives the worktree's folder."""
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "origin.git")
    git(bakery, "remote", "add", "origin", str(tmp_path / "origin.git"))
    git(bakery, "push", "-q", "origin", "HEAD:main")
    tree = bakery / ".claude/worktrees/oven"
    git(bakery, "worktree", "add", "-q", "-b", "oven", str(tree))
    asked = ["--ask", "Which flour?", "--topic", "flour", "--anyway", "--path", str(tree)]
    assert decisions.main(["new", "The flour", *asked]) == 0
    (tree / "docs/decisions/2.md").write_text(text, encoding="utf-8")
    git(tree, "add", "docs/decisions/2.md")
    git(tree, "commit", "-qm", "asked")
    git(tree, "push", "-q", "origin", "HEAD:main")
    git(bakery, "worktree", "remove", "--force", str(tree))
    git(bakery, "branch", "-qD", "oven")
    return tree


def test_a_question_pushed_from_a_removed_worktree_stays_while_the_main_checkout_is_behind(
    bakery: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
):
    pushed_from_a_worktree_that_is_gone(bakery, tmp_path, about("flour"))
    assert not (bakery / "docs/decisions/2.md").exists()

    drawn, _ = on_desk(bakery)
    assert "2" in drawn["questions"]
    assert "the main checkout is behind: 2 is read from origin/main" in caplog.text

    give(bakery, "2", capsys, kind="option", option="A")
    behind = bakery / ".claude/worktrees/taker"
    git(bakery, "worktree", "add", "-q", str(behind), "origin/main")
    assert take(behind, number="2") == 0
    assert "2" not in on_desk(bakery)[0]["questions"]


def test_a_record_that_the_main_checkout_dropped_does_not_come_back(bakery: Path, tmp_path: Path):
    pushed_from_a_worktree_that_is_gone(bakery, tmp_path, about("flour"))
    git(bakery, "merge", "-q", "--ff-only", "origin/main")
    git(bakery, "rm", "-q", "docs/decisions/2.md")
    git(bakery, "commit", "-qm", "dropped, and not pushed")
    assert "2" not in on_desk(bakery)[0]["questions"]


def pushed_and_removed(bakery: Path, tmp_path: Path, files: Mapping[str, bytes]) -> None:
    """`files`, written in a worktree that is pushed to the default branch and removed: the main checkout is
    behind, and no checkout holds what is new."""
    if not (tmp_path / "origin.git").exists():
        git(tmp_path, "init", "-q", "--bare", "-b", "main", "origin.git")
        git(bakery, "remote", "add", "origin", str(tmp_path / "origin.git"))
    git(bakery, "push", "-q", "origin", "HEAD:main")
    tree = bakery / ".claude/worktrees/writer"
    git(bakery, "worktree", "add", "-q", "-b", "writer", str(tree))
    for name, content in files.items():
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_bytes(content)
    git(tree, "add", "-A")
    git(tree, "commit", "-qm", "written")
    git(tree, "push", "-q", "origin", "HEAD:main")
    git(bakery, "worktree", "remove", "--force", str(tree))
    git(bakery, "branch", "-qD", "writer")


def test_notes_pushed_from_a_removed_worktree_are_read_while_the_main_checkout_is_behind(bakery: Path, tmp_path: Path):
    committed(bakery, "docs/ovens.md", a_note("The old view."))
    assert noted(bakery)["ovens"]["note"] == "The old view."
    new = a_note("Rye rises slowly.", body="![A loaf](loaf.png)")
    changed = a_note("The new view.")
    files = {"docs/rye.md": new.encode(), "docs/loaf.png": plain(0), "docs/ovens.md": changed.encode()}
    pushed_and_removed(bakery, tmp_path, files)
    assert not (bakery / "docs/rye.md").exists()

    drawn, _ = on_desk(bakery)
    assert drawn["reading"]["rye"]["note"] == "Rye rises slowly."
    assert drawn["reading"]["rye"]["doc"] == "docs/rye.md"
    assert drawn["reading"]["ovens"]["note"] == "The new view."
    shown = drawn["reading"]["rye"]["shown_pictures"]["loaf.png"]
    assert Path(drawn["pictures"][shown]["views"][""]["file"]).read_bytes() == plain(0)
    # Read there, and the note still counts as read once the checkout has it.
    press(bakery, "rye", read=True)
    git(bakery, "merge", "-q", "--ff-only", "origin/main")
    assert is_read(bakery, "rye")


def test_a_note_that_the_main_checkout_changed_itself_keeps_its_own_text(bakery: Path, tmp_path: Path):
    committed(bakery, "docs/ovens.md", a_note("The old view."))
    pushed_and_removed(bakery, tmp_path, {"docs/ovens.md": a_note("Theirs.").encode()})
    (bakery / "docs/ovens.md").write_text(a_note("Mine, not committed."), encoding="utf-8")
    assert noted(bakery)["ovens"]["note"] == "Mine, not committed."


def test_a_piece_pushed_from_a_removed_worktree_stays_while_the_main_checkout_is_behind(bakery: Path, tmp_path: Path):
    pushed_and_removed(bakery, tmp_path, {"docs/reading/7.md": b"# Three ovens\n\nStone wins.\n"})
    piece = noted(bakery)["7"]
    assert (piece["title"], piece["doc"]) == ("Three ovens", "docs/reading/7.md")


def test_a_question_read_from_the_default_branch_shows_the_pictures_pushed_with_it(bakery: Path, tmp_path: Path):
    crust = "### The crust\n\nIt is thick.\n\n![Crust](docs/crust.png)\n\n## Options"
    text = about("flour").replace("## Options", crust)
    pushed_and_removed(bakery, tmp_path, {"docs/decisions/2.md": text.encode(), "docs/crust.png": plain(0)})
    git(bakery, "update-ref", "refs/decisions/id/2", "HEAD")
    drawn, _ = on_desk(bakery)
    assert "2" in drawn["questions"], drawn["refused"]
    shown = [picture["views"][""]["file"] for picture in drawn["pictures"].values()]
    assert [Path(file).read_bytes() for file in shown] == [plain(0)]


def test_words_given_before_another_answer_reach_the_record_too(bakery: Path, capsys: pytest.CaptureFixture[str]):
    on_desk(bakery)
    give(bakery, "1", capsys, kind="later", words="Ask the baker first.")
    give(bakery, "1", capsys, kind="option", option="A", words="The stone one.")
    assert take(bakery, "--understood", "the stone oven, after asking") == 0
    assert answers_in(bakery)[-1].words == "Ask the baker first.\n\nThe stone one."


def a_plan(status: str, title: str) -> str:
    return f"---\nstatus: {status}\nupdated: {desk.plans.today()}\n---\n\n# {title}\n"


def ended_plans(bakery: Path) -> None:
    """One plan landed and still there, one retired, and one that is open."""
    committed(bakery, "plans/2026-12-01-new-oven.md", a_plan("landed", "A new oven"))
    committed(bakery, "plans/2026-12-02-rye-bread.md", a_plan("planned", "Rye bread"))
    committed(bakery, "plans/2026-12-02-rye-bread.md", a_plan("landed", "Rye bread"))
    git(bakery, "rm", "-q", "plans/2026-12-02-rye-bread.md")
    git(bakery, "commit", "-qm", "retired")
    committed(bakery, "plans/2026-12-03-open.md", a_plan("planned", "Still open"))


def finished_card(server: desk_listen.Listener) -> tuple[int, list[dict[str, str]]]:
    """How many of them are new, and the lines."""
    card = json.loads(ask(server, "/status")[1])["finished"]
    return card["new"], card["lines"]


def test_finished_and_retired_plans_stand_on_one_card_until_accepted(bakery: Path):
    ended_plans(bakery)
    drawn, _ = on_desk(bakery)
    assert {(line["title"], line["how"]) for line in drawn["finished"]} == {
        ("A new oven", "landed"),
        ("Rye bread", "retired"),
    }
    with listening() as server:
        new, lines = finished_card(server)
        assert new == 2
        assert ask(server, "/accept", {"ids": [line["id"] for line in lines]})[0] == 204
        new, lines = finished_card(server)
        assert (new, len(lines)) == (0, 2)
        assert "<section class=screen id=finished" in ask(server, "/")[1].decode()


def test_a_retired_plan_is_reopened_by_the_session_that_takes_the_wish(bakery: Path):
    ended_plans(bakery)
    drawn, _ = on_desk(bakery)
    number = next(line["id"] for line in drawn["finished"] if line["how"] == "retired")
    home = f"/{desk_screens.project_of(bakery).home.name}/"
    file = bakery / "plans/2026-12-02-rye-bread.md"
    with listening() as server:
        assert ask(server, f"{home}reopen", {"id": number})[0] == 204
        assert ask(server, f"{home}reopen", {"id": "p-00000000"})[0] == 404
        assert not file.exists(), "the page itself writes into no repo"
        assert [line["asked"] for line in finished_card(server)[1] if line["how"] == "retired"] == ["sent"]
    assert take(bakery, number=number) == 0
    assert "status: planned" in file.read_text(encoding="utf-8")
    assert [line["title"] for line in on_desk(bakery)[0]["finished"]] == ["A new oven"]


def test_a_plan_retired_in_a_removed_worktree_is_listed_while_the_main_checkout_is_behind(bakery: Path, tmp_path: Path):
    committed(bakery, "plans/2026-12-01-new-oven.md", a_plan("planned", "A new oven"))
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "origin.git")
    git(bakery, "remote", "add", "origin", str(tmp_path / "origin.git"))
    git(bakery, "push", "-q", "origin", "HEAD:main")
    tree = bakery / ".claude/worktrees/retirer"
    git(bakery, "worktree", "add", "-q", "-b", "retirer", str(tree))
    git(tree, "rm", "-q", "plans/2026-12-01-new-oven.md")
    git(tree, "commit", "-qm", "retired")
    git(tree, "push", "-q", "origin", "HEAD:main")
    git(bakery, "worktree", "remove", "--force", str(tree))
    assert [line["how"] for line in on_desk(bakery)[0]["finished"]] == ["retired"]


def test_the_page_speaks_to_the_person_about_their_own_words(bakery: Path, capsys: pytest.CaptureFixture[str]):
    import desk_listen  # noqa: PLC0415 - as the scripts do

    give(bakery, "1", capsys, kind="words", words="rye")
    assert take(bakery, "--understood", "Rye.", *mended(bakery)) == 0
    drawn, store = on_desk(bakery)
    assert drawn["questions"]["1"]["said_before"][0]["said"] == "in your own words"
    [entry] = desk_listen.after(store, time.time())
    assert entry["chose"] == "in your own words"


def test_in_a_public_repo_the_words_stay_out_of_the_record(
    bakery: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setattr(desk, "published", lambda _folder: True)
    give(bakery, "1", capsys, kind="words", words="my own private words")
    assert take(bakery, "--understood", "The stone oven.", "--option", "A") == 0
    text = (bakery / "docs/decisions/1.md").read_text(encoding="utf-8")
    assert "private words" not in text
    assert "The stone oven." in text
    assert on_desk(bakery)[1].taken("1").words == "my own private words"


def test_a_repo_whose_host_says_nothing_counts_as_public(bakery: Path, monkeypatch: pytest.MonkeyPatch):
    assert not desk.published(bakery)
    git(bakery, "remote", "add", "origin", "https://example.invalid/a/b.git")

    def no_answer(*_args: object, **_kwargs: object) -> None:
        raise OSError("no gh")

    root = bakery
    monkeypatch.setattr(desk.plans, "repo_root_of", lambda _folder: root)
    monkeypatch.setattr(desk.plans, "remote_urls", lambda _root: {"origin": "https://example.invalid/a/b.git"})
    monkeypatch.setattr(desk_screens.subprocess, "run", no_answer)
    assert desk.published(bakery)


def waits(repo: Path, *numbers: str, seconds: str = "120") -> tuple[threading.Thread, list[int]]:
    """A session that waits, in a thread; its exit code comes into the list."""
    codes: list[int] = []
    flags = ["--seconds", seconds, "--every", "0.05", "--gather", "0"]
    call = ["wait", *numbers, "--path", str(repo), *flags]
    thread = threading.Thread(target=lambda: codes.append(desk.main(call)))
    thread.start()
    return thread, codes


def test_a_session_is_woken_by_its_own_question_alone(bakery: Path, capsys: pytest.CaptureFixture[str]):
    (bakery / "docs/decisions/2.md").write_text(about("flour"), encoding="utf-8")
    _, store = on_desk(bakery)
    thread, codes = waits(bakery, "2")
    while store.waited_for() != {"2"}:
        assert thread.is_alive()
    store.give(state.Given("1", "option", "A"))
    thread.join(0.3)
    assert thread.is_alive()
    assert [given.id for given in desk._news(store, [])] == ["1"]  # the one who waits for all gets this one

    store.give(state.Given("2", "words", words="rye"))
    thread.join(120)
    assert codes == [0]
    said = capsys.readouterr().out
    assert "THE USER on 2: in their own words\n  | rye" in said
    assert "on 1" not in said
    assert store.waited_for() == set()


def test_waiting_ends_when_its_time_is_over(bakery: Path, capsys: pytest.CaptureFixture[str]):
    thread, codes = waits(bakery, "1", seconds="0.2")
    thread.join(120)
    assert codes == [4]
    assert "nobody answered" in capsys.readouterr().err


def test_nobody_waits_for_a_question_that_nobody_can_see(bakery: Path, capsys: pytest.CaptureFixture[str]):
    text = about("ovens").replace("short: ", "other-words: ")
    (bakery / "docs/decisions/1.md").write_text(text, encoding="utf-8")
    assert desk.main(["wait", "1", "--path", str(bakery)]) == 1
    assert "cannot be shown to anybody: no short question" in capsys.readouterr().err


def test_a_draft_is_shared_and_gone_once_the_answer_is_given(bakery: Path, capsys: pytest.CaptureFixture[str]):
    _, store = on_desk(bakery)
    file = bakery.parent / "answer.json"
    file.write_text(json.dumps({"words": "half a sen"}), encoding="utf-8")
    assert desk.main(["give", "1", "--from", str(file), "--path", str(bakery), "--draft"]) == 0
    assert store.read_draft("1") == {"option": "", "words": "half a sen"}
    give(bakery, "1", capsys, kind="words", words="half a sentence")
    assert store.read_draft("1") == {}


def test_a_thing_to_see_holds_nothing_up_and_leaves_once_looked_at(bakery: Path, capsys: pytest.CaptureFixture[str]):
    picture = bakery / "shelf.png"
    picture.write_bytes(plain(30))
    assert desk.main(["show", "The new shelf", "--file", str(picture), "--to-read", "--path", str(bakery)]) == 0
    picture.unlink()
    drawn, store = on_desk(bakery)
    [sight] = drawn["sights"]
    assert Path(sight["files"][0]).is_file()
    assert files_of(bakery)[1]["to_see"] == 1

    assert give(bakery, sight["id"], capsys, kind="wrong")[0] == 1
    assert give(bakery, sight["id"], capsys, kind="wrong", words="it leans")[0] == 0
    assert take(bakery, number=sight["id"]) == 1
    assert take(bakery, "--understood", "The shelf is straightened.", number=sight["id"]) == 0
    assert files_of(bakery)[1]["to_see"] == 0
    assert store.receipt(sight["id"]).understood == "The shelf is straightened."


def shown_and_said(
    repo: Path, capsys: pytest.CaptureFixture[str], *said: tuple[str, str], stands: tuple[str, ...] = ("--to-read",)
) -> str:
    """A shown thing with a text and a picture, and what the person pressed on it."""
    picture, reply = repo / "shelf.png", repo / "reply.md"
    picture.write_bytes(plain(30))
    reply.write_text("## Done\n\nThe shelf stands.\n\n## Said 2026: not a section of ours\n", encoding="utf-8")
    call = ["show", "The new shelf", "--file", str(picture), "--text", str(reply), "--topic", "ovens", *stands]
    assert desk.main([*call, "--note", "Look at the left end.", "--who", "joiner", "--path", str(repo)]) == 0
    picture.unlink()
    reply.unlink()
    [sight] = on_desk(repo)[0]["sights"]
    for kind, words in said:
        assert give(repo, sight["id"], capsys, kind=kind, words=words)[0] == 0
    return str(sight["id"])


def test_nothing_of_a_shown_thing_is_lost_on_take(bakery: Path, capsys: pytest.CaptureFixture[str]):
    number = shown_and_said(bakery, capsys, ("wrong", "it leans"), ("fine", ""))
    assert take(bakery, "--understood", "It leaned, and no longer does.", number=number) == 0

    piece = desk_reading.read(bakery / "docs/reading/1.md")
    assert (piece.title, piece.note, piece.front["asked-by"]) == ("The new shelf", "Look at the left end.", "joiner")
    assert "## Said 2026: not a section of ours" in piece.text
    assert [(one.what, one.words) for one in piece.said] == [
        ("looked at it: something is wrong", "it leans"),
        ("looked at it: fine", ""),
    ]
    assert piece.said[-1].understood == "It leaned, and no longer does."
    assert desk_reading.parse(desk_reading.render(piece), "1", piece.path) == piece
    [(_, kept)] = piece.pictures
    assert (desk_screens.pictures_of(bakery) / kept.removeprefix("pic:")).read_bytes() == plain(30)

    drawn, store = on_desk(bakery)
    [sight] = drawn["sights"]
    assert sight["answered"]
    assert Path(sight["files"][0]).is_file()
    assert store.unseen() == []
    page = desk_page.project_page(drawn)
    assert "The shelf stands." in page
    assert "it leans" in page
    assert "reading 1" in page

    assert give(bakery, number, capsys, kind="wrong", words="and it creaks")[0] == 0
    assert take(bakery, "--understood", "A screw more.", number=number) == 0
    assert [one.words for one in desk_reading.read(bakery / "docs/reading/1.md").said] == [
        "it leans",
        "",
        "and it creaks",
    ]
    assert not (bakery / "docs/reading/2.md").exists()


def test_a_shown_thing_is_answered_in_words_alone_or_with_a_verdict(bakery: Path, capsys: pytest.CaptureFixture[str]):
    number = shown_and_said(bakery, capsys, ("words", "the second one"), ("fine", "and soon"))
    assert give(bakery, number, capsys, kind="words")[0] == 1

    assert desk.main(["wait", number, "--seconds", "20", "--gather", "0", "--path", str(bakery)]) == 0
    heard = capsys.readouterr().out
    assert f"THE USER on {number}: in their own words\n  | the second one\n" in heard
    assert f"THE USER on {number}: looked at it: fine\n  | and soon\n" in heard
    assert take(bakery, number=number) == 1  # there are words to read
    assert take(bakery, "--understood", "The second shelf.", number=number) == 0
    assert [(one.what, one.words) for one in desk_reading.read(bakery / "docs/reading/1.md").said] == [
        ("in their own words", "the second one"),
        ("looked at it: fine", "and soon"),
    ]
    # What the session then says it understood can be put right.
    assert give(bakery, number, capsys, kind="correction", words="the third")[0] == 0


def test_the_parts_of_a_shown_thing_are_accepted_one_by_one(bakery: Path, capsys: pytest.CaptureFixture[str]):
    for name in ("cat.png", "owl.png"):
        (bakery / name).write_bytes(plain(30))
    call = [
        "show",
        "Two animals",
        "--file",
        str(bakery / "cat.png"),
        "--file",
        str(bakery / "owl.png"),
        "--in-use",
        "in the shop",
    ]
    assert desk.main([*call, "--part", "Cat", "--path", str(bakery)]) == 1  # a name for each, or none
    assert desk.main([*call, "--part", "Cat", "--part", "Owl", "--path", str(bakery)]) == 0
    drawn, store = on_desk(bakery)
    [sight] = drawn["sights"]
    number = sight["id"]
    page = desk_page.project_page(drawn)
    assert "<b class=number>2</b> <b>Owl</b></p>" in page
    assert "<p class=part data-part=2 data-name='Owl'>" in page
    assert "sendpieces" in page

    assert give(bakery, number, capsys, kind="words", option="3+")[0] == 1
    assert give(bakery, number, capsys, kind="words", option="1+,2-", words="more cats")[0] == 0
    assert store.untaken()[number].all_words == "Accept: Cat\nRework: Owl\nmore cats"
    assert store.untaken()[number].you_said == "in your own words"
    assert take(bakery, "--understood", "Cats it is.", number=number) == 0
    [said] = desk_reading.read(bakery / "docs/reading/1.md").said
    assert [line for line in said.words.split("\n") if line] == ["Accept: Cat", "Rework: Owl", "more cats"]


def shown_in_parts(repo: Path, capsys: pytest.CaptureFixture[str], names: list[str], marked: str) -> str:
    """A sound for each name, shown, marked as the person marked it, and taken: the number of the shown thing."""
    call = ["show", "Crusts and crumbs", "--in-use", "in the game", "--path", str(repo)]
    for i, name in enumerate(names):
        (repo / f"{i}.wav").write_bytes(b"RIFF" + bytes([i]))
        flag = "--before" if name.startswith("-") else "--part"
        call += ["--file", str(repo / f"{i}.wav"), f"{flag}={name.removeprefix('-')}"]
    assert desk.main(call) == 0
    [sight] = on_desk(repo)[0]["sights"]
    assert give(repo, sight["id"], capsys, kind="words", option=marked, words="so")[0] == 0
    assert take(repo, "--understood", "Noted.", number=sight["id"]) == 0
    return str(sight["id"])


def reading_screen(repo: Path) -> str:
    return desk_page.project_page(on_desk(repo)[0]).split("<section class='screen piece'")[1].split("</section>")[0]


def test_a_piece_names_each_part_of_what_was_shown(bakery: Path, capsys: pytest.CaptureFixture[str]):
    names = ["Rye loaf, stone oven", "Seed roll [new try]", "-Old roll"]
    shown_in_parts(bakery, capsys, names, "1+,2-")

    piece = desk_reading.read(bakery / "docs/reading/1.md")
    assert [name for name, _ in piece.pictures] == [
        "Rye loaf, stone oven",
        "Seed roll (new try)",
        "Old roll, before",
    ]
    screen = reading_screen(bakery)
    assert "<b class=number>1</b> <b>Rye loaf, stone oven</b> <span class=cap>Accept</span></p>" in screen
    assert "<b class=number>2</b> <b>Seed roll (new try)</b> <span class=cap>Rework</span></p>" in screen
    assert "<b class=number>3</b> <b>Old roll, before</b></p>" in screen


def test_a_part_that_was_named_with_its_number_is_not_numbered_twice(bakery: Path, capsys: pytest.CaptureFixture[str]):
    shown_in_parts(bakery, capsys, ["1 Rye loaf", "2 Seed roll"], "2+")
    screen = reading_screen(bakery)
    assert "<b class=number>1</b> <b>Rye loaf</b></p>" in screen
    assert "<b class=number>2</b> <b>Seed roll</b> <span class=cap>Accept</span></p>" in screen


def test_a_record_that_has_the_title_for_every_name_still_tells_the_parts_apart(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    shown_in_parts(bakery, capsys, ["Rye loaf", "Seed roll"], "")
    file = bakery / "docs/reading/1.md"
    old = file.read_text(encoding="utf-8").replace("[Rye loaf]", "[Crusts and crumbs]")
    file.write_text(old.replace("[Seed roll]", "[Crusts and crumbs]"), encoding="utf-8")

    screen = reading_screen(bakery)
    assert "<p class=name><b class=number>1</b> </p>" in screen
    assert "<p class=name><b class=number>2</b> </p>" in screen


@pytest.mark.parametrize(
    ("stands", "left"), [("in-use", "stays"), ("", "not marked")], ids=["in use", "a card that never said"]
)
def test_what_was_sent_of_several_pieces_names_each(
    bakery: Path, stands: str, left: str, capsys: pytest.CaptureFixture[str]
):
    for name in ("cat.png", "owl.png"):
        (bakery / name).write_bytes(plain(30))
    files = [part for name in ("cat", "owl") for part in ("--file", str(bakery / f"{name}.png"), "--part", name)]
    assert desk.main(["show", "Two animals", *files, "--in-use", "in the shop", "--path", str(bakery)]) == 0
    store = on_desk(bakery)[1]
    [sight] = store.sights()
    store.keep_sight(replace(sight, stands=stands))  # "" only on a card of a version that did not ask
    assert desk.main(["subjects", "--path", str(bakery)]) == 0
    number = sight.id
    assert give(bakery, number, capsys, kind="wrong", option="2-")[0] == 0
    assert store.untaken()[number].you_said == f"cat {left}, owl rework"
    assert store.untaken()[number].all_words == "Rework: owl\nNot marked: cat"


@pytest.mark.parametrize(
    ("names", "marked"),
    [
        (["--before", "Old", "--part", "New"], []),
        (["--part", "Before", "--part", "Now"], []),  # a card made before --before was there
        (["--before", "Old", "--part", "Cat", "--part", "Owl"], [2, 3]),
        (["--part", "Loud, before", "--part", "Loud, now", "--part", "Shy"], [2, 3]),
    ],
    ids=["one old and one new", "named before", "two things and an old one", "pairs"],
)
def test_what_is_only_there_to_compare_with_has_no_like_and_no_no(bakery: Path, names: list[str], marked: list[int]):
    files: list[str] = []
    for i in range(len(names) // 2):
        (bakery / f"{i}.png").write_bytes(plain(30))
        files += ["--file", str(bakery / f"{i}.png")]
    assert desk.main(["show", "The bay", *files, *names, "--in-use", "in the shop", "--path", str(bakery)]) == 0
    page = desk_page.project_page(on_desk(bakery)[0])
    for number, name in enumerate(names[1::2], 1):
        assert f"<b class=number>{number}</b> <b>{name}</b></p>" in page
        assert (f"<p class=part data-part={number} " in page) == (number in marked)


@pytest.mark.parametrize(
    ("kind", "read_back"), [("fine", "The new one stays"), ("wrong", "Rework the new one")], ids=["accept", "rework"]
)
def test_an_accepted_or_reworked_thing_says_which_version_stays(
    bakery: Path, capsys: pytest.CaptureFixture[str], kind: str, read_back: str
):
    number = shown_and_said(bakery, capsys, (kind, "and so"), stands=("--in-use", "in the shop"))
    assert on_desk(bakery)[1].untaken()[number].you_said == read_back


def test_a_shown_thing_leaves_the_page_and_what_was_said_stays(bakery: Path, capsys: pytest.CaptureFixture[str]):
    number = shown_and_said(bakery, capsys, ("words", "not this"))
    unshow = ["unshow", number, "--path", str(bakery)]
    assert desk.main(unshow) == 1  # nobody has read it yet
    assert take(bakery, "--understood", "Something else.", number=number) == 0
    assert desk.main(unshow) == 0

    drawn, store = on_desk(bakery)
    assert drawn["sights"] == []
    assert [one.words for one in store.all_taken(number)] == ["not this"]
    assert (bakery / "docs/reading/1.md").is_file()
    assert desk.main(unshow) == 1


@pytest.mark.parametrize(
    ("holds", "closed", "waits", "stopped"),
    [
        (["the sign"], 0.0, False, True),
        ([], 0.0, True, False),
        (["the sign"], 5.0, False, False),
        (["the sign"], 5.0, True, True),
    ],
    ids=["work held", "nothing held, though one waits", "the asker has ended", "another waits for it"],
)
def test_a_question_holds_work_up_while_somebody_is_there_to_be_held(
    tmp_path: Path, holds: list[str], closed: float, waits: bool, stopped: bool
):
    store = state.Store(tmp_path)
    jobs = {"joiner": desk_news.Job(closed, 0)}
    drawn = {"questions": {"1": {"holds_up": holds, "asked_by": "joiner"}}}
    with store.waiting(["1"] if waits else ["2"], "joiner"):
        assert desk_listen._stopped(drawn, store, jobs) == (["1"] if stopped else [])


def shelf_call(repo: Path, *stands: str) -> list[str]:
    reply = repo / "reply.md"
    reply.write_text("The shelf stands.", encoding="utf-8")
    return ["show", "The new shelf", "--text", str(reply), *stands, "--path", str(repo)]


@pytest.mark.parametrize(
    ("stands", "card"),
    [
        (
            ["--in-use", "in the shop."],
            ["Already in use: in the shop.", "the new one stays.", "<b>Accept:</b>", "<b>Rework:</b>"],
        ),
        (
            ["--not-in-use", "the next opening"],
            [
                "Made, not in use yet. What puts it there: the next opening.",
                "still puts it there",
                "<b>Accept:</b>",
                "<b>Rework:</b>",
                "data-said='The new one stays'",
            ],
        ),
        (["--to-read"], ["Only to read", "it stays unread.", "<b>Fine:</b>", "<b>Wrong:</b>"]),
    ],
    ids=["in use", "not yet", "to read"],
)
def test_a_shown_thing_says_where_it_stands_and_what_an_answer_does(bakery: Path, stands: list[str], card: list[str]):
    assert desk.main(shelf_call(bakery, *stands)) == 0
    page = desk_page.project_page(on_desk(bakery)[0])
    for words in (*card, "<b>No answer:</b>"):
        assert words in page
    assert "nothing is asked" not in page


@pytest.mark.parametrize(
    ("stands", "error"),
    [
        ([], "say where it stands"),
        (["--to-read", "--part", "Shelf"], "is no reading"),
        (["--to-read", "--in-use", "in the shop"], "say where it stands"),
        (["--in-use", " "], "--in-use takes from 1 to"),
        (["--not-in-use", "your yes"], "decisions.py new"),
    ],
    ids=["none", "parts to read", "two", "empty", "waits for their yes"],
)
def test_a_thing_is_not_shown_without_saying_where_it_stands(
    bakery: Path, capsys: pytest.CaptureFixture[str], stands: list[str], error: str
):
    assert desk.main(shelf_call(bakery, *stands)) == 1
    assert error in capsys.readouterr().err
    assert on_desk(bakery)[0]["sights"] == []


def test_where_a_shown_thing_stands_is_set_later_and_its_answers_stay(bakery: Path, capsys: pytest.CaptureFixture[str]):
    number = shown_and_said(bakery, capsys, ("words", "the second one"))
    drawn, store = on_desk(bakery)
    file = store.home / "sights" / f"{number}.json"
    old = json.loads(file.read_text(encoding="utf-8"))
    del old["stands"], old["where"]  # as it was kept before this was asked for
    file.write_text(json.dumps(old), encoding="utf-8")
    assert "Not said whether this is in use." in desk_page.project_page(on_desk(bakery)[0])

    waiting = store.untaken()[number]
    assert desk.main(["stands", number, "--desk", store.home.name, "--in-use", "in the shop"]) == 0
    drawn = json.loads((store.home / "screens.json").read_text(encoding="utf-8"))
    assert "Already in use: in the shop." in desk_page.project_page(drawn)
    assert store.untaken() == {number: waiting}
    assert desk.main(["stands", "s000000", "--to-read", "--path", str(bakery)]) == 1


@pytest.mark.parametrize("store_there", [True, False], ids=["a store", "no store"])
def test_a_published_repo_keeps_what_was_shown_out_of_itself(
    bakery: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    *,
    store_there: bool,
):
    monkeypatch.setattr(desk, "published", lambda _folder: True)
    if store_there:
        (tmp_path / "plans").mkdir()
    number = shown_and_said(bakery, capsys, ("wrong", "my own private words"))
    assert take(bakery, "--understood", "The shelf is straightened.", number=number) == 0

    [file] = (tmp_path / "plans" if store_there else bakery / "docs/reading").rglob("1.md")
    text = file.read_text(encoding="utf-8")
    assert file.is_relative_to(tmp_path / "plans" / "_reading") == store_there
    assert ("my own private words" in text) == store_there
    assert ("The shelf stands." in text) == store_there
    assert "The shelf is straightened." in text


def write_piece(repo: Path, *, title: str = "Three ovens compared", decision: str = "") -> int:
    """A piece about ovens, with a long page that shows a picture and a picture for the short version. No command
    writes one any more: these are the files that are there from before."""
    (repo / "docs/studies").mkdir(exist_ok=True)
    (repo / "docs/studies/oven.png").write_bytes(plain(30))
    (repo / "docs/studies/ovens.md").write_text(
        "# Ovens\n\nThe long story of the stone oven.\n\n![The stone oven](oven.png)\n", encoding="utf-8"
    )
    picture = desk_screens.keep_picture(desk_screens.pictures_of(repo), repo / "docs/studies/oven.png")
    front = {"day": TODAY, "labels": "ovens, heat", "asked-by": "baker-job", "sure": "leaning"}
    front |= {"page": "docs/studies/ovens.md", "decisions": decision}
    folder = repo / "docs/reading"
    folder.mkdir(exist_ok=True)
    number = desk_reading.next_number(folder, [])
    note = "The stone oven bakes best.\n\n- It holds its heat."
    path = folder / f"{number}.md"
    desk_reading.save(desk_reading.Piece(number, title, path, front, note, ((title, picture),)))
    return 0


def test_a_piece_of_reading_has_a_short_version_and_a_lasting_name(bakery: Path, capsys: pytest.CaptureFixture[str]):
    assert write_piece(bakery, decision="1") == 0
    piece = desk_reading.read(bakery / "docs/reading/1.md")
    assert piece.front["page"] == "docs/studies/ovens.md"
    assert desk_reading.sentence_and_points(piece.note) == ("The stone oven bakes best.", ["It holds its heat."])

    drawn, _ = on_desk(bakery)
    found = drawn["reading"]["1"]
    assert (found["labels"], found["unread"], found["faults"]) == (["ovens", "heat"], True, [])
    assert found["decisions"] == [{"id": "1", "title": "The bread oven"}]
    [item] = [item for item in listed_on(desk_page.project_page(drawn)) if item.get("piece")]
    assert (item["sign"], item["labels"]["feature"], item["labels"]["session"]) == ("unread", "ovens", "baker-job")
    assert all(word in item["find"] for word in ("reading 1", "heat", "stone oven", "bakery"))

    page = desk_page.project_page(drawn)
    screen = page[page.index("class='screen piece'") :].split("</section>")[0]
    assert "Reading 1</b> Three ovens compared" in screen
    assert "Fairly sure" in screen
    assert "The long story" not in screen  # one press behind, and only the repo holds it
    assert 'href="source?id=r-1"' in screen
    question = page[page.index('id="q1"') : page.index("id=entry")]
    assert "<a href='#qr-1'>1. Three ovens compared</a>" in question

    assert desk.main(["readings", "OVEN", "stone", "--path", str(bakery)]) == 0
    assert "reading 1" in capsys.readouterr().out
    assert desk.main(["readings", "rye", "--path", str(bakery)]) == 0
    assert capsys.readouterr().out == ""


def test_a_long_short_version_is_reported(bakery: Path):
    points = "\n".join(f"- {one}" for one in "abcdef")
    piece = desk_reading.Piece("1", "Ovens", None, {}, f"Stone.\n\n{points}")
    assert desk_reading.faults(piece) == ["it has 6 points, at most 5"]


def test_a_piece_and_what_rests_on_it_link_both_ways(bakery: Path):
    assert write_piece(bakery) == 0
    record = (bakery / "docs/decisions/1.md").read_text(encoding="utf-8")
    (bakery / "docs/decisions/1.md").write_text(
        record.replace("## Options", "Reading 1 has the figures.\n\n## Options"), encoding="utf-8"
    )
    (bakery / "plans").mkdir()
    (bakery / "plans/2026-01-01-ovens.md").write_text("# Ovens\n\nSee docs/reading/1.md.\n", encoding="utf-8")
    found = on_desk(bakery)[0]["reading"]["1"]
    assert [one["id"] for one in found["decisions"]] == ["1"]
    assert found["plans"] == ["plans/2026-01-01-ovens.md"]


def test_what_is_said_on_a_piece_goes_into_it_and_it_stays(bakery: Path, capsys: pytest.CaptureFixture[str]):
    assert write_piece(bakery) == 0
    assert give(bakery, "r-1", capsys, kind="option", option="A")[0] == 1
    assert give(bakery, "r-2", capsys, kind="more")[0] == 1
    assert give(bakery, "r-1", capsys, kind="words", words="and the steel one?")[0] == 0
    drawn, _ = on_desk(bakery)
    assert drawn["reading"]["1"]["said"][-1]["words"] == "and the steel one?"
    assert take(bakery, number="r-1") == 1
    assert take(bakery, "--understood", "Compare the steel one too.", number="r-1") == 0

    [said] = desk_reading.read(bakery / "docs/reading/1.md").said
    assert (said.words, said.understood) == ("and the steel one?", "Compare the steel one too.")
    drawn, _ = on_desk(bakery)
    assert [one["words"] for one in drawn["reading"]["1"]["said"]] == ["and the steel one?"]
    assert drawn["reading"]["1"]["unread"] is True  # asking about it is not having read it


def test_a_piece_stays_unread_until_they_mark_it(bakery: Path):
    assert write_piece(bakery) == 0
    drawn, _ = on_desk(bakery)
    home = f"/{desk_screens.project_of(bakery).home.name}/"
    with listening() as server:
        assert ask(server, f"{home}read", {"id": "r-9"})[0] == 404
        assert ask(server, f"{home}read", {"id": "r-1"})[0] == 204
        assert on_desk(bakery)[0]["reading"]["1"]["unread"] is True  # it was only opened
        opened = json.loads(ask(server, f"{home}status")[1])["pieces"]["r-1"]
        assert (opened["read"], opened["opened"]) == (False, True)
        assert ask(server, f"{home}mark", {"id": "r-1", "read": False})[0] == 204
        assert on_desk(bakery)[0]["reading"]["1"]["unread"] is True
        assert ask(server, f"{home}mark", {"id": "r-1", "read": True})[0] == 204
        status = json.loads(ask(server, f"{home}status")[1])
        code, long, _ = ask(server, f"{home}source?id=r-1")
        address = re.search(rb'<img src="([^"]+)"', long)
        assert address is not None
        picture = ask(server, html.unescape(address[1].decode()))
    assert status["reading"] == {"r-1": drawn["reading"]["1"]["mark"]}
    assert (code, b"The long story of the stone oven." in long) == (200, True)
    assert (picture[0], picture[1]) == (200, plain(30))
    assert on_desk(bakery)[0]["reading"]["1"]["unread"] is False

    file = bakery / "docs/reading/1.md"
    file.write_text(file.read_text(encoding="utf-8").replace("bakes best", "bakes well"), encoding="utf-8")
    assert on_desk(bakery)[0]["reading"]["1"]["unread"] is True


def on_piece(repo: Path, number: str = "1") -> dict[str, list[dict[str, str]]]:
    drawn, store = on_desk(repo)
    return desk_screens.piece_states(drawn, store)[number]


def two_pieces(repo: Path) -> None:
    assert write_piece(repo) == 0
    assert write_piece(repo, title="Where the rye comes from") == 0


def test_what_opening_alone_had_marked_is_started_and_unread(bakery: Path):
    assert write_piece(bakery) == 0
    drawn, store = on_desk(bakery)
    record = store.home / "opened/1.json"  # as the code before "Mark as read" wrote it
    record.parent.mkdir(exist_ok=True)
    record.write_text(json.dumps({"mark": drawn["reading"]["1"]["mark"], "at": "2026-12-30T10:00:00+00:00"}))
    found = on_piece(bakery)
    assert (found["read"], found["opened"], found["opened_at"]) == (False, True, "2026-12-30T10:00:00+00:00")
    assert on_desk(bakery)[0]["reading"]["1"]["unread"] is True
    assert record.is_file()


def test_what_is_sent_on_a_piece_is_never_overwritten_and_says_how_it_stands(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    assert write_piece(bakery) == 0
    assert give(bakery, "r-1", capsys, kind="words", words="study the steel one")[0] == 0
    assert give(bakery, "r-1", capsys, kind="words", words="and the clay one")[0] == 0
    assert [(one["words"], one["state"]) for one in on_piece(bakery)["prompts"]] == [
        ("study the steel one", "sent"),
        ("and the clay one", "sent"),
    ]
    assert desk.main(["wait", "--who", "baker-job", "--gather", "0", "--path", str(bakery)]) == 0
    heard = capsys.readouterr().out
    assert "study the steel one" in heard
    assert "and the clay one" in heard

    assert take(bakery, "--understood", "Two more ovens.", number="r-1") == 0
    assert [one["state"] for one in on_piece(bakery)["prompts"]] == ["taken", "taken"]
    assert give(bakery, "r-1", capsys, kind="words", words="and a third thing")[0] == 0
    assert write_piece(bakery, title="Steel and clay ovens") == 0
    follow_up = bakery / "docs/reading/2.md"
    linked = desk_reading.add_link(desk_reading.read(follow_up), "1", "Three ovens compared", answers=True)
    desk_reading.save(linked)
    assert desk.main(["say", "r-1", "--state", "done", "--path", str(bakery)]) == 0
    assert [one["state"] for one in on_piece(bakery)["prompts"]] == ["done", "done", "sent"]
    assert [(one["number"], one["how"]) for one in on_piece(bakery)["back"]] == [("2", "answers")]
    assert [(one["number"], one["how"]) for one in on_piece(bakery, "2")["links"]] == [("1", "answers")]
    assert "- Answers [[./1|Three ovens compared]]" in (bakery / "docs/reading/2.md").read_text(encoding="utf-8")

    assert take(bakery, "--understood", "The third too.", number="r-1") == 0
    assert desk.main(["say", "r-1", "--state", "done", "--path", str(bakery)]) == 0
    assert [one["state"] for one in on_piece(bakery)["prompts"]] == ["done", "done", "done"]


def test_taking_back_on_a_piece_takes_the_last_send_alone(bakery: Path, capsys: pytest.CaptureFixture[str]):
    assert write_piece(bakery) == 0
    for words in ("first", "second"):
        assert give(bakery, "r-1", capsys, kind="words", words=words)[0] == 0
    assert on_desk(bakery)[1].withdraw("r-1")
    assert [one["words"] for one in on_piece(bakery)["prompts"]] == ["first"]


def test_a_link_from_the_page_shows_at_once_and_is_written_when_taken(bakery: Path, capsys: pytest.CaptureFixture[str]):
    two_pieces(bakery)
    assert give(bakery, "r-1", capsys, kind="link", option="1")[0] == 1
    assert give(bakery, "r-1", capsys, kind="link", option="9")[0] == 1
    assert give(bakery, "r-1", capsys, kind="link", option="2")[0] == 0
    assert [(one["number"], one["pending"]) for one in on_piece(bakery)["links"]] == [("2", True)]
    assert [(one["number"], one["pending"]) for one in on_piece(bakery, "2")["back"]] == [("1", True)]

    assert take(bakery, number="r-1") == 0  # a link needs no words of the session's
    assert "- [[./2|Where the rye comes from]]" in (bakery / "docs/reading/1.md").read_text(encoding="utf-8")
    assert [(one["number"], one["pending"]) for one in on_piece(bakery)["links"]] == [("2", False)]
    assert [one["number"] for one in on_piece(bakery, "2")["back"]] == ["1"]


def test_a_session_links_pieces_and_a_wikilink_is_a_way_on_the_page(bakery: Path):
    two_pieces(bakery)
    assert desk.main(["link", "2", "1", "--path", str(bakery)]) == 0
    assert desk.main(["link", "2", "1", "--path", str(bakery)]) == 0  # once is enough
    piece = desk_reading.read(bakery / "docs/reading/2.md")
    assert piece.links == ("- [[./1|Three ovens compared]]",)
    assert desk_reading.parse(desk_reading.render(piece), "2", piece.path) == piece

    file = bakery / "docs/reading/1.md"
    file.write_text(file.read_text(encoding="utf-8") + "\n## Text\n\nAs [[2|the rye one]] says.\n", encoding="utf-8")
    assert [one["number"] for one in on_piece(bakery)["links"]] == ["2"]
    page = desk_page.project_page(on_desk(bakery)[0])
    screen = page[page.index("data-id='r-1'") :].split("</section>")[0]
    assert "<a class=wiki href='#qr-2'>the rye one</a>" in screen


def test_what_another_tool_adds_to_the_frontmatter_stays(bakery: Path):
    two_pieces(bakery)
    file = bakery / "docs/reading/1.md"
    added = "read: 2026-12-30\ntags:\n  - ovens\n  - heat\n"
    text = file.read_text(encoding="utf-8").replace("labels: ovens, heat\n", "labels:\n  - ovens\n  - heat\n")
    file.write_text(text.replace("---\n", "---\n" + added, 1), encoding="utf-8")
    assert desk.main(["link", "1", "2", "--path", str(bakery)]) == 0
    written = file.read_text(encoding="utf-8")
    assert added in written
    assert "labels: ovens, heat" in written


@pytest.mark.parametrize(
    ("who", "writer_waits", "writer_at_work", "hears"),
    [
        ("baker-job", False, True, True),  # the writer itself
        ("other", True, True, False),  # the writer listens
        ("other", False, True, False),  # the writer is at work: it has a moment to come back
        ("other", False, False, True),  # the writer is gone
    ],
)
def test_what_is_sent_on_a_piece_reaches_its_writer_and_else_whoever_waits(
    bakery: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    *,
    who: str,
    writer_waits: bool,
    writer_at_work: bool,
    hears: bool,
):
    assert write_piece(bakery) == 0
    assert give(bakery, "r-1", capsys, kind="more")[0] == 0
    jobs = {"baker-job": desk_news.Job(0.0, 0, "baker-job")} if writer_at_work else {}
    monkeypatch.setattr(desk.desk_news, "jobs", lambda: jobs)
    store = on_desk(bakery)[1]
    with store.waiting([], "baker-job" if writer_waits else "nobody-in-particular"):
        assert bool(desk._news(store, [], who, bakery)) is hears


def test_a_writer_that_stays_away_does_not_keep_what_is_sent(
    bakery: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    assert write_piece(bakery) == 0
    assert give(bakery, "r-1", capsys, kind="more")[0] == 0
    monkeypatch.setattr(desk.desk_news, "jobs", lambda: {"baker-job": desk_news.Job(0.0, 0, "baker-job")})
    monkeypatch.setattr(desk, "WRITERS_TIME", -1.0)
    assert desk._news(on_desk(bakery)[1], [], "other", bakery)


def test_a_text_can_be_read_there_and_brings_nothing_that_runs(bakery: Path, capsys: pytest.CaptureFixture[str]):
    reply = bakery / "reply.md"
    show = ["show", "What the baker left", "--to-read", "--path", str(bakery)]
    assert desk.main(show) == 1
    assert desk.main([*show, "--text", str(reply)]) == 1
    reply.write_text("", encoding="utf-8")
    assert desk.main([*show, "--text", str(reply)]) == 1
    assert "reply.md is empty" in capsys.readouterr().err
    reply.write_text("## Done\n\n- the **rye** loaf\n\n<script>alert(1)</script>\n", encoding="utf-8")
    assert desk.main([*show, "--text", str(reply)]) == 0
    reply.unlink()
    page = desk_page.project_page(on_desk(bakery)[0])
    sight = page[page.index("class='screen sight'") :].split("</section>")[0]
    assert "<b>rye</b>" in sight
    assert "<script>" not in sight
    assert "class=pic" not in sight


def test_words_that_nobody_took_are_not_said_to_be_done(bakery: Path, capsys: pytest.CaptureFixture[str]):
    number = shown_and_said(bakery, capsys, ("words", "not this"))
    capsys.readouterr()
    assert desk.main(["say", number, "--state", "done", "--path", str(bakery)]) == 1
    assert f"crowley.py take {number}" in capsys.readouterr().err
    assert on_desk(bakery)[1].receipt(number) is None

    assert take(bakery, "--understood", "Something else.", number=number) == 0
    assert desk.main(["say", number, "--state", "done", "--path", str(bakery)]) == 0


def test_a_receipt_is_held_short(bakery: Path, capsys: pytest.CaptureFixture[str]):
    give(bakery, "1", capsys, kind="option", option="A")
    path = str(bakery)
    assert desk.main(["say", "1", "--path", path, "--doing", "word " * 26]) == 1
    assert "--doing has 26 words, at most 25" in capsys.readouterr().err
    assert desk.main(["say", "1", "--path", path, "--choice", "Yes"]) == 1
    assert desk.main(["say", "1", "--path", path, "--doing", "The oven is ordered.", "--state", "doing"]) == 0
    assert on_desk(bakery)[0]["receipts"]["1"]["doing"] == "The oven is ordered."


@pytest.mark.parametrize(
    ("answers", "said"),
    [
        (["2026-12-01 by the user: A\n\n> yes"], ("Stone", False)),
        (["2026-12-01 by the user: A\n\n> the stone one, it smells right"], ("the stone one, it smells right", True)),
        (["2026-12-01 by the user\n\n> " + "word " * 13], ("word " * 11 + "word\u2026", True)),
        (
            ["2026-12-01 by the user: B", "2026-12-20 by agent: A\n\nTaken, since it is cheap to undo."],
            ("Steel", False),
        ),
        (["2026-12-20 by agent: A\n\nSettled by what came later."], None),
        (["2026-12-20 by the user\n\nOnly what an agent made of it."], None),
    ],
)
def test_a_subject_opens_with_the_persons_own_last_answer(bakery: Path, answers: list[str], said):
    text = about("ovens") + "".join(f"\n## Answered {answer}\n" for answer in answers)
    text = text.replace("**A, The stone oven**", "**A, The stone oven** (Stone)", 1) if "(Stone)" not in text else text
    (bakery / "docs/decisions/2.md").write_text(text, encoding="utf-8")
    [subject] = on_desk(bakery)[0]["subjects"]
    last = subject["last"]
    assert ((last["said"], last["own"]) if last else None) == said


def test_questions_that_belong_together_stand_under_one_heading(bakery: Path):
    folder = bakery / "docs/decisions"
    for number, topic in enumerate(("flour", "salt", "yeast", "flags", "bells", "doors"), 2):
        (folder / f"{number}.md").write_text(about(topic), encoding="utf-8")
    (folder / "flour.md").write_text("---\ngroup: What goes in\n---\n\n# Flour\n", encoding="utf-8")
    file = bakery / "extras.json"
    questions = {"3": {"group": "What goes in"}, "4": {"group": "What goes in"}}
    file.write_text(json.dumps({"schema": "desk/1", "questions": questions}), encoding="utf-8")
    desk_screens.refresh(bakery, str(file))
    drawn, _ = on_desk(bakery)
    found = [(subject["title"], subject["questions"]) for subject in drawn["subjects"]]
    assert found == [("What goes in", ["2", "3", "4"]), ("One question each", ["1", "5", "6", "7"])]
    features = {item["id"]: item["labels"]["feature"] for item in listed_on(desk_page.project_page(drawn))}
    assert features["3"] == "What goes in"
    assert features["6"] == "Bells"


def test_two_single_questions_keep_their_own_headings(bakery: Path):
    (bakery / "docs/decisions/2.md").write_text(about("flour"), encoding="utf-8")
    assert [subject["title"] for subject in on_desk(bakery)[0]["subjects"]] == ["Flour", "Ovens"]


def test_only_the_person_takes_an_answer_back_and_only_until_it_is_read(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    home = f"/{desk_screens.project_of(bakery).home.name}/"
    give(bakery, "1", capsys, kind="option", option="A")
    # A question that is reworded leaves the answer where it is.
    assert decisions.main(["set", "1", "--short", "Which oven for cake?", "--path", str(bakery)]) == 0
    store = on_desk(bakery)[1]
    assert store.untaken()["1"].option == "A"
    with listening() as server:
        assert ask(server, f"{home}withdraw", {"id": "1"})[0] == 204
        assert store.untaken() == {}
        assert take(bakery) == 1
        give(bakery, "1", capsys, kind="option", option="B")
        assert take(bakery) == 0
        code, said, _ = ask(server, f"{home}withdraw", {"id": "1"})
    assert code == 400
    assert "read already" in json.loads(said)["error"]
    assert [answer.option for answer in answers_in(bakery)] == ["B"]


def test_pictures_come_with_all_that_is_needed_to_draw_them(bakery: Path):
    picture = bakery / "stone.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR\0\0\0\x20\0\0\0\x10")
    stone = {"alt": "An oven", "heading": "As built", "crop": [0, 0, 0.5, 1], "views": {"day": "stone.png"}}
    question = {"options": {"A": {"picture": "stone"}}, "switch": ["day"]}
    file = bakery / "extras.json"
    file.write_text(
        json.dumps({"schema": "desk/1", "questions": {"1": question}, "pictures": {"stone": stone}}), encoding="utf-8"
    )
    desk_screens.refresh(bakery, str(file))
    drawn = on_desk(bakery)[0]
    assert drawn["questions"]["1"]["options"][0]["picture"] == "stone"
    assert drawn["pictures"]["stone"] == {
        "alt": "An oven",
        "caption": "",
        "heading": "As built",
        "crop": [0.0, 0.0, 0.5, 1.0],
        "views": {"day": {"file": str(picture.resolve()), "width": 32, "height": 16}},
    }


def with_pictures(repo: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, str]:
    """The question with a picture for each option, kept outside the repo; gives the line for each."""
    lines: dict[str, str] = {}
    for key in "AB":
        file = repo.parent / f"{key}.png"
        file.write_bytes(OVENS[key])
        capsys.readouterr()
        flags = ["--shows", f"Oven {key}", "--made-by", "inv draw.ovens"]
        assert desk.main(["keep", str(file), "--path", str(repo), *flags]) == 0
        lines[key] = capsys.readouterr().out.strip()
        file.unlink()
    path = repo / "docs/decisions/1.md"
    table = f"\n|  | A | B |\n| --- | --- | --- |\n| Look | {lines['A']} | {lines['B']} |\n\nRecommended:"
    path.write_text(path.read_text(encoding="utf-8").replace("\nRecommended:", table), encoding="utf-8")
    return lines


def test_a_kept_picture_is_shown_from_outside_the_repo(bakery: Path, capsys: pytest.CaptureFixture[str]):
    lines = with_pictures(bakery, capsys)
    assert lines["A"].startswith("![Oven A](pic:")
    assert lines["A"].endswith('.png "inv draw.ovens")')
    drawn, _ = on_desk(bakery)
    name = drawn["questions"]["1"]["options"][0]["picture"]
    file = Path(drawn["pictures"][name]["views"][""]["file"])
    assert file.read_bytes() == OVENS["A"]
    assert not file.is_relative_to(bakery)

    file.unlink()
    assert desk.main(["check", "--path", str(bakery)]) == 1
    assert "is not there" in capsys.readouterr().out


def test_only_pictures_of_what_was_not_chosen_go_and_only_later(
    bakery: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    with_pictures(bakery, capsys)
    folder = desk_screens.pictures_of(bakery)
    both = sorted(OVENS.values())
    clean = ["clean", "--path", str(bakery), "--apply"]
    path = bakery / "docs/decisions/1.md"
    open_text = path.read_text(encoding="utf-8")

    def left(today: str) -> list[bytes]:
        monkeypatch.setattr(desk.plans, "today", lambda: today)
        assert desk.main(clean) == 0
        return sorted(file.read_bytes() for file in folder.iterdir())

    assert left("2027-12-25") == both  # nobody has answered yet
    path.write_text(open_text + "\n## Answered 2026-12-01 by the user: A\n", encoding="utf-8")
    assert left("2026-12-15") == both
    (bakery / "docs/decisions/2.md").write_text(open_text, encoding="utf-8")
    assert left("2026-12-16") == both  # another question shows the same
    (bakery / "docs/decisions/2.md").unlink()
    assert left("2026-12-16") == [OVENS["A"]]


def test_words_already_sent_come_back_as_said_and_not_as_a_draft(bakery: Path, capsys: pytest.CaptureFixture[str]):
    give(bakery, "1", capsys, kind="words", words="what does stone cost?")
    assert take(bakery, "--understood", "The price is in the table now.", *mended(bakery)) == 0
    assert decisions.main(["set", "1", "--short", "Which oven, at these prices?", "--path", str(bakery)]) == 0
    drawn, store = on_desk(bakery)
    assert drawn["questions"]["1"]["said_before"][0]["words"] == "what does stone cost?"
    assert store.read_draft("1") == {}


def test_a_half_typed_answer_outlives_other_words_for_the_question(bakery: Path):
    _, store = on_desk(bakery)
    store.draft("1", {"option": "", "words": "half a sen"})
    assert decisions.main(["set", "1", "--short", "Which oven, really?", "--path", str(bakery)]) == 0
    assert on_desk(bakery)[1].read_draft("1")["words"] == "half a sen"


def test_a_reply_after_the_answer_is_added_to_it(bakery: Path, capsys: pytest.CaptureFixture[str]):
    give(bakery, "1", capsys, kind="option", option="A")
    assert take(bakery) == 0
    assert desk.main(["say", "1", "--path", str(bakery), "--ask", "With a door?", "--choice", "Yes"]) == 0
    assert give(bakery, "1", capsys, kind="reply", words="Yes, a red one", about="With a door?")[0] == 0
    assert take(bakery) == 1
    assert 'THE USER on 1: answers your question "With a door?"' in capsys.readouterr().out
    assert take(bakery, "--understood", "The door is red.") == 0
    first, second = answers_in(bakery)
    assert (first.option, first.words) == ("A", "")
    assert (second.option, second.exact, second.words) == ("A", False, "Yes, a red one")


def test_a_correction_before_anybody_has_read_the_answer_does_not_replace_it(
    bakery: Path, capsys: pytest.CaptureFixture[str]
):
    give(bakery, "1", capsys, kind="option", option="B", words="but smaller")
    give(bakery, "1", capsys, kind="correction", words="much smaller")
    waits = on_desk(bakery)[1].untaken()["1"]
    assert (waits.kind, waits.option, waits.words) == ("option", "B", "but smaller\n\nmuch smaller")


def test_nothing_is_added_to_an_answer_that_was_never_given(bakery: Path, capsys: pytest.CaptureFixture[str]):
    assert give(bakery, "1", capsys, kind="reply", words="yes")[0] == 1
    assert on_desk(bakery)[1].untaken() == {}


EXPLAINED = """\
Some background.

### Stone holds its heat

It stays warm for hours, so the last loaf needs no more wood.

![The stone oven, cut open](stone.png)

"""


def test_a_record_can_explain_before_it_asks(bakery: Path):
    (bakery / "stone.png").write_bytes(b"not looked into")
    path = bakery / "docs/decisions/1.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("## Options", f"{EXPLAINED}## Options"), encoding="utf-8")
    assert decisions.reads_back(decisions.load(path.parent, bakery).by_id["1"])
    question = on_desk(bakery)[0]["questions"]["1"]
    assert question["context"] == "Some background."
    assert question["show"] == []
    [part] = question["explains"]
    assert (part["title"], part["pictures"]) == ("Stone holds its heat", ["stone.png"])
    assert part["words"] == "It stays warm for hours, so the last loaf needs no more wood."


def test_an_explanation_needs_a_picture(shop: Path):
    part = "### Stone holds its heat\n\nIt stays warm.\n\n## Options"
    assert why_not(shop, GOOD.replace("## Options", part)) == ["'Stone holds its heat' explains without a picture"]


def test_what_was_given_says_in_words_what_was_asked_and_chosen(bakery: Path, capsys: pytest.CaptureFixture[str]):
    give(bakery, "1", capsys, kind="option", option="B")
    assert take(bakery) == 0
    [given] = on_desk(bakery)[1].since(0)
    label = on_desk(bakery)[1].taken("1").said
    assert given.said == label != ""
    assert given.short != ""


# ---------------------------------------------------------------- the page and its listener


@contextmanager
def listening(only: str = "", idle: float = 3600.0) -> Generator[desk_listen.Listener, None, None]:
    """A listener on a port that is free, in a thread."""
    server = desk_listen.Listener(only, 0, idle)
    thread = threading.Thread(target=lambda: server.run(every=0.05), daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join(40)
        assert not thread.is_alive()


def ask(server, path: str, sent: object = None, **headers: str) -> tuple[int, bytes, Mapping[str, str]]:
    """A request as the page makes it, unless a header says otherwise."""
    connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    given = {"Host": server.address}
    if sent is not None:
        given |= {"Origin": f"http://{server.address}", "Content-Type": "application/json"}
    body = None if sent is None else json.dumps(sent).encode("utf-8")
    given |= {name.replace("_", "-"): value for name, value in headers.items()}
    connection.request("GET" if sent is None else "POST", path, body=body, headers=given)
    answer = connection.getresponse()
    read = answer.read()
    connection.close()
    return answer.status, read, dict(answer.getheaders())


def test_an_answer_over_the_page_is_kept_and_a_stale_one_is_not(bakery: Path):
    drawn, store = on_desk(bakery)
    home = f"/{desk_screens.project_of(bakery).home.name}/"
    with listening() as server:
        code, page, headers = ask(server, home)
        assert code == 200
        assert f'id="q{home[1:]}1"'.encode() in page
        assert "script-src 'self'" in headers["Content-Security-Policy"]
        stale = {"id": "1", "kind": "option", "option": "A", "to": "0000000000"}
        code, said, _ = ask(server, f"{home}give", stale)
        assert (code, json.loads(said)) == (409, {"to": drawn["questions"]["1"]["to"]})
        assert ask(server, f"{home}give", {**stale, "to": drawn["questions"]["1"]["to"], "option": "Z"})[0] == 400
        assert store.untaken() == {}
        assert ask(server, f"{home}give", {**stale, "to": drawn["questions"]["1"]["to"]})[0] == 200
        status = json.loads(ask(server, f"{home}status")[1])
        together = json.loads(ask(server, "/status")[1])
    assert store.untaken()["1"].front == "page"
    assert list(together["given"]) == [f"{home[1:]}1"]
    assert [entry["id"] for entry in together["after"]] == [f"{home[1:]}1"]
    assert list(status["given"]) == ["1"]
    assert [entry["state"] for entry in status["after"]] == ["sent"]


def test_two_writes_at_one_moment_both_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Windows' clock gives two writers the same time, so nothing of a write may be named by it alone."""
    file, move = tmp_path / "screens.json", state._move

    def another_in_between(source: Path, target: Path) -> None:
        monkeypatch.setattr(state, "_move", move)
        state.write_json(target, {"by": "the other"})
        move(source, target)

    monkeypatch.setattr(state.time, "time_ns", lambda: 1)
    monkeypatch.setattr(state, "_move", another_in_between)
    state.write_json(file, {"by": "the first"})
    assert state.read_json(file) == {"by": "the first"}


def test_a_press_that_cannot_be_written_is_answered(bakery: Path, monkeypatch: pytest.MonkeyPatch):
    drawn, _ = on_desk(bakery)
    sent = {"id": "1", "kind": "option", "option": "A", "to": drawn["questions"]["1"]["to"]}

    def gone(*_args: object, **_options: object) -> None:
        raise FileNotFoundError("screens.json.part")

    monkeypatch.setattr(desk_screens, "write_json", gone)
    with listening() as server:
        code, said, _ = ask(server, f"/{desk_screens.project_of(bakery).home.name}/give", sent)
    assert code == 500
    assert "screens.json.part" in json.loads(said)["error"]


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "desk.example:80"},
        {"Origin": "https://elsewhere.example"},
        {"Origin": "null"},
        {"Content_Type": "text/plain"},
    ],
)
def test_another_website_can_give_nothing(bakery: Path, headers: dict[str, str]):
    drawn, store = on_desk(bakery)
    sent = {"id": "1", "kind": "option", "option": "A", "to": drawn["questions"]["1"]["to"]}
    with listening() as server:
        assert ask(server, f"/{desk_screens.project_of(bakery).home.name}/give", sent, **headers)[0] == 403
    assert store.untaken() == {}


def test_only_what_the_desk_names_is_given_out(bakery: Path, capsys: pytest.CaptureFixture[str]):
    with_pictures(bakery, capsys)
    drawn, _ = on_desk(bakery)
    home = f"/{desk_screens.project_of(bakery).home.name}/"
    picture = drawn["questions"]["1"]["options"][0]["picture"]
    secret = bakery / "secret.txt"
    secret.write_text("not for a page", encoding="utf-8")
    with listening() as server:
        code, body, headers = ask(server, f"{home}picture?name={picture}&view=")
        assert (code, body, headers["Content-Type"]) == (200, OVENS["A"], "image/png")
        for path in (
            f"{home}picture?name={secret.as_posix()}&view=",
            f"{home}result?id=../../secret",
            f"{home}sight?id=s-000000&n=0",
            f"{home}desk.json",
            f"{home}../desk.json",
            "/../desk.py",
            "/desk.py",
            "/nobody/",
        ):
            assert ask(server, path)[0] == 404, path


def test_a_clients_project_is_served_alone_and_on_no_list(bakery: Path):
    ours = desk_screens.project_of(bakery).home.name
    theirs = _new_repo(bakery.parents[1] / "client" / "granary")
    desk_screens.refresh(bakery)
    desk_screens.refresh(theirs)
    name = desk_screens.project_of(theirs).home.name
    with listening() as server:
        listed = ask(server, "/")[1].decode("utf-8")
        assert ours in listed
        assert "granary" not in listed + ask(server, "/status")[1].decode("utf-8")
        assert ask(server, f"/{name}/")[0] == 404
    with listening(only=name) as server:
        page = ask(server, f"/{name}/")
        assert page[0] == 200
        assert ours.encode() not in page[1] + ask(server, "/")[1] + ask(server, "/status")[1]
        assert ask(server, f"/{ours}/")[0] == 404
    assert desk_listen.port_for(name) != desk_listen.port_for("") != 8791


def test_what_a_record_says_is_text_and_never_a_part_of_the_page(bakery: Path):
    path = bakery / "docs/decisions/1.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("short: ", "short: <script>alert(1)</script> "), encoding="utf-8")
    page = desk_page.project_page(on_desk(bakery)[0])
    assert "<script>alert" not in page
    assert "&lt;script&gt;alert(1)" in page


def test_a_crop_shows_its_part_alone():
    views = {"": {"file": "x.png", "width": 400, "height": 200}}
    picture = {"alt": "An oven", "caption": "", "heading": "", "crop": [0.5, 0.0, 1.0, 0.5], "views": views}
    out = desk_page.picture({"pictures": {"oven": picture}}, "oven")
    assert "aspect-ratio:200.00/100.00" in out
    assert "width:200.000%;left:-100.000%;top:-0.000%" in out


def test_what_happens_now_follows_an_answer(bakery: Path, capsys: pytest.CaptureFixture[str]):
    def now(later: float = 0.0) -> list[tuple[str, bool]]:
        entries = desk_listen.after(on_desk(bakery)[1], time.time() + later)
        return [(entry["state"], entry["heard"]) for entry in entries]

    path = str(bakery)
    give(bakery, "1", capsys, kind="option", option="A", words="stone")
    assert now() == [("sent", False)]
    assert take(bakery, "--understood", "Stone.") == 0
    assert now() == [("read", True)]
    assert desk.main(["say", "1", "--path", path, "--ask", "Red?"]) == 0
    assert now() == [("question", True)]
    give(bakery, "1", capsys, kind="reply", words="yes")
    assert now() == [("sent", False)]
    assert take(bakery, "--understood", "Red.") == 0
    assert desk.main(["say", "1", "--path", path, "--state", "done"]) == 0
    assert now() == [("done", True)]
    assert now(later=2 * 24 * 3600.0) == [("done", True)]  # in the Archive
    assert now(later=2 * desk_listen.ARCHIVE) == []


def test_the_listener_ends_when_nobody_is_there_and_stays_for_a_session(bakery: Path):
    """By moments given to it and never by waiting: a busy machine takes seconds between two lines."""
    _, store = on_desk(bakery)
    with listening(idle=3600.0) as server:
        assert not server.over(server.asked + 3599)
        assert server.over(server.asked + 3601)
        with store.waiting(["1"], "ovens-job"):
            assert not server.over(server.asked + 3601)


def test_nothing_of_a_listener_goes_on_after_it_has_ended(bakery: Path):
    on_desk(bakery)
    before = set(threading.enumerate())
    with listening():
        assert set(threading.enumerate()) - before
    assert set(threading.enumerate()) <= before


def test_the_listener_gives_way_to_newer_code_that_starts(bakery: Path, monkeypatch: pytest.MonkeyPatch):
    on_desk(bakery)
    server = desk_listen.Listener("", 0)
    now, starts = server.self_looked, [False]
    found = iter(["half", "half of it", "new", "new", "new", server.who, server.who])

    def there(_only: str) -> str:
        return next(found)

    monkeypatch.setattr(desk_listen, "who", there)
    monkeypatch.setattr(desk_listen, "_starts", lambda: starts[0])
    with server:
        assert not server.replaced(now + 1)  # too soon to look
        looks = [server.replaced(now + 10 * i) for i in (1, 2, 3)]
        assert looks == [False] * 3  # it is still being written
        assert not server.replaced(now + 40)  # it would not start
        starts[0] = True
        assert server.replaced(now + 50)
        assert [server.replaced(now + 10 * i) for i in (6, 7)] == [False] * 2  # put back as it was


@pytest.mark.parametrize("private", [False, True], ids=["the shared page", "a private project's own"])
def test_after_an_update_the_page_is_served_by_the_new_code(bakery: Path, tmp_path: Path, *, private: bool):
    repo = _new_repo(tmp_path / "projects/client/mill") if private else bakery
    scripts = tmp_path / "scripts"
    shutil.copytree(SCRIPTS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    environment = os.environ | {"PLAN_CONVEYOR_DESK_PORT": str(port), "PYTHONUTF8": "1"}

    def crowley(*args: str) -> None:
        command = [sys.executable, str(scripts / "crowley.py"), *args, "--path", str(repo)]
        subprocess.run(command, env=environment, check=True, capture_output=True)

    crowley("open", "--no-browser")
    try:
        assert desk_screens.project_of(repo).private is private
        first = desk_listen.ask_who(port)
        with (scripts / "desk.css").open("a", encoding="utf-8") as style:
            style.write("/* newer */\n")
        until = time.monotonic() + 60
        while (now := desk_listen.ask_who(port)) in (first, None) and time.monotonic() < until:
            time.sleep(0.2)
        assert first
        assert now
        assert now != first
    finally:
        crowley("open", "--stop")


def test_code_in_a_worktree_takes_a_port_of_its_own(bakery: Path, monkeypatch: pytest.MonkeyPatch):
    """Which port is meant, and nothing is opened: the shared one may be in use on this computer."""
    tree = bakery / ".claude/worktrees/oven"
    git(bakery, "worktree", "add", "-q", str(tree))
    monkeypatch.delenv("PLAN_CONVEYOR_DESK_PORT", raising=False)
    monkeypatch.setattr(desk_listen, "HERE", bakery)
    assert desk_listen.port_for("") == desk_listen.PORT
    theirs = desk_listen.port_for("mill-abc123")
    monkeypatch.setattr(desk_listen, "HERE", tree)
    assert desk_listen.port_for("") not in (desk_listen.PORT, theirs)
    assert desk_listen.port_for("mill-abc123") not in (desk_listen.PORT, theirs)


def test_a_page_of_a_worktrees_code_ends_with_the_worktree(bakery: Path):
    """The copy is a worktree's own, as a session that works on Crowley runs it, on a port for trials."""
    tree = bakery / ".claude/worktrees/oven"
    git(bakery, "worktree", "add", "-q", str(tree))
    shutil.copytree(SCRIPTS, tree / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    on_desk(bakery)
    run = desk_screens.project_of(bakery).home / "desk.json"
    installed = json.loads(run.read_text(encoding="utf-8"))["run"]
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    environment = os.environ | {"PLAN_CONVEYOR_DESK_PORT": str(port), "PYTHONUTF8": "1"}
    command = [sys.executable, str(tree / "scripts/crowley.py"), "open", "--no-browser", "--path", str(bakery)]
    subprocess.run(command, env=environment, check=True, capture_output=True)
    try:
        assert desk_listen.ask_who(port)
        assert json.loads(run.read_text(encoding="utf-8"))["run"] == installed
        # Windows refuses to remove a folder that a process stands in.
        git(bakery, "worktree", "remove", "--force", str(tree))
        until = time.monotonic() + 60
        while desk_listen.ask_who(port) and time.monotonic() < until:
            time.sleep(0.2)
        assert desk_listen.ask_who(port) is None
    finally:
        desk_listen.stop(port)


def test_open_starts_one_listener_and_stop_ends_it(
    bakery: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    monkeypatch.setenv("PLAN_CONVEYOR_DESK_PORT", str(port))
    call = ["open", "--path", str(bakery)]
    try:
        assert desk.main([*call, "1", "--no-browser"]) == 0
        address = f"http://127.0.0.1:{port}/{desk_screens.project_of(bakery).home.name}/#q1"
        assert capsys.readouterr().out.strip() == address
        first = desk_listen.ask_who(port)
        assert first == desk_listen.who("")
        assert desk.main([*call, "--no-browser"]) == 0
    finally:
        assert desk.main([*call, "--stop"]) == 0
    assert desk_listen.ask_who(port) is None


def test_pictures_stand_in_the_order_given(bakery: Path):
    names = ("dawn", "noon", "dusk")
    for name in names:
        (bakery / f"{name}.png").write_bytes(b"not looked into")
    pictures = {name: {"alt": name, "heading": name, "file": f"{name}.png"} for name in names}
    file = bakery / "extras.json"

    def seen(question: Mapping[str, object]) -> list[str]:
        extras = {"schema": "desk/1", "pictures": pictures, "questions": {"1": {"show": list(names), **question}}}
        file.write_text(json.dumps(extras), encoding="utf-8")
        desk_screens.refresh(bakery, str(file))
        page = desk_page.project_page(on_desk(bakery)[0])
        screen = page[page.index('id="q1"') :]
        return sorted(names, key=lambda name: screen.index(f'alt="{name}"'))

    assert seen({}) == list(names)
    assert seen({"show": ["dawn", "noon"], "options": {"A": {"picture": "dusk"}}}) == list(names)


def test_a_project_can_name_its_subjects(bakery: Path):
    file = bakery / "extras.json"
    subjects = {"ovens": {"title": "The two ovens", "intro": "Both are warm."}}
    file.write_text(json.dumps({"schema": "desk/1", "subjects": subjects}), encoding="utf-8")
    desk_screens.refresh(bakery, str(file))
    [subject] = on_desk(bakery)[0]["subjects"]
    assert (subject["title"], subject["intro"]) == ("The two ovens", "Both are warm.")


@pytest.mark.parametrize(
    ("typed", "read"),
    [
        ("one rule for all", "One rule for all."),
        ("The oven is warm.", "The oven is warm."),
        ('it says "stop!"', "It says &quot;stop!&quot;"),
        ("`bake` runs", "<code>bake</code> runs."),
        ("", ""),
    ],
)
def test_a_reason_reads_as_a_sentence_however_it_was_typed(typed: str, read: str):
    assert desk_page.sentence(typed) == read


def test_an_answer_has_the_day_of_the_person_and_not_of_greenwich():
    midnight = datetime(2026, 12, 26, 0, 22).astimezone()
    assert questions.day_of(midnight.astimezone(UTC).isoformat()) == "2026-12-26"


def test_saying_what_is_being_done_says_that_it_is_being_done(bakery: Path, capsys: pytest.CaptureFixture[str]):
    give(bakery, "1", capsys, kind="option", option="A")
    assert take(bakery) == 0
    assert desk.main(["say", "1", "--doing", "The stones are laid.", "--path", str(bakery)]) == 0
    receipt = on_desk(bakery)[1].receipt("1")
    assert receipt is not None
    assert receipt.state == "doing"


@pytest.mark.parametrize("refusals", [2, 1000])
def test_a_waiting_session_ends_well_while_its_file_is_being_read(
    bakery: Path, monkeypatch: pytest.MonkeyPatch, refusals: int
):
    _, store = on_desk(bakery)
    left = [refusals]
    unlink = Path.unlink

    def held(self: Path, missing_ok: bool = False) -> None:
        if left[0]:
            left[0] -= 1
            raise PermissionError(32, "used by another process")
        unlink(self, missing_ok=missing_ok)

    with store.waiting(["1"], "ovens-job") as file:
        monkeypatch.setattr(Path, "unlink", held)
    assert file.exists() == (refusals > 50)


# ---- the desk is dark


@pytest.mark.parametrize(
    ("content", "light"),
    [
        (plain(255), 1.0),
        (plain(20), 0.0),
        (png(b"\0" + b"\xff" * 2 + b"\x10" * 6, *[b"\2" + b"\0" * 8] * 7), 0.25),
        (png(*[b"\1\xff" + b"\0" * 7] * 8), 1.0),
        (png(b"\0" + b"\xff" * 8, *[b"\4" + b"\0" * 8] * 7), 1.0),
        (png(b"\0" + b"\xf0" * 8, *[b"\3\x78" + b"\0" * 7] * 7), 1.0),
        (png(*[b"\0" + b"\xff\xff\xff\0" * 4] * 4, colour=6), 0.0),
        (png(*[b"\0\0\1"] * 2, colour=3, extra=(b"\xff\xff\xff\0\0\0", b"")), 0.5),
        (png(*[b"\0\0\1"] * 2, colour=3, extra=(b"\xff\xff\xff\0\0\0", b"\0")), 0.0),
    ],
    ids=["white", "dark", "a stripe", "left", "paeth", "average", "clear", "palette", "clear palette"],
)
def test_how_much_of_a_picture_is_light(tmp_path: Path, content: bytes, light: float):
    file = tmp_path / "x.png"
    file.write_bytes(content)
    assert desk_ground.light_share(file) == light


@pytest.mark.parametrize(
    ("name", "content", "why"),
    [
        ("x.png", plain(255), "has a light ground (100% of it is light)"),
        ("x.png", plain(255)[:50], "is a broken PNG"),
        ("x.png", png(b"\0\0", interlaced=1), "is an interlaced PNG"),
        ("x.jpg", b"\xff\xd8", "is no PNG"),
    ],
    ids=["light", "broken", "interlaced", "jpg"],
)
def test_no_light_picture_gets_onto_the_desk(bakery: Path, capsys: pytest.CaptureFixture[str], name, content, why):
    on_desk(bakery)
    give(bakery, "1", capsys, kind="option", option="A")
    assert take(bakery) == 0
    file = bakery.parent / name
    file.write_bytes(content)
    where = ["--path", str(bakery)]
    for command in (
        ["keep", str(file), "--shows", "An oven"],
        ["show", "The new oven", "--file", str(file), "--to-read"],
        ["say", "1", "--state", "done", "--show", str(file)],
    ):
        assert desk.main([*command, *where]) != 0
        assert why in capsys.readouterr().err


def gif(frames: int) -> bytes:
    """One point, black or white by turns, with colours of its own on every second frame."""
    out = b"GIF89a" + bytes([1, 0, 1, 0, 0x80, 0, 0]) + bytes(3) + b"\xff" * 3
    out += b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"
    for number in range(frames):
        own = bytes(6) if number % 2 else b""
        out += b"\x21\xf9\x04\x00\x14\x00\x00\x00"
        out += b"\x2c" + bytes([0, 0, 0, 0, 1, 0, 1, 0, 0x80 if own else 0]) + own + b"\x02\x02\x44\x01\x00"
    return out + b"\x3b"


def test_a_stopped_film_is_its_first_frame():
    assert desk_ground.first_frame(gif(3)) == gif(1)


@pytest.mark.parametrize("content", [gif(1), gif(3)[:-30][:40], b"\x89PNG\r\n\x1a\n", b"", b"GIF89a"])
def test_what_is_no_whole_film_has_no_first_frame_to_stop_at(content: bytes):
    assert desk_ground.first_frame(content) is None


def still_gif(*points: int, clear: int | None = None) -> bytes:
    """A GIF of one row, black and white, with a clear code before each point so that every code has 3 bits."""
    codes = [code for point in points for code in (4, point)] + [5]
    packed = sum(code << 3 * at for at, code in enumerate(codes))
    data = packed.to_bytes((3 * len(codes) + 7) // 8, "little")
    head = b"GIF89a" + struct.pack("<HHBBB", len(points), 1, 0x80, 0, 0) + bytes([0, 0, 0, 255, 255, 255])
    if clear is not None:
        head += bytes([0x21, 0xF9, 4, 1, 0, 0, clear, 0])
    frame = b"\x2c" + struct.pack("<HHHHB", 0, 0, len(points), 1, 0)
    return head + frame + bytes([2, len(data)]) + data + b"\x00\x3b"


@pytest.mark.parametrize(
    ("content", "light"),
    [
        (still_gif(0, 0, 0, 0), 0.0),
        (still_gif(1, 0, 0, 0), 0.25),
        (still_gif(1, 1, 1, 1), 1.0),
        (still_gif(1, 1, 0, 0, clear=1), 0.0),
    ],
    ids=["dark", "a quarter light", "light", "see-through"],
)
def test_the_ground_of_a_gif_is_that_of_its_first_frame(tmp_path: Path, content: bytes, light: float):
    file = tmp_path / "x.gif"
    file.write_bytes(content)
    assert desk_ground.light_share(file) == light


@pytest.mark.parametrize(
    ("name", "content", "why"),
    [("x.webp", b"RIFF", "as an animated PNG"), ("x.gif", still_gif(0, 0)[:-8], "is a broken GIF")],
    ids=["webp", "cut off"],
)
def test_what_cannot_be_looked_into_names_the_way_out(tmp_path: Path, name: str, content: bytes, why: str):
    file = tmp_path / name
    file.write_bytes(content)
    assert why in desk_ground.why_not(file)


def test_a_light_picture_of_the_repo_keeps_its_question_from_being_shown(bakery: Path):
    (bakery / "docs/decisions/1.md").write_text(LOOK, encoding="utf-8")
    picture = bakery / "stone.png"
    picture.write_bytes(plain(255))
    assert on_desk(bakery)[0]["not_shown"] == 1
    assert on_desk(bakery)[0]["not_shown"] == 1  # what was measured is remembered
    picture.write_bytes(plain(30) + b"redrawn")
    assert on_desk(bakery)[0]["not_shown"] == 0


@pytest.mark.parametrize(
    ("closed", "carried", "state"),
    [
        pytest.param(None, False, "doing", id="nobody knows that session"),
        pytest.param(0.0, False, "doing", id="it is at work"),
        pytest.param(3600.0, False, "loose", id="it has ended"),
        pytest.param(-3600.0, False, "doing", id="another one spoke after it had ended"),
        pytest.param(3600.0, True, "done", id="its record names what carried it out"),
    ],
)
def test_an_answer_says_no_more_than_is_known(
    bakery: Path, capsys: pytest.CaptureFixture[str], *, closed: float | None, carried: bool, state: str
):
    record = bakery / "docs/decisions/1.md"
    record.write_text(about("ovens", asked_by="ovens-job"), encoding="utf-8")
    give(bakery, "1", capsys, kind="option", option="A")
    assert take(bakery, "--understood", "Stone.") == 0
    assert desk.main(["say", "1", "--path", str(bakery), "--doing", "The stones are cut."]) == 0
    if carried:
        (bakery / "docs/oven.md").write_text("# The oven\n", encoding="utf-8")
        assert decisions.main(["set", "1", "--carried-out", "docs/oven.md", "--path", str(bakery)]) == 0
    ended = 0.0 if not closed else time.time() + closed
    jobs = {} if closed is None else {"ovens-job": desk_news.Job(ended, 0)}
    drawn, store = on_desk(bakery)
    [entry] = desk_listen.after(store, time.time(), drawn["answered"], jobs)
    assert entry["state"] == state


@pytest.mark.parametrize(
    ("asker", "taker", "state"),
    [
        pytest.param(3600.0, 0.0, "doing", id="the asker has ended and another one has it"),
        pytest.param(0.0, 3600.0, "loose", id="the one that has it has ended"),
        pytest.param(3600.0, None, "doing", id="the one that has it is in no record"),
    ],
)
def test_whoever_took_an_answer_has_it(
    bakery: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    asker: float,
    taker: float | None,
    state: str,
):
    (bakery / "docs/decisions/1.md").write_text(about("ovens", asked_by="ovens-job"), encoding="utf-8")
    give(bakery, "1", capsys, kind="option", option="A")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "id-of-the-mason")
    assert take(bakery, "--understood", "Stone.") == 0
    assert desk.main(["say", "1", "--path", str(bakery), "--doing", "The stones are cut."]) == 0
    jobs = {"ovens-job": desk_news.Job(asker and time.time() + asker, 0, "ovens-job")}
    if taker is not None:
        jobs["id-of-the-mason"] = desk_news.Job(taker and time.time() + taker, 0, "mason")
    drawn, store = on_desk(bakery)
    [entry] = desk_listen.after(store, time.time(), drawn["answered"], jobs)
    assert entry["state"] == state
    monkeypatch.setattr(desk_news, "jobs", lambda: jobs)
    capsys.readouterr()
    assert desk.main(["loose", "--path", str(bakery), "--json"]) == 0
    assert [one["taken_by"] for one in json.loads(capsys.readouterr().out)] == ["mason"] * (state == "loose")


def test_a_receipt_of_a_later_version_can_be_read(bakery: Path):
    _, store = on_desk(bakery)
    said = {"doing": "The stones are cut.", "not_yet_known": 1}
    (store.home / "receipts").mkdir(exist_ok=True)
    (store.home / "receipts/1.json").write_text(json.dumps(said), encoding="utf-8")
    receipt = store.receipt("1")
    assert receipt
    assert receipt.doing == "The stones are cut."


def test_what_is_loose_is_listed_for_a_session(
    bakery: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    (bakery / "docs/decisions/1.md").write_text(about("ovens", asked_by="ovens-job"), encoding="utf-8")
    give(bakery, "1", capsys, kind="option", option="A")
    assert take(bakery, "--understood", "Stone.") == 0
    monkeypatch.setattr(desk_news, "jobs", lambda: {"ovens-job": desk_news.Job(time.time() + 60, 0)})
    capsys.readouterr()
    assert desk.main(["loose", "--path", str(bakery), "--json"]) == 0
    [found] = json.loads(capsys.readouterr().out)
    assert (found["id"], found["asked_by"]) == ("1", "ovens-job")
    assert desk.main(["say", "1", "--path", str(bakery), "--state", "done"]) == 0
    assert desk.main(["loose", "--path", str(bakery)]) == 0
    assert "nothing is loose" in capsys.readouterr().out


def test_the_page_has_a_dark_theme_and_no_other():
    style = (SCRIPTS / "desk.css").read_text(encoding="utf-8")
    assert "color-scheme: dark;" in style
    assert "prefers-color-scheme" not in style
    assert "<meta name=color-scheme content=dark>" in desk_page.page([])
    # a colour is named once, at the top, so a change of theme leaves none of the old one behind
    assert not re.findall(r"#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(", style.split(":root {")[1].split("}", 1)[1])


def test_the_page_serves_its_own_fonts_and_their_licences():
    style = (SCRIPTS / "desk.css").read_text(encoding="utf-8")
    fonts = re.findall(r'url\("([^"]+)"\)', style)
    assert len(fonts) == 2
    for address in fonts:
        assert desk_listen.OWN_FILES[address] == "font/ttf"
        assert (SCRIPTS / address[1:]).is_file()
        assert "SIL Open Font License" in (SCRIPTS / address[1:].replace(".ttf", "-OFL.txt")).read_text("utf-8")
    assert "font-src 'self'" in desk_listen.POLICY


def test_the_page_measures_by_the_same_rule():
    """The browser holds back every picture until desk.js has measured it, also one of another kind."""
    script = (SCRIPTS / "desk_logic.js").read_text(encoding="utf-8")
    for name in ("LIGHT", "MOST_LIGHT", "PAGE"):
        assert f"const {name} = {getattr(desk_ground, name)};" in script


@pytest.mark.parametrize(
    ("was", "becomes", "why"),
    [
        ("from now on?", "from now on" + " and on" * 20 + "?", "what is asked has 48 words, at most 40"),
        (
            "thin crust.\n",
            "thin crust.\n- **C, Both**: One for each kind.\n- **D, None**: Buy it.\n- **E, Later**: Eat rice.\n",
            "5 options, 2 to 4",
        ),
        (
            "\n## Options",
            "".join(f"\n### Fact {n}\n\n![An oven](stone.png)\n" for n in "123") + "\n## Options",
            "3 things to understand first, at most 2: ask them one after the other",
        ),
    ],
    ids=["asked", "options", "parts"],
)
def test_a_question_too_heavy_for_one_look_is_not_shown(shop, was, becomes, why):
    assert GOOD.count(was) == 1
    assert why_not(shop, GOOD.replace(was, becomes)) == [why]


def test_the_old_command_answers_the_same_and_says_the_new_name(bakery: Path):
    """Sessions that wait now were told `desk.py`, and read what it prints: only stderr may differ."""
    told = {
        name: subprocess.run(
            [sys.executable, str(SCRIPTS / name), "subjects", "--json", "--path", str(bakery)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        for name in ("crowley.py", "desk.py")
    }
    new, old = (json.loads(told[name].stdout) for name in ("crowley.py", "desk.py"))
    assert new["title"]
    assert {**new, "written": ""} == {**old, "written": ""}
    assert told["crowley.py"].stderr == ""
    assert "crowley.py" in told["desk.py"].stderr


def test_details_lead_to_the_questions_that_belong_with_this_one(bakery: Path):
    folder = bakery / "docs/decisions"
    (folder / "2.md").write_text(about("ovens", related="1 (the same oven), 3, 99"), encoding="utf-8")
    (folder / "3.md").write_text(GOOD + "\n## Answered 2026-12-24 by the user: A\n\n> stone\n", encoding="utf-8")
    drawn, _ = on_desk(bakery)
    page = desk_page.project_page(drawn)
    assert "<a href='#q1'>1. Which oven bakes the bread?</a> (the same oven)" in page
    assert "<li>3. The bread oven</li>" in page
    assert "99." not in page


def test_a_moving_picture_has_a_still_and_a_control(bakery: Path):
    for name, content in (("still.png", b"still"), ("moving.gif", b"moving"), ("small.png", b"small")):
        (bakery / name).write_bytes(content)
    loaf = {"file": "still.png", "moving": "moving.gif", "small": "small.png", "alt": "A loaf that rises"}
    extras = bakery / "extras.json"
    asked = {"schema": "desk/1", "pictures": {"loaf": loaf}, "questions": {"2": {"show": ["loaf"]}}}
    extras.write_text(json.dumps(asked), encoding="utf-8")
    (bakery / "docs/decisions/2.md").write_text(TASTE, encoding="utf-8")
    desk_screens.refresh(bakery, str(extras))
    name = desk_screens.project_of(bakery).home.name
    with listening() as server:
        page = ask(server, f"/{name}/")[1].decode("utf-8")
        got = [ask(server, f"/{name}/picture?name=loaf&view=&kind={kind}")[1] for kind in ("", "moving", "small")]
    assert got == [b"still", b"moving", b"small"]
    at = f"/{name}/picture?name=loaf&amp;view="
    assert f'data-src="{at}" data-moving="{at}&amp;kind=moving"' in page
    assert page.count('class="play"') == 1


def test_what_moves_needs_a_still(shop: Path):
    loaf = {"views": {"large": "stone.png"}, "moving": {"small": "stone.png"}, "alt": "A loaf"}
    with pytest.raises(decisions.DecisionError, match="has no still"):
        laid_out(shop, {"pictures": {"loaf": loaf}})


def test_what_comes_next_is_said_for_a_day(bakery: Path, capsys: pytest.CaptureFixture[str], monkeypatch):
    _, store = on_desk(bakery)
    where = ["--path", str(bakery)]
    assert desk.main(["next", "Three colours\nfor the oven", *where]) == 0
    with listening() as server:
        status = json.loads(ask(server, f"/{store.home.name}/status")[1])
    assert status["next"] == "Three colours for the oven"
    assert desk.main(["next", "word " * 16, *where]) == 1
    assert "has 16 words, at most 15" in capsys.readouterr().err

    now = time.time()
    monkeypatch.setattr(state.time, "time", lambda: now + 25 * 3600)
    assert store.next_note() == ""
    assert desk.main(["next", "A new shelf", *where]) == 0
    assert store.next_note() == "A new shelf"
    assert desk.main(["next", "", *where]) == 0
    assert store.next_note() == ""


def test_what_is_held_up_is_said_in_words(shop: Path):
    held = {"1": "plans/ovens.md", "2": "plans/ovens.md (No bread until then.)", "3": "the baking, and the shop"}
    for number, blocks in held.items():
        put(shop, number, about("ovens", blocks=blocks))
    said = {q.id: q.holds_up() for q in laid_out(shop).shown}
    assert said == {"1": ["a plan waits for this"], "2": ["No bread until then."], "3": ["the baking, and the shop"]}


def test_four_options_are_shown_and_noted(shop: Path):
    put(shop, "7", GOOD.replace("thin crust.\n", "thin crust.\n- **C, Both**: One for each.\n- **D, None**: Buy it.\n"))
    found = laid_out(shop)
    assert [q.id for q in found.shown] == ["7"]
    assert "7 has 4 options: is each one that somebody would take?" in found.notes


def test_a_sound_gets_a_player_and_is_given_out_in_parts(bakery: Path):
    (bakery / "tune.wav").write_bytes(b"RIFF0123456789")
    asked = TASTE.replace("from now on?\n", "from now on?\n\n![A bell that repeats](tune.wav)\n")
    (bakery / "docs/decisions/2.md").write_text(asked, encoding="utf-8")
    desk_screens.refresh(bakery)
    name = desk_screens.project_of(bakery).home.name
    with listening() as server:
        page = ask(server, f"/{name}/")[1].decode("utf-8")
        whole, part, rest, beyond = (
            ask(server, f"/{name}/picture?name=tune.wav&view=", **({"Range": wanted} if wanted else {}))
            for wanted in ("", "bytes=4-7", "bytes=10-", "bytes=99-")
        )
    at = f"/{name}/picture?name=tune.wav&amp;view="
    assert f'controls preload=metadata data-src="{at}" aria-label="A bell that repeats"' in page
    assert "autoplay" not in page
    assert 'class="hear"' in page
    # For a view of the page that cannot play it.
    assert f"<p class=path>Sound file: <code>{html.escape(str((bakery / 'tune.wav').resolve()))}</code></p>" in page
    assert (whole[0], whole[1], whole[2]["Content-Type"]) == (200, b"RIFF0123456789", "audio/wav")
    assert (part[0], part[1], part[2]["Content-Range"]) == (206, b"0123", "bytes 4-7/14")
    assert (rest[0], rest[1]) == (206, b"6789")
    assert (beyond[0], beyond[1]) == (200, b"RIFF0123456789")


def test_an_open_page_learns_of_a_sound_added_to_a_question_whose_words_stand(bakery: Path):
    (bakery / "tune.wav").write_bytes(b"RIFF0123456789")
    name = desk_screens.project_of(bakery).home.name
    extras = bakery / "extras.json"
    extras.write_text(json.dumps({"schema": "desk/1"}), encoding="utf-8")
    with listening() as server:
        desk_screens.refresh(bakery, str(extras))
        before = json.loads(ask(server, f"/{name}/status")[1])
        asked = {"pictures": {"tune": {"file": "tune.wav", "alt": "A bell"}}, "questions": {"1": {"show": ["tune"]}}}
        extras.write_text(json.dumps({"schema": "desk/1", **asked}), encoding="utf-8")
        desk_screens.refresh(bakery)
        after = json.loads(ask(server, f"/{name}/status")[1])
    assert after["questions"] == before["questions"]
    assert after["shows"]["1"] != before["shows"]["1"]


def test_a_project_adds_what_is_behind_a_question(bakery: Path):
    asked = GOOD.replace("\n## Options", "\nBoth ovens are old.\n\n## Options")
    asked = asked.replace("will:", "evidence: docs/ovens.md (The two ovens)\nwill:")
    (bakery / "docs/decisions/2.md").write_text(asked, encoding="utf-8")
    more = {"context": "The stone one\ncame first.", "evidence": [{"label": "The bill", "ref": "docs/bill.md"}]}
    (bakery / "extras.json").write_text(json.dumps({"schema": "desk/1", "questions": {"2": more}}), encoding="utf-8")
    desk_screens.refresh(bakery, str(bakery / "extras.json"))
    drawn, _ = on_desk(bakery)
    page = desk_page.project_page(drawn)
    assert "<p>Both ovens are old.</p><p>The stone one came first.</p>" in page
    assert "<li>The two ovens: <code>docs/ovens.md</code></li><li>The bill: <code>docs/bill.md</code></li>" in page


@pytest.mark.parametrize("key", ["show", "figures"])
def test_several_pictures_of_a_question_without_captions_are_each_named(bakery: Path, key: str):
    (bakery / "docs/decisions/2.md").write_text(GOOD, encoding="utf-8")
    for name in ("dawn", "noon"):
        (bakery / f"{name}.png").write_bytes(plain(30))
    pictures = {name: {"file": f"{name}.png", "alt": f"The shop at {name}"} for name in ("dawn", "noon")}
    asked = {"schema": "desk/1", "pictures": pictures, "questions": {"2": {key: ["dawn", "noon"]}}}
    (bakery / "extras.json").write_text(json.dumps(asked), encoding="utf-8")
    desk_screens.refresh(bakery, str(bakery / "extras.json"))

    page = desk_page.project_page(on_desk(bakery)[0])

    # as text that is read, not only as what the picture says to a screen reader
    assert ">The shop at dawn</" in page
    assert ">The shop at noon</" in page


# ---------------------------------------------------------------- words and signs on the pages


MORE_THAN_ONE_WORD = {  # a label's name: why one word would not do
    "sendall": "the person approved the sketch that says it, and Send alone does not say that every line goes",
    "markread": 'the person asked for a "mark as read" button; Read alone says how it stands, not what a press does',
    "markunread": "the way back from the one above",
    "head-stopped": "a heading of the Inbox says that it is a decision, and how urgent",
    "head-start": "as above",
    "head-keep": "as above, in the person's own words: keep or change",
}


@pytest.mark.parametrize("name", sorted(desk_words.LABELS))
def test_a_button_or_label_is_one_word_with_its_sentence(name: str):
    found = desk_words.LABELS[name]
    assert len(found.word.split()) == 1 or name in MORE_THAN_ONE_WORD
    assert len(found.full.split()) > 1


def test_one_meaning_has_one_sign():
    signs = list(desk_words.SIGNS.values())
    assert len(set(signs)) == len(signs)
    assert {found.sign for found in desk_words.LABELS.values()} == set(desk_words.SIGNS)


def test_the_script_names_only_labels_that_are_there():
    script = re.sub(r"element\([^()]*\)", "", (SCRIPTS / "desk.js").read_text(encoding="utf-8"))
    named = re.findall(r'plain\("([\w-]+)"\)', script)
    named += re.findall(r'worded(?:Button|Label)?\((?:[^\n]*?, )??"([\w-]+)"(?:, [^\n"]*)?\)', script)
    assert len(named) > 10
    assert set(named) <= set(desk_words.LABELS)


def listed_on(page: str) -> list[dict[str, Any]]:  # pyrefly: ignore[explicit-any]
    """What the script makes its list of."""
    start = page.index("id=items>") + len("id=items>")
    return json.loads(page[start : page.index("</script>", start)])


def drawn_question(repo: Path, text: str) -> str:
    (repo / "docs/decisions/1.md").write_text(text, encoding="utf-8")
    page = desk_page.project_page(on_desk(repo)[0])
    return page[page.index('id="q1"') : page.index("id=entry")]


def test_a_page_under_sources_opens_and_nothing_else_does(bakery: Path):
    page_of_ovens = """\
---
status: x
---

# Ovens

Two <b>kinds</b>.

| Kind | Heat |
| --- | --- |
| Stone | 300 |

```sh
bake <all>
```
"""
    (bakery / "docs/ovens.md").write_text(page_of_ovens, encoding="utf-8")
    (bakery / ".secret.md").write_text("key", encoding="utf-8")
    (bakery.parent / "outside.md").write_text("away", encoding="utf-8")
    named = "docs/ovens.md (the kinds), .secret.md, ../outside.md, docs/gone.md"
    (bakery / "docs/decisions/1.md").write_text(about("ovens", evidence=named), encoding="utf-8")
    drawn, _ = on_desk(bakery)
    assert [bool(link["file"]) for link in drawn["questions"]["1"]["evidence"]] == [True, False, False, False]
    name = desk_screens.project_of(bakery).home.name
    with listening() as server:
        page = ask(server, f"/{name}/")[1].decode("utf-8")
        assert page.count("<a class=source") == 1
        code, got, _ = ask(server, f"/{name}/source?id=1&n=0")
        others = [ask(server, f"/{name}/source?id=1&n={n}")[0] for n in (1, 2, 3, 9, "../0")]
    said = got.decode("utf-8")
    assert code == 200
    assert "status: x" not in said
    assert "<h2>Ovens</h2>" in said
    assert "Two &lt;b&gt;kinds&lt;/b&gt;." in said
    assert "<td>Stone</td><td>300</td>" in said
    assert "<pre>bake &lt;all&gt;" in said
    assert others == [404] * 5


@pytest.mark.parametrize(
    ("words", "above"), [(20, True), (200, False)], ids=["short, before the choice", "long, below it"]
)
def test_details_are_read_before_the_choice_where_they_are_short(bakery: Path, *, words: int, above: bool):
    text = about("ovens").replace("from now on?", "from now on?\n\n" + "It draws well. " * (words // 3))
    (bakery / "docs/decisions/1.md").write_text(text, encoding="utf-8")
    page = desk_page.project_page(on_desk(bakery)[0])
    screen = page[page.index('id="q1"') :]
    assert (screen.index("It draws well.") < screen.index("<div class=answers>")) is above


@pytest.mark.parametrize(
    ("name", "fills"), [("Keep open", True), ("Keep", True), ("Keep open for the cakes", False), ("Open", False)]
)
def test_one_word_more_than_the_label_says_nothing_new(name: str, *, fills: bool):
    assert desk_page._only_fills(name, "Keep") is fills


def _facts_of(drawn: dict[str, object]) -> str:
    return desk_page.project_page(drawn).split("<aside class=facts>")[1].split("</aside>")[0]


def test_a_whole_sentence_is_no_label(bakery: Path):
    drawn = on_desk(bakery)[0]
    drawn["questions"]["1"]["request"] = "i would like an oven that bakes bread and cake, and no smoke in the shop"
    assert "no smoke in the shop" not in _facts_of(drawn)
    drawn["questions"]["1"]["request"] = "An oven for both"
    assert "An oven for both" in _facts_of(drawn)


def test_details_stand_open_and_only_where_there_are_any(bakery: Path):
    bare = drawn_question(bakery, about("ovens"))
    assert "class=full" not in bare
    assert "class=brief" not in bare
    told = "from now on?\n\nThe old one broke in March."
    full = drawn_question(bakery, about("ovens", asked_by="ovens-job").replace("from now on?", told))
    body, facts = full.split("<aside class=facts>")
    details = body[body.index("<div class=brief>") :]
    assert "The old one broke in March." in details
    assert "ovens-job" not in details
    assert "ovens-job" in facts
    assert "aria-expanded" not in full


def test_details_do_not_repeat_what_stands_above(bakery: Path, capsys: pytest.CaptureFixture[str]):
    told = "from now on?\n\nThe old one broke in March."
    text = about("ovens").replace("from now on?", told)
    (bakery / "docs/decisions/1.md").write_text(text, encoding="utf-8")
    give(bakery, "1", capsys, kind="more", words="What does stone cost?")
    assert take(bakery, "--understood", "It costs as much.", *mended(bakery)) == 0
    page = drawn_question(bakery, (bakery / "docs/decisions/1.md").read_text(encoding="utf-8"))
    assert page.count("What does stone cost?") == 1
    details = page[page.index("<div class=brief>") :]
    details = details[: details.index("</div>")]
    assert "The old one broke in March." in details
    assert "The bread oven" not in details  # its title
    assert "The stone oven" not in details  # an option's name, which its label and text already say


def test_the_advice_is_a_label_beside_the_text(bakery: Path):
    text = about("ovens").replace("(sure)", "(leaning)")
    (bakery / "docs/decisions/1.md").write_text(text, encoding="utf-8")
    page = desk_page.project_page(on_desk(bakery)[0])
    [row] = listed_on(page)
    assert (row["short"], row["sign"]) == ("Which oven bakes the bread?", "row-start")
    assert "Unsure" not in page[page.index("<h1") : page.index("</h1>")]


def test_many_pictures_at_once_are_not_turned_away():
    assert desk_listen.Listener.request_queue_size >= 100


def test_crowley_has_enough_to_say_in_each_place_and_says_it_shortly():
    assert set(desk_voice.LINES) == {"greeting", "empty", "sent", "later", "back"}
    said = [line for lines in desk_voice.LINES.values() for line in lines]
    assert len(set(said)) == len(said)
    assert all(len(lines) >= 5 for lines in desk_voice.LINES.values())
    assert max(len(line.split()) for line in said) <= 14
    # No counting, of days or of what waits.
    assert not any(re.search(r"\d|\bdays?\b|\bweeks?\b", line) for line in said)


def test_crowley_is_turned_off_with_one_setting(bakery: Path):
    line = desk_voice.LINES["empty"][0]
    assert line in desk_page.project_page(on_desk(bakery)[0])
    config = Path(os.environ["PLAN_CONVEYOR_CONFIG"])
    config.write_text(config.read_text(encoding="utf-8") + "\n[crowley]\nvoice = false\n", encoding="utf-8")
    assert line not in desk_page.project_page(on_desk(bakery)[0])


# ---------------------------------------------------------------- notes to read


def a_note(short: str = "The stone oven bakes best.", front: str = "description: ovens\n", body: str = "") -> str:
    return f"---\n{front}---\n\n# How ovens differ\n\n## In short\n\n{short}\n\n## Figures\n\nThe long story. {body}\n"


def said(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True, encoding="utf-8").stdout


def committed(repo: Path, name: str, text: str) -> Path:
    for key, value in (("user.name", "t"), ("user.email", "t@example.invalid")):
        git(repo, "config", key, value)
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    git(repo, "add", "--", name)
    git(repo, "commit", "-q", "-m", name, "--", name)
    return path


def listed(tmp_path: Path, *roots: Path) -> None:
    """A list of places in the config, as a person keeps it beside another tool."""
    places = tmp_path / "places.toml"
    places.write_text("".join(f"[[root]]\npath = '{root}'\n" for root in roots), encoding="utf-8")
    config = Path(os.environ["PLAN_CONVEYOR_CONFIG"])
    with config.open("a", encoding="utf-8") as file:
        file.write(f"\n[notes]\nplaces_file = '{places}'\nroot_file = 'notes.toml'\n")


def a_vault(tmp_path: Path, name: str = "shelf", audience: str = "open") -> Path:
    """Notes under no projects root and with no remote, as a vault is."""
    vault = tmp_path / name
    vault.mkdir()
    git(vault, "init", "-q", "-b", "main")
    for key, value in (("user.name", "t"), ("user.email", "t@example.invalid")):
        git(vault, "config", key, value)
    said = f'name = "{name}"\naudience = "{audience}"\n[notes]\ninclude = ["**/*.md"]\n'
    committed(vault, "notes.toml", said)
    return vault


def noted(repo: Path) -> dict[str, dict[str, object]]:
    return on_desk(repo)[0]["reading"]


def is_read(repo: Path, slug: str) -> bool:
    drawn, store = on_desk(repo)
    return desk_screens.piece_states(drawn, store)[slug]["read"]


def press(repo: Path, slug: str, *, read: bool) -> None:
    on_desk(repo)
    home = f"/{desk_screens.project_of(repo).home.name}/"
    with listening() as server:
        assert ask(server, f"{home}mark", {"id": f"r-{slug}", "read": read})[0] == 204


def test_a_note_with_a_short_view_is_listed_and_the_first_ones_count_as_read(bakery: Path):
    committed(bakery, "docs/ovens/how-ovens-differ.md", a_note())
    committed(bakery, "docs/no-short-view.md", "# Only long\n\nText.\n")
    found = noted(bakery)
    assert list(found) == ["how-ovens-differ"]
    note = found["how-ovens-differ"]
    assert (note["name"], note["title"], note["note"]) == (
        "bakery/how-ovens-differ",
        "How ovens differ",
        "The stone oven bakes best.",
    )
    assert str(note["text"]).startswith("## Figures")
    assert note["labels"] == ["ovens"]
    assert is_read(bakery, "how-ovens-differ")

    committed(bakery, "docs/rye.md", a_note("One mill sells the rye."))
    assert not is_read(bakery, "rye")


def test_read_is_written_into_the_note_and_committed_alone(bakery: Path):
    on_desk(bakery)  # the desk is there before the note
    path = committed(bakery, "docs/ovens.md", a_note())
    (bakery / "other.txt").write_text("somebody's work", encoding="utf-8")
    git(bakery, "add", "other.txt")

    press(bakery, "ovens", read=True)
    mark = noted(bakery)["ovens"]["mark"]
    assert f"read: {desk.plans.today()} {mark}" in path.read_text(encoding="utf-8")
    assert said(bakery, "show", "--name-only", "--format=%s", "HEAD").split()[-1] == "docs/ovens.md"
    assert "other.txt" in said(bakery, "status", "--porcelain")
    assert is_read(bakery, "ovens")

    press(bakery, "ovens", read=False)
    assert "read:" not in path.read_text(encoding="utf-8")
    assert not is_read(bakery, "ovens")


def test_a_changed_short_view_takes_read_out_again(bakery: Path):
    path = committed(bakery, "docs/ovens.md", a_note())
    press(bakery, "ovens", read=True)

    mended = path.read_text(encoding="utf-8").replace("long story", "longer story")
    committed(bakery, "docs/ovens.md", mended)
    assert is_read(bakery, "ovens")
    assert "read:" in path.read_text(encoding="utf-8")

    committed(bakery, "docs/ovens.md", path.read_text(encoding="utf-8").replace("bakes best", "bakes well"))
    assert not is_read(bakery, "ovens")
    assert "read:" not in path.read_text(encoding="utf-8")
    assert said(bakery, "status", "--porcelain").strip() == ""


@pytest.mark.parametrize("why", ["changed", "untracked", "published"])
def test_a_note_that_may_not_be_written_keeps_its_state_on_the_desk(
    bakery: Path, monkeypatch: pytest.MonkeyPatch, why: str
):
    on_desk(bakery)
    path = bakery / "docs/ovens.md"
    if why == "untracked":
        path.write_text(a_note(), encoding="utf-8")
    else:
        committed(bakery, "docs/ovens.md", a_note())
    if why == "changed":
        with path.open("a", encoding="utf-8") as file:
            file.write("Half a sentence of somebody's.\n")
    if why == "published":
        monkeypatch.setattr(desk_screens, "published", lambda _folder: True)
    before = path.read_bytes()
    press(bakery, "ovens", read=True)
    assert path.read_bytes() == before
    assert is_read(bakery, "ovens")


def test_listed_places_are_open_ones_and_never_a_clients(bakery: Path, tmp_path: Path):
    open_vault = a_vault(tmp_path)
    committed(open_vault, "kitchen/proofing.md", a_note("Dough rises faster when warm."))
    closed = a_vault(tmp_path, "diary", audience="private")
    committed(closed, "secret.md", a_note("Nobody's business."))
    client = _new_repo(bakery.parents[1] / "client" / "shop")
    committed(client, "notes.toml", 'audience = "open"\n')
    committed(client, "docs/theirs.md", a_note("A client's."))
    listed(tmp_path, open_vault, closed, client)

    assert [place.name for place in desk_screens.desk_notes.listed_places(desk.plans.Workspace(bakery))] == ["shelf"]
    desk_screens.draw_places(bakery)
    titles = [json.loads(file.read_text(encoding="utf-8"))["title"] for file in state.desks_home().glob("*/desk.json")]
    assert titles == ["shelf"]
    assert list(noted(open_vault)) == ["proofing"]
    assert noted(open_vault)["proofing"]["name"] == "shelf/proofing"


def test_a_vault_needs_no_route_to_be_read(bakery: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    vault = a_vault(tmp_path)
    committed(vault, "proofing.md", a_note("Dough rises faster when warm.", "aliases:\n  - reading-4\n"))
    listed(tmp_path, vault)
    assert desk.main(["readings", "reading-4", "--path", str(vault)]) == 0
    assert "shelf/proofing" in capsys.readouterr().out


def test_links_go_out_and_come_back_whichever_way_they_are_written(bakery: Path):
    committed(bakery, "docs/ovens.md", a_note(body="See [[rye|the rye]] and [the salt](salt.md)."))
    committed(bakery, "docs/rye.md", a_note("One mill."))
    committed(bakery, "docs/salt.md", a_note("Sea salt.", body="As [[ovens]] says."))
    drawn, store = on_desk(bakery)
    states = desk_screens.piece_states(drawn, store)
    assert [one["number"] for one in states["ovens"]["links"]] == ["salt", "rye"]
    assert [one["number"] for one in states["rye"]["back"]] == ["ovens"]
    assert [one["number"] for one in states["ovens"]["back"]] == ["salt"]
    page = desk_page.project_page(drawn)
    assert "href='#qr-rye'>the rye</a>" in page


def test_a_note_takes_the_place_of_the_pieces_it_names(bakery: Path):
    committed(bakery, "docs/reading/1.md", "---\nday: 2026-12-30\n---\n\n# Ovens in short\n\nStone.\n")
    assert list(noted(bakery)) == ["1"]
    committed(bakery, "docs/ovens.md", a_note(front="aliases: [reading-1]\n"))
    assert list(noted(bakery)) == ["ovens"]


def test_the_page_shows_the_short_view_and_the_rest_below(bakery: Path):
    (bakery / "docs").mkdir(exist_ok=True)
    (bakery / "docs/oven.png").write_bytes(plain(30))
    committed(bakery, "docs/ovens.md", a_note("Stone wins.\n\n![[oven.png]]"))
    drawn, _ = on_desk(bakery)
    page = desk_page.project_page(drawn)
    screen = page[page.index("class='screen piece note'") :].split("</section>")[0]
    short, rest = screen.split("<details")
    assert "Stone wins." in short
    assert "<img" in short
    assert "The long story" in rest
    assert "data-kind=dolink" not in screen
    assert "bakery/ovens" in screen


def test_what_is_asked_on_a_note_reaches_a_session_and_the_note_stays(bakery: Path, capsys: pytest.CaptureFixture[str]):
    path = committed(bakery, "docs/ovens.md", a_note())
    assert give(bakery, "r-ovens", capsys, kind="link", option="ovens")[0] == 1
    assert give(bakery, "r-ovens", capsys, kind="words", words="and the steel one?")[0] == 0
    before = path.read_bytes()
    assert take(bakery, number="r-ovens") == 1
    capsys.readouterr()
    assert take(bakery, "--understood", "Compare the steel one.", number="r-ovens") == 0
    said = capsys.readouterr().out
    assert "and the steel one?" in said
    assert "note bakery/ovens" in said
    assert path.read_bytes() == before
    assert desk.main(["say", "r-ovens", "--state", "done", "--path", str(bakery)]) == 0


def test_one_notes_name_may_end_like_anothers(bakery: Path, capsys: pytest.CaptureFixture[str]):
    committed(bakery, "docs/rye.md", a_note("Rye."))
    committed(bakery, "docs/wild-r-rye.md", a_note("Wild rye."))
    assert give(bakery, "r-wild-r-rye", capsys, kind="more")[0] == 0
    assert on_desk(bakery)[1].all_given("r-rye") == []


def test_no_study_is_written_as_a_piece_any_more(bakery: Path, capsys: pytest.CaptureFixture[str]):
    assert desk.main(["reading", "Ovens", "--sentence", "x", "--path", str(bakery)]) == 1
    assert "## In short" in capsys.readouterr().err
    assert not (bakery / "docs/reading").exists()
