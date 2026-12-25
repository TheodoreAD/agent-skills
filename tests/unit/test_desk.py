"""The desk, `skills/plan-conveyor/scripts/desk.py`: which open questions may be put to somebody."""

# The script is loaded by path, so every symbol it exposes is Any by construction.
# pyright: reportAny=false

import importlib.util
import json
import subprocess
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
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return _new_repo(projects / "mine" / "bakery")


def _new_repo(repo: Path) -> Path:
    (repo / "docs" / "decisions").mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    (repo / "docs" / "decisions" / "1.md").write_text(about("ovens", asked_by="ovens-job"), encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "start")
    return repo


def files_of(repo: Path) -> tuple[dict[str, object], dict[str, object]]:
    home = desk.project_of(repo).home
    return tuple(json.loads((home / name).read_text(encoding="utf-8")) for name in ("desk.json", "waiting.json"))


def test_subjects_says_what_waits_and_writes_it_down(bakery: Path, capsys: pytest.CaptureFixture[str]):
    blocked = about("ovens", blocks="work (No bread is baked until then.)")
    (bakery / "docs/decisions/2.md").write_text(blocked, encoding="utf-8")
    assert desk.main(["subjects", "--path", str(bakery), "--json"]) == 0

    about_it, waits = files_of(bakery)
    assert json.loads(capsys.readouterr().out) == waits
    assert (about_it["repo"], about_it["title"], about_it["private"]) == (str(bakery), "bakery", False)
    assert about_it["run"] == [sys.executable, str(SCRIPTS / "desk.py")]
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
        }
    ]


def test_a_long_title_is_cut_at_a_word():
    assert desk._shorter("Ovens") == "Ovens"
    assert desk._shorter("Which ovens the new bakery gets") == "Which ovens the new…"
    assert len(desk._shorter("x" * 60)) == 24


def test_a_clients_project_is_marked(bakery: Path):
    client = _new_repo(bakery.parents[1] / "client" / "shop")
    assert desk.project_of(client).private
    assert not desk.project_of(bakery).private


def test_a_changed_record_is_in_the_list_at_once_where_there_is_a_desk(bakery: Path):
    answer = ["answer", "1", "--words", "stone", "--option", "A", "--path", str(bakery)]
    assert decisions.main([*answer[:-2], "--dir", str(bakery / "docs/decisions")]) == 0
    assert not desk.desks_home().exists()

    git(bakery, "checkout", "-q", "--", ".")
    desk.refresh(bakery)
    assert decisions.main(answer) == 0
    assert files_of(bakery)[1]["subjects"] == []


def test_the_list_that_cannot_be_written_stops_no_decision(
    bakery: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    desk.refresh(bakery)

    def full(*_args: object) -> None:
        raise OSError("no space left")

    monkeypatch.setattr(desk, "_write", full)
    assert decisions.main(["set", "1", "--topic", "bread", "--path", str(bakery)]) == 0
    assert "was not brought up to date: no space left" in capsys.readouterr().err


def test_a_question_asked_in_a_worktree_waits_before_it_is_merged(bakery: Path, tmp_path: Path):
    other = bakery.parent / "other"
    git(bakery, "worktree", "add", "-q", "-b", "other", str(other))
    asked = ["--ask", "Which flour?", "--topic", "flour", "--anyway", "--path", str(other)]
    assert decisions.main(["new", "The flour", *asked]) == 0
    (other / "docs/decisions/2.md").write_text(about("flour"), encoding="utf-8")

    for place in (bakery, other):
        assert [s["topic"] for s in desk.refresh(place)["subjects"]] == ["flour", "ovens"]

    assert decisions.main(["answer", "1", "--words", "stone", "--option", "A", "--path", str(other)]) == 0
    assert [s["topic"] for s in desk.refresh(bakery)["subjects"]] == ["flour"]


def test_every_desk_at_once(bakery: Path, capsys: pytest.CaptureFixture[str]):
    second = bakery.parent / "dairy"
    git(bakery, "clone", "-q", str(bakery), str(second))  # a clone is the same project, and a desk of its own
    for repo in (bakery, second):
        desk.refresh(repo)
    gone = desk.desks_home() / "gone"
    gone.mkdir()
    (gone / "desk.json").write_text(json.dumps({"repo": str(bakery.parent / "gone")}), encoding="utf-8")
    capsys.readouterr()
    assert desk.main(["subjects", "--all", "--json"]) == 0
    assert [d["title"] for d in json.loads(capsys.readouterr().out)["desks"]] == ["bakery", "dairy"]


def test_the_projects_file_is_remembered(bakery: Path):
    extras = {"schema": "desk/1", "title": "The bakery", "questions": {"1": {"look": True}}}
    file = bakery / "desk-extras.json"
    file.write_text(json.dumps(extras), encoding="utf-8")
    assert desk.refresh(bakery, str(file))["not_shown"] == 1
    again = desk.refresh(bakery)
    assert (again["title"], again["not_shown"]) == ("The bakery", 1)
