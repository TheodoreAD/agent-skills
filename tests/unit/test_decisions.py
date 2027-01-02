"""The decision ledger, `skills/plan-conveyor/scripts/decisions.py`.

The expected values are written by hand. The cases are the shapes that a real log of some 350
decisions had: an answer corrected later, a part of one replaced, two names for one question, two
branches that take one number.
"""

import dataclasses
import importlib.util
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "plan-conveyor" / "scripts"


def _load(name: str):
    """A script by its path. `decisions.py` imports `plans` by name, so that one is loaded first."""
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_load("plans")
decisions = _load("decisions")
# `new` and `reply` import these on use, which stand beside the script when it runs but not here.
for _name in (
    "desk_state",
    "desk_ground",
    "desk_news",
    "desk_reading",
    "desk_branch",
    "desk_done",
    "desk_notes",
    "desk_questions",
    "desk_screens",
    "desk_words",
    "desk",
):
    _load(_name)

FULL = """\
---
asked: 2026-12-20
short: Round the times up?
topic: times
also: 57a
undo: "some work: the cards are printed again"
will: Every time is rounded up.
replaces: 60, 93 (only the soups, for now)
carried-out: docs/times.md
---

# Are baking times rounded?

## Asked

Round every baking time up, or keep the short ones exact?

Eggs are timed in seconds today.

## Options

- **A, Round up**: one rule, a little less exact
- **B, Keep short ones exact, to the half minute** (Keep short ones)

|           | A          | B          |
| --------- | ---------- | ---------- |
| Time lost | 3 percent  | none       |
| The bar   | ![](bar-a) | ![](bar-b) |

Recommended: A (leaning). It is one rule for every recipe.

Without an answer: the times are rounded up.

## Answered 2026-12-22 by the user: B, changed

> do B, but try eggs in half minutes

Eggs get half minutes; the rest is whole.
"""


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", check=True)
    return done.stdout.strip()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "recipes"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "t")
    git(root, "config", "user.email", "t@example.invalid")
    git(root, "commit", "-q", "--allow-empty", "-m", "start")
    return root


def run(repo: Path, command: str, *args: str) -> int:
    return decisions.main([command, *args, "--dir", str(repo / "docs/decisions")])


def write(repo: Path, number: str, title: str, front: str = "", answered: bool = True) -> None:
    folder = repo / "docs/decisions"
    folder.mkdir(parents=True, exist_ok=True)
    body = "## Answered 2026-12-21 by the user\n\n> yes\n" if answered else "## Asked\n\nWhich?\n"
    (folder / f"{number}.md").write_text(f"---\n{front}---\n\n# {title}\n\n{body}", encoding="utf-8")


def ledger(repo: Path):
    return decisions.load(repo / "docs/decisions", repo)


# ---------------------------------------------------------------- the file


def test_a_full_record_reads_as_written():
    record = decisions.parse(FULL, "151")
    assert record.ask == "Round every baking time up, or keep the short ones exact?"
    assert record.context == "Eggs are timed in seconds today."
    assert [tuple(o) for o in record.options] == [
        ("A", "Round up", "one rule, a little less exact", ""),
        ("B", "Keep short ones exact, to the half minute", "", "Keep short ones"),
    ]
    assert record.sure == "leaning"
    assert tuple(record.rows[0]) == ("Time lost", ("3 percent", "none"))
    assert tuple(record.recommended) == ("A", "It is one rule for every recipe.")
    assert record.otherwise == "the times are rounded up."
    assert [tuple(link) for link in record.links("replaces")] == [("60", ""), ("93", "only the soups, for now")]
    answer = record.answers[0]
    assert (answer.on, answer.by, answer.option, answer.exact) == ("2026-12-22", "user", "B", False)
    assert answer.words == "do B, but try eggs in half minutes"
    assert answer.effect == "Eggs get half minutes; the rest is whole."


def test_a_record_is_written_as_it_was_read():
    assert decisions.render(decisions.parse(FULL, "151")) == FULL


def test_a_formatter_that_wraps_the_quote_changes_nothing():
    wrapped = FULL.replace("> do B, but try eggs", "> do B, but try\n> eggs")
    assert decisions.parse(wrapped, "151") == decisions.parse(FULL, "151")


