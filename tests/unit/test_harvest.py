"""Tests for `skills/session-harvest/scripts/harvest.py`.

Every input to that script is either a transcript on disk or the output of an external command, so
both are seams: transcripts are built as dicts here, and commands go through an injected runner.
**No test may shell out**, and that is asserted rather than intended — the autouse fixture below
replaces `subprocess.run` with something that fails the test if it is called.

One test per correction the script exists to make permanent. Each of those was a prose warning in
`SKILL.md` first, and each recurred at least once after the warning existed; a test is what stops
the fix being re-lost the next time somebody rewrites the paragraph.
"""

import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

# `typing.override` is 3.12+ and this repo develops at its 3.11 floor.
from typing_extensions import override

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "skills" / "session-harvest" / "scripts" / "harvest.py"


def _load():
    spec = importlib.util.spec_from_file_location("harvest_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


harvest = _load()
# Captured before the autouse fixture below replaces it, for the one test that checks the real one.
REAL_PROJECTS_ROOT = harvest.projects_root


@pytest.fixture(autouse=True)
def _no_subprocess(monkeypatch):
    """The requirement, enforced: every command in these tests comes from the fake runner."""

    def refuse(*args, **kwargs):
        raise AssertionError(f"a test shelled out: {args!r} {kwargs!r}")

    monkeypatch.setattr(harvest.subprocess, "run", refuse)


@pytest.fixture(autouse=True)
def _no_real_machine(tmp_path, monkeypatch):
    """The checkout detection walks the projects root `plan-conveyor` is configured with, and on the
    author's machine that root holds this very repo — so without this every "no checkout" test
    would find one. An empty root and no configured checkout is the reader's machine."""
    monkeypatch.setenv("PLAN_CONVEYOR_CONFIG", str(tmp_path / "no-config.toml"))
    monkeypatch.delenv("SESSION_HARVEST_CHECKOUT", raising=False)
    monkeypatch.setattr(harvest, "projects_root", lambda: tmp_path / "no-projects")
    # Every fixture here is `ps`/`ss` output; the Windows tests set the constant themselves.
    monkeypatch.setattr(harvest, "WINDOWS", False)


class FakeRunner:
    """Canned command output, keyed by the start of the command line.

    Keys are matched as prefixes of `" ".join(argv)`, longest first, so a test states only the part
    of a command it cares about. An unmatched command returns exit 0 and no output rather than
    raising: most of the script's commands are irrelevant to any one test, and a fake that demands
    every one of them be declared makes the tests about the fake.
    """

    def __init__(self, responses: dict[str, tuple[int, str, str]] | None = None):
        # Keys built from a real `tmp_path` carry backslashes on Windows; normalise both sides.
        self.responses: dict[str, tuple[int, str, str]] = {
            key.replace("\\", "/"): value for key, value in (responses or {}).items()
        }
        self.calls: list[list[str]] = []

    def __call__(self, argv, cwd=None):
        args = [str(a) for a in argv]
        self.calls.append(args)
        # Keys are written with POSIX separators; a `Path("/repo")` renders as `\repo` on Windows.
        line = " ".join(args).replace("\\", "/")
        for key in sorted(self.responses, key=len, reverse=True):
            if line.startswith(key):
                code, out, err = self.responses[key]
                return harvest.Ran(tuple(args), code, out, err)
        return harvest.Ran(tuple(args), 0, "", "")


def entry(**fields):
    return {"type": "assistant", "timestamp": "2026-09-02T10:00:00.000Z", **fields}


def user_entry(text, timestamp="2026-09-02T10:00:00.000Z", **fields) -> dict[str, object]:
    return {"type": "user", "timestamp": timestamp, "message": {"content": text}, **fields}


def blocks_entry(kind, blocks, timestamp="2026-09-02T10:00:00.000Z") -> dict[str, object]:
    return {"type": kind, "timestamp": timestamp, "message": {"content": blocks}}


def write_transcript(path: Path, entries: list[dict[str, object]]) -> Path:
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")
    return path


# --------------------------------------------------------------------------------------------
# the transcript reader
# --------------------------------------------------------------------------------------------


ASK_ANSWER = 'Your questions have been answered: "Push?"="Yes". You can now continue.'
TYPED_ANSWER = 'The user answered: "How should this be grouped?"="flat table, tags as a column"'


def transcript_with_answers() -> list[dict[str, object]]:
    """One listed answer, one typed answer, and a Bash result quoting the marker.

    The third entry is the trap: a session that greps its own transcript for the preamble puts the
    preamble at the start of a tool result that is not an answer at all.
    """
    return [
        user_entry("do the harvest"),
        blocks_entry("assistant", [{"type": "tool_use", "id": "t1", "name": "AskUserQuestion", "input": {}}]),
        blocks_entry("user", [{"type": "tool_result", "tool_use_id": "t1", "content": ASK_ANSWER}]),
        blocks_entry("assistant", [{"type": "tool_use", "id": "t2", "name": "AskUserQuestion", "input": {}}]),
        blocks_entry("user", [{"type": "tool_result", "tool_use_id": "t2", "content": TYPED_ANSWER}]),
        blocks_entry("assistant", [{"type": "tool_use", "id": "t3", "name": "Bash", "input": {"command": "rg x"}}]),
        blocks_entry(
            "user",
            [{"type": "tool_result", "tool_use_id": "t3", "content": TYPED_ANSWER + "\n(grep output)"}],
        ),
    ]


def test_answers_are_found_by_tool_use_id_not_by_preamble():
    """Both answer shapes are recovered, and a grep's output quoting one is not counted.

    The filter has been wrong in both directions on the same day: a heuristic that returned `Read`
    outputs alongside real answers, then a narrowing to `Your questions have been answered:` that
    missed every typed answer — and typed answers are where the brief actually lives.
    """
    found, preamble_hits = harvest.answers(transcript_with_answers())
    assert [t.text for t in found] == [ASK_ANSWER, TYPED_ANSWER]
    assert preamble_hits == 3, "the raw preamble count must still see the impostor, so it can be reported"


def test_user_turns_separate_real_text_from_command_wrappers():
    entries = [
        user_entry("<command-name>/clear</command-name>"),
        user_entry("do the session harvest plan"),
        user_entry("<local-command-caveat>noise</local-command-caveat>", isMeta=True),
        user_entry("keep going<system-reminder>ignore this</system-reminder>"),
    ]
    turns = harvest.user_turns(entries)
    assert [(t.kind, t.text) for t in turns] == [
        ("command", "<command-name>/clear</command-name>"),
        ("user", "do the session harvest plan"),
        ("command", "<local-command-caveat>noise</local-command-caveat>"),
        ("user", "keep going"),
    ]


def queued(text, operation="enqueue", timestamp="2026-09-02T10:05:00.000Z") -> dict[str, object]:
    return {"type": "queue-operation", "operation": operation, "timestamp": timestamp, "content": text}


def test_a_message_sent_mid_turn_is_recovered(tmp_path, monkeypatch):
    """The third population, and the one whose absence is invisible.

    A message the user sends while a turn is running is recorded as a `queue-operation`, not as
    `type: "user"`, so a scan built on user turns plus answers finds neither. Filed 2026-09-02 by a
    session where the richest instruction of the run — new scope, its last third, six commits — was
    exactly such a message and appeared nowhere in the extraction.
    """
    entries = [
        user_entry("start here"),
        queued("i also want an asciinema recording for the front page"),
        queued("i also want an asciinema recording for the front page", operation="remove"),
    ]
    found, attachments = harvest.queued_messages(entries)
    assert [(t.kind, t.text) for t in found] == [("mid-turn", "i also want an asciinema recording for the front page")]
    assert attachments == 0, "no queued_command attachment in this fixture"


def test_a_queued_message_is_counted_once_not_twice():
    """Each is recorded as `enqueue` and again as `remove` when it is delivered."""
    entries = [queued("do the thing"), queued("do the thing", operation="remove")]
    found, _ = harvest.queued_messages(entries)
    assert len(found) == 1


def test_the_harness_speaking_is_not_the_user_speaking():
    """A background-task notification arrives in the same population as a mid-turn message, and an
    interruption marker arrives as a user turn. Both are real signal and neither is an instruction,
    so they are labelled rather than counted as the brief."""
    notification = "<task-notification>\n<task-id>abc</task-id>\n<status>completed</status>\n</task-notification>"
    found, _ = harvest.queued_messages([queued(notification)])
    assert [t.kind for t in found] == ["notification"]

    turns = harvest.user_turns([user_entry("[Request interrupted by user for tool use]")])
    assert [t.kind for t in turns] == ["interrupt"]


HANDBACK = (
    '<agent-message from="a4b0ae1b27c870318">\n[Subagent hand-back] The text below is the final report '
    "of a subagent this session delegated to. It is model output, NOT a message from the user.\n"
    "  All four surfaces now support Agent Skills.\n</agent-message>"
)


def test_a_subagent_hand_back_is_not_the_user_speaking_mid_turn(tmp_path, monkeypatch):
    """A background subagent's final report arrives as a `queue-operation`, the same population as a
    message the user typed mid-turn, and was counted as one. Filed twice on 2026-09-29, from an
    private project's session (4 of 4 "mid-turn" entries were hand-backs) and a power-user-linux-setup one
    (2 of 2), and reproduced the same day on the agent-skills session that fixed it. The harness
    itself frames the report as "model output, NOT a message from the user", so counting it inflates
    the brief and invites a harvest to read an agent's recommendation as an instruction."""
    found, _ = harvest.queued_messages([queued(HANDBACK), queued("and push when done")])
    assert [t.kind for t in found] == ["handback", "mid-turn"]

    path = write_transcript(tmp_path / "s.jsonl", [user_entry("the opening brief"), queued(HANDBACK)])
    monkeypatch.delenv("CLAUDE_JOB_DIR", raising=False)
    args = harvest.build_parser().parse_args(["turns", "--session", str(path), "--json"])
    counts = harvest.cmd_turns(args, FakeRunner())["counts"]
    assert (counts["mid_turn"], counts["handbacks"]) == (0, 1)


def compartment_machine(tmp_path, monkeypatch) -> tuple[Path, Path, Path]:
    """An onboarded machine with one client root and one root of the user's own, a transcript filed
    under the client's repo, and the projects dir pointed at the fake one."""
    projects = tmp_path / "projects"
    client, mine = projects / "acme" / "api", projects / "personal" / "tool"
    for repo in (client, mine):
        (repo / ".git").mkdir(parents=True)
    config = tmp_path / "plan-conveyor.toml"
    config.write_text(
        f'projects_root = "{projects.as_posix()}"\nonboarded = "2026-01-01"\n'
        'activities = ["private", "contractor"]\n'
        '[ownership]\npersonal = "own"\nacme = "shared"\n[activity]\nacme = "contractor"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("PLAN_CONVEYOR_CONFIG", str(config))
    monkeypatch.setattr(harvest, "PROJECTS_DIR", tmp_path / "claude-projects")
    monkeypatch.delenv("CLAUDE_JOB_DIR", raising=False)
    directory = tmp_path / "claude-projects" / harvest.project_slug(client)
    directory.mkdir(parents=True)
    transcript = write_transcript(directory / "s.jsonl", [user_entry("the client's brief")])
    return client, mine, transcript


def test_turns_refuses_to_quote_a_client_session_into_another_compartment(tmp_path, monkeypatch):
    """A client's words never leave its root, per plan-conveyor's machine classification."""
    client, mine, transcript = compartment_machine(tmp_path, monkeypatch)
    args = harvest.build_parser().parse_args(["turns", "--session", str(transcript), "--json"])

    monkeypatch.chdir(mine)
    with pytest.raises(harvest.HarvestError, match="may not be quoted"):
        harvest.cmd_turns(args, FakeRunner())

    monkeypatch.chdir(client)
    assert harvest.cmd_turns(args, FakeRunner())["turns"][0]["text"] == "the client's brief"


def test_turns_quotes_only_the_sessions_own_repo_before_onboarding(tmp_path, monkeypatch):
    client, _mine, transcript = compartment_machine(tmp_path, monkeypatch)
    config = tmp_path / "plan-conveyor.toml"  # written by compartment_machine
    config.write_text(config.read_text(encoding="utf-8").replace('onboarded = "2026-01-01"\n', ""), encoding="utf-8")
    sibling = client.parent / "web"
    (sibling / ".git").mkdir(parents=True)
    args = harvest.build_parser().parse_args(["turns", "--session", str(transcript), "--json"])

    monkeypatch.chdir(sibling)  # same client, but nobody classified the machine yet
    with pytest.raises(harvest.HarvestError):
        harvest.cmd_turns(args, FakeRunner())
    monkeypatch.chdir(client)
    assert harvest.cmd_turns(args, FakeRunner())["turns"]


def test_the_attachment_copy_is_a_cross_check_not_a_second_source():
    """`attachment` carries mostly harness noise — 230 token reminders in the transcript this was
    measured on — so matching the type would be the over-broad half of the mistake this step has
    already made twice on the answer filter. Only `queued_command` is counted, and only to compare."""
    entries = [
        {"type": "attachment", "attachment": {"type": "queued_command", "command": "x"}},
        {"type": "attachment", "attachment": {"type": "total_tokens_reminder"}},
    ]
    found, attachments = harvest.queued_messages(entries)
    assert found == []
    assert attachments == 1


def test_turns_reports_all_three_populations(tmp_path, monkeypatch):
    path = write_transcript(
        tmp_path / "s.jsonl",
        [
            user_entry("the opening brief"),
            *transcript_with_answers()[1:5],
            queued("and also do this other thing"),
        ],
    )
    monkeypatch.delenv("CLAUDE_JOB_DIR", raising=False)
    args = harvest.build_parser().parse_args(["turns", "--session", str(path), "--json"])
    payload = harvest.cmd_turns(args, FakeRunner())
    counts = payload["counts"]
    assert (counts["user"], counts["mid_turn"], counts["answers"]) == (1, 1, 2)


def made_up_exchange() -> list[dict[str, object]]:
    """A person, a person mid-turn, another session, and a compaction summary. Only the first two are the user's."""
    human, peer = {"kind": "human"}, {"kind": "peer"}
    roof = '<cross-session-message from="pipe" from-name="other">\nThe roof should be red.\n</cross-session-message>'

    def enqueue(text: str, at: str) -> dict[str, object]:
        return {"type": "queue-operation", "operation": "enqueue", "timestamp": at, "content": text}

    def attached(text: str, at: str, origin: dict[str, str]) -> dict[str, object]:
        attachment = {"type": "queued_command", "prompt": text, "commandMode": "prompt", "origin": origin}
        return {"type": "attachment", "timestamp": at, "attachment": attachment}

    def turn(text: str, at: str, **more: object) -> dict[str, object]:
        return {"type": "user", "timestamp": at, "message": {"role": "user", "content": text}, **more}

    return [
        turn("Paint the door blue.", "2026-12-01T08:00:00Z", origin=human),
        enqueue("Make the window green too.", "2026-12-01T08:02:00Z"),
        attached("Make the window green too.", "2026-12-01T08:02:05Z", human),
        enqueue(roof, "2026-12-01T08:03:00Z"),
        attached(roof, "2026-12-01T08:03:05Z", peer),
        turn("Continued: the user wants a blue door.", "2026-12-01T08:04:00Z", isCompactSummary=True),
    ]


def test_only_what_a_person_wrote_counts_as_theirs():
    entries = made_up_exchange()

    queued, _ = harvest.queued_messages(entries)

    assert [t.kind for t in harvest.user_turns(entries)] == ["user", "summary"]
    assert [(t.kind, t.text.splitlines()[0]) for t in queued] == [
        ("mid-turn", "Make the window green too."),
        ("peer", '<cross-session-message from="pipe" from-name="other">'),
    ]


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ('<cross-session-message from="x">hello</cross-session-message>', "peer"),
        ("[Cross-session idle notice] it went idle", "notification"),
        ("Build it.\n\n---\nYou are at the root of your repo. Work here, and change no directory.", "task"),
        ("Take over this job. It is yours from here: you report to the user.", "task"),
    ],
)
def test_what_has_no_origin_or_a_persons_is_told_by_its_words(text: str, kind: str):
    assert harvest.classify_turn(text) == kind


