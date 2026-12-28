"""Tests for `skills/parallel-agents-taudelta/scripts/measure.py`, on invented transcripts.

What can go wrong quietly: a client's transcript that is read, time counted twice, and a wake that did
something and is counted as one that changed nothing.
"""

# The module under test is a standalone CLI script, loaded by path because `skills/` holds no
# importable package, so every symbol it exposes is Any by construction.
# pyright: reportAny=false

import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "parallel-agents-taudelta" / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # they import one another by their bare names
    spec.loader.exec_module(module)
    return module


_load("jobs")
sessions = _load("sessions")
measure = _load("measure")

DAY = "2026-01-05T"
WAIT = "sessions.py wait --own"


def at(clock: str) -> float:
    return datetime.fromisoformat(f"{DAY}{clock}:00+00:00").timestamp()


class Talk:
    """An invented transcript, row by row."""

    def __init__(self, folder: str = "/work/app") -> None:
        self.folder = folder
        self.rows: list[dict[str, object]] = []

    def row(self, clock: str, kind: str, **more: object) -> None:
        self.rows.append({"type": kind, "timestamp": f"{DAY}{clock}:00+00:00", "cwd": self.folder} | more)

    def told(self, clock: str, text: str, origin: str) -> None:
        self.row(clock, "user", origin={"kind": origin}, message={"content": text})

    def step(self, clock: str, name: str = "", *, reads: int = 1000, **given: object) -> str:
        call = f"c{len(self.rows)}"
        blocks = [{"type": "tool_use", "id": call, "name": name, "input": given}] if name else []
        usage = {"cache_read_input_tokens": reads, "output_tokens": 0}
        message = {"id": f"m{len(self.rows)}", "model": "claude-opus-9", "usage": usage, "content": blocks}
        self.row(clock, "assistant", message=message)
        return call

    def result(self, clock: str, call: str, text: str = "", task: str = "") -> None:
        block = {"type": "tool_result", "tool_use_id": call, "content": text}
        self.row(clock, "user", message={"content": [block]}, toolUseResult={"backgroundTaskId": task} if task else {})

    def ends(self, clock: str) -> None:
        self.row(clock, "system", subtype="turn_duration")

    def read(self, session: str = "s1", until: str = "23:00"):
        return measure.read(session, self.rows, at("00:01"), at(until))


def record(name: str, session: str, started: str, **more: object) -> dict[str, object]:
    return {"name": name, "session": session, "started": f"{DAY}{started}:00+00:00", **more}


def request(record_of: dict[str, object], told: object, until: str = "12:00", **more: object) -> dict[str, object]:
    wanted = {"id": "r1", "at": f"{DAY}10:00:00+00:00", "jobs": [record_of["name"]], **more}
    return measure.request_line(wanted, [record_of], {str(record_of["session"]): told}, [], {}, at(until))


def test_a_wake_that_only_starts_its_wait_again_changed_nothing():
    talk = Talk()
    talk.told("10:00", "the brief", "human")
    talk.step("10:01", "Edit")
    talk.ends("10:02")
    talk.told("10:10", "good to know", "peer")
    talk.step("10:11", "PowerShell", command=WAIT, run_in_background=True)
    talk.ends("10:12")
    talk.told("10:20", "do this too", "peer")
    talk.step("10:21", "PowerShell", command="git commit -m x")
    told = talk.read()
    assert [(wake.cause, wake.acted) for wake in told.wakes] == [
        ("its brief", True),
        ("session", False),
        ("session", True),
    ]


def test_a_message_written_in_several_rows_is_paid_once():
    talk = Talk()
    talk.told("10:00", "the brief", "human")
    talk.step("10:01", "Read", reads=5000)
    talk.rows.append(dict(talk.rows[-1]))
    told = talk.read()
    assert told.whole == pytest.approx(500)
    assert told.wakes[0].steps == 1


def test_only_the_wakes_inside_the_span_count_and_the_price_is_of_the_whole():
    talk = Talk()
    talk.told("09:00", "the brief", "human")
    talk.step("09:01", "Read", reads=9000)
    talk.ends("09:02")
    talk.told("10:00", "more", "peer")
    talk.step("10:01", "Read", reads=1000)
    told = measure.read("s1", talk.rows, at("09:30"), at("11:00"))
    whole = measure.overall([told], [], {"s1": 20.0})
    assert whole["roles"]["the user's own"]["cost"] == pytest.approx(2.0)