FORMATTED = """\
---
short: Which oven bakes the bread?
undo: "easy: Both ovens stay."
---

# The bread oven

## Asked

Which oven bakes the bread from now on?

## Options

- **A, The stone oven**: slower
- **B, The steel oven**: faster

|       | A     | B    |
| ----- | ----- | ---- |
| Crust | thick | thin |

Without an answer: nothing changes
"""

LONG = (
    "The stone oven is taken into use from Monday on, and the steel one is kept for the rolls only, as the baker asked."
)


def test_an_answer_leaves_the_rest_of_a_formatted_record_as_it_was(repo):
    """And what it adds stands as the formatter writes it, so the repo's gate takes the file."""
    folder = repo / "docs/decisions"
    folder.mkdir(parents=True)
    (folder / "1.md").write_bytes(FORMATTED.encode())
    assert run(repo, "answer", "1", "--option", "A", "--words", "yes", "--effect", LONG, "--on", "2027-01-01") == 0
    assert (folder / "1.md").read_text(encoding="utf-8") == FORMATTED + (
        "\n## Answered 2027-01-01 by the user: A\n\n> yes\n\n"
        "The stone oven is taken into use from Monday on, and the steel one is kept for the rolls only, as\n"
        "the baker asked.\n"
    )
    assert decisions.main(["set", "1", "--will", "Bread: moves", "--dir", str(folder)]) == 0
    assert 'will: "Bread: moves"\n' in (folder / "1.md").read_text(encoding="utf-8")


def test_a_new_record_has_its_table_and_quotes_as_the_formatter_writes_them():
    record = decisions.parse(FORMATTED, "1")
    assert decisions.render(record) == FORMATTED


# ---------------------------------------------------------------- what the ledger works out


def test_a_whole_replacement_changes_the_state_and_a_part_does_not(repo):
    write(repo, "60", "The default is 180 degrees")
    write(repo, "93", "Pans have one size")
    write(repo, "102", "The default is 200 degrees", "replaces: 60, 93 (only the soups)\n")
    found = ledger(repo)
    assert found.state(found.by_id["60"]) == "replaced"
    assert found.state(found.by_id["93"]) == "decided"
    assert [tuple(link) for link in found.replaced_by["93"]] == [("102", "only the soups")]


def test_a_replacement_that_is_only_asked_replaces_nothing(repo):
    write(repo, "60", "The default is 180 degrees")
    write(repo, "102", "A hotter default?", "replaces: 60\n", answered=False)
    found = ledger(repo)
    assert found.state(found.by_id["60"]) == "decided"


def test_what_rests_on_a_replaced_decision_is_a_fault(repo):
    write(repo, "60", "The default is 180 degrees")
    write(repo, "61", "Times follow the default", "depends-on: 60\n")
    write(repo, "102", "The default is 200 degrees", "replaces: 60\n")
    assert [tuple(f) for f in ledger(repo).faults] == [("61", "rests on 60, which 102 replaced")]


def test_links_to_nothing_circles_and_missing_pages_are_faults(repo):
    write(repo, "1", "One", "replaces: 2\n")
    write(repo, "2", "Two", "replaces: 1\n")
    write(repo, "3", "Three", "depends-on: 9\ncarried-out: docs/gone.md\n")
    assert [tuple(f) for f in ledger(repo).faults] == [
        ("1", "replaces itself in a circle"),
        ("2", "replaces itself in a circle"),
        ("3", "depends-on 9, which is not there"),
        ("3", "carried-out docs/gone.md, which is not there"),
    ]


def test_a_page_in_the_home_folder_is_not_looked_for(repo):
    write(repo, "1", "One", "evidence: ~/notes/ovens.md (the study), docs/gone.md\n")
    assert [tuple(f) for f in ledger(repo).faults] == [("1", "evidence docs/gone.md, which is not there")]


def test_an_old_name_finds_the_record_and_a_shared_one_asks_which(repo, capsys):
    write(repo, "60", "The oven", "also: 20a\n")
    assert ledger(repo).get("20a").id == "60"
    write(repo, "61", "The grill", "also: 20a\n")
    assert run(repo, "show", "20a") == 1
    assert "20a is a name of 60, 61: say which" in capsys.readouterr().err