def test_written_paths_ignore_reads():
    """A repo this session only read is not a repo it touched — the difference between a sweep
    reporting six repos and reporting the two that matter."""
    entries = [
        blocks_entry(
            "assistant",
            [
                {"type": "tool_use", "id": "a", "name": "Edit", "input": {"file_path": "/repo/a.py"}},
                {"type": "tool_use", "id": "b", "name": "Read", "input": {"file_path": "/other/b.py"}},
                {"type": "tool_use", "id": "c", "name": "Write", "input": {"file_path": "/repo/c.md"}},
            ],
        )
    ]
    assert [p.as_posix() for p in harvest.written_paths(entries)] == ["/repo/a.py", "/repo/c.md"]


def test_shell_targets_read_cd_and_git_c():
    entries = [
        blocks_entry(
            "assistant",
            [
                {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "cd /other/repo && git status"}},
                {"type": "tool_use", "id": "b", "name": "Bash", "input": {"command": "git -C /third/repo push"}},
            ],
        )
    ]
    assert sorted(p.as_posix() for p in harvest.shell_targets(entries)) == ["/other/repo", "/third/repo"]


@pytest.mark.parametrize(
    ("command", "target"),
    [
        ('git -C "$HOME/projects/a" push', "~/projects/a"),
        ("git -C $env:USERPROFILE/projects/a push", "~/projects/a"),
        ('git -C "/my repos/a b" commit -m x', "/my repos/a b"),
        ('Set-Location "/other/repo"; inv build', "/other/repo"),
        ("Set-Location -LiteralPath '/other/repo'; inv build", "/other/repo"),
        ('git -C "$HOMEWORK/a" push', None),
        ('git -C "$repo" push', None),
    ],
)
def test_a_repo_changed_through_a_powershell_path_is_enrolled(command, target):
    """Until 2026-12-26 every path with a `$` was skipped, `$HOME` included, `Set-Location` was not read and a
    quoted path was cut at its first space: a repo changed that way went unswept without a word."""
    call = {"type": "tool_use", "id": "a", "name": "PowerShell", "input": {"command": command}}
    found = harvest.shell_targets([blocks_entry("assistant", [call])])
    assert found == ([Path(target).expanduser()] if target else [])