@pytest.mark.parametrize(
    ("command", "awaited"),
    [
        ("uv run inv quality.precommit", "tests or a check"),
        ("python3 crowley.py wait --who me", "the user"),
        ("python3 sessions.py wait", "another session"),
        ("Start-Sleep 600", "a timer"),
        ("./render-everything", "a command of its own"),
    ],
)
def test_the_time_before_a_wake_goes_to_what_ended_it(command: str, awaited: str):
    talk = Talk()
    talk.told("10:00", "the brief", "human")
    call = talk.step("10:01", "PowerShell", command=command, run_in_background=True)
    talk.result("10:02", call, task="b1")
    talk.ends("10:02")
    talk.told("10:32", "<task-id>b1</task-id><status>completed</status>", "task-notification")
    talk.step("10:33", "Edit")
    found = measure.gaps(talk.read().wakes, at("10:00"), at("10:33"))
    assert {what: measure.length(spans) for what, spans in found.items()} == {awaited: 30 * 60}


def test_the_test_queue_is_counted_once_however_often_its_output_is_read():
    lines = "\n".join(f"[ledger] waiting for a slot [pytest]; held for {n} s" for n in range(6))
    talk = Talk()
    talk.told("10:00", "the brief", "human")
    for clock in ("10:10", "10:11"):
        talk.result(clock, talk.step(clock, "Read"), lines)
    told = talk.read()
    assert told.waiting_lines == 6
    assert measure.length(told.queued) == 6 * 20


def test_a_request_is_split_without_counting_a_minute_twice():
    talk = Talk()
    talk.told("10:10", "the brief", "human")
    asked = talk.step("10:20", "AskUserQuestion")
    talk.result("10:50", asked, "yes")
    talk.step("11:00", "SendMessage", message="Done.\n\nLEFT: nothing")
    row = request(record("job", "s1", "10:10"), talk.read())
    assert row["delivered"] == 3600
    assert (row["working"], row["user"], row["idle"]) == (20 * 60, 30 * 60, {"nobody": 10 * 60})
    assert row["to_start"] == 10 * 60


def test_a_request_without_a_report_is_open_until_its_session_is_closed_or_somebody_says_when():
    talk = Talk()
    talk.told("10:10", "the brief", "human")
    talk.step("10:20", "SendMessage", message="half of it works")
    told, closed = talk.read(), f"{DAY}11:30:00+00:00"
    assert request(record("job", "s1", "10:10"), told)["delivered"] is None
    assert request(record("job", "s1", "10:10", closed=closed), told)["delivered"] == 90 * 60
    assert request(record("job", "s1", "10:10"), told, done=closed)["delivered"] == 90 * 60


def test_a_second_line_for_a_request_adds_its_jobs(tmp_path: Path):
    path = tmp_path / "requests.jsonl"
    rows = [{"id": "r1", "at": "x", "jobs": ["one"]}, {"id": "r1", "jobs": ["two"], "done": "y"}]
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    assert measure.requests_in(path) == [{"id": "r1", "at": "x", "jobs": ["one", "two"], "done": "y"}]


def test_a_client_s_transcript_is_counted_and_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    config = tmp_path / "plans.toml"
    config.write_text(
        f"projects_root = '{tmp_path.as_posix()}'\n[activity]\n'client' = 'contractor'\n", encoding="utf-8"
    )
    monkeypatch.setenv("PLAN_CONVEYOR_CONFIG", str(config))
    folder = tmp_path / "claude" / "projects" / "p"
    folder.mkdir(parents=True)
    for name, where in (("theirs", "client/app"), ("mine", "own/app")):
        talk = Talk(str(tmp_path / where))
        talk.told("10:00", "the brief", "human")
        talk.step("10:01", "Edit")
        (folder / f"{name}.jsonl").write_text("\n".join(map(json.dumps, talk.rows)) + "\n", encoding="utf-8")
    assert measure.main(["--since", f"{DAY}00:01:00+00:00", "--until", f"{DAY}23:00:00+00:00"]) == 0
    assert "1 sessions" in (said := capsys.readouterr().out)
    assert "1 transcripts left alone" in said


def test_a_time_without_a_zone_is_local():
    assert measure.when("2026-01-05T10:00:00+00:00") == at("10:00")
    local = datetime.fromtimestamp(at("10:00"), UTC).astimezone().replace(tzinfo=None)
    assert measure.when(local.isoformat()) == at("10:00")
