#!/usr/bin/env python3
"""What a close-out cannot see in its own context: the user's own words, and the state of git, CI and the
plans stores.

    harvest.py turns [--expect '<a command this session ran>']   # every message and answer of the user
    harvest.py sweep                                             # this session's rows in full, others' as a count

The transcript resolves, in order, from `--session <id|path>`, a background job's `state.json`
(`$CLAUDE_JOB_DIR`), Claude Code's `$CLAUDE_CODE_SESSION_ID`, and last `--expect`, by content. `--expect`
beside another route checks that the transcript is this session's.

Read-only: nothing here writes a file, commits, pushes or deletes. External commands run without a shell, so
no pipe can hide an exit code. Stdlib only. `leftovers.py` and `closing.py` beside it use its process table,
sockets and configuration readers. Exit codes: 0 ok, 1 error, 2 usage.
"""

from __future__ import annotations

import io
import sys

# Before any import below: `tomllib` and `datetime.UTC` are 3.11+, and on 3.10 the failure would
# otherwise be a ModuleNotFoundError naming a stdlib module, with nothing pointing at the interpreter.
if sys.version_info[:2] < (3, 11):  # noqa: UP036 — runs exactly where requires-python is not enforced
    sys.exit(f"harvest.py needs Python 3.11 or newer; this is {sys.version.split()[0]} ({sys.executable})")

import argparse
import ipaddress
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import tomllib
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath
from typing import Any, Protocol

PROJECTS_DIR = Path.home() / ".claude" / "projects"
JOBS_DIR = Path.home() / ".claude" / "jobs"
INSTALLED_SKILLS = Path.home() / ".agents" / "skills"

# A module constant rather than an `os.name` test at the call site, so a test can pin the platform
# without patching `os` itself: `os.name` is what `pathlib` reads to decide whether `Path()` is a
# PosixPath or a WindowsPath, and patching it globally makes every path in the process unusable.
WINDOWS = os.name == "nt"

# The two commands the sweep's process and socket steps run, per platform. The POSIX pair is what
# every measurement in this skill was made with; the Windows pair is reasoned from documented output
# and exercised only against fixture text in the tests, since nothing here has run on Windows.
PS_ARGV = ("ps", "-eo", "pid=,ppid=,pgid=,stat=,etimes=,args=")
PS_WINDOWS_ARGV = (
    "powershell",
    "-NoProfile",
    "-NonInteractive",
    "-Command",
    # One tab-separated line per process: pid, parent pid, age in seconds, command line.
    "$now = Get-Date; Get-CimInstance Win32_Process | ForEach-Object { "
    "$age = if ($_.CreationDate) { [int]($now - $_.CreationDate).TotalSeconds } else { 0 }; "
    '"$($_.ProcessId)`t$($_.ParentProcessId)`t$age`t$($_.CommandLine)" }',
)
SS_ARGV = ("ss", "-ltnp")
NETSTAT_WINDOWS_ARGV = ("netstat", "-ano")


SERVER_RE = re.compile(
    r"http\.server|uvicorn|gunicorn|flask run|vite|webpack|next dev|npm run dev|yarn dev|"
    r"rails s|php -S|python -m http|serve -|ngrok|caddy|nginx"
)


def is_loopback(host: str) -> bool:
    """Whether a listener's bind address is reachable only from this machine.

    A range, not a list. Loopback is all of `127.0.0.0/8` plus `::1`, and the literal tuple this
    replaced knew four spellings, so every other address in the range read as reachable from the
    network. Confirmed 2026-09-12 on this skill's own sweep: systemd-resolved's `127.0.0.53%lo:53` and
    `127.0.0.54:53` were both reported `EXPOSED beyond loopback` — the first naming the `lo`
    interface in its own zone suffix. A false exposure in this row is not cosmetic: it is the row a
    reader acts on, and one that cries wolf on DNS every run teaches them to skim the real finding.

    A wildcard bind (`0.0.0.0`, `::`, `*`) and anything that does not parse stay exposed, because
    the failure this check exists to prevent is calling a reachable server safe.
    """
    bare = host.strip("[]").split("%", 1)[0]
    if bare == "localhost":
        return True
    try:
        address = ipaddress.ip_address(bare)
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    return address.is_loopback or bool(mapped and mapped.is_loopback)


# The two preambles an AskUserQuestion result can open with. Used only as a cross-check against the
# exact extraction below — see `answers()` for why matching these is not the extraction itself.
ANSWER_PREAMBLES = ("Your questions have been answered:", "The user answered:")


class HarvestError(Exception):
    """Anything the caller can fix by passing a different argument."""


# --------------------------------------------------------------------------------------------
# the one seam: every external command
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Ran:
    argv: tuple[str, ...]
    code: int
    out: str
    err: str

    @property
    def ok(self) -> bool:
        return self.code == 0

    @property
    def lines(self) -> list[str]:
        return [line for line in self.out.splitlines() if line.strip()]


class Runner(Protocol):
    """Every subprocess this script makes, behind one seam so the parsers can be tested with none."""

    def __call__(self, argv: Sequence[str], cwd: Path | None = None) -> Ran: ...


class LiveRunner:
    """Real commands, **never through a shell** — which is the structural version of a rule the
    skill had to keep restating in prose.

    No shell means no pipe, and no pipe means `Ran.code` is always the command's own exit status.
    Every documented failure in this area came from a filter reporting its own success: a `git log`
    against the wrong branch exits 128 and `| wc -l` turned that into a calm `0` for a store 32
    commits ahead; `gh run watch --exit-status` had its whole purpose discarded by a `| tail` three
    separate times, each on a run following the checklist that warns against it.
    """

    def __init__(self, timeout: float = 90.0) -> None:
        self.timeout: float = timeout

    def __call__(self, argv: Sequence[str], cwd: Path | None = None) -> Ran:
        args = [str(a) for a in argv]
        try:
            proc = subprocess.run(
                args,
                cwd=str(cwd) if cwd else None,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=self.timeout,
            )
        except FileNotFoundError:
            return Ran(tuple(args), 127, "", f"{args[0]}: not found")
        except subprocess.TimeoutExpired:
            return Ran(tuple(args), 124, "", f"timed out after {self.timeout:.0f}s")
        return Ran(tuple(args), proc.returncode, proc.stdout, proc.stderr)


# --------------------------------------------------------------------------------------------
# instants
# --------------------------------------------------------------------------------------------


def as_instant(stamp: str) -> datetime | None:
    """Parse an ISO timestamp from either side of the comparison the skill keeps getting wrong.

    A transcript stamps UTC with a trailing `Z`; git prints local time with an offset. Compared as
    strings they sort by the offset rather than by the moment, so both sides are parsed and made
    aware here, and every comparison in this file is between two `datetime`s.
    """
    text = stamp.strip()
    if not text:
        return None
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.astimezone()


def before(stamp: str, cutoff: str | None) -> bool:
    """True when `stamp` is strictly before `cutoff` — and when either is unreadable.

    Unplaceable entries are kept rather than dropped, the same choice `audit.py` makes: silently
    discarding what cannot be placed biases the very count it is being used to judge.
    """
    if not cutoff:
        return True
    left, right = as_instant(stamp), as_instant(cutoff)
    if left is None or right is None:
        return True
    return left < right


# --------------------------------------------------------------------------------------------
# the transcript
# --------------------------------------------------------------------------------------------


@dataclass
class Transcript:
    path: Path
    how: str
    session_id: str
    started: str | None
    cwd: str | None
    entries: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "resolved_by": self.how,
            "session_id": self.session_id,
            "session_started": self.started,
            "cwd": self.cwd,
            "entries": len(self.entries),
            "notes": self.notes,
        }