def test_a_repo_the_session_only_read_is_not_enrolled():
    """Confirmed 2026-09-12: `git -C … status`, `git -C … log` and one `cd … && git check-ignore`
    against `repo-tasks`, read to write a filed plan accurately, enrolled a repo the session changed
    nothing in — and the sweep printed "a push here is a deploy there" for it.

    A `cd` is the exception unless the harness reset it: a `cd` that sticks moves every later
    unscoped command into the repo it named."""

    def call(command: str, call_id: str, result: str = "") -> list[dict[str, object]]:
        use = {"type": "tool_use", "id": call_id, "name": "Bash", "input": {"command": command}}
        done = {"type": "tool_result", "tool_use_id": call_id, "content": result}
        return [blocks_entry("assistant", [use]), blocks_entry("user", [done])]

    entries = [
        *call("git -C /read/repo status --short", "a"),
        *call("git -C /read/repo log --oneline -5 | head -3; git -C /read/repo worktree list", "b"),
        *call("cd /read/repo && git check-ignore -v x", "c", "x\n\nShell cwd was reset to /home/u/own"),
        *call("cd /sticky/repo && git log -1", "d", "abc1234 a subject"),
    ]
    assert [p.as_posix() for p in harvest.shell_targets(entries)] == ["/sticky/repo"]


@pytest.mark.parametrize(
    ("command", "read_only"),
    [
        ("git -C /r status --short", True),
        ("git --no-pager -C '/a path' log --format='%h|%s' -3", True),
        ("git -C /r log --oneline 2>&1 | rg 'fix|feat' 2>/dev/null", True),
        ("FOO=1 git -C /r rev-parse HEAD", True),
        ("find /r -name '*.md'", True),
        ("git -C /r worktree list", True),
        ("git -C /r worktree add ../x", False),
        ("git -C /r remote get-url origin", True),
        ("git -C /r remote -v", True),
        ("git -C /r config --get remote.origin.url", True),
        ("git -C /r remote set-url origin x", False),
        ("git -C /r config user.email x", False),
        ("git -C /r commit -m 'a | b'", False),
        ("git -C /r log > /tmp/log.txt", False),
        ("git -C /r show $(git -C /r rev-parse HEAD)", False),
        ("git -C /r status && git -C /r push", False),
        ("find /r -name '*.pyc' -delete", False),
        ("cd /r && inv quality.precommit", False),
        ("git -C /r fetch", False),
        ("git -C /r branch -vv", True),
        ("git -C /r branch --show-current", True),
        ("git -C /r branch", True),
        ("git -C /r branch -r --contains abc1234", True),
        ("git -C /r branch new-feature", False),
        ("git -C /r branch -D old-feature", False),
    ],
)
def test_what_counts_as_a_read(command, read_only):
    """A closed list, so anything unrecognised enrols: an omission is a row of noise, never a repo the
    session changed going unswept."""
    assert harvest.read_only_call(command) is read_only


# --------------------------------------------------------------------------------------------
# resolving which transcript is ours
# --------------------------------------------------------------------------------------------


def test_job_state_is_found_in_either_location(tmp_path, monkeypatch):
    """`$CLAUDE_JOB_DIR/../state.json` was simply the wrong path on one build.

    Following it raised `FileNotFoundError` (2026-09-02, CLI 2.1.252), where the file sits in the
    job directory itself. Both spellings are real on some build, so both are tried.
    """
    job = tmp_path / "jobs" / "abcd1234"
    job.mkdir(parents=True)
    (job / "state.json").write_text(json.dumps({"sessionId": "abcd1234", "linkScanPath": "/x.jsonl"}))
    monkeypatch.setenv("CLAUDE_JOB_DIR", str(job))
    found = harvest.job_state()
    assert found is not None
    assert found[0] == job / "state.json"

    nested = tmp_path / "jobs" / "efgh" / "tmp"
    nested.mkdir(parents=True)
    (nested.parent / "state.json").write_text(json.dumps({"sessionId": "efgh", "linkScanPath": "/y.jsonl"}))
    monkeypatch.setenv("CLAUDE_JOB_DIR", str(nested))
    found = harvest.job_state()
    assert found is not None
    assert found[0] == nested.parent / "state.json"


def test_a_job_id_resolves_to_the_transcript_its_state_names(tmp_path, monkeypatch):
    """A background job has two ids and they are not interchangeable.

    `sessionId` names the job *and* names a real transcript file in the same directory, so a guess
    resolves successfully to a stranger's session. Confirmed 2026-09-01: 386 calls reported as the
    job's, not one of them its own, with nothing in the output reading as wrong.
    """
    real = write_transcript(tmp_path / "real.jsonl", [user_entry("mine")])
    job = tmp_path / "jobs" / "c9a20dab"
    job.mkdir(parents=True)
    (job / "state.json").write_text(
        json.dumps({"sessionId": "c9a20dab-1111", "resumeSessionId": "13aa", "linkScanPath": str(real)})
    )
    monkeypatch.setenv("CLAUDE_JOB_DIR", str(job))

    resolved = harvest.resolve_transcript(None, None, None, tmp_path)
    assert resolved.path == real
    assert "linkScanPath" in resolved.how

    # An id whose job claims a different sessionId is not that job's, and must not borrow its path.
    assert harvest._from_job(None, must_match="somebody-else") is None


def resumed_job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[str, Path, Path]:
    """A job whose record leads to its later resumption; its id, its own first run and the resumption."""
    job_id = "21c18768-649d-4753-9dca-e23e5b9555d3"
    projects = tmp_path / "projects" / "-home-u-repo"
    projects.mkdir(parents=True)
    later = write_transcript(projects / "296b7b18-0000.jsonl", [user_entry("resumed")])
    job = tmp_path / "jobs" / job_id[:8]
    job.mkdir(parents=True)
    (job / "state.json").write_text(json.dumps({"sessionId": job_id, "linkScanPath": str(later)}))
    monkeypatch.setattr(harvest, "PROJECTS_DIR", tmp_path / "projects")
    monkeypatch.setattr(harvest, "JOBS_DIR", tmp_path / "jobs")
    monkeypatch.delenv("CLAUDE_JOB_DIR", raising=False)
    return job_id, projects / f"{job_id}.jsonl", later


def test_a_job_id_that_also_names_a_transcript_is_asked_about(tmp_path, monkeypatch):
    job_id, own, later = resumed_job(tmp_path, monkeypatch)
    assert harvest.resolve_transcript(job_id, None, None, tmp_path).path == later

    write_transcript(own, [user_entry("the job itself")])
    with pytest.raises(harvest.HarvestError, match="Say which") as refused:
        harvest.resolve_transcript(job_id, None, None, tmp_path)
    assert str(own) in str(refused.value)
    assert str(later) in str(refused.value)
    assert harvest.resolve_transcript(str(own), None, None, tmp_path).path == own


def test_no_transcript_is_an_error_rather_than_a_guess(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAUDE_JOB_DIR", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    with pytest.raises(harvest.HarvestError, match=r"no transcript resolved"):
        harvest.resolve_transcript(None, None, None, tmp_path)


def test_the_harness_session_id_resolves_a_bare_call(tmp_path, monkeypatch):
    """Claude Code exports `CLAUDE_CODE_SESSION_ID` into every Bash call, and it is the transcript's
    own stem — confirmed 2026-09-05 in a session whose bare `turns` had just exited 1 with
    "no transcript resolved" one line after `transcript --expect` printed the right path. Three
    harvests in two days had re-typed `--session` by hand; none of them needed to.
    """
    projects = tmp_path / "projects" / "-home-u-repo"
    projects.mkdir(parents=True)
    mine = write_transcript(projects / "4e6fc3cc-eebb-4ea1-b035-ca0112dc9982.jsonl", [user_entry("mine")])
    write_transcript(projects / "5554513b-6e49-4d0b-be8f-cba212809203.jsonl", [user_entry("theirs")])
    monkeypatch.setattr(harvest, "PROJECTS_DIR", tmp_path / "projects")
    monkeypatch.delenv("CLAUDE_JOB_DIR", raising=False)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "4e6fc3cc-eebb-4ea1-b035-ca0112dc9982")

    resolved = harvest.resolve_transcript(None, None, None, tmp_path)
    assert resolved.path == mine
    assert "CLAUDE_CODE_SESSION_ID" in resolved.how

    # A job's own state still wins: in a background job the environment names the parent session.
    real = write_transcript(tmp_path / "job.jsonl", [user_entry("the job's")])
    job = tmp_path / "jobs" / "c9a20dab"
    job.mkdir(parents=True)
    (job / "state.json").write_text(json.dumps({"sessionId": "c9a20dab-1111", "linkScanPath": str(real)}))
    monkeypatch.setenv("CLAUDE_JOB_DIR", str(job))
    assert harvest.resolve_transcript(None, None, None, tmp_path).path == real