# ---------------------------------------------------------------- numbers


@pytest.mark.parametrize(("refusals", "claimed"), [(1, True), (9, False)], ids=["once", "always"])
def test_a_write_that_git_refuses_is_asked_for_again(repo, monkeypatch, refusals, claimed):
    write(repo, "416", "The last one")
    real, refused = decisions.plans.git, []

    def git_refusing(args, *rest, **options):
        if args[0] == "hash-object" and len(refused) < refusals:
            refused.append(args)
            return None
        return real(args, *rest, **options)

    monkeypatch.setattr(decisions.plans, "git", git_refusing)
    if claimed:
        assert decisions.claim_number(repo / "docs/decisions", "") == "417"
        assert refused
    else:
        with pytest.raises(decisions.DecisionError, match="could not write"):
            decisions.claim_number(repo / "docs/decisions", "")


def test_two_worktrees_never_get_one_number(repo, tmp_path):
    write(repo, "416", "The last one")
    git(repo, "add", "docs")
    git(repo, "commit", "-q", "-m", "one")
    other = tmp_path / "other"
    git(repo, "worktree", "add", "-q", "-b", "side", str(other))
    folders = [repo / "docs/decisions", other / "docs/decisions"] * 4
    with ThreadPoolExecutor(8) as pool:
        numbers = list(pool.map(lambda folder: decisions.claim_number(folder, ""), folders))
    assert sorted(numbers) == [str(n) for n in range(417, 425)]


def test_two_repos_in_one_store_count_apart(repo):
    (repo / "a").mkdir()
    (repo / "b").mkdir()
    assert decisions.claim_number(repo / "a", "x/a") == "1"
    assert decisions.claim_number(repo / "b", "x/b") == "1"
    assert decisions.claim_number(repo / "a", "x/a") == "2"


def test_renumber_takes_my_version_and_names_what_cites_it(repo, tmp_path, capsys):
    write(repo, "417", "Theirs")
    write(repo, "418", "Rests on mine", "depends-on: 417\n")
    mine = tmp_path / "mine.md"
    mine.write_text("---\n---\n\n# Mine\n\n## Asked\n\nWhich?\n", encoding="utf-8")
    assert run(repo, "renumber", "417", "--file", str(mine)) == 0
    assert "look at 418: depends-on names 417" in capsys.readouterr().out
    found = ledger(repo)
    assert (found.by_id["417"].title, found.by_id["419"].title) == ("Theirs", "Mine")


# ---------------------------------------------------------------- the commands


def test_a_decision_just_made_is_one_command(repo):
    assert run(repo, "new", "No comments under recipes", "--words", "no comments please") == 0
    record = ledger(repo).by_id["1"]
    assert ledger(repo).state(record) == "decided"
    assert (record.answers[0].by, record.answers[0].words) == ("user", "no comments please")


def test_a_question_is_asked_answered_and_corrected(repo, capsys):
    assert (
        run(
            repo,
            "new",
            "Round times?",
            "--ask",
            "Round them?",
            "--choice",
            "A: Yes",
            "--choice",
            "B: No",
            "--row",
            "Lost: 3 percent | none",
            "--recommend",
            "A: one rule",
            "--acting-on",
            "A since 2026-12-22",
        )
        == 0
    )
    assert ledger(repo).state(ledger(repo).by_id["1"]) == "open"
    assert run(repo, "answer", "1", "--words", "do B", "--option", "B") == 0
    assert run(repo, "answer", "1", "--words", "i meant eggs only", "--option", "B", "--changed") == 0
    capsys.readouterr()
    assert run(repo, "show", "1", "--json") == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["schema"] == "decisions/1"
    record = shown["records"][0]
    assert [a["words"] for a in record["answers"]] == ["do B", "i meant eggs only"]
    assert record["answers"][1]["exact"] is False
    assert record["rows"] == [{"label": "Lost", "kind": "words", "cells": ["3 percent", "none"]}]
    assert "acting_on" not in record