def read_entries(path: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                entries.append(obj)
    return entries


def job_state(job_id: str | None = None) -> tuple[Path, dict[str, Any]] | None:
    """A background job's `state.json`, found rather than assumed.

    The skill named `$CLAUDE_JOB_DIR/../state.json`, which resolves to the jobs *root* on a build
    that points the variable at the job directory itself — `FileNotFoundError`, confirmed 2026-09-02
    on CLI 2.1.252. Both spellings are real on some build, so all of them are tried and the one that
    answered is reported. A miss returns None; it never falls back to an inferred id, which is the
    failure this exists to prevent.
    """
    candidates: list[Path] = []
    env_dir = os.environ.get("CLAUDE_JOB_DIR")
    if env_dir:
        base = Path(env_dir)
        candidates += [base / "state.json", base.parent / "state.json"]
    if job_id:
        candidates += [JOBS_DIR / job_id / "state.json", JOBS_DIR / job_id[:8] / "state.json"]
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            record = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(record, dict):
            return candidate, record
    return None


def _from_job(job_id: str | None, must_match: str | None = None) -> tuple[Path, str] | None:
    """The transcript a job's `state.json` names, or None.

    `must_match` guards the id case: an id is only treated as a job's when that job's own
    `state.json` claims it as its `sessionId`. Without the guard a session id that happens to name
    no job would silently pick up whichever job directory shares its first eight characters.
    """
    found = job_state(job_id)
    if found is None:
        return None
    state_path, record = found
    if must_match is not None and record.get("sessionId") != must_match:
        return None
    scan = record.get("linkScanPath")
    if not isinstance(scan, str):
        return None
    path = Path(scan).expanduser()
    if not path.is_file():
        return None
    session = str(record.get("sessionId", ""))[:8]
    return path, f"{state_path} (job {session}, linkScanPath)"


def project_slug(cwd: Path) -> str:
    """The transcript directory Claude Code writes for a project: every character that is not an
    ASCII letter or digit becomes `-`, read from the CLI binary 2026-09-05. Past 200 characters the
    harness cuts the slug and appends a hash this script cannot recompute, so a directory lookup for
    such a path falls back to the machine-wide search. Same three lines as `audit.py`, duplicated
    rather than imported, because skills install individually."""
    slug = re.sub(r"[^a-zA-Z0-9]", "-", str(cwd))
    return slug if len(slug) <= 200 else ""


def _search_projects(needle: str) -> list[Path]:
    return sorted(
        (p for p in PROJECTS_DIR.rglob("*.jsonl") if p.stem == needle or p.stem.startswith(needle)),
        key=lambda p: -p.stat().st_mtime,
    )


def _contains(expect: str, text: str) -> bool:
    """`expect` as the caller typed it, searched for in raw JSONL.

    A transcript stores a Bash command as a JSON *string*, so its double quotes and backslashes are
    escaped on disk: the file holds `git tag -l \\"X\\"` where the caller typed `git tag -l "X"`. A
    raw substring search therefore misses exactly the specific quoted command a caller is most
    likely to paste, while the vaguer unquoted prefix matches — and the failure surfaces as
    `no transcript resolved`, which reads as "wrong command" rather than "the matcher cannot see
    this shape". Confirmed 2026-09-05: `--expect 'git tag -l "SINGLE-LINE-TEST"'` resolved nothing
    in a session whose transcript held that command three times, while `--expect 'git tag -l'`
    resolved it. Single quotes are not escaped inside a JSON string, so some quoted commands
    matched and some did not, with nothing saying which.

    Comparing escaped forms rather than decoding every line keeps this a substring scan over files
    that run to megabytes each. Both encoders are tried because this script does not write the file:
    `JSON.stringify` leaves non-ASCII alone, `json.dumps` escapes it to `\\uXXXX`, and they agree on
    everything else.
    """
    forms = (expect, json.dumps(expect, ensure_ascii=False)[1:-1], json.dumps(expect)[1:-1])
    return any(form in text for form in dict.fromkeys(forms))


def _by_content(expect: str, cwd: Path) -> list[Path]:
    """Transcripts containing `expect`, newest first — the "grep it for something you know you ran"
    check, used here to *select* rather than only to confirm.

    Scoped to the project directory for `cwd` when one exists, because a marker distinctive enough
    to identify a session is rarely distinctive across every project on the machine.
    """
    slug = project_slug(cwd)
    scoped = PROJECTS_DIR / slug if slug else None
    pool = sorted(scoped.glob("*.jsonl")) if scoped and scoped.is_dir() else list(PROJECTS_DIR.rglob("*.jsonl"))
    hits = [p for p in pool if _contains(expect, p.read_text(encoding="utf-8", errors="replace"))]
    return sorted(hits, key=lambda p: -p.stat().st_mtime)


def _both(session: str, redirected: Path) -> str:
    """The question when a job's id also names a transcript of its own. Either can be the right one: on
    2026-09-01 the file of that name was a stranger's session, on 2026-09-26 it was the job's own run and
    the redirect led to a later resumption. Nothing in either file tells which, so nobody guesses."""
    own = [p for p in PROJECTS_DIR.rglob(f"{session}.jsonl") if not p.samefile(redirected)]
    if not own:
        return ""
    lines = []
    for path in (*own, redirected):
        info = path.stat()
        written = datetime.fromtimestamp(info.st_mtime, UTC).isoformat(timespec="seconds")
        lines.append(f"\n  {path}  ({info.st_size:,} bytes, last written {written})")
    return f"{session[:8]} is a job's id and names a transcript too. Say which, with --session <path>:{''.join(lines)}"


def _from_session_argument(session: str) -> tuple[Path, str] | None:
    if Path(session).expanduser().is_file():
        return Path(session).expanduser(), "path given"
    redirected = _from_job(session, must_match=session)
    if redirected:
        if which := _both(session, redirected[0]):
            raise HarvestError(which)
        return redirected[0], f"{session[:8]} is a job id, not a transcript id — {redirected[1]}"
    matches = _search_projects(session)
    return (matches[0], "session id, matched under ~/.claude/projects") if matches else None


def _explicit_session(session: str) -> tuple[Path, str]:
    """An explicit id that names nothing is an error, never a fall-through: the caller pinned a
    session, and quietly resolving the harness's own instead reports a well-formed answer about a
    different transcript. Found 2026-09-05 by passing a nonsense id inside a live session and
    getting that session's transcript back, labelled as resolved by the environment."""
    found = _from_session_argument(session)
    if found is None:
        raise HarvestError(
            f"--session {session!r} names no transcript, job or file under {PROJECTS_DIR}. Check the id "
            "rather than dropping the flag: a bare call resolves the harness's own session, which may "
            "not be the one you meant."
        )
    return found


def resolve_transcript(session: str | None, job: str | None, expect: str | None, cwd: Path) -> Transcript:
    """THIS session's transcript, with the route it was found by printed rather than assumed.

    In a background job the session id is not the transcript id: `sessionId` names the job *and*
    names a real transcript file in the same directory, so a guess resolves successfully to a
    stranger's session and reports a well-formed, entirely wrong answer. Confirmed 2026-09-01 — a
    harvest audited 386 calls, not one of them its own, with nothing in the output reading as wrong.
    """
    notes: list[str] = []
    found = _explicit_session(session) if session else None
    if found is None and (job or os.environ.get("CLAUDE_JOB_DIR")):
        found = _from_job(job)
    if found is None and os.environ.get("CLAUDE_CODE_SESSION_ID"):
        # Claude Code exports its own session id into every Bash call, so a bare `turns`/`sweep`/
        # `claims` resolves with no state carried between invocations and nothing typed. After the
        # job check on purpose: a background job's environment names the parent session, and its
        # `state.json` is the only thing that knows the job's own transcript.
        env_id = os.environ["CLAUDE_CODE_SESSION_ID"]
        matches = _search_projects(env_id)
        if matches:
            found = matches[0], f"$CLAUDE_CODE_SESSION_ID ({env_id[:8]}), matched under ~/.claude/projects"
    if found is None and expect:
        hits = _by_content(expect, cwd)
        if len(hits) > 1:
            notes.append(f"{len(hits)} transcripts contain {expect!r}; took the most recent — pass --session to pin it")
        if hits:
            found = hits[0], f"newest transcript containing {expect!r}"
    if found is None:
        raise HarvestError(
            "no transcript resolved. Pass --session <id|path>, or --expect '<a command this session "
            "definitely ran>' to select by content. Never guess an id: a wrong one names a real file."
        )

    path, how = found
    entries = read_entries(path)
    if expect and not how.startswith("newest transcript"):
        found = _contains(expect, path.read_text(encoding="utf-8", errors="replace"))
        notes.append(f"self-check: {expect!r} {'found' if found else 'NOT FOUND'} in this transcript")
        if not found:
            notes.append("a transcript missing a command you know you ran is somebody else's session")
    started = next((str(e.get("timestamp")) for e in entries if e.get("timestamp")), None)
    cwd_field = next((str(e.get("cwd")) for e in entries if e.get("cwd")), None)
    session_id = next((str(e.get("sessionId")) for e in entries if e.get("sessionId")), path.stem)
    return Transcript(path, how, session_id, started, cwd_field, entries, notes)


# --------------------------------------------------------------------------------------------
# what the transcript says
# --------------------------------------------------------------------------------------------


def block_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return ""


def iter_blocks(entries: Iterable[dict[str, Any]]) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    for entry in entries:
        message = entry.get("message")
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if isinstance(block, dict):
                yield entry, block


SYSTEM_REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)
COMMAND_WRAPPER_RE = re.compile(r"<command-(name|message|args)>|<local-command-(caveat|stdout)>")
# Not the user speaking, whichever population it arrives in: the harness reporting a background
# task, and the marker left when a tool call is rejected. Both are real signal and neither is an
# instruction, so they are labelled rather than dropped — a run that says "six user turns" when
# three of them are these has miscounted the brief in the direction that matters.
TASK_NOTIFICATION_RE = re.compile(r"<task-notification>|<local-command-stdout>")
INTERRUPT_RE = re.compile(r"^\[Request interrupted by user")
# A background subagent's final report, delivered as a queued message — the population a user's
# mid-turn message arrives in. The harness frames it as "model output, NOT a message from the user",
# and counting it as one both inflated the brief and put an agent's recommendation where step 4
# reads instructions. Filed twice 2026-09-29, 6 of 6 "mid-turn" entries in two sessions. Anchored
# to the start, where the harness puts it, so a user quoting a report mid-sentence stays the user.
HANDBACK_RE = re.compile(r"^<agent-message from=|^\[Subagent hand-back\]")
# Claude Code writes who sent a message as `origin.kind`: `human`, `peer` for another session, or the machine.
# These go by the text where no origin is written, as in a `queue-operation`.
PEER_RE = re.compile(r"^<cross-session-message")
MACHINE_RE = re.compile(r"^\[Cross-session idle notice|^<hc>")
# The first message of a session that another one started is marked `human`, though its words are the starter's.
# These are the two openings `parallel-agents-taudelta` gives it.
TASK_RE = re.compile(r"^Take over this job\. It is yours from here|\n---\nYou are at the root of your repo\. Work here")


@dataclass
class Turn:
    kind: str  # user | mid-turn | answer | task | peer | summary | command | notification | handback | interrupt
    timestamp: str
    text: str


def user_turns(entries: Iterable[dict[str, Any]]) -> list[Turn]:
    """Real user text, with the harness's own wrappers labelled rather than dropped.

    A compacted session hands you someone else's précis, and the loose ends this recovers are
    exactly what a summary drops. Slash-command wrappers and local-command output are kept as
    `command` turns: they are not instructions, but a run that reports "ten user turns" without
    saying eight were wrappers has miscounted the brief.
    """
    turns: list[Turn] = []
    for entry in entries:
        if entry.get("type") != "user":
            continue
        message = entry.get("message")
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        text = content if isinstance(content, str) else ""
        if isinstance(content, list):
            text = "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict) and b.get("type") == "text")
        text = SYSTEM_REMINDER_RE.sub("", text).strip()
        if not text:
            continue
        kind = classify_turn(text, bool(entry.get("isMeta")), origin_of(entry), bool(entry.get("isCompactSummary")))
        turns.append(Turn(kind, str(entry.get("timestamp", "")), text))
    return turns


def origin_of(said: dict[str, Any]) -> str | None:
    origin = said.get("origin")
    return str(origin.get("kind")) if isinstance(origin, dict) and origin.get("kind") else None


def classify_turn(text: str, meta: bool = False, origin: str | None = None, summary: bool = False) -> str:
    if INTERRUPT_RE.match(text):
        return "interrupt"
    if HANDBACK_RE.match(text):
        return "handback"
    if summary:
        return "summary"
    if origin == "peer" or PEER_RE.match(text):
        return "peer"
    if origin not in (None, "human") or MACHINE_RE.match(text) or TASK_NOTIFICATION_RE.search(text):
        return "notification"
    if COMMAND_WRAPPER_RE.search(text) or meta:
        return "command"
    return "task" if TASK_RE.search(text) else "user"


