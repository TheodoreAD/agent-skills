"""Tests for `skills/session-harvest/scripts/closing.py`, on real folders in a temporary place. Who runs on
the machine is made up here, so no test sees the user's own sessions."""

# The module under test is a standalone CLI script, loaded by path because `skills/` holds no
# importable package, so every symbol it exposes is Any by construction.
# pyright: reportAny=false

import importlib.util
import json
import os
import subprocess
import sys
import time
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
