"""Tests for `plans.py check`: which open plans the work since their last edit speaks against. The rules run
on plans and commits built here; the last tests drive real git through the command."""

# The module under test is a standalone CLI script, loaded by path because `skills/` holds no
# importable package — so every symbol it exposes is Any by construction.
# pyright: reportAny=false

import importlib.util
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "plan-conveyor" / "scripts" / "plans.py"
NAME = "2026-12-01-a-design.md"
EDITED = 1_000
MERGE = "Merge branch 'worktree-agent-a80b9651'"


def _load():
    spec = importlib.util.spec_from_file_location("plans_check_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


plans = _load()


def plan(text: str = "", status: str = "in-progress"):
    whole = f"---\nstatus: {status}\n---\n\n# A design\n\n{text}\n"
    return plans.PlanFile(
        path=Path("plans") / NAME, where="repo", status=status, updated="", tags=Counter(), text=whole
    )


def commit(message: str = "work", *files: str, when: int = EDITED + 1, letter: str = "M", lines: int = 40):
    rows = tuple((letter, path) for path in files)
    return plans.CheckedCommit("abc1234", when, message, rows, dict.fromkeys(files, lines))


def found(a_plan, *commits, edited: int | None = EDITED):
    edits = {} if edited is None else {a_plan.path.resolve(): edited}
    return plans.check_findings([a_plan], sorted(commits, key=lambda c: -c.when), edits)


def reasons(a_plan, *commits, edited: int | None = EDITED) -> list[str]:
    return [why for finding in found(a_plan, *commits, edited=edited) for why in finding.reasons]


@pytest.mark.parametrize(
    ("status", "listed"),
    [
        ("idea", False),
        ("in-progress", False),
        ("blocked on an answer", False),
        ("superseded by plans/2026-12-02-another.md", False),
        ("active", True),
        ("blocked", True),
        ("done", True),
        ("", True),
    ],
)
def test_a_status_outside_the_conventions_words_is_listed(status, listed):
    assert bool(reasons(plan(status=status))) is listed


@pytest.mark.parametrize(
    ("text", "later", "why", "strong"),
    [
        ("built in `src/app/view.py`", commit("x", "src/app/view.py"), "a file it names changed since", False),
        ("see src/app/view.py.", commit("x", "src/app/view.py", letter="D"), "a file it names was removed since", True),
        ("", commit(f"finish it (plans/{NAME})"), "a commit named it and left it alone", True),
        ("on worktree-agent-a80b9651", commit(MERGE), "a branch it names was merged since", True),
        ("waits for agent-a80b9651", commit(MERGE), "a branch it names was merged since", True),
    ],
)
def test_what_happened_after_the_plans_last_edit_lists_it_and_an_edit_silences_it(text, later, why, strong):
    """The half that matters is the second: a check that still fires on a corrected plan is learned
    to be ignored. On the text alone, three of these fired on 26 to 63 corrected plans of 193."""
    [finding] = found(plan(text), later)
    assert list(finding.reasons) == [why]
    assert finding.strong is strong
    assert reasons(plan(text), later, edited=later.when) == [], "the same commit may hold both"


@pytest.mark.parametrize(
    ("a_plan", "edited", "later"),
    [
        (plan("src/app/view.py", status="landed"), EDITED, commit("x", "src/app/view.py")),
        (plan("src/app/view.py"), None, commit("x", "src/app/view.py")),
        (plan("docs/design/view.md"), EDITED, commit("x", "docs/design/view.md")),
        (plan("on main"), EDITED, commit("Merge branch 'main'")),
        (plan("from origin/develop"), EDITED, commit("Merge remote-tracking branch 'origin/develop' into x")),
        (plan("src/app/view.py"), EDITED, commit("x", "src/app/viewer.py")),
        (plan(), EDITED, commit(f"plans/{NAME}: next step", f"plans/{NAME}")),
    ],
    ids=[
        "closed",
        "being edited now",
        "prose",
        "a branch everybody names",
        "the trunk brought in",
        "another file",
        "its own edit",
    ],
)
def test_what_is_no_news_about_a_plan_is_not_listed(a_plan, edited, later):
    assert reasons(a_plan, later, edited=edited) == []


def test_a_file_removed_and_written_again_changed_and_was_not_removed():
    newest = commit("back", "src/a.py", when=EDITED + 2, letter="A")
    gone = commit("gone", "src/a.py", letter="D")
    assert reasons(plan("src/a.py"), gone, newest) == ["a file it names changed since"]


def test_a_branch_merged_many_times_is_one_entry():
    """The first real run named one branch nine times and hid what else was there (2026-12-26)."""
    merges = [commit(MERGE, when=EDITED + n) for n in (1, 2, 3)]
    [finding] = found(plan("on worktree-agent-a80b9651"), *merges)
    assert finding.reasons == {"a branch it names was merged since": ["worktree-agent-a80b9651 (abc1234, 3 times)"]}


def test_a_changed_file_beside_a_strong_sign_is_shown_with_it():
    [finding] = found(plan("src/a.py"), commit(f"part of {NAME}", "src/a.py"))
    assert finding.strong
    assert len(finding.reasons) == 2


@pytest.mark.parametrize(
    ("text", "lines", "passing"),
    [
        ("see src/a.py", 40, True),
        ("src/a.py does it, and src/a.py is left", 40, False),
        ("src/a.py does it, and src/a.py is left", 2, True),
        ("src/a.py and src/b.py", 40, False),
    ],
    ids=["named-once", "named-twice", "named-twice-hardly-changed", "two-files"],
)
def test_a_passing_mention_comes_with_its_line_and_the_commit(text, lines, passing):
    [finding] = found(plan(text), commit("a rename", "src/a.py", "src/b.py", lines=lines))
    assert (f"line 7: {text}" in finding.passing) is passing
    assert ("a rename" in finding.passing) is passing


def test_a_change_says_how_much_of_it_there_was_since_the_plans_last_edit():
    """The commit before the plan's edit is no part of the count."""
    [finding] = found(
        plan("src/a.py"),
        commit("new", "src/a.py", when=EDITED + 2, lines=5),
        commit("newer", "src/a.py", when=EDITED + 3, lines=6),
        commit("old", "src/a.py", when=EDITED - 1, lines=900),
    )
    assert finding.reasons == {"a file it names changed since": ["src/a.py (abc1234, 11 lines in 2 commits)"]}


# --- through the command, on real git ------------------------------------------------------------


def save(top: Path, message: str, when: int) -> None:
    stamp = f"{1_700_000_000 + when} +0000"
    env = os.environ | {"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
    who = ["-c", "user.name=T", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "-C", str(top), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(top), *who, "commit", "-q", "-m", message], check=True, env=env)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A pushed repo with one plan naming one file, on a machine of its own."""
    for name in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"):
        monkeypatch.setenv(name, os.devnull)
    for name in ("PLANS_HOME", "PLANS_SENSITIVE_HOME", "PLAN_CONVEYOR_SESSION_REPO", "CLAUDE_CODE_SESSION_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    top, remote, config = tmp_path / "projects" / "own" / "app", tmp_path / "remote.git", tmp_path / "config.toml"
    config.write_text(
        f'projects_root = "{(tmp_path / "projects").as_posix()}"\nstore = "{(tmp_path / "store").as_posix()}"\n'
        'onboarded = "2026-01-01"\n[roots]\nown = "repo"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("PLAN_CONVEYOR_CONFIG", str(config))
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(top)], check=True)
    (top / "plans").mkdir()
    (top / "src").mkdir()
    (top / "src" / "a.py").write_text("one\n", encoding="utf-8")
    (top / "plans" / NAME).write_text("---\nstatus: in-progress\n---\n\nsrc/a.py\n", encoding="utf-8")
    save(top, "first", 1_000)
    subprocess.run(["git", "-C", str(top), "remote", "add", "origin", str(remote)], check=True)
    subprocess.run(["git", "-C", str(top), "push", "-q", "-u", "origin", "main"], check=True)
    return top


def check(top: Path, capsys, *args: str):
    assert plans.main(["check", "--json", "--path", str(top), *args]) == 0
    return json.loads(capsys.readouterr().out)


def test_a_changed_file_is_a_number_and_a_removed_one_lists_the_plan(repo, capsys):
    (repo / "src" / "a.py").write_text("two\n", encoding="utf-8")
    save(repo, "a changes", 2_000)
    changed = check(repo, capsys)
    assert changed["findings"] == []
    assert changed["only_a_file_changed"] == [NAME]
    assert "2 lines" in check(repo, capsys, "--all")["findings"][0]["passing"], "one line deleted, one added"
    assert plans.main(["check", "--path", str(repo)]) == 0
    assert "1 more name a file that changed" in capsys.readouterr().out

    (repo / "src" / "a.py").unlink()
    save(repo, "a goes", 3_000)
    [finding] = check(repo, capsys)["findings"]
    assert finding["plan"] == NAME
    assert list(finding["reasons"]) == ["a file it names was removed since"]
    assert check(repo, capsys, "--since", "HEAD")["findings"] == []

    (repo / "plans" / NAME).write_text("---\nstatus: in-progress\n---\n\nsrc/a.py is gone\n", encoding="utf-8")
    assert check(repo, capsys)["findings"] == [], "it is being corrected"
    save(repo, "the plan says so", 4_000)
    assert check(repo, capsys)["findings"] == []


def test_a_closed_plan_is_ready_to_retire_once_its_closing_is_pushed(repo, capsys):
    (repo / "plans" / NAME).write_text("---\nstatus: landed\n---\n\nsrc/a.py\n", encoding="utf-8")
    save(repo, "the plan landed", 2_000)
    assert check(repo, capsys)["ready_to_retire"] == []
    subprocess.run(["git", "-C", str(repo), "push", "-q"], check=True)
    assert check(repo, capsys)["ready_to_retire"] == [NAME]


def test_an_unknown_commit_is_an_error_and_not_an_empty_list(repo, capsys):
    assert plans.main(["check", "--path", str(repo), "--since", "nosuchcommit"]) == 1
    assert "could not read the history" in capsys.readouterr().err
