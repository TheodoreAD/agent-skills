"""Tests for `skills/session-harvest/scripts/leftovers.py`, on real git repositories in a temporary
folder. Who runs on the machine is made up here, so no test sees the user's own sessions."""

# The module under test is a standalone CLI script, loaded by path because `skills/` holds no
# importable package, so every symbol it exposes is Any by construction.
# pyright: reportAny=false

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

SKILLS = Path(__file__).resolve().parents[2] / "skills"
WINDOWS = os.name == "nt"
DAY = 24 * 3600
IGNORED = ".venv/\n.claude/\nscratch/\nbuild/\n"


def _load(name: str, skill: str):
    spec = importlib.util.spec_from_file_location(name, SKILLS / skill / "scripts" / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_load("harvest", "session-harvest")  # `leftovers.py` imports it by its bare name
leftovers = _load("leftovers", "session-harvest")
_load("jobs", "parallel-agents-taudelta")  # `sessions.py` imports it by its bare name
sessions = _load("sessions", "parallel-agents-taudelta")


def git(folder: Path, *args: str) -> str:
    clean = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    settings = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.longpaths=true")
    ran = subprocess.run(
        ["git", "-C", str(folder), *settings, *args], capture_output=True, text=True, env=clean, check=False
    )
    assert ran.returncode == 0, ran.stderr
    return ran.stdout.strip()


def write(path: Path, text: str = "text\n") -> Path:
    path = leftovers.long(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def link_folder(link: Path, target: Path) -> None:
    """What a tool makes to point at a folder: a junction on Windows, a symlink elsewhere."""
    link.parent.mkdir(parents=True, exist_ok=True)
    if WINDOWS:
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)


@dataclass
class Place:
    """A repository with a remote, one agent's worktree in it, and a machine on which nobody works."""

    main: Path
    tree: Path
    outside: Path
    world: Any  # pyrefly: ignore[explicit-any]  # a class of the script

    def judge(self, folder: Path | None = None):
        found, _ = leftovers.judge(leftovers.open_repo(self.main), self.world)
        return next(f for f in found if Path(f.path) == (folder or self.tree))

    def change(self, **facts: object) -> None:
        self.world = replace(self.world, **facts)

    def commit(self, name: str = "work.txt", text: str = "work\n") -> None:
        write(self.tree / name, text)
        git(self.tree, "add", "-f", name)
        git(self.tree, "commit", "-qm", "work")

    def merge(self) -> None:
        git(self.main, "merge", "-q", "--no-ff", "-m", "merge", "worktree-agent-a1")

    def agent(self, finished: bool = True, session: str = "s1", log: str = "{}\n") -> Path:
        path = write(self.outside / "logs" / "agent-a1.jsonl", log)
        os.utime(path, (time.time(), time.time()))
        row = leftovers.Agent(session, "agent-a1", finished, path)
        self.change(sessions={"s1": ("driver", "/elsewhere")}, agents={leftovers.fold(self.tree): [row]})
        return path

    def forgotten(self, name: str = "agent-gone") -> Path:
        """A folder that git once knew: a worktree's files without its registration."""
        folder = self.main / ".claude" / "worktrees" / name
        shutil.copytree(self.tree, folder)
        (folder / ".git").unlink()
        return folder


@pytest.fixture(scope="module")
def template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("template")
    git(base, "init", "-q", "--bare", "-b", "main", "origin.git")
    git(base, "clone", "-q", "origin.git", "main")
    write(base / "main" / ".gitignore", IGNORED)
    write(base / "main" / "code.py", "print(1)\nprint(2)\n")
    git(base / "main", "switch", "-qc", "main")
    git(base / "main", "add", ".")
    git(base / "main", "commit", "-qm", "first")
    git(base / "main", "push", "-q", "origin", "main")
    git(base / "main", "remote", "set-head", "origin", "main")
    return base


@pytest.fixture
def place(template: Path, tmp_path: Path) -> Place:
    main = tmp_path / "repo"
    shutil.copytree(template / "main", main)
    shutil.copytree(template / "origin.git", tmp_path / "origin.git")  # its own, since some tests push
    git(main, "remote", "set-url", "origin", str(tmp_path / "origin.git"))
    tree = main / ".claude" / "worktrees" / "agent-a1"
    git(main, "worktree", "add", "-q", "-b", "worktree-agent-a1", str(tree))
    write(tree / ".venv" / "lib" / "module.py")
    outside = tmp_path / "outside"
    write(outside / "precious.txt")
    # Two days on, so that everything made here is old enough.
    world = leftovers.World(time.time() + 2 * DAY, {}, (), {}, tmp_path / "projects")
    return Place(main, tree, outside, world)


def test_a_merged_clean_worktree_that_nobody_uses_is_useless(place: Place):
    place.commit()
    place.merge()
    found = place.judge()
    assert (found.verdict, found.why) == ("useless", [])
    assert found.branch == "worktree-agent-a1"
    assert found.head == git(place.tree, "rev-parse", "HEAD")
    assert found.size > 0


def test_a_merge_that_only_the_remote_has_counts(place: Place):
    place.commit()
    git(place.main, "update-ref", "refs/remotes/origin/main", git(place.tree, "rev-parse", "HEAD"))
    assert place.judge().verdict == "useless"


# --- one test for each reason to keep a worktree ---------------------------------------------------


def _edited(place: Place) -> None:
    write(place.tree / "code.py", "print(3)\n")


def _edited_unseen(place: Place) -> None:
    git(place.tree, "update-index", "--assume-unchanged", "code.py")
    _edited(place)


def _skipped_unseen(place: Place) -> None:
    git(place.tree, "update-index", "--skip-worktree", "code.py")
    _edited(place)


def _environment_git_does_not_ignore(place: Place) -> None:
    write(place.tree / "node_modules" / "mine.js")


def _named_as_rebuildable_only_here(place: Place) -> None:
    write(place.tree / "scratch" / "notes.md")
    write(place.main / ".worktree-rebuildable", "scratch\n")


def _linked(place: Place) -> None:
    link_folder(place.tree / "scratch" / "elsewhere", place.outside)


def _with_another_inside(place: Place) -> None:
    """Even where the repo says that `.claude` can be made again."""
    write(place.main / ".worktree-rebuildable", ".claude\n")
    git(place.main, "add", ".")
    git(place.main, "commit", "-qm", "name it")
    git(place.main, "push", "-q", "origin", "main")
    git(place.tree, "worktree", "add", "-q", "--detach", ".claude/worktrees/inner")


def _broken(place: Place) -> None:
    (place.tree / ".git").unlink()  # hidden on Windows, where a hidden file cannot be written over
    write(place.tree / ".git", "gitdir: nowhere\n")


def _half_deleted(place: Place) -> None:
    (place.tree / ".git").unlink()


def _without_a_default_branch(place: Place) -> None:
    git(place.main, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    git(place.main, "update-ref", "-d", "refs/remotes/origin/main")
    git(place.main, "branch", "-m", "main", "trunk")


def _agent_without_a_transcript(place: Place) -> None:
    place.agent().unlink()


@pytest.mark.parametrize(
    ("spoil", "why"),
    [
        (Place.commit, "not merged into origin/main"),
        (_edited, "changed or new: code.py"),
        (lambda p: write(p.tree / "new.py"), "changed or new: new.py"),
        (_edited_unseen, "git was told not to report changes in: code.py"),
        (_skipped_unseen, "git was told not to report changes in: code.py"),
        (lambda p: git(p.tree, "bisect", "start"), "in the middle of something: BISECT_LOG"),
        (lambda p: git(p.main, "worktree", "lock", "--reason", "mine", str(p.tree)), "locked: mine"),
        (
            lambda p: write(p.tree / "scratch" / "notes.md"),
            "ignored files that git has no copy of, 5 B: scratch/notes.md",
        ),
        (lambda p: write(p.tree / "build" / "x.bin"), "ignored files that git has no copy of, 5 B: build/x.bin"),
        (_named_as_rebuildable_only_here, "ignored files that git has no copy of"),
        (_environment_git_does_not_ignore, "changed or new: node_modules/mine.js"),
        (_linked, "links lead out of it: scratch/elsewhere"),
        (_with_another_inside, "other worktrees lie in it: inner"),
        (lambda p: p.change(kept={leftovers.fold(p.tree): "docs"}), "the session docs may be opened again in it"),
        (_broken, "could not be checked"),
        (_half_deleted, "its .git file is gone"),
        (_without_a_default_branch, "no default branch is known"),
        (lambda p: p.change(sessions=None), "the running sessions could not be listed"),
        (lambda p: p.change(processes=None), "the running processes could not be listed"),
        (_agent_without_a_transcript, "has no transcript to look at"),
    ],
)
def test_what_speaks_against_removing_it_names_it(place: Place, spoil: Callable[[Place], object], why: str):
    spoil(place)
    found = place.judge()
    assert found.verdict == "named"
    assert any(row.text.startswith(why) or why in row.text for row in found.why), found.why


def test_a_new_file_is_said_once(place: Place):
    write(place.tree / "new.py")
    assert [row.text for row in place.judge().why] == ["changed or new: new.py"]


def _process(cwd: str = "", command: str = "") -> Callable[[Place], None]:
    def spoil(place: Place) -> None:
        names = {"tree": str(place.tree)}
        folder = leftovers.fold(cwd.format(**names)) if cwd else ""
        place.change(processes=(leftovers.Process(7, folder, leftovers.as_written(command.format(**names))),))

    return spoil


STARTED = '{"toolUseResult": {"backgroundTaskId": "b1"}}\n'


@pytest.mark.parametrize(
    ("spoil", "why"),
    [
        (lambda p: p.change(sessions={"s": ("fixer", leftovers.fold(p.tree / "src"))}), "the session fixer runs in it"),
        (lambda p: p.agent(finished=False), "agent-a1 of the session driver has not finished"),
        (lambda p: p.agent(log=STARTED), "agent-a1 of the session driver waits for its own background command"),
        (_process(cwd="{tree}/src"), "process 7 uses it"),
        (_process(command="python {tree}/serve.py"), "process 7 uses it"),
        (_process(command="python .claude/worktrees/agent-a1/serve.py"), "process 7 uses it"),
        (lambda p: p.change(now=time.time() + 60), "0 hours ago"),
    ],
)
def test_a_worktree_in_use_or_not_a_day_old_waits(place: Place, spoil: Callable[[Place], object], why: str):
    spoil(place)
    found = place.judge()
    assert found.verdict == "waits"
    assert why in found.why[0].text


def test_the_day_runs_from_the_last_of_writing_talking_and_merging(place: Place):
    now = time.time()
    place.commit()
    place.merge()
    old = now - 5 * DAY
    for path in [place.tree, *place.tree.rglob("*")]:
        os.utime(path, (old, old))
    place.change(now=now + 60)
    assert place.judge().why[0].text == "merged 0 hours ago"

    place.change(now=now + 2 * DAY)
    assert place.judge().verdict == "useless"
    log = place.agent()
    os.utime(log, (now + 1.9 * DAY, now + 1.9 * DAY))
    assert "an agent's last message 2 hours ago" in place.judge().why[0].text

    os.utime(log, (old, old))
    assert place.judge().verdict == "useless"
    written = place.tree / ".venv" / "lib" / "module.py"
    os.utime(written, (now + 1.9 * DAY, now + 1.9 * DAY))
    assert "written 2 hours ago" in place.judge().why[0].text


# --- and what is no reason -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "harmless",
    [
        lambda p: p.agent(log=STARTED + '{"content": "<task-notification><task-id>b1</task-id>"}\n'),
        lambda p: p.agent(finished=False, session="ended"),
        _process(command="python {tree}2/serve.py"),
        lambda p: link_folder(p.tree / ".venv" / "elsewhere", p.outside),
    ],
    ids=["a finished agent", "an ended session's agent", "the neighbour's process", "a link in the environment"],
)
def test_no_reason_to_keep_it(place: Place, harmless: Callable[[Place], object]):
    harmless(place)
    found = place.judge()
    assert (found.verdict, found.why) == ("useless", [])


def test_an_ignored_file_that_the_main_checkout_has_too_is_a_copy(place: Place):
    for top in (place.main, place.tree, gone := place.forgotten()):
        write(top / "scratch" / "settings.json", "the same\n")
    assert [place.judge(folder).verdict for folder in (place.tree, gone)] == ["useless", "useless"]

    for top in (place.tree, gone):
        write(top / "scratch" / "settings.json", "the sane\n")  # as long, and changed there
    assert [place.judge(folder).verdict for folder in (place.tree, gone)] == ["named", "named"]


def test_a_repo_adds_what_it_can_make_again_on_its_default_branch(place: Place):
    write(place.tree / "build" / "catalog" / "x.bin")
    write(place.tree / "build" / "goldens" / "y.png")
    write(place.main / ".worktree-rebuildable", "# made by the build\n/build/catalog/\n*\n")
    git(place.main, "add", ".")
    git(place.main, "commit", "-qm", "name it")
    git(place.main, "push", "-q", "origin", "main")
    (why,) = place.judge().why
    assert "build/goldens/" in why.text
    assert "catalog" not in why.text


def test_other_worktrees_are_counted_and_left_alone(place: Place):
    git(place.main, "worktree", "add", "-q", "--detach", str(place.outside / "mine"))
    found, others = leftovers.judge(leftovers.open_repo(place.main), place.world)
    assert ([Path(f.path) for f in found], others) == ([place.tree], 1)


def test_from_inside_a_worktree_it_finds_the_same(place: Place):
    assert leftovers.open_repo(place.tree) == leftovers.open_repo(place.main)


# --- folders git does not know ---------------------------------------------------------------------


def test_a_forgotten_folder_whose_content_git_holds_is_useless(place: Place):
    folder = place.forgotten()
    (folder / "code.py").write_bytes(b"print(1)\r\nprint(2)\r\n")
    write(folder / "empty.txt", "")
    found = place.judge(folder)
    assert (found.kind, found.verdict, found.why) == ("folder", "useless", [])


def _only_copy(place: Place, folder: Path) -> None:
    del place
    write(folder / "scratch" / "picture.png", "only here")


def _loose_object(place: Place, folder: Path) -> None:
    write(folder / "note.md", "only here")
    git(place.main, "hash-object", "-w", str(folder / "note.md"))


def _own_repository(place: Place, folder: Path) -> None:
    del place
    git(folder, "init", "-q")


def _other_repository(place: Place, folder: Path) -> None:
    write(folder / ".git", f"gitdir: {(place.outside / '.git' / 'worktrees' / 'x').as_posix()}\n")


def _moved_worktree(place: Place, folder: Path) -> None:
    write(folder / ".git", (place.tree / ".git").read_text(encoding="utf-8"))


def _not_ignored(place: Place, folder: Path) -> None:
    del place
    write(folder / "node_modules" / "mine.js")


@pytest.mark.parametrize(
    ("spoil", "why"),
    [
        (_only_copy, "1 files that exist nowhere else, 9 B: scratch/picture.png"),
        (_loose_object, "1 files that exist nowhere else"),
        (_own_repository, "it is a repository of its own"),
        (_other_repository, "it belongs to another repository"),
        (_moved_worktree, "git knows it under another path"),
        (_not_ignored, "not ignored here, so it may be work: node_modules"),
        (lambda p, f: link_folder(f / "to", p.outside), "links lead out of it: to"),
        (lambda p, _: p.change(sessions=None), "the running sessions could not be listed"),
    ],
)
def test_what_speaks_against_a_forgotten_folder_names_it(
    place: Place, spoil: Callable[[Place, Path], object], why: str
):
    folder = place.forgotten()
    spoil(place, folder)
    found = place.judge(folder)
    assert found.verdict == "named"
    assert any(why in row.text for row in found.why), found.why


def test_a_forgotten_folder_waits_a_day_and_for_whoever_is_in_it(place: Place):
    folder = place.forgotten()
    later = place.world
    place.change(now=time.time() + 60)
    assert "hours ago" in place.judge(folder).why[0].text
    place.world = later
    place.change(sessions={"s": ("fixer", leftovers.fold(folder))})
    assert place.judge(folder).why[0].text == "the session fixer runs in it"


def test_a_link_among_the_worktrees_is_named_and_not_entered(place: Place):
    link = place.main / ".claude" / "worktrees" / "linked"
    link_folder(link, place.outside)
    found = place.judge(link)
    assert (found.verdict, found.why[0].text, found.size) == ("named", "it is a link", 0)


def test_what_stands_for_something_unknown_counts_as_leading_out(place: Place, monkeypatch: pytest.MonkeyPatch):
    """Windows has entries that are neither a file nor a link it can read, such as a link made in WSL (met
    in a scratch folder, 2026-12-25)."""

    def unreadable(_: Path) -> Path:
        raise ValueError("not a symbolic link")

    _linked(place)
    monkeypatch.setattr(Path, "readlink", unreadable)
    assert "links lead out of it: scratch/elsewhere" in [why.text for why in place.judge().why]


def test_the_folder_on_the_way_to_a_worktree_is_no_leftover(place: Place):
    git(place.main, "worktree", "add", "-q", "--detach", str(place.main / ".claude/worktrees/group/one"))
    found, _ = leftovers.judge(leftovers.open_repo(place.main), place.world)
    assert sorted(Path(f.path).name for f in found) == ["agent-a1", "one"]


def test_paths_beyond_what_windows_takes_are_read(place: Place):
    deep = "/".join(["a-folder-with-quite-a-long-name"] * 9)
    assert len(str(place.tree / deep)) > 260
    write(place.tree / ".venv" / deep / "module.py")
    assert place.judge().verdict == "useless"
    folder = place.forgotten("agent-deep") if not WINDOWS else place.main / ".claude" / "worktrees" / "agent-deep"
    write(folder / deep / "note.md", "only here")
    found = place.judge(folder)
    assert found.verdict == "named"
    assert "1 files that exist nowhere else, 9 B" in found.why[0].text


# --- removing --------------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """For every test, asked for or not: one that removes more than it should must not write to the real log."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return tmp_path / "state" / "session-harvest" / "leftovers.jsonl"


def apply(place: Place) -> int:
    return leftovers.main(["--repo", str(place.main), "--apply"], place.world)


def branches(place: Place) -> list[str]:
    return git(place.main, "branch", "--format=%(refname:short)").split()


def test_a_useless_worktree_goes_with_its_record_and_branch_and_can_be_brought_back(
    place: Place, log: Path, capsys: pytest.CaptureFixture[str]
):
    place.commit()
    place.merge()
    head = git(place.tree, "rev-parse", "HEAD")
    assert apply(place) == 0
    assert "1 removed" in capsys.readouterr().out.splitlines()[-1]
    assert list((place.main / ".claude" / "worktrees").iterdir()) == []
    assert git(place.main, "worktree", "list", "--porcelain").count("worktree ") == 1
    assert branches(place) == ["main"]
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [(row["step"], row["head"], row["branch"]) for row in rows] == [
        ("removing", head, "worktree-agent-a1"),
        ("removed", head, "worktree-agent-a1"),
    ]
    git(place.main, "branch", rows[0]["branch"], rows[0]["head"])


def test_a_forgotten_folder_goes_and_the_worktree_beside_it_stays(place: Place, log: Path):
    folder = place.forgotten()
    place.commit()  # so the worktree is not merged
    assert apply(place) == 0
    assert not folder.exists()
    assert (place.tree / "work.txt").is_file()
    assert "worktree-agent-a1" in branches(place)
    assert log.is_file()


@pytest.mark.parametrize("spoil", [Place.commit, _edited, _linked, lambda p: p.agent(finished=False)])
def test_what_is_named_or_waits_is_not_touched(place: Place, spoil: Callable[[Place], object]):
    spoil(place)
    before = leftovers.contents(place.tree, ())
    assert apply(place) == 0
    after = leftovers.contents(place.tree, ())
    # Windows brings the time that a listing gives for a folder up to date a moment late.
    assert after.newest == pytest.approx(before.newest, abs=1)
    assert replace(after, newest=0) == replace(before, newest=0)
    assert git(place.tree, "rev-parse", "--abbrev-ref", "HEAD") == "worktree-agent-a1"


def _symlink(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except OSError as error:
        pytest.skip(f"this machine may not make symlinks: {error}")


@pytest.mark.parametrize("make", [link_folder, _symlink], ids=["junction", "symlink"])
def test_a_link_goes_and_what_it_leads_to_stays(place: Place, make: Callable[[Path, Path], None]):
    make(place.tree / ".venv" / "elsewhere", place.outside)
    make(place.tree / ".venv" / "lib" / "deeper", place.outside)
    assert apply(place) == 0
    assert not place.tree.exists()
    assert (place.outside / "precious.txt").read_text(encoding="utf-8") == "text\n"


def test_links_to_the_inside_go_with_it_also_when_they_lead_nowhere(place: Place):
    """What `git worktree remove` left standing of a real one: no files, and junctions to a folder that
    was deleted before them (2026-12-25)."""
    folder = place.forgotten()
    skill = folder / ".agents" / "skills" / "one"
    write(skill / "SKILL.md", "print(1)\nprint(2)\n")
    link_folder(folder / ".claude" / "skills" / "one", skill)
    link_folder(folder / ".claude" / "skills" / "gone", folder / ".agents" / "skills" / "gone")
    assert place.judge(folder).verdict == "useless"
    assert apply(place) == 0
    assert list((place.main / ".claude" / "worktrees").iterdir()) == []


def test_a_flow_leaves_the_rest_to_the_next_run(place: Place, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(leftovers, "look", lambda: place.world)
    monkeypatch.setattr(leftovers, "PATIENCE", -1)
    assert leftovers.clean_up(place.main) == "cleaned: nothing; 1 left for the next run"
    assert place.tree.is_dir()


def test_long_paths_and_read_only_files_go_too(place: Place):
    deep = place.tree / ".venv" / "/".join(["a-folder-with-quite-a-long-name"] * 9) / "module.py"
    write(deep).chmod(0o444)
    assert apply(place) == 0
    assert list((place.main / ".claude" / "worktrees").iterdir()) == []


def test_only_a_branch_made_for_an_agent_goes(place: Place, capsys: pytest.CaptureFixture[str]):
    git(place.tree, "switch", "-qc", "feature")
    assert apply(place) == 0
    assert not place.tree.exists()
    assert sorted(branches(place)) == ["feature", "main", "worktree-agent-a1"]
    assert "its branch feature was not made for an agent and stays" in capsys.readouterr().out


def test_it_is_judged_again_right_before(place: Place):
    """Between the listing and the removal another session may have taken the worktree up."""
    repo = leftovers.open_repo(place.main)
    found, _ = leftovers.judge(repo, place.world)
    assert found[0].verdict == "useless"
    _edited(place)
    (after,) = leftovers.clean(repo, found, place.world, lambda: place.world)
    assert after.verdict == "named"
    assert place.tree.is_dir()


def test_a_look_at_what_runs_does_not_stay_good_for_long(place: Place, monkeypatch: pytest.MonkeyPatch):
    repo = leftovers.open_repo(place.main)
    found, _ = leftovers.judge(repo, place.world)
    old = place.world
    place.change(sessions={"s": ("fixer", leftovers.fold(place.tree))})
    monkeypatch.setattr(leftovers, "FRESH", -1)
    (after,) = leftovers.clean(repo, found, old, lambda: place.world)
    assert after.why[0].text == "the session fixer runs in it"
    assert place.tree.is_dir()


def test_what_was_written_to_while_it_was_moved_comes_back(place: Place, monkeypatch: pytest.MonkeyPatch):
    repo = leftovers.open_repo(place.main)
    found = place.judge()
    rename = Path.rename

    def written_to(self: Path, target: Path) -> Path:
        if self == place.tree:
            write(self / "late.txt")
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", written_to)
    after = leftovers.remove(repo, found)
    assert (after.verdict, after.why[0].text) == ("waits", "it was written to this moment")
    assert (place.tree / "late.txt").is_file()
    assert git(place.tree, "status", "--porcelain") == "?? late.txt"


@pytest.mark.skipif(not WINDOWS, reason="elsewhere an open file does not hold its folder")
def test_a_folder_that_windows_holds_stays_whole(place: Place):
    with (place.tree / "code.py").open(encoding="utf-8"):
        after = leftovers.remove(leftovers.open_repo(place.main), place.judge())
    assert after.verdict == "waits"
    assert "something uses it" in after.why[0].text
    assert (place.tree / ".venv" / "lib" / "module.py").is_file()


def test_a_removal_that_was_cut_short_is_finished_by_the_next(place: Place, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(leftovers, "delete", lambda _: ["code.py: busy"])
    after = leftovers.remove(leftovers.open_repo(place.main), place.judge())
    assert after.verdict == "named"
    assert "1 files could not be deleted" in after.why[0].text
    (left,) = (place.main / ".claude" / "worktrees").iterdir()
    assert left.name.startswith(".going-agent-a1-")
    monkeypatch.undo()
    monkeypatch.setenv("XDG_STATE_HOME", str(place.outside))
    assert apply(place) == 0
    assert not left.exists()


def test_a_line_that_is_only_tried_removes_nothing(place: Place):
    with pytest.raises(SystemExit):
        leftovers.main(["--repo", str(place.main), "--apply", "--rebuildable", "scratch"], place.world)
    assert place.tree.is_dir()


def test_another_program_gets_one_line(
    place: Place, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setattr(leftovers, "look", lambda: place.world)
    assert leftovers.main(["--repo", str(place.main), "--clean-up"]) == 0
    (line,) = capsys.readouterr().out.splitlines()
    assert line.startswith("cleaned: 1 worktree, ")
    assert not place.tree.exists()


def test_the_flows_get_one_line(place: Place, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(leftovers, "look", lambda: place.world)
    _only_copy(place, place.forgotten())
    said = leftovers.clean_up(place.main)
    assert said.startswith("cleaned: 1 worktree, ")
    assert said.endswith("; 1 named (leftovers.py says why)")
    shutil.rmtree(place.main / ".claude" / "worktrees")
    assert leftovers.clean_up(place.main) == ""
    assert leftovers.clean_up(place.outside).startswith("cleaned: nothing, git worktree")


@pytest.mark.parametrize(
    "spoil",
    [
        lambda p: write(p.tree / "scratch" / "a" / "notes.md"),
        lambda p: [write(top / "scratch" / "a" / "notes.md") for top in (p.tree, p.main)],
        lambda p: None,
    ],
)
def test_the_short_judgement_says_the_same_as_the_long_one(place: Place, spoil: Callable[[Place], object]):
    spoil(place)
    _only_copy(place, place.forgotten())
    repo = leftovers.open_repo(place.main)
    long, short = (leftovers.judge(repo, place.world, brief)[0] for brief in (False, True))
    assert [f.verdict for f in long] == [f.verdict for f in short]


@pytest.mark.skipif(not WINDOWS, reason="only Windows has the limit")
def test_paths_are_spelled_so_that_windows_takes_any_length(tmp_path: Path):
    """Asserted as text: a machine whose registry lifts the limit takes the plain spelling too."""
    assert str(leftovers.long(tmp_path)) == f"\\\\?\\{tmp_path}"
    assert leftovers.long(leftovers.long(tmp_path)) == leftovers.long(tmp_path)
    assert str(leftovers.long(Path("//server/share/x"))) == "\\\\?\\UNC\\server\\share\\x"


# --- asking the machine ----------------------------------------------------------------------------


def test_a_real_process_is_seen_in_its_folder(tmp_path: Path):
    waiting = [sys.executable, "-c", "import sys; print('up', flush=True); sys.stdin.read()"]
    with subprocess.Popen(waiting, cwd=tmp_path, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        assert process.stdout is not None
        process.stdout.readline()
        rows = leftovers.running_processes()
        process.communicate()
    # Not by its pid: on Windows a virtual environment's python only starts the real one.
    assert any(row.cwd == leftovers.fold(tmp_path) and "python" in row.command.lower() for row in rows)


def _left(**facts: object):
    row = {"pid": 7, "cwd": "", "command": "", "parent": 3, "started": 1_700_000_000.0, "session": "s-ended"}
    return leftovers.Process(**(row | {"args": '"C:\\\\py\\\\python.exe" -m http.server'} | facts))


def _machine(*processes: object, sessions: dict[str, tuple[str, str]] | None = None):
    return leftovers.World(1_700_009_000.0, sessions, processes, {}, Path())


def test_what_a_session_left_running_is_named_with_what_it_takes_to_decide(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(leftovers, "listening", lambda: {7: ["127.0.0.1:8000"]})
    (found,), others = leftovers.orphans(_machine(_left(), sessions={}))
    assert (found.kind, found.verdict, others) == ("process", "named", 0)
    assert "http.server" in found.path
    ((text, settle),) = found.why
    assert "process 7, started 2023-11-1" in text
    assert "listens on 127.0.0.1:8000" in text
    assert "session s-ended has ended" in text
    assert settle.endswith("7, if nobody uses it")


PARENT = {"pid": 3, "parent": 1, "session": "", "args": "/bin/zsh"}


@pytest.mark.parametrize(
    ("processes", "named", "others"),
    [
        ([_left(session="s-runs")], 0, 0),
        ([_left(session="")], 0, 1),
        ([_left(args="/usr/bin/gimp")], 0, 0),
        ([_left(args="/opt/chrome --profile x")], 0, 0),
        ([_left(args="/opt/chrome --headless=new")], 1, 0),
        ([_left(), _left(**PARENT)], 0, 0),
        ([_left(), _left(**PARENT, started=1_700_000_500.0)], 1, 0),
        ([_left(), _left(**(PARENT | {"args": "/usr/lib/systemd/systemd --user"}))], 1, 0),
    ],
    ids=[
        "of a running session",
        "of nobody known",
        "the user's program",
        "the user's browser",
        "a headless browser",
        "with a parent",
        "whose parent's number went to another",
        "taken over by systemd",
    ],
)
def test_only_a_known_kind_without_its_parent_and_session_is_named(
    monkeypatch: pytest.MonkeyPatch, processes: list[object], named: int, others: int
):
    monkeypatch.setattr(leftovers, "listening", dict)
    found, strangers = leftovers.orphans(_machine(*processes, sessions={"s-runs": ("driver", "/x")}))
    assert (len(found), strangers) == (named, others)


def test_a_real_process_tells_its_session(tmp_path: Path):
    waiting = [sys.executable, "-c", "import sys; print('up', flush=True); sys.stdin.read()"]
    env = os.environ | {"CLAUDE_CODE_SESSION_ID": "s-of-this-test"}
    with subprocess.Popen(waiting, cwd=tmp_path, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        assert process.stdout is not None
        process.stdout.readline()
        assert leftovers.facts_of(process.pid)[1] == "s-of-this-test"
        process.communicate()


def test_agents_are_read_from_claude_codes_own_records(tmp_path: Path):
    records = tmp_path / "project" / "session-1" / "subagents"
    write(records / "agent-a1.meta.json", json.dumps({"worktreePath": str(tmp_path / "x"), "finished": True}))
    write(records / "agent-a2.meta.json", json.dumps({"inheritedWorktreePath": str(tmp_path / "x")}))
    write(records / "agent-a3.meta.json", "{broken")
    write(records / "agent-a4.meta.json", json.dumps({"finished": True}))
    found = leftovers.agents_with_a_worktree(tmp_path)
    assert list(found) == [leftovers.fold(tmp_path / "x")]
    rows = sorted((a.session, a.name, a.finished) for a in found[leftovers.fold(tmp_path / "x")])
    assert rows == [("session-1", "agent-a1", True), ("session-1", "agent-a2", False)]


def test_only_a_session_that_is_not_closed_keeps_its_worktree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    records = tmp_path / "parallel-agents-taudelta" / "sessions"
    for name, state in (("docs", "open"), ("old", "closed")):
        said = {"name": name, "state": state, "driver": None, "worktree": str(tmp_path / name)}
        write(records / f"{name}.json", json.dumps(said))
    write(records / "none.json", json.dumps({"name": "none", "state": "open", "worktree": None}))
    assert leftovers.kept_for_a_session() == {leftovers.fold(tmp_path / "docs"): "docs"}


def test_a_missing_claude_is_no_empty_list_of_sessions(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert leftovers.running_sessions() is None


def test_both_skills_agree_on_what_a_setup_makes_again():
    assert leftovers.BUILT_IN == sessions.REGENERATED
    assert leftovers.REBUILDABLE_FILE == sessions.REBUILDABLE_FILE


def test_both_skills_agree_on_what_a_repo_makes_again(place: Place):
    write(place.main / ".worktree-rebuildable", "# built\n/site/\n.cache # by the docs\nbuild/*/out\n*\n**/\n")
    git(place.main, "add", ".")
    git(place.main, "commit", "-qm", "name it")
    git(place.main, "push", "-q", "origin", "main")

    patterns = leftovers.rebuildable(place.main, leftovers.default_refs(place.main))

    assert sessions.rebuildable(sessions.run, str(place.main)) == patterns
    paths = (
        "site",
        "a/site",
        ".cache",
        "a/.cache",
        "build",
        "build/x/out",
        "build/out",
        "a/build/x/out",
        "notes",
        ".venv",
    )
    answers = [leftovers.can_be_made_again(path, patterns) for path in paths]
    assert answers == [sessions.can_be_made_again(path, patterns) for path in paths]
    assert answers == [True, True, True, True, False, True, False, False, False, True]


# --- the command -----------------------------------------------------------------------------------


def test_the_report_has_a_line_for_each_and_removes_nothing(place: Place, capsys: pytest.CaptureFixture[str]):
    _only_copy(place, folder := place.forgotten())
    assert leftovers.main(["--repo", str(place.main)], place.world) == 0
    said = capsys.readouterr().out
    assert f"would remove: worktree {place.tree}" in said
    assert f"named: folder {folder}" in said
    assert "1 to remove" in said.splitlines()[-1]
    assert place.tree.is_dir()
    assert folder.is_dir()


def test_all_leaves_out_what_lies_under_a_clients_root(
    place: Place, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    root = tmp_path / "projects"
    for name in ("mine/app", "acme/app"):
        git(tmp_path, "init", "-q", str(root / name))
    config = write(tmp_path / "config.toml", f'projects_root = "{root.as_posix()}"\n[activity]\nacme = "contractor"\n')
    monkeypatch.setenv("PLAN_CONVEYOR_CONFIG", str(config))
    assert leftovers.main(["--all", "--json"], place.world) == 0
    assert json.loads(capsys.readouterr().out)["repos_skipped"] == 1


def test_who_uses_a_folder_names_the_shell_that_stands_in_it_and_not_the_command_that_asks(
    place: Place, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setenv(leftovers.SESSION, "s-mine")
    here = leftovers.fold(place.tree)
    asks = leftovers.as_written(f"python leftovers.py --who {place.tree}")
    rows = [
        _left(pid=leftovers.os.getpid(), parent=20, command="", cwd=here),
        _left(pid=20, parent=21, command=asks),
        _left(pid=21, parent=1, cwd=here, session="s-mine", args="pwsh.exe -NoProfile"),
        _left(pid=30, parent=1, cwd="/elsewhere"),
    ]

    assert leftovers.main(["--who", str(place.tree)], _machine(*rows)) == 0

    [line] = capsys.readouterr().out.splitlines()
    assert line.startswith("process 21 (pwsh.exe), started ")
    assert line.endswith(", of this very session")


def test_a_squash_merge_counts_as_merged_here_as_when_a_session_is_closed(
    place: Place, monkeypatch: pytest.MonkeyPatch
):
    place.commit("code.py", "changed\n")
    head = git(place.tree, "rev-parse", "HEAD").strip()
    refs = leftovers.default_refs(place.main)

    def both() -> tuple[bool, bool]:
        return leftovers.squashed_into(place.main, head, refs) is not None, not sessions.unpushed(
            sessions.run, str(place.tree), "HEAD", ("--remotes",)
        )

    assert both() == (False, False)
    git(place.main, "merge", "-q", "--squash", "worktree-agent-a1")
    git(place.main, "commit", "-qm", "work (#1)")
    git(place.main, "push", "-q", "origin", "HEAD")
    assert both() == (True, True)

    write(place.main / "code.py", "changed again\n")  # now merging it would conflict, and only the host knows
    git(place.main, "commit", "-qam", "more")
    git(place.main, "push", "-q", "origin", "HEAD")
    assert both() == (False, False)
    for script in (leftovers, sessions):
        monkeypatch.setattr(script, "merged_on_host", lambda *_: True)
    assert both() == (True, True)