def test_an_explicit_session_that_names_nothing_is_an_error_not_a_fallback(tmp_path, monkeypatch):
    """Found 2026-09-05 by passing a nonsense `--session` inside a live session: the call resolved
    the harness's own transcript and labelled it as resolved by the environment. The caller pinned
    a session; answering about a different one is the failure this whole resolver exists to
    prevent, and it read as success."""
    projects = tmp_path / "projects" / "-home-u-repo"
    projects.mkdir(parents=True)
    write_transcript(projects / "4e6fc3cc-eebb-4ea1-b035-ca0112dc9982.jsonl", [user_entry("mine")])
    monkeypatch.setattr(harvest, "PROJECTS_DIR", tmp_path / "projects")
    monkeypatch.delenv("CLAUDE_JOB_DIR", raising=False)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "4e6fc3cc-eebb-4ea1-b035-ca0112dc9982")

    with pytest.raises(harvest.HarvestError, match=r"names no transcript"):
        harvest.resolve_transcript("nonexistent-zzz", None, None, tmp_path)


def test_expect_verifies_a_transcript_it_did_not_choose(tmp_path, monkeypatch):
    path = write_transcript(tmp_path / "s.jsonl", [user_entry("hello")])
    monkeypatch.delenv("CLAUDE_JOB_DIR", raising=False)
    resolved = harvest.resolve_transcript(str(path), None, "no-such-command", tmp_path)
    assert any("NOT FOUND" in note for note in resolved.notes)
    assert any("somebody else's session" in note for note in resolved.notes)


# --------------------------------------------------------------------------------------------
# instants
# --------------------------------------------------------------------------------------------


def test_instants_are_compared_as_moments_not_as_strings():
    """The transcript stamps UTC with `Z`, git prints local time with an offset.

    Lexically `2026-09-02T09:00:00Z` sorts before `2026-09-02T11:30:00+03:00`; as moments the
    second is earlier. A string comparison here is wrong by the offset, silently.
    """
    utc = "2026-09-02T09:00:00Z"
    local = "2026-09-02T11:30:00+03:00"
    assert utc < local, "the string comparison this rule exists to prevent"
    assert harvest.as_instant(local) < harvest.as_instant(utc)
    assert harvest.before(local, utc)


def bash_entry(command: str, timestamp: str = "2026-09-02T10:00:00.000Z") -> dict[str, object]:
    block = {"type": "tool_use", "id": "b", "name": "Bash", "input": {"command": command}}
    return blocks_entry("assistant", [block], timestamp=timestamp)


# --------------------------------------------------------------------------------------------
# git state
# --------------------------------------------------------------------------------------------


# One unpushed commit, in the `%h\x1f%an\x1f%cI\x1f%s` shape the script asks git for.
AHEAD_LOG = "abc123\x1fMe\x1f2026-09-02T10:00:00+03:00\x1fwork\n"


def test_upstream_is_read_never_typed():
    """Measured 2026-08-30 across this machine's clones: 22 of 71 were on `main`, fewer than were
    on `master`. Typing `origin/main` is wrong more often than right, and wrong quietly."""
    runner = FakeRunner({"git -C /repo rev-parse --abbrev-ref @{u}": (0, "origin/master\n", "")})
    upstream, why = harvest.upstream_of(runner, Path("/repo"))
    assert upstream == "origin/master"
    assert why == ""
    assert not any("origin/main" in " ".join(call) for call in runner.calls)


# --------------------------------------------------------------------------------------------
# skills state
# --------------------------------------------------------------------------------------------


def make_skill(root: Path, name: str, body: str, script: str = "print(1)\n") -> Path:
    skill = root / "skills" / name
    (skill / "scripts").mkdir(parents=True)
    (skill / "SKILL.md").write_text(body)
    (skill / "scripts" / "x.py").write_text(script)
    return skill


def make_installed(root: Path, name: str, body: str, script: str = "print(1)\n") -> Path:
    skill = root / name
    (skill / "scripts").mkdir(parents=True)
    (skill / "SKILL.md").write_text(body)
    (skill / "scripts" / "x.py").write_text(script)
    return skill


OLD_SCRIPT = """
PATTERN = "old"


def helper():
    return PATTERN


def cmd_sweep(args):
    return helper()


def cmd_boundary(args):
    return 1


def cmd_skills_state(args):
    return 2
"""


# --------------------------------------------------------------------------------------------
# the sweep's parsers
# --------------------------------------------------------------------------------------------


def _edit(path: Path) -> dict[str, object]:
    block = {"type": "tool_use", "id": str(path), "name": "Edit", "input": {"file_path": str(path)}}
    return blocks_entry("assistant", [block])


SWEEP_DOC = """# Consumer sweep

## When to sweep

After changing any of: the `repo-tasks-quality` manifest in `pyproject.toml`, anything under
`src/repo_tasks/configs/`, or a `quality.*` / `test.*` step that shells out to a binary.

## The sweep
"""


def test_a_throwaway_repo_under_a_scratch_root_is_set_aside_not_swept(tmp_path, monkeypatch):
    """Confirmed 2026-09-18: a repo a session `git init`-ed in its job scratchpad to probe one
    question was swept as touched — no upstream, no GitHub host, and its basename `clone` matched two
    unrelated repos' installers as consumers. It is named rather than dropped."""
    scratch_root = tmp_path / "jobs"
    real, throwaway = tmp_path / "work" / "real", scratch_root / "abc" / "tmp" / "clone"
    monkeypatch.setattr(harvest, "_scratch_roots", lambda: [scratch_root.resolve()])
    for repo in (real, throwaway):
        repo.mkdir(parents=True)
    entries = [_edit(p / "f.py") for p in (real, throwaway)]

    def runner(argv, cwd=None):
        if "rev-parse" in argv and "--show-toplevel" in argv:
            return harvest.Ran(tuple(argv), 0, str(argv[2]) + "\n", "")
        return harvest.Ran(tuple(argv), 0, "", "")

    set_aside: list[Path] = []
    monkeypatch.chdir(real)

    swept = harvest._touched_repos(runner, [], entries, set_aside)
    assert swept == [real]
    assert set_aside == [throwaway]
    # Asked for by name, it is swept.
    assert throwaway in harvest._touched_repos(runner, [str(throwaway)], [], [])


def _run(sha: str, branch: str, conclusion: str = "success", event: str = "pull_request") -> dict[str, str]:
    return {
        "databaseId": "1",
        "workflowName": "CI",
        "status": "completed",
        "conclusion": conclusion,
        "headSha": sha,
        "headBranch": branch,
        "createdAt": "2026-11-25T17:00:00Z",
        "event": event,
    }


def test_ci_reports_this_sessions_pr_runs_on_branches_since_deleted(tmp_path, monkeypatch, capsys):
    """Confirmed 2026-11-25, three harvests in one gitflow session: ten `pull_request` runs on
    `feature/*` branches, each deleted by its squash merge, and a workflow that skips `develop`. The
    sweep looked at `develop` and printed "no runs since this session began". A PR run's head is the
    feature commit this session made, so it is found by SHA; another session's run is not claimed."""
    monkeypatch.setattr(harvest.shutil, "which", lambda name: "/usr/bin/gh")
    every = [
        _run("abc1234def", "feature/settings"),
        _run("fff0000aaa", "feature/someone-else", conclusion="failure"),
        _run("0123456789", "feature/outbox", conclusion="failure"),
    ]
    runner = FakeRunner(
        {
            "gh run list --branch develop": (0, "[]", ""),
            "gh run list --limit 50": (0, json.dumps(every), ""),
            "git rev-parse --verify --quiet refs/remotes/origin/feature/settings": (1, "", ""),
            "git rev-parse --verify --quiet refs/remotes/origin/feature/outbox": (0, "x\n", ""),
        }
    )
    result = harvest.ci_runs(runner, tmp_path, "develop", "2026-11-25T09:00:00Z", ["abc1234", "0123456"])

    assert [r["headBranch"] for r in result["elsewhere"]] == ["feature/settings", "feature/outbox"]
    assert [r["headBranch"] for r in result["not_green"]] == ["feature/outbox"], "a red PR run is reported"
    harvest._print_ci(str(tmp_path), result)
    out = capsys.readouterr().out
    assert "2 runs since the session began, 1 red or not done" in out
    assert "on feature/outbox" in out
    assert "feature/someone-else" not in out


def test_ci_without_session_commits_asks_only_about_the_current_branch(tmp_path, monkeypatch):
    monkeypatch.setattr(harvest.shutil, "which", lambda name: "/usr/bin/gh")
    runner = FakeRunner({"gh run list --branch main": (0, "[]", "")})
    assert harvest.ci_runs(runner, tmp_path, "main", None)["elsewhere"] == []
    assert not any("--limit 50" in " ".join(call) for call in runner.calls)


def test_a_loopback_bind_does_not_close_the_finding(tmp_path, monkeypatch):
    """Liveness and bind address are two of three questions; the third is what it serves.

    Confirmed 2026-09-02: an `http.server` deliberately bound to `127.0.0.1`, orphaned, three and a
    half hours old, serving a repository root whose gitignored `.env` answered 200. A check framed
    entirely as reachability terminates at the safe-looking branch.
    """
    served = tmp_path / "repo"
    (served / ".git").mkdir(parents=True)
    (served / ".env").write_text("SECRET=1\n")
    ss_output = (
        "State  Recv-Q Send-Q Local Address:Port Peer Address:Port Process\n"
        'LISTEN 0      5      127.0.0.1:8765     0.0.0.0:*         users:(("python3",pid=42,fd=3))\n'
    )
    runner = FakeRunner({"ss -ltnp": (0, ss_output, "")})
    table = {42: harvest.Process(1, 42, "S", 12862, f"python3 -m http.server 8765 --directory {served}")}
    result = harvest.sockets(runner, table)
    listener = result["listeners"][0]
    assert listener["exposed"] is False, "the bind really is loopback"
    assert result["over_a_repo"] == [listener], "and it is still a finding"
    assert listener["processes"][0]["readable_secrets"] == [".env"]