def test_words_are_only_ever_the_users(repo, capsys):
    assert run(repo, "new", "A size", "--words", "one litre", "--by", "agent") == 1
    assert "only for" not in capsys.readouterr().out
    assert not (repo / "docs/decisions/1.md").exists()


def test_find_shows_what_replaced_a_hit(repo, capsys):
    write(repo, "60", "The oven default is 180 degrees")
    write(repo, "102", "Everything bakes hotter", "replaces: 60\n")
    write(repo, "7", "Soups have no photo")
    assert run(repo, "find", "oven", "default") == 0
    out = capsys.readouterr().out
    assert "60    [replaced by 102] The oven default is 180 degrees" in out
    assert "102   [decided 2026-12-21 by the user] Everything bakes hotter" in out
    assert "Soups" not in out


def test_check_names_a_page_that_cites_a_replaced_or_a_missing_decision(repo, capsys):
    write(repo, "60", "The default is 180 degrees")
    write(repo, "102", "The default is 200 degrees", "replaces: 60\n")
    (repo / "page.md").write_text(
        "By decision 60 the oven is mild.\nDecision 60 was ended by 102.\nSee questions 102 and 77.\n", encoding="utf-8"
    )
    git(repo, "add", "page.md")
    assert run(repo, "check") == 0
    capsys.readouterr()
    assert run(repo, "check", "--citations") == 1
    assert capsys.readouterr().out.splitlines() == [
        "page.md:1 names decision 60, which 102 replaced",
        "page.md:3 names decision 77, which is not there",
    ]


def test_show_names_the_commits_that_carry_a_decision_out(repo, capsys):
    write(repo, "14", "Photos stay square")
    write(repo, "141", "Cards print in grey")
    git(repo, "commit", "-q", "--allow-empty", "-m", "Photos: crop them\n\nDecision: 14")
    git(repo, "commit", "-q", "--allow-empty", "-m", "Printing follows decisions 139, 140 and 141")
    assert run(repo, "show", "14", "141", "--json") == 0
    records = json.loads(capsys.readouterr().out)["records"]
    assert [[c["why"] for c in r["carried_out"]] for r in records] == [
        ["Photos: crop them"],
        ["Printing follows decisions 139, 140 and 141"],
    ]


def test_an_export_comes_back_as_the_same_records(repo, tmp_path, capsys):
    (repo / "docs/decisions").mkdir(parents=True)
    (repo / "docs/times.md").write_text("times\n", encoding="utf-8")
    (repo / "docs/decisions/151.md").write_text(FULL, encoding="utf-8")
    write(repo, "60", "The oven")
    write(repo, "93", "The pans")
    assert run(repo, "list", "--all", "--json") == 0
    exported = tmp_path / "all.json"
    exported.write_text(capsys.readouterr().out, encoding="utf-8")
    other = tmp_path / "other"
    assert decisions.main(["import", str(exported), "--dir", str(other), "--apply"]) == 0
    assert (other / "151.md").read_text(encoding="utf-8") == FULL


def test_import_is_a_dry_run_and_numbers_only_the_nameless(repo, tmp_path, capsys):
    write(repo, "60", "The oven")
    answer = {"on": "2026-12-21", "by": "user", "words": "yes"}
    source = tmp_path / "old.json"
    records = [{"id": "60", "title": "Not taken"}, {"id": "70e", "title": "The menu", "answers": [answer]}]
    records.append({"id": "", "title": "No comments", "answers": [answer]})
    source.write_text(json.dumps({"schema": "decisions/1", "records": records}), encoding="utf-8")
    assert run(repo, "import", str(source)) == 0
    assert "nothing written" in capsys.readouterr().out
    assert [r.id for r in ledger(repo).records] == ["60"]
    assert run(repo, "import", str(source), "--apply") == 0
    assert [(r.id, r.title) for r in ledger(repo).records] == [
        ("60", "The oven"),
        ("70e", "The menu"),
        ("71", "No comments"),
    ]


