"""Tests for `skills/session-harvest/scripts/closing.py`, on real folders in a temporary place. Who runs on
the machine is made up here, so no test sees the user's own sessions."""

import contextlib
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "session-harvest" / "scripts"
WINDOWS = os.name == "nt"
OWNER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
LONG_AGO = time.time() - 40 * 24 * 3600


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_load("harvest")  # the other two import it by its bare name
leftovers = _load("leftovers")
closing = _load("closing")


def link_folder(link: Path, target: Path) -> None:
    """What a tool makes to point at a folder: a junction on Windows, a symlink elsewhere."""
    if WINDOWS:
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)


@dataclass
class Machine:
    """Scratch folders, the transcripts of the sessions that had them, and who runs now."""

    root: Path
    projects: Path
    running: dict[str, tuple[str, str]] | None = field(default_factory=dict)
    processes: list[Any] | None = field(default_factory=list)  # pyrefly: ignore[explicit-any]  # a class of the script

    def folder(self, name: str = "s/123456789", when: float = LONG_AGO, file: str = "scratchpad/probe.py") -> Path:
        path = self.root / name / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("text\n", encoding="utf-8", newline="\n")
        for touched in (path, path.parent, self.root / name):
            os.utime(touched, (when, when))
        return self.root / name

    def session(self, session: str = OWNER, told: Path | None = None, *records: object, project: str = "app") -> None:
        """Its transcript: what Claude Code told it about its folder, then the given records."""
        rows = list(records)
        if told:
            words = f"# Environment\n - Scratchpad directory: {told / 'scratchpad'} — always use it"
            rows.insert(0, {"attachment": {"type": "environment"}, "rendered": [{"content": words}]})
        path = self.projects / project / f"{session}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def look(self, folder: Path):
        sessions = closing.sessions_of(self.projects, self.running)
        return closing.survey([folder], sessions, self.processes)[0]


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    (tmp_path / "projects").mkdir()
    return Machine(tmp_path / "claude", tmp_path / "projects")


def call(command: str) -> dict[str, object]:
    block = {"type": "tool_use", "name": "PowerShell", "input": {"command": command}}
    return {"type": "assistant", "message": {"content": [block]}}


def test_a_folder_that_nobody_uses_is_free_and_says_whose_it_was(machine: Machine):
    folder = machine.folder()
    machine.session(OWNER, folder, {"type": "ai-title", "aiTitle": 'Harbour "map"'})
    found = machine.look(folder)
    assert (found.status, found.files, found.size) == ("free", 1, 5)
    assert [(owner.session, owner.title) for owner in found.owners] == [(OWNER, 'Harbour "map"')]


def test_the_scratch_folder_of_a_running_session_is_in_use_whatever_it_is_called(machine: Machine):
    folder = machine.folder()
    machine.session(OWNER, folder)
    machine.running = {OWNER: ("docs", "/elsewhere")}
    found = machine.look(folder)
    assert (found.status, found.why) == ("in use", 'the scratch folder of the running session "docs"')


def test_a_folder_that_a_running_session_was_told_late_is_its_own_too(machine: Machine):
    """One that was opened again is told a new folder, far into its transcript."""
    first, second = machine.folder("s/111111111"), machine.folder("s/222222222")
    machine.session(OWNER, second)
    late = (machine.projects / "app" / f"{OWNER}.jsonl").read_text(encoding="utf-8")
    machine.session(OWNER, first, {"type": "user", "filler": "x" * (closing.HEAD + 1)})
    with (machine.projects / "app" / f"{OWNER}.jsonl").open("a", encoding="utf-8") as log:
        log.write(late)
    machine.running = {OWNER: ("docs", "/elsewhere")}
    assert {machine.look(first).status, machine.look(second).status} == {"in use"}


def test_a_folder_named_after_a_running_session_is_in_use(machine: Machine):
    folder = machine.folder(f"0123456789abcdef/{OWNER}")
    machine.session(OWNER, machine.folder())
    machine.running = {OWNER: ("docs", "/elsewhere")}
    assert machine.look(folder).status == "in use"


def test_an_ended_session_does_not_free_the_folder_that_a_running_one_took_over(machine: Machine):
    folder = machine.folder(f"0123456789abcdef/{OWNER}")
    machine.session(OWNER, folder)
    machine.session(OTHER, folder)
    machine.running = {OTHER: ("after clear", "/elsewhere")}
    assert machine.look(folder).status == "in use"


def test_the_folder_of_an_old_session_that_a_running_ones_commands_write_to_is_in_use(machine: Machine):
    folder = machine.folder(f"0123456789abcdef/{OWNER}")
    machine.session(OWNER)
    result = {"backgroundTaskId": "b1", "backgroundOutputPath": str(folder / "tasks" / "b1.output")}
    machine.session(OTHER, machine.folder("s/111111111"), {"type": "user", "toolUseResult": result})
    assert machine.look(folder).status == "free"
    machine.running = {OTHER: ("tests", "/elsewhere")}
    found = machine.look(folder)
    assert (found.status, found.why) == (
        "in use",
        'the background commands of the running session "tests" write there',
    )