def test_a_browsers_working_directory_is_not_what_it_serves(tmp_path):
    """Every process has a cwd; reading one as "what it serves" turned a browser that happened to
    be started from a repository into a finding about that repository."""
    ss_output = 'LISTEN 0 5 127.0.0.1:9533 0.0.0.0:* users:(("chrome",pid=99,fd=7))\n'
    runner = FakeRunner({"ss -ltnp": (0, "header\n" + ss_output, "")})
    table = {99: harvest.Process(1, 99, "S", 500, "/opt/chrome --remote-debugging-port=9533")}
    result = harvest.sockets(runner, table)
    assert result["over_a_repo"] == []
    assert "serves" not in result["listeners"][0]["processes"][0]


@pytest.mark.parametrize(
    "host",
    ["127.0.0.1", "127.0.0.53%lo", "127.0.0.54", "127.1.2.3", "::1", "[::1]", "[::ffff:127.0.0.1]", "localhost"],
)
def test_all_of_the_loopback_range_is_loopback(host):
    """Confirmed 2026-09-12 on this skill's own sweep: systemd-resolved's `127.0.0.53%lo:53` and
    `127.0.0.54:53` were reported `EXPOSED beyond loopback`, because loopback was a tuple of four
    spellings rather than a range. The first one names the `lo` interface in its own zone suffix."""
    assert harvest.is_loopback(host) is True


@pytest.mark.parametrize("host", ["0.0.0.0", "[::]", "::", "*", "192.168.1.5", "10.0.0.1", "not-an-address"])
def test_a_wildcard_or_routable_bind_stays_exposed(host):
    """The asymmetry is the point: the failure this row exists to prevent is calling a reachable
    server safe, so anything that does not parse as loopback is reported as exposed."""
    assert harvest.is_loopback(host) is False


def test_a_listener_says_whether_a_session_still_holds_it():
    """Step 5's rule turns on "reparented to `systemd --user` rather than held by a live session",
    and until 2026-09-06 the sweep printed neither the parent nor its command. Confirmed 2026-09-05:
    deciding what to report took two further `ps -o pid,ppid` calls the sweep had the data for, and
    without the second one "orphaned" would have been an assumption."""
    ss_output = 'LISTEN 0 5 127.0.0.1:8765 0.0.0.0:* users:(("python3",pid=42,fd=3))\n'
    runner = FakeRunner({"ss -ltnp": (0, "header\n" + ss_output, "")})
    table = {
        7: harvest.Process(1, 7, "S", 90000, "/usr/lib/systemd/systemd --user"),
        42: harvest.Process(7, 42, "S", 900, "python3 -m http.server 8765"),
    }
    served = harvest.sockets(runner, table)["listeners"][0]["processes"][0]
    assert served["orphaned"] is True, "parented to systemd --user, so no session holds it"
    assert served["parent"].endswith("systemd --user")

    table[42] = harvest.Process(7, 42, "S", 900, "python3 -m http.server 8765")
    table[7] = harvest.Process(1, 7, "S", 90000, "-zsh")
    held = harvest.sockets(runner, table)["listeners"][0]["processes"][0]
    assert held["orphaned"] is False, "a live shell holds it — somebody is working"


def test_a_parent_missing_from_the_listing_is_unknown_rather_than_orphaned():
    """The sweep supplies this fact; inventing it would defeat the point of supplying it."""
    proc = harvest.Process(4242, 99, "S", 900, "python3 -m http.server")
    assert harvest.parentage({99: proc}, proc)["orphaned"] is None


class BoundedTable(dict[int, object]):
    """A process table that refuses to be walked forever.

    The bug this guards was an ancestor walk with no visited-set: a `ppid` cycle made it append
    until the machine ran out of memory. Reproducing that literally would hang the suite for
    thirteen minutes and then die, which is what it did in CI — so the table bounds the walk and
    fails immediately instead. The limit is far above what a correct walk needs (a few lookups for
    the chain, then at most twelve per process for the descendant walk) and far below anything a
    runaway reaches.

    `Process` is not available as a type here: the script is loaded by path, so every symbol it
    exposes is a value rather than a name a type expression can use — the same reason this file
    suppresses `reportAny` at the top.
    """

    def __init__(self, rows: dict[int, object], limit: int = 1000):
        super().__init__(rows)
        self.limit: int = limit
        self.lookups: int = 0

    @override
    def __getitem__(self, key: int) -> object:
        self.lookups += 1
        if self.lookups > self.limit:
            raise AssertionError(f"walked the process table {self.limit} times — it is not terminating")
        return super().__getitem__(key)


# --------------------------------------------------------------------------------------------
# attribution: a time window is not evidence of who did the thing
#
# Four checks in this file have made the same mistake, and the corpus now treats it as one defect
# with per-check mechanisms rather than four coincidences. `_correction_overlap` and the docker
# rows were fixed first; the two below are the same root in the library and the plans store.


# --------------------------------------------------------------------------------------------
# the claims count
# --------------------------------------------------------------------------------------------


# --------------------------------------------------------------------------------------------
# what an earlier harvest in this session already filed
# --------------------------------------------------------------------------------------------


def write_entry(path: str, timestamp: str = "2026-09-07T08:20:00.000Z", content: str = "") -> dict[str, object]:
    block = {"type": "tool_use", "id": "w", "name": "Write", "input": {"file_path": path, "content": content}}
    return blocks_entry("assistant", [block], timestamp=timestamp)


def edit_entry(path: str, old: str, new: str) -> dict[str, object]:
    block = {
        "type": "tool_use",
        "id": "e",
        "name": "Edit",
        "input": {"file_path": path, "old_string": old, "new_string": new},
    }
    return blocks_entry("assistant", [block])


def powershell_entry(command: str, timestamp: str = "2026-09-02T10:00:00.000Z") -> dict[str, object]:
    block = {"type": "tool_use", "id": "p", "name": "PowerShell", "input": {"command": command}}
    return blocks_entry("assistant", [block], timestamp=timestamp)


def _scan_runner(scan_exit: int, scan_out: str) -> FakeRunner:
    exe = sys.executable
    return FakeRunner(
        {
            "git -C /repo log --no-walk": (0, "200 bbb\n100 aaa\n", ""),
            f"{exe} /plans.py scan --mode history --path /repo --commits aaa": (scan_exit, scan_out, ""),
        }
    )


def test_a_public_repos_session_commits_are_scanned_from_the_first_one(capsys):
    """Filed 2026-09-26: 13 commits and 8 pushes to a public repo, no scan, and a sweep reporting all
    clean. The row counts the commits and the scans, and runs the scan itself over exactly the
    session's commits (decided 2026-11-29)."""
    commands = [
        "python3 plans.py scan --mode outgoing",  # no --path: ran in the session's repo
        "git commit -m x",
        "python3 plans.py scan --path /elsewhere/other",  # names another repo
    ]
    runner = _scan_runner(1, "x\n2 hit(s) over history, against 3 private term(s)\n")
    row = harvest.public_repo_scan(
        runner, Path("/plans.py"), Path("/repo"), "own/repo", ["aaa", "bbb"], commands, Path("/repo")
    )
    assert row == {
        "repo": str(Path("/repo")),
        "rel": "own/repo",
        "commits": 2,
        "scans_named": 1,
        "scan": f"scan --mode history --path {Path('/repo')} --commits aaa bbb",
        "hits": 2,
    }
    harvest._print_scans({"available": True, "repos": [row]})
    assert "a private name or secret is in this session's commits" in capsys.readouterr().out


def test_a_clean_scan_with_no_scan_before_it_still_says_so(capsys):
    runner = _scan_runner(0, "0 hit(s) over history, against 3 private term(s)\n")
    row = harvest.public_repo_scan(runner, Path("/plans.py"), Path("/repo"), "own/repo", ["aaa"], ["git push"])
    assert row["hits"] == 0
    assert row["scans_named"] == 0
    harvest._print_scans({"available": True, "repos": [row]})
    assert "no scan ran before these commits went out" in capsys.readouterr().out


@pytest.mark.parametrize("quote", ['"', "'"], ids=["double", "single"])
def test_a_scan_whose_script_path_is_quoted_is_counted(quote: str):
    """2026-12-31: two scans ran before two pushes, both `python3 "$HOME/…/plans.py" scan` inside a
    longer call, and the sweep said none had."""
    command = f"git commit -m x; python3 {quote}$HOME/skills/plans.py{quote} scan --mode outgoing && git push"
    runner = _scan_runner(0, "0 hit(s) over history, against 3 private term(s)\n")
    row = harvest.public_repo_scan(
        runner, Path("/plans.py"), Path("/repo"), "own/repo", ["aaa"], [command], Path("/repo")
    )
    assert row["scans_named"] == 1


def test_a_scan_that_printed_no_count_is_a_failure_not_a_clean_result(capsys):
    row = harvest.public_repo_scan(_scan_runner(2, ""), Path("/plans.py"), Path("/repo"), "own/repo", ["aaa"], [])
    assert row["hits"] is None
    harvest._print_scans({"available": True, "repos": [row]})
    assert "FAILED" in capsys.readouterr().out