@pytest.mark.parametrize(
    ("line", "names"),
    [
        ("(decision 13c, 2026-12-21; as before)", ["13c"]),
        ("see questions 139, 140 and 141", ["139", "140", "141"]),
        ("[DECISION 2026-11-29] no adverts", []),
        ("Decision 60's reason", ["60"]),
        ("the decision 3 people made", ["3"]),
    ],
)
def test_a_citation_is_a_number_and_never_a_date(repo, line, names):
    write(repo, "1", "One")
    (repo / "page.md").write_text(line + "\n", encoding="utf-8")
    git(repo, "add", "page.md")
    assert [cite.name for cite in decisions.citations(repo, ledger(repo))] == names


def test_the_number_of_a_group_names_its_questions(repo, capsys):
    write(repo, "20c", "The tray")
    write(repo, "60", "The oven", "also: 20a, 20b\n")
    assert [r.id for r in ledger(repo).named("20")] == ["20c", "60"]
    assert run(repo, "show", "20") == 1
    assert "20 is a group of questions: 20c, 60" in capsys.readouterr().err


def test_a_pasted_reply_is_matched_and_never_guessed(repo, capsys):
    ask = ("--ask", "Which?", "--choice", "A: On the front page", "--choice", "B: In the menu")
    for title in ("Where?", "Where else?", "Where last?", "Where at all?", "Which way?"):
        assert run(repo, "new", title, *ask, "--recommend", "B: it is tidy", "--anyway") == 0
    text = '1: on the front page. 2: yes. 3: not now. 4: none of these: "in the footer". 5: B but smaller. 9: A'
    capsys.readouterr()
    assert run(repo, "reply", text) == 1
    assert all(record.answers == () for record in ledger(repo).records)
    assert run(repo, "reply", text, "--apply", "--on", "2026-12-25") == 1
    assert "5     NOT UNDERSTOOD: 'B but smaller.' is none of" in capsys.readouterr().out
    found = ledger(repo)
    assert [[(a.option, a.words) for a in r.answers] for r in found.records] == [
        [("A", "on the front page.")],
        [("B", "yes.")],
        [],
        [("", "in the footer")],
        [],
    ]
    assert [found.state(r) for r in found.records] == ["decided", "decided", "open", "decided", "open"]
    assert found.by_id["3"].front["put-off"] == f"unchanged {decisions.fingerprint(found, found.by_id['3'])}"


def test_not_now_lasts_until_the_question_changes(repo):
    ask = ("--ask", "Which oven?", "--choice", "A: Stone", "--choice", "B: Steel", "--anyway")
    assert run(repo, "new", "The baker?", "--ask", "Who bakes?") == 0
    assert run(repo, "new", "The oven?", *ask, "--depends-on", "1") == 0

    def put_off() -> bool:
        found = ledger(repo)
        return decisions.is_put_off(found, found.by_id["2"], "2026-12-25")

    assert run(repo, "reply", '2: not now: "after the holidays"', "--apply") == 0
    assert ledger(repo).by_id["2"].front["put-off"].endswith(": after the holidays")
    assert put_off()
    assert run(repo, "set", "2", "--topic", "ovens", "--evidence", "docs/ovens.md") == 1  # that page is not there
    assert put_off()
    assert run(repo, "set", "2", "--short", "Which oven for the bread?") == 1
    assert not put_off()
    assert run(repo, "set", "2", "--put-off", "unchanged", "--short", "Which oven for all bread?") == 1
    assert put_off()
    assert run(repo, "answer", "1", "--words", "both of us") == 0
    assert not put_off()


def test_a_question_without_options_keeps_what_happens_without_an_answer(repo):
    asked = ("--ask", "What do you see?", "--context", "![A loaf](loaf.png)", "--otherwise", "it stays so")
    assert run(repo, "new", "The loaf?", *asked) == 0
    (record,) = ledger(repo).records
    assert (record.options, record.otherwise) == ((), "it stays so")
    assert decisions.parse(decisions.render(record), record.id, record.path) == record