def queued_messages(entries: Iterable[dict[str, Any]]) -> tuple[list[Turn], int]:
    """A message the user sends **while a turn is still running** — the third population.

    Claude Code surfaces those inside the running turn and records them as `queue-operation`
    entries, not as `type: "user"`, so a scan built on user turns plus answers finds neither.
    Filed 2026-09-02 by a session that measured it: `turns` reported six user turns and five
    answers, and the single richest instruction of the session — new scope, roughly its last
    third, two plan files and six commits — appeared in none of them.

    **The miss is invisible exactly where it costs most.** A mid-turn message is what a user sends
    when they think of something while the agent is working, so it is disproportionately new scope
    rather than a correction to what is already running — an instruction with no earlier trace in
    the transcript to recover it from. A session where the user waited their turn loses nothing.

    Each queued message is recorded as a `queue-operation`, which holds no sender, and, once it is delivered,
    as an `attachment` of type `queued_command` or as a turn of its own, which do. The attachment is read for
    who sent it, and a `queue-operation` counts only where neither of the two holds its words: it was never
    delivered. The number of such attachments is returned too, so that a change of shape is seen.
    """
    entries = list(entries)
    elsewhere = Counter(turn.text for turn in user_turns(entries))
    found: list[Turn] = []
    attachments = 0

    def add(text: str, stamp: str, origin: str | None) -> None:
        kind = classify_turn(text, origin=origin)
        found.append(Turn("mid-turn" if kind == "user" else kind, stamp, text))

    for entry in entries:
        payload = entry.get("attachment") if entry.get("type") == "attachment" else None
        if not isinstance(payload, dict) or payload.get("type") != "queued_command":
            continue
        attachments += 1
        if text := SYSTEM_REMINDER_RE.sub("", block_text(payload.get("prompt"))).strip():
            add(text, str(entry.get("timestamp", "")), origin_of(payload))
            elsewhere[text] += 1
    for entry in entries:
        if entry.get("type") != "queue-operation" or entry.get("operation") != "enqueue":
            continue
        text = SYSTEM_REMINDER_RE.sub("", str(entry.get("content", ""))).strip()
        if elsewhere[text]:
            elsewhere[text] -= 1
        elif text:
            add(text, str(entry.get("timestamp", "")), None)
    return sorted(found, key=lambda turn: turn.timestamp), attachments


def answers(entries: Sequence[dict[str, Any]]) -> tuple[list[Turn], int]:
    """`AskUserQuestion` answers, found by tool-use id — and a preamble count as the cross-check.

    On a tool-driven session the answers carry the entire brief, and every string-matching version
    of this filter has been wrong. First a heuristic looking for "question" and "answers" anywhere in
    a tool result, which returned `Read` outputs alongside real answers. Then a narrowing to
    `Your questions have been answered:`, which missed every typed answer — those open
    `The user answered:` — on a session where three typed answers carried the whole second half of
    the brief. Then anchoring both preambles to the start of a block, which still counts the skill's
    own text, a harvest's extraction script, and that script's output.

    Linking `tool_result.tool_use_id` back to a `tool_use` block named `AskUserQuestion` has none of
    those failure modes: it asks the transcript what the tool *was* rather than what its output looks
    like. Measured 2026-09-02 on a `power-user-linux-setup` session: 7 by id, 8 by anchored preamble,
    the extra being a grep's output that began with the marker. The preamble count is returned
    alongside so a disagreement is reported rather than silently resolved in either direction.
    """
    ask_ids = {
        str(block.get("id"))
        for _, block in iter_blocks(entries)
        if block.get("type") == "tool_use" and block.get("name") == "AskUserQuestion"
    }
    found: list[Turn] = []
    preamble_hits = 0
    for entry, block in iter_blocks(entries):
        if block.get("type") != "tool_result":
            continue
        text = block_text(block.get("content")).strip()
        if text.startswith(ANSWER_PREAMBLES):
            preamble_hits += 1
        if str(block.get("tool_use_id")) in ask_ids:
            found.append(Turn("answer", str(entry.get("timestamp", "")), text))
    return found, preamble_hits


TOOL_WRITE_INPUTS = ("file_path", "notebook_path")
FOLDER = r"""("[^"\n]+"|'[^'\n]+'|[^\s;&|]+)"""  # quoted, since a Windows path often holds a space
CD_RE = re.compile(rf"(?:^|&&|;|\n)\s*(?:cd|(?i:Set-Location|Push-Location)(?:\s+-(?:Literal)?Path)?)\s+{FOLDER}")
GIT_C_RE = re.compile(rf"\bgit\s+-C\s+{FOLDER}")
HOME_RE = re.compile(r"^(?:\$HOME|\$\{HOME\}|\$env:USERPROFILE)(?=[/\\]|$)", re.IGNORECASE)


def written_paths(entries: Iterable[dict[str, Any]]) -> list[Path]:
    """Files this session *wrote*, from the transcript's own tool inputs.

    Reads are deliberately excluded. A session that only read another repo has not touched it for
    the sweep's purposes, and counting reads is the difference between a sweep reporting six repos
    and reporting the two that matter.
    """
    seen: dict[str, None] = {}
    for _, block in iter_blocks(entries):
        if block.get("type") != "tool_use" or block.get("name") not in ("Edit", "Write", "NotebookEdit"):
            continue
        payload = block.get("input")
        if not isinstance(payload, dict):
            continue
        for key in TOOL_WRITE_INPUTS:
            value = payload.get(key)
            if isinstance(value, str) and value:
                seen[value] = None
    return [Path(p) for p in seen]


def shell_targets(entries: Iterable[dict[str, Any]]) -> list[Path]:
    """Directories the session pointed a command at — `cd <path>`, `git -C <path>` — that could have
    changed something there.

    **A read enrols nothing, for the same reason `written_paths` excludes the Read tool.** Confirmed
    2026-09-12: a session read `repo-tasks` three times (`git -C … status`, `git -C … log`) to write a
    filed plan accurately — which the cross-repo rules prescribe — and changed nothing there. The
    sweep enrolled it anyway, listed another session's live commits as this session's unpushed work,
    and printed the consumer warning, "a push here is a deploy there", for a repo with nothing to
    push. That warning is the section's loudest line, and a false one teaches the next reader to skim
    it. See `read_only_call` for what counts as a read.

    **A `cd` is exempted only when the harness says it did not stick.** `git -C` scopes one command
    and leaves nothing behind, but a `cd` can outlive its call, so a `cd <repo> && git log` followed by
    an unscoped `git commit` changes the repo the read named — and that miss runs toward a repo the
    session changed going unswept, which is worse than the noise the exemption removes. Claude Code
    resets a `cd` out of the project and says so in that call's own result (`CWD_RESET_MARKER`);
    the 2026-09-12 session's one `cd` into `repo-tasks` carries it. No marker, and the target enrols.
    """
    reset = cwd_reset_calls(entries)
    seen: dict[str, None] = {}
    for _, block in iter_blocks(entries):
        if block.get("type") != "tool_use" or block.get("name") not in SHELL_TOOLS:
            continue
        payload = block.get("input")
        if not isinstance(payload, dict):
            continue
        command = str(payload.get("command", ""))
        if not read_only_call(command):
            patterns: tuple[re.Pattern[str], ...] = (CD_RE, GIT_C_RE)
        elif str(block.get("id")) in reset:
            patterns = ()
        else:
            patterns = (CD_RE,)
        for pattern in patterns:
            for match in pattern.finditer(command):
                target = HOME_RE.sub("~", match.group(1).strip("'\""))
                if target.startswith("-") or "$" in target:
                    continue
                seen[str(Path(target).expanduser())] = None
    return [Path(p) for p in seen]


# Closed lists on purpose: a command missing from them enrols its repo, so an omission costs one
# row of noise in the sweep and never a repo the session changed. `sort` and `tree` are left out for
# their `-o`, and `find` is admitted only without an action that writes or runs something.
READ_ONLY_COMMANDS = frozenset(
    {"cat", "cd", "cmp", "cut", "diff", "du", "echo", "fd", "file", "find", "grep", "head", "jq", "ls", "pwd"}
    | {"readlink", "realpath", "rg", "stat", "tail", "test", "true", "uniq", "wc", "which"}
)
READ_ONLY_GIT = frozenset(
    {"blame", "cat-file", "check-ignore", "describe", "diff", "for-each-ref", "grep", "log", "ls-files"}
    | {"ls-remote", "merge-base", "rev-list", "rev-parse", "shortlog", "show", "status"}
)
# Subcommands that only read with one particular verb after them. The `remote` and `config` reads
# joined 2026-09-28: a session that asked four clones under work roots for their `origin` — to
# confirm two were the same repository — had all four enrolled, fetched and reported with their
# owners' uncommitted work, as though it had touched them.
READ_ONLY_GIT_VERBS = frozenset(
    {("stash", "list"), ("worktree", "list"), ("remote",), ("remote", "-v"), ("remote", "get-url")}
    | {("remote", "show"), ("config", "--get"), ("config", "--get-regexp"), ("config", "--list")}
    # `git branch` lists only with a listing flag or nothing after it; `git branch <name>` creates
    # one. Joined 2026-11-27: a session that ran `branch -vv` against three repos to look for
    # unpushed commits had all three swept, a 2020 toy repo's dirty paths printed as its own.
    | {("branch",), ("branch", "-v"), ("branch", "-vv"), ("branch", "-a"), ("branch", "-r")}
    | {("branch", "--list"), ("branch", "--show-current"), ("branch", "--contains")}
)
CWD_RESET_MARKER = "Shell cwd was reset to "
GIT_VALUED_OPTIONS = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace"})
FIND_ACTION_RE = re.compile(r"(?:^|\s)-(?:delete|exec|execdir|ok|okdir|fprint\w*|fls)\b")
HARMLESS_REDIRECT_RE = re.compile(r"\d*>&\d|&?\d*>\s*/dev/null")
SEGMENT_RE = re.compile(r"&&|\|\||[;|\n]")
ENV_ASSIGNMENT_RE = re.compile(r"^[A-Za-z_]\w*=")


def read_only_call(command: str) -> bool:
    """Whether every part of one Bash call only reads files — so a `git -C` it names was looked at,
    not changed. A `cd` counts as a read here; `shell_targets` enrols its target regardless.

    Quoted spans are blanked to a placeholder word first, so a `|` inside a pattern does not split a
    segment and a quoted `-C` path is still one argument. A command substitution or a redirect into
    a file is never a read, since what it runs or writes is not visible from the words around it.
    """
    if "$(" in command or "`" in command:
        return False
    text = QUOTED_SPAN_RE.sub(" _ ", command)
    for segment in SEGMENT_RE.split(text):
        if ">" in HARMLESS_REDIRECT_RE.sub("", segment):
            return False
        words = segment.split()
        while words and ENV_ASSIGNMENT_RE.match(words[0]):
            words.pop(0)
        if not words:
            continue
        if words[0] == "git":
            index = 1
            while index < len(words) and words[index].startswith("-"):
                index += 2 if words[index] in GIT_VALUED_OPTIONS else 1
            verb = tuple(words[index : index + 2])
            if not verb or (verb[0] not in READ_ONLY_GIT and verb not in READ_ONLY_GIT_VERBS):
                return False
        elif words[0] not in READ_ONLY_COMMANDS or (words[0] == "find" and FIND_ACTION_RE.search(segment)):
            return False
    return True