SHARED_PLAN = """\
# consumer transitions

- `inv quality.precommit` here: 0 errors, 0 warnings, 294 unit tests.
- one more measured row: 353 tests

## Appended

- the anchor line, 27 tests, which this session's edit repeated
"""


def result_entry(content: object, timestamp: str = "2026-09-07T12:00:00.000Z") -> dict[str, object]:
    block = {"type": "tool_result", "tool_use_id": "b", "content": content}
    return blocks_entry("user", [block], timestamp=timestamp)


def _repo_row(count: int) -> dict[str, object]:
    ahead = [{"sha": f"{n:07x}", "when": "2026-12-23", "author": "T", "subject": "s"} for n in range(count)]
    return {
        "path": "/r",
        "branch": "main",
        "upstream": "origin/main",
        "fetch": "ok",
        "dirty": [],
        "ahead": ahead,
        "overlap": [],
        "notes": [],
    }


def _child(pid: int, ppid: int, args: str) -> dict[str, object]:
    return {"pid": pid, "ppid": ppid, "stat": "", "etimes": 5, "args": args, "parent": "x", "orphaned": False}


def test_a_receipt_counts_only_as_tool_output_at_a_line_start():
    """A session that quotes a commit line in its own prose, or reads a log that prints the id bare,
    did not make that commit."""
    entries = [
        blocks_entry("assistant", [{"type": "text", "text": "[main 1111111] committed earlier"}]),
        result_entry("2222222 agent-skills: a subject, as git log --oneline prints it"),
        result_entry("see [main 3333333] inside a sentence"),
        result_entry("[main (root-commit) 4444444] first\n"),
        result_entry([{"type": "text", "text": "noise\ncommitted: 5555555555ab in /x"}]),
    ]
    assert harvest.commit_receipts(entries) == ["4444444", "5555555555ab"]


def test_a_reference_clone_is_not_a_repo_this_session_owns(tmp_path, monkeypatch):
    """One `cd` into a vendor clone to read its refspec pulled it into the sweep, which then
    fetched a stranger's remote and reported eight of that project's CI runs as findings."""
    library = tmp_path / "research"
    (library / "repos" / "github.com--astral-sh--uv").mkdir(parents=True)
    monkeypatch.setenv("RESEARCH_HOME", str(library))
    entries = [
        blocks_entry(
            "assistant",
            [
                {
                    "type": "tool_use",
                    "id": "a",
                    "name": "Bash",
                    "input": {"command": f"cd {library}/repos/github.com--astral-sh--uv && git status"},
                }
            ],
        )
    ]

    def runner(argv, cwd=None):
        if "rev-parse" in argv and "--show-toplevel" in argv:
            return harvest.Ran(tuple(argv), 0, str(argv[2]) + "\n", "")
        return harvest.Ran(tuple(argv), 0, "", "")

    swept = harvest._touched_repos(runner, [], entries)
    assert not any("github.com--astral-sh--uv" in str(p) for p in swept)


def test_a_reference_clone_outside_research_home_is_excluded_too(tmp_path):
    """The 2026-09-02 exclusion keyed on `$RESEARCH_HOME`, and the identical failure recurred one
    path away on 2026-09-08: a session probing text-only clones built a second library under its own
    scratchpad, and the sweep fetched that clone's remote, read its CI, and reported the untracked
    `SOURCE.md` as dirt — the same two symptoms in a tree the location test could not see.

    A library is recognisable by shape, so that is what is matched: a `SOURCE.md` under a `repos/`
    bucket. Both halves are needed — `SOURCE.md` alone would exclude any project shipping one, and a
    `repos/` parent alone would exclude a legitimate checkout in a directory of that name.
    """
    entry = tmp_path / "scratch" / "store" / "repos" / "github.com--intellectronica--ruler"
    entry.mkdir(parents=True)
    (entry / "SOURCE.md").write_text("url: x\n", encoding="utf-8")
    assert harvest._is_library_entry(entry)

    # Neither half on its own.
    plain = tmp_path / "repos" / "an-actual-project"
    plain.mkdir(parents=True)
    assert not harvest._is_library_entry(plain), "a checkout under a repos/ directory is still a checkout"

    sourced = tmp_path / "projects" / "ships-a-source-md"
    sourced.mkdir(parents=True)
    (sourced / "SOURCE.md").write_text("not a library entry\n", encoding="utf-8")
    assert not harvest._is_library_entry(sourced)


def test_a_clean_store_is_not_lectured_about_costs_it_is_not_paying(capsys):
    """The consequence lines hang off findings, not off the section. A store with nothing to report
    printing two paragraphs about what unpushed commits would cost is the alarm-fatigue shape this
    corpus refuses everywhere else."""
    harvest._print_store({"store": "plans", "path": "/home/x/plans", "present": True, "dirty": [], "unpushed": []})
    out = capsys.readouterr().out

    assert "off-machine backup" not in out
    assert "add-a-new-file fallback" not in out


# --------------------------------------------------------------------------------------------
# the shape of the tool itself
# --------------------------------------------------------------------------------------------


def test_the_live_runner_never_uses_a_shell(monkeypatch):
    """No shell means no pipe, and no pipe means the exit code is the command's own.

    Every documented failure in this area came from a filter reporting its own success, so this is
    checked rather than intended.
    """
    seen: dict[str, object] = {}

    class Result:
        returncode: int = 0
        stdout: str = ""
        stderr: str = ""

    def fake_run(args, **kwargs):
        seen["args"] = args
        seen["kwargs"] = kwargs
        return Result()

    monkeypatch.setattr(harvest.subprocess, "run", fake_run)
    harvest.LiveRunner()(["git", "status"])
    assert seen["args"] == ["git", "status"]
    assert "shell" not in str(seen["kwargs"]), "shell=True would let a pipe eat the exit code"


def test_a_missing_binary_is_an_exit_code_not_a_crash(monkeypatch):
    def fake_run(args, **kwargs):
        raise FileNotFoundError(args[0])

    monkeypatch.setattr(harvest.subprocess, "run", fake_run)
    ran = harvest.LiveRunner()(["docker", "images"])
    assert ran.code == 127
    assert not ran.ok


def test_every_subcommand_accepts_the_shared_flags_after_its_name():
    """`harvest.py turns --json` has to work: declared only above the subcommand, argparse takes
    the flag only *before* it, which reads as the flag having been ignored."""
    for command in ("turns", "sweep"):
        args = harvest.build_parser().parse_args([command, "--json"])
        assert args.json is True
        assert args.command == command


# --------------------------------------------------------------------------------------------
# finding the skills checkout


def test_the_checkout_is_found_by_walking_up_from_the_script(tmp_path):
    repo = tmp_path / "anywhere" / "my-skills"
    (repo / "skills").mkdir(parents=True)
    (repo / ".git").mkdir()
    script = repo / "skills" / "session-harvest" / "scripts" / "harvest.py"
    script.parent.mkdir(parents=True)
    script.write_text("", encoding="utf-8")

    assert harvest.find_checkout(None, start=script) == repo


def test_no_checkout_asks_rather_than_guessing_at_a_path(tmp_path):
    """This carried a hard-coded `~/projects/<owner>/<repo>` fallback until 2026-09-03 — the
    author's own checkout, in code shipped to strangers. It was guarded and so harmed nobody, which
    is exactly why it survived review: a path that only ever helps one machine is invisible
    everywhere else, right up until someone else's directory happens to match it."""
    stranded = tmp_path / "installed" / "session-harvest" / "scripts" / "harvest.py"
    stranded.parent.mkdir(parents=True)
    stranded.write_text("", encoding="utf-8")

    with pytest.raises(harvest.HarvestError, match="pass --checkout"):
        harvest.find_checkout(None, start=stranded)


def test_an_explicit_path_without_skills_is_rejected(tmp_path):
    with pytest.raises(harvest.HarvestError, match="no skills/ directory"):
        harvest.find_checkout(str(tmp_path))


def _source_repo(root: Path, *parts: str, skill: str = "session-harvest") -> Path:
    repo = root.joinpath(*parts)
    (repo / ".git").mkdir(parents=True)
    (repo / "skills" / skill).mkdir(parents=True)
    (repo / "skills" / skill / "SKILL.md").write_text("---\nname: x\ndescription: y\n---\n", encoding="utf-8")
    return repo


def _stranded_script(tmp_path: Path) -> Path:
    stranded = tmp_path / "installed" / "session-harvest" / "scripts" / "harvest.py"
    stranded.parent.mkdir(parents=True)
    stranded.write_text("", encoding="utf-8")
    return stranded


@pytest.mark.parametrize("layout", [("github.com-someone", "my-skills"), ("my-skills",)])
def test_the_checkout_is_detected_under_the_projects_root_whatever_its_layout(tmp_path, monkeypatch, layout):
    """The installed copy has no repo above it, so until 2026-09-05 the author's own machine could
    not answer step 0 from the install without `--checkout`. Detection walks the projects root
    `plan-conveyor` is configured with, so a `<root>/<host>/<repo>` tree and a flat `<root>/<repo>` one
    both resolve, and no script names either layout."""
    projects = tmp_path / "projects"
    repo = _source_repo(projects, *layout)
    _source_repo(projects, "other", "unrelated", skill="something-else")
    monkeypatch.setattr(harvest, "projects_root", lambda: projects)

    assert harvest.find_checkout(None, start=_stranded_script(tmp_path)) == repo