def test_a_plan_and_its_decisions_find_each_other(repo, capsys):
    (repo / "plans").mkdir()
    (repo / "plans/2026-12-20-ovens.md").write_text("# Ovens\n\nBy decision 2 and decision 4a.\n", encoding="utf-8")
    (repo / "plans/2026-12-21-oven-doors.md").write_text("# Doors\n", encoding="utf-8")
    write(repo, "1", "Stone or steel", "blocks: plans/2026-12-20-ovens.md\n", answered=False)
    write(repo, "2", "How hot")
    write(repo, "3", "Flour", "evidence: plans/2026-11-01-flour.md (retired since)\n")
    write(repo, "4a", "Doors")

    def of(plan: str) -> list[str]:
        assert run(repo, "list", "--plan", plan, "--json") == 0
        return [record["id"] for record in json.loads(capsys.readouterr().out)["records"]]

    assert of("plans/2026-12-20-ovens.md") == ["1", "2", "4a"]
    assert of("2026-12-20-ovens") == ["1", "2", "4a"]
    assert of("flour") == ["3"]
    assert run(repo, "list", "--plan", "oven") == 1
    assert "2026-12-20-ovens, 2026-12-21-oven-doors: say which" in capsys.readouterr().err
    assert run(repo, "list", "--plan", "yeast") == 1
    capsys.readouterr()
    assert run(repo, "show", "2") == 0
    assert "      named in 2026-12-20-ovens.md" in capsys.readouterr().out.splitlines()
    assert run(repo, "show", "2", "1", "--json") == 0
    shown = json.loads(capsys.readouterr().out)["records"]
    assert [record["cited_by"] for record in shown] == [["2026-12-20-ovens.md"], []]


def test_a_week_holds_what_was_asked_or_answered_in_it(repo, capsys):
    write(repo, "1", "Asked before, answered in it", "asked: 2026-12-20\n")  # answered on Monday 21 December
    write(repo, "2", "Asked in it", "asked: 2026-12-27\n", answered=False)
    write(repo, "3", "Asked after", "asked: 2026-12-28\n", answered=False)
    write(repo, "4", "No day known", answered=False)
    assert run(repo, "list", "--week", "2026-W52") == 0
    out = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in out if line[0].isdigit()][:2] == ["1", "2"]
    assert out[-1] == "2 decision(s): 1 open, 1 decided"
    assert run(repo, "list", "--week", "2026-W51", "--json") == 0
    assert [r["id"] for r in json.loads(capsys.readouterr().out)["records"]] == ["1"]
    assert run(repo, "list", "--week", "52") == 1


def test_a_question_says_which_session_asked(repo, tmp_path):
    assert run(repo, "new", "The oven?", "--ask", "Which?", "--asked-by", "ovens") == 0
    found = ledger(repo)
    data = decisions.as_json(found, found.records)
    assert data["records"][0]["asked_by"] == "ovens"
    assert decisions.from_json(data["records"][0], tmp_path).front["asked-by"] == "ovens"


def test_a_reply_may_answer_several_numbers_at_once(repo):
    for title in ("One?", "Two?", "Three?"):
        assert run(repo, "new", title, "--ask", "Do it?", "--anyway") == 0
    assert run(repo, "reply", "1 to 3: accept", "--apply") == 0
    assert [r.answers[0].words for r in ledger(repo).records] == ["accept"] * 3


@pytest.mark.parametrize("effect", ["Text\n-", "Text\n---", "Text\n===", "## A heading"])
def test_text_that_a_formatter_would_turn_into_a_heading_is_refused(repo, capsys, effect):
    assert run(repo, "new", "Cards are thick", "--words", "thick cards", "--effect", effect) != 0
    assert "would not read back" in capsys.readouterr().err
    assert ledger(repo).records == ()


def test_a_list_and_a_rule_after_a_blank_line_are_fine(repo):
    effect = "Text\n\n- one\n- two\n\n---\n\nmore"
    assert run(repo, "new", "Cards are thick", "--words", "thick cards", "--effect", effect) == 0
    assert ledger(repo).records[0].answers[0].effect == effect


def test_new_confirms_a_replacement_and_asks_only_about_the_others(repo, capsys):
    write(repo, "60", "The oven default is 180 degrees")
    assert run(repo, "new", "The oven default is 200 degrees", "--words", "make it hotter", "--replaces", "60") == 0
    out = capsys.readouterr().out
    assert "replaces 60, which now says so by itself" in out
    assert "near:" not in out
    assert "set " not in out
    assert run(repo, "new", "The oven default is shown", "--words", "show it") == 0
    assert "near:  60" in capsys.readouterr().out


