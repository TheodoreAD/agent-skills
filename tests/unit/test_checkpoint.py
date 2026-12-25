"""Tests for `skills/session-harvest/scripts/checkpoint.py`: which plans the work since their last
edit made untrue. The rules run on plans and commits built here; one test drives real git."""

# The module under test is a standalone CLI script, loaded by path because `skills/` holds no
# importable package — so every symbol it exposes is Any by construction.
# pyright: reportAny=false

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "session-harvest" / "scripts"
EDITED = 1_000
MERGE = "Merge branch 'worktree-agent-a80b9651'"


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / file)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


for sibling in ("harvest", "leftovers"):  # imported by their bare names
    _load(sibling, f"{sibling}.py")
checkpoint = _load("checkpoint_script", "checkpoint.py")


@pytest.fixture(autouse=True)
def cleaned(monkeypatch):
    """The repos asked to be cleaned up. Nothing is, and nothing asks who runs on this machine."""
    asked: list[Path] = []
    monkeypatch.setattr(checkpoint.leftovers, "clean_up", lambda repo: asked.append(repo) or "cleaned: 2 worktrees")
    return asked


def plan(text: str = "", status: str = "in-progress", edited: int | None = EDITED):
    path = Path("plans/2026-12-01-a-design.md")
    return checkpoint.Plan(path, f"---\nstatus: {status}\n---\n\n# A design\n\n{text}\n", edited)


def commit(message: str = "work", *files: str, when: int = EDITED + 1, letter: str = "M", lines: int = 40):
    rows = tuple((letter, path) for path in files)
    return checkpoint.Commit("abc1234", when, message, rows, dict.fromkeys(files, lines))


def reasons(a_plan, *commits) -> list[str]:
    return [why for finding in checkpoint.find([a_plan], commits) for why in finding.reasons]


@pytest.mark.parametrize(
    ("status", "listed"),
    [
        ("idea", False),
        ("in-progress", False),
        ("blocked on an answer", False),
        ("superseded by 2026-12-02-another.md", False),
        ('"blocked on the user: an answer"', False),
        ("active", True),
        ("blocked", True),
        ("done", True),
        ("", True),
    ],
)
def test_a_status_outside_the_conventions_words_is_listed(status, listed):
    assert bool(reasons(plan(status=status))) is listed


@pytest.mark.parametrize(
    ("text", "later", "why"),
    [
        ("built in `src/app/view.py`", commit("x", "src/app/view.py"), "a file it names changed since"),
        ("see src/app/view.py.", commit("x", "src/app/view.py", letter="D"), "a file it names was removed since"),
        ("", commit("finish it (plans/2026-12-01-a-design.md)"), "a commit named it and left it alone"),
        ("on worktree-agent-a80b9651", commit(MERGE), "a branch it names was merged since"),
        ("waits for agent-a80b9651", commit(MERGE), "a branch it names was merged since"),
    ],
)
def test_what_happened_after_the_plans_last_edit_lists_it_and_an_edit_silences_it(text, later, why):
    """The half that matters is the second: a check that still fires on a corrected plan is learned
    to be ignored. On the text alone, three of these fired on 26 to 63 corrected plans of 193."""
    assert reasons(plan(text), later) == [why]
    assert reasons(plan(text, edited=later.when), later) == [], "the same commit may hold both"


@pytest.mark.parametrize(
    ("a_plan", "later"),
    [
        (plan("src/app/view.py", status="landed"), commit("x", "src/app/view.py")),
        (plan("src/app/view.py", edited=None), commit("x", "src/app/view.py")),
        (plan("docs/design/view.md"), commit("x", "docs/design/view.md")),
        (plan("on main"), commit("Merge branch 'main'")),
        (plan("src/app/view.py"), commit("x", "src/app/viewer.py")),
        (plan(), commit("plans/2026-12-01-a-design.md: next step", "plans/2026-12-01-a-design.md")),
    ],
    ids=["closed", "being edited now", "prose", "a branch everybody names", "another file", "its own edit"],
)
def test_what_is_no_news_about_a_plan_is_not_listed(a_plan, later):
    assert reasons(a_plan, later) == []


def test_a_file_removed_and_written_again_changed_and_was_not_removed():
    newest = commit("back", "src/a.py", when=EDITED + 2, letter="A")
    assert reasons(plan("src/a.py"), commit("gone", "src/a.py", letter="D"), newest) == [
        "a file it names changed since"
    ]