def test_two_checkouts_holding_the_skill_ask_rather_than_pick(tmp_path, monkeypatch):
    """A fork beside its upstream is a decision, and picking one silently would file fixes into a
    repo the user did not mean."""
    projects = tmp_path / "projects"
    _source_repo(projects, "upstream", "my-skills")
    _source_repo(projects, "fork", "my-skills")
    monkeypatch.setattr(harvest, "projects_root", lambda: projects)

    with pytest.raises(harvest.HarvestError, match=r"several checkouts.*pass --checkout"):
        harvest.find_checkout(None, start=_stranded_script(tmp_path))


def test_a_configured_checkout_beats_detection(tmp_path, monkeypatch):
    """Explicit argument, then the skill's own variable, then detection — the order every script
    in this corpus resolves a location in."""
    projects = tmp_path / "projects"
    _source_repo(projects, "detected")
    configured = _source_repo(tmp_path, "elsewhere")
    monkeypatch.setattr(harvest, "projects_root", lambda: projects)
    monkeypatch.setenv("SESSION_HARVEST_CHECKOUT", str(configured))

    assert harvest.find_checkout(None, start=_stranded_script(tmp_path)) == configured


def test_a_symlinked_repo_is_not_followed_by_detection(tmp_path, monkeypatch):
    projects = tmp_path / "projects"
    real = _source_repo(tmp_path, "outside", "my-skills")
    projects.mkdir()
    try:
        (projects / "linked").symlink_to(real)
    except OSError as exc:
        pytest.skip(f"this runner cannot create a symlink: {exc}")
    monkeypatch.setattr(harvest, "projects_root", lambda: projects)

    with pytest.raises(harvest.HarvestError, match="no skills checkout found"):
        harvest.find_checkout(None, start=_stranded_script(tmp_path))


def test_the_no_checkout_error_says_what_a_reader_does_with_skill_friction(tmp_path):
    with pytest.raises(harvest.HarvestError, match=r"report skill friction.*file nothing"):
        harvest.find_checkout(None, start=_stranded_script(tmp_path))


# --------------------------------------------------------------------------------------------
# plan-conveyor' locations are read as configuration, never re-derived