@pytest.mark.parametrize("by", ["folder", "command"])
def test_a_folder_that_a_process_uses_is_in_use(machine: Machine, by: str):
    folder = machine.folder()
    inside = leftovers.fold(folder / "scratchpad") if by == "folder" else ""
    # The part before `s/…` is spelled in another way, as Windows' short names do.
    command = leftovers.as_written(r"python C:\USERS\ME~1\claude\s\123456789\scratchpad\serve.py") if not inside else ""
    machine.processes = [leftovers.Process(77, inside, command, args="python serve.py")]
    found = machine.look(folder)
    assert found.status == "in use"
    assert "process 77" in found.why


def test_a_process_in_a_folder_with_a_longer_name_does_not_count(machine: Machine):
    machine.processes = [leftovers.Process(77, "", leftovers.as_written("python /tmp/claude/s/1234567890/serve.py"))]
    assert machine.look(machine.folder()).status == "free"


def test_a_folder_written_to_within_a_day_is_not_free(machine: Machine):
    found = machine.look(machine.folder(when=time.time() - 3 * 3600))
    assert (found.status, found.why) == ("written today", "3 hours ago")


@pytest.mark.parametrize("unknown", ["running", "processes"])
def test_nothing_is_free_while_nobody_can_say_what_runs(machine: Machine, unknown: str):
    folder = machine.folder()
    setattr(machine, unknown, None)
    found = machine.look(folder)
    assert found.status == "in use"
    assert "could not be listed" in found.why


def test_a_running_session_that_does_not_say_its_folder_keeps_those_without_an_owner(machine: Machine):
    """So that a new form of the transcript cannot turn a session's own folder into a free one."""
    known, unknown = machine.folder("s/111111111"), machine.folder("s/222222222")
    machine.session(OWNER, known)
    machine.session(OTHER)
    machine.running = {OTHER: ("silent", "/elsewhere")}
    assert machine.look(known).status == "free"
    found = machine.look(unknown)
    assert found.status == "in use"
    assert "does not say which is its own: silent" in found.why


def test_an_open_tab_in_which_nothing_was_said_keeps_no_folder(machine: Machine):
    unknown = machine.folder("s/222222222")
    machine.session(OWNER, machine.folder("s/111111111"))
    machine.running = {OWNER: ("docs", "/elsewhere"), OTHER: ("empty tab", "/elsewhere")}
    assert machine.look(unknown).status == "free"


def test_running_sessions_without_any_transcript_keep_the_folders_without_an_owner(machine: Machine):
    """Then the transcripts lie somewhere else than this script looks."""
    unknown = machine.folder()
    machine.running = {OWNER: ("docs", "/elsewhere"), OTHER: ("site", "/elsewhere")}
    assert machine.look(unknown).status == "in use"


def test_only_what_claude_code_said_makes_a_session_the_owner(machine: Machine):
    folder = machine.folder()
    words = f'Scratchpad directory: {folder / "scratchpad"} — in a message with "environment" in it'
    machine.session(OWNER, None, {"type": "user", "message": {"content": words}})
    assert machine.look(folder).owners == []


def test_naming_a_folder_is_said_and_printing_it_is_not(machine: Machine):
    named, printed = machine.folder("s/111111111"), machine.folder("s/222222222")
    result = {"type": "tool_result", "content": f"free {printed}"}
    machine.session(
        OWNER, machine.folder("s/333333333"), call(f"Get-ChildItem {named}"), {"message": {"content": [result]}}
    )
    machine.running = {OWNER: ("driver", "/elsewhere")}
    assert (machine.look(named).status, machine.look(named).named_by) == ("free", ["driver"])
    assert machine.look(printed).named_by == []


def test_files_are_counted_by_kind_and_entry_and_a_clone_is_one_kind(machine: Machine):
    folder = machine.folder(file="scratchpad/map.png")
    for name in ("clone/.git/HEAD", "clone/picture.png", "clone/.venv/lib/a.py", "browser/Local State", "browser/x.js"):
        machine.folder(file=f"scratchpad/{name}")
    machine.folder(file="tasks/one.output")
    found = machine.look(folder)
    assert {kind: group.files for kind, group in found.kinds.items()} == {
        "pictures": 1,
        "clones": 2,
        "environments and caches": 1,
        "browser profiles": 2,
        "output": 1,
    }
    assert {name: group.files for name, group in found.entries.items()} == {
        "scratchpad/map.png": 1,
        "scratchpad/clone": 2,
        "scratchpad/browser": 2,
        "tasks": 1,
    }