def test_a_page_s_message_is_read_with_the_words_in_quotes_left_whole(repo, tmp_path, capsys):
    long = [
        {"key": "A", "name": "All five, one by one, now", "label": "Judge them now"},
        {"key": "B", "name": "Later on"},
    ]
    records = [{"id": str(n), "title": f"Question {n}", "ask": "Which?", "options": long} for n in range(1, 8)]
    source = tmp_path / "asked.json"
    source.write_text(json.dumps({"schema": "decisions/1", "records": records}), encoding="utf-8")
    assert run(repo, "import", str(source), "--apply") == 0
    message = tmp_path / "message.txt"
    message.write_text(
        "My decisions\n"
        '1: Judge them now: "1: agree, 2 to 4: disagree, see 6: no"\n'
        "2: show me more\n"
        '3: in my words: "the \\"back\\" page"\n'
        "4: Judge them now\n"
        '5: none of these: "7: is better"\n'
        "6: Later on\n6: Judge them now\n",
        encoding="utf-8",
    )
    assert run(repo, "reply", "--file", str(message), "--apply") == 1
    out = capsys.readouterr().out
    assert "2     NOT UNDERSTOOD: 'show me more' asks to see more before it is answered" in out
    assert "6     NOT UNDERSTOOD: '' is answered twice, differently" in out
    answers = [[(a.option, a.exact, a.words) for a in r.answers] for r in ledger(repo).records]
    assert answers == [
        [("A", False, "1: agree, 2 to 4: disagree, see 6: no")],
        [],
        [("", True, 'the "back" page')],
        [("A", True, "Judge them now")],
        [("", True, "7: is better")],
        [],
        [],
    ]


def test_a_label_that_would_not_read_back_is_refused(repo, tmp_path):
    record = {
        "id": "1",
        "title": "One",
        "ask": "Which?",
        "options": [{"key": "A", "name": "Yes", "label": "Yes (now)"}],
    }
    source = tmp_path / "asked.json"
    source.write_text(json.dumps({"schema": "decisions/1", "records": [record]}), encoding="utf-8")
    assert run(repo, "import", str(source), "--apply") == 1
    assert ledger(repo).records == ()


def test_long_words_keep_their_paragraphs(repo):
    said = "Both ovens, please.\n\n- the stone one for bread\n- the steel one for cake\n> and no third\n## never"
    assert run(repo, "new", "The ovens", "--ask", "Which oven?") == 0
    assert run(repo, "answer", "1", "--words", said) == 0
    text = (repo / "docs/decisions/1.md").read_text(encoding="utf-8")
    assert "> Both ovens, please.\n>\n> - the stone one for bread\n>\n" in text
    [answer] = ledger(repo).get("1").answers
    assert answer.words.split("\n\n") == [line for line in said.split("\n") if line]


def test_words_that_a_formatter_wrapped_are_one_paragraph():
    text = "# A\n\n## Asked\n\nWhat?\n\n## Answered 2026-12-25 by the user\n\n> one long\n> line\n>\n> another\n"
    assert decisions.parse(text, "1").answers[0].words == "one long line\n\nanother"


def test_an_answer_to_words_that_changed_since_is_reported(repo):
    assert run(repo, "new", "The oven", "--ask", "Which oven?", "--short", "Which oven?") == 0
    record = ledger(repo).get("1")
    answer = decisions.Answer("2026-12-25", "user", words="stone", to=decisions.text_mark(record), given="17-1")
    path = repo / "docs/decisions/1.md"
    text = decisions.render(dataclasses.replace(record, answers=(answer,)))
    path.write_text(text, encoding="utf-8")

    assert "<!-- to " in text
    assert ledger(repo).get("1").answers == (answer,)
    assert ledger(repo).faults == []
    path.write_text(text.replace("short: Which oven?", "short: Which bakery?"), encoding="utf-8")
    assert [fault.what for fault in ledger(repo).faults] == [
        "read differently when it was answered: does the answer still fit?"
    ]