def cwd_reset_calls(entries: Iterable[dict[str, Any]]) -> set[str]:
    """Tool-use ids whose own result says the harness put the shell's cwd back after the call."""
    return {
        str(block.get("tool_use_id"))
        for _, block in iter_blocks(entries)
        if block.get("type") == "tool_result" and CWD_RESET_MARKER in block_text(block.get("content"))
    }


# Claude Code's shell tools. Both take their command line in `input.command`. A Windows setup that
# denies Bash runs every command through PowerShell, so reading Bash alone left a harvest there blind
# to its own session: no `boundary` call found, no store commit attributed, no inline script counted
# (measured 2026-11-30 on a Windows session that ran hundreds of PowerShell calls and no Bash).
PLANS_SHOWN = 8  # a session of weeks touched 66, printed for every checkout
SHELL_TOOLS = ("Bash", "PowerShell")


def bash_calls(entries: Iterable[dict[str, Any]]) -> list[tuple[str, str]]:
    """Every shell command this session ran, through either shell tool, with its timestamp."""
    out: list[tuple[str, str]] = []
    for entry, block in iter_blocks(entries):
        if block.get("type") == "tool_use" and block.get("name") in SHELL_TOOLS:
            payload = block.get("input")
            if isinstance(payload, dict):
                out.append((str(entry.get("timestamp", "")), str(payload.get("command", ""))))
    return out


# --------------------------------------------------------------------------------------------
# git, always through the runner
# --------------------------------------------------------------------------------------------


def git_root(runner: Runner, path: Path) -> Path | None:
    start = path if path.is_dir() else path.parent
    if not start.exists():
        return None
    ran = runner(["git", "-C", str(start), "rev-parse", "--show-toplevel"])
    return Path(ran.out.strip()) if ran.ok and ran.out.strip() else None