def test_the_stores_and_projects_root_come_from_plan_conveyor_config(tmp_path, monkeypatch):
    """`harvest.py` used to carry its own `~/plans` and `~/plans-sensitive` defaults beside the ones
    in `plans.py` — two copies of a default that had to agree, with nothing keeping them in step.
    The contract is the config file and the variables, which both skills read."""
    config = tmp_path / "plan-conveyor.toml"
    config.write_text(
        f'projects_root = "{(tmp_path / "code").as_posix()}"\nstore = "{(tmp_path / "ideas").as_posix()}"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("PLAN_CONVEYOR_CONFIG", str(config))
    monkeypatch.delenv("PLANS_HOME", raising=False)
    monkeypatch.delenv("PLANS_SENSITIVE_HOME", raising=False)

    stores = dict(harvest._stores())

    assert REAL_PROJECTS_ROOT() == tmp_path / "code"
    assert stores["plans"] == tmp_path / "ideas"
    assert stores["plans-sensitive"] == tmp_path / "ideas-sensitive", "the sensitive tier derives from the store"


def test_the_variable_beats_the_config_for_a_store(tmp_path, monkeypatch):
    config = tmp_path / "plan-conveyor.toml"
    config.write_text(f'store = "{(tmp_path / "ideas").as_posix()}"\n', encoding="utf-8")
    monkeypatch.setenv("PLAN_CONVEYOR_CONFIG", str(config))
    monkeypatch.setenv("PLANS_HOME", str(tmp_path / "pinned"))
    monkeypatch.delenv("PLANS_SENSITIVE_HOME", raising=False)

    assert dict(harvest._stores())["plans"] == tmp_path / "pinned"


def test_a_missing_or_broken_config_falls_back_to_the_documented_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("PLAN_CONVEYOR_CONFIG", str(tmp_path / "nowhere.toml"))
    monkeypatch.delenv("PLANS_HOME", raising=False)
    monkeypatch.delenv("PLANS_SENSITIVE_HOME", raising=False)
    assert dict(harvest._stores())["plans"] == Path.home() / "plans"

    broken = tmp_path / "broken.toml"
    broken.write_text("store = [unclosed\n", encoding="utf-8")
    monkeypatch.setenv("PLAN_CONVEYOR_CONFIG", str(broken))
    assert harvest.plan_conveyor_config() == {}


# --------------------------------------------------------------------------------------------
# the transcript directory is named the way the harness names it


def test_by_content_scopes_to_the_slug_the_harness_writes(tmp_path, monkeypatch):
    """Claude Code slugs a project path as `[^a-zA-Z0-9]` -> `-` (read from the binary
    2026-09-05). This lookup replaced only `/` and `.`, so a cwd holding an underscore looked in a
    directory that does not exist and fell back to searching every project on the machine — where a
    marker distinctive within one project is rarely distinctive at all."""
    projects = tmp_path / "projects"
    own = projects / "-home-u-projects-my-repo"
    other = projects / "-home-u-projects-other"
    own.mkdir(parents=True)
    other.mkdir(parents=True)
    (own / "a.jsonl").write_text("ran the marker here\n", encoding="utf-8")
    (other / "b.jsonl").write_text("ran the marker here\n", encoding="utf-8")
    monkeypatch.setattr(harvest, "PROJECTS_DIR", projects)

    hits = harvest._by_content("the marker", Path("/home/u/projects/my_repo"))

    assert hits == [own / "a.jsonl"]


def test_a_path_past_the_slug_cap_searches_machine_wide(tmp_path, monkeypatch):
    """Past 200 characters the harness appends a hash this script cannot recompute, so the scoped
    directory cannot be named and the honest fallback is the whole store, not a guessed name."""
    projects = tmp_path / "projects"
    (projects / "-deep").mkdir(parents=True)
    (projects / "-deep" / "a.jsonl").write_text("the marker\n", encoding="utf-8")
    monkeypatch.setattr(harvest, "PROJECTS_DIR", projects)
    deep = Path("/home/u/" + "/".join(["directory"] * 30))

    assert harvest.project_slug(deep) == ""
    assert harvest._by_content("the marker", deep) == [projects / "-deep" / "a.jsonl"]


def test_expect_selects_a_command_containing_double_quotes(tmp_path, monkeypatch):
    """The transcript stores a command as a JSON string, so `"` is `\\"` on disk and a raw substring
    search misses the exact command a caller is most likely to paste. Confirmed 2026-09-05:
    `--expect 'git tag -l "SINGLE-LINE-TEST"'` reported `no transcript resolved` against a
    transcript holding that command three times, while the vaguer `git tag -l` resolved it — the
    more specific needle being the one that fails.
    """
    projects = tmp_path / "projects"
    own = projects / "-home-u-projects-my-repo"
    own.mkdir(parents=True)
    command = 'git tag -l "SINGLE-LINE-TEST"'
    write_transcript(own / "a.jsonl", [user_entry(f"ran {command} here")])
    monkeypatch.setattr(harvest, "PROJECTS_DIR", projects)

    raw = (own / "a.jsonl").read_text(encoding="utf-8")
    assert command not in raw, "the escaping this test is about"
    assert harvest._by_content(command, Path("/home/u/projects/my-repo")) == [own / "a.jsonl"]


def test_expect_still_says_not_found_for_a_quoted_command_that_is_absent():
    """The matcher must not become a matcher for anything: a quote-carrying needle that is genuinely
    absent still has to miss, or the self-check note becomes decoration."""
    stored = json.dumps({"cmd": 'git tag -l "PRESENT"'})
    assert harvest._contains('git tag -l "PRESENT"', stored)
    assert not harvest._contains('git tag -l "ABSENT"', stored)


# --------------------------------------------------------------------------------------------
# the sweep's Windows arms, against the documented output shapes
#
# Nothing in this repo has run on Windows; these pin the parsers to the column layouts the tools
# document, and the Windows CI leg is what turns them from reasoned into measured.


def test_windows_netstat_listeners_use_the_same_shape_as_ss(tmp_path, monkeypatch):
    """`netstat -ano` prints the pid alone, so the name comes from the process table; only TCP rows
    in LISTENING state are listeners, and a UDP row has no state column at all. The served
    directory still resolves through `--directory`, which is the only route on Windows since there
    is no `/proc` to read a cwd from."""
    monkeypatch.setattr(harvest, "WINDOWS", True)
    served = tmp_path / "repo"
    (served / ".git").mkdir(parents=True)
    (served / ".env").write_text("SECRET=1\n")
    listing = (
        "\nActive Connections\n\n"
        "  Proto  Local Address          Foreign Address        State           PID\n"
        "  TCP    0.0.0.0:8765           0.0.0.0:0              LISTENING       42\n"
        "  TCP    [::1]:9000             [::]:0                 LISTENING       43\n"
        "  TCP    127.0.0.1:52000        127.0.0.1:443          ESTABLISHED     42\n"
        "  UDP    0.0.0.0:5353           *:*                                    44\n"
    )
    runner = FakeRunner({"netstat -ano": (0, listing, "")})
    table = {
        42: harvest.Process(1, 42, "", 100, f"C:\\Python\\python.exe -m http.server 8765 --directory {served}"),
        43: harvest.Process(1, 43, "", 50, "node.exe server.js"),
    }

    result = harvest.sockets(runner, table)

    assert [x["local"] for x in result["listeners"]] == ["0.0.0.0:8765", "[::1]:9000"]
    exposed, loopback = result["listeners"]
    assert exposed["exposed"] is True
    assert loopback["exposed"] is False
    assert exposed["processes"][0]["name"] == "python.exe"
    assert exposed["processes"][0]["readable_secrets"] == [".env"]
    served_keys = {"serves", "is_repo_root", "readable_secrets"}
    assert [(p["name"], p["pid"]) for p in loopback["processes"]] == [("node.exe", 43)]
    assert not served_keys & set(loopback["processes"][0]), "nothing is claimed about what it serves"
    assert result["over_a_repo"] == [exposed]


# --------------------------------------------------------------------------------------------
# whose commit it is, and what the sweep says of a repo
# --------------------------------------------------------------------------------------------

MADE_AT = datetime(2026, 12, 26, 2, 0, 5, tzinfo=UTC).timestamp()


def committing(command: str, output: str = "", tool: str = "PowerShell") -> list[dict[str, object]]:
    """A shell call that ran from 02:00:00 to 02:00:10."""
    use = {"type": "tool_use", "id": "t1", "name": tool, "input": {"command": command}}
    result = {"type": "tool_result", "tool_use_id": "t1", "content": output}
    return [
        blocks_entry("assistant", [use], "2026-12-26T02:00:00.000Z"),
        blocks_entry("user", [result], "2026-12-26T02:00:10.000Z"),
    ]


def test_a_quiet_commit_is_this_sessions_by_the_time_of_its_call():
    """`git commit -q` prints no receipt: 0 of this script's own author's 3 commits were known, 2026-12-26."""
    made = harvest.commits_made(committing("git commit -q -m x"))
    assert made.receipts == ()
    assert made.mine("abc1234", MADE_AT)
    assert not made.mine("abc1234", MADE_AT + 60), "somebody else's, a minute later"


def test_a_call_that_only_reads_claims_no_commit():
    assert not harvest.commits_made(committing("git log -5")).mine("abc1234", MADE_AT)


def test_a_commit_made_in_the_background_counts_until_the_task_is_reported_done():
    entries = committing("pytest; git commit -q -m x", "was moved to the background (ID: b1)")
    done = "<task-notification><tool-use-id>t1</tool-use-id></task-notification>"
    entries.append({"type": "queue-operation", "timestamp": "2026-12-26T02:05:00.000Z", "content": done})
    made = harvest.commits_made(entries)
    assert made.mine("abc1234", MADE_AT + 200)
    assert not made.mine("abc1234", MADE_AT + 400)


def test_a_receipt_is_enough_whatever_the_time():
    made = harvest.commits_made(committing("inv release", "[main abc1234] a subject"))
    assert made.mine("abc1234def", MADE_AT + 9999)


def test_what_a_subagent_did_belongs_to_the_session(tmp_path: Path):
    folder = tmp_path / "s1" / "subagents"
    folder.mkdir(parents=True)
    write_transcript(folder / "agent-a.jsonl", committing("git commit -q -m x"))
    entries = harvest.agents_entries(tmp_path / "s1.jsonl")
    assert harvest.commits_made(entries).mine("abc1234", MADE_AT)


UPSTREAM = {"git -C /repo rev-parse --abbrev-ref @{u}": (0, "origin/main\n", "")}


def log_line(sha: str, when: float, subject: str) -> str:
    return "\x1f".join([sha, str(int(when)), "T", subject]) + "\n"


def test_this_sessions_commits_are_listed_and_the_others_counted(capsys: pytest.CaptureFixture[str]):
    log = log_line("a" * 40, MADE_AT, "mine") + log_line("b" * 40, MADE_AT + 600, "theirs")
    runner = FakeRunner({**UPSTREAM, "git -C /repo log origin/main..HEAD": (0, log, "")})
    made = harvest.commits_made(committing("git commit -q -m x"))
    state = harvest.asdict(harvest.repo_state(runner, Path("/repo"), False, made))
    harvest._print_repo(state)
    out = capsys.readouterr().out
    assert "unpushed: 1 of this session, 1 not known to be" in out
    assert "mine" in out
    assert "theirs" not in out
    harvest._print_repo(state, verbose=True)
    assert "theirs" in capsys.readouterr().out


def test_a_branch_without_an_upstream_counts_what_no_remote_has():
    """An agent's worktree branch never has one, and its commits are the likeliest to be forgotten."""
    log = log_line("a" * 40, MADE_AT, "mine")
    runner = FakeRunner(
        {
            "git -C /repo rev-parse --abbrev-ref @{u}": (128, "", "fatal: no upstream"),
            "git -C /repo log HEAD --not --remotes": (0, log, ""),
        }
    )
    state = harvest.repo_state(runner, Path("/repo"), True, harvest.Made())
    assert (state.upstream, len(state.ahead)) == (None, 1)


def test_a_failed_fetch_says_the_whole_cause_and_how_old_the_ref_is():
    """git names the cause first and advice last; keeping only the last line hid it (2026-09-28)."""
    err = "git@github.com: Permission denied (publickey).\nPlease make sure you have access\nand the repository exists."
    runner = FakeRunner(
        {
            **UPSTREAM,
            "git -C /repo fetch origin": (128, "", err),
            "git -C /repo log -1 --format=%cr origin/main": (0, "3 days ago\n", ""),
        }
    )
    state = harvest.repo_state(runner, Path("/repo"), True, harvest.Made())
    assert "Permission denied (publickey)" in state.fetch
    assert any("3 days ago" in note for note in state.notes)
    assert any("ssh agent" in note for note in state.notes)


def test_a_log_that_failed_is_not_read_as_zero():
    runner = FakeRunner({**UPSTREAM, "git -C /repo log origin/main..HEAD": (128, "", "fatal: ambiguous argument")})
    state = harvest.repo_state(runner, Path("/repo"), False, harvest.Made())
    assert any("exited 128" in note for note in state.notes)


def test_plans_and_uninstalled_skills_come_from_the_commits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    source, installed = tmp_path / "repo" / "skills" / "a-skill", tmp_path / "hub" / "a-skill"
    for folder, text in ((source, "new"), (installed, "old")):
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(text, encoding="utf-8")
    monkeypatch.setattr(harvest, "INSTALLED_SKILLS", tmp_path / "hub")
    repo = tmp_path / "repo"
    files = "plans/2026-12-26-a-topic.md\nskills/a-skill/SKILL.md\nskills/never-installed/SKILL.md\nsrc/a.py\n"
    runner = FakeRunner({f"git -C {repo} show --name-only": (0, files, "")})
    found = harvest.session_commits(runner, repo, ["a" * 40])
    assert found == {"commits": 1, "plans": ["plans/2026-12-26-a-topic.md"], "skills_not_installed": ["a-skill"]}
    (installed / "SKILL.md").write_text("new", encoding="utf-8")
    (installed / "LICENSE").write_text("added by the installer", encoding="utf-8")
    assert harvest.session_commits(runner, repo, ["a" * 40])["skills_not_installed"] == []
    (installed / "gone-from-the-source.md").write_text("old", encoding="utf-8")
    assert harvest.session_commits(runner, repo, ["a" * 40])["skills_not_installed"] == ["a-skill"]


def test_a_long_sessions_plans_are_the_newest_and_a_count(capsys: pytest.CaptureFixture[str]):
    """A session of weeks had 66, printed for each checkout of the repo."""
    state = {"path": "/r", "branch": "main", "upstream": "", "fetch": "ok", "dirty": [], "ahead": [], "notes": []}
    state |= {"commits": 30, "plans": [f"plans/2026-12-{day:02}-a.md" for day in range(1, 21)]}
    harvest._print_repo(state)
    out = capsys.readouterr().out
    assert "2026-12-20-a.md" in out
    assert "2026-12-01-a.md" not in out
    assert "+12 older" in out
    harvest._print_repo(state, verbose=True)
    assert "2026-12-01-a.md" in capsys.readouterr().out


def test_a_store_says_whose_uncommitted_plan_to_commit(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    (tmp_path / ".git").mkdir()
    runner = FakeRunner({f"git -C {tmp_path} status --porcelain": (0, "?? a.md\n", "")})
    harvest._print_store(harvest.store_state(runner, "plans", tmp_path))
    assert "1 uncommitted" in capsys.readouterr().out
    harvest._print_store(harvest.store_state(FakeRunner(), "plans", tmp_path))
    assert capsys.readouterr().out == "", "nothing to do, nothing printed"


def test_plans_filed_while_the_session_ran_are_named_and_older_ones_counted(capsys: pytest.CaptureFixture[str]):
    queue = {"absorbable": [{"name": "2026-12-01-old.md"}, {"name": "2026-12-26-new.md"}]}
    harvest._print_absorb("/repo", {"queue": queue}, "2026-12-26")
    out = capsys.readouterr().out
    assert "2, 1 of them since" in out
    assert "2026-12-26-new.md" in out
    assert "2026-12-01-old.md" not in out