def test_long_rows_are_counted_in_the_report(capsys):
    names = [f"src/m{n}.py" for n in range(7)]
    findings = checkpoint.find([plan(" ".join(names))], [commit("x", *names)])
    checkpoint.report({"plans": 1, "commits": 1}, findings, [])
    assert "+3 more" in capsys.readouterr().out


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A repo with one plan naming one file, pushed. No global git config, and no plans.py answer."""
    for name in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"):
        monkeypatch.setenv(name, os.devnull)
    top, remote = tmp_path / "repo", tmp_path / "remote.git"
    monkeypatch.setattr(checkpoint, "plan_dirs", lambda repo: [repo / "plans"])
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(top)], check=True)
    (top / "plans").mkdir()
    (top / "src").mkdir()
    (top / "src" / "a.py").write_text("one\n", encoding="utf-8")
    (top / "plans" / "2026-12-01-a-design.md").write_text(
        "---\nstatus: in-progress\n---\n\nsrc/a.py\n", encoding="utf-8"
    )
    save(top, "first", 1_000)
    subprocess.run(["git", "-C", str(top), "remote", "add", "origin", str(remote)], check=True)
    subprocess.run(["git", "-C", str(top), "push", "-q", "-u", "origin", "main"], check=True)
    return top


def save(top: Path, message: str, when: int) -> None:
    stamp = f"{1_700_000_000 + when} +0000"
    env = os.environ | {"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
    who = ["-c", "user.name=T", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "-C", str(top), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(top), *who, "commit", "-q", "-m", message], check=True, env=env)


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
def test_a_passing_mention_is_listed_with_its_line_and_never_hidden(text, lines, passing, capsys):
    """Of 22 plans that named one changed file once, 16 needed a correction (2026-12-23), so the
    mention is made cheap to judge and stays on the list."""
    findings = checkpoint.find([plan(text)], [commit("a rename", "src/a.py", "src/b.py", lines=lines)])
    checkpoint.report({"plans": 1, "commits": 1, "since": None}, findings, [])
    everything = capsys.readouterr().out
    assert "2026-12-01-a-design.md" in everything
    assert "a rename" not in everything
    checkpoint.report({"plans": 1, "commits": 1, "since": "abc1234"}, findings, [])
    printed = capsys.readouterr().out
    assert "2026-12-01-a-design.md" in printed
    assert (f"line 7: {text}" in printed) is passing
    assert ("a rename" in printed) is passing


def test_a_change_says_how_much_of_it_there_was_since_the_plans_last_edit():
    """The commit before the plan's edit is no part of the count."""
    commits = [
        commit("new", "src/a.py", when=EDITED + 2, lines=5),
        commit("newer", "src/a.py", when=EDITED + 3, lines=6),
        commit("old", "src/a.py", when=EDITED - 1, lines=900),
    ]
    [found] = checkpoint.find([plan("src/a.py")], commits)
    assert found.reasons == {"a file it names changed since": ["src/a.py (abc1234, 11 lines in 2 commits)"]}


def run_json(top: Path, capsys, *args: str):
    assert checkpoint.main(["--repo", str(top), "--json", *args]) == 0
    return json.loads(capsys.readouterr().out)


def test_from_real_git_a_change_lists_the_plan_and_its_correction_clears_it(repo, capsys):
    assert run_json(repo, capsys)["findings"] == []

    (repo / "src" / "a.py").write_text("two\n", encoding="utf-8")
    save(repo, "a changes", 2_000)
    [found] = run_json(repo, capsys)["findings"]
    assert found["plan"] == "2026-12-01-a-design.md"
    assert list(found["reasons"]) == ["a file it names changed since"]
    assert "2 lines" in found["passing"], "one line deleted, one added"
    assert run_json(repo, capsys, "--since", "HEAD")["findings"] == []

    design = repo / "plans" / "2026-12-01-a-design.md"
    design.write_text("---\nstatus: landed\n---\n\nsrc/a.py\n", encoding="utf-8")
    save(repo, "the plan landed", 3_000)
    after = run_json(repo, capsys)
    assert after["findings"] == []
    assert after["ready_to_retire"] == [], "its closing is not on the remote yet"

    subprocess.run(["git", "-C", str(repo), "push", "-q"], check=True)
    assert run_json(repo, capsys)["ready_to_retire"] == [design.name]


def test_it_cleans_up_after_agents_and_says_so_last(repo, cleaned, capsys):
    assert checkpoint.main(["--repo", str(repo)]) == 0
    assert capsys.readouterr().out.endswith("\ncleaned: 2 worktrees\n")
    assert cleaned == [repo]
    assert run_json(repo, capsys)["cleaned"] == "cleaned: 2 worktrees"


def test_with_keep_it_only_reads(repo, cleaned, capsys):
    assert checkpoint.main(["--repo", str(repo), "--keep"]) == 0
    assert "cleaned" not in capsys.readouterr().out
    assert cleaned == []


def test_outside_a_repository_it_says_so_and_fails(tmp_path, cleaned, capsys):
    assert checkpoint.main(["--repo", str(tmp_path)]) == 1
    assert cleaned == []
    assert "error:" in capsys.readouterr().err