def upstream_of(runner: Runner, repo: Path) -> tuple[str | None, str]:
    """The ref that belongs on the left of `..`, read rather than typed.

    Measured 2026-08-30 across this machine's clones: 22 of 71 were on `main`, fewer than were on
    `master`, the rest on a feature branch — so the substitution a session reaches for is wrong more
    often than it is right, and wrong quietly, because `git log origin/main..HEAD` against a
    `master` repo exits 128 into whatever filter swallowed it.
    """
    ran = runner(["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "@{u}"])
    if ran.ok and ran.out.strip():
        return ran.out.strip(), ""
    branch = runner(["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"])
    return None, f"no upstream for {branch.out.strip() or 'HEAD'} — nothing to count against"


@dataclass
class RepoState:
    path: str
    branch: str
    upstream: str | None
    dirty: list[str]
    ahead: list[dict[str, Any]]  # each with `mine`
    fetch: str
    notes: list[str]


def repo_state(runner: Runner, repo: Path, do_fetch: bool, made: Made) -> RepoState:
    """Uncommitted paths and unpushed commits, each commit marked as this session's or not."""
    notes: list[str] = []
    branch = runner(["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"]).out.strip()
    dirty = runner(["git", "-C", str(repo), "status", "--porcelain"]).lines
    upstream, _ = upstream_of(runner, repo)

    fetch_state = "not attempted"
    if do_fetch and upstream:
        # Its exit code is read before anything downstream is believed. A fetch that fails for want of
        # an ssh agent leaves `origin/<branch>` where it was, so the count below still looks right.
        ran = runner(["git", "-C", str(repo), "fetch", upstream.split("/", 1)[0]])
        # The whole message: git names the cause on its first line and advice on its last.
        fetch_state = "ok" if ran.ok else f"FAILED ({' '.join(ran.err.split()) or ran.code})"
        if not ran.ok:
            aged = runner(["git", "-C", str(repo), "log", "-1", "--format=%cr", upstream]).out.strip()
            notes.append(f"unpushed is counted against a ref last updated {aged or 'an unknown time ago'}")
            if "publickey" in ran.err:
                notes.append(
                    "the ssh agent holds no key this host takes; a resumed session may still name an old agent"
                )

    ahead: list[dict[str, Any]] = []
    # A branch without an upstream, as in an agent's worktree: what no remote branch has.
    span = [f"{upstream}..HEAD"] if upstream else ["HEAD", "--not", "--remotes"]
    log = runner(["git", "-C", str(repo), "log", *span, "--format=%H%x1f%ct%x1f%an%x1f%s"])
    if not log.ok:
        notes.append(f"git log {' '.join(span)} exited {log.code}: {log.err.strip()}")
    for line in log.lines:
        parts = line.split("\x1f")
        if len(parts) == 4:
            mine = made.mine(parts[0], float(parts[1]))
            ahead.append({"sha": parts[0][:9], "author": parts[2], "subject": parts[3], "mine": mine})
    return RepoState(str(repo), branch, upstream, dirty, ahead, fetch_state, notes)


def session_commits(runner: Runner, repo: Path, shas: Sequence[str]) -> dict[str, Any]:
    """What this session's commits in one repo changed: how many, which plans, which skills whose
    installed copy is now another version. From the commits, since most files of a session are written
    by its scripts and its agents and not by its own edit tool (1 plan of 153 seen, 2026-12-23)."""
    if not shas:
        return {"commits": 0, "plans": [], "skills_not_installed": []}
    ran = runner(["git", "-C", str(repo), "show", "--name-only", "--format=", *shas])
    files = sorted(set(ran.lines))
    skills = sorted({parts[1] for f in files if len(parts := f.split("/")) > 2 and parts[0] == "skills"})
    return {
        "commits": len(shas),
        "plans": [f for f in files if PLAN_FILE_RE.search(f)],
        "skills_not_installed": [s for s in skills if _installed_differs(repo / "skills" / s, INSTALLED_SKILLS / s)],
    }


PLAN_FILE_RE = re.compile(r"(?:^|/)\d{4}-\d{2}-\d{2}-[\w.-]+\.md$")


def _installed_differs(source: Path, installed: Path) -> bool:
    """Whether a skill's installed copy is another version than this checkout's. False when the skill is
    gone from the checkout or was never installed: neither is something a session left undone."""
    if not (source / "SKILL.md").is_file() or not installed.is_dir():
        return False

    def contents(root: Path) -> dict[str, bytes]:
        return {
            path.relative_to(root).as_posix(): path.read_bytes().replace(b"\r\n", b"\n")
            for path in root.rglob("*")
            if path.is_file() and "__pycache__" not in path.parts
        }

    ours, theirs = contents(source), contents(installed)
    if "LICENSE" not in ours:
        theirs.pop("LICENSE", None)  # the installer adds the repo's
    return ours != theirs


# --------------------------------------------------------------------------------------------
# subcommand: turns
# --------------------------------------------------------------------------------------------


def transcript_project(path: Path) -> str | None:
    """The project directory a transcript belongs to, or None for a file outside the projects dir —
    an exported transcript the caller named by path, which no project owns."""
    try:
        return path.resolve().relative_to(PROJECTS_DIR.resolve()).parts[0]
    except (ValueError, IndexError, OSError):
        return None


def cmd_turns(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    transcript = resolve_transcript(args.session, args.job, args.expect, Path.cwd())
    project = transcript_project(transcript.path)
    if project is not None and not Compartments(Path.cwd()).may_quote(project):
        # Refused, never filtered quietly: a harvest that returned nothing would read as a session
        # with nothing in it. The agent reports this and harvests from the session's own repo.
        raise HarvestError(
            f"turns: refused — {transcript.path} belongs to {project}, whose words may not be quoted into "
            "the repo this harvest writes to (another client's compartment, a private repo, or a project "
            "no classified root explains). Run the harvest from that project's own repo instead."
        )
    turns = user_turns(transcript.entries)
    found, preamble_hits = answers(transcript.entries)
    queued, queued_attachments = queued_messages(transcript.entries)
    everything = sorted([*turns, *found, *queued], key=lambda t: t.timestamp)
    quiet = {"command", "notification", "handback", "peer", "summary"}
    real = [t for t in everything if t.kind not in quiet]

    counts = {
        "user": sum(1 for t in turns if t.kind == "user"),
        "mid_turn": sum(1 for t in queued if t.kind == "mid-turn"),
        "command_wrappers": sum(1 for t in turns if t.kind == "command"),
        "notifications": sum(1 for t in everything if t.kind == "notification"),
        "interrupts": sum(1 for t in everything if t.kind == "interrupt"),
        "handbacks": sum(1 for t in everything if t.kind == "handback"),
        "peer": sum(1 for t in everything if t.kind == "peer"),
        "summaries": sum(1 for t in everything if t.kind == "summary"),
        "tasks": sum(1 for t in everything if t.kind == "task"),
        "answers": len(found),
        "answers_by_preamble": preamble_hits,
        "queued_attachments": queued_attachments,
    }
    payload = {
        "transcript": transcript.as_dict(),
        "turns": [{"kind": t.kind, "timestamp": t.timestamp, "text": t.text} for t in everything],
        "counts": counts,
    }
    if args.json:
        return payload

    print(f"# transcript: {transcript.path}  ({transcript.how})")
    print(
        f"# {counts['user']} user turns, {counts['mid_turn']} sent mid-turn, "
        f"{counts['answers']} AskUserQuestion answers"
    )
    print(
        f"# also {counts['command_wrappers']} slash-command wrappers, {counts['notifications']} task "
        f"notifications, {counts['handbacks']} subagent hand-backs, {counts['interrupts']} "
        "interruptions — none of them an instruction"
    )
    if counts["peer"] or counts["summaries"]:
        print(
            f"# and {counts['peer']} messages from other sessions and {counts['summaries']} compaction summaries, "
            "which are not the user's words (--all prints them)"
        )
    if counts["tasks"]:
        print("# the `task` turn is what this session was started with: the starter's words, not the user's own")
    if preamble_hits != len(found):
        print(
            f"# self-check: {preamble_hits} blocks open with an answer preamble against {len(found)} "
            "matched by tool-use id — the difference is text quoting the marker (this skill, a "
            "grep's output), not a missed answer. Read the samples if it is large."
        )
    # The same cross-check for the third population: a queued message is also recorded as a
    # `queued_command` attachment, so a disagreement means the entry shape has moved and the
    # mid-turn count is the one that would silently read as "the user sent nothing mid-turn".
    if queued_attachments and not queued:
        print(
            f"# self-check: {queued_attachments} queued_command attachment(s) and no words read from any — the "
            "transcript shape has changed; read the raw entries before trusting this"
        )
    if not real:
        print("# no user text and no answers: this is somebody else's transcript, or the wrong one")
    for turn in everything:
        if turn.kind in quiet and not args.all:
            continue
        body = turn.text if args.chars <= 0 else turn.text[: args.chars]
        print(f"\n--- {turn.kind} {turn.timestamp} ---\n{body}")
    return payload


# --------------------------------------------------------------------------------------------
# subcommand: skills-state
# --------------------------------------------------------------------------------------------


def plan_conveyor_config() -> dict[str, Any]:
    """`plan-conveyor`' config, read as a contract rather than through `plans.py`.

    Two independently installed skills share a location by both reading the same configuration —
    the environment variables and `~/.config/plan-conveyor/config.toml` — never by one importing the
    other, which would hard-code the install hub and break whenever one is installed without the
    other. Resolution copies `plans.py`'s lines: `$PLAN_CONVEYOR_CONFIG`, then `$XDG_CONFIG_HOME`,
    then `~/.config` on every OS — and on Windows, the pre-2026-11-08 `%APPDATA%` location while it
    is the only copy, as `plans.py` does. An absent or unreadable file is an empty mapping, so every
    default below still applies.

    The pre-rename `plan-docs` directory and variable are not read, here or there, since
    2026-09-28. `plans.py` refuses when it finds them, naming the move; this reader writes nothing,
    so there is no skeleton to guard against and it simply sees no config until the move is made.
    """
    override = os.environ.get("PLAN_CONVEYOR_CONFIG")
    if override:
        path = Path(override).expanduser()
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        if xdg:
            path = Path(xdg).expanduser() / "plan-conveyor" / "config.toml"
        else:
            path = Path.home() / ".config" / "plan-conveyor" / "config.toml"
            if WINDOWS and not path.exists():
                roaming = os.environ.get("APPDATA")
                old_base = Path(roaming) if roaming else Path.home() / "AppData" / "Roaming"
                legacy = old_base / "plan-conveyor" / "config.toml"
                if legacy.exists():
                    path = legacy
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def projects_root() -> Path:
    """Where this machine keeps its repos, from `plan-conveyor`' config, else that skill's own default."""
    raw = plan_conveyor_config().get("projects_root")
    return Path(str(raw) if raw else "~/projects").expanduser()


def checkouts(root: Path, depth: int = 3) -> list[Path]:
    """Every git checkout under a root, stopping at each `.git`.

    A walk rather than a path: the author keeps repos as `<root>/<host>/<repo>` on one machine and
    would keep them flat as `<root>/<repo>` on another, and a reader's layout is anybody's guess.
    Symlinks are never followed, the same shape `plans.py` uses.
    """
    found: list[Path] = []

    def walk(directory: Path, remaining: int) -> None:
        try:
            children = sorted(p for p in directory.iterdir() if p.is_dir() and not p.is_symlink())
        except OSError:
            return
        for child in children:
            if child.name.startswith("."):
                continue
            if (child / ".git").exists():
                found.append(child)
                continue
            if remaining > 1:
                walk(child, remaining - 1)

    if root.is_dir():
        walk(root, depth)
    return found


class Compartments:
    """Which transcripts' words may be quoted into the repo this harvest writes to.

    Part of `plan-conveyor`'s machine classification (2026-11-25), read from that skill's config as
    the same contract as everything above, never through `plans.py`. Quoting — a user message, a
    command, a decision lifted into a plan — is allowed only where the content may reach the
    destination: the session's own repo always; a `public` root anywhere; anything on a corporate
    machine; a client's root only into that same root. A private repo's content stays in that repo,
    and a transcript from a project no classified root explains is never quoted. On a machine whose
    onboarding is unfinished nothing but the session's own repo is. Nothing here asks: the user
    wanted strong onboarding and few questions after it.

    The same class sits in `session-bash-audit` and `skill-fitness`, duplicated rather than imported
    for the reason `project_slug` gives.
    """

    def __init__(self, cwd: Path) -> None:
        config = plan_conveyor_config()
        self.onboarded = "onboarded" in config
        self.activities = {str(item) for item in config.get("activities", [])}
        self.activity = {str(k).strip("/"): str(v) for k, v in dict(config.get("activity", {})).items()}
        self.ownership = {str(k).strip("/"): str(v) for k, v in dict(config.get("ownership", {})).items()}
        root = Path(str(config.get("projects_root") or "~/projects")).expanduser()
        self.rel_by_slug = {
            self._fold(project_slug(repo)): repo.relative_to(root).as_posix() for repo in checkouts(root)
        }
        top = next((p for p in (cwd, *cwd.parents) if (p / ".git").exists()), cwd)
        self.here_slug = self._fold(project_slug(top))
        self.here = self.rel_by_slug.get(self.here_slug)

    @staticmethod
    def _fold(slug: str) -> str:
        """Windows names the transcript directory with a lowercase drive letter, so compare folded. A
        Claude Code worktree counts as its repo, by name, since a removed one is no longer on disk."""
        slug = slug.split("--claude-worktrees-", maxsplit=1)[0]
        return slug.casefold() if WINDOWS else slug

    def activity_of(self, root: str) -> str | None:
        """As `plans.py`'s `Config.activity_of`: answered, else implied, else None."""
        if root in self.activity:
            return self.activity[root]
        if "corporate" in self.activities:
            return "corporate" if root in self.ownership else None
        if self.ownership.get(root) == "own" and "contractor" not in self.activities:
            return "private"
        return None

    def may_quote(self, project_dir: str) -> bool:
        """Whether a transcript from this project directory may be quoted where this harvest writes."""
        slug = self._fold(project_dir)
        if slug == self.here_slug:
            return True
        if not self.onboarded:
            return False
        if "corporate" in self.activities:
            return True
        source = self.rel_by_slug.get(slug)
        if source is None:
            return False
        kind = self.activity_of(source.split("/")[0])
        if kind == "public":
            return True
        if kind == "contractor":
            return self.here is not None and self.here.split("/")[0] == source.split("/")[0]
        return False


def skills_checkouts(name: str, root: Path, depth: int = 3) -> list[Path]:
    """Every git checkout under the projects root that holds `skills/<name>/SKILL.md`."""
    return [repo for repo in checkouts(root, depth) if (repo / "skills" / name / "SKILL.md").is_file()]


def find_checkout(explicit: str | None, start: Path | None = None, name: str = "session-harvest") -> Path:
    """The skills checkout: what was passed, else `$SESSION_HARVEST_CHECKOUT`, else this script's
    own repo, else the one checkout under the projects root that holds this skill's source.

    The last tier is detection, not a guess: it walks the projects root `plan-conveyor` is configured
    with, so it finds the source wherever the repos are laid out and names nothing about any one
    machine. Until 2026-09-03 this carried a hard-coded `~/projects/<owner>/<repo>` fallback — the
    author's own checkout path, in code shipped to strangers — and until 2026-09-05 it then had no
    third tier at all, so the installed copy could never answer step 0 without `--checkout`.

    Two checkouts holding the skill (a fork beside its upstream) is a question, not a pick: the
    error lists them and asks for `--checkout`. None is the reader's normal case — the installed
    copy has no repo above it — and the error says what that means for a skill fix: it goes in the
    report, and nothing is filed anywhere.
    """
    if explicit:
        path = Path(explicit).expanduser()
        if not (path / "skills").is_dir():
            raise HarvestError(f"{path} has no skills/ directory")
        return path
    configured = os.environ.get("SESSION_HARVEST_CHECKOUT")
    if configured:
        return find_checkout(configured)
    here = (start or Path(__file__)).resolve()
    for parent in here.parents:
        if (parent / "skills").is_dir() and (parent / ".git").exists():
            return parent
    root = projects_root()
    detected = skills_checkouts(name, root)
    if len(detected) == 1:
        return detected[0]
    if detected:
        listed = ", ".join(str(p) for p in detected)
        raise HarvestError(f"several checkouts hold skills/{name} under {root}: {listed} — pass --checkout <path>")
    raise HarvestError(
        f"no skills checkout found: not above this script, and none under {root} holds skills/{name} — "
        "pass --checkout <path> if one exists elsewhere. Otherwise this machine has no source to file "
        "a skill fix against: report skill friction in the harvest report and file nothing."
    )


# --------------------------------------------------------------------------------------------
# subcommand: sweep
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Process:
    ppid: int
    pgid: int
    stat: str
    etimes: int
    args: str


def process_table(runner: Runner) -> dict[int, Process]:
    return _windows_process_table(runner, os.getpid()) if WINDOWS else _posix_process_table(runner)


def _posix_process_table(runner: Runner) -> dict[int, Process]:
    ran = runner(list(PS_ARGV))
    table: dict[int, Process] = {}
    for line in ran.lines:
        parts = line.split(None, 5)
        if len(parts) < 6 or not parts[0].isdigit():
            continue
        pid, ppid, pgid, stat, etimes, args = parts
        table[int(pid)] = Process(int(ppid), int(pgid), stat, int(etimes) if etimes.isdigit() else 0, args)
    return table


def _windows_process_table(runner: Runner, mine: int) -> dict[int, Process]:
    """The same table from `Get-CimInstance Win32_Process`, which has no process groups.

    `pgid` is what `processes()` uses to leave this sweep's own pipeline out of the survivors, so
    here every process is its own group except this script's direct children, which join its group
    — the PowerShell reading the table is one of them, and reporting it would be the sweep
    measuring itself. `stat` has no Windows equivalent and is left empty.
    """
    ran = runner(list(PS_WINDOWS_ARGV))
    table: dict[int, Process] = {}
    for line in ran.lines:
        parts = line.split("\t", 3)
        if len(parts) < 3 or not parts[0].isdigit() or not parts[1].isdigit():
            continue
        pid, ppid, age = int(parts[0]), int(parts[1]), parts[2]
        args = parts[3] if len(parts) == 4 else ""
        table[pid] = Process(ppid, mine if ppid == mine else pid, "", int(age) if age.isdigit() else 0, args)
    return table


REPARENTED_RE = re.compile(r"\b(systemd|init|launchd)\b")


def parentage(table: dict[int, Process], proc: Process) -> dict[str, Any]:
    """Who holds this process — the fact the orphan rule turns on, reported rather than fetched.

    `SKILL.md`'s step 5 tells the reader that an orphan reparented to `systemd --user` is a
    different finding from a process a live session still holds, and until 2026-09-06 the sweep
    printed neither the parent nor its command, so every run that reached that rule paid for it in
    two more `ps -o pid,ppid` calls. Confirmed 2026-09-05: a harvest did exactly that, and without
    the second call "orphaned" would have been an assumption — which is how the rule came to exist.

    `orphaned` is deliberately three-valued. A parent missing from the listing is not evidence of
    an orphan, and reporting one as orphaned would be the sweep inventing the fact it exists to
    supply.
    """
    parent = table.get(proc.ppid)
    if proc.ppid <= 1:
        orphaned: bool | None = True
    elif parent is None:
        orphaned = None
    else:
        orphaned = bool(REPARENTED_RE.search(parent.args.split(maxsplit=1)[0] if parent.args else ""))
    return {"ppid": proc.ppid, "parent": parent.args[:80] if parent else "", "orphaned": orphaned}


DIRECTORY_ARG_RE = re.compile(r"--directory[= ]([^\s]+)")
SECRET_NAMES = (".env", ".env.local", ".envrc", "secrets.json", ".netrc", "credentials")


def _served_directory(pid: int, args: str) -> Path | None:
    """What a listening process actually serves: its `--directory`, else its working directory.

    Only asked of something that looks like a file server. Every process has a working directory,
    and reading one as "what it serves" turned a browser whose cwd happened to be a repository into
    a finding about that repository — a false positive in the report's most alarming section.
    """
    match = DIRECTORY_ARG_RE.search(args)
    if match:
        return Path(match.group(1).strip("'\"")).expanduser()
    if not SERVER_RE.search(args):
        return None
    try:
        return Path(f"/proc/{pid}/cwd").resolve(strict=True)
    except OSError:
        return None


def _ss_listeners(lines: list[str]) -> list[tuple[str, list[tuple[str, int]]]]:
    """`ss -ltnp` rows as (local address, [(process name, pid), ...]), header dropped."""
    out: list[tuple[str, list[tuple[str, int]]]] = []
    for line in lines[1:]:
        fields = line.split()
        if len(fields) < 4:
            continue
        who = [(name, int(pid)) for name, pid in re.findall(r'\("([^"]+)",pid=(\d+)', line)]
        out.append((fields[3], who))
    return out


def _netstat_listeners(lines: list[str], table: dict[int, Process]) -> list[tuple[str, list[tuple[str, int]]]]:
    """`netstat -ano` rows in the same shape: only TCP rows in LISTENING state carry a listener,
    and the process name comes from the table since netstat prints the pid alone. Reasoned from
    the documented column layout (`Proto  Local Address  Foreign Address  State  PID`), not from a
    Windows run."""
    out: list[tuple[str, list[tuple[str, int]]]] = []
    for line in lines:
        fields = line.split()
        if len(fields) < 5 or fields[0].upper() != "TCP" or fields[3].upper() != "LISTENING":
            continue
        if not fields[4].isdigit():
            continue
        pid = int(fields[4])
        proc = table.get(pid)
        # `PureWindowsPath` so the basename is right whatever platform the tests run the parser on.
        name = PureWindowsPath(proc.args.split()[0]).name if proc and proc.args.split() else f"pid {pid}"
        out.append((fields[1], [(name, pid)]))
    return out


def sockets(runner: Runner, table: dict[int, Process] | None = None) -> dict[str, Any]:
    """What the survivors *expose*, which `ps` cannot see and liveness never flags.

    A development server's default bind is usually every interface, and that default is invisible
    locally: bound to loopback or to the world, every local run behaves identically and only the
    reachable audience differs. Confirmed 2026-08-31: `python3 -m http.server --directory <repo>`,
    24 hours up, on `0.0.0.0`, serving that repository's `.env` and `.git` to the whole LAN.

    **Liveness and bind address are two of three questions, and the third is what it serves.** A
    loopback bind narrows the audience; it does not close the finding, and framing the whole check
    as reachability is what makes a run stop at the safe-looking branch. Confirmed 2026-09-02: an
    `http.server` deliberately bound to `127.0.0.1` by the repo's own task, three and a half hours
    old, orphaned by a one-shot command, serving a repository root whose gitignored `.env` answered
    200. Loopback is a boundary against the LAN and against nothing else running as this user, which
    on a machine with several agent sessions and a browser is not a small set. So the served
    directory is resolved here and reported whatever the bind, which turns "serves the repo root"
    from an inference into a measurement.
    """
    argv = list(NETSTAT_WINDOWS_ARGV if WINDOWS else SS_ARGV)
    ran = runner(argv)
    if not ran.ok:
        return {"available": False, "why": ran.err.strip() or f"{argv[0]} exited {ran.code}"}
    table = process_table(runner) if table is None else table
    listeners: list[dict[str, Any]] = []
    for local, who in _netstat_listeners(ran.lines, table) if WINDOWS else _ss_listeners(ran.lines):
        host = local.rsplit(":", 1)[0]
        served: list[dict[str, Any]] = []
        for name, pid in who:
            proc = table.get(pid)
            # Who holds it and whether it predates the session are what the report reasons about,
            # so they travel with every listener rather than only with the ones serving a directory.
            held: dict[str, Any] = {"name": name, "pid": pid}
            if proc is not None:
                held |= parentage(table, proc)
            directory = _served_directory(pid, proc.args if proc else "")
            if directory is None:
                served.append(held)
                continue
            readable = [n for n in SECRET_NAMES if (directory / n).exists()]
            served.append(
                held
                | {
                    "serves": str(directory),
                    "is_repo_root": (directory / ".git").exists(),
                    "readable_secrets": readable,
                }
            )
        listeners.append({"local": local, "exposed": not is_loopback(host), "processes": served})
    return {
        "available": True,
        "listeners": listeners,
        "exposed": [x for x in listeners if x["exposed"]],
        "over_a_repo": [
            x for x in listeners if any(p.get("is_repo_root") or p.get("readable_secrets") for p in x["processes"])
        ],
    }


QUOTED_SPAN_RE = re.compile(r"'[^']*'|\"[^\"]*\"")


def store_state(runner: Runner, name: str, path: Path) -> dict[str, Any]:
    """A plans store: a git repository outside every working tree, so no other row sees a plan left
    uncommitted there."""
    if not (path / ".git").exists():
        return {"store": name, "path": str(path), "present": False}
    state: dict[str, Any] = {"store": name, "path": str(path), "present": True}
    state["dirty"] = runner(["git", "-C", str(path), "status", "--porcelain"]).lines
    upstream, _ = upstream_of(runner, path)
    log = ["git", "-C", str(path), "log", f"{upstream}..HEAD", "--format=%h"]
    state["unpushed"] = len(runner(log).lines) if upstream else None  # None: this store has no remote
    return state


def find_plans_py(checkout: Path | None) -> Path | None:
    candidates = [INSTALLED_SKILLS / "plan-conveyor" / "scripts" / "plans.py"]
    if checkout:
        candidates.append(checkout / "skills" / "plan-conveyor" / "scripts" / "plans.py")
    return next((c for c in candidates if c.is_file()), None)


def absorb_queue(runner: Runner, plans_py: Path | None, repo: Path) -> dict[str, Any]:
    """Plans filed *for* this repo that nobody has taken — read-only, never `--apply`.

    Run here even though `plan-conveyor` tells every session to run it first: the queue refills for as
    long as the session runs, because the sessions filing into it run concurrently. Measured
    2026-08-30 in a session that followed the first-call rule correctly — 4 plans at start, 4 more
    two hours in, and one at five hours that was a credential exposure.
    """
    if plans_py is None:
        return {"available": False, "why": "plans.py not found"}
    ran = runner([sys.executable, str(plans_py), "absorb", "--path", str(repo), "--json"])
    if not ran.ok:
        return {"available": True, "error": ran.err.strip() or f"exited {ran.code}"}
    try:
        return {"available": True, "queue": json.loads(ran.out or "{}")}
    except json.JSONDecodeError:
        return {"available": True, "raw": ran.lines}


CI_RUN_FIELDS = "databaseId,workflowName,status,conclusion,headSha,headBranch,createdAt,event"


def _run_list(runner: Runner, repo: Path, since: str | None, *scope: str) -> list[dict[str, Any]] | str:
    """`gh run list` as parsed rows since the session began, or the error text."""
    ran = runner(["gh", "run", "list", *scope, "--json", CI_RUN_FIELDS], cwd=repo)
    if not ran.ok:
        return ran.err.strip() or f"gh run list exited {ran.code}"
    try:
        runs = json.loads(ran.out or "[]")
    except json.JSONDecodeError:
        return "gh returned unparsable JSON"
    return [r for r in runs if not since or not before(str(r.get("createdAt", "")), since)]


def ci_runs(
    runner: Runner, repo: Path, branch: str, since: str | None, session_shas: Sequence[str] = ()
) -> dict[str, Any]:
    """CI for what this session pushed, read as JSON rather than watched.

    `--json` has no exit code to lose, so there is nothing for a pipe to take away — which is the
    whole argument, after three separate harvests piped `gh run watch --exit-status` into `tail` and
    reported the filter's `0`.

    **The current branch is not where a gitflow session's CI ran.** Confirmed 2026-11-25 three times
    in one session: ten runs, every one a `pull_request` run on a `feature/*` branch that
    `gh pr merge --squash --delete-branch` then removed, in a repo whose workflow skips pushes to
    `develop`. The sweep printed "no runs since this session began" each time, which is also exactly
    what a red PR run merged anyway would have looked like. So the runs on *other* branches are
    attributed by `headSha` to the commits this session's own output reported making: a PR run's head
    is the feature-branch commit, which survives the squash and the branch deletion. Other sessions'
    runs share no SHA with this one, so a parallel session's CI is not claimed.
    """
    if not shutil.which("gh"):
        return {"available": False, "why": "gh not installed"}
    runs = _run_list(runner, repo, since, "--branch", branch, "--limit", "10")
    if isinstance(runs, str):
        return {"available": True, "error": runs}
    elsewhere: list[dict[str, Any]] = []
    if session_shas:
        found = _run_list(runner, repo, since, "--limit", "50")
        if isinstance(found, list):
            elsewhere = [
                r
                for r in found
                if r.get("headBranch") != branch and any(str(r.get("headSha", "")).startswith(s) for s in session_shas)
            ]
        gone: dict[str, bool] = {}
        for run in elsewhere:
            name = str(run.get("headBranch") or "")
            if name and name not in gone:
                ref = ["git", "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{name}"]
                gone[name] = not runner(ref, cwd=repo).ok
            run["branch_gone"] = gone.get(name, False)
    every = [*runs, *elsewhere]
    unfinished = [r for r in every if r.get("status") not in ("completed", None)]
    failed = [r for r in every if r.get("conclusion") not in ("success", None, "")]
    return {"available": True, "runs": runs, "elsewhere": elsewhere, "in_flight": unfinished, "not_green": failed}


def _is_library_entry(root: Path) -> bool:
    """A research-library clone, recognised by the store's own convention rather than by its path.

    Both halves are needed. `SOURCE.md` alone would exclude any project that happens to ship one;
    a `repos/` parent alone would exclude a legitimate checkout in a directory of that name. Together
    they are the entry shape `library.py` creates and `check` enforces.
    """
    return root.parent.name == "repos" and (root / "SOURCE.md").is_file()


def _touched_repos(
    runner: Runner, extra: Sequence[str], entries: Sequence[dict[str, Any]], scratch: list[Path] | None = None
) -> list[Path]:
    """The repos to sweep: the working directory's, every git root the session wrote into or pointed a
    command at, and `--repo`.

    Left out: a reference clone of the research library, whose remote and CI are a stranger's; the plans
    stores, which have a section of their own; and a repo under a scratch root, which is named in
    `scratch` instead. `--repo` sweeps any of them.
    """
    library = Path(os.environ.get("RESEARCH_HOME", str(Path.home() / "research"))).expanduser()
    stores = {_resolved(path) for _, path in _stores()}
    repos: dict[str, Path] = {}
    for raw in extra:
        root = git_root(runner, Path(raw).expanduser())
        if root is not None:
            repos[str(root)] = root
    here = git_root(runner, Path.cwd())
    if here is not None:
        repos[str(here)] = here
    set_aside: dict[str, Path] = {}
    roots: dict[Path, Path | None] = {}  # one question for each folder: git was asked 106 times in one sweep
    for raw in [*written_paths(entries), *shell_targets(entries)]:
        folder = raw if raw.is_dir() else raw.parent
        if folder not in roots:
            roots[folder] = git_root(runner, folder)
        root = roots[folder]
        if root is None or root.is_relative_to(library) or _is_library_entry(root) or _resolved(root) in stores:
            continue
        if _is_scratch(root):
            set_aside[str(root)] = root
        else:
            repos[str(root)] = root
    if scratch is not None:
        scratch.extend(sorted(path for key, path in set_aside.items() if key not in repos))
    return sorted(repos.values())


def _scratch_roots() -> list[Path]:
    """Where a session's throwaway repos live: the temp directory and the harness's job directories."""
    return [Path(tempfile.gettempdir()).resolve(), (Path.home() / ".claude" / "jobs").resolve()]


def _is_scratch(root: Path) -> bool:
    try:
        resolved = root.resolve()
    except OSError:
        return False
    return any(resolved.is_relative_to(scratch) for scratch in _scratch_roots())


def _stores() -> list[tuple[str, Path]]:
    """The two plans stores as `plan-conveyor` resolves them: variable, then its config, then its
    default. Two readers of one source of truth, not two defaults."""
    cfg = plan_conveyor_config()
    store = Path(os.environ.get("PLANS_HOME") or str(cfg.get("store") or "~/plans")).expanduser()
    sensitive_default = store.parent / f"{store.name}-sensitive"
    sensitive = Path(os.environ.get("PLANS_SENSITIVE_HOME") or str(cfg.get("sensitive_store") or sensitive_default))
    return [("plans", store), ("plans-sensitive", sensitive.expanduser())]


def cmd_sweep(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    transcript, transcript_note = _sweep_transcript(args)
    since = args.since or (transcript.started if transcript else None)
    entries = transcript.entries if transcript else []
    if transcript:
        entries = [*entries, *agents_entries(transcript.path)]
    made = commits_made(entries)
    scratch: list[Path] = []
    repos = _touched_repos(runner, args.repo, entries, scratch)
    shas = {repo: session_shas(runner, repo, since, made) for repo in repos}
    plans_py = find_plans_py(_checkout_or_none(args.checkout))
    sections = set(args.only or [])

    def wanted(name: str) -> bool:
        return not sections or name in sections

    states = [repo_state(runner, p, not args.no_fetch, made) for p in repos] if wanted("repos") else []
    payload: dict[str, Any] = {
        "session_started": since,
        "transcript": transcript.as_dict() if transcript else {"note": transcript_note},
    }
    if scratch:
        payload["scratch_repos"] = [str(path) for path in scratch]
    if wanted("repos"):
        payload["repos"] = [
            asdict(state) | session_commits(runner, repo, shas[repo]) for repo, state in zip(repos, states, strict=True)
        ]
    if wanted("ci"):
        payload["ci"] = {
            str(repo): ci_runs(runner, repo, branch.out.strip(), since, [*made.receipts, *shas[repo]])
            for repo in repos
            for branch in [runner(["git", "-C", str(repo), "branch", "--show-current"])]
        }
    if wanted("stores"):
        payload["stores"] = [store_state(runner, name, path) for name, path in _stores()]
        payload["absorb"] = {str(path): absorb_queue(runner, plans_py, path) for path in repos}
    if wanted("scans"):
        payload |= _sweep_scans(runner, plans_py, shas, entries, transcript is not None)
    if not args.json:
        _print_sweep(payload, args.verbose)
    return payload


SCAN_HITS_RE = re.compile(r"^(\d+) hit\(s\) over ", re.MULTILINE)
# The path is quoted as often as not: `python3 "$HOME/…/plans.py" scan`.
SCAN_CALL_RE = re.compile(r"""\bplans\.py["']?\s+scan\b""")


def _plans_json(runner: Runner, plans_py: Path, *args: str) -> Any:
    """A read-only `plans.py` subcommand's `--json` answer, or None when it gave none."""
    ran = runner([sys.executable, str(plans_py), *args, "--json"])
    try:
        return json.loads(ran.out) if ran.out.strip() else None
    except json.JSONDecodeError:
        return None


def public_repo_scan(
    runner: Runner,
    plans_py: Path,
    repo: Path,
    rel: str,
    commits: Sequence[str],
    commands: Sequence[str],
    session_repo: Path | None = None,
) -> dict[str, Any]:
    """One public repo's commits this session, the scans that named it, and a scan of those commits.

    Filed 2026-09-26 from a session that made 13 commits and 8 pushes to a public repo and never ran
    the confidentiality scan. `sweep` reported everything clean, and the gap was found by accident in
    one audit sample line. The user decided 2026-11-29 that this row runs the scan itself, since it
    is read-only and is plan-conveyor's command rather than the repo's own.

    The scan is `--mode history --commits <the session's own>`, so it covers them whether pushed or
    not, and never a repo's old, already-owned hits. Bare `--mode history` reported 55 of those and
    said nothing about the session's own work (2026-09-28). A range from the first of them took in
    what the session merged, and timed out (2026-12-30).
    """
    # A scan with no `--path` ran in the session's own directory, so it counts for that repo alone.
    here = session_repo is not None and _resolved(repo) == _resolved(session_repo)
    named = [c for c in commands if SCAN_CALL_RE.search(c) and (repo.name in c or (here and "--path" not in c))]
    row: dict[str, Any] = {"repo": str(repo), "rel": rel, "commits": len(commits), "scans_named": len(named)}
    # Twelve characters each, so that hundreds of them still fit on a Windows command line.
    scan = ["scan", "--mode", "history", "--path", str(repo), "--commits", *[sha[:12] for sha in commits]]
    ran = runner([sys.executable, str(plans_py), *scan])
    found = SCAN_HITS_RE.search(ran.out)
    row |= {"scan": " ".join(scan), "hits": int(found.group(1)) if found else None}
    if found is None:
        row["error"] = ran.err.strip() or f"scan exited {ran.code} without a count"
    return row


def _sweep_scans(
    runner: Runner,
    plans_py: Path | None,
    shas: dict[Path, list[str]],
    entries: Sequence[dict[str, Any]],
    has_transcript: bool,
) -> dict[str, Any]:
    if not has_transcript:
        return {"scans": {"available": False, "why": "no transcript — the session's commits come from it"}}
    if plans_py is None:
        return {"scans": {"available": False, "why": "plans.py not found"}}
    listed = _plans_json(runner, plans_py, "repos", "--public-only", "--limit", "100000") or []
    public = {row.get("rel") for row in listed if isinstance(row, dict)}
    commands = [command for _, command in bash_calls(entries)]
    session_repo = git_root(runner, Path.cwd())
    rows: list[dict[str, Any]] = []
    for repo, commits in shas.items():
        if not commits:
            continue
        where = _plans_json(runner, plans_py, "where", "--path", str(repo))
        rel = where.get("rel") if isinstance(where, dict) else None
        if rel in public:
            rows.append(public_repo_scan(runner, plans_py, repo, str(rel), commits, commands, session_repo))
    return {"scans": {"available": True, "repos": rows}}


def _sweep_transcript(args: argparse.Namespace) -> tuple[Transcript | None, str]:
    """The sweep still runs without a transcript, but says so — most of it is machine state.

    An explicit `--session`/`--job`/`--expect` that fails to resolve is an error rather than a
    degraded run: the caller named a session, and quietly sweeping a different scope is how a report
    ends up describing somebody else's work.
    """
    try:
        return resolve_transcript(args.session, args.job, args.expect, Path.cwd()), ""
    except HarvestError as error:
        if args.session or args.job or args.expect:
            raise
        return None, str(error)


def _checkout_or_none(explicit: str | None) -> Path | None:
    try:
        return find_checkout(explicit)
    except HarvestError:
        return None


def _resolved(path: object) -> str:
    """Two sections of one report name the same directory, and a store reached through a symlinked
    or `~`-spelled configuration does not compare equal to the git root the sweep walked to."""
    try:
        return str(Path(str(path)).resolve())
    except OSError:
        return str(path)


def _print_sweep(payload: dict[str, Any], verbose: bool = False) -> None:
    transcript = payload.get("transcript", {})
    print(f"# session since {payload.get('session_started')}: {transcript.get('path', transcript.get('note'))}")
    if "note" in transcript:
        print("# without it only the working directory's repo is looked at, and no commit is known as this session's")
    if payload.get("scratch_repos"):
        print(f"# left out, under a temp folder: {', '.join(payload['scratch_repos'])} (--repo sweeps one)")
    for state in payload.get("repos", []):
        _print_repo(state, verbose)
    for repo, result in (payload.get("ci") or {}).items():
        _print_ci(repo, result)
    for state in payload.get("stores", []):
        _print_store(state)
    for repo, result in (payload.get("absorb") or {}).items():
        _print_absorb(repo, result, str(payload.get("session_started") or "")[:10])
    _print_scans(payload.get("scans"))


def _print_scans(scans: dict[str, Any] | None) -> None:
    if scans is None:
        return
    print("\n== public repos this session committed to: the confidentiality scan ==")
    if not scans.get("available"):
        print(f"  not checked: {scans.get('why')}")
        return
    rows = scans.get("repos") or []
    if not rows:
        print("  no commit of this session in a repo plans.py lists as public")
    for row in rows:
        print(f"  {row['rel']}: {row['commits']} commit(s), {row['scans_named']} scan call(s) naming it")
        if row.get("error"):
            print(f"      scan of its {row['commits']} commit(s) FAILED: {row['error']} — not a clean result")
            print(f"      run it yourself: plans.py {row['scan']}")
            continue
        hits = row.get("hits")
        print(f"      scan of those {row['commits']} commit(s): {hits} hit(s)")
        if hits:
            print("      ^ a private name or secret is in this session's commits. For the lines, run:")
            print(f"        plans.py {row['scan']}")
            print("        if any of them is pushed, report the commits and let the user decide on a purge")
        elif not row["scans_named"]:
            print("      ^ clean, but only because this row checked: no scan ran before these commits went out")


SHOWN = 10


def _print_repo(state: dict[str, Any], verbose: bool = False) -> None:
    """This session's rows in full, everybody else's as a number: of 611 unpushed commits printed on
    2026-12-23, 80 KB, none was read."""
    print(f"\n== {state['path']} ==")
    print(f"  {state['branch']} -> {state['upstream'] or 'no upstream'}  (fetch: {state['fetch']})")
    print(f"  uncommitted: {len(state['dirty'])}")
    for line in state["dirty"] if verbose else state["dirty"][:SHOWN]:
        print(f"    {line}")
    mine = [commit for commit in state["ahead"] if commit["mine"]]
    others = [commit for commit in state["ahead"] if not commit["mine"]]
    print(f"  unpushed: {len(mine)} of this session, {len(others)} not known to be")
    for commit in [*mine, *(others if verbose else [])]:
        print(f"    {commit['sha']} {commit['author']}: {commit['subject']}")
    if others:
        print("    ^ the others may be another session's, unfinished: a push publishes them too. --verbose lists them")
    if state.get("plans"):
        names = sorted((Path(p).name for p in state["plans"]), reverse=True)  # dated names, so the newest first
        more = f", +{len(names) - PLANS_SHOWN} older" if len(names) > PLANS_SHOWN and not verbose else ""
        shown = names if verbose else names[:PLANS_SHOWN]
        print(f"  plans in this session's {state['commits']} commits: {', '.join(shown)}{more}")
    for skill in state.get("skills_not_installed", []):
        print(f"  skill {skill}: changed here, and the installed copy is another version")
    for note in state["notes"]:
        print(f"  note: {note}")


def _print_ci(repo: str, result: dict[str, Any]) -> None:
    """One line while all is well; the runs that are not green, or not done, by name."""
    if not result.get("available"):
        return
    if result.get("error"):
        print(f"\nCI {repo}: not read ({result['error']})")
        return
    runs = [*result.get("runs", []), *result.get("elsewhere", [])]
    open_ = [*result.get("not_green", []), *result.get("in_flight", [])]
    print(f"\nCI {repo}: {len(runs)} runs since the session began, {len(open_)} red or not done")
    for run in open_:
        print(
            f"    {run.get('workflowName')} {run.get('status')}/{run.get('conclusion') or '-'} "
            f"{str(run.get('headSha'))[:9]} on {run.get('headBranch')}, run {run.get('databaseId')}"
        )


def _print_store(state: dict[str, Any]) -> None:
    if not state.get("present"):
        return
    if state["dirty"]:
        print(f"\nstore {state['path']}: {len(state['dirty'])} uncommitted")
        for line in state["dirty"][:SHOWN]:
            print(f"    {line}")
        print("    ^ yours: commit them now, other sessions wait on it. Not yours: somebody is writing, leave them")
    if state["unpushed"]:
        print(
            f"\nstore {state['path']}: {state['unpushed']} unpushed. Only the backup is missing: all sessions see them"
        )


# --------------------------------------------------------------------------------------------
# subcommand: filed
# --------------------------------------------------------------------------------------------


# What making a commit prints, as opposed to what reading history prints about one: git's own
# `[main 7e23df7] subject` (commit, amend, revert and cherry-pick all share it) and `plans.py
# commit`'s `committed: 8ee9226b2114`. Anchored to a line start, because `git log --oneline` prints
# the same id bare and a session that reads the log to confirm a filing is not the one that made it.
COMMIT_RECEIPT_RE = re.compile(r"^(?:\[[^\]\n]*?\b([0-9a-f]{7,40})\]|committed: ([0-9a-f]{7,40})\b)", re.MULTILINE)


def commit_receipts(entries: Iterable[dict[str, Any]]) -> list[str]:
    """Commit ids this session's own tool output reported making — see `COMMIT_RECEIPT_RE`.

    Tool results only. The same line quoted in the agent's prose, or in a harvest report, is a
    sentence about a commit rather than the event of making one.
    """
    found: dict[str, None] = {}
    for _, block in iter_blocks(entries):
        if block.get("type") != "tool_result":
            continue
        for match in COMMIT_RECEIPT_RE.finditer(block_text(block.get("content"))):
            found[match.group(1) or match.group(2)] = None
    return list(found)


# --------------------------------------------------------------------------------------------
# cli
# --------------------------------------------------------------------------------------------


def _print_absorb(repo: str, result: dict[str, Any], since: str) -> None:
    """Plans filed for this repo while the session ran, by name; what waited before is a count."""
    names = [str(item.get("name", item)) for item in (result.get("queue") or {}).get("absorbable") or []]
    fresh = [name for name in names if since and name[:10] >= since]
    if not names:
        return
    print(f"\nplans filed for {repo} and not taken in: {len(names)}, {len(fresh)} of them since the session began")
    for name in fresh:
        print(f"    {name}")


COMMITTING_RE = re.compile(r"\b(?:commit|merge|rebase|cherry-pick|revert|am)\b")
BACKGROUND_RE = re.compile(r"moved to the background|running in (?:the )?background")
TASK_OF_RE = re.compile(r"<tool-use-id>([\w-]+)</tool-use-id>")


@dataclass(frozen=True)
class Made:
    """What a session's transcript knows about the commits it made."""

    receipts: tuple[str, ...] = ()  # ids its own output reported making
    spans: tuple[tuple[float, float], ...] = ()  # from the start of a committing call to its result

    def mine(self, sha: str, when: float) -> bool:
        return any(sha.startswith(r) for r in self.receipts) or any(a <= when <= b for a, b in self.spans)


def commits_made(entries: Sequence[dict[str, Any]]) -> Made:
    """Receipts alone miss most commits: `git commit -q` prints none (0 of 3 seen, 2026-12-26). So a commit
    is also this session's when it was made while one of its committing calls ran. Another session's commit in
    the same repo within those seconds would be counted too, which is rare and costs one wrong row."""
    began: dict[str, float] = {}
    ended: dict[str, float] = {}
    for entry in entries:
        moment = as_instant(str(entry.get("timestamp", "")))
        if moment is None:
            continue
        for _, block in iter_blocks([entry]):
            payload = block.get("input")
            if block.get("type") == "tool_use" and block.get("name") in SHELL_TOOLS and isinstance(payload, dict):
                if COMMITTING_RE.search(str(payload.get("command", ""))):
                    began[str(block.get("id"))] = moment.timestamp()
            elif block.get("type") == "tool_result" and not BACKGROUND_RE.search(block_text(block.get("content"))):
                ended.setdefault(str(block.get("tool_use_id")), moment.timestamp())
        # A call in the background ends when the harness says so, in a message that names the call.
        for call in TASK_OF_RE.findall(str(entry.get("content", "")) + _entry_text(entry)):
            ended.setdefault(call, moment.timestamp())
    now = datetime.now(UTC).timestamp()
    # git keeps whole seconds, hence one on either side.
    spans = tuple((start - 1, ended.get(call, now) + 1) for call, start in began.items())
    return Made(tuple(commit_receipts(entries)), spans)


def _entry_text(entry: dict[str, Any]) -> str:
    message = entry.get("message")
    return block_text(message.get("content")) if isinstance(message, dict) else ""


def agents_entries(transcript: Path) -> list[dict[str, Any]]:
    """What the session's own subagents did, each in a file of its own beside the transcript."""
    folder = transcript.with_suffix("") / "subagents"
    return [entry for path in sorted(folder.rglob("*.jsonl")) for entry in read_entries(path)]


def session_shas(runner: Runner, repo: Path, since: str | None, made: Made) -> list[str]:
    """This session's commits that HEAD holds, oldest first."""
    if not since:
        return []
    ran = runner(["git", "-C", str(repo), "log", f"--since={since}", "--format=%H %ct", "HEAD"])
    rows = [line.split() for line in ran.lines] if ran.ok else []
    return [row[0] for row in reversed(rows) if len(row) == 2 and made.mine(row[0], float(row[1]))]


def _add_transcript_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--session", help="session id or transcript path")
    parser.add_argument("--job", help="background job id, whose state.json names the real transcript")
    parser.add_argument(
        "--expect",
        help="a string this session definitely produced; selects the transcript when no id is given, "
        "and verifies it when one is",
    )


def build_parser() -> argparse.ArgumentParser:
    # The shared flag is on a parent parser rather than on the top-level one, so `harvest.py turns --json` works.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output instead of the report")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="command", required=True)

    turns = subparsers.add_parser("turns", parents=[common], help="user turns and AskUserQuestion answers, in order")
    _add_transcript_flags(turns)
    turns.add_argument("--chars", type=int, default=0, help="cap each turn's text (0 = whole text, the default)")
    turns.add_argument("--all", action="store_true", help="include slash-command wrappers and meta turns")

    sweep = subparsers.add_parser("sweep", parents=[common], help="git, CI, the plans stores and the name scan")
    _add_transcript_flags(sweep)
    sweep.add_argument("--repo", action="append", default=[], help="add a repo the transcript cannot show")
    sweep.add_argument("--since", help="session start (default: the transcript's first timestamp)")
    sweep.add_argument("--no-fetch", action="store_true", help="skip git fetch (offline, or no ssh agent)")
    sweep.add_argument("--checkout", help="path to the agent-skills checkout, for plans.py")
    sweep.add_argument("--verbose", action="store_true", help="list every row, other sessions' too")
    sweep.add_argument(
        "--only",
        action="append",
        choices=["repos", "ci", "stores", "scans"],
        help="run only these sections; repeatable",
    )
    return parser


COMMANDS = {
    "turns": cmd_turns,
    "sweep": cmd_sweep,
}


def main(argv: Sequence[str] | None = None, runner: Runner | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        payload = COMMANDS[args.command](args, runner or LiveRunner())
    except HarvestError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(payload, indent=1, default=str))
    return 0


if __name__ == "__main__":
    # UTF-8 out whatever the console's code page: on Windows a pipe defaults to cp1252, and the
    # first `→` or `┐` printed raised UnicodeEncodeError (measured 2026-11-29). Inside the guard
    # because the setting is process-wide and the tests load this module by path.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    # A cut pipe is the reader's decision, not this script's error: die on SIGPIPE (exit 141)
    # rather than print a BrokenPipeError traceback that reads as a crash. Inside the guard because
    # the disposition is process-wide and the tests load this module by path.
    if hasattr(signal, "SIGPIPE"):  # absent on Windows
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    raise SystemExit(main())
