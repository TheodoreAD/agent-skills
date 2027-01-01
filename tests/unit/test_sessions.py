"""Tests for `skills/parallel-agents-taudelta/scripts/sessions.py`.

What can go wrong quietly: a session ended while somebody still needs it, work lost with its worktree,
the wrong terminal killed, and a strong model started without a reason. Herdr and Claude Code are faked;
git is real, in repositories under tmp_path.
"""

import importlib.util
import json
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from types import ModuleType
from typing import cast

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "skills" / "parallel-agents-taudelta" / "scripts" / "sessions.py"


def _load():
    beside = importlib.util.spec_from_file_location("jobs", SCRIPT.with_name("jobs.py"))
    assert beside is not None
    assert beside.loader is not None
    sys.modules["jobs"] = importlib.util.module_from_spec(beside)  # `sessions.py` imports it by its bare name
    beside.loader.exec_module(sys.modules["jobs"])
    spec = importlib.util.spec_from_file_location("sessions_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


sessions = _load()


def git(folder: Path, *command: str) -> str:
    identity = ("-c", "user.name=T", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false")
    done = subprocess.run(
        ["git", *identity, "-C", str(folder), *command],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return done.stdout


def option(command: Sequence[str], name: str) -> str:
    return command[command.index(name) + 1]


def tabs_of(space: dict[str, object]) -> list[dict[str, object]]:
    return cast("list[dict[str, object]]", space["tabs"])


class Machine:
    """Herdr and Claude Code as far as the script sees them. `hc run` starts a session that has answered."""

    def __init__(self, repo: Path, transcripts: Path) -> None:
        self.repo = repo
        self.transcripts = transcripts
        self.spaces: list[dict[str, object]] = [{"id": "sp1", "folder": str(repo), "machine": None, "tabs": []}]
        self.terminals: dict[str, dict[str, object]] = {}
        self.running: dict[str, dict[str, object]] = {"driver": {"sessionId": "driver", "pid": 1, "name": "the driver"}}
        self.background: list[dict[str, object]] = []
        self.focused: str | None = None
        self.started: list[list[str]] = []
        self.opened: list[list[str]] = []
        self.answers_as: str | None = None  # the model a new conversation runs on, when not the one asked for
        self.silent = False  # a new session that never answers
        self.shown: list[tuple[str, str]] = []  # on Crowley: title and text
        self.page_refuses = False

    def __call__(self, command: Sequence[str]) -> str:  # noqa: C901 - one case per program asked
        match list(command):
            case ["git", *_]:
                return sessions.run(command)
            case ["claude", "agents", "--json"]:
                return json.dumps(list(self.running.values()))
            case ["claude", "agents", "--json", "--all"]:
                return json.dumps([*self.running.values(), *self.background])
            case ["herdr-app", "ls"]:
                return json.dumps({"spaces": self.spaces})
            case ["herdr-app", "status"]:
                return json.dumps({"focused_pane": self.focused})
            case ["herdr-app", "do", "space.new", *_]:
                return self.make_space(list(command))
            case ["herdr-app", "do", "tab.close", *_]:
                for space in self.spaces:
                    space["tabs"] = [tab for tab in tabs_of(space) if tab["id"] != option(command, "--id")]
                return "{}"
            case ["herdr-app", "do", *_]:
                self.opened.append(list(command))
                return "{}"
            case ["hc", "ls", *_]:
                return json.dumps({"terminals": list(self.terminals.values())})
            case ["hc", "get", address, *_]:
                return json.dumps(self.terminals[address])
            case ["hc", "run", *_]:
                return self.start(list(command))
            case ["hc", "kill", address, *_]:
                self.running.pop(str(self.terminals[address]["session"]))
                return "{}"
            case ["hc", "rm", address, *_]:
                del self.terminals[address]
                return "{}"
            case [_, page, "show", title, "--text", text, *_] if page == str(sessions.CROWLEY):
                if self.page_refuses:
                    raise sessions.Unavailable("the page took nothing")
                self.shown.append((title, Path(text).read_text(encoding="utf-8")))
                return "s-1a2b3c: on the page; and more\n"
            case other:
                raise AssertionError(f"unexpected command {other}")

    def make_space(self, command: list[str]) -> str:
        if "--argv" in command:  # one that shows a session, which tests read
            self.opened.append(command)
        number = len(self.spaces) + 1
        spare = {"id": f"spare{number}", "name": "1", "terminals": []}
        made = {"id": f"sp{number}", "name": option(command, "--name"), "folder": option(command, "--folder")}
        self.spaces.append({**made, "machine": None, "tabs": [spare]})
        return json.dumps({"space": made["id"], "tab": spare["id"]})

    def start(self, command: list[str]) -> str:
        self.started.append(command)
        labelled = dict(command[i + 1].split("=", 1) for i, word in enumerate(command) if word == "--label")
        for space in self.spaces:
            if space["id"] == labelled.get("herdr.space"):
                space["tabs"] = [*tabs_of(space), {"id": labelled["herdr.tab"], "terminals": []}]
        address = f"t{len(self.started)}"
        labels = dict(command[i + 1].split("=", 1) for i, word in enumerate(command) if word == "--label")
        resumed = "--resume" in command
        session = option(command, "--resume" if resumed else "--session-id")
        self.terminals[address] = {
            "address": address,
            "labels": labels,
            "status": {"state": "done"},
            "state": "live",
            "session": session,
        }
        self.running[session] = {"sessionId": session, "pid": 2, "status": "idle"}
        assert Path(option(command, "--cwd")).is_dir()
        if not resumed:
            self.say(session, "user", "aaaaaaaa", origin={"kind": "human"})
        if not resumed and not self.silent:
            model = self.answers_as or option(command, "--model")
            message = {"model": model, "content": [{"type": "text", "text": "all done"}]}
            self.say(session, "assistant", "bbbbbbbb", message=message, effort=option(command, "--effort"))
        return json.dumps({"address": address})

    def say(self, session: str, kind: str, uuid: str, text: str = "", **more: object) -> None:
        self.transcripts.mkdir(parents=True, exist_ok=True)
        content = [{"type": "text", "text": text}]
        record: dict[str, object] = {"type": kind, "uuid": uuid, "message": {"content": content}}
        record |= more
        with (self.transcripts / f"{session}.jsonl").open("a", encoding="utf-8") as lines:
            lines.write(json.dumps(record) + "\n")


@pytest.fixture(scope="session")
def template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A pushed repository and its remote, made once and copied: git is slow to start on Windows."""
    made = tmp_path_factory.mktemp("template")
    remote, repo = made / "remote.git", made / "app"
    remote.mkdir()
    repo.mkdir()
    git(remote, "init", "-q", "--bare", "-b", "main")
    git(repo, "init", "-q", "-b", "main")
    (repo / ".gitignore").write_text(".claude/\n.venv/\n.env\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "first")
    git(repo, "remote", "add", "origin", "REMOTE")
    git(repo, "push", "-q", str(remote), "main")
    git(repo, "update-ref", "refs/remotes/origin/main", "main")
    git(repo, "config", "branch.main.remote", "origin")
    git(repo, "config", "branch.main.merge", "refs/heads/main")
    return made


@pytest.fixture
def machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, template: Path) -> Machine:
    repo = tmp_path / "app"
    shutil.copytree(template / "remote.git", tmp_path / "remote.git")
    shutil.copytree(template / "app", repo)
    config = repo / ".git" / "config"
    text = config.read_text(encoding="utf-8")
    config.write_text(text.replace("REMOTE", (tmp_path / "remote.git").as_posix()), encoding="utf-8")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "driver")
    monkeypatch.setenv("PLANS_HOME", str(tmp_path / "plans"))
    monkeypatch.delenv("PLAN_CONVEYOR_CONFIG", raising=False)
    # Nothing else drives agents here, whatever the machine that runs the tests has.
    monkeypatch.chdir(repo)
    for name in (*sessions.HOSTS, "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS"):
        monkeypatch.delenv(name, raising=False)
    # Stands in for session-harvest's clean-up, which would ask the real machine who runs on it.
    stand_in = tmp_path / "leftovers.py"
    stand_in.write_text("import sys\nprint('cleaned:', *sys.argv[1:])\n", encoding="utf-8")
    monkeypatch.setattr(sessions, "LEFTOVERS", stand_in)
    monkeypatch.setattr(sessions, "CLOSING", tmp_path / "closing.py")  # not installed, unless a test writes one
    monkeypatch.setattr(sessions, "CROWLEY", tmp_path / "crowley.py")  # the same
    monkeypatch.setattr(sessions, "HARVEST", tmp_path / "session-harvest.md")  # the same
    return Machine(repo, tmp_path / "claude" / "projects" / "app")


def act(machine: Machine, *words: str) -> int:
    args = sessions.build_parser().parse_args(words)
    if args.command in ("start", "handover", "close", "reopen", "fresh"):
        return args.act(args, machine, lambda _seconds: None)
    return args.act(args, machine)


def begin(machine: Machine, *more: str) -> Path:
    where = ("--folder", str(machine.repo), "--model", "sonnet", "--effort", "medium", "--task", "do it")
    assert act(machine, "start", "job", *where, "--worktree", *more) == 0
    return machine.repo / ".claude" / "worktrees" / "job"


def test_a_session_starts_in_its_repository_space_with_the_model_it_was_given(machine: Machine):
    begin(machine)

    [command] = machine.started
    assert {"--bg", "--outlive-parent"} <= set(command)
    assert "herdr.space=sp1" in command
    assert (option(command, "--model"), option(command, "--effort")) == ("sonnet", "medium")
    assert command[-1].startswith("do it\n")
    assert '"the driver" started you' in command[-1]
    assert "do not use AskUserQuestion" in command[-1]
    assert "ask --here" in command[-1]
    assert "LEFT: nothing" in command[-1]
    assert "Send that last message to it with SendMessage as well" in command[-1]
    assert sessions.SAVE_WORDS in command[-1]
    assert "wait --own" not in command[-1]


@pytest.mark.parametrize(
    ("words", "shown"),
    [
        pytest.param(("--title", "Decision  ledger design"), "Decision ledger design", id="given"),
        pytest.param((), "job", id="its-name"),
    ],
)
def test_its_tab_shows_a_title_and_again_after_reopening(machine: Machine, words: tuple[str, ...], shown: str):
    begin(machine, *words)
    act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")
    act(machine, "reopen", "job")

    tabs = [next(w for w in command if w.startswith("herdr.tab=")).partition("=")[2] for command in machine.started]
    assert machine.opened == [["herdr-app", "do", "tab.rename", "--id", tab, "--name", shown] for tab in tabs]


def test_a_name_becomes_words_and_a_long_title_is_refused():
    assert sessions.title_of(None, "tab-takes_title") == "tab takes title"
    with pytest.raises(sessions.Refused, match="at most 24 characters; this one has 25"):
        sessions.title_of("x" * 25, "job")


@pytest.mark.parametrize("title", [None, "A title from when forty-eight were allowed"])
def test_an_older_session_with_a_longer_title_can_still_be_shown(title: str | None):
    asked: list[Sequence[str]] = []
    name = "a-name-from-before-the-shorter-limit"

    def window(command: Sequence[str]) -> str:
        asked.append(command)
        return "{}"

    sessions.name_tab(window, {"tab": "job-1", "name": name, "title": title}, lambda _seconds: None)

    assert asked[0][-1] == (title or "a name from before the shorter limit")


def test_a_tab_that_cannot_be_named_does_not_stop_the_start(capsys: pytest.CaptureFixture[str]):
    def no_window(_command: Sequence[str]) -> str:
        raise sessions.Unavailable("no window is open")

    sessions.name_tab(no_window, {"tab": "job-1", "name": "job"}, lambda _seconds: None)

    assert "the tab has no title: no window is open" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("model", "effort", "why"),
    [
        pytest.param("claude-opus-5-6", "medium", None, id="opus-without-a-reason"),
        pytest.param("sonnet", "high", "it is hard", id="not-worth-its-price"),
        pytest.param("opus", "max", "it is hard", id="above-the-cap"),
        pytest.param("default", "medium", "it is hard", id="unknown-model"),
    ],
)
def test_only_the_listed_choices_start_and_opus_says_why(machine: Machine, model: str, effort: str, why: str | None):
    words = ["start", "job", "--folder", str(machine.repo), "--model", model, "--effort", effort, "--task", "x"]

    with pytest.raises(sessions.Refused):
        act(machine, *words, *(["--why", why] if why else []))

    assert machine.started == []


def test_a_choice_the_user_named_starts_but_never_max(machine: Machine):
    words = ["start", "job", "--folder", str(machine.repo), "--model", "sonnet", "--task", "x", "--user-choice"]

    with pytest.raises(sessions.Refused, match="never above xhigh"):
        act(machine, *words, "--effort", "max")

    assert act(machine, *words, "--effort", "high") == 0
    assert sessions.records()[0]["why"] == "the user named it"


def test_the_verdict_on_the_choice_is_kept(machine: Machine, capsys: pytest.CaptureFixture[str]):
    begin(machine)
    act(
        machine,
        "close",
        "job",
        "--read",
        "bbbbbbbb",
        "--verdict",
        "fell-short",
        "--note",
        "missed two callers",
        "--nothing-left",
    )

    act(machine, "list", "--all")

    assert "sonnet/medium  app  fell-short" in capsys.readouterr().out
    assert sessions.records()[0]["note"] == "missed two callers"


def of_kind(machine: Machine, name: str, *words: str) -> int:
    return act(machine, "start", name, "--folder", str(machine.repo), "--task", "x", *words)


def falls_short(machine: Machine, name: str) -> None:
    act(machine, "close", name, "--read", "bbbbbbbb", "--verdict", "fell-short", "--nothing-left")


def on(command: Sequence[str]) -> tuple[str, str]:
    return option(command, "--model"), option(command, "--effort")


@pytest.mark.parametrize(
    ("kind", "choice"),
    [("look-up", ("haiku", "medium")), ("judge", ("opus", "medium")), ("build", ("sonnet", "medium"))],
)
def test_the_kind_of_work_picks_model_and_effort_and_is_kept(
    machine: Machine, capsys: pytest.CaptureFixture[str], kind: str, choice: tuple[str, str]
):
    of_kind(machine, "job", "--kind", kind)
    falls_short(machine, "job")
    machine.say("driver", "assistant", "dddddddd")

    act(machine, "usage")

    assert on(machine.started[0]) == choice
    assert f"1  {kind}: fell-short" in capsys.readouterr().out


def test_again_takes_the_choice_above_what_fell_short_and_twice_short_asks_the_user(machine: Machine):
    of_kind(machine, "job", "--kind", "judge")
    with pytest.raises(sessions.Refused, match="close` it with --verdict fell-short"):
        of_kind(machine, "job-2", "--again", "job")
    falls_short(machine, "job")

    of_kind(machine, "job-2", "--again", "job")

    assert on(machine.started[1]) == ("opus", "xhigh")
    second = sessions.pick("job-2", "open")
    assert (second["kind"], second["why"]) == ("judge", "again: job fell short on opus on medium")
    falls_short(machine, "job-2")
    with pytest.raises(sessions.Refused, match="second try at this job: ask the user"):
        of_kind(machine, "job-3", "--again", "job-2")
    assert of_kind(machine, "job-3", "--again", "job-2", "--model", "opus", "--effort", "xhigh", "--user-choice") == 0


@pytest.mark.parametrize(
    ("words", "why"),
    [
        pytest.param((), "say what kind of work it is", id="nothing-said"),
        pytest.param(("--model", "sonnet"), "go together", id="model-alone"),
        pytest.param(("--kind", "build", "--model", "opus", "--effort", "medium"), "--user-choice", id="both"),
        pytest.param(("--model", "opus", "--effort", "xhigh", "--why", "hard"), "never a first pick", id="top"),
        pytest.param(("--again", "nobody"), "no session named nobody", id="again-unknown"),
    ],
)
def test_a_start_that_does_not_say_its_choice_well_is_refused(machine: Machine, words: tuple[str, ...], why: str):
    with pytest.raises(sessions.Refused, match=why):
        of_kind(machine, "job", *words)

    assert machine.started == []


def test_start_help_asks_the_questions_in_their_order(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit):
        sessions.build_parser().parse_args(["start", "--help"])

    out = capsys.readouterr().out
    assert out.index("--kind look-up") < out.index("--kind judge") < out.index("--kind build")
    assert "never a first pick" in out


def keeper(machine: Machine, *more: str) -> str:
    """Opens the keeper of the repository and returns its session id."""
    assert act(machine, "start", "app", "--keeper", "--folder", str(machine.repo), *more) == 0
    return str(machine.terminals[f"t{len(machine.started)}"]["session"])


def test_a_keeper_sits_in_the_main_folder_on_sonnet_and_is_told_what_it_is(machine: Machine):
    keeper(machine)

    [command] = machine.started
    assert on(command) == ("sonnet", "medium")
    assert Path(option(command, "--cwd")) == machine.repo
    assert command[-1].startswith("You are the keeper of this repository")
    assert "Nothing is ordered yet" in command[-1]
    assert "started you" not in command[-1]
    record = sessions.pick("app", "open")
    assert (record["counter"], record["worktree"], record["kind"], record["title"]) == (True, None, "build", "app")


def test_asked_for_from_a_worktree_the_keeper_still_sits_in_the_main_folder(machine: Machine):
    tree = begin(machine)

    act(machine, "start", "app", "--keeper", "--folder", str(tree), "--task", "release it")

    assert Path(option(machine.started[-1], "--cwd")) == machine.repo
    assert "release it" in machine.started[-1][-1]


@pytest.mark.parametrize(
    ("words", "why"),
    [
        pytest.param(("--worktree",), "main folder", id="worktree"),
        pytest.param(("--kind", "judge"), "stays so", id="another-kind"),
        pytest.param(("--model", "opus", "--effort", "medium", "--why", "x"), "stays so", id="model"),
    ],
)
def test_a_keeper_is_refused_in_a_worktree_or_on_another_model(machine: Machine, words: tuple[str, ...], why: str):
    with pytest.raises(sessions.Refused, match=why):
        keeper(machine, *words)

    assert machine.started == []


def test_the_old_word_still_starts_a_keeper_and_its_tab_has_the_key(machine: Machine):
    where = ("--folder", str(machine.repo))
    assert act(machine, "start", "app", "--counter", *where) == 0

    assert sessions.pick("app", "open")["counter"] is True
    assert sessions.KEEPER_SIGN == "\U0001f5dd\ufe0f"


def test_a_repository_with_no_space_gets_one_named_after_it_not_after_the_worktree(machine: Machine):
    machine.spaces = []

    begin(machine)

    [space] = machine.spaces
    assert (space["name"], space["folder"]) == ("app", str(machine.repo))
    assert [str(tab["id"]).startswith("job-") for tab in tabs_of(space)] == [True]  # its own first tab is gone


def test_two_repositories_of_one_name_are_told_apart_by_their_parent(machine: Machine):
    elsewhere = str(machine.repo.parent / "other" / "app")
    machine.spaces = [{"id": "sp1", "name": "app", "folder": elsewhere, "machine": None, "tabs": []}]

    begin(machine)

    assert machine.spaces[-1]["name"] == f"app ({machine.repo.parent.name})"


def test_a_keeper_with_a_crew_is_the_foreman_and_a_keeper_again_without(machine: Machine):
    session = keeper(machine)
    begin_from_the_seat = ("--folder", str(machine.repo), "--kind", "build", "--task", "x", "--worktree")
    machine.say("driver", "assistant", "dddddddd")
    record = sessions.pick("app", "open")
    sessions.save({**record, "session": "driver"})
    (sessions.state_folder() / f"{session}.json").unlink()

    act(machine, "start", "job", *begin_from_the_seat)
    crewed = sessions.pick("app", "open")
    sessions.name_tab(machine, crewed, lambda _seconds: None)
    with_crew = machine.opened[-1][-1]
    act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")

    assert with_crew == sessions.FOREMAN_TITLE
    assert machine.opened[-1][-1] == f"{sessions.KEEPER_SIGN} app"


def test_a_record_from_when_a_keeper_was_a_counter_says_keeper_now(machine: Machine):
    keeper(machine)
    record = sessions.pick("app", "open")
    sessions.save({**record, "title": "Counter", "kept_for": "it is the counter"})

    again = sessions.pick("app", "open")

    assert (again["title"], again["kept_for"]) == ("app", sessions.SEAT)


def test_a_repository_has_one_keeper(machine: Machine):
    keeper(machine)

    with pytest.raises(sessions.Refused, match="app is this repository's keeper already"):
        act(machine, "start", "app-2", "--keeper", "--folder", str(machine.repo))


def test_nothing_that_closes_what_is_done_closes_a_keeper(
    machine: Machine, another: Callable[[], None], capsys: pytest.CaptureFixture[str]
):
    keeper(machine)
    ends_with(machine, "delivered\n\nLEFT: nothing")
    rests(machine, 3 * 24 * 3600, seen=True)

    assert act(machine, "finish") == 0
    assert "stays: app, a keeper" in capsys.readouterr().out
    another()
    act(machine, "tidy")

    assert "nothing to tidy" in capsys.readouterr().out
    assert "t1" in machine.terminals


def test_wait_names_a_keeper_for_a_question_and_not_for_a_delivery(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    session = keeper(machine)
    ends_with(machine, "delivered\n\nLEFT: nothing")
    last_word(machine, 30)
    queued = {"type": "queued_command", "origin": {"kind": "human"}, "prompt": "a walk-in"}
    machine.say(session, "attachment", "dddddddd", attachment=queued)
    capsys.readouterr()

    assert watched(machine, "--hours", "0.1")[0] == 1
    assert "walk-in" not in capsys.readouterr().out
    machine.say(session, "assistant", "eeeeeeee", text="Shall I publish 1.2?")
    last_word(machine, 30)

    assert watched(machine, "--hours", "0.1")[0] == 0
    assert "SESSION: app: asks" in capsys.readouterr().out


def test_room_and_list_show_a_keeper_which_takes_a_place_only_at_work(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    session = keeper(machine)

    at_rest = room(machine, capsys)[1]
    act(machine, "list")
    listed = capsys.readouterr().out
    machine.running[session] |= {"status": "busy", "name": "app"}
    at_work = room(machine, capsys)[1]

    assert "keepers: app (at rest)" in at_rest
    assert "0 of 4 for this session" in at_rest
    assert "app  sonnet/medium  app  keeper  idle, at rest" in listed
    assert "keeps it open" not in listed
    assert "the keeper app" in at_work
    assert "1 of 4 for this session" in at_work


def test_a_keeper_closes_with_the_users_word_even_under_another_driver(machine: Machine, another: Callable[[], None]):
    keeper(machine)
    another()
    words = ("close", "app", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")

    with pytest.raises(sessions.Refused, match="it is the keeper, which stays"):
        act(machine, *words)

    assert act(machine, *words, "--user-asked") == 0
    assert "t1" not in machine.terminals


def test_a_keeper_starts_sessions_while_its_starter_runs(machine: Machine, monkeypatch: pytest.MonkeyPatch):
    session = keeper(machine)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", session)

    assert of_kind(machine, "second-writer", "--kind", "build", "--worktree") == 0


def test_a_keeper_whose_process_is_gone_comes_back_with_reopen(machine: Machine):
    session = keeper(machine)
    machine.running.pop(session)
    del machine.terminals["t1"]

    act(machine, "reopen", "app")

    assert option(machine.started[-1], "--resume") == session
    assert sessions.pick("app", "open")["counter"] is True


def test_an_open_session_in_the_main_folder_can_be_made_the_keeper(machine: Machine):
    of_kind(machine, "app", "--kind", "build")

    assert act(machine, "seat", "app") == 0

    record = sessions.pick("app", "open")
    assert (record["counter"], record["kept_for"]) == (True, sessions.SEAT)
    begin(machine)
    with pytest.raises(sessions.Refused, match="works in a worktree"):
        act(machine, "seat", "job")


def test_a_keepers_tab_wears_a_bell_that_the_title_does_not_pay_for(machine: Machine):
    keeper(machine, "--title", "x" * 24)

    assert machine.opened[-1][-1] == f"{sessions.KEEPER_SIGN} {'x' * 24}"


def test_the_head_office_wears_its_sign_and_passes_it_to_who_follows(
    machine: Machine, plan: Path, monkeypatch: pytest.MonkeyPatch
):
    machine.spaces[0]["tabs"] = [{"id": "main-tab", "terminals": [{"terminal": "t0", "pane": "p0"}]}]
    with pytest.raises(sessions.Refused, match="no tab"):
        act(machine, "head-office")
    monkeypatch.setenv("HC_TERMINAL_ID", "t0")

    act(machine, "head-office")
    hand_over(machine, plan, "--succeed")

    named = [(command[command.index("--id") + 1], command[-1]) for command in machine.opened]
    assert named[0] == ("main-tab", sessions.OFFICE_TITLE)
    assert [title for _, title in named[-2:]] == ["heir", sessions.OFFICE_TITLE]


def noted(machine: Machine, text: str = "- [ ] next") -> Path:
    plan = machine.repo / "notes.md"
    plan.write_text(text, encoding="utf-8")
    git(machine.repo, "add", "notes.md")
    git(machine.repo, "commit", "-q", "-m", "notes")
    return plan


def test_fresh_puts_a_new_conversation_beside_the_old_and_then_ends_the_old(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    old = keeper(machine)
    plan = noted(machine)

    assert act(machine, "fresh", "app", "--plan", str(plan)) == 0

    first, second = machine.started
    tab = [next(w for w in command if w.startswith("herdr.tab=")) for command in (first, second)]
    assert tab[0] == tab[1]
    assert option(second, "--name") != "app"  # the terminal's, while the old one lives
    assert on(second[second.index("claude") :]) == ("sonnet", "medium")
    assert option(second[second.index("claude") :], "--name") == "app"
    assert f"Your notes are in {sessions.said_path(plan.resolve())}" in second[-1]
    assert list(machine.terminals) == ["t2"]
    assert sessions.pick("app", "open")["session"] != old
    assert sessions.pick(old, "closed")["left"] == "a new conversation took its seat"
    assert "read back from its transcript: sonnet on medium" in capsys.readouterr().out


def is_working(machine: Machine, session: str) -> None:
    machine.running[session]["status"] = "busy"


def runs_a_command(machine: Machine, session: str) -> None:
    content = [{"type": "tool_use", "id": "c1", "name": "PowerShell", "input": {"command": "inv test"}}]
    machine.say(session, "assistant", "cccccccc", message={"content": content})
    result = {"content": [{"type": "tool_result", "tool_use_id": "c1"}]}
    machine.say(session, "user", "dddddddd", message=result, toolUseResult={"backgroundTaskId": "b1"})


def asks_the_user(machine: Machine, session: str) -> None:
    machine.say(session, "assistant", "cccccccc", text="Shall I publish it?")


def is_watched(machine: Machine, _session: str) -> None:
    looked_at(machine, Path())


def left_a_file(machine: Machine, _session: str) -> None:
    (machine.repo / "half.txt").write_text("x", encoding="utf-8")


def has_a_session_open(machine: Machine, session: str) -> None:
    where = ("--folder", str(machine.repo), "--kind", "build", "--task", "x")
    with pytest.MonkeyPatch.context() as patched:
        patched.setenv("CLAUDE_CODE_SESSION_ID", session)
        act(machine, "start", "helper", *where)


def was_typed_to(machine: Machine, session: str) -> None:
    queued = {"type": "queued_command", "origin": {"kind": "human"}, "prompt": "one thing"}
    machine.say(session, "attachment", "dddddddd", attachment=queued)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (is_working, "it is working"),
        (runs_a_command, "background commands of its own"),
        (asks_the_user, "asks the user something"),
        (is_watched, "looking at it"),
        (left_a_file, "main folder is not clean"),
        (has_a_session_open, "close what it started first: helper"),
        (was_typed_to, "typed into it"),
    ],
)
def test_fresh_is_refused_while_the_conversation_has_something_at_hand(
    machine: Machine, change: Callable[[Machine, str], None], reason: str
):
    session = keeper(machine)
    plan = noted(machine)
    change(machine, session)
    before = len(machine.started)

    with pytest.raises(sessions.Refused, match=reason):
        act(machine, "fresh", "app", "--plan", str(plan))

    assert len(machine.started) == before
    assert "t1" in machine.terminals


def test_fresh_wants_notes_that_are_committed_and_name_a_next_step(machine: Machine):
    keeper(machine)
    with pytest.raises(sessions.Refused, match="no plan of its is known"):
        act(machine, "fresh", "app")
    plan = noted(machine, "all done")
    with pytest.raises(sessions.Refused, match="names no next step"):
        act(machine, "fresh", "app", "--plan", str(plan))
    outside = machine.repo.parent / "loose.md"
    outside.write_text("- [ ] x", encoding="utf-8")
    with pytest.raises(sessions.Refused, match="no git repository"):
        act(machine, "fresh", "app", "--plan", str(outside))

    assert act(machine, "fresh", "app", "--plan", str(plan), "--nothing-open") == 0


def test_fresh_is_for_a_keeper_and_not_for_itself(machine: Machine, monkeypatch: pytest.MonkeyPatch):
    begin(machine)
    with pytest.raises(sessions.Refused, match="no keeper"):
        act(machine, "fresh", "job")
    session = keeper(machine)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", session)
    with pytest.raises(sessions.Refused, match="cannot end itself"):
        act(machine, "fresh", "app")


@pytest.mark.parametrize(
    ("silent", "answers_as", "why"),
    [
        pytest.param(True, None, "has not answered", id="never-answers"),
        pytest.param(False, "claude-opus-5-6", "was asked for", id="another-model"),
    ],
)
def test_a_new_conversation_that_does_not_come_up_as_asked_leaves_the_old_one_sitting(
    machine: Machine, silent: bool, answers_as: str | None, why: str
):
    session = keeper(machine)
    machine.silent, machine.answers_as = silent, answers_as

    with pytest.raises(sessions.Refused, match=why) as refusal:
        act(machine, "fresh", "app", "--nothing-open")

    assert "old conversation still sits" in refusal.value.args[-1]
    assert list(machine.terminals) == ["t1"]
    assert sessions.pick("app", "open")["session"] == session


def test_fresh_fills_a_seat_whose_conversation_is_gone(machine: Machine):
    session = keeper(machine)
    machine.running.pop(session)
    del machine.terminals["t1"]

    assert act(machine, "fresh", "app") == 0

    assert sessions.pick("app", "open")["session"] != session


def test_the_keeper_of_the_plans_store_is_the_head_office_and_reaches_only_the_plans(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("PLANS_HOME", str(machine.repo))  # any repository can stand for the store

    session = keeper(machine)

    record = sessions.pick("app", "open")
    assert record["office"]
    assert sessions.office_file(session).is_file()
    command = machine.started[-1]
    assert command[-1].startswith("You are the head office")
    held = json.loads(Path(option(command, "--settings")).read_text(encoding="utf-8"))["permissions"]
    assert held == {"blockWritesOutsideWorkingDirectories": True, "additionalDirectories": []}
    assert ["herdr-app", "do", "tab.rename", "--id", record["tab"], "--name", sessions.OFFICE_TITLE] in machine.opened

    assert act(machine, "fresh", "app", "--nothing-open") == 0
    assert sessions.office_file(sessions.pick("app", "open")["session"]).is_file()


def test_who_works_in_a_repository_is_listed_with_for_whom_and_on_which_plan(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    keeper(machine)
    plan = noted(machine)
    where = ("--folder", str(machine.repo), "--worktree", "--kind", "build", "--task", "x")
    assert act(machine, "start", "job", *where) == 0
    worker = sessions.pick("job", "open")["session"]
    sessions.write(sessions.state_folder("plan") / f"{worker}.json", {"plan": str(plan)})
    capsys.readouterr()

    assert act(machine, "list", "--folder", str(machine.repo)) == 0

    seat, job = capsys.readouterr().out.strip().splitlines()
    assert seat.startswith("app  keeper")
    assert "for whoever walks in" in seat
    assert "on worktree-job" in job
    assert f"plan: {plan}" in job
    assert '"app", does every merge' in machine.started[-1][-1]


def kept_lines() -> list[sessions.Record]:
    path = sessions.state_folder("jobs") / "jobs.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def end_job(machine: Machine, *more: str) -> int:
    return act(machine, "close", "job", "--read", "99999999", "--verdict", "enough", "--nothing-left", *more)


def test_closing_a_job_keeps_one_line_of_it_and_review_reads_the_lines(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    of_kind(machine, "job", "--kind", "build", "--worktree")
    session = sessions.pick("job", "open")["session"]
    sent = [{"type": "tool_use", "id": "s1", "name": "SendMessage", "input": {"to": "x"}}]
    machine.say(session, "assistant", "cccccccc", message={"content": sent}, timestamp="2026-01-01T10:00:00+00:00")
    peer = {"type": "queued_command", "origin": {"kind": "peer"}, "prompt": "again"}
    machine.say(session, "attachment", "dddddddd", attachment=peer)
    ask = [{"type": "tool_use", "id": "q1", "name": "AskUserQuestion", "input": {}}]
    machine.say(session, "assistant", "eeeeeeee", message={"content": ask}, timestamp="2026-01-01T10:00:00+00:00")
    result = {"content": [{"type": "tool_result", "tool_use_id": "q1"}]}
    machine.say(session, "user", "ffffffff", message=result, timestamp="2026-01-01T11:00:00+00:00")
    machine.say(session, "assistant", "99999999", text="done\n\nLEFT: nothing")

    assert end_job(machine, "--technical", "1") == 0

    [row] = kept_lines()
    assert (row["at"], row["kind"], row["model"], row["verdict"]) == ("worktree", "build", "sonnet", "enough")
    assert (row["sent_back"], row["relays"], row["approvals"], row["technical"]) == (1, 2, 1, 1)
    assert row["waited"]["user"] == 3600
    assert not row["filled"]
    capsys.readouterr()

    assert act(machine, "review", "--since", "2000-01-01") == 0

    page = capsys.readouterr().out
    assert "1 jobs since 2000-01-01" in page
    assert "1.0 h for user: job (app)" in page
    assert "build: 1 judged" in page
    assert "too few to say anything" in page


def test_review_fills_in_the_jobs_closed_before_lines_were_kept(machine: Machine, capsys: pytest.CaptureFixture[str]):
    begin(machine)
    machine.say(sessions.pick("job", "open")["session"], "assistant", "99999999", text="done\n\nLEFT: nothing")
    assert end_job(machine) == 0
    (sessions.state_folder("jobs") / "jobs.jsonl").unlink()
    capsys.readouterr()

    assert act(machine, "review", "--since", "2000-01-01") == 0
    assert "1 of them filled in" in capsys.readouterr().out
    assert [row["filled"] for row in kept_lines()] == [True]


def test_a_start_refused_for_room_is_counted_as_waiting_for_a_place(machine: Machine):
    sessions.write(sessions.state_folder("place") / "job.json", {"since": sessions.time.time() - 600})
    begin(machine)
    assert 590 < sessions.pick("job", "open")["waited_place"] < 700


def test_a_kind_that_often_fell_short_is_proposed_one_choice_up():
    row = {"verdict": "fell-short", "kind": "build", "ordered": "2026-01-02", "approvals": 0, "at": "worktree"}
    rows = [row | {"session": str(n), "name": "j", "repo": "app", "folder": "x"} for n in range(5)]
    page = sessions.jobs.page(rows, "2026-01-01", lambda _folder: None)
    assert "move build one choice up: 5 of 5 fell-short (agreed rule)" in page


def test_closing_takes_the_tab_the_worktree_and_the_branch(machine: Machine):
    tree = begin(machine)
    (tree / ".venv").mkdir()  # made again by a setup command, so it does not count as work
    (tree / ".venv" / "x").write_text("x", encoding="utf-8")

    assert act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left") == 0

    assert machine.terminals == {}
    assert list(machine.running) == ["driver"]
    assert not tree.exists()
    assert git(machine.repo, "branch", "--list", "worktree-job") == ""


def working(machine: Machine, _tree: Path) -> None:
    machine.terminals["t1"]["status"] = {"state": "working"}


def said_more(machine: Machine, _tree: Path) -> None:
    machine.say(str(machine.terminals["t1"]["session"]), "assistant", "cccccccc", text="one more thing")


def person_typed(machine: Machine, _tree: Path) -> None:
    queued = {"type": "queued_command", "origin": {"kind": "human"}}
    machine.say(str(machine.terminals["t1"]["session"]), "attachment", "dddddddd", attachment=queued)


def pinned(machine: Machine, _tree: Path) -> None:
    machine.terminals["t1"]["labels"] = {"worker": machine.terminals["t1"]["session"], "herdr.pinned": "1"}


def looked_at(machine: Machine, _tree: Path) -> None:
    machine.focused = "pane-1"
    machine.spaces[0]["tabs"] = [{"terminals": [{"terminal": "t1", "pane": "pane-1"}]}]


def has_a_child(machine: Machine, _tree: Path) -> None:
    machine.terminals["t9"] = {"address": "t9", "parent": "t1", "state": "live"}


def uncommitted(_machine: Machine, tree: Path) -> None:
    (tree / "new.txt").write_text("x", encoding="utf-8")


def only_copy_ignored(_machine: Machine, tree: Path) -> None:
    (tree / ".env").write_text("x", encoding="utf-8")


def unpushed(_machine: Machine, tree: Path) -> None:
    uncommitted(_machine, tree)
    git(tree, "add", ".")
    git(tree, "commit", "-q", "-m", "work")


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (working, "not at rest"),
        (said_more, "said more"),
        (person_typed, "typed into it"),
        (pinned, "pinned"),
        (looked_at, "looking at it"),
        (has_a_child, "still open"),
        (uncommitted, "uncommitted"),
        (only_copy_ignored, r"ignored files.*\.env"),
        (unpushed, "not pushed"),
    ],
)
def test_a_session_somebody_still_needs_is_left_as_it_is(
    machine: Machine, change: Callable[[Machine, Path], None], reason: str
):
    tree = begin(machine)
    change(machine, tree)

    with pytest.raises(sessions.Refused) as refusal:
        act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")

    [only] = refusal.value.args
    assert sessions.re.search(reason, only)
    assert "t1" in machine.terminals
    assert tree.exists()


def test_ignored_files_that_are_copies_or_can_be_made_again_do_not_keep_a_worktree(machine: Machine):
    (machine.repo / ".gitignore").write_text(".claude/\n.venv/\n.env\nsite/\nscratch/\n", encoding="utf-8")
    (machine.repo / ".worktree-rebuildable").write_text("site  # the docs build\n", encoding="utf-8")
    git(machine.repo, "add", ".")
    git(machine.repo, "commit", "-q", "-m", "name what is built")
    git(machine.repo, "push", "-q")
    tree = begin(machine)
    for top in (machine.repo, tree):
        (top / ".env").write_text("PORT=1", encoding="utf-8")
        (top / ".claude").mkdir(exist_ok=True)
        (top / ".claude" / "settings.local.json").write_text("{}", encoding="utf-8")
    (tree / "site").mkdir()
    (tree / "site" / "index.html").write_text("built", encoding="utf-8")
    (tree / "scratch").mkdir()
    (tree / "scratch" / "notes.md").write_text("mine", encoding="utf-8")
    (tree / ".claude" / "settings.local.json").write_text("[]", encoding="utf-8")  # as long, and changed

    with pytest.raises(sessions.Refused) as refusal:
        act(machine, *CLOSE)
    [only] = refusal.value.args
    assert ": .claude/settings.local.json, scratch/notes.md. Look" in only

    (tree / ".claude" / "settings.local.json").write_text("{}", encoding="utf-8")
    (tree / "scratch" / "notes.md").unlink()
    assert act(machine, *CLOSE) == 0
    assert not tree.exists()


def test_what_an_agent_names_on_its_own_branch_does_not_count(machine: Machine):
    tree = begin(machine)
    (tree / ".worktree-rebuildable").write_text(".env\n", encoding="utf-8")
    git(tree, "add", ".")
    git(tree, "commit", "-q", "-m", "let me")
    git(tree, "push", "-q", "origin", "HEAD:side")
    (tree / ".env").write_text("KEY=1", encoding="utf-8")

    with pytest.raises(sessions.Refused, match=r"ignored files.*\.env"):
        act(machine, *CLOSE)


def test_closing_needs_the_mark_of_the_reply_that_was_read(machine: Machine, capsys: pytest.CaptureFixture[str]):
    begin(machine)
    with pytest.raises(sessions.Refused, match="which reply you read"):
        act(machine, "close", "job", "--verdict", "enough", "--nothing-left")

    act(machine, "read", "job")

    out = capsys.readouterr().out
    assert "all done" in out
    assert "read mark: bbbbbbbb" in out


def test_work_that_was_squash_merged_is_not_the_only_copy(machine: Machine):
    tree = begin(machine)
    unpushed(machine, tree)
    git(machine.repo, "merge", "-q", "--squash", "worktree-job")
    git(machine.repo, "commit", "-q", "-m", "work (#1)")
    git(machine.repo, "push", "-q")

    assert act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left") == 0
    assert not tree.exists()


@pytest.mark.parametrize(
    ("merged_at", "head", "closes"),
    [("2026-12-26T00:20:23Z", None, True), (None, None, False), ("2026-12-26T00:20:23Z", "another", False)],
    ids=["merged", "still-open", "merged-before-the-last-commit"],
)
def test_a_squash_merge_that_others_built_on_is_known_from_the_host(
    machine: Machine, merged_at: str | None, head: str | None, closes: bool
):
    tree = begin(machine)
    unpushed(machine, tree)  # adds new.txt
    (machine.repo / "new.txt").write_text("y", encoding="utf-8")  # what it became after the squash
    git(machine.repo, "add", ".")
    git(machine.repo, "commit", "-q", "-m", "work (#1), and more")
    git(machine.repo, "push", "-q")
    tip = git(tree, "rev-parse", "HEAD").strip()
    asked: list[Sequence[str]] = []

    def with_host(command: Sequence[str]) -> str:
        if command[0] == "gh":
            asked.append(command)
            return json.dumps([{"merged_at": merged_at, "head": {"sha": head or tip}}])
        if list(command[3:]) == ["remote", "get-url", "origin"]:
            return "git@github.com-work:acme/app.git\n"
        return machine(command)

    args = sessions.build_parser().parse_args(CLOSE)
    if closes:
        assert args.act(args, with_host, lambda _seconds: None) == 0
        assert not tree.exists()
        assert git(machine.repo, "branch", "--list", "worktree-job") == ""
    else:
        with pytest.raises(sessions.Refused, match="not pushed"):
            args.act(args, with_host, lambda _seconds: None)
    assert list(asked[0][1:]) == ["api", "--hostname", "github.com", f"repos/acme/app/commits/{tip}/pulls"]


@pytest.mark.parametrize("told_at", ["start", "close"])
def test_work_only_its_own_clone_holds_keeps_a_session_open(machine: Machine, tmp_path: Path, told_at: str):
    clone = tmp_path / "clone"
    git(machine.repo, "clone", "-q", str(tmp_path / "remote.git"), str(clone))
    begin(machine, *(("--clone", str(clone)) if told_at == "start" else ()))
    git(clone, "checkout", "-q", "-b", "side")
    unpushed(machine, clone)
    git(clone, "checkout", "-q", "main")  # the work is on a branch that is not checked out
    words = ["close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left"]
    words += ["--clone", str(clone)] if told_at == "close" else []

    with pytest.raises(sessions.Refused, match="not pushed"):
        act(machine, *words)

    git(clone, "push", "-q", "origin", "side")
    assert act(machine, *words) == 0
    assert clone.exists()


def test_a_terminal_address_used_again_is_not_killed(machine: Machine):
    begin(machine)
    machine.running.pop(str(machine.terminals["t1"]["session"]))
    machine.terminals["t1"] = {"address": "t1", "labels": {}, "state": "live"}  # Herdr gave it to something else

    assert act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left") == 0
    assert "t1" in machine.terminals


CLOSE = ("close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")


def test_closing_and_finishing_clear_away_what_agents_left(machine: Machine, capsys: pytest.CaptureFixture[str]):
    begin(machine)
    line = f"cleaned: --clean-up --repo {machine.repo}"
    assert act(machine, *CLOSE) == 0
    assert capsys.readouterr().out.splitlines()[-1] == line
    assert act(machine, "finish") == 0
    assert capsys.readouterr().out.splitlines()[-1] == line


@pytest.mark.parametrize(
    ("script", "said"),
    [
        (None, "not looked for old worktrees"),
        ("raise SystemExit('no git here')", "cleaning up old worktrees failed: no git here"),
        ("import time; time.sleep(60)", "cleaning up old worktrees did not finish"),
    ],
    ids=["not-installed", "fails", "hangs"],
)
def test_a_clean_up_that_goes_wrong_is_said_and_changes_nothing(
    machine: Machine,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    script: str | None,
    said: str,
):
    begin(machine)
    monkeypatch.setattr(sessions, "LEFTOVERS_SECONDS", 3)
    if script is None:
        sessions.LEFTOVERS.unlink()
    else:
        sessions.LEFTOVERS.write_text(script, encoding="utf-8")
    assert act(machine, *CLOSE) == 0
    assert said in capsys.readouterr().out
    assert sessions.pick("job", "closed")["verdict"] == "enough"


def test_another_running_sessions_worker_is_not_ours_to_close(machine: Machine, monkeypatch: pytest.MonkeyPatch):
    begin(machine)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "somebody-else")

    with pytest.raises(sessions.Refused, match="another session"):
        act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")


def test_a_closed_session_comes_back_with_its_conversation(machine: Machine):
    begin(machine)
    act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")

    assert act(machine, "reopen", "job") == 0

    first, again = machine.started
    assert option(again, "--resume") == option(first, "--session-id")
    assert "--worktree" not in again  # it is gone, so the conversation opens in the main checkout
    assert act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left") == 0


def test_the_list_says_what_keeps_a_session_open(machine: Machine, capsys: pytest.CaptureFixture[str]):
    pinned(machine, begin(machine))
    machine.background = [{"id": "abcdef12", "kind": "background", "pid": 3, "cwd": str(machine.repo)}]

    act(machine, "list")

    out = capsys.readouterr().out
    assert "job  sonnet/medium  app  idle" in out
    assert "keeps it open: the person pinned it" in out
    assert "without a tab: abcdef12" in out


@pytest.mark.parametrize(
    ("folder", "command"), [("app", "tab.new"), ("elsewhere", "space.new")], ids=["known-space", "new-space"]
)
def test_a_background_session_gets_a_tab_without_taking_the_view(machine: Machine, folder: str, command: str):
    cwd = machine.repo.parent / folder / ".claude" / "worktrees" / "x"
    machine.background = [{"id": "abcdef12", "kind": "background", "pid": 3, "cwd": str(cwd), "name": "bg"}]

    act(machine, "show")

    [opened] = machine.opened
    assert opened[2] == command
    assert option(opened, "--folder") == str(machine.repo.parent / folder)
    assert json.loads(option(opened, "--argv")) == ["claude", "attach", "abcdef12"]
    assert option(opened, "--focus") == "false"


@pytest.mark.parametrize(
    "argv",
    [["claude", "attach", "abcdef12"], ["pwsh.exe", "-Command", "& 'claude' 'attach' 'abcdef12'"]],
    ids=["direct", "through-powershell"],
)
def test_a_background_session_already_shown_is_not_opened_twice(machine: Machine, argv: list[str]):
    machine.background = [{"id": "abcdef12", "kind": "background", "pid": 3, "cwd": str(machine.repo)}]
    machine.terminals["t5"] = {"address": "t5", "argv": argv}

    act(machine, "show")

    assert machine.opened == []


def test_a_similar_folder_or_another_machine_is_not_the_same_space():
    app = {"id": "a", "folder": "C:/work/app", "machine": None}
    outer = {"id": "b", "folder": "C:/work", "machine": None}

    assert sessions.space_for("c:\\work\\app\\src", [app, outer]) == app
    assert sessions.space_for("C:/work/app-two", [app]) is None
    assert sessions.space_for("C:/work/app", [{**app, "machine": "server"}]) is None


def test_a_missing_program_exits_3_and_says_which(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setattr(sessions.shutil, "which", lambda _name: None)

    assert sessions.main(["show"]) == 3
    assert "claude is not installed" in capsys.readouterr().err


def test_closing_needs_a_word_on_what_is_left(machine: Machine):
    begin(machine)

    with pytest.raises(SystemExit) as stopped:
        act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough")

    assert stopped.value.code == 2
    assert "t1" in machine.terminals


def test_a_job_finishes_only_when_every_session_is_closed_or_left_to_the_user(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    where = ("--folder", str(machine.repo), "--model", "haiku", "--effort", "medium", "--task", "look")
    assert act(machine, "start", "other", *where) == 0

    with pytest.raises(sessions.Refused) as refusal:
        act(machine, "finish")
    assert [reason.split()[0] for reason in refusal.value.args] == ["job", "other"]

    item = "macOS is untested"
    assert act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--left", item) == 0
    with pytest.raises(sessions.Refused, match="say why"):
        act(machine, "finish", "--leave", "other")
    capsys.readouterr()
    assert act(machine, "finish", "--leave", "other=waits for an answer") == 0

    out = capsys.readouterr().out
    assert f"left by job: {item}" in out
    assert "open: other: waits for an answer" in out
    with pytest.raises(sessions.Refused, match="no unfinished job"):
        act(machine, "finish")


def test_the_tree_shows_who_started_whom_until_the_job_is_finished(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    driver = machine.running.pop("driver")  # one whose starter runs may start none
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", str(machine.terminals["t1"]["session"]))
    where = ("--folder", str(machine.repo), "--model", "haiku", "--effort", "medium", "--task", "look")
    act(machine, "start", "below", *where)
    machine.running["driver"] = driver
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "somebody-else")
    capsys.readouterr()

    act(machine, "tree")
    lines = capsys.readouterr().out.splitlines()
    assert [len(line) - len(line.lstrip()) for line in lines] == [0, 2, 4]
    assert [line.split("  ")[0] for line in map(str.strip, lines)] == ["the driver", "job", "below"]

    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", str(machine.terminals["t1"]["session"]))
    act(machine, "close", "below", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")
    act(machine, "finish")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "driver")
    act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")
    machine.running.pop("driver")  # the name comes from the record once the driver is gone
    capsys.readouterr()
    act(machine, "tree")
    assert capsys.readouterr().out.startswith("the driver  ended  driver\n  job  sonnet/medium  closed, enough")

    act(machine, "finish")
    capsys.readouterr()
    act(machine, "tree")
    assert capsys.readouterr().out == "no unfinished job\n"


def spent(session: str, dollars: float, model: str = "claude-opus-5-6") -> None:
    """The part of a status file that the ledger reads."""
    folder = sessions.status_folder()
    folder.mkdir(parents=True, exist_ok=True)
    said = {"cost": {"total_cost_usd": dollars}, "model": {"id": model}, "effort": {"level": "medium"}}
    (folder / f"{session}.json").write_text(json.dumps(said), encoding="utf-8")


def test_the_ledger_holds_finished_jobs_with_totals_by_model_and_one_line_a_session(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    where = ("--folder", str(machine.repo), "--task", "x", "--effort", "medium")
    act(machine, "start", "job", *where, "--model", "opus", "--why", "a design")
    spent("driver", 30, "claude-sonnet-5-6")
    spent(job_session(), 10)
    subagent(machine, {"model": "claude-haiku-5-5"})
    words = ("--verdict", "enough", "--note", "one try", "--left", "for the user: a name")
    act(machine, "close", "job", "--read", "bbbbbbbb", *words)
    act(machine, "finish")
    capsys.readouterr()

    act(machine, "tree", "--all")
    total, driver, subagents, job = capsys.readouterr().out.splitlines()

    assert total.startswith("shares by list price, which is no bill: sonnet 75%, opus 25%; the driving sessions")
    assert total.endswith("themselves 75%. $40.00 in all, known for 2 of 2 sessions")
    assert re.fullmatch(r"the driver  sonnet/medium  resting.*  driver  75%", driver)
    assert subagents == "  subagents: 1 haiku"
    assert re.fullmatch(r"  job  opus/medium  closed, enough  \d\d-\d\d  25%", job)

    act(machine, "tree", "--all", "--why", "--left")
    out = capsys.readouterr().out
    assert "    in app\n    why this model: a design\n    verdict: one try\n    left: for the user: a name\n" in out


def test_the_cost_of_a_reopened_session_holds_what_it_had_before(machine: Machine, capsys: pytest.CaptureFixture[str]):
    begin(machine)
    spent(job_session(), 6)
    spent("driver", 10)
    act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")
    act(machine, "reopen", "job")
    old = sessions.status_folder() / f"{job_session()}.json"
    sessions.os.utime(old, (old.stat().st_mtime - 60,) * 2)  # the new process has written nothing yet
    capsys.readouterr()

    act(machine, "tree")
    assert "$16.00 in all" in capsys.readouterr().out

    spent(job_session(), 4)  # it counts from zero again
    act(machine, "tree")
    assert "$20.00 in all" in capsys.readouterr().out


def test_one_reopened_before_its_cost_was_kept_says_that_it_is_only_part(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    spent(job_session(), 5)
    [record] = sessions.records()
    sessions.save({**record, "closed": sessions.now()})

    act(machine, "tree")

    assert "  5%" not in (out := capsys.readouterr().out)
    assert "100% since reopened" in out


def test_the_ledger_says_where_a_cost_is_unknown_and_since_leaves_out_what_is_older(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    spent("driver", 1)
    capsys.readouterr()

    act(machine, "tree", "--since", "2000-01-01")
    assert re.search(r"  job  sonnet/medium  open, .+  from \d\d-\d\d  cost unknown\n", capsys.readouterr().out)

    act(machine, "tree", "--since", "2999-01-01")
    assert capsys.readouterr().out == "no session was started since 2999-01-01\n"


def test_a_list_under_left_keeps_the_items_and_drops_their_sub_headings():
    reply = "Done.\n\nLEFT:\n**For you**\n- **To decide:** which shadow: plans/a.md\n\n### Later\nAlso:\n- 2 goldens\n"

    assert sessions.left_items(reply) == ["To decide: which shadow: plans/a.md", "2 goldens"]


def test_a_session_taken_from_a_driver_shows_who_followed_it(
    machine: Machine, another: Callable[[], None], capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    another()
    act(machine, "adopt", "job")
    capsys.readouterr()

    act(machine, "tree")

    assert "followed by " in capsys.readouterr().out


def test_an_opus_start_and_room_say_what_opus_took_and_how_sonnet_did(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")
    spent("driver", 3)
    spent("another", 1, "claude-sonnet-5-6")
    said = "models: opus had 75% of what the sessions of the last 24 h cost; sonnet was judged enough 1"
    capsys.readouterr()

    where = ("--folder", str(machine.repo), "--effort", "medium", "--task", "x")
    act(machine, "start", "design", *where, "--model", "opus", "--why", "a design")
    assert said in capsys.readouterr().out

    for path in sessions.status_folder().glob("*.json"):
        sessions.os.utime(path, (NOW, NOW))
    assert said in room(machine, capsys)[1]


def test_a_session_closed_before_this_was_asked_says_so(machine: Machine, capsys: pytest.CaptureFixture[str]):
    begin(machine)
    [record] = sessions.records()
    sessions.save({**record, "state": "closed", "closed": "x", "left": "worktree and branch removed"})
    capsys.readouterr()

    act(machine, "tree", "--left")

    assert "nobody said what it leaves" in capsys.readouterr().out


@pytest.mark.parametrize("removed_by_hand", [False, True])
def test_a_kept_worktree_is_named_at_the_end_only_while_it_exists(
    machine: Machine, capsys: pytest.CaptureFixture[str], removed_by_hand: bool
):
    tree = begin(machine)
    act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left", "--keep-worktree")
    if removed_by_hand:
        git(machine.repo, "worktree", "remove", "--force", "--force", str(tree))
    capsys.readouterr()

    act(machine, "finish")

    assert ("worktree kept" in capsys.readouterr().out) is not removed_by_hand


def ask(machine: Machine, text: str, *more: str) -> str:
    assert act(machine, "ask", text, "--title", "The  port", "--otherwise", "it waits", *more) == 0
    [new] = [q["id"] for q in sessions.open_questions() if q["question"] == text]
    return new


def test_questions_that_hold_up_work_come_first_and_can_be_read_alone(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    ask(machine, "What colour?")
    port = ask(
        machine,
        *("Which port should the server use?", "--choice", "80", "--choice", "8080", "--recommend", "2"),
        *("--blocks", "the server", "--asked-by", "job", "--file", "plans/server.md"),
    )
    machine.running.pop("driver")
    capsys.readouterr()

    act(machine, "questions")

    out = capsys.readouterr().out
    assert out.startswith(f"{port}  Which port should the server use?")
    assert "2. 8080 (recommended)" in out
    assert "holds up: the server; without an answer: it waits" in out
    assert "from job (that session has ended)" in out
    assert "from the driver" in out
    assert "holds up: nothing now" in out


@pytest.mark.parametrize(
    ("words", "reason"),
    [
        (("--choice", "80"), "one choice"),
        (("--choice", "80", "--choice", "81", "--recommend", "3"), "1 to 2"),
        (("--recommend", "1"), "1 to 0"),
    ],
)
def test_a_question_without_a_real_choice_is_refused(machine: Machine, words: tuple[str, ...], reason: str):
    with pytest.raises(sessions.Refused, match=reason):
        act(machine, "ask", "Which port?", "--title", "Port", "--otherwise", "it waits", *words)

    assert sessions.open_questions() == []


@pytest.mark.parametrize(("title", "length"), [(" ", 0), ("Which port the server should listen on", 38)])
def test_a_title_that_no_list_could_show_is_refused(machine: Machine, title: str, length: int):
    with pytest.raises(sessions.Refused, match=f"at most 32 characters; this one has {length}"):
        act(machine, "ask", "Which port?", "--title", title, "--otherwise", "it waits")

    assert sessions.open_questions() == []


def test_a_question_keeps_its_title_for_the_lists_that_show_it(machine: Machine):
    ask(machine, "Which port should the server use?")

    assert sessions.records("questions")[0]["title"] == "The port"


def test_a_started_session_asks_its_starter_while_that_one_runs(machine: Machine, monkeypatch: pytest.MonkeyPatch):
    begin(machine)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", str(machine.terminals["t1"]["session"]))

    with pytest.raises(sessions.Refused, match='"the driver" started you'):
        act(machine, "ask", "Which port?", "--title", "Port", "--otherwise", "it waits")

    machine.running.pop("driver")
    ask(machine, "Which port?")


def asks_here(machine: Machine, monkeypatch: pytest.MonkeyPatch, text: str = "Type yes: may I merge?") -> str:
    """The started session needs the user's own word. Its driver is at the keyboard again afterwards."""
    job = str(machine.terminals["t1"]["session"])
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", job)
    assert act(machine, "ask", "--here", text, "--title", "Merge") == 0
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "driver")
    return next(q["id"] for q in sessions.open_questions() if q["session"] == job)


def user_types(machine: Machine, words: str) -> None:
    machine.say(str(machine.terminals["t1"]["session"]), "user", "cccccccc", words, origin={"kind": "human"})


def test_a_started_session_says_itself_that_it_needs_the_user_in_its_tab(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    monkeypatch.setenv("HC_TERMINAL_ID", "t1")
    first = asks_here(machine, monkeypatch)
    again = asks_here(machine, monkeypatch, "Type yes: may I merge both?")

    [question] = sessions.open_questions()
    assert (question["id"], question["terminal"], question["asked_by"]) == (again, "t1", None)
    assert first != again
    assert f"settle {again} --answer" in capsys.readouterr().out
    [record] = sessions.records()
    assert sessions.stands(record, machine.running, sessions.time.time() + HOUR) == ("asks", "")
    with pytest.raises(sessions.Refused, match="waits for the user to type in its tab: Type yes: may I merge both"):
        act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")


def test_what_the_user_types_there_ends_the_question_though_nobody_settles_it(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
):
    begin(machine)
    question = asks_here(machine, monkeypatch)
    user_types(machine, "<hc>a note of the app</hc>")
    assert len(sessions.open_questions()) == 1

    user_types(machine, "yes, merge it")

    assert sessions.open_questions() == []
    assert sessions.records("questions")[0]["said"] == "yes, merge it"
    assert act(machine, "settle", question, "--answer", "yes") == 0
    with pytest.raises(sessions.Refused, match="no open question"):
        act(machine, "settle", question, "--answer", "yes")


def test_a_question_in_a_tab_ends_with_the_session_the_user_wants_closed(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
):
    begin(machine)
    asks_here(machine, monkeypatch)

    act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left", "--user-asked")

    assert sessions.records("questions")[0]["state"] == "moot"


def test_a_question_in_a_tab_does_not_go_to_the_next_driver(machine: Machine):
    act(machine, "ask", "--here", "Type yes", "--title", "Merge")

    sessions.pass_on("driver", "the next one")

    assert sessions.open_questions()[0]["session"] == "driver"


@pytest.mark.parametrize(
    ("words", "reason"),
    [
        (("Type yes", "--asked-by", "job"), "its own tab"),
        (("--decision", "417.md"), "its own tab"),
        ((), "what the user has to type"),
    ],
)
def test_here_is_only_for_what_this_session_needs_itself(machine: Machine, words: tuple[str, ...], reason: str):
    with pytest.raises(sessions.Refused, match=reason):
        act(machine, "ask", "--here", "--title", "Merge", *words)


@pytest.mark.parametrize("how", ["--answer", "--filed", "--moot"])
def test_a_job_cannot_finish_over_an_open_question(machine: Machine, how: str):
    begin(machine)
    act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")
    port = ask(machine, "Which port?")
    with pytest.raises(sessions.Refused, match=f"question {port} is open: Which port"):
        act(machine, "finish")

    act(machine, "settle", port, how, "8080, 80 is taken")

    assert sessions.records("questions")[0]["said"] == "8080, 80 is taken"
    with pytest.raises(sessions.Refused, match="no open question"):
        act(machine, "settle", port, how, "again")
    assert act(machine, "finish") == 0


OPEN_RECORD = "---\nshort: Which port?\n---\n\n# The port\n\n## Asked\n\nWhich port should the server use?\n"


def decision(checkout: Path, text: str = OPEN_RECORD) -> Path:
    record = checkout / "docs" / "decisions" / "417.md"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(text, encoding="utf-8")
    return record


def test_a_question_on_a_decision_record_is_only_pointed_to(machine: Machine, capsys: pytest.CaptureFixture[str]):
    begin(machine)
    act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")
    record = decision(machine.repo)
    name = f"{machine.repo.name}-417"
    act(machine, "ask", "--decision", str(record), "--title", "Port", "--blocks", "the server")

    [question] = sessions.open_questions()
    assert (question["id"], question["title"], question["blocks"]) == (name, "Port", "the server")
    assert (question["choices"], question["otherwise"]) == ([], None)
    capsys.readouterr()
    act(machine, "questions")
    assert f"the question is in {record.resolve()}" in capsys.readouterr().out
    with pytest.raises(sessions.Refused, match="is answered on its record"):
        act(machine, "settle", name, "--answer", "8080")
    with pytest.raises(sessions.Refused, match=f"question {name} is open"):
        act(machine, "finish")


@pytest.mark.parametrize(
    ("text", "state"),
    [
        (OPEN_RECORD + "\n## Answered 2026-12-25 by the user\n\n> 8080\n", "answer"),
        (OPEN_RECORD.replace("---\n\n#", "put-off: unchanged 3f9c21ab07\n---\n\n#"), "filed"),
        (OPEN_RECORD.replace("---\n\n#", "withdrawn: there is no server any more\n---\n\n#"), "moot"),
    ],
)
def test_a_pointer_closes_when_its_record_does(machine: Machine, text: str, state: str):
    act(machine, "ask", "--decision", str(decision(machine.repo)), "--title", "Port")
    decision(machine.repo, text)

    assert sessions.open_questions() == []
    assert sessions.records("questions")[0]["state"] == state
    with pytest.raises(sessions.Refused, match="needs no answer"):
        act(machine, "ask", "--decision", str(decision(machine.repo, text)), "--title", "Port")


def test_a_question_asked_in_a_worktree_can_be_answered_after_its_merge(machine: Machine, tmp_path: Path):
    worktree = tmp_path / "other"
    git(machine.repo, "worktree", "add", "-q", "-b", "other", str(worktree))
    record = decision(worktree)
    act(machine, "ask", "--decision", str(record), "--title", "Port")
    record.unlink()
    [question] = sessions.open_questions()
    assert question["id"] == f"{machine.repo.name}-417"

    decision(machine.repo, OPEN_RECORD + "\n## Answered 2026-12-25 by the user\n\n> 8080\n")

    assert sessions.open_questions() == []


def test_a_pointer_whose_record_is_gone_can_be_settled(machine: Machine):
    record = decision(machine.repo)
    act(machine, "ask", "--decision", str(record), "--title", "Port")
    record.unlink()

    act(machine, "settle", f"{machine.repo.name}-417", "--moot", "the ledger was removed")

    assert sessions.open_questions() == []


@pytest.mark.parametrize(
    ("words", "reason"),
    [
        (("Which port?", "--decision", "417.md"), "stand on the record"),
        (("--decision", "417.md", "--choice", "80", "--choice", "81"), "stand on the record"),
        (("--decision", "README.md"), "is no decision record"),
        (("Which port?",), "give the question and --otherwise"),
        ((), "give the question and --otherwise"),
    ],
)
def test_a_question_stands_in_one_place(machine: Machine, words: tuple[str, ...], reason: str):
    with pytest.raises(sessions.Refused, match=reason):
        act(machine, "ask", "--title", "Port", *words)


def install(folder: Path, name: str, description: str) -> None:
    """A skill as a session is offered it."""
    (folder / "skills" / name).mkdir(parents=True)
    header = f"---\nname: {name}\ndescription: {description}\n---\n"
    (folder / "skills" / name / "SKILL.md").write_text(header, encoding="utf-8")


HERDR = '"Control Herdr, a terminal multiplexer for coding agents. Use to control panes or another agent."'


@pytest.fixture
def config(tmp_path: Path) -> Path:
    """Claude Code's own folder."""
    return tmp_path / "claude"


def test_another_driving_skill_stops_a_start_only_once_it_was_loaded(
    machine: Machine, config: Path, capsys: pytest.CaptureFixture[str]
):
    install(config, "herdr", HERDR)
    install(config, "parallel-agents-taudelta", "Start several agents and coordinate sessions.")
    install(config, "pytest-help", "Use when writing tests.")
    assert act(machine, "rivals") == 0
    assert "could be loaded: herdr\n" in capsys.readouterr().out

    use = {"type": "tool_use", "name": "Skill", "input": {"skill": "herdr"}}
    line = {"type": "assistant", "uuid": "cccccccc", "message": {"content": [use]}}
    machine.transcripts.mkdir(parents=True, exist_ok=True)
    (machine.transcripts / "driver.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")

    assert act(machine, "rivals") == 1
    with pytest.raises(sessions.Refused, match="skill herdr was loaded"):
        begin(machine)
    assert machine.started == []
    begin(machine, "--sole-driver")


@pytest.mark.parametrize(
    ("name", "value", "said"),
    [
        ("GT_ROLE", "polecat", "Gas Town opened this session"),
        ("CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS", "1", "agent teams are on"),
    ],
)
def test_a_session_of_another_orchestrator_starts_none(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, name: str, value: str, said: str
):
    monkeypatch.setenv(name, value)

    with pytest.raises(sessions.Refused, match=said):
        begin(machine)


def test_skills_of_the_project_and_of_enabled_plugins_count_and_a_typed_one_too(machine: Machine, config: Path):
    install(machine.repo / ".claude", "orchestrate", ">-\n  Run work through a fleet of agents.\nargument-hint: x")
    for plugin in ("on", "off"):
        install(config / "plugins" / "cache" / "market" / plugin / "1.0", f"swarm-{plugin}", "Spawn many workers.")
    (config / "settings.json").write_text(
        json.dumps({"enabledPlugins": {"on@market": True, "off@market": False}}), encoding="utf-8"
    )
    assert sessions.driving_skills() == {"orchestrate", "swarm-on"}

    machine.transcripts.mkdir(parents=True, exist_ok=True)
    typed = {"type": "user", "message": {"content": "<command-name>/on:swarm-on</command-name>"}}
    (machine.transcripts / "driver.jsonl").write_text(json.dumps(typed) + "\n", encoding="utf-8")
    assert sessions.active_rivals(sessions.driving_skills()) == ["the skill swarm-on was loaded in this conversation"]


def test_usage_counts_what_agents_got_and_marks_what_is_no_choice(machine: Machine, capsys: pytest.CaptureFixture[str]):
    begin(machine)
    act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")
    machine.say("driver", "assistant", "dddddddd")
    folder = machine.transcripts / "driver" / "subagents"
    folder.mkdir(parents=True)
    given = ({"model": "claude-sonnet-5-6"}, {"model": "sonnet", "effort": "high"}, {"model": "fable"})
    for n, said in enumerate(given):
        (folder / f"a{n}.meta.json").write_text(json.dumps(said), encoding="utf-8")
    capsys.readouterr()

    act(machine, "usage")

    out = capsys.readouterr().out
    assert "in 7 days: 3" in out
    assert "1  sonnet\n" in out
    assert "1  sonnet on high  <- not one of the choices" in out
    assert "1  fable  <- not one of the choices" in out
    assert "1  sonnet on medium: enough" in out
    assert "1  no kind: enough" in out


NOW = 1_800_000_000.0
SONNET: dict[str, object] = {"model": "claude-sonnet-5-6"}
IN_WORKTREE: dict[str, object] = {"spawnedWithWorktree": True, "worktreePath": "x"}
# The last line Claude Code 2.1.355 wrote for an agent that was stopped, without the fields nobody reads here.
STOPPED: dict[str, object] = {
    "type": "user",
    "message": {"role": "user", "content": [{"type": "text", "text": "[Request interrupted by user for tool use]"}]},
}
WAITING: dict[str, object] = {
    "type": "assistant",
    "message": {"content": [{"type": "tool_use", "name": "PowerShell", "input": {}}]},
}


def subagent(
    machine: Machine,
    said: dict[str, object],
    *,
    session: str = "driver",
    last: dict[str, object] = WAITING,
    silent: float = 10,
) -> None:
    """The two files Claude Code keeps for a subagent, last written `silent` seconds before NOW."""
    folder = machine.transcripts / session / "subagents"
    folder.mkdir(parents=True, exist_ok=True)
    name = f"agent-{len(list(folder.iterdir()))}"
    meta, log = folder / f"{name}.meta.json", folder / f"{name}.jsonl"
    meta.write_text(json.dumps({"agentType": "general-purpose", "description": "a job", **said}), encoding="utf-8")
    log.write_text(json.dumps(WAITING) + "\n" + json.dumps(last) + "\n", encoding="utf-8")
    for path in (meta, log):
        sessions.os.utime(path, (NOW - silent, NOW - silent))


def room(machine: Machine, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    capsys.readouterr()
    code = sessions.room(sessions.build_parser().parse_args(["room"]), machine, lambda: NOW)
    return code, capsys.readouterr().out


@pytest.fixture
def limits_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    path = tmp_path / "config" / "parallel-agents-taudelta" / "config.toml"
    path.parent.mkdir(parents=True)
    return path


def test_cheap_agents_take_no_place_and_a_worktree_makes_one_expensive(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    for _ in range(12):
        subagent(machine, {"model": "claude-haiku-5-5"})
    subagent(machine, {"model": "haiku", **IN_WORKTREE})
    subagent(machine, SONNET)
    subagent(machine, {})  # no model named in the file: counted as expensive, the safe side

    code, out = room(machine, capsys)

    assert code == 0
    assert "expensive agents: 3 of 4 for this session, 3 of 8 on this machine" in out
    assert "cheap agents: 12 for this session" in out
    assert "expensive  haiku: a job, wrote 10 s ago, own worktree" in out
    assert "room for 1 more expensive" in out


@pytest.mark.parametrize(
    "leave_behind",
    [
        pytest.param(lambda m: subagent(m, {**SONNET, "finished": True}), id="finished"),
        pytest.param(lambda m: subagent(m, SONNET, last=STOPPED), id="stopped"),
        pytest.param(lambda m: subagent(m, SONNET, silent=7 * 3600), id="silent-for-hours"),
        pytest.param(lambda m: subagent(m, SONNET, session="ended"), id="its-session-has-ended"),
    ],
)
def test_an_agent_that_is_over_is_never_counted(
    machine: Machine, capsys: pytest.CaptureFixture[str], leave_behind: Callable[[Machine], None]
):
    leave_behind(machine)

    assert "0 of 4 for this session, 0 of 8 on this machine" in room(machine, capsys)[1]


def test_an_agent_from_before_its_session_was_resumed_is_over(machine: Machine, capsys: pytest.CaptureFixture[str]):
    machine.running["driver"]["startedAt"] = (NOW - 300) * 1000
    subagent(machine, SONNET, silent=600)
    subagent(machine, SONNET, silent=200)

    assert "1 of 4 for this session" in room(machine, capsys)[1]


@pytest.mark.parametrize(
    "last",
    [
        pytest.param(WAITING, id="in-a-long-command"),
        pytest.param(
            {"message": {"content": [{"type": "tool_result", "content": "[Request interrupted by user"}]}},
            id="it-read-that-phrase",
        ),
        pytest.param({"type": "user", "message": {"content": "x" * 20_000}}, id="a-last-line-longer-than-what-is-read"),
    ],
)
def test_an_agent_silent_for_an_hour_still_counts(
    machine: Machine, capsys: pytest.CaptureFixture[str], last: dict[str, object]
):
    subagent(machine, SONNET, silent=3600, last=last)

    assert "1 of 4 for this session" in room(machine, capsys)[1]


def test_the_machine_is_full_for_a_driver_that_runs_nothing(machine: Machine, capsys: pytest.CaptureFixture[str]):
    for other in ("one", "two"):
        machine.running[other] = {"sessionId": other, "pid": 5, "name": f"driver {other}", "status": "busy"}
        for _ in range(4):
            subagent(machine, SONNET, session=other)

    code, out = room(machine, capsys)

    assert code == 1
    assert "0 of 4 for this session, 8 of 8 on this machine" in out
    assert "driver one\n" in out
    assert "no room for an expensive agent" in out


def test_a_session_counts_while_it_works_and_the_persons_own_never_does(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    machine.running["the-persons"] = {"sessionId": "the-persons", "pid": 6, "status": "busy", "kind": "interactive"}
    assert "0 of 4 for this session, 0 of 8" in room(machine, capsys)[1]

    machine.running[str(machine.terminals["t1"]["session"])]["status"] = "busy"
    machine.running["bg"] = {"sessionId": "bg", "pid": 7, "status": "busy", "kind": "background", "name": "nightly"}

    out = room(machine, capsys)[1]
    assert "1 of 4 for this session, 2 of 8" in out
    assert "the session nightly" in out


def test_the_limits_and_the_cheap_models_come_from_the_config_file(
    machine: Machine, capsys: pytest.CaptureFixture[str], limits_file: Path
):
    text = '[limits]\nexpensive-per-driver = 1\nexpensive-on-machine = 3\ncheap-models = ["haiku", "sonnet"]\n'
    limits_file.write_text(text + "[another-table]\nx = 1\n", encoding="utf-8")
    subagent(machine, SONNET)
    subagent(machine, {"model": "opus"})

    code, out = room(machine, capsys)

    assert code == 1
    assert "1 of 1 for this session, 1 of 3 on this machine" in out
    assert "cheap agents: 1 for this session" in out


@pytest.mark.parametrize(
    "text",
    [
        "[limits",
        'limits = "many"',
        '[limits]\nexpensive-per-driver = 0\nexpensive-on-machine = "x"\ncheap-models = "haiku"\n',
    ],
)
def test_a_config_file_that_makes_no_sense_is_said_and_the_defaults_hold(
    capsys: pytest.CaptureFixture[str], limits_file: Path, text: str
):
    limits_file.write_text(text, encoding="utf-8")

    assert sessions.limits() == sessions.Limits()
    assert "default" in capsys.readouterr().err


def test_an_expensive_session_is_not_started_past_the_limit_unless_the_user_wants_it(machine: Machine):
    for _ in range(4):
        subagent(machine, SONNET)
        newest = max((machine.transcripts / "driver" / "subagents").iterdir(), key=lambda path: path.name)
        sessions.os.utime(newest)  # `start` reads the real clock
    where = ("--folder", str(machine.repo), "--effort", "medium", "--task", "look")

    with pytest.raises(sessions.Refused, match="4 of 4 for this session"):
        act(machine, "start", "work", *where, "--model", "sonnet")
    with pytest.raises(sessions.Refused, match="no room"):
        act(machine, "start", "work", *where, "--model", "haiku", "--worktree")
    assert machine.started == []

    assert act(machine, "start", "look", *where, "--model", "haiku") == 0
    assert act(machine, "start", "work", *where, "--model", "sonnet", "--over-limit") == 0


def test_a_driver_nobody_can_message_first_is_told_to_write_first(machine: Machine, capsys: pytest.CaptureFixture[str]):
    machine.running["driver"]["name"] = "Main"

    begin(machine)

    assert "It writes to you" in machine.started[0][-1]
    assert "write to it first" in capsys.readouterr().out


def test_a_started_session_asks_where_to_reach_whoever_drives_it_now(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    machine.running["driver"]["name"] = "Main"
    said = Path(sessions.os.environ["CLAUDE_CONFIG_DIR"]) / "sessions" / f"{machine.running['driver']['pid']}.json"
    said.parent.mkdir(parents=True)
    said.write_text(json.dumps({"sessionId": "driver", "messagingSocketPath": "/run/main.sock"}), encoding="utf-8")

    begin(machine)

    assert 'sessions.py" driver` first' in machine.started[0][-1]
    assert "write to it first" not in capsys.readouterr().out
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", job_session())
    act(machine, "driver")
    assert capsys.readouterr().out.startswith('uds:/run/main.sock\nthat is "Main"')

    [record] = sessions.records()
    sessions.save({**record, "driver": "heir"})
    machine.running["heir"] = {"sessionId": "heir", "pid": 77, "name": "Second"}
    act(machine, "driver")
    assert capsys.readouterr().out.startswith("Second\n")

    del machine.running["heir"]
    with pytest.raises(sessions.Refused, match="is not running"):
        act(machine, "driver")


# --- handing over --------------------------------------------------------------------------------------


@pytest.fixture
def plan(machine: Machine) -> Path:
    path = machine.repo / "plans" / "job.md"
    path.parent.mkdir()
    path.write_text("# The job\n", encoding="utf-8")
    git(machine.repo, "add", "plans")
    git(machine.repo, "commit", "-q", "-m", "the plan")
    return path


def hand_over(machine: Machine, plan: Path, *more: str) -> int:
    where = ("--folder", str(machine.repo), "--model", "sonnet", "--effort", "medium", "--file", str(plan))
    return act(machine, "handover", "heir", *where, *more)


def test_a_session_that_was_handed_the_job_is_told_so_and_nobody_drives_it(machine: Machine, plan: Path):
    machine.say("driver", "user", "cccccccc", text="hello")

    assert hand_over(machine, plan) == 0

    message = machine.started[0][-1]
    assert sessions.said_path(plan) in message
    assert sessions.said_path(machine.transcripts / "driver.jsonl") in message
    assert "nobody drives you" in message
    assert "do not use AskUserQuestion" not in message
    [record] = sessions.records()
    assert (record["driver"], record["handed_by"]) == (None, "driver")


def test_the_old_session_is_out_of_it_and_the_tree_still_shows_it(
    machine: Machine, plan: Path, capsys: pytest.CaptureFixture[str]
):
    hand_over(machine, plan)
    capsys.readouterr()

    act(machine, "list")
    assert "no sessions" in capsys.readouterr().out
    with pytest.raises(sessions.Refused, match="no unfinished job"):
        act(machine, "finish")

    act(machine, "tree")
    assert "handed over, the user's own  open, resting" in capsys.readouterr().out
    machine.running.pop(sessions.records()[0]["session"])
    act(machine, "tree")
    assert "no unfinished job" in capsys.readouterr().out


def test_closing_what_was_handed_over_takes_the_persons_word(machine: Machine, plan: Path):
    hand_over(machine, plan)
    machine.say(sessions.records()[0]["session"], "user", "dddddddd", origin={"kind": "human"})
    words = ("close", "heir", "--read", "dddddddd", "--verdict", "enough", "--nothing-left")

    with pytest.raises(sessions.Refused) as refused:
        act(machine, *words)
    assert len(refused.value.args) == 2  # it was handed over, and the person typed into it

    assert act(machine, *words, "--user-asked") == 0


def test_a_handover_that_would_be_lost_is_refused(machine: Machine, plan: Path, tmp_path: Path):
    outside = tmp_path / "note.md"
    outside.write_text("# Note\n", encoding="utf-8")
    with pytest.raises(sessions.Refused, match="in no git repository"):
        hand_over(machine, outside)

    plan.write_text("# Changed\n", encoding="utf-8")
    with pytest.raises(sessions.Refused, match="not committed"):
        hand_over(machine, plan)

    assert machine.started == []


def test_a_session_of_the_job_goes_along_and_a_strangers_does_not(
    machine: Machine, plan: Path, monkeypatch: pytest.MonkeyPatch
):
    begin(machine)
    hand_over(machine, plan, "--take", "job")

    job, heir = (next(r for r in sessions.records() if r["name"] == name) for name in ("job", "heir"))
    assert job["driver"] == heir["session"]
    assert job["taken_from"] == "driver"
    assert "you drive them now: job" in machine.started[-1][-1]

    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "somebody")
    with pytest.raises(sessions.Refused, match="does not drive job"):
        hand_over(machine, plan, "--take", "job")


def test_a_driver_that_is_followed_hands_over_every_session_and_starts_no_more(
    machine: Machine, plan: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    act(machine, "rest", "job", "--for", "the user's answer")
    act(machine, "ask", "Which port?", "--title", "Port", "--otherwise", "it waits")
    machine.running["driver"]["name"] = "Main"
    sessions.write(sessions.told_file(), {"typed x": 2})
    capsys.readouterr()

    assert hand_over(machine, plan, "--succeed") == 0

    assert "heir follows you as driver" in capsys.readouterr().out
    job, heir = (next(r for r in sessions.records() if r["name"] == name) for name in ("job", "heir"))
    assert (job["driver"], job["taken_from"], heir["succeeds"]) == (heir["session"], "driver", "driver")
    message = machine.started[-1][-1]
    assert "does not wait for you" not in message
    assert "ask what it told them that is written in no file" in message
    assert "job waits for the user's answer" in message
    assert 'sessions.py" job`. Read nothing else until a task needs it' in message
    assert sessions.open_questions()[0]["session"] == heir["session"]
    assert json.loads((sessions.state_folder("told") / f"{heir['session']}.json").read_text("utf-8")) == {"typed x": 2}
    with pytest.raises(sessions.Refused, match="follows you as driver"):
        begin(machine)

    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", heir["session"])
    act(machine, "job")
    assert "job has not written to you yet" in capsys.readouterr().out
    machine.say(job["session"], "assistant", "eeeeeeee")
    said = {"type": "tool_use", "name": "SendMessage", "input": {"to": "heir", "message": "here"}}
    with (machine.transcripts / f"{job['session']}.jsonl").open("a", encoding="utf-8") as lines:
        lines.write(json.dumps({"type": "assistant", "message": {"content": [said]}}) + "\n")
    status(heir["session"], 5, HOUR, tokens=92_000)
    act(machine, "job")
    said_now = capsys.readouterr().out
    assert "nothing hangs on it any more" in said_now
    assert "you hold 92k tokens; a finished takeover aims at 100k or less" in said_now


def test_job_names_the_plan_and_its_next_step(machine: Machine, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    begin(machine)
    act(machine, "job")
    assert "name it once, `job --plan <file>`" in capsys.readouterr().out

    plan = tmp_path / "plan.md"
    plan.write_text("- [x] read it\n- [ ] build the\n      door\n- [ ] paint it\n", encoding="utf-8")
    act(machine, "job", "--plan", str(plan))
    assert f"your plan: {plan.resolve()}\nnext: build the door\n" in capsys.readouterr().out
    act(machine, "job")
    assert "next: build the door" in capsys.readouterr().out

    with pytest.raises(sessions.Refused, match="no plan at"):
        act(machine, "job", "--plan", str(tmp_path / "none.md"))


def test_a_background_command_is_named_by_what_it_was_started_for(tmp_path: Path):
    call = {"type": "tool_use", "id": "u1", "name": "PowerShell", "input": {"description": "Watch the CI run"}}
    answer = {"type": "tool_result", "tool_use_id": "u1"}
    rows = [
        {"type": "assistant", "message": {"content": [call]}},
        {"type": "user", "message": {"content": [answer]}, "toolUseResult": {"backgroundTaskId": "b1"}},
    ]
    log = tmp_path / "log.jsonl"
    log.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    assert sessions.called(log, {"b1", "b2"}) == ["Watch the CI run (b1)", "b2"]


def test_a_driver_is_not_followed_while_one_of_its_sessions_cannot_be_reached(machine: Machine, plan: Path):
    begin(machine)
    machine.running.pop(job_session())

    with pytest.raises(sessions.Refused, match="cannot be told who drives them: job"):
        hand_over(machine, plan, "--succeed")

    assert len(machine.started) == 1


def other_script(name: str, path: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPT.parents[2] / path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("starting", [begin, hand_over], ids=["driven", "handed over"])
def test_the_first_message_names_no_folder_of_this_machine(
    machine: Machine, plan: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, starting: Callable[..., object]
):
    # A session copies what it was told into a plan, and the home folder's path names the computer.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    script = tmp_path / ".agents" / "skills" / "parallel-agents-taudelta" / "scripts" / "sessions.py"
    monkeypatch.setattr(sessions, "__file__", str(script))
    (tmp_path / "plans").mkdir()

    starting(machine, plan) if starting is hand_over else starting(machine)
    message = machine.started[-1][-1]

    assert str(tmp_path) not in message
    assert tmp_path.as_posix() not in message
    assert "never copy this paragraph into a file" in message
    assert "apart from ~/plans" in message
    if starting is hand_over:
        assert "Read the handover first, all of it: ~/app/plans/job.md" in message
    else:
        assert 'python3 "$HOME/.agents/skills/parallel-agents-taudelta/scripts/sessions.py" driver' in message


@pytest.mark.parametrize("starting", [begin, hand_over], ids=["driven", "handed over"])
def test_the_first_message_written_here_is_no_persons_words_to_the_harvest(
    machine: Machine, plan: Path, starting: Callable[..., object]
):
    harvest = other_script("harvest_of_sessions", "session-harvest/scripts/harvest.py")
    plans = other_script("plans_of_sessions", "plan-conveyor/scripts/plans.py")

    starting(machine, plan) if starting is hand_over else starting(machine)
    message = machine.started[-1][-1]

    assert harvest.TASK_RE.search(message)
    assert plans.TRANSCRIPT_TASK_RE.search(message)


def test_who_started_a_session_stays_however_often_it_changes_hands(
    machine: Machine, plan: Path, monkeypatch: pytest.MonkeyPatch
):
    begin(machine)
    hand_over(machine, plan, "--take", "job")
    heir = next(r for r in sessions.records() if r["name"] == "heir")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", heir["session"])
    act(
        machine,
        "handover",
        "third",
        "--folder",
        str(machine.repo),
        "--model",
        "sonnet",
        "--effort",
        "medium",
        "--file",
        str(plan),
        "--succeed",
    )

    job = next(r for r in sessions.records() if r["name"] == "job")
    assert job["started_by"]["session"] == "driver"
    assert [d["by"] for d in job["drivers"]] == ["start", "take", "succeed"]
    assert job["drivers"][-1]["session"] == job["driver"]
    assert list(sessions.state_folder("briefs").glob(f"{job['session']}.md"))


def test_an_old_record_is_mended_from_what_the_person_who_runs_it_says(machine: Machine, plan: Path):
    begin(machine)
    hand_over(machine, plan, "--take", "job")
    old = next(r for r in sessions.records() if r["name"] == "job")
    for key in ("started_by", "drivers", "taken_from"):
        del old[key]
    sessions.save(old)

    act(machine, "lineage", "--started-by", "driv", "--name", "Main", "--of", "job", "--apply")
    mended = next(r for r in sessions.records() if r["name"] == "job")

    assert mended["started_by"] == {"session": "driver", "name": "Main", "inferred": True}
    assert [(d["session"], d["by"]) for d in mended["drivers"]] == [("driver", "start"), (old["driver"], "take")]
    assert mended["taken_from"] == "driver"


def later(machine: Machine, session: str, row: dict[str, object]) -> None:
    with (machine.transcripts / f"{session}.jsonl").open("a", encoding="utf-8") as lines:
        lines.write(json.dumps({"timestamp": "2099-01-01T00:00:00Z"} | row) + "\n")


@pytest.mark.parametrize(
    ("kept_by", "reason"),
    [
        ("working", "it is working"),
        ("a session it drives", "it still drives job"),
        ("a question", "its question is still open"),
        ("the person's words", "the person typed into it"),
        ("another session's words", "another session wrote to it"),
        ("no transcript", "what reached it cannot be read"),
    ],
)
def test_a_followed_driver_stays_open_while_anything_is_uncertain(
    machine: Machine, plan: Path, monkeypatch: pytest.MonkeyPatch, kept_by: str, reason: str
):
    machine.say("driver", "assistant", "eeeeeeee")
    begin(machine)
    if kept_by == "a question":
        act(machine, "ask", "Which port?", "--title", "Port", "--otherwise", "it waits")
    hand_over(machine, plan, "--succeed")
    heir = next(r for r in sessions.records() if r["name"] == "heir")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", heir["session"])
    if kept_by == "a session it drives":
        job = next(r for r in sessions.records() if r["name"] == "job")
        sessions.save({**job, "driver": "driver"})
    if kept_by == "a question":  # the handover passed it on; this is one asked since
        asked = sessions.open_questions()[0]
        sessions.write(sessions.state_folder("questions") / f"{asked['id']}.json", {**asked, "session": "driver"})
    if kept_by == "working":
        machine.running["driver"]["status"] = "busy"
    if kept_by.endswith("words"):
        kind = "human" if kept_by.startswith("the person") else "peer"
        later(machine, "driver", {"type": "user", "origin": {"kind": kind}, "message": {"content": "also this"}})
    if kept_by == "no transcript":
        (machine.transcripts / "driver.jsonl").unlink()

    with pytest.raises(sessions.Refused, match=reason):
        act(machine, "dismiss", "driv")


def test_a_session_that_only_handed_over_a_job_is_not_dismissed(
    machine: Machine, plan: Path, monkeypatch: pytest.MonkeyPatch
):
    hand_over(machine, plan)
    heir = next(r for r in sessions.records() if r["name"] == "heir")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", heir["session"])

    with pytest.raises(sessions.Refused, match="no driver that this session followed"):
        act(machine, "dismiss", "driv")


def test_words_that_were_passed_on_keep_nothing_open(machine: Machine):
    said = {"type": "tool_use", "name": "SendMessage", "input": {"to": "heir", "message": "they said this"}}
    machine.say("driver", "assistant", "eeeeeeee")
    later(machine, "driver", {"type": "user", "origin": {"kind": "human"}, "message": {"content": "also this"}})
    path = machine.transcripts / "driver.jsonl"
    since = "2098-01-01T00:00:00+00:00"
    assert sessions.reached_and_not_passed_on(path, since, {"heir"})

    later(machine, "driver", {"type": "assistant", "message": {"content": [said]}})

    assert sessions.reached_and_not_passed_on(path, since, {"heir"}) is None


# --- a place that is ready ----------------------------------------------------------------------------


def settings_given(machine: Machine) -> dict[str, dict[str, object]]:
    return json.loads(Path(option(machine.started[-1], "--settings")).read_text(encoding="utf-8"))


def test_the_worktree_is_set_up_and_its_environment_active_before_the_session_starts(
    machine: Machine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    scripts = Path(".venv") / ("Scripts" if sys.platform == "win32" else "bin")
    shims, old = tmp_path / "venv-shims", tmp_path / "other" / scripts
    usual = [entry for entry in sessions.plain_path() if Path(entry).name != "venv-shims"]
    monkeypatch.setenv("PATH", sessions.os.pathsep.join([str(old), *usual, str(shims)]))
    make = f"import os; os.makedirs({str(scripts)!r})"
    monkeypatch.setattr(sessions, "SETUP", ((".gitignore", (sys.executable, "-c", make)),))

    tree = begin(machine)

    given = settings_given(machine)["env"]
    entries = str(given["PATH"]).split(sessions.os.pathsep)
    assert given["VIRTUAL_ENV"] == str(tree / ".venv")
    assert entries[:2] == [str(shims), str(tree / scripts)]
    assert str(old) not in entries
    assert "set up and active" in machine.started[0][-1]


def test_a_setup_that_fails_is_the_new_sessions_to_settle(machine: Machine, monkeypatch: pytest.MonkeyPatch):
    broken = (sys.executable, "-c", "raise SystemExit('no such package')")
    monkeypatch.setattr(sessions, "SETUP", ((".gitignore", broken),))

    begin(machine)

    assert "Its setup did not finish" in machine.started[0][-1]
    assert "no such package" in machine.started[0][-1]


def test_a_worktree_starts_from_the_base_that_was_named(machine: Machine):
    git(machine.repo, "switch", "-q", "-c", "develop")
    git(machine.repo, "commit", "-q", "--allow-empty", "-m", "on develop")
    git(machine.repo, "push", "-q", "origin", "develop")

    tree = begin(machine, "--base", "origin/develop")

    assert git(tree, "log", "-1", "--format=%s").strip() == "on develop"
    with pytest.raises(sessions.Refused, match="add --worktree"):
        act(
            machine,
            *("start", "two", "--folder", str(machine.repo), "--model", "sonnet", "--effort", "medium"),
            *("--task", "x", "--base", "origin/develop"),
        )


def test_a_tab_that_does_not_open_leaves_no_worktree(machine: Machine, monkeypatch: pytest.MonkeyPatch):
    def broken(*_: object) -> str:
        raise sessions.Unavailable("no window")

    monkeypatch.setattr(sessions, "open_tab", broken)

    with pytest.raises(sessions.Unavailable):
        begin(machine)

    assert not (machine.repo / ".claude" / "worktrees" / "job").exists()
    assert git(machine.repo, "branch", "--list", "worktree-job") == ""


def test_a_session_may_write_to_the_plans_store_and_the_folders_the_person_listed(machine: Machine, tmp_path: Path):
    for name in ("plans", "vault"):
        (tmp_path / name).mkdir()
    config = tmp_path / "config" / "parallel-agents-taudelta" / "config.toml"
    config.parent.mkdir(parents=True)
    listed = [(tmp_path / "vault").as_posix(), (tmp_path / "gone").as_posix()]
    config.write_text(f"[start]\nwritable = {json.dumps(listed)}\n", encoding="utf-8")

    begin(machine)

    held = settings_given(machine)["permissions"]
    assert held["blockWritesOutsideWorkingDirectories"] is True
    beside = machine.repo / ".claude" / "worktrees"  # where its subagents get theirs
    assert held["additionalDirectories"] == [str(tmp_path / "plans"), str(tmp_path / "vault"), str(beside)]


def test_no_session_crosses_the_border_of_a_clients_root(
    machine: Machine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    config = tmp_path / "config" / "plan-conveyor" / "config.toml"
    config.parent.mkdir(parents=True)
    projects = tmp_path.as_posix()
    config.write_text(f'projects_root = "{projects}"\n[activity]\napp = "contractor"\n', encoding="utf-8")
    (tmp_path / "plans").mkdir()
    (tmp_path / "plans-sensitive").mkdir()

    begin(machine)  # from inside that root to inside it
    listed = settings_given(machine)["permissions"]["additionalDirectories"]
    assert listed == [str(tmp_path / "plans-sensitive"), str(machine.repo / ".claude" / "worktrees")]

    monkeypatch.chdir(tmp_path)
    with pytest.raises(sessions.Refused, match="client's root"):
        begin(machine)


def test_a_worktree_asked_for_from_another_worktree_is_not_nested_in_it(machine: Machine):
    first = begin(machine)
    words = ("--model", "sonnet", "--effort", "medium", "--task", "x", "--worktree")

    assert act(machine, "start", "two", "--folder", str(first), *words) == 0

    assert (machine.repo / ".claude" / "worktrees" / "two").is_dir()


def test_a_session_that_never_came_up_leaves_nothing_behind(machine: Machine, monkeypatch: pytest.MonkeyPatch):
    def dies(command: Sequence[str]) -> str:
        said = Machine.__call__(machine, command)
        if list(command[:2]) == ["hc", "run"]:
            machine.running.pop(option(command, "--session-id"))
            machine.terminals.clear()
        return said

    args = sessions.build_parser().parse_args(
        [
            "start",
            "job",
            "--folder",
            str(machine.repo),
            "--model",
            "sonnet",
            "--effort",
            "medium",
            "--task",
            "x",
            "--worktree",
        ]
    )
    with pytest.raises(sessions.Refused, match="ended while starting"):
        args.act(args, dies, lambda _seconds: None)

    assert sessions.records() == []
    assert not (machine.repo / ".claude" / "worktrees" / "job").exists()


def test_a_branch_the_remote_has_goes_although_the_main_checkout_is_behind(machine: Machine):
    tree = begin(machine)
    git(tree, "commit", "-q", "--allow-empty", "-m", "done")
    git(tree, "push", "-q", "origin", "HEAD:main")

    act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")

    assert git(machine.repo, "branch", "--list", "worktree-job") == ""


def test_a_session_starts_inside_its_worktree_with_the_ignored_files_the_repository_names(machine: Machine):
    (machine.repo / ".worktreeinclude").write_text(".env\nnotes.txt\n", encoding="utf-8")
    (machine.repo / ".env").write_text("A=1\n", encoding="utf-8")
    (machine.repo / "notes.txt").write_text("not ignored, so not copied\n", encoding="utf-8")

    tree = begin(machine)

    assert option(machine.started[0], "--cwd") == str(tree)
    assert "--worktree" not in machine.started[0]
    assert (tree / ".env").read_text(encoding="utf-8") == "A=1\n"
    assert not (tree / "notes.txt").exists()
    assert "locked sessions.py: job" in git(machine.repo, "worktree", "list", "--porcelain")


# --- closing what nobody closes any more -----------------------------------------------------------------

DONE = "Built it.\n\n**LEFT:**\n- macOS is untested: plans/ci.md\n- a name to pick: plans/name.md (the user decides)"
HOUR = 60 * 60


def rests(machine: Machine, seconds: float, *, seen: bool) -> None:
    """Its newest turn ended that long ago, and the person has looked at it or not."""
    terminal = machine.terminals["t1"]
    labels = {"worker": str(terminal["session"]), "herdr.seen": "3" if seen else "2"}
    terminal |= {"status_ms": (sessions.time.time() - seconds) * 1000, "turn": 3, "labels": labels}


def ends_with(machine: Machine, reply: str) -> None:
    machine.say(str(machine.terminals["t1"]["session"]), "assistant", "eeeeeeee", text=reply)


@pytest.fixture
def another(machine: Machine, monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    """From here on another session runs the script, and the one that started things has ended."""

    def switch() -> None:
        machine.running.pop("driver", None)
        machine.running["other"] = {"sessionId": "other", "pid": 3, "name": "another session"}
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "other")

    return switch


@pytest.mark.parametrize(
    ("reply", "items"),
    [
        (DONE, ["macOS is untested: plans/ci.md", "a name to pick: plans/name.md (the user decides)"]),
        ("Done.\n\nLEFT: nothing", []),
        ("Done.\n\n**LEFT:** nothing.", []),
        ("## LEFT\n\n1. one: a.md", ["one: a.md"]),
        ("What is left: a lot", None),
        ("He LEFT it there", None),
    ],
)
def test_the_list_of_what_is_left_is_read_from_the_last_reply(reply: str, items: list[str] | None):
    assert sessions.left_items(reply) == items


@pytest.mark.parametrize(
    ("seen", "seconds", "reason"),
    [
        pytest.param(False, HOUR, "not seen the answer", id="unseen"),
        pytest.param(True, 60, "less than half an hour", id="just-answered"),
        pytest.param(True, HOUR, None, id="seen-and-rested"),
    ],
)
def test_a_session_the_person_typed_into_is_closed_by_its_starter_after_the_answer(
    machine: Machine, seen: bool, seconds: float, reason: str | None
):
    tree = begin(machine)
    person_typed(machine, tree)
    rests(machine, seconds, seen=seen)
    words = (*CLOSE, "--answered", "install the mods: done")

    if reason:
        with pytest.raises(sessions.Refused, match=reason):
            act(machine, *words)
        assert "t1" in machine.terminals
    else:
        assert act(machine, *words) == 0
        assert machine.terminals == {}
        assert sessions.records()[0]["answered"] == "install the mods: done"


@pytest.mark.parametrize(
    ("turn", "seen", "closed"),
    [
        pytest.param(4, 2, True, id="saw-the-answer-and-not-what-followed"),
        pytest.param(4, 1, False, id="has-not-seen-the-answer"),
        pytest.param(9, 7, False, id="the-counts-differ"),
    ],
)
def test_what_a_session_said_to_its_starter_after_the_answer_does_not_wait_for_the_person(
    machine: Machine, turn: int, seen: int, closed: bool
):
    tree = begin(machine)
    session = str(machine.terminals["t1"]["session"])
    machine.say(session, "system", "s1", subtype="turn_duration")
    person_typed(machine, tree)
    for number in (2, 3, 4):  # the answer, then two turns for the session that started it
        machine.say(session, "system", f"s{number}", subtype="turn_duration")
    rests(machine, HOUR, seen=True)
    machine.terminals["t1"] |= {"turn": turn, "labels": {"worker": session, "herdr.seen": str(seen)}}
    words = (*CLOSE, "--answered", "install the mods: done")

    if closed:
        assert act(machine, *words) == 0
    else:
        with pytest.raises(sessions.Refused, match="not seen the answer"):
            act(machine, *words)


def test_what_an_ended_session_left_open_is_closed_and_its_open_points_are_kept(
    machine: Machine, another: Callable[[], None], capsys: pytest.CaptureFixture[str]
):
    tree = begin(machine)
    ends_with(machine, DONE)
    rests(machine, 2 * HOUR, seen=False)
    another()

    assert act(machine, "tidy") == 0

    out = capsys.readouterr().out
    assert "tidied: job (the session that started it is gone): worktree and branch removed" in out
    assert "left by job: macOS is untested: plans/ci.md" in out
    assert machine.terminals == {}
    assert not tree.exists()
    act(machine, "tree", "--left")
    assert "left: macOS is untested: plans/ci.md" in capsys.readouterr().out


def no_list(machine: Machine) -> None:
    ends_with(machine, "I stopped halfway.")


def has_unsaved_work(machine: Machine) -> None:
    uncommitted(machine, machine.repo / ".claude" / "worktrees" / "job")


def is_pinned(machine: Machine) -> None:
    machine.terminals["t1"]["labels"] |= {"herdr.pinned": "1"}  # type: ignore[operator]


def typed_and_unseen(machine: Machine) -> None:
    person_typed(machine, machine.repo)
    ends_with(machine, DONE)


@pytest.fixture
def crowley(machine: Machine) -> None:
    del machine  # which names the file
    sessions.CROWLEY.touch()


ANSWERED = ("close", "job", "--read", "eeeeeeee", "--verdict", "enough", "--nothing-left", "--answered", "it is done")


@pytest.mark.usefixtures("crowley")
@pytest.mark.parametrize(("seen", "seconds"), [(False, HOUR), (True, 60)], ids=["unseen", "just-answered"])
def test_a_reply_the_person_has_not_read_goes_onto_crowley_and_the_session_closes(
    machine: Machine, capsys: pytest.CaptureFixture[str], *, seen: bool, seconds: float
):
    begin(machine)
    queued = {"type": "queued_command", "origin": {"kind": "human"}, "prompt": "and the mods?\nall of them"}
    machine.say(str(machine.terminals["t1"]["session"]), "attachment", "dddddddd", attachment=queued)
    ends_with(machine, DONE)
    rests(machine, seconds, seen=seen)

    assert act(machine, *ANSWERED) == 0

    [(title, text)] = machine.shown
    assert title == "Job: closed, its last reply"
    assert "> and the mods?\n> all of them" in text
    assert text.rstrip().endswith(DONE)
    assert machine.terminals == {}
    assert sessions.crowley_words("wait", "s-1a2b3c", {"folder": str(machine.repo)}) in capsys.readouterr().out


def test_the_real_page_takes_what_a_closed_session_leaves(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    page = Path(__file__).resolve().parents[2] / "skills/plan-conveyor/scripts/crowley.py"
    monkeypatch.setattr(sessions, "CROWLEY", page)
    config = tmp_path / "config" / "plan-conveyor" / "config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(
        f'projects_root = "{tmp_path.parent.as_posix()}"\nstore = "{(tmp_path / "plans").as_posix()}"\n'
        f'activities = ["public"]\n\n[activity]\n{tmp_path.name} = "public"\n\n[roots]\n{tmp_path.name} = "repo"\n',
        encoding="utf-8",
    )
    begin(machine)
    typed_and_unseen(machine)

    [record] = sessions.records()
    number = sessions.bring_to_crowley(sessions.run, record, machine.running, sessions.UNSEEN_ONLY)

    [sight] = (tmp_path / "state" / "plan-conveyor" / "desk").glob("*/sights/*.json")
    kept = json.loads(sight.read_text(encoding="utf-8"))
    assert (kept["id"], kept["title"], kept["by"]) == (number, "Job: closed, its last reply", "the driver")
    assert DONE in kept["text"]
    # Its driver sits in another folder, and runs there what `close` prints.
    wait = shlex.split(sessions.crowley_words("wait", number, record).replace("$HOME", Path.home().as_posix()))
    waited = subprocess.run(
        [sys.executable, *wait[1:], "--seconds", "1"], cwd=tmp_path, capture_output=True, text=True, check=False
    )
    assert waited.returncode == 4, waited.stderr


@pytest.mark.usefixtures("crowley")
def test_a_reply_crowley_does_not_take_keeps_the_session_open(machine: Machine):
    begin(machine)
    typed_and_unseen(machine)
    rests(machine, HOUR, seen=False)
    machine.page_refuses = True

    with pytest.raises(sessions.Refused, match="the page took nothing"):
        act(machine, *ANSWERED)

    assert "t1" in machine.terminals


@pytest.mark.usefixtures("crowley")
def test_nothing_goes_onto_crowley_while_something_else_speaks_against_closing(machine: Machine):
    begin(machine)
    typed_and_unseen(machine)
    rests(machine, HOUR, seen=False)
    is_pinned(machine)

    with pytest.raises(sessions.Refused, match="pinned"):
        act(machine, *ANSWERED)

    assert machine.shown == []


@pytest.mark.usefixtures("crowley")
def test_tidy_brings_an_unread_reply_to_crowley_too(
    machine: Machine, another: Callable[[], None], capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    typed_and_unseen(machine)
    rests(machine, 2 * HOUR, seen=False)
    another()

    assert act(machine, "tidy") == 0

    assert len(machine.shown) == 1
    assert machine.terminals == {}
    assert "its last reply is on Crowley for the user: s-1a2b3c" in capsys.readouterr().out


def drives_another(machine: Machine) -> None:
    [record] = sessions.records()
    below = {"session": "below", "name": "below", "driver": record["session"], "prompts": 1}
    below["started"] = "2099-01-01T00:00:00+00:00"
    sessions.save({**record, **below, "terminal": "t8"})


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (no_list, "no list headed LEFT"),
        (has_unsaved_work, "uncommitted"),
        (is_pinned, "pinned"),
        (typed_and_unseen, "not seen the answer"),
        (drives_another, "close what it started first: below"),
    ],
)
def test_what_is_still_needed_stays_open_and_is_named(
    machine: Machine,
    another: Callable[[], None],
    capsys: pytest.CaptureFixture[str],
    change: Callable[[Machine], None],
    reason: str,
):
    begin(machine)
    ends_with(machine, DONE)
    rests(machine, 2 * HOUR, seen=False)
    change(machine)
    another()

    act(machine, "tidy")

    out = capsys.readouterr().out
    assert "still open: job (the session that started it is gone)" in out
    assert reason in out
    assert "t1" in machine.terminals


@pytest.mark.parametrize(("hours", "closed"), [(2, False), (25, True)])
def test_one_whose_starter_still_runs_is_left_to_it_for_a_day(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, hours: int, closed: bool
):
    begin(machine)
    ends_with(machine, DONE)
    rests(machine, hours * HOUR, seen=False)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "other")

    act(machine, "tidy")

    assert (machine.terminals == {}) is closed


def test_the_starter_itself_never_loses_a_result_it_has_not_read(machine: Machine):
    begin(machine)
    ends_with(machine, DONE)
    rests(machine, 48 * HOUR, seen=True)

    act(machine, "tidy")

    assert "t1" in machine.terminals


@pytest.mark.parametrize(
    ("reply", "seen", "closed"),
    [
        pytest.param(DONE, True, True, id="done-and-read"),
        pytest.param(DONE, False, False, id="not-read-yet"),
        pytest.param("Which port do you want?", True, False, id="still-at-its-job"),
    ],
)
def test_a_session_that_was_handed_its_job_goes_once_the_person_has_read_the_end(
    machine: Machine, plan: Path, another: Callable[[], None], reply: str, seen: bool, closed: bool
):
    hand_over(machine, plan)
    person_typed(machine, machine.repo)  # they talk to it: it is the one that asks them
    ends_with(machine, reply)
    rests(machine, 2 * HOUR, seen=seen)
    another()

    act(machine, "tidy")

    assert (machine.terminals == {}) is closed


def open_their_own(machine: Machine) -> None:
    """A session the person started: years old, read, and with the very list that marks a started one as done."""
    machine.terminals["t5"] = {
        "address": "t5",
        "state": "live",
        "status": {"state": "idle"},
        "status_ms": 0,
        "turn": 3,
        "labels": {"herdr.seen": "3"},
        "session": "theirs",
    }
    machine.running["theirs"] = {"sessionId": "theirs", "pid": 5, "status": "idle", "name": "theirs"}
    machine.say("theirs", "user", "aaaaaaaa", origin={"kind": "human"})
    machine.say("theirs", "assistant", "bbbbbbbb", text="Done.\n\nLEFT: nothing")
    sessions.os.utime(machine.transcripts / "theirs.jsonl", (0, 0))


def test_a_session_the_person_opened_is_never_touched_by_any_command_that_tidies(
    machine: Machine, plan: Path, another: Callable[[], None]
):
    open_their_own(machine)
    theirs = machine.terminals["t5"]

    begin(machine)
    assert act(machine, *CLOSE) == 0
    assert act(machine, "finish") == 0
    assert hand_over(machine, plan) == 0
    another()
    assert act(machine, "tidy") == 0

    assert machine.terminals["t5"] is theirs
    assert "theirs" in machine.running
    with pytest.raises(sessions.Refused, match="no open session named theirs"):
        act(machine, "close", "theirs", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left", "--user-asked")


def test_what_the_person_started_themselves_may_drive_others_and_stays_when_those_are_tidied(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, another: Callable[[], None]
):
    open_their_own(machine)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "theirs")
    begin(machine)
    ends_with(machine, DONE)
    rests(machine, 25 * HOUR, seen=True)
    another()

    act(machine, "tidy")

    assert list(machine.terminals) == ["t5"]


def test_a_started_session_the_person_resumed_in_a_tab_of_their_own_stays(
    machine: Machine, another: Callable[[], None], capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    ends_with(machine, DONE)
    machine.terminals.clear()  # its own tab is gone, and the same conversation runs in theirs
    [record] = sessions.records()
    sessions.os.utime(machine.transcripts / f"{record['session']}.jsonl", (0, 0))
    another()

    act(machine, "tidy")

    assert "a terminal this script did not start" in capsys.readouterr().out
    assert record["session"] in machine.running


def test_a_job_ends_while_the_person_has_yet_to_read_an_answer_and_the_session_goes_later(
    machine: Machine, another: Callable[[], None]
):
    tree = begin(machine)
    with pytest.raises(sessions.Refused, match="typed nothing into job"):
        act(machine, "finish", "--later", "job")
    person_typed(machine, tree)
    ends_with(machine, DONE)
    rests(machine, 2 * HOUR, seen=False)

    assert act(machine, "finish", "--later", "job") == 0
    assert "t1" in machine.terminals

    rests(machine, 2 * HOUR, seen=True)
    another()
    act(machine, "tidy")
    assert machine.terminals == {}


def test_a_tidy_that_cannot_ask_does_not_fail_the_command_it_is_part_of(capsys: pytest.CaptureFixture[str]):
    def silent(_command: Sequence[str]) -> str:
        raise sessions.Unavailable("Claude Code does not answer")

    assert sessions.tidy_up(silent) == 0
    assert "Claude Code does not answer" in capsys.readouterr().err


# --- what a session made outside its project -------------------------------------------------------


def closing_says(check: str = "", apply: str = "") -> None:
    """Stands in for session-harvest's script. `check` is what is open; `apply` is Python to run instead."""
    script = f"""
import pathlib, sys
with open(__file__ + ".calls", "a", encoding="utf-8") as log:
    print(*sys.argv[1:], file=log)
tree = pathlib.Path(sys.argv[sys.argv.index("--worktree") + 1]) if "--worktree" in sys.argv else None
if sys.argv[1] == "check":
    print({check!r})
    sys.exit(bool({check!r}))
{apply or "print('held until 2027-01-08: probe.py')"}
"""
    sessions.CLOSING.write_text(script, encoding="utf-8")


def closing_calls() -> list[str]:
    path = Path(f"{sessions.CLOSING}.calls")
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


CLOSE = ("close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")


def test_a_session_that_did_not_review_what_it_made_stays_open(machine: Machine):
    tree = begin(machine)
    closing_says(check="no answer: scratchpad/probe.py  5 B")

    with pytest.raises(sessions.Refused, match=r"not reviewed: no answer: scratchpad/probe\.py"):
        act(machine, *CLOSE)

    assert tree.is_dir()
    assert machine.terminals
    assert [call.split()[0] for call in closing_calls()] == ["check"]


def test_unreviewed_closes_it_leaves_the_files_and_says_why_on_record(machine: Machine):
    begin(machine)
    closing_says(check="no answer: scratchpad/probe.py  5 B")

    assert act(machine, *CLOSE, "--unreviewed", "it hangs") == 0

    assert closing_calls() == []
    [record] = sessions.records()
    assert (record["state"], record["unreviewed"]) == ("closed", "it hangs")


def test_what_was_answered_for_goes_after_the_session_and_before_its_worktree(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    tree = begin(machine)
    (tree / ".env").write_text("only here", encoding="utf-8")
    rows = "gone: .env\nstays: odd.bin (who made it?)\nin all: 1 gone, 9 B"
    closing_says(apply=f'(tree / ".env").unlink(); print({rows!r})')

    assert act(machine, *CLOSE) == 0

    assert not tree.exists()
    assert not machine.running.get("job")
    said = capsys.readouterr().out
    assert "scratch: 1 gone, 9 B; stays: odd.bin (who made it?)" in said


def test_a_worktree_whose_files_could_not_be_taken_away_stays(machine: Machine):
    tree = begin(machine)
    (tree / ".env").write_text("only here", encoding="utf-8")
    closing_says(apply='print("not done: something uses it", file=sys.stderr); sys.exit(1)')

    assert act(machine, *CLOSE) == 0

    assert (tree / ".env").is_file()
    [record] = sessions.records()
    assert record["left"].startswith("worktree kept; ignored files")


def test_a_kept_worktree_is_not_reviewed_with_the_scratch(machine: Machine):
    begin(machine)
    closing_says()

    act(machine, *CLOSE, "--keep-worktree")

    assert [call.split()[0] for call in closing_calls()] == ["check", "apply"]
    assert not any("--worktree" in call for call in closing_calls())


def test_a_started_session_is_told_to_review_what_it_made(machine: Machine):
    begin(machine)
    assert "`closing.py list`" in machine.started[0][-1]


# --- the usage window and the contexts ----------------------------------------------------------------

HOUR = 3600


def status(
    session: str,
    used: float | None = None,
    resets: float = 0,
    context: float | None = None,
    week: float = 25,
    tokens: int | None = None,
) -> None:
    """What the status line of a session wrote. `resets` is in seconds from NOW."""
    folder = sessions.status_folder()
    folder.mkdir(parents=True, exist_ok=True)
    five = {"used_percentage": used, "resets_at": int(NOW + resets)}
    seven = {"used_percentage": week, "resets_at": int(NOW + 48 * HOUR)}
    limits = {} if used is None else {"five_hour": five, "seven_day": seven}
    said = {"rate_limits": limits, "context_window": {"used_percentage": context, "total_input_tokens": tokens}}
    (folder / f"{session}.json").write_text(json.dumps(said), encoding="utf-8")


def last_word(machine: Machine, minutes: float) -> None:
    """The transcript of the job was last written to that many minutes before NOW."""
    sessions.os.utime(machine.transcripts / f"{job_session()}.jsonl", (NOW - minutes * 60,) * 2)


def job_session() -> str:
    [record] = sessions.records()
    return record["session"]


def watched(
    machine: Machine, *words: str, then: Callable[[float], None] = lambda _passed: None, later: float = 0
) -> tuple[int, float]:
    """Runs `watch` on a clock that only its own waiting moves, `later` seconds after NOW. Returns its exit code and
    the seconds it took."""
    passed = [0.0]

    def sleep(seconds: float) -> None:
        passed[0] += seconds
        then(passed[0])

    args = sessions.build_parser().parse_args(["watch", *words])
    return sessions.watch(args, machine, clock=lambda: NOW + later + passed[0], sleep=sleep), passed[0]


def test_room_says_the_highest_number_of_the_newest_window_and_each_context(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    status("driver", 16, HOUR, context=56)
    status(job_session(), 22, HOUR, context=88.4)
    status("a-stranger", 97, -HOUR, context=99)

    out = room(machine, capsys)[1]

    assert "usage: 22% of the 5-hour window, which resets at " in out
    assert "context, compacted at 100%: this session 56%, job 88%" in out


def test_the_week_counts_only_from_sessions_that_were_answered_in_this_window(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    """It was set back before its end once, and files from before kept the higher number."""
    status("driver", 16, HOUR, week=25)
    status("from-before", 40, -48 * HOUR, week=96)
    assert "; 25% of the week, which ends " in room(machine, capsys)[1]


def paces(machine: Machine, *looks: tuple[float, float], hours_left: float = 48) -> str:
    """The word for the pace after `room`'s looks at the week: (minutes from NOW, per cent spent)."""
    found = None
    for minutes, used in looks:
        status("driver", 16, 4 * HOUR, week=used)
        path = sessions.status_folder() / "driver.json"
        said = json.loads(path.read_text(encoding="utf-8"))
        said["rate_limits"]["seven_day"]["resets_at"] = NOW + hours_left * HOUR
        path.write_text(json.dumps(said), encoding="utf-8")
        found = sessions.pace(NOW + minutes * 60)
    assert found is not None
    return found.word


def by_pace(**numbers: int) -> None:
    folder = sessions.config_file("parallel-agents-taudelta")
    folder.parent.mkdir(parents=True, exist_ok=True)
    rows = "".join(f"{key.replace('_', '-')} = {value}\n" for key, value in numbers.items())
    folder.write_text(f"[limits]\nby-pace = true\n{rows}", encoding="utf-8")


@pytest.mark.parametrize(
    ("looks", "word"),
    [
        (((0, 77), (30, 80)), "fast"),  # the evening it was made for: 11 hours left and 3% in half an hour
        (((0, 81), (90, 82)), "slow"),
        (((0, 80), (60, 82)), "even"),
        (((0, 77), (20, 80)), "even"),  # too soon to say
        (((0, 80), (30, 81)), "even"),  # one whole per cent may be a hundredth of one
        (((0, 70), (130, 81), (190, 82)), "slow"),  # what was spent more than two hours ago is no news
    ],
)
def test_the_pace_is_what_an_hour_spends_against_what_is_left_for_it(
    machine: Machine, looks: tuple[tuple[float, float], ...], word: str
):
    assert paces(machine, *looks, hours_left=11) == word


def test_a_lower_number_from_an_old_file_does_not_count_as_the_week(machine: Machine):
    assert paces(machine, (0, 80), (10, 21), (30, 81), hours_left=11) == "even"


def test_the_pace_moves_the_limits_only_where_the_config_says_so(machine: Machine):
    fast, slow = sessions.Pace("fast", ""), sessions.Pace("slow", "")
    assert sessions.paced(sessions.limits(), fast) == sessions.limits()
    by_pace(expensive_per_driver=3, expensive_on_machine=5)
    assert sessions.paced(sessions.limits(), None).on_machine == 5
    assert (sessions.paced(sessions.limits(), slow).per_driver, sessions.paced(sessions.limits(), slow).on_machine) == (
        6,
        10,
    )
    assert sessions.paced(sessions.limits(), fast).on_machine == 0


def test_a_start_is_refused_while_the_week_is_spent_too_fast(machine: Machine, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sessions, "pace", lambda _at: sessions.Pace("fast", "6.0% of the week an hour is spent"))
    sessions.need_room({}, "sonnet", False, False)
    by_pace()
    with pytest.raises(sessions.Refused, match=r"6\.0% of the week an hour"):
        sessions.need_room({}, "sonnet", False, False)
    sessions.need_room({}, "haiku", False, False)


def test_the_watch_says_once_that_the_pace_turned(
    machine: Machine, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    begin(machine)
    status("driver", 16, HOUR)
    by_pace()
    monkeypatch.setattr(sessions, "pace", lambda _at: sessions.Pace("fast", "too fast: start nothing"))
    assert watched(machine, "--hours", "0.1")[0] == 0
    assert "PACE: too fast: start nothing" in capsys.readouterr().out
    watched(machine, "--hours", "0.1")
    assert "PACE" not in capsys.readouterr().out


def test_room_says_nothing_of_usage_without_a_status_line_that_writes_it(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    assert "usage:" not in room(machine, capsys)[1]
    status("driver")
    (sessions.status_folder() / "half.json").write_text('{"rate_', encoding="utf-8")
    (sessions.status_folder() / "other.json").write_text("[]", encoding="utf-8")
    out = room(machine, capsys)[1]
    assert "usage:" not in out
    assert "context" not in out


def holds(session: str, tokens: int) -> None:
    folder = sessions.status_folder()
    folder.mkdir(parents=True, exist_ok=True)
    said = {"context_window": {"used_percentage": 10, "total_input_tokens": tokens}}
    (folder / f"{session}.json").write_text(json.dumps(said), encoding="utf-8")


def test_a_full_driver_is_not_told_to_hand_over(machine: Machine, capsys: pytest.CaptureFixture[str]):
    begin(machine)
    holds("driver", 900_000)

    assert "hand" not in room(machine, capsys)[1]
    watched(machine, "--hours", "0.1")
    assert "HAND" not in capsys.readouterr().out


def test_room_does_not_take_the_old_windows_number_for_the_new_one(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    status("driver", 97, -60)
    out = room(machine, capsys)[1]
    assert "97%" not in out
    assert "nothing is known of a new one" in out


def test_watch_ends_when_the_window_passes_the_mark(machine: Machine, capsys: pytest.CaptureFixture[str]):
    status("driver", 80, HOUR)
    assert watched(machine, then=lambda passed: status("another", 95 if passed >= 60 else 90, HOUR)) == (0, 60)
    assert "WINDOW: 95% used" in capsys.readouterr().out


def test_watch_ends_at_the_reset_though_nobody_reports_a_new_window(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    status("driver", 96, 600)
    code, took = watched(machine, "--reset")
    assert (code, 660 < took <= 680) == (0, True)
    assert "RESET:" in capsys.readouterr().out


def test_watch_started_after_a_reset_waits_for_the_new_windows_numbers(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    """Only the old window's exist then, and its 97% is no reason to stop."""
    status("driver", 97, -HOUR)
    assert watched(machine, then=lambda passed: status("driver", 96, 4 * HOUR) if passed >= 100 else None) == (0, 100)
    assert "WINDOW: 96% used" in capsys.readouterr().out


def test_waiting_for_a_reset_that_has_been_ends_at_once(machine: Machine):
    status("driver", 97, -HOUR)
    assert watched(machine, "--reset") == (0, 0)


def test_watch_names_the_session_that_nears_its_compaction_and_no_stranger(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    status("driver", 5, HOUR, context=90)
    status("a-stranger", 5, HOUR, context=99)
    job = job_session()
    last_word(machine, 0)
    marks = ("--context", "this session=93")
    assert watched(machine, *marks, then=lambda passed: status(job, 5, HOUR, context=80 + passed / 20)) == (0, 100)
    assert "CONTEXT: near compaction: job 85%" in capsys.readouterr().out


def test_watch_gives_up_after_its_hours(machine: Machine, capsys: pytest.CaptureFixture[str]):
    status("driver", 5, 9 * HOUR)
    assert watched(machine, "--hours", "1") == (1, HOUR)
    assert "nothing in 1 hours" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("words", "why"),
    [((), "nothing to watch"), (("--context", "lots"), "takes a number")],
)
def test_watch_refuses_what_could_never_end_it(machine: Machine, words: tuple[str, ...], why: str):
    with pytest.raises(sessions.Refused, match=why):
        watched(machine, *words)


def test_watch_goes_on_past_a_mark_for_a_session_that_is_not_open(machine: Machine, capsys: pytest.CaptureFixture[str]):
    """Closing one session ended the watching of all the others, which were named on the same command line."""
    begin(machine)
    status("driver", 5, HOUR, context=10)
    status(job_session(), 5, HOUR, context=80)
    last_word(machine, 0)
    capsys.readouterr()

    assert watched(machine, "--context", "closed=90", "--context", "job=75") == (0, 0)

    out = capsys.readouterr().out
    assert out.count("no open session of this job is called closed;") == 1
    assert "CONTEXT: near compaction: job 80%" in out


# --- a session of the job that nobody has settled -------------------------------------------------------


def writes_to_its_starter(machine: Machine) -> None:
    call = {"type": "tool_use", "name": "SendMessage", "input": {"to": "the driver"}}
    machine.say(job_session(), "assistant", "cccccccc", message={"content": [call]})


def waits_for_its_own_command(machine: Machine) -> None:
    machine.say(job_session(), "user", "cccccccc", toolUseResult={"backgroundTaskId": "b1"})
    check_in = "<task-notification>\n<task-id>b1</task-id>\n<summary>still running</summary>\n</task-notification>"
    machine.say(job_session(), "user", "dddddddd", text=check_in)


def its_command_ended(machine: Machine) -> None:
    waits_for_its_own_command(machine)
    note = "<task-notification>\n<task-id>b1</task-id>\n<status>completed</status>\n</task-notification>"
    machine.say(job_session(), "user", "ffffffff", text=note)


def waits_on_its_own_context(machine: Machine, command: str = 'python3 "x/sessions.py" wait --own') -> None:
    """A background command runs and the turn is over: `claude agents` says busy, its process file says shell."""
    session = job_session()
    call = {"type": "tool_use", "id": "u1", "name": "PowerShell", "input": {"command": command}}
    machine.say(session, "assistant", "cccccccc", message={"content": [call]})
    answer = {"type": "tool_result", "tool_use_id": "u1"}
    machine.say(session, "user", "dddddddd", message={"content": [answer]}, toolUseResult={"backgroundTaskId": "w1"})
    ends_with(machine, DONE)
    folder = sessions.config_folder() / "sessions"
    folder.mkdir(parents=True, exist_ok=True)
    said = {"sessionId": session, "status": "shell"}
    (folder / "2.json").write_text(json.dumps(said), encoding="utf-8")
    machine.running[session]["status"] = "busy"
    [terminal] = machine.terminals.values()
    terminal["status"] = {"state": "working"}


@pytest.mark.parametrize(
    ("command", "at_work"),
    [
        ('python3 "x/sessions.py" wait --own', False),
        ("& python3 x/sessions.py wait --own --hours 12", False),
        ("python3 x/sessions.py wait", True),
        ("python3 x/sessions.py wait --own; pytest", True),
        ("pytest", True),
    ],
)
def test_a_sessions_wait_on_its_own_context_is_no_work_and_keeps_it_open_for_nobody(
    machine: Machine, capsys: pytest.CaptureFixture[str], command: str, at_work: bool
):
    begin(machine)
    waits_on_its_own_context(machine, command)
    last_word(machine, 25)

    out = room(machine, capsys)[1]

    assert ("expensive  sonnet: the session" in out) == at_work
    assert ("not settled: job: delivered" in out) != at_work
    mark = sessions.reading(machine.transcripts / f"{job_session()}.jsonl").mark
    words = ("close", "job", "--read", mark, "--verdict", "enough", "--nothing-left")
    if at_work:
        with pytest.raises(sessions.Refused, match="not at rest: working"):
            act(machine, *words)
    else:
        assert act(machine, *words) == 0


def test_the_wait_on_its_own_context_says_nothing_of_the_window_or_of_other_sessions(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    delivers(machine)
    last_word(machine, 25)
    status(job_session(), 5, HOUR, context=99)
    status("driver", 99, 30, context=74)
    capsys.readouterr()

    assert watched(machine, "--own", "--hours", "0.1")[0] == 1
    assert "nothing in" in capsys.readouterr().out

    status("driver", 99, 30, context=76)
    assert watched(machine, "--own")[0] == 0
    said = "CONTEXT: near compaction: this session 76%: commit, make your plan true, and let it come\n"
    assert capsys.readouterr().out == said


def delivers(machine: Machine) -> None:
    ends_with(machine, DONE)


def test_wait_says_nothing_of_its_own_context_unless_asked(machine: Machine, capsys: pytest.CaptureFixture[str]):
    begin(machine)
    status("driver", 5, 9 * HOUR, context=99)
    capsys.readouterr()

    watched(machine, "--hours", "0.1")
    assert "CONTEXT" not in capsys.readouterr().out


def works(machine: Machine) -> None:
    ends_with(machine, DONE)
    machine.running[job_session()]["status"] = "busy"


def died(machine: Machine) -> None:
    del machine.running[job_session()]


def never_began(machine: Machine) -> None:
    [record] = sessions.records()
    sessions.save({**record, "started": sessions.datetime.fromtimestamp(NOW - 25 * 60, sessions.UTC).isoformat()})
    del machine.running[record["session"]]


def asks_in_its_reply(machine: Machine) -> None:
    ends_with(machine, "Both work.\n\n**Which port should it use?**\n")


def rests_by_its_own_word(machine: Machine) -> None:
    ends_with(machine, "Pushed.\n\nRESTING: the pull request is open, until it is merged")


def nothing_more(_machine: Machine) -> None:
    pass


@pytest.mark.parametrize(
    ("change", "minutes", "said"),
    [
        (delivers, 25, "delivered 25 minutes ago, not closed"),
        (delivers, 5, None),
        (nothing_more, 25, "stopped 25 minutes ago, says nothing"),
        (asks_in_its_reply, 2, "asks, 2 minutes ago: Which port should it use?"),
        (rests_by_its_own_word, 180, None),
        (writes_to_its_starter, 25, None),
        (writes_to_its_starter, 180, "waits since 3 hours ago"),
        (waits_for_its_own_command, 25, None),
        (its_command_ended, 25, "stopped 25 minutes ago"),
        (works, 25, None),
        (died, 25, "its process is gone"),
    ],
)
def test_a_session_nobody_settled_is_named_by_room_and_ends_the_watch(
    machine: Machine, capsys: pytest.CaptureFixture[str], change: Callable[[Machine], None], minutes: int, said: str
):
    begin(machine)
    change(machine)
    last_word(machine, minutes)
    capsys.readouterr()

    out = room(machine, capsys)[1]

    assert (f"not settled: job: {said}" in out) if said else ("not settled" not in out)
    if said:
        assert watched(machine) == (0, 0)
        assert f"SESSION: job: {said}" in capsys.readouterr().out


def test_wait_says_a_thing_once_and_again_when_it_is_another(machine: Machine, capsys: pytest.CaptureFixture[str]):
    begin(machine)
    delivers(machine)
    last_word(machine, 25)
    status("driver", 5, 9 * HOUR, context=91)
    short = ("--hours", "0.1", "--context", "this session=85")
    assert watched(machine, *short)[0] == 0
    said = capsys.readouterr().out
    assert "SESSION: job: delivered" in said
    assert "CONTEXT: near compaction: this session 91%" in said

    assert watched(machine, *short)[0] == 1
    assert watched(machine, *short, "--again")[0] == 0

    status("driver", 96, 9 * HOUR, context=96)
    machine.say(job_session(), "assistant", "ffffffff", text="LEFT: nothing")
    last_word(machine, 20)
    capsys.readouterr()
    assert watched(machine, *short)[0] == 0
    assert [line.split(":")[0] for line in capsys.readouterr().out.splitlines()] == ["WINDOW", "CONTEXT", "SESSION"]


def compacted(machine: Machine, *, by_hand: bool) -> None:
    """What a compaction writes: the summary it goes on from, and the command's own lines when one was typed."""
    machine.say(job_session(), "user", "11111111", isCompactSummary=True, message={"content": "This session is..."})
    for mark, words in (("22222222", "<command-name>/compact</command-name>"), ("33333333", "<local-command-stdout>")):
        if by_hand:
            machine.say(job_session(), "user", mark, message={"content": words})
    last_word(machine, 15)  # long enough after the rest began, and after the ten minutes of grace


@pytest.mark.parametrize("by_hand", [False, True])
def test_a_compaction_is_no_word_of_a_session(machine: Machine, capsys: pytest.CaptureFixture[str], by_hand: bool):
    """A resting one was reported again after each, and the mark of the reply that was read no longer fitted."""
    begin(machine)
    stamp = sessions.datetime.fromtimestamp(NOW - HOUR, sessions.UTC).isoformat()
    machine.say(job_session(), "assistant", "eeeeeeee", text=DONE, timestamp=stamp)
    [record] = sessions.records()
    sessions.save({**record, "resting": {"for": "the person", "since": NOW - 30 * 60}})

    compacted(machine, by_hand=by_hand)

    assert "not settled" not in room(machine, capsys)[1]
    assert sessions.reading(sessions.transcript(job_session()))[0] == "eeeeeeee"
    sessions.save({**record, "resting": None})
    assert "not settled: job: delivered 60 minutes ago" in room(machine, capsys)[1]


def test_wait_knows_this_session_by_its_own_name(machine: Machine):
    status("driver", 5, 9 * HOUR, context=91)
    assert watched(machine, "--hours", "0.1", "--context", "the driver=93")[0] == 1
    assert watched(machine, "--hours", "0.1", "--context", "the driver=91")[0] == 0


def test_a_session_whose_task_never_arrived_is_named(machine: Machine, capsys: pytest.CaptureFixture[str]):
    """Its tab waited at a question of Claude Code's, twice on 2026-12-25."""
    begin(machine)
    never_began(machine)
    (machine.transcripts / f"{job_session()}.jsonl").unlink()
    assert "not settled: job: never began, 25 minutes after its start" in room(machine, capsys)[1]


def test_one_that_was_told_to_wait_is_named_again_only_after_it_delivered_again(
    machine: Machine, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    begin(machine)
    ends_with(machine, DONE)
    with monkeypatch.context() as at:
        at.setattr(sessions.time, "time", lambda: NOW - 60 * 60)
        assert act(machine, "rest", "job", "--for", "the user's answer") == 0
    last_word(machine, 58)  # what it answered when it was told
    assert "not settled" not in room(machine, capsys)[1]
    act(machine, "tree", "--why")
    assert "rests: waits for the user's answer" in capsys.readouterr().out

    last_word(machine, 20)
    assert "delivered 20 minutes ago" in room(machine, capsys)[1]

    last_word(machine, 58)
    act(machine, "rest", "job", "--over")
    assert "delivered 58 minutes ago" in room(machine, capsys)[1]


def rested_since(machine: Machine, monkeypatch: pytest.MonkeyPatch, hours: float) -> None:
    with monkeypatch.context() as at:
        at.setattr(sessions.time, "time", lambda: NOW - hours * HOUR)
        assert act(machine, "rest", "job", "--for", "the user's answer") == 0


def test_a_rest_runs_out_even_where_the_last_reply_has_no_list(
    machine: Machine, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    """What the user typed into it, and what it answered, can end without the LEFT list."""
    begin(machine)
    ends_with(machine, "Yes, that is so.")
    rested_since(machine, monkeypatch, 5)
    last_word(machine, 299)

    assert "not settled: job: rests 5 h for the user's answer" in room(machine, capsys)[1]


@pytest.mark.parametrize(("reply", "left"), [(DONE, "--left-as-said"), ("Built.\n\nLEFT: nothing", "--nothing-left")])
def test_room_and_job_lead_with_the_command_that_closes_a_finished_one(
    machine: Machine, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, reply: str, left: str
):
    monkeypatch.setattr(sessions.time, "time", lambda: NOW)  # `job` reads the clock itself
    begin(machine)
    ends_with(machine, reply)
    last_word(machine, 25)
    command = f"`close job --read eeeeeeee --verdict <enough|fell-short|more-than-needed> {left}`"

    assert room(machine, capsys)[1].startswith("finished, close now: job")
    assert command in room(machine, capsys)[1]
    act(machine, "job")
    said = capsys.readouterr().out
    assert said.startswith("finished, close now: job")
    assert command in said


def test_nothing_new_starts_while_a_finished_one_is_neither_closed_nor_resting(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(sessions.time, "time", lambda: NOW)  # `start` reads the clock itself
    begin(machine)
    ends_with(machine, DONE)
    last_word(machine, 25)

    with pytest.raises(sessions.Refused, match="close job --read eeeeeeee"):
        begin_second(machine)
    assert len(machine.started) == 1

    rested_since(machine, monkeypatch, 5)
    last_word(machine, 299)
    with pytest.raises(sessions.Refused, match="close job"):
        begin_second(machine)

    act(machine, "rest", "job", "--for", "the user's answer")
    begin_second(machine)
    assert len(machine.started) == 2


def test_room_says_how_many_started_sessions_work_rest_and_only_stand_open(
    machine: Machine, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    begin(machine)
    ends_with(machine, DONE)
    last_word(machine, 25)
    said = "started sessions open: {} working, {} asking, {} resting, {} idle"

    assert said.format(0, 0, 0, 1) in room(machine, capsys)[1]
    rested_since(machine, monkeypatch, 1)
    last_word(machine, 59)
    assert said.format(0, 0, 1, 0) in room(machine, capsys)[1]
    machine.running[job_session()]["status"] = "busy"
    assert said.format(1, 0, 0, 0) in room(machine, capsys)[1]


def test_only_its_starter_can_let_a_session_rest(machine: Machine, another: Callable[[], None]):
    begin(machine)
    another()
    with pytest.raises(sessions.Refused, match="does not drive job"):
        act(machine, "rest", "job", "--for", "x")


def begin_second(machine: Machine) -> None:
    where = ("--folder", str(machine.repo), "--model", "sonnet", "--effort", "medium", "--task", "do it")
    assert act(machine, "start", "second", *where) == 0


@pytest.mark.parametrize("change", [no_list, has_unsaved_work])
def test_what_a_gone_driver_left_unsettled_becomes_the_next_ones_in_that_repository(
    machine: Machine,
    another: Callable[[], None],
    capsys: pytest.CaptureFixture[str],
    change: Callable[[Machine], None],
):
    tree = begin(machine)
    ends_with(machine, DONE)
    rests(machine, 2 * HOUR, seen=False)
    change(machine)
    another()

    begin_second(machine)

    assert "yours now: job (the session that started it is gone)" in capsys.readouterr().out
    assert tree.is_dir()
    record = next(r for r in sessions.records() if r["name"] == "job")
    assert (record["state"], record["driver"], record["taken_from"]) == ("open", "other", "driver")
    with pytest.raises(sessions.Refused, match="job is still open"):
        act(machine, "finish")


def test_what_rests_waits_with_the_next_driver_and_is_not_closed(
    machine: Machine, another: Callable[[], None], capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    ends_with(machine, DONE)
    rests(machine, 2 * HOUR, seen=False)
    act(machine, "rest", "job", "--for", "the user's answer")
    another()

    begin_second(machine)

    assert "it waits for the user's answer" in capsys.readouterr().out
    assert "t1" in machine.terminals


def test_a_session_that_only_tidies_takes_nothing_over(machine: Machine, another: Callable[[], None]):
    begin(machine)
    no_list(machine)
    rests(machine, 2 * HOUR, seen=False)
    another()

    act(machine, "tidy")

    assert sessions.records()[0]["driver"] == "driver"


# --- a session that never began ------------------------------------------------------------------------


def trust(machine: Machine, folder: Path, accepted: bool) -> None:
    home = Path(sessions.os.environ["CLAUDE_CONFIG_DIR"])
    home.mkdir(parents=True, exist_ok=True)
    said = {"projects": {folder.as_posix(): {"hasTrustDialogAccepted": accepted}}}
    (home / ".claude.json").write_text(json.dumps(said), encoding="utf-8")


def test_nothing_is_started_where_claude_code_would_first_ask_a_person(machine: Machine):
    trust(machine, machine.repo, accepted=False)
    with pytest.raises(sessions.Refused, match=r"does not trust .* yet: the user has to start it there once"):
        begin(machine)
    assert machine.started == []
    assert sessions.records() == []
    assert not (machine.repo / ".claude" / "worktrees").exists()


def test_a_folder_inside_a_trusted_one_is_trusted(machine: Machine):
    trust(machine, machine.repo.parent, accepted=True)
    begin(machine)
    assert len(machine.started) == 1


def ended_before_it_began(machine: Machine, tab: bool) -> Path:
    tree = begin(machine)
    (machine.transcripts / f"{job_session()}.jsonl").unlink()
    machine.running.pop(job_session())
    machine.terminals["t1"]["state"] = "ended"
    if not tab:
        machine.terminals.clear()
    return tree


@pytest.mark.parametrize("tab", [True, False])
def test_a_session_that_never_began_is_closed_without_a_reply_or_a_review(machine: Machine, tab: bool):
    tree = ended_before_it_began(machine, tab)
    closing_says(check="this session is not known here")

    assert act(machine, "close", "job", "--verdict", "enough", "--nothing-left") == 0

    assert not tree.exists()
    assert machine.terminals == {}
    assert sessions.records()[0]["state"] == "closed"


def test_closing_names_the_answers_that_the_session_never_called_done(
    machine: Machine, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    ended_before_it_began(machine, tab=False)
    own = sessions.records()[0]["session"]
    closing_says(check="this session is not known here")
    desk = tmp_path / "state/plan-conveyor/desk/bakery-1"
    (desk / "receipts").mkdir(parents=True)
    (desk / "desk.json").write_text(json.dumps({"repo": "bakery"}), encoding="utf-8")
    said = {
        "1": {"by": own, "state": "doing", "doing": "The stones are cut."},
        "2": {"by": own, "state": "done"},
        "3": {"by": "another", "state": "doing"},
        "4": {"state": "read"},
    }
    for number, receipt in said.items():
        (desk / f"receipts/{number}.json").write_text(json.dumps(receipt), encoding="utf-8")
    (desk / "receipts/5.json").write_text("half a fi", encoding="utf-8")

    assert act(machine, "close", "job", "--verdict", "enough", "--nothing-left") == 0

    named = [line for line in capsys.readouterr().out.splitlines() if "an answer of the user's" in line]
    assert len(named) == 1
    assert named[0].endswith("1 in bakery: The stones are cut.")


def test_one_that_never_began_and_still_waits_in_its_tab_stays(machine: Machine):
    ended_before_it_began(machine, tab=True)
    machine.terminals["t1"]["state"] = "live"
    with pytest.raises(sessions.Refused, match="transcript was not found"):
        act(machine, "close", "job", "--verdict", "enough", "--nothing-left")


def test_work_in_the_worktree_of_one_that_never_began_keeps_it(machine: Machine):
    tree = ended_before_it_began(machine, tab=False)
    uncommitted(machine, tree)
    with pytest.raises(sessions.Refused, match="uncommitted"):
        act(machine, "close", "job", "--verdict", "enough", "--nothing-left")


def test_tidy_closes_one_that_never_began_when_its_starter_is_gone(machine: Machine, another: Callable[[], None]):
    tree = ended_before_it_began(machine, tab=False)
    record = sessions.records()[0]
    sessions.save({**record, "started": "2026-12-01T00:00:00+00:00"})
    another()
    act(machine, "tidy")
    assert not tree.exists()


@pytest.mark.parametrize("files", [0, 2])
def test_a_worktree_its_session_took_out_of_git_goes_when_no_file_is_in_it(machine: Machine, files: int):
    tree = begin(machine)
    git(machine.repo, "worktree", "unlock", str(tree))
    git(machine.repo, "worktree", "remove", "--force", str(tree))
    git(machine.repo, "branch", "-D", "worktree-job")
    (tree / "deep" / "er").mkdir(parents=True)
    for number in range(files):
        (tree / "deep" / f"{number}.txt").write_text("x", encoding="utf-8")
    (machine.repo / "new.txt").write_text("the user's own change in the checkout around it", encoding="utf-8")

    assert act(machine, *CLOSE) == 0

    assert tree.exists() is bool(files)
    left = sessions.records()[0]["left"]
    assert ("holds 2 files" in left) if files else (left == "worktree and branch were gone already")


# --- a worktree that is in use --------------------------------------------------------------------------


def test_a_worktree_somebody_uses_stays_whole_and_the_user_of_it_is_named(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    tree = begin(machine)
    git(tree, "commit", "-q", "--allow-empty", "-m", "done")
    git(tree, "push", "-q", "origin", "HEAD:main")
    sessions.LEFTOVERS.write_text("import sys\nprint(f'process 7 (pwsh.exe) of this session: {sys.argv[1]}')\n")
    if sys.platform == "win32":
        user = subprocess.Popen([sys.executable, "-c", "input()"], cwd=tree, stdin=subprocess.PIPE)
    else:  # only Windows refuses by itself
        user = None
        monkeypatch.setattr(sessions, "move_away", lambda *_: None)
    try:
        assert act(machine, *CLOSE) == 0
    finally:
        if user:
            user.communicate(b"\n")

    said = capsys.readouterr().out
    assert "worktree kept, whole, at" in said
    assert "process 7 (pwsh.exe) of this session: --who" in said
    assert (tree / ".gitignore").is_file()
    assert git(tree, "status", "--porcelain") == ""
    assert "locked" not in git(machine.repo, "worktree", "list", "--porcelain")  # so that a clean-up takes it later


def test_what_cannot_be_deleted_is_counted_and_git_and_the_branch_are_done_with(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
):
    tree = begin(machine)
    (tree / ".venv").mkdir()
    held = tree / ".venv" / "held.pyd"
    held.write_text("x", encoding="utf-8")
    unlink = Path.unlink

    def refuses(path: Path, missing_ok: bool = False) -> None:
        if path.name == held.name:
            raise OSError("in use")
        unlink(path, missing_ok)

    monkeypatch.setattr(sessions.Path, "unlink", refuses)

    assert act(machine, *CLOSE) == 0

    [left] = list(tree.parent.iterdir())
    assert left.name.startswith(".going-job-")
    assert [path.name for path in left.rglob("*") if path.is_file()] == ["held.pyd"]
    assert "worktree and branch removed; 1 files could not be deleted" in sessions.records()[0]["left"]
    assert git(machine.repo, "branch", "--list", "worktree-job") == ""


def test_deleting_takes_read_only_files_and_long_paths_and_follows_no_link(tmp_path: Path):
    top, outside = tmp_path / "top", tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("x", encoding="utf-8")
    deep = sessions.long(top.joinpath(*["a" * 60] * 5))
    deep.mkdir(parents=True)
    (deep / "locked.txt").write_text("x", encoding="utf-8")
    (deep / "locked.txt").chmod(0o444)
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(top / "link"), str(outside)], check=True, capture_output=True)
    else:
        (top / "link").symlink_to(outside)

    assert sessions.delete(top) == 0

    assert not top.exists()
    assert (outside / "keep.txt").is_file()


def test_a_folder_that_is_gone_leaves_no_record_and_no_branch(machine: Machine):
    tree = begin(machine)
    shutil.rmtree(tree)

    assert act(machine, *CLOSE) == 0

    assert "worktrees/job" not in git(machine.repo, "worktree", "list", "--porcelain")
    assert git(machine.repo, "branch", "--list", "worktree-job") == ""


def test_a_shell_inside_the_worktree_is_told_to_leave_it_before_anything_ends(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
):
    tree = begin(machine)
    monkeypatch.chdir(tree)
    with pytest.raises(sessions.Refused, match="this shell stands in its worktree"):
        act(machine, *CLOSE)
    assert "t1" in machine.terminals


# --- one level, one page, and what a merge ends ----------------------------------------------------------


def test_one_that_rests_until_a_merge_is_named_when_it_comes(
    machine: Machine, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    tree = begin(machine)
    until = ("rest", "job", "--until-merged", "worktree-job")
    with pytest.raises(sessions.Refused, match="holds no commit of its own"):
        act(machine, *until)
    with pytest.raises(sessions.Refused, match="there is no branch other"):
        act(machine, "rest", "job", "--until-merged", "other")
    unpushed(machine, tree)
    git(tree, "push", "-q", "origin", "HEAD:pr/job")  # pushed is not merged
    ends_with(machine, DONE)
    last_word(machine, 25)
    assert watched(machine)[0] == 0
    monkeypatch.setattr(sessions.time, "time", lambda: NOW)
    assert act(machine, *until) == 0
    capsys.readouterr()

    assert "not settled" not in room(machine, capsys)[1]
    assert watched(machine, "--hours", "0.1")[0] == 1
    git(machine.repo, "merge", "-q", "--squash", "worktree-job")
    git(machine.repo, "commit", "-q", "-m", "work (#1)")
    git(machine.repo, "push", "-q")
    assert watched(machine, "--hours", "0.1")[0] == 0
    assert "SESSION: job: worktree-job is merged: `read` it and `close` it" in capsys.readouterr().out


def test_what_the_user_typed_into_a_session_reaches_its_driver_word_for_word(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    queued = {"type": "queued_command", "origin": {"kind": "human"}, "prompt": "no tables,\nplease"}
    machine.say(job_session(), "attachment", "dddddddd", attachment=queued)
    note = {**queued, "prompt": "<hc>t2 is blocked</hc>"}  # Herdr types that, and Claude Code cannot tell
    machine.say(job_session(), "attachment", "dddddddd", attachment=note)
    act(machine, "job")
    assert "the user typed into it, 1 in all (`read` has them); last: no tables, please\n" in capsys.readouterr().out
    assert watched(machine, "--hours", "0.1")[0] == 0
    assert "USER, into job: no tables,\nplease" in capsys.readouterr().out
    assert watched(machine, "--hours", "0.1")[0] == 1
    act(machine, "read", "job")
    assert "the user typed into it:\n> no tables,\n> please\n" in capsys.readouterr().out


def close_as_said(machine: Machine) -> int:
    return act(machine, "close", "job", "--read", "eeeeeeee", "--verdict", "enough", "--left-as-said")


def test_the_list_of_the_last_reply_is_taken_and_its_plans_have_to_be_committed(
    machine: Machine, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    machine.say(job_session(), "assistant", "eeeeeeee", text="Built it.")
    with pytest.raises(sessions.Refused, match="no list headed LEFT"):
        close_as_said(machine)
    ends_with(machine, "LEFT:\n- macOS: `plans/ci.md`\n- a name: names.md in the store\n- for you: merge")
    with pytest.raises(sessions.Refused) as refusal:
        close_as_said(machine)
    assert [reason.split(",")[0] for reason in refusal.value.args] == [
        "it leaves plans/ci.md",
        "it leaves names.md",
    ]

    for folder, name in ((machine.repo, "plans/ci.md"), (tmp_path / "plans", "app/names.md")):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("x", encoding="utf-8")
        if folder != machine.repo:
            git(folder, "init", "-q")
        git(folder, "add", ".")
        git(folder, "commit", "-q", "-m", "x")
    assert close_as_said(machine) == 0
    assert "left by job: for you: merge" in capsys.readouterr().out
    assert len(sessions.records()[0]["open_items"]) == 3


def test_a_started_session_starts_none_and_is_told_whom_to_ask(machine: Machine, monkeypatch: pytest.MonkeyPatch):
    begin(machine)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", job_session())
    with pytest.raises(sessions.Refused, match=r'"the driver" started you, .* ask that one for a session beside you'):
        begin_second(machine)
    assert len(machine.started) == 1


def test_a_job_is_one_page_and_can_be_adopted_when_its_driver_is_gone(
    machine: Machine, another: Callable[[], None], tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    brief = tmp_path / "brief.md"
    brief.write_text("do it", encoding="utf-8")
    where = ("--folder", str(machine.repo), "--model", "sonnet", "--effort", "medium")
    act(machine, "start", "job", *where, "--task-file", str(brief))
    ends_with(machine, DONE)
    capsys.readouterr()
    act(machine, "job")
    page = capsys.readouterr().out
    assert f"asked: {brief}" in page
    assert "  finished" in page
    assert "left: macOS is untested: plans/ci.md" in page

    running = dict(machine.running)
    another()
    machine.running["driver"] = running["driver"]
    with pytest.raises(sessions.Refused, match="still runs"):
        act(machine, "adopt", "job")
    del machine.running["driver"]
    assert act(machine, "adopt", "job") == 0
    assert "Write to job first" in capsys.readouterr().out
    assert (sessions.records()[0]["driver"], sessions.records()[0]["taken_from"]) == ("other", "driver")


def test_the_list_spends_one_line_on_a_session_at_work(machine: Machine, capsys: pytest.CaptureFixture[str]):
    has_unsaved = begin(machine)
    uncommitted(machine, has_unsaved)
    machine.running[job_session()]["status"] = "busy"
    capsys.readouterr()
    act(machine, "list")
    assert capsys.readouterr().out == "job  sonnet/medium  app  busy, works\n"


# --- what nobody says again, and who nobody drives ---------------------------------------------------


def delivered(machine: Machine, hours: float) -> None:
    ends_with(machine, DONE)
    last_word(machine, hours * 60)


def parked(machine: Machine, monkeypatch: pytest.MonkeyPatch, hours: float, what: str) -> None:
    with monkeypatch.context() as at:
        at.setattr(sessions.time, "time", lambda: NOW - hours * HOUR)
        assert act(machine, "rest", "job", "--for", what) == 0


def test_wait_says_an_unsettled_one_again_after_some_hours(machine: Machine, capsys: pytest.CaptureFixture[str]):
    begin(machine)
    delivered(machine, 1)
    short = ("--hours", "0.1")
    assert watched(machine, *short)[0] == 0
    assert watched(machine, *short, later=HOUR)[0] == 1
    capsys.readouterr()

    assert watched(machine, *short, later=5 * HOUR)[0] == 0

    assert "SESSION: job: delivered" in capsys.readouterr().out


def test_wait_says_a_finished_one_that_was_parked_hours_ago(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    delivered(machine, 11)
    parked(machine, monkeypatch, 10, "the user's answer to 650")

    assert watched(machine, "--hours", "0.1")[0] == 0

    assert "SESSION: job: delivered, and rests 10 h for the user's answer to 650" in capsys.readouterr().out


@pytest.fixture
def office(machine: Machine, monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    """From here on the head office runs the script, and the one that started things goes on running."""

    def switch() -> None:
        machine.running["office"] = {"sessionId": "office", "pid": 4, "name": "plans"}
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "office")
        mark = sessions.office_file("office")
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text("{}", encoding="utf-8")

    return switch


def job_is_over(machine: Machine) -> None:
    [record] = sessions.records()
    sessions.save({**record, "finished": sessions.now()})


def starter_delivered_its_own(machine: Machine) -> None:
    [record] = sessions.records()
    starter = {**record, "name": "starter", "session": "driver", "driver": None, "handed_by": "someone"}
    sessions.save({**starter, "terminal": "t8", "worktree": None})
    machine.say("driver", "assistant", "cccccccc", text="Done.\n\nLEFT: nothing")
    sessions.os.utime(machine.transcripts / "driver.jsonl", (NOW - HOUR,) * 2)


def starter_is_gone(machine: Machine) -> None:
    del machine.running["driver"]


@pytest.mark.parametrize(
    ("change", "hours", "said"),
    [
        pytest.param(None, 10, "started by the driver", id="parked-for-a-day"),
        pytest.param(None, 0.3, None, id="just-delivered-to-a-driver-that-runs"),
        pytest.param(job_is_over, 0.3, "nobody drives it: the job that started it is over", id="job-over"),
        pytest.param(starter_delivered_its_own, 0.3, "nobody drives it: starter has delivered", id="starter-done"),
        pytest.param(starter_is_gone, 0.3, "nobody drives it: the session that started it is gone", id="gone"),
    ],
)
def test_the_head_office_sees_what_is_finished_and_what_nobody_drives_with_what_it_left(
    machine: Machine,
    office: Callable[[], None],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    change: Callable[[Machine], None] | None,
    hours: float,
    said: str | None,
):
    begin(machine)
    delivered(machine, hours)
    if change:
        change(machine)
    office()

    pages = [room(machine, capsys)[1]]
    with monkeypatch.context() as at:
        at.setattr(sessions.time, "time", lambda: NOW)
        act(machine, "job")
    pages.append(capsys.readouterr().out)

    for page in pages:
        if said is None:
            assert "put to the user" not in page
        else:
            assert "put to the user" in page
            assert said in page
            assert "    left: macOS is untested: plans/ci.md" in page


def test_only_the_head_office_is_told_of_other_drivers_sessions(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    delivered(machine, 10)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "stranger")

    assert "put to the user" not in room(machine, capsys)[1]


def test_the_head_offices_wait_names_them_and_again_hours_later(
    machine: Machine, office: Callable[[], None], capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    delivered(machine, 10)
    office()
    status("office", 5, 90 * HOUR, context=10)
    short = ("--hours", "0.1")

    assert watched(machine, *short)[0] == 0
    said = capsys.readouterr().out
    assert "LOOSE: job (started by the driver" in said
    assert "left: a name to pick" in said
    assert watched(machine, *short, later=HOUR)[0] == 1
    assert watched(machine, *short, later=5 * HOUR)[0] == 0


@pytest.mark.parametrize("change", [job_is_over, starter_delivered_its_own])
def test_one_that_nobody_drives_can_be_adopted_while_its_starter_still_runs(
    machine: Machine, office: Callable[[], None], change: Callable[[Machine], None]
):
    begin(machine)
    delivered(machine, 1)
    change(machine)
    office()

    assert act(machine, "adopt", "job") == 0

    record = next(r for r in sessions.records() if r["name"] == "job")
    assert (record["driver"], record["finished"]) == ("office", None)


def test_a_session_in_the_same_repository_is_given_one_whose_job_is_over(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    tree = begin(machine)
    ends_with(machine, DONE)
    uncommitted(machine, tree)
    rests(machine, 2 * HOUR, seen=True)
    job_is_over(machine)
    machine.running["other"] = {"sessionId": "other", "pid": 3, "name": "another session"}
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "other")

    sessions.tidy_up(machine, drives_in=str(machine.repo))

    assert "yours now: job (that job is over)" in capsys.readouterr().out
    [record] = sessions.records()
    assert (record["driver"], record["finished"]) == ("other", None)


# --- no session ends before it wrote down what it knows --------------------------------------------


def did(tmp_path: Path, *rows: str) -> Path:
    """A transcript of the named steps: `ask` of another session, `edit`, `commit`, `harvest`, a typed
    `command`, or a run of one of the harvest's scripts."""
    tool = {
        "edit": ("Edit", {}),
        "harvest": ("Skill", {"skill": "session-harvest"}),
        "commit": ("Bash", {"command": "git commit -m findings"}),
        "checkpoint": ("Bash", {"command": "python3 ~/.agents/skills/session-harvest/scripts/checkpoint.py"}),
        "sweep": ("PowerShell", {"command": "$h='x/scripts/harvest.py'; python3 $h sweep"}),
        "closing": ("Bash", {"command": 'C=x/scripts/closing.py; python3 $C answer "drop *: probes"'}),
        "listing": ("Bash", {"command": "python3 x/scripts/closing.py list"}),
    }
    lines: list[dict[str, object]] = []
    for row in rows:
        if row == "ask":
            lines.append({"type": "user", "origin": {"kind": "peer"}, "message": {"content": "more"}})
        elif row == "command":
            content = "<command-name>/session-harvest</command-name>"
            lines.append({"type": "user", "message": {"content": content}})
        else:
            name, given = tool[row]
            block = {"type": "tool_use", "name": name, "input": given}
            lines.append({"type": "assistant", "message": {"content": [block]}})
    path = tmp_path / "transcript.jsonl"
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("rows", "done"),
    [
        (("ask", "edit"), False),
        (("ask", "edit", "harvest", "edit"), True),  # the harvest's own edits
        (("ask", "harvest", "ask"), True),  # asked afterwards, and changed nothing
        (("ask", "harvest", "ask", "edit"), False),
        (("edit", "command"), True),
        # the skill was already loaded, so the harvest is its scripts and no second Skill call
        (("harvest", "ask", "edit", "checkpoint", "commit", "closing"), True),
        (("command", "ask", "edit", "sweep", "closing", "commit"), True),
        (("harvest", "ask", "edit", "checkpoint"), False),  # a checkpoint in the middle of work
        (("harvest", "ask", "edit", "closing"), False),  # only the scratch files were answered for
        (("harvest", "ask", "checkpoint", "ask", "edit", "closing"), False),  # not for one request
        (("ask", "edit", "checkpoint", "closing"), False),  # it never loaded the skill
        # asked again with every file answered for: the list shows nothing open and nothing is left to answer
        (("harvest", "ask", "edit", "closing", "ask", "sweep", "listing"), True),
        (("harvest", "ask", "edit", "listing"), False),  # a list without a look at the work
    ],
)
def test_a_harvest_counts_until_the_session_changes_something_it_was_asked_for(
    tmp_path: Path, rows: tuple[str, ...], done: bool
):
    assert sessions.harvested(did(tmp_path, *rows)) is done


def test_a_session_is_not_closed_before_it_harvested_unless_the_reason_is_said(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    sessions.HARVEST.write_text("installed", encoding="utf-8")

    with pytest.raises(sessions.Refused, match="has not run session-harvest"):
        act(machine, *CLOSE)

    assert act(machine, *CLOSE, "--unharvested", "it only looked something up") == 0
    assert "closed job" in capsys.readouterr().out


# --- a lost process, a second wait, `reopen` and the spaces -----------------------------------------------


def lost(machine: Machine, session: str) -> None:
    """Its process ends from outside, and its terminal goes with it."""
    machine.running.pop(session)
    for address, terminal in list(machine.terminals.items()):
        if terminal["session"] == session:
            del machine.terminals[address]


def test_wait_says_at_once_that_a_session_it_saw_has_lost_its_process(
    machine: Machine, capsys: pytest.CaptureFixture[str]
):
    begin(machine)
    status("driver", 5, 9 * HOUR)
    job = job_session()
    last_word(machine, 0)
    capsys.readouterr()

    code, took = watched(machine, then=lambda passed: lost(machine, job) if passed == 20 else None)

    assert (code, took) == (0, 60)
    out = capsys.readouterr().out
    assert f"GONE: job has no process any more, and nothing here closed it: `reopen {job[:8]}`" in out
    assert "SESSION: job" not in out
    assert watched(machine, "--hours", "0.1")[0] == 1


def test_wait_takes_no_session_for_lost_that_this_script_ended(machine: Machine, capsys: pytest.CaptureFixture[str]):
    begin(machine)
    status("driver", 5, 9 * HOUR)
    job = job_session()

    def closing(passed: float) -> None:
        if passed == 20:  # `close` has ended the process and still clears away what it left
            sessions.mark_ending(sessions.pick("job", "open"))
            lost(machine, job)

    watched(machine, "--hours", "0.1", then=closing)

    assert "GONE" not in capsys.readouterr().out


def test_the_head_office_hears_of_a_lost_driver_of_another_job(
    machine: Machine, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    begin(machine)
    status("driver", 5, 9 * HOUR)
    status("office", 5, 9 * HOUR)
    job = job_session()
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "office")
    machine.running["office"] = {"sessionId": "office", "pid": 9, "name": "office"}
    sessions.write(sessions.office_file("office"), {"since": "now"})
    capsys.readouterr()

    watched(machine, then=lambda passed: lost(machine, job) if passed == 20 else None)

    assert "GONE: job, started by the driver, has no process any more" in capsys.readouterr().out


@pytest.mark.parametrize(("second", "ends"), [((), True), (("--own",), False)], ids=["the-same-kind", "another-kind"])
def test_a_second_wait_of_a_session_ends_the_first(
    machine: Machine, capsys: pytest.CaptureFixture[str], second: tuple[str, ...], ends: bool
):
    status("driver", 5, 9 * HOUR)
    newer = sessions.build_parser().parse_args(["wait", *second])

    code, took = watched(machine, "--hours", "0.1", then=lambda t: sessions.claim_wait(newer) if t == 40 else None)

    assert ("SUPERSEDED" in capsys.readouterr().out) is ends
    assert (code, took) == ((0, 40) if ends else (1, 360))


def test_reopen_brings_back_the_lost_session_and_not_an_older_closed_one_of_its_name(machine: Machine):
    begin(machine)
    old = job_session()
    act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")
    begin(machine)
    new = sessions.pick("job", "open")["session"]
    lost(machine, new)

    assert act(machine, "reopen", "job") == 0

    assert option(machine.started[-1], "--resume") == new != old
    assert sessions.pick("job", "open")["session"] == new


def test_reopen_says_why_it_cannot_while_a_session_of_that_name_runs(machine: Machine):
    begin(machine)
    act(machine, "close", "job", "--read", "bbbbbbbb", "--verdict", "enough", "--nothing-left")
    begin(machine)
    new = sessions.pick("job", "open")["session"]

    with pytest.raises(sessions.Refused, match=f"already running: {new[:8]}"):
        act(machine, "reopen", "job")

    assert len(machine.started) == 2


def test_reopen_does_not_choose_between_two_lost_sessions_of_one_name(machine: Machine):
    begin(machine)
    record = sessions.pick("job", "open")
    lost(machine, record["session"])
    other = "0ther-session"
    sessions.save(record | {"session": other})

    with pytest.raises(sessions.Refused, match="fits several") as refusal:
        act(machine, "reopen", "job")

    assert record["session"][:8] in str(refusal.value)
    assert other[:8] in str(refusal.value)
    assert len(machine.started) == 1


def test_a_transcript_is_read_on_from_where_it_was_left(machine: Machine, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sessions, "DIGEST_SAVE_BYTES", 1)
    machine.say("s", "user", "aaaaaaaa", "go", origin={"kind": "human"})
    machine.say("s", "assistant", "bbbbbbbb", "first")
    path = machine.transcripts / "s.jsonl"
    assert sessions.reading(path)[:3] == ("bbbbbbbb", "first", 1)
    taken: list[int] = []
    take = sessions.Digest.take
    monkeypatch.setattr(
        sessions.Digest, "take", lambda self, place, line: (taken.append(place), take(self, place, line))
    )
    machine.say("s", "assistant", "cccccccc", "second")
    with path.open("a", encoding="utf-8") as lines:
        lines.write('{"type": "assist')  # it is being written

    sessions.DIGESTS.clear()  # as after a restart of `wait`
    assert sessions.reading(path)[:3] == ("cccccccc", "second", 1)
    assert sessions.typed_words(path, 0) == ["go"]
    assert len(taken) == 1
    assert "first" not in sessions.digest_file(path).read_text(encoding="utf-8")

    path.write_text("", encoding="utf-8")  # another file under the name
    machine.say("s", "assistant", "dddddddd", "anew")
    assert sessions.reading(path)[:3] == ("dddddddd", "anew", 0)


def window_with_a_trial_space(machine: Machine) -> None:
    """`tab.new` as the window does it: a tab with a terminal of its own."""
    ask_machine = machine.__call__

    def tab(command: Sequence[str]) -> str:
        space = next(s for s in machine.spaces if s["id"] == option(command, "--space"))
        number = len(tabs_of(space)) + 1
        space["tabs"] = [*tabs_of(space), {"id": f"trial{number}", "terminals": [{"terminal": f"x{number}"}]}]
        return "{}"

    def asked(command: Sequence[str]) -> str:
        if list(command[:3]) == ["herdr-app", "do", "space.close"]:
            machine.spaces = [s for s in machine.spaces if s["id"] != option(command, "--id")]
            return "{}"
        if list(command[:3]) == ["herdr-app", "do", "tab.new"]:
            return tab(command)
        answer = ask_machine(command)
        if list(command[:3]) == ["herdr-app", "do", "space.new"]:
            space = machine.spaces[-1]
            tabs_of(space)[0]["terminals"] = [{"terminal": "x1"}]
        return answer

    machine.ask = asked  # type: ignore[attr-defined]


def in_space(machine: Machine, *words: str) -> int:
    args = sessions.build_parser().parse_args(["space", *words])
    return args.act(args, machine.ask, lambda _seconds: None)  # type: ignore[attr-defined]


def test_a_trial_space_is_closed_only_while_all_in_it_is_its_makers(machine: Machine, monkeypatch: pytest.MonkeyPatch):
    window_with_a_trial_space(machine)
    in_space(machine, "new", "probe", "--folder", str(machine.repo))
    in_space(machine, "tab", "sp2")
    space = machine.spaces[-1]
    stranger = {"id": "theirs", "terminals": [{"terminal": "t9"}]}
    space["tabs"] = [*tabs_of(space), stranger]
    machine.terminals["t9"] = {"address": "t9"}
    monkeypatch.setenv("HC_TERMINAL_ID", "t0")

    with pytest.raises(sessions.Refused, match="did not start: t9"):
        in_space(machine, "close", "sp2")
    assert machine.spaces[-1]["id"] == "sp2"

    space["tabs"] = tabs_of(space)[:-1]
    assert in_space(machine, "close", "sp2") == 0
    assert [s["id"] for s in machine.spaces] == ["sp1"]


def test_a_space_this_session_did_not_make_is_never_closed(machine: Machine):
    window_with_a_trial_space(machine)

    with pytest.raises(sessions.Refused, match="did not make the space sp1"):
        in_space(machine, "close", "sp1")

    assert [s["id"] for s in machine.spaces] == ["sp1"]


@pytest.mark.parametrize("words", ["started", "keeper"])
def test_every_brief_says_that_a_session_closes_only_what_it_made(machine: Machine, words: str):
    if words == "keeper":
        keeper(machine)
    else:
        begin(machine)

    brief = machine.started[-1][-1]
    assert "Never close or delete a space, and close no tab or terminal that you did not create" in brief
    assert "go in a space of their own" in brief