def test_a_link_is_counted_and_not_followed(machine: Machine, tmp_path: Path):
    folder = machine.folder()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "precious.txt").write_text("text\n" * 100, encoding="utf-8", newline="\n")
    link_folder(folder / "scratchpad" / "elsewhere", outside)
    found = machine.look(folder)
    assert (found.links, found.files) == (1, 1)
    assert [name for name, _ in closing.entry_rows(folder)] == ["scratchpad/probe.py", "scratchpad/elsewhere"]


def test_every_layout_gives_one_folder_for_each_session(machine: Machine, tmp_path: Path):
    wanted = {
        machine.folder("s/123456789"),
        machine.folder(f"0123456789abcdef/{OWNER}"),
        machine.folder(f"C--Users-me-app/{OTHER}"),
        machine.folder("by-hand", file="note.md"),
    }
    link_folder(machine.root / "linked", tmp_path / "projects")
    assert set(closing.scratch_folders(machine.root)) == wanted


@pytest.fixture
def command(machine: Machine, monkeypatch: pytest.MonkeyPatch) -> Machine:
    """What the command line asks about the machine."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(machine.projects.parent))
    monkeypatch.setattr(leftovers, "running_sessions", lambda: machine.running)
    monkeypatch.setattr(leftovers, "running_processes", lambda: machine.processes)
    monkeypatch.setattr(closing.harvest, "plan_conveyor_config", dict)
    temp = machine.root.parent / "temp"
    temp.mkdir()
    monkeypatch.setattr(closing, "temp_folder", lambda: temp)
    return machine


def test_the_report_names_every_folder_with_files_and_deletes_none(
    command: Machine, capsys: pytest.CaptureFixture[str]
):
    kept = [command.folder("s/111111111"), command.folder("s/222222222")]
    (command.root / "s" / "333333333").mkdir()
    assert closing.main(["old", "--root", str(command.root)]) == 0
    said = capsys.readouterr().out
    assert all(str(folder) in said for folder in kept)
    assert "== free: 2 folders" in said
    assert "2 folders with files, 10 B; 1 empty, 0 of them in use. Nothing was deleted." in said
    assert all((folder / "scratchpad" / "probe.py").is_file() for folder in kept)


def test_one_folder_is_shown_entry_by_entry(command: Machine, capsys: pytest.CaptureFixture[str]):
    folder = command.folder()
    command.folder(file="scratchpad/clone/.git/HEAD")
    assert closing.main(["old", str(folder)]) == 0
    said = capsys.readouterr().out
    assert "scratchpad/clone  clones 1 (5 B)" in said
    assert "scratchpad/probe.py  scripts 1 (5 B)" in said


def test_folders_of_a_clients_sessions_are_counted_and_not_named(
    command: Machine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
):
    config = {"projects_root": str(tmp_path / "work"), "activity": {"acme": "contractor", "mine": "public"}}
    monkeypatch.setattr(closing.harvest, "plan_conveyor_config", lambda: config)
    theirs, mine = command.folder("s/111111111"), command.folder("s/222222222")
    slug = closing.harvest.project_slug
    command.session(OWNER, theirs, project=slug(tmp_path / "work" / "acme" / "api"))
    command.session(OTHER, mine, project=slug(tmp_path / "work" / "mine" / "app"))
    for arguments in (["old", "--root", str(command.root)], ["old", str(theirs)]):
        assert closing.main(arguments) == 0
        said = capsys.readouterr().out
        assert str(theirs) not in said
        assert "probe.py" not in said
        assert "1 of sessions under a client's root, not listed" in said
    assert closing.main(["old", "--root", str(command.root), "--json"]) == 0
    told = json.loads(capsys.readouterr().out)
    assert ([row["path"] for row in told["folders"]], told["under_a_client"]) == ([str(mine)], 1)
    assert told["folders"][0]["owners"][0]["session"] == OTHER


# --- the review ------------------------------------------------------------------------------------


def git(folder: Path, *words: str) -> str:
    clean = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    settings = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "init.defaultBranch=main")
    done = subprocess.run(
        ["git", "-C", str(folder), *settings, *words], capture_output=True, text=True, env=clean, check=False
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


@dataclass
class Close:
    """A session in a project that has files in its scratch folder, about to close."""

    machine: Machine
    project: Path
    folder: Path
    capsys: pytest.CaptureFixture[str]

    @property
    def pad(self) -> Path:
        return self.folder / "scratchpad"

    def make(self, name: str, text: str = "text\n") -> Path:
        path = leftovers.long(self.pad / name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        return self.pad / name

    def run(self, *words: str) -> tuple[int, str]:
        done = closing.main([*words, "--root", str(self.machine.root)])
        said = self.capsys.readouterr()
        return done, said.out + said.err

    def dropped(self, word: str) -> str:
        closing.main(["dropped", word])
        return self.capsys.readouterr().out


@pytest.fixture
def close(
    command: Machine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Close:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", OWNER)
    project = tmp_path / "app"
    project.mkdir()
    git(project, "init", "-q")
    (project / "tracked.md").write_text("in git\n", encoding="utf-8", newline="\n")
    git(project, "add", ".")
    git(project, "commit", "-qm", "first")
    monkeypatch.chdir(project)
    folder = command.root / "s" / "123456789"
    (folder / "scratchpad").mkdir(parents=True)
    command.session(OWNER, folder)
    command.running = {OWNER: ("docs", "/elsewhere")}
    return Close(command, project, folder, capsys)


def test_nothing_goes_while_an_entry_has_no_answer(close: Close):
    kept, other = close.make("probe.py"), close.make("notes.md", "a finding\n")
    done, said = close.run("answer", "drop *.py: a probe")
    assert (done, "no answer: scratchpad/notes.md" in said) == (1, True)
    done, said = close.run("apply")
    assert (done, "not done: no answer: scratchpad/notes.md" in said) == (1, True)
    assert kept.is_file()
    assert other.is_file()


def test_one_answer_can_cover_the_rest_and_all_of_it_is_on_record(close: Close):
    probe, notes = close.make("probe.py"), close.make("tries/one.txt")
    assert close.run("answer", "drop *: one-off probes, results in plans/x.md")[0] == 0
    done, said = close.run("apply")
    assert done == 0
    assert str(probe) in said
    assert str(close.pad / "tries") in said
    assert not probe.exists()
    assert not notes.exists()
    assert close.pad.is_dir()  # the session still runs and may need it
    told = close.dropped("results in plans")
    assert "scratchpad/probe.py" in told
    assert "scratchpad/tries" in told
    assert close.run("check") == (0, "")


def test_a_long_list_is_summed_up_by_kind_and_says_how_much_is_open(close: Close):
    for number in range(closing.LISTED + 5):
        close.make(f"probe-{number:02}.py")
    close.make("tries/a.txt")
    lines = close.run("list")[1].splitlines()
    assert "scratchpad/tries" in lines[0]
    assert len(lines) == closing.LISTED + 2
    assert lines[-2].startswith("and 6 more, scripts, 30 B: probe-")
    assert lines[-1] == f"{closing.LISTED + 6} open"
    assert close.run("check")[1].splitlines()[-1] == "and 6 more (`list` sums them up)"


def test_a_mixed_folder_is_shown_one_level_deeper_until_it_is_answered_for(close: Close):
    close.make("tries/runs/a.log")
    close.make("tries/map.png")
    close.make("tries/one.py")
    close.make("tries/two.py")
    close.make("plain/three.py")
    said = close.run("list")[1]
    assert "\n    5 B  runs/  output 1 (5 B)\n" in said
    assert "\n    5 B  1 pictures: map.png\n" in said
    assert "\n    10 B  2 scripts: one.py, two.py\n" in said
    assert "three.py" not in said
    close.run("answer", "drop *: tries")
    assert "map.png" not in close.run("list")[1]


def test_a_small_thing_is_held_and_can_be_brought_back(close: Close):
    close.make("probe.py", "print(1)\n")
    close.run("answer", "drop *: wrong")
    close.run("apply")
    [held] = (closing.state_folder("held")).rglob("probe.py")
    assert held.read_text(encoding="utf-8") == "print(1)\n"
    assert str(held) in close.dropped("probe")


def test_what_is_large_is_gone_at_once(close: Close, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(closing, "SMALL", 10)
    close.make("big.txt", "x" * 11)
    close.run("answer", "drop *: a download")
    assert close.run("apply")[0] == 0
    assert not list(closing.state_folder("held").rglob("*"))
    assert "(a download): gone" in close.dropped("big")


def test_the_last_line_says_how_much_went_and_where_the_rest_is_until_when(
    close: Close, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(closing, "SMALL", 10)
    close.make("big.txt", "x" * 11)
    close.make("small.txt")
    close.run("answer", "drop *: tries")
    until = closing.today() + closing.timedelta(days=closing.HELD_DAYS)
    [folder] = [closing.state_folder("held") / f"{closing.today()}-{OWNER}"]
    said = close.run("apply")[1].splitlines()[-1]
    assert said == f"in all: 1 gone, 11 B; 1 held until {until}, 5 B, in {folder}"
    assert (folder / "scratchpad" / "small.txt").is_file()
    assert "in all" not in close.run("apply")[1]


def test_what_was_held_for_its_time_goes_with_the_next_apply_and_nothing_else(close: Close):
    late, still = (closing.state_folder("held") / f"{closing.today() - closing.timedelta(days=n)}-x" for n in (15, 14))
    for folder in (late, still):
        folder.mkdir(parents=True)
        (folder / "a.txt").write_text("a", encoding="utf-8")
    done, said = close.run("apply")
    assert (done, str(late) in said, str(still) in said) == (0, True, False)
    assert (late.exists(), still.exists()) == (False, True)


def test_a_kept_file_has_to_be_committed_at_its_place_first(close: Close):
    picture = close.make("map.png", "picture\n")
    keep = "keep map.png -> docs/map.png: the plan shows it"
    done, said = close.run("answer", keep)
    assert (done, "not kept yet: scratchpad/map.png: nothing is at" in said) == (1, True)
    (close.project / "docs").mkdir()
    (close.project / "docs" / "map.png").write_text("picture\n", encoding="utf-8", newline="\n")
    done, said = close.run("apply")
    assert (done, "is not committed" in said, picture.is_file()) == (1, True, True)
    git(close.project, "add", ".")
    git(close.project, "commit", "-qm", "the map")
    assert close.run("apply")[0] == 0
    assert not picture.exists()
    assert "kept as" in close.dropped("map.png")


def test_a_thing_inside_an_entry_can_be_kept_and_the_entry_still_needs_an_answer(close: Close):
    close.make("tries/best.txt", "in git\n")
    close.make("tries/other.txt")
    keep = "keep tries/best.txt -> tracked.md: the one that worked"
    assert close.run("answer", keep)[0] == 1
    assert close.run("answer", keep, "drop tries: the rest did not")[0] == 0


@pytest.mark.parametrize("named", ["walls/sheets/*", "tries/walls/sheets/", "scratchpad/tries/walls"])
def test_an_answer_for_a_folder_inside_an_entry_says_which_entry_to_answer(close: Close, named: str):
    """2026-12-31: three spellings of a folder that `list` showed inside an entry, each answered with
    "nothing is called"."""
    close.make("tries/walls/sheets/a.png")
    done, said = close.run("answer", f"drop {named}: rendered again any time")
    assert done == 1
    assert "lies inside scratchpad/tries, and an answer takes a whole entry" in said


def test_a_kept_folder_has_to_be_there_with_every_file(close: Close):
    close.make("site/a.md")
    close.make("site/b.md")
    (close.project / "site").mkdir()
    (close.project / "site" / "a.md").write_text("text\n", encoding="utf-8")
    git(close.project, "add", ".")
    git(close.project, "commit", "-qm", "half")
    assert "1 files are not in" in close.run("answer", "keep site -> site: the draft")[1]


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("drop probe.py", "not an answer"),
        ("keep probe.py: good", "not an answer"),
        ("throw probe.py: bad", "not an answer"),
        ("drop prob.py: a slip", "nothing is called prob.py"),
        ("keep * -> docs: all", "2 entries"),
    ],
)
def test_an_answer_that_makes_no_sense_changes_nothing(close: Close, text: str, why: str):
    close.make("probe.py")
    close.make("other.py")
    done, said = close.run("answer", text)
    assert (done, why in said) == (1, True)
    assert not closing.state_folder("closings").exists()


def test_what_changed_after_its_answer_needs_a_new_one(close: Close):
    probe = close.make("probe.py")
    close.run("answer", "drop *: a probe")
    close.make("probe.py", "a finding, much longer\n")
    close.make("new.txt")
    done, said = close.run("apply")
    assert done == 1
    assert "no answer: scratchpad/probe.py" in said
    assert "no answer: scratchpad/new.txt" in said
    assert probe.is_file()


def test_what_a_person_has_to_judge_stays(close: Close):
    probe = close.make("odd.bin")
    assert close.run("answer", "ask odd.bin: nobody knows what made it")[0] == 0
    done, said = close.run("apply")
    assert (done, probe.is_file(), "nobody knows what made it" in said) == (0, True, True)


def test_what_can_be_proved_needs_no_answer(close: Close):
    close.make("copy.md", "in git\n")
    close.make(".venv/lib/a.py")
    close.make("profile/Local State")
    (close.pad / "nothing").mkdir()
    (close.folder / "tasks").mkdir()
    (close.folder / "tasks" / "a.output").write_text("said\n", encoding="utf-8")
    assert close.run("check") == (0, "")
    assert close.run("apply")[0] == 0
    assert list(close.pad.iterdir()) == []
    assert (close.folder / "tasks" / "a.output").is_file()  # the harness writes there while the session runs


@pytest.mark.parametrize("folder", ["tasks", "started"])
def test_an_answer_for_command_outputs_holds_what_is_added_later(
    close: Close, monkeypatch: pytest.MonkeyPatch, folder: str
):
    """2026-12-31: the command that answered wrote its own output there, which voided the answer each time."""
    monkeypatch.setattr(closing, "SMALL", 10)
    outputs = close.folder / folder
    outputs.mkdir()
    (outputs / "a.output").write_text("said\n" * 2, encoding="utf-8", newline="\n")
    (outputs / "b.output").write_text("said\n", encoding="utf-8", newline="\n")
    assert close.run("check") == (0, "")  # more than SMALL in all, and no file of it is
    (outputs / "runaway.output").write_text("x" * 11, encoding="utf-8")
    done, said = close.run("check")
    assert (done, f"no answer: {folder}" in said, "large: runaway.output 11 B" in said) == (1, True, True)
    assert close.run("answer", f"drop {folder}: a loop that printed")[0] == 0
    (outputs / "c.output").write_text("said\n", encoding="utf-8")
    with (outputs / "runaway.output").open("a", encoding="utf-8") as more:
        more.write("x")
    assert close.run("check") == (0, "")
    (outputs / "second.output").write_text("y" * 11, encoding="utf-8")
    assert "second.output" in close.run("check")[1]


@pytest.mark.parametrize(
    ("spoil", "proved"),
    [
        (lambda _: None, True),
        (lambda clone: (clone / "new.txt").write_text("mine", encoding="utf-8"), False),
        (lambda clone: git(clone, "commit", "-qm", "mine", "--allow-empty"), False),
        (lambda clone: git(clone, "remote", "set-url", "origin", str(clone.parent)), False),
        (lambda clone: git(clone, "config", "filter.x.clean", "run-me"), False),
    ],
    ids=["clean", "a new file", "a commit of its own", "a remote on this machine", "settings that run a program"],
)
def test_a_clone_goes_unasked_only_when_its_remote_has_everything(
    close: Close, spoil: Callable[[Path], object], proved: bool
):
    clone = close.pad / "library"
    git(close.pad, "clone", "-q", str(close.project), "library")
    git(clone, "remote", "set-url", "origin", "https://example.com/library.git")
    (clone / ".git" / "info" / "exclude").write_text(".venv/\n", encoding="utf-8")
    close.make("library/.venv/lib/a.py")
    spoil(clone)
    assert (close.run("check")[0] == 0) is proved


def test_a_link_goes_and_what_it_leads_to_stays(close: Close, tmp_path: Path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "precious.txt").write_text("text", encoding="utf-8")
    link_folder(close.pad / "beside", outside)
    close.make("tries/a.txt")
    link_folder(close.pad / "tries" / "inside", outside)
    close.run("answer", "drop *: tries")
    assert close.run("apply")[0] == 0
    assert list(close.pad.iterdir()) == []
    for folder in closing.state_folder("held").iterdir():
        assert leftovers.delete(leftovers.long(folder)) == []
    assert (outside / "precious.txt").is_file()


def test_a_path_longer_than_windows_likes_goes_too(close: Close, monkeypatch: pytest.MonkeyPatch):
    close.make("/".join(["deep", *["a" * 60] * 5, "file.txt"]))
    monkeypatch.setattr(closing, "SMALL", 1)
    close.run("answer", "drop *: tries")
    assert close.run("apply")[0] == 0
    assert list(close.pad.iterdir()) == []


@pytest.mark.skipif(not WINDOWS, reason="only Windows keeps an open file from being moved")
def test_a_file_in_use_stays_and_is_said(close: Close):
    probe = close.make("probe.log")
    close.run("answer", "drop *: a log")
    with probe.open(encoding="utf-8"):
        done, said = close.run("apply")
    assert (done, probe.is_file(), "something uses it" in said) == (1, True, True)


def test_a_folder_that_another_running_session_shares_stays(close: Close):
    probe = close.make("probe.py")
    close.run("answer", "drop *: a probe")
    close.machine.session(OTHER, close.folder)
    assert close.machine.running is not None
    close.machine.running[OTHER] = ("after clear", "/elsewhere")
    done, said = close.run("apply")
    assert (done, 'running session "' in said, probe.is_file()) == (1, True, True)


def test_a_server_that_still_runs_there_keeps_it_and_this_command_does_not(close: Close):
    probe = close.make("probe.py")
    close.run("answer", "drop *: a probe")
    text = leftovers.as_written(str(close.folder))
    close.machine.processes = [
        leftovers.Process(os.getpid(), "", text, parent=7),
        leftovers.Process(7, "", text, parent=1),
        leftovers.Process(99, "", text, parent=1, args="python serve.py"),
    ]
    done, said = close.run("apply")
    assert (done, "process 99" in said, probe.is_file()) == (1, True, True)
    close.machine.processes.pop()
    assert close.run("apply")[0] == 0


def test_another_session_is_cleared_away_whole_once_it_has_ended(close: Close, monkeypatch: pytest.MonkeyPatch):
    close.make("probe.py")
    close.run("answer", "drop *: a probe")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", OTHER)
    assert close.run("apply", "--session", OWNER)[0] == 1
    assert close.folder.is_dir()
    close.machine.running = {}
    assert close.run("apply", "--session", OWNER)[0] == 0
    assert not close.folder.exists()


def test_any_scratch_folder_can_be_reviewed_and_no_other_folder(close: Close, tmp_path: Path):
    lost = close.machine.folder("s/987654321")
    assert "scratchpad/probe.py" in close.run("list", "--folder", str(lost))[1]
    close.run("answer", "--folder", str(lost), "drop *: a probe")
    assert close.run("apply", "--folder", str(lost))[0] == 0
    assert not lost.exists()
    done, said = close.run("list", "--folder", str(tmp_path / "app"))
    assert (done, "is no scratch folder" in said) == (1, True)


def test_ignored_files_of_the_worktree_are_reviewed_too(close: Close, monkeypatch: pytest.MonkeyPatch):
    (close.project / ".gitignore").write_text(".cache/\n.claude/\n.venv/\n.env\n", encoding="utf-8")
    git(close.project, "add", ".gitignore")
    git(close.project, "commit", "-qm", "ignore")
    tree = close.project / ".claude" / "worktrees" / "job"
    git(close.project, "worktree", "add", "-q", str(tree))
    for name in (".cache/rooms/a.txt", ".cache/maps/b.txt", ".venv/c.py", ".env"):
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text("text\n", encoding="utf-8")
    (close.project / ".env").write_text("text\n", encoding="utf-8")
    monkeypatch.chdir(tree)
    said = close.run("check")[1]
    assert sorted(line.split("  ")[0] for line in said.splitlines()) == [
        "no answer: worktree/.cache/maps",
        "no answer: worktree/.cache/rooms",
    ]
    done, said = close.run("answer", "ask worktree/.cache/maps: odd", "drop worktree/.cache/*: tries")
    assert (done, "worktree/.cache/maps goes with its worktree: move it" in said) == (1, True)
    close.run("answer", "drop worktree/.cache/*: tries")
    assert close.run("apply")[0] == 0
    assert list((tree / ".cache").iterdir()) == []


def test_a_clients_record_is_not_shown_elsewhere(close: Close, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    close.make("secret-name.py")
    close.run("answer", "drop *: a probe")
    close.run("apply")
    config = {"projects_root": str(tmp_path / "work"), "activity": {"acme": "contractor"}}
    monkeypatch.setattr(closing.harvest, "plan_conveyor_config", lambda: config)
    [path] = closing.state_folder("closings").glob("*.json")
    record = closing.load(path)
    record.project = closing.harvest.project_slug(tmp_path / "work" / "acme" / "api")
    closing.save(record)
    told = close.dropped("secret")
    assert "secret-name" not in told
    assert "1 of a client's sessions, not shown" in told


# --- what a skill or a repo declares ---------------------------------------------------------------


@dataclass
class Temp:
    """The temp folder, while a session that began an hour ago closes."""

    close: Close
    folder: Path

    def make(self, name: str, file: str = "a.txt", days_old: float = 0) -> Path:
        path = self.folder / name / file
        path.parent.mkdir(parents=True)
        path.write_text("text\n", encoding="utf-8", newline="\n")
        when = time.time() - days_old * 24 * 3600 - 30 * 60
        for touched in (path, *path.parents):
            if touched == self.folder:
                break
            os.utime(touched, (when, when))
        return self.folder / name

    def declare(self, where: str) -> None:
        text = f"[[leaves]]\nwhat = 'Page checks'\nwhere = '{where}'\nreview = 'See build/'\n"
        (self.close.project / ".leaves-behind.toml").write_text(text, encoding="utf-8", newline="\n")
        git(self.close.project, "add", ".")
        git(self.close.project, "commit", "-qm", "declare")


@pytest.fixture
def temp(close: Close, monkeypatch: pytest.MonkeyPatch) -> Temp:
    began = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 3600))
    close.machine.session(OWNER, close.folder, {"type": "user", "timestamp": began})
    monkeypatch.setattr(closing, "HOUR", 60)
    return Temp(close, closing.temp_folder())


def test_a_profile_edge_made_for_one_start_goes_unasked_and_an_older_one_stays(temp: Temp):
    """Only `Default` was left in 150 of 161 such folders, 2026-12-25."""
    ours = temp.make("HeadlessEdge3806836014609", "Default/a.db")
    older = temp.make("HeadlessEdge4863236016437", "Default/a.db", days_old=3)
    assert temp.close.run("check") == (0, "")
    said = temp.close.run("list")[1]
    assert "1 declared things in the temp folder are older" in said
    assert "--user-data-dir" in said
    assert temp.close.run("apply")[0] == 0
    assert (ours.exists(), older.exists()) == (False, True)
    assert "HeadlessEdge3806836014609" in temp.close.dropped("Headless")


def test_what_a_repo_declares_needs_an_answer_that_names_it(temp: Temp):
    ours, other = temp.make("page-check-1"), temp.make("page-chart")
    temp.declare("{temp}/page-check-*")
    done, said = temp.close.run("check")
    assert (done, "no answer: temp/page-check-1" in said, "Page checks. See build/" in said) == (1, True, True)
    assert temp.close.run("answer", "drop *: all of it")[0] == 1
    assert temp.close.run("answer", "drop temp/page-check-*: in build/")[0] == 0
    assert temp.close.run("apply")[0] == 0
    assert (ours.exists(), other.exists()) == (False, True)


def test_a_declared_profile_with_a_name_of_its_own_is_asked_about(temp: Temp):
    temp.make("shop-login", "Local State")
    temp.declare("{temp}/shop-login")
    assert temp.close.run("check")[0] == 1


def test_a_declaration_counts_only_once_it_is_on_the_default_branch(temp: Temp):
    temp.make("page-check-1")
    temp.declare("{temp}/page-check-*")
    git(temp.close.project, "branch", "-m", "side")
    git(temp.close.project, "branch", "main", "HEAD~1")
    assert temp.close.run("check") == (0, "")


@pytest.mark.parametrize(
    "where", ["{temp}/*", "{temp}/a*", "{temp}/../page*", "{temp}/page/x*", "/page-check-*", "{home}/page-check-*"]
)
def test_a_declaration_that_reaches_too_far_is_named_and_counts_for_nothing(temp: Temp, where: str):
    temp.make("page-check-1")
    temp.declare(where)
    done, said = temp.close.run("check")
    assert (done, "not read" in said, "no answer" in said) == (0, True, False)


def test_a_declaration_cannot_name_the_scratch_folders(temp: Temp):
    temp.make("claude", "s/123456789/scratchpad/a.txt")
    temp.declare("{temp}/claude*")
    assert temp.close.run("check") == (0, "")


def test_a_declared_thing_in_use_stays_and_the_close_goes_on(temp: Temp):
    ours = temp.make("HeadlessEdge3806836014609", "Default/a.db")
    probe = temp.close.make("probe.py")
    text = leftovers.as_written(f"msedge --user-data-dir={ours}")
    temp.close.machine.processes = [leftovers.Process(99, "", text, parent=1, args="msedge")]
    temp.close.run("answer", "drop *: a probe")
    done, said = temp.close.run("apply")
    assert (done, ours.exists(), probe.exists()) == (0, True, False)
    assert "process 99" in said


@pytest.mark.skipif(WINDOWS, reason="Windows does not move what is open, and needs no such rule")
def test_a_declared_thing_that_was_just_written_to_stays(temp: Temp, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(closing, "HOUR", 3600)
    ours = temp.make("HeadlessEdge3806836014609", "Default/a.db")
    done, said = temp.close.run("apply")
    assert (done, ours.exists(), "written to within the hour" in said) == (0, True, True)


def test_what_others_left_is_counted_and_goes_only_by_an_answer(temp: Temp):
    older = temp.make("HeadlessEdge4863236016437", "Default/a.db", days_old=3)
    assert "5 B  1 at" in temp.close.run("old")[1]
    assert temp.close.run("apply", "--declared")[0] == 1
    assert older.exists()
    assert temp.close.run("answer", "--declared", "drop temp/HeadlessEdge*: the user agreed")[0] == 0
    assert temp.close.run("apply", "--declared")[0] == 0
    assert not older.exists()


def test_a_profile_with_the_users_own_data_is_said_to_hold_it(temp: Temp, monkeypatch: pytest.MonkeyPatch):
    """Edge started without a profile folder copied saved logins and synced history into temp, 2026-12-27."""
    monkeypatch.setattr(closing, "HOUR", -60)  # elsewhere than on Windows what was just written stays
    ours = temp.make("HeadlessEdge3806836014609", "Default/a.db")
    database(ours / "Default" / "Login Data", "CREATE TABLE logins (x)", "INSERT INTO logins VALUES (1), (2)")
    database(
        ours / "Default" / "History",
        "CREATE TABLE visit_source (id, source)",
        "INSERT INTO visit_source VALUES (1, 0), (2, 1)",
    )
    words = "holds 2 saved logins and 1 visits synced from another browser, likely the user's own"
    assert words in temp.close.run("list")[1]
    assert "1 of them hold saved logins or synced visits" in temp.close.run("old")[1]
    said = temp.close.run("apply")[1]
    assert (words in said, ours.exists()) == (True, False)


def test_a_profile_with_nothing_of_the_users_is_not_warned_about(temp: Temp):
    ours = temp.make("HeadlessEdge3806836014609", "Default/History")  # not a database at all
    database(ours / "Default" / "Login Data", "CREATE TABLE logins (x)")
    assert "!!" not in temp.close.run("list")[1]


def database(path: Path, *statements: str) -> None:
    with contextlib.closing(sqlite3.connect(path)) as made, made:
        for statement in statements:
            made.execute(statement)