def test_words_in_a_row_of_pictures_stay_words(repo, tmp_path):
    rows = [{"label": "Look", "kind": "pictures", "cells": ["stone", "=as today (at 32 a metre): the same"]}]
    options = [{"key": "A", "name": "Stone"}, {"key": "B", "name": "Steel"}]
    record = {"id": "7", "title": "The oven", "ask": "Which?", "options": options, "rows": rows}
    source = tmp_path / "in.json"
    source.write_text(json.dumps({"schema": "decisions/1", "records": [record]}), encoding="utf-8")
    assert run(repo, "import", str(source), "--apply") == 0
    assert "| as today (at 32 a metre): the same |" in (repo / "docs/decisions/7.md").read_text(encoding="utf-8")
    assert decisions.row_json(ledger(repo).get("7").rows[0]) == rows[0]


def test_words_written_as_a_picture_by_an_older_import_are_read_as_words():
    row = decisions.Row("Look", ("![](stone)", "![](=as today (at 32 a metre): the same)"))
    assert decisions.row_json(row)["cells"] == ["stone", "=as today (at 32 a metre): the same"]


def test_a_new_question_says_what_a_page_would_refuse(repo, capsys):
    long = "A: Round every single time up to the next full minute | one rule"
    asked = ["--ask", "Round?", "--short", "Round the times?", "--sure", "leaning", "--undo", "hard: printed"]
    advice = ["--recommend", "A: one rule. It is simple.", "--will", "Times are rounded.", "--otherwise", "rounded"]
    assert run(repo, "new", "Times", *asked, *advice, "--choice", long, "--choice", "B: Keep | no loss") == 0
    said = capsys.readouterr().out
    assert "option A's label has 10 words, at most 6" in said
    assert "the reason is more than one sentence" in said
    assert '"probably yes" on something hard to undo' in said

    assert run(repo, "check") == 0
    assert "NOTE 1 is not yet fit to be shown: option A's label" in capsys.readouterr().out


def test_an_option_takes_a_short_label(repo, capsys):
    choice = "A: Round every single time up to the next full minute | one rule | Round up"
    assert run(repo, "new", "Times", "--ask", "Round?", "--choice", choice, "--choice", "B: Keep | no loss") == 0
    assert ledger(repo).get("1").options[0].label == "Round up"
    assert "label has" not in capsys.readouterr().out


def test_set_rewords_an_open_question_and_no_answered_one(repo, capsys):
    (repo / "docs/decisions").mkdir(parents=True, exist_ok=True)
    run(repo, "new", "Ovens", "--ask", "Too long.", "--asked-by", "ovens-job", "--choice", "A: Stone")
    number = max(int(path.stem) for path in (repo / "docs/decisions").glob("*.md"))
    run(repo, "set", str(number), "--ask", "Which oven?", "--otherwise", "Both.")
    record = decisions.load(repo / "docs/decisions").by_id[str(number)]
    assert (record.ask, record.otherwise, record.front["asked-by"]) == ("Which oven?", "Both.", "ovens-job")

    run(repo, "answer", str(number), "--option", "A", "--by", "agent", "--effect", "Stone.")
    capsys.readouterr()
    assert run(repo, "set", str(number), "--ask", "Which pan?") == 1
    assert "write a new one" in capsys.readouterr().err


def test_a_flag_cut_short_is_refused(repo, capsys):
    """`--ask` was once taken for `--asked-by`, and the question went there without a word."""
    with pytest.raises(SystemExit):
        run(repo, "set", "1", "--asked", "Which oven?")
    assert "unrecognized arguments: --asked" in capsys.readouterr().err


def test_a_section_that_no_field_holds_is_never_dropped(repo, capsys):
    """`set` once wrote the record back without it, and `check` had found no fault."""
    write(repo, "7", "The oven", answered=False)
    path = repo / "docs/decisions/7.md"
    path.write_text(path.read_text(encoding="utf-8") + "\n## Context\n\nThe oven is old.\n", encoding="utf-8")
    before = path.read_text(encoding="utf-8")
    assert run(repo, "check") == 1
    assert "7 no field holds what stands under '## Context'" in capsys.readouterr().out
    assert run(repo, "set", "7", "--topic", "ovens") == 1
    assert "text would be lost" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == before
