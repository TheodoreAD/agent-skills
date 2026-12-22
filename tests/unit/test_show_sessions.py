"""Tests for `skills/parallel-agents-taudelta/scripts/show_sessions.py`.

What can go wrong quietly: a second tab for a session that has one, a tab in the wrong repository's space,
and a tab that takes the person's view. Every program is faked, so nothing here opens a tab.
"""

# The module under test is a standalone CLI script, loaded by path because `skills/` holds no
# importable package, so every symbol it exposes is Any by construction.
# pyright: reportAny=false

import importlib.util
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "skills" / "parallel-agents-taudelta" / "scripts" / "show_sessions.py"


def _load():
    spec = importlib.util.spec_from_file_location("show_sessions_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


show_sessions = _load()

LIBRARY: dict[str, object] = {"id": "sp1", "name": "library", "folder": "C:\\work\\library", "machine": None}
APP: dict[str, object] = {"id": "sp2", "name": "app", "folder": "C:/work/app", "machine": None}


def session(ident: str, cwd: str, **over: object) -> dict[str, object]:
    return {"id": ident, "cwd": cwd, "kind": "background", "pid": 7, "name": f"job-{ident}", **over}


class Machine:
    """Answers the four programs the script asks, and records the tabs it was told to open."""

    def __init__(
        self,
        sessions: Sequence[dict[str, object]],
        spaces: Sequence[dict[str, object]] = (),
        argvs: Sequence[Sequence[str]] = (),
        refuse: bool = False,
    ) -> None:
        self.sessions = sessions
        self.spaces = spaces
        self.argvs = argvs
        self.refuse = refuse
        self.opened: list[list[str]] = []

    def __call__(self, command: Sequence[str]) -> str:
        match list(command):
            case ["claude", "agents", *_]:
                return json.dumps(self.sessions)
            case ["hc", "ls", *_]:
                return json.dumps({"terminals": [{"address": str(i)} for i in range(len(self.argvs))]})
            case ["hc", "get", address, *_]:
                return json.dumps({"argv": self.argvs[int(address)]})
            case ["herdr-app", "ls"]:
                return json.dumps({"spaces": self.spaces})
            case ["herdr-app", "do", *_]:
                if self.refuse:
                    raise show_sessions.Unavailable("no such space")
                self.opened.append(list(command))
                return "{}"
            case other:
                raise AssertionError(f"unexpected command {other}")


def option(command: list[str], name: str) -> str:
    return command[command.index(name) + 1]


def test_a_session_in_a_worktree_opens_in_its_repository_space_without_taking_the_view():
    machine = Machine([session("aaaaaa11", "c:/work/library/.claude/worktrees/job")], [APP, LIBRARY])

    assert show_sessions.show([], False, machine) == 0

    [command] = machine.opened
    assert command[2] == "tab.new"
    assert option(command, "--space") == "sp1"
    assert option(command, "--name") == "job-aaaaaa11"
    assert json.loads(option(command, "--argv")) == ["claude", "attach", "aaaaaa11"]
    assert option(command, "--focus") == "false"


def test_a_session_with_no_space_gets_a_new_one_at_its_repository_root():
    machine = Machine([session("aaaaaa11", "C:\\work\\other\\.claude\\worktrees\\job")], [APP])

    assert show_sessions.show([], False, machine) == 0

    [command] = machine.opened
    assert command[2] == "space.new"
    assert option(command, "--folder") == "C:\\work\\other"
    assert option(command, "--tab") == "job-aaaaaa11"
    assert option(command, "--focus") == "false"


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param(["claude", "attach", "aaaaaa11"], id="direct"),
        pytest.param(["pwsh.exe", "-NoExit", "-Command", "& 'claude' 'attach' 'aaaaaa11'"], id="through-powershell"),
    ],
)
def test_a_session_already_watched_is_not_opened_twice(argv: list[str], capsys: pytest.CaptureFixture[str]):
    machine = Machine([session("aaaaaa11", "C:/work/app")], [APP], [["pwsh.exe"], argv])

    assert show_sessions.show([], False, machine) == 0

    assert machine.opened == []
    assert "already shown" in capsys.readouterr().out


def test_finished_and_interactive_sessions_are_left_alone():
    machine = Machine(
        [session("aaaaaa11", "C:/work/app", pid=None), session("bbbbbb22", "C:/work/app", kind="interactive")], [APP]
    )

    assert show_sessions.show([], False, machine) == 0
    assert machine.opened == []


def test_a_similar_folder_name_or_another_machine_is_not_the_same_space():
    remote = {**APP, "id": "sp9", "machine": "server"}
    longer = {**APP, "id": "sp8", "folder": "C:/work/app-two"}

    assert show_sessions.space_for("C:/work/app", [remote, longer]) is None


def test_the_deepest_space_wins():
    outer = {"id": "sp0", "name": "work", "folder": "C:/work", "machine": None}

    assert show_sessions.space_for("C:/work/app/src", [APP, outer]) == APP


def test_only_the_ids_asked_for_and_an_unknown_one_is_reported(capsys: pytest.CaptureFixture[str]):
    machine = Machine([session("aaaaaa11", "C:/work/app"), session("bbbbbb22", "C:/work/app")], [APP])

    assert show_sessions.show(["bbbbbb22", "cccccc33"], False, machine) == 1

    assert [json.loads(option(c, "--argv"))[2] for c in machine.opened] == ["bbbbbb22"]
    assert "not running in the background: cccccc33" in capsys.readouterr().out


def test_a_dry_run_opens_nothing(capsys: pytest.CaptureFixture[str]):
    machine = Machine([session("aaaaaa11", "C:/work/app")], [APP])

    assert show_sessions.show([], True, machine) == 0

    assert machine.opened == []
    assert "would show: job-aaaaaa11 (aaaaaa11) in space app" in capsys.readouterr().out


def test_a_refused_tab_is_reported_and_fails(capsys: pytest.CaptureFixture[str]):
    machine = Machine([session("aaaaaa11", "C:/work/app")], [APP], refuse=True)

    assert show_sessions.show([], False, machine) == 1
    assert "not shown: job-aaaaaa11 (aaaaaa11): no such space" in capsys.readouterr().out


def test_a_missing_program_exits_3_and_says_which(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setattr(show_sessions.shutil, "which", lambda _name: None)

    assert show_sessions.main([]) == 3
    assert "claude is not installed" in capsys.readouterr().err
