#!/usr/bin/env python3
"""The mechanical half of a session harvest: the boundary, the transcript, and the live-state sweep.

`session-harvest`'s judgement — the significance test, the routing filters, the report's groups —
stays in `SKILL.md`. Everything here is a command the skill used to spell out in prose and every run
re-derived by hand, differently each time. Measured 2026-09-02 over one machine's whole transcript
store (24,429 Bash calls in 1,134 transcripts): 568 plans-store status/log calls, 498
`git log origin/<branch>..HEAD`, 378 `gh run` calls, 164 hand-written Python heredocs over a
transcript, 94 installed-vs-checkout diffs, 93 `ps -o` invocations. A lookup redone from scratch
every time drifts, and its answers stop being comparable across runs.

    harvest.py boundary                          # step 0's instant; pass it to everything after
    harvest.py transcript --expect '<a command this session ran>'
    harvest.py turns --json
    harvest.py skills-state --since <session start>
    harvest.py sweep --boundary <instant>
    harvest.py claims --until <instant>
    harvest.py filed --until <instant>       # a second harvest: what the first one already filed

The transcript resolves, in order, from `--session <id|path>`, a background job's `state.json`
(`$CLAUDE_JOB_DIR`), Claude Code's own `$CLAUDE_CODE_SESSION_ID` (exported into every Bash call, so
the bare forms above work there), and last `--expect '<a command this session ran>'` by content.
Pass `--session` on a harness that exports no id.

Stdlib only, so it runs by path with no install step. **Every subcommand is read-only**: nothing
here writes a file, commits, pushes, installs or deletes, and the one thing the skill genuinely
needs to run — the repo's own quality gate, re-run when `exit-masked` is above zero — is deliberately
absent, because the gate is the repo's command and hard-coding one would be wrong in every repo that
spells it differently.

Six corrections the skill accumulated as prose warnings are code here instead, each one having
recurred at least once *after* its warning existed:

- the upstream branch is read (`rev-parse --abbrev-ref @{u}`), never typed as `main`;
- external commands run without a shell, so no pipe can eat an exit code;
- `gh run view --json status,conclusion` rather than a watch whose exit a pipe discards;
- `depends_on` is matched at line start, inside the frontmatter block;
- a background job's transcript comes from its `state.json`, wherever that file actually sits;
- `AskUserQuestion` answers are found by tool-use id, not by matching a preamble string.

Exit codes: 0 ok, 1 error, 2 argparse usage.
"""

from __future__ import annotations

import io
import sys

# Before any import below: `tomllib` and `datetime.UTC` are 3.11+, and on 3.10 the failure would
# otherwise be a ModuleNotFoundError naming a stdlib module, with nothing pointing at the interpreter.
if sys.version_info[:2] < (3, 11):  # noqa: UP036 — runs exactly where requires-python is not enforced
    sys.exit(f"harvest.py needs Python 3.11 or newer; this is {sys.version.split()[0]} ({sys.executable})")

import argparse
import ast
import fnmatch
import ipaddress
import itertools
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import tomllib
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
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

# Skills a harvest leans on by default, so `skills-state` with no arguments still answers step 0's
# question. Anything else this run used is added with --skill.
DEFAULT_SKILLS = ("session-harvest", "plan-conveyor", "session-bash-audit")

# A process worth reporting is one that outlives the turn that started it. These two say what kind
# of survivor it is, which is the difference between "still working" and "polling forever".
WATCHER_RE = re.compile(r"gh run watch|while true|until \[|watch -n|tail -f|sleep \d")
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


# `$?` after a pipe is the filter's, not the command's. Same regex as session-bash-audit's
# `exit-masked` row, restated here rather than imported: the two scripts install into separate skill
# directories and an import across them breaks whenever one is installed and the other is not.
EXIT_MASKED_RE = re.compile(r"2>&1\s*\|\s*(tail|head|grep|rg)\b")

# Sentences that tell the user a gate passed. Broad by design — a miss is the failure this check
# exists to prevent — but broad *within a subject*, which is the correction measured 2026-09-08 over
# 1,201 transcripts.
#
# The fourth alternation used to be a bare exit-code phrase with no subject term in it at all, so it
# matched any sentence containing the words: 303 hits corpus-wide, of which a gate-shaped subject
# beside them keeps 158 and drops 145 — a `git fetch` that exited 0, a dry-run that exited 0, and an
# explanation of `gh run list` returning an empty array and exiting 0. Deleting the alternation was
# the cheaper fix and is wrong: the kept half contains real claims no other alternation reaches
# ("Gate re-run unpiped at harvest time: exit 0, 402 tests"). `re-run` earns its place in the subject
# list on the same evidence, and plain `run` is excluded because it readmits the `git fetch` line.
#
# The test-count alternations were added 2026-09-26, after `claims` counted "gate green, 716 tests"
# and missed "Green, 707 tests" from the same session fifty minutes later: a claim that never says
# "gate". The count is what makes a sentence a claim about a run rather than prose about greenness,
# so the gate noun is optional there and the number is not. A bare `N passed` must end like pytest's
# summary does (punctuation, ` in <time>`, end of line), so "3 passed arguments" stays out.
# Measured the same day over this machine's transcripts: 53 lines newly counted on top of 1,135.
# A random 40 of them, read, were almost all real claims ("144 tests green", "Green, 424 tests").
# One exception quoted the phrase itself, the same known limit as the denial case in the tests.
EXIT_CODE = r"(0 errors|exits? 0|exit code 0)"
GATE_SUBJECT = r"(gate|suite|pytest|precommit|pre-commit|quality\.\w+|re-run|tests?|checks?|workflow)"
GREEN_CLAIM_RE = re.compile(
    r"\bgreen\b,?\s+\d+\s+tests?\b"
    r"|\b\d+\s+tests?\s+(?:green|pass(?:es|ed)?)\b"
    r"|\ball\s+\d+\s+(?:tests?\s+)?pass(?:es|ed)?\b"
    r"|\b\d+\s+passed(?=[,;.)]|\s+in\s+\d|[ \t]*(?:\n|$))"
    r"|gate[^.\n]{0,40}\b(green|clean|pass(?:es|ed)?)\b"
    r"|\b(precommit|pre-commit|quality\.(?:check|precommit)|pytest|test suite|suite)\b[^.\n]{0,40}"
    r"\b(green|clean|pass(?:es|ed)?|all good)\b"
    r"|\ball (?:tests|checks)\b[^.\n]{0,20}\bpass(?:es|ed)?\b"
    rf"|\b{GATE_SUBJECT}\b[^.\n]{{0,40}}\b{EXIT_CODE}\b"
    rf"|\b{EXIT_CODE}\b[^.\n]{{0,40}}\b{GATE_SUBJECT}\b",
    re.IGNORECASE,
)

# Green claims about **CI**, counted separately rather than folded in. The pattern above has no term
# for CI at all, so "Both CI legs green" matched nothing — 329 sentences corpus-wide, more than the
# whole bare-exit-code alternation, and the phrasing this skill's own step 5 leads a harvest to write.
#
# Separate because the two fail differently and only one pairs with the masked-exit count. A masked
# local gate means the session could not see the result it reported; a CI conclusion is read from
# `gh run list --json`, which has no exit code for a pipe to eat, so a CI green is not usually
# resting on filtered evidence even in a session with a high `exit-masked`. Folding 329 into the
# paired number would have inflated it by half and weakened the one sentence the check exists to
# produce.
GREEN_CI_RE = re.compile(
    r"\b(ci|workflow|check run|actions?)\b[^.\n]{0,40}\b(green|clean|pass(?:es|ed)?|success(?:ful)?)\b"
    r"|\b(green|clean|pass(?:es|ed)?)\b[^.\n]{0,25}\b(ci|workflow|check run)\b",
    re.IGNORECASE,
)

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


def now_iso() -> str:
    """The boundary: local time with its offset, to the second."""
    return datetime.now(UTC).astimezone().isoformat(timespec="seconds")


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


def _from_session_argument(session: str) -> tuple[Path, str] | None:
    if Path(session).expanduser().is_file():
        return Path(session).expanduser(), "path given"
    redirected = _from_job(session, must_match=session)
    if redirected:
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


@dataclass
class Turn:
    kind: str  # user | answer | command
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
        turns.append(Turn(classify_turn(text, bool(entry.get("isMeta"))), str(entry.get("timestamp", "")), text))
    return turns


def classify_turn(text: str, meta: bool = False) -> str:
    if INTERRUPT_RE.match(text):
        return "interrupt"
    if HANDBACK_RE.match(text):
        return "handback"
    if TASK_NOTIFICATION_RE.search(text):
        return "notification"
    return "command" if COMMAND_WRAPPER_RE.search(text) or meta else "user"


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

    Each queued message is recorded twice, `operation: "enqueue"` then `operation: "remove"` when
    it is delivered, so only the enqueue is taken. The same message also appears as an
    `attachment` of type `queued_command`; that count is returned as the cross-check rather than
    as a second source, because `attachment` carries mostly harness noise (230 token reminders in
    the transcript this was measured on) and matching the type would be the over-broad half of the
    mistake this step has already made twice.
    """
    found: list[Turn] = []
    attachments = 0
    for entry in entries:
        if entry.get("type") == "attachment":
            payload = entry.get("attachment")
            if isinstance(payload, dict) and payload.get("type") == "queued_command":
                attachments += 1
            continue
        if entry.get("type") != "queue-operation" or entry.get("operation") != "enqueue":
            continue
        text = SYSTEM_REMINDER_RE.sub("", str(entry.get("content", ""))).strip()
        if not text:
            continue
        kind = classify_turn(text)
        found.append(Turn("mid-turn" if kind == "user" else kind, str(entry.get("timestamp", "")), text))
    return found, attachments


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
CD_RE = re.compile(r"(?:^|&&|;|\n)\s*cd\s+(\S+)")
GIT_C_RE = re.compile(r"\bgit\s+-C\s+(\S+)")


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
                target = match.group(1).strip("'\"")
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


def last_activity(entries: Iterable[dict[str, Any]]) -> str | None:
    """The transcript's own last stamped entry — the moment a process's age is compared against.

    Parsed rather than string-compared: the corpus's standing trap is that a transcript stamps UTC
    with a trailing `Z` while everything else carries an offset, and comparing those as text sorts
    by the offset instead of by the moment.
    """
    instants = [moment for entry in entries if (moment := as_instant(str(entry.get("timestamp", "")))) is not None]
    return max(instants).isoformat() if instants else None


# Past this, a window anchored at session start is mostly somebody else's work — see `longest_idle`.
LONG_IDLE = timedelta(days=1)


def longest_idle(entries: Iterable[dict[str, Any]]) -> tuple[datetime, datetime] | None:
    """The widest stretch between two consecutive stamped entries: where a session was resumed.

    Every "since session start" window in this script assumes the session worked continuously from
    `started:` to now. A session resumed after days does not, and nothing said so. Measured
    2026-09-27, twice: a session resumed after 20 days had `filed` print ~190 store commits to find
    its own 3, and one resumed after 14 had `skills-state` prescribe a re-read on nine commits of
    which seven were another session's. Every row was correctly labelled; what the reader lacked
    was how old the window was. Printed rather than re-anchored, because a same-day session — the
    case every other measurement behind this skill came from — gains nothing from moving the anchor.
    """
    instants = sorted(
        moment for entry in entries if (moment := as_instant(str(entry.get("timestamp", "")))) is not None
    )
    pairs = list(itertools.pairwise(instants))
    return max(pairs, key=lambda pair: pair[1] - pair[0]) if pairs else None


def span_text(delta: timedelta) -> str:
    """`19d 23h`, `3h 12m`, `4m`, `20s` — the two largest units, which is all a reader compares."""
    seconds = int(delta.total_seconds())
    minutes = seconds // 60
    days, hours, mins = minutes // 1440, minutes // 60 % 24, minutes % 60
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {mins}m"
    return f"{mins}m" if mins else f"{seconds}s"


# Claude Code's shell tools. Both take their command line in `input.command`. A Windows setup that
# denies Bash runs every command through PowerShell, so reading Bash alone left a harvest there blind
# to its own session: no `boundary` call found, no store commit attributed, no inline script counted
# (measured 2026-11-30 on a Windows session that ran hundreds of PowerShell calls and no Bash).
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


def assistant_text(entries: Iterable[dict[str, Any]]) -> list[tuple[str, str]]:
    """Everything the agent put in front of the user — including an `AskUserQuestion`'s own text.

    A question's wording is a sentence the user reads and decides on, so a claim made there is as
    live as one in a message. Scanning only `text` blocks missed it, and the miss is the same shape
    as the answer-filter's: a user-facing population that is not the obvious entry type. Confirmed
    2026-09-02, by this function's own session — `claims` reported **0** green-gate assertions while
    two of the three questions it asked opened "Gate green, scan clean" and "gate green (393
    tests)", both of them decision prompts the user answered on that basis.
    """
    out: list[tuple[str, str]] = []
    for entry, block in iter_blocks(entries):
        stamp = str(entry.get("timestamp", ""))
        if entry.get("type") == "assistant" and block.get("type") == "text":
            text = str(block.get("text", "")).strip()
            if text:
                out.append((stamp, text))
        elif block.get("type") == "tool_use" and block.get("name") == "AskUserQuestion":
            payload = block.get("input")
            if isinstance(payload, dict):
                asked = " ".join(
                    str(q.get("question", "")) for q in payload.get("questions", []) if isinstance(q, dict)
                ).strip()
                if asked:
                    out.append((stamp, asked))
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
    ahead: list[dict[str, str]]
    fetch: str
    ref_age: str
    overlap: list[str]
    notes: list[str]


def repo_state(
    runner: Runner, repo: Path, since: str | None, do_fetch: bool, written: Sequence[Path] = ()
) -> RepoState:
    """Dirty tree, unpushed commits, and whether an unpushed one corrects something already pushed."""
    notes: list[str] = []
    branch = runner(["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"]).out.strip()
    dirty = runner(["git", "-C", str(repo), "status", "--porcelain"]).lines
    upstream, why = upstream_of(runner, repo)
    if why:
        notes.append(why)

    fetch_state = "not attempted"
    ref_age = ""
    if do_fetch and upstream:
        # Alone in its own call, with nothing after it, and its exit code read before anything
        # downstream is believed. A fetch that fails for want of an ssh agent leaves
        # `origin/<branch>` exactly where it was, so the ahead-count still prints a plausible number
        # computed against a stale ref — the wrong answer and the right one look identical.
        ran = runner(["git", "-C", str(repo), "fetch", upstream.split("/", 1)[0]])
        fetch_state = "ok" if ran.ok else f"FAILED ({ran.err.strip().splitlines()[-1:] or ran.code})"
        if not ran.ok:
            aged = runner(["git", "-C", str(repo), "log", "-1", "--format=%cr", upstream])
            ref_age = aged.out.strip()
            notes.append(f"ahead-count is against a ref last updated {ref_age or 'an unknown time ago'}")

    ahead: list[dict[str, str]] = []
    overlap: list[str] = []
    if upstream:
        log = runner(["git", "-C", str(repo), "log", f"{upstream}..HEAD", "--format=%h%x1f%an%x1f%cI%x1f%s"])
        if not log.ok:
            notes.append(f"git log {upstream}..HEAD exited {log.code}: {log.err.strip()}")
        for line in log.lines:
            parts = line.split("\x1f")
            if len(parts) == 4:
                ahead.append({"sha": parts[0], "author": parts[1], "when": parts[2], "subject": parts[3]})
        overlap = _correction_overlap(runner, repo, upstream, since, written)
    return RepoState(str(repo), branch, upstream, dirty, ahead, fetch_state, ref_age, overlap, notes)


def _correction_overlap(
    runner: Runner, repo: Path, upstream: str, since: str | None, written: Sequence[Path] = ()
) -> list[str]:
    """Paths that are both unpushed now and already published during this session.

    Not proof of a correction, but a short list to read and empty for most sessions. The case it
    catches: a session pushed a claim, learned it was false, committed the fix and never pushed — so
    the remote serves a justification known to be wrong while its correction sits in the ahead-count
    looking like ordinary tidying.

    **`written` is what keeps that from firing on other sessions' work, and without it the check is
    actively misleading on a shared repo.** `--since` on the upstream log means "authored recently",
    not "this session published it": in a store several sessions commit to, every one of their
    commits lands in `published`, so any later commit by anyone to the same file reads as this
    session correcting itself. Confirmed 2026-09-04 — a harvest pushed a 22-commit backlog it had
    not authored, and the next session's ordinary follow-up to one of those files was reported as a
    correction. A correction is only this session's if this session wrote the path, so intersect.

    **What `written` cannot reach, and why the printed line stops saying `CORRECTION?`.** The
    intersection is "touched before a push" and "touched after it", and that set holds every file a
    long session keeps working on — which on a long session is most of them. Confirmed 2026-09-04 on
    an `ingesta` harvest that flagged `AGENTS.md`, `tasks/seed_database.py` and
    `tests/unit/test_store.py`: all three were this session's own writes in its own repo, all three
    passed every filter here, and all three were wrong. Each later commit _added_ to what was
    published rather than correcting it — a new paragraph, appended incident recording, appended
    assertions. The remote was never serving anything false; it was serving less.

    Correction is a property of what changed inside the file, and no intersection of path sets can
    see it. So the check keeps its narrowing and gives up its claim: it reports commits on both
    sides of a push, which is exactly what it computes, and the reader decides. Reworded 2026-09-08
    rather than narrowed further, because a diff-shaped test (a later commit that only adds lines is
    not correcting) is a second mechanism for a line that is already a short list to read.
    """
    if not since:
        return []
    unpushed = set(runner(["git", "-C", str(repo), "log", f"{upstream}..HEAD", "--name-only", "--format="]).lines)
    published = set(
        runner(["git", "-C", str(repo), "log", upstream, f"--since={since}", "--name-only", "--format="]).lines
    )
    mine: set[str] = set()
    for path in written:
        try:
            mine.add(Path(path).resolve().relative_to(repo.resolve()).as_posix())
        except (ValueError, OSError):
            continue  # written outside this repo: another section's finding, not this one's
    return sorted(unpushed & published & mine)


# --------------------------------------------------------------------------------------------
# subcommand: boundary
# --------------------------------------------------------------------------------------------


def cmd_boundary(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    payload = {"boundary": now_iso()}
    if not args.json:
        print(payload["boundary"])
        print("# pass this to every later call as --boundary/--until: it separates the session's")
        print("# working commands from this harvest's own inspections, which are a different population")
    return payload


# --------------------------------------------------------------------------------------------
# subcommand: transcript
# --------------------------------------------------------------------------------------------


def cmd_transcript(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    transcript = resolve_transcript(args.session, args.job, args.expect, Path.cwd())
    payload = transcript.as_dict()
    idle = longest_idle(transcript.entries)
    payload["longest_idle"] = (
        None
        if idle is None
        else {
            "from": idle[0].isoformat(),
            "to": idle[1].isoformat(),
            "seconds": int((idle[1] - idle[0]).total_seconds()),
        }
    )
    if not args.json:
        print(f"transcript: {transcript.path}")
        print(f"resolved by: {transcript.how}")
        print(f"session id:  {transcript.session_id}")
        print(f"started:     {transcript.started}")
        if idle is not None:
            since, until = (moment.isoformat(timespec="seconds") for moment in idle)
            print(f"idle gap:    {span_text(idle[1] - idle[0])} at most, {since} → {until}")
            if idle[1] - idle[0] >= LONG_IDLE:
                print("note: this session was resumed after that gap, so every window anchored at `started:`")
                print("      (skills-state, filed, sweep) spans it — expect most of what moved there to be")
                print("      another session's, and read each row's attribution before its prescription")
        print(f"cwd:         {transcript.cwd}")
        print(f"entries:     {len(transcript.entries)}")
        for note in transcript.notes:
            print(f"note: {note}")
    return payload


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
    quiet = {"command", "notification", "handback"}
    real = [t for t in everything if t.kind not in quiet]

    counts = {
        "user": sum(1 for t in turns if t.kind == "user"),
        "mid_turn": sum(1 for t in queued if t.kind == "mid-turn"),
        "command_wrappers": sum(1 for t in turns if t.kind == "command"),
        "notifications": sum(1 for t in everything if t.kind == "notification"),
        "interrupts": sum(1 for t in everything if t.kind == "interrupt"),
        "handbacks": sum(1 for t in everything if t.kind == "handback"),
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
            f"# self-check: {queued_attachments} queued_command attachment(s) but no queue-operation "
            "entries — the transcript shape has changed; read the raw entries before trusting this"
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
        """Windows names the transcript directory with a lowercase drive letter, so compare folded."""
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


def worktree_main(checkout: Path) -> Path | None:
    """The checkout this one is a linked worktree of, or None when it is an ordinary one.

    Worth the one small read because it changes the remedy this subcommand offers, and changes it
    silently. In a linked worktree `.git` is a plain file holding `gitdir: <main>/.git/worktrees/
    <name>`; `find_checkout` resolves to the worktree, which is right — the source being edited is
    the one to diff against. What is not right is the push-then-re-install remedy underneath it:
    `skills add <owner>/<repo>` installs the remote's **default branch**, so from a worktree on a
    feature branch the push succeeds and installs nothing, and the verify step then compares an
    installed copy against a checkout that was never published.

    A submodule's `.git` is a file too, naming `…/.git/modules/…`, so the `worktrees` segment is
    what decides.
    """
    marker = checkout / ".git"
    if not marker.is_file():
        return None
    try:
        content = marker.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    if not content.startswith("gitdir:"):
        return None
    gitdir = Path(content.removeprefix("gitdir:").strip())
    if not gitdir.is_absolute():
        gitdir = (checkout / gitdir).resolve()
    if gitdir.parent.name != "worktrees":
        return None
    common = gitdir.parent.parent
    return common.parent if common.name == ".git" else common


def _same_file(left: Path, right: Path) -> bool:
    if not left.is_file() or not right.is_file():
        return False
    return left.read_bytes() == right.read_bytes()


# What a difference in each subdirectory actually costs. Printed per differing subdirectory rather
# than as one sentence covering both: a references-only difference was reported with the `scripts/`
# consequence attached ("an earlier call may have run the other copy"), which is a warning about
# something that cannot happen for an inert file. Confirmed 2026-09-02 on this skill's own output.
SUBDIR_CONSEQUENCE = {
    "scripts": "shelled out to, so an *earlier* call in this session may have run the other copy",
    "references": "read on demand and inert — nothing in this session ran from it",
}


def _subdir_diffs(installed: Path, checkout: Path) -> list[str]:
    """Which of `scripts/` and `references/` differ, reported apart from `SKILL.md`.

    They fail differently and only one of them can go stale in a session's context. `SKILL.md` is
    held in context, so a change there means re-read. `scripts/` is shelled out to, so the next call
    already runs the new code — but a call made *earlier* in the session ran the old one. And
    `references/` is read on demand and inert. A directory-scoped comparison cannot tell them apart,
    and fired the most expensive branch in the procedure on a references-only commit (2026-08-30).
    """
    differing: list[str] = []
    for sub in ("scripts", "references"):
        left, right = installed / sub, checkout / sub
        if not left.exists() and not right.exists():
            continue
        left_files = _tracked_files(left)
        right_files = _tracked_files(right)
        if left_files.keys() != right_files.keys() or any(
            left_files[rel].read_bytes() != right_files[rel].read_bytes() for rel in left_files.keys() & right_files
        ):
            differing.append(sub)
    return differing


def _tracked_files(root: Path) -> dict[str, Path]:
    """Every real file under `root`, keyed by its path relative to it.

    `__pycache__` is excluded, and that is not tidiness: the checkout accumulates one the moment a
    script is imported, the installed copy does not, and comparing them raw reported every skill's
    `scripts/` as differing — a false "the install is behind" on three skills at once, which is the
    exact reading this comparison exists to produce truthfully.
    """
    if not root.is_dir():
        return {}
    return {
        str(p.relative_to(root)): p
        for p in root.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    }


PRE_CHECK_COMMANDS = ("boundary", "transcript", "skills-state")


def _module_definitions(text: str) -> dict[str, str] | None:
    """Every module-level name and the source that defines it. None when the file will not parse.

    Assignments are included alongside functions because a pattern this script branches on is
    usually a module constant — a changed `GREEN_CLAIM_RE` changes what `claims` reports while every
    function around it is byte-identical.
    """
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    lines = text.splitlines()
    out: dict[str, str] = {}
    for node in tree.body:
        source = "\n".join(lines[node.lineno - 1 : node.end_lineno])
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            out[node.name] = source
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    out[target.id] = source
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            out[node.target.id] = source
    return out


def _reachable(name: str, defs: dict[str, str], seen: set[str] | None = None) -> set[str]:
    """`name` plus every module-level definition reachable from it, by name reference."""
    seen = set() if seen is None else seen
    if name in seen or name not in defs:
        return seen
    seen.add(name)
    try:
        tree = ast.parse(defs[name])
    except SyntaxError:
        return seen
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in defs:
            _reachable(node.id, defs, seen)
    return seen


def entry_points_differing(installed_script: Path, checkout_script: Path) -> list[str] | None:
    """Which subcommands of this script differ between the two copies. None when it cannot tell.

    `skills-state` answers the staleness question from inside the copy under test: on a stale
    install the three subcommands a harvest has already run — `boundary`, `transcript` and
    `skills-state` itself — came from the old code, and no ordering fixes that, because resolving
    the checkout is `skills-state`'s own job. So the exposure is reported rather than removed:
    naming the subcommands whose code actually differs turns "some of what you have already read may
    be stale" into a list, usually an empty one.

    Comparison is per definition rather than per file, because a `harvest.py` diff is nearly always
    somewhere else — observed 2026-09-07, six commits stale, every one of them in `sweep`, so all
    three pre-check answers were current and the run had no way to know it.

    None means the question was not answered — a file that would not parse or a subcommand that
    exists on neither side — and must never be read as "nothing differs".
    """
    try:
        left, right = installed_script.read_text("utf-8"), checkout_script.read_text("utf-8")
    except OSError:
        return None
    old, new = _module_definitions(left), _module_definitions(right)
    if old is None or new is None:
        return None
    differing: list[str] = []
    for command in sorted({n[4:].replace("_", "-") for n in {*old, *new} if n.startswith("cmd_")}):
        entry = f"cmd_{command.replace('-', '_')}"
        names = _reachable(entry, old) | _reachable(entry, new)
        if not names:
            return None
        if any(old.get(n) != new.get(n) for n in names):
            differing.append(command)
    return differing


def skill_state(
    runner: Runner,
    name: str,
    checkout: Path,
    installed_root: Path,
    since: str | None,
    *,
    baseline: str = "this session began",
) -> dict[str, Any]:
    source = checkout / "skills" / name
    installed = installed_root / name
    rel = f"skills/{name}"
    state: dict[str, Any] = {"skill": name, "installed": str(installed), "checkout": str(source)}

    if not source.is_dir():
        state["verdict"] = "no such skill in the checkout"
        return state
    if not installed.is_dir():
        state["verdict"] = "not installed — every path a rule names for other sessions is dead"
        return state

    same = _same_file(installed / "SKILL.md", source / "SKILL.md")
    dirty = runner(["git", "-C", str(checkout), "status", "--porcelain", "--", rel]).lines
    upstream, _ = upstream_of(runner, checkout)
    ahead = (
        runner(["git", "-C", str(checkout), "log", f"{upstream}..HEAD", "--oneline", "--", rel]).lines
        if upstream
        else []
    )
    last = runner(["git", "-C", str(checkout), "log", "-1", "--format=%cI", "--", f"{rel}/SKILL.md"]).out.strip()

    subdirs = _subdir_diffs(installed, source)
    state |= {
        "skill_md_identical": same,
        "subdirs_differing": subdirs,
        "checkout_dirty": dirty,
        "unpushed_commits": ahead,
        "skill_md_last_commit": last,
    }

    # What the verdict is about: the parts of the installed copy that decide what a run does.
    # `SKILL.md` is held in context and `scripts/` is executed; `references/` is read on demand and
    # inert, so a difference there changes no run and must not read as a stale install.
    #
    # Until 2026-09-05 this branched on `same` alone, so a skill whose script had changed while its
    # SKILL.md had not reported "installed copy matches the checkout" — with `subdirs_differing`
    # naming `scripts` in the same payload, computed one line above and never read. Found by running
    # this check right after fixing two bugs in THIS script: the installed copy did not contain the
    # function committed an hour earlier and the verdict said it matched. `scripts/` is the likelier
    # half to be stale, too, since SKILL.md changes when the procedure does while a script changes on
    # every fix — and this repo's convention pushes anything derivable out of the body and into a
    # script, so the share this check has to see keeps growing.
    stale_script = "scripts" in subdirs
    if same and not stale_script:
        state["verdict"] = (
            "installed copy matches the checkout"
            if not subdirs
            else "installed copy matches, except references/ — read on demand and inert, so nothing to do"
        )
        return _with_move_check(state, runner, checkout, rel, since, baseline)

    # The three causes of a difference, which the diff alone cannot tell apart. Confirmed both ways
    # a day apart in 2026-08-30/29: the same non-empty diff meant "re-install" on a clean, level
    # checkout and "another session is mid-restructure, touch nothing" on a dirty one.
    what = "SKILL.md and scripts/" if stale_script and not same else "scripts/" if stale_script else "SKILL.md"
    if dirty:
        touched = any(x.endswith("SKILL.md") for x in dirty)
        whose = "SKILL.md itself is uncommitted" if touched else "elsewhere in the skill"
        state["verdict"] = (
            f"checkout DIRTY ({whose}) — work in progress; a re-install cannot deliver it, so report and move on"
        )
    elif ahead:
        state["verdict"] = (
            f"unpushed skill work ({len(ahead)} commit(s)) — the installer clones from the remote, so "
            "a re-install reinstalls the same stale copy; the push belongs to whoever authored them"
        )
    else:
        state["verdict"] = f"install is stale ({what}) against a clean, pushed checkout — a re-install is the remedy"
    if stale_script:
        # Said separately because the remedy differs: a stale SKILL.md can be re-read from whichever
        # side is ahead, and a stale script cannot — the run executes it.
        state["verdict"] += "; the stale part includes scripts/, which this session EXECUTES rather than reads"
        _note_own_staleness(state, installed, source)
    return _with_move_check(state, runner, checkout, rel, since, baseline)


def _note_own_staleness(state: dict[str, Any], installed: Path, source: Path) -> None:
    """When the stale script is the one running, say which of its subcommands that actually affects.

    Only fires when this process was launched from the installed copy being judged: a harvest that
    already runs `harvest.py` from the checkout is using current code and has nothing to re-run.
    """
    running = Path(__file__).resolve()
    if not running.is_relative_to(installed.resolve()):
        return
    differing = entry_points_differing(running, source / "scripts" / running.name)
    state["entry_points_differing"] = differing
    if differing is None:
        state["verdict"] += (
            "; this script IS the stale copy and the two could not be compared — re-run "
            f"{', '.join(PRE_CHECK_COMMANDS)} from the checkout before trusting their answers"
        )
        return
    already_run = [c for c in PRE_CHECK_COMMANDS if c in differing]
    if already_run:
        state["verdict"] += (
            f"; this script IS the stale copy and {', '.join(already_run)} differ — those answers came "
            "from the old code, so re-run them from the checkout"
        )
    else:
        state["verdict"] += (
            f"; this script IS the stale copy, but none of {', '.join(PRE_CHECK_COMMANDS)} differ, so the "
            "answers already collected match what the checkout would have given"
        )
    if differing:
        state["verdict"] += f" (differing: {', '.join(differing)})"


# What a part of a skill having moved under a session means, in the order a reader should meet them.
# The same three fates as `SUBDIR_CONSEQUENCE`, told as history rather than as an install difference.
MOVE_CONSEQUENCE = {
    "SKILL.md": "re-read it from whichever side is ahead",
    "scripts/": "a call made earlier in this session ran it as it was then, so read the diff before trusting it",
    "references/": "read on demand, so only a page this session already opened is out of date",
}


def _with_move_check(
    state: dict[str, Any],
    runner: Runner,
    checkout: Path,
    rel: str,
    since: str | None,
    baseline: str = "this session began",
) -> dict[str, Any]:
    """The moved-after-the-baseline note, appended to whatever verdict was reached.

    Split out when the verdict grew an early return, so the note cannot be reached by one branch and
    missed by another — which is the shape of the defect the early return exists to fix.

    **`baseline` is per skill, because session start is the wrong instant for the skill doing the
    asking.** Confirmed 2026-09-07, session `9164dacd`: the harvest was invoked in the session's last
    minutes, so `session-harvest`'s own body entered context *after* the three commits the check
    reported, and the warning said the held copy might be superseded when it was the newest text on
    the machine. Session start is right for a skill the session leaned on throughout and wrong for
    the one loaded last by construction — which is every harvest, on itself, in the step whose whole
    purpose is deciding whether to trust its own instructions.

    **A move is any commit under the skill, and the note says which part moved.** Until 2026-09-13
    the trigger was the last commit touching `SKILL.md` and the note always named `SKILL.md`, so a
    change to `scripts/` alone — the code a session executes, and the likelier half to change —
    was never reported at all. Confirmed the day it was fixed: `session-bash-audit` had two commits
    since session start, to `scripts/` and `references/`, and reported no move. Each part now gets
    its own clause and remedy (`MOVE_CONSEQUENCE`), which needs no knowledge of what the session
    used: the remedy is stated for the part, and the reader knows whether they held it.
    """
    if not since:
        return state
    state["move_baseline"] = {"instant": since, "is": baseline}
    log = ["log", f"--since={since}", "--name-only", "--format=%x1e%h %an %s", "--", rel]
    ran = runner(["git", "-C", str(checkout), *log])
    if not ran.ok:
        # A failed log read as an empty one says "nothing moved", the one wrong answer that
        # prompts nobody.
        state["moved_since_session_start"] = None
        state["verdict"] += f"; could not read what moved after {baseline}: {ran.err.strip() or ran.code}"
        return state
    moves = _parsed_moves(ran.out, rel)
    state["moved_since_session_start"] = bool(moves)
    if not moves:
        return state
    state["moves_since_session_start"] = [
        f"{line} ({', '.join(sorted(parts))})" if parts else line for line, parts in moves
    ]
    counts = Counter(part for _, parts in moves for part in parts)
    unpushed = [line.split()[0] for line in state.get("unpushed_commits") or [] if line.strip()]

    def is_unpushed(header: str) -> bool:
        sha = header.split(maxsplit=1)[0]
        return any(sha.startswith(other) or other.startswith(sha) for other in unpushed)

    held_back = Counter(part for line, parts in moves if is_unpushed(line) for part in parts)
    order = [*MOVE_CONSEQUENCE, *sorted(set(counts) - set(MOVE_CONSEQUENCE))]
    clauses = [
        f"{part} moved after {baseline} ({counts[part]} commit(s)) — "
        + _move_remedy(part, counts[part], held_back[part])
        for part in order
        if counts[part]
    ]
    unlisted = sum(1 for _, parts in moves if not parts)
    if unlisted:
        clauses.append(f"{unlisted} commit(s) after {baseline} whose files git did not list — read them")
    # Every remedy exists for *another* session's commit landing under this one's feet. When every
    # move is this run's own, the context holding the newest text is not stale and the expensive
    # branch fires on the case it was never about (confirmed 2026-09-02, four skills, all four moved
    # by the session's own commits).
    exemption = " — none of it applies if every one of those commits is this session's own"
    state["verdict"] += "; " + "; ".join(clauses) + exemption
    if counts["SKILL.md"] and state.get("skill_md_identical"):
        _note_help_probe(state)
    return state


def _move_remedy(part: str, moved: int, unpushed: int) -> str:
    """What a part having moved means, narrowed when none of those commits can have reached the install.

    **An unpushed commit is in no install, because the installer clones from the remote.** So when
    every commit that moved `scripts/` is unpushed, a call to the installed copy ran unchanged code,
    and only a call to the checkout's own copy can have run something that later moved. Confirmed
    2026-09-28: an invoke-stubs harvest was told "a call made earlier in this session ran it as it
    was then, so read the diff" for two `plan-conveyor` commits the same row listed as unpushed —
    every call that session made went to the installed copy, untouched for hours. Which copy the
    calls used is the reader's knowledge, not this check's, so both readings are stated.
    """
    remedy = MOVE_CONSEQUENCE.get(part, "no run loads it")
    if part != "scripts/" or not unpushed or unpushed < moved:
        return remedy
    return (
        "all unpushed, so no install carries them: a call to the installed copy ran unchanged code; "
        "only a call to the checkout's own scripts/ ran something that later moved, so read the diff then"
    )


def _note_help_probe(state: dict[str, Any]) -> None:
    """The cheaper first probe for the one case where diffing `SKILL.md` cannot work.

    SKILL.md moved after the skill was loaded and install and checkout now agree, so a re-install ran
    mid-session and the copy held in context is on neither side of any diff. The step prescribes the
    full re-read there. For a skill whose commands are a script, `--help` on the subcommands the
    session actually called answers the narrower question — did those calls mean what was assumed,
    and is there a better one now — in a few lines. Confirmed 2026-09-26 on `plan-conveyor`, ten commits
    behind a held copy of ~700 lines: two `--help` calls showed `commit -m` unchanged and two new
    surfaces (`--body`, `push`). It says nothing about prose, so the re-read stays the fallback.

    Which subcommands were called needs the transcript, which this check does not read; the hint
    names the script and leaves that choice to the reader, who knows.
    """
    scripts = sorted((Path(state["installed"]) / "scripts").glob("*.py"))
    if not scripts:
        return
    probes = ", ".join(f"python3 {script} <subcommand> --help" for script in scripts)
    state["verdict"] += (
        "; the held SKILL.md is on neither side of that diff, so probe first — "
        f"{probes} for each subcommand this session called — and re-read SKILL.md only if the session "
        "leaned on its prose or the probe shows an interface moved under a call already made"
    )


def _parsed_moves(log: str, rel: str) -> list[tuple[str, frozenset[str]]]:
    """Each moved commit's header, with the parts of the skill it touched: `SKILL.md`, `scripts/`.

    **The list used to be flattened to the skill, and the half that mattered was the quiet one.**
    Confirmed 2026-09-13 in a `power-user-linux-setup` harvest: `plan-conveyor` showed seven commits
    under a line naming `SKILL.md` and its remedy, re-read it, while that session had never loaded
    `plan-conveyor`' `SKILL.md` and had run `plans.py` eight times. Four of the seven touched `scripts/`,
    which is the code an earlier call may have run in its old form, and finding that out took a
    hand-written `git log --name-only` against another repo. The verdict already compares install
    and checkout per subdirectory; only this history was not split.

    Annotated rather than split into lists, so a skill that moved a lot is still seen whole and the
    subset is findable in it.
    """
    moves: list[tuple[str, frozenset[str]]] = []
    prefix = f"{rel}/"
    for chunk in log.split(COMMIT_RECORD):
        lines = [line.strip() for line in chunk.splitlines() if line.strip()]
        if not lines:
            continue
        parts = {
            inside[0] if len(inside) == 1 else f"{inside[0]}/"
            for inside in (path.removeprefix(prefix).split("/") for path in lines[1:])
        }
        moves.append((lines[0], frozenset(parts)))
    return moves


def cmd_skills_state(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    checkout = find_checkout(args.checkout)
    # `--skill` ADDS to the defaults rather than replacing them, because the skill whose staleness
    # matters most is this one, and naming any other must not be what drops it. Confirmed
    # 2026-09-05: a harvest passed `--skill plan-conveyor --skill invoke-task-conventions-taudelta`, got two
    # clean rows, and only a second call naming session-harvest found that its SKILL.md had moved
    # after session start with two unpushed commits — the finding step 0 exists for. `--all` is the
    # replace-everything case and stays one.
    names = list(DEFAULT_SKILLS) + [s for s in (args.skill or []) if s not in DEFAULT_SKILLS]
    changed = _skills_written(args, checkout)
    names += [s for s in changed if s not in names]
    source = checkout / "skills"
    held = sorted(p.name for p in source.iterdir() if p.is_dir()) if source.is_dir() else []
    # `DEFAULT_SKILLS` is this skill's own family, and in a checkout that holds none of them the
    # default is three "no such skill in the checkout" rows and no measurement — which is what a
    # reader running this against their own skills repo sees on their first call. The defaults exist
    # so naming another skill cannot drop this one (see above); where this one is not there to drop,
    # there is nothing for them to protect, so the checkout's own skills are the answer. Said out
    # loud rather than swapped silently: a scope that changes without a line is the shape this
    # script's own step 0 is about.
    note = ""
    if not args.all and held and not any(name in held for name in DEFAULT_SKILLS):
        names, note = held, f"none of {', '.join(DEFAULT_SKILLS)} are in this checkout — reporting its own {len(held)}"
    if args.all:
        names = held
    installed_root = Path(args.installed).expanduser() if args.installed else INSTALLED_SKILLS
    since, since_from = _resolve_since(args)
    loads = _skill_load_instants(args)
    states = [
        skill_state(
            runner,
            name,
            checkout,
            installed_root,
            loads.get(name, since),
            baseline=("this skill entered context" if name in loads else "this session began"),
        )
        for name in names
    ]
    main = worktree_main(checkout)
    plans_py = find_plans_py(checkout)
    # The command step 6 runs to file a skill fix from any other repo. Printed here, with the
    # detected checkout in it, so no skill body has to name where the author keeps the source.
    filing = f"python3 {plans_py} new <topic> --for {main or checkout}" if plans_py else None
    payload = {
        "checkout": str(checkout),
        "worktree_of": str(main) if main else None,
        "installed_root": str(installed_root),
        "file_a_fix": filing,
        "scope_note": note,
        "changed_this_session": changed,
        "since": since,
        "since_from": since_from,
        "skills": states,
    }
    if not args.json:
        _print_skills_state(payload, bool(since))
    return payload


def _skills_written(args: argparse.Namespace, checkout: Path) -> list[str]:
    """The skills in `checkout` this session wrote to, which the default set otherwise omits.

    The default set is the skills a harvest leans on, and the skills a session *changed* are the
    ones most likely to be stale-installed — changing a source is exactly what puts an install
    behind. Confirmed 2026-09-12: a session created one skill and scripted another, the defaults all
    came back current, and naming the two by hand found one four commits stale against a pushed
    checkout. `SKILL.md`'s escape hatch said to add what the run *used*, which is not the same set.

    Read from the edit tools' write paths, like every transcript-derived check here, so a skill
    changed through a shell command — `git mv`, a script — is not seen; the printed line says so.
    """
    try:
        entries = resolve_transcript(args.session, args.job, args.expect, Path.cwd()).entries
    except HarvestError:
        return []
    root = (checkout / "skills").resolve()
    found: dict[str, None] = {}
    for path in written_paths(entries):
        try:
            rel = path.resolve().relative_to(root)
        except (ValueError, OSError):
            continue
        if len(rel.parts) > 1:
            found[rel.parts[0]] = None
    return list(found)


def _resolve_since(args: argparse.Namespace) -> tuple[str | None, str]:
    """The instant this session began, resolved the way every other subcommand resolves its session.

    **`--since` was a placeholder with no stated source, and that is what made guessing it the
    natural move.** The value exists — `transcript` prints it as `started:` — but step 0's command
    block never said to take it from there, and the two commands are independent, so a session
    batching its tool calls has to supply `--since` before `transcript` has answered.

    Six instances by 2026-09-08, and they err in both directions. Too early widens the window, so
    commits predating the session are reported as having moved under it and the verdict prescribes a
    re-read the evidence does not support — the most expensive step in the procedure, fired on the
    case the skill warns it should not fire on. Too late narrows it and a genuinely superseding
    commit lands outside, which is the failure the whole branch exists to catch, failing closed
    behind a clean report. One harvest guessed ninety minutes early and got the right verdict
    anyway, which is how a placeholder survives: the wrong input produced the right answer.

    The flag stays as an override for a harness that exports no id, and for auditing a window that
    is not this session's — the same shape `--session` already has.

    **A supplied value earlier than the resolved session start is reported, never rejected.** The
    plan that asked this called such a value always a mistake, since no session began before it
    began — but that premise contradicts the flag's own second purpose: auditing a wider window is
    exactly what an earlier instant is for, and refusing it would remove the capability to fix a
    typo. What the note catches is the case the six instances actually were: a guess, which is
    silently indistinguishable from a deliberate audit until the value and the real start are
    printed side by side.
    """
    if args.since:
        return args.since, _supplied_note(args)
    try:
        transcript = resolve_transcript(args.session, args.job, args.expect, Path.cwd())
    except HarvestError:
        # No transcript is the reader's ordinary case, not an error here: the comparison still runs
        # and only the moved-since-start half goes unanswered. Saying so beats reporting nothing
        # moved, which is what a silent `None` would have looked like.
        return None, "no session resolved — 'moved since start' unavailable"
    return transcript.started, f"transcript start ({transcript.path.stem[:8]})"


def _skill_load_instants(args: argparse.Namespace) -> dict[str, str]:
    """When each skill's body entered context, from this session's own `Skill` tool calls.

    The instant that matters for "did this move under me" is when the text was **read**, not when
    the session began, and for a skill invoked late those differ by hours. A harvest is loaded last
    by construction, so session start gives it a false positive on itself every time — in the step
    whose whole purpose is deciding whether to trust its own instructions.

    An explicit `--since` still wins: it is the override, and overriding the baseline for every row
    is a legitimate thing to want. A skill with no load entry — never invoked this session, or a
    harness that records invocations differently — falls back to session start and the report says
    which of the two each row used, because a baseline that changes silently is the defect one level
    up from the one this fixes.
    """
    if args.since:
        return {}
    try:
        entries = resolve_transcript(args.session, args.job, args.expect, Path.cwd()).entries
    except HarvestError:
        return {}
    loads: dict[str, str] = {}

    def record(name: str, stamp: str) -> None:
        # The earliest load is the one to keep: a skill re-invoked later was already in context.
        if name and stamp and name not in loads:
            loads[name] = stamp

    for entry, block in iter_blocks(entries):
        if block.get("type") == "tool_use" and block.get("name") == "Skill":
            payload = block.get("input")
            name = str(payload.get("skill", "")) if isinstance(payload, dict) else ""
            record(name, str(entry.get("timestamp", "")))
    for entry in entries:
        # A user-typed `/<skill>` is not a `Skill` tool call — the harness records it as a
        # `<command-name>` inside a *user* message — so reading tool calls alone misses the
        # invocation path this skill's own description calls the one to rely on. Confirmed
        # 2026-09-08 on the first real `/session-harvest` run after the load-instant check landed:
        # it fell back to session start and produced exactly the eleven-commit false positive the
        # check exists to remove.
        content = entry.get("message", {}).get("content") if isinstance(entry.get("message"), dict) else None
        if entry.get("type") == "user" and isinstance(content, str):
            for match in COMMAND_NAME_RE.finditer(content):
                record(match.group(1), str(entry.get("timestamp", "")))
    return loads


def _supplied_note(args: argparse.Namespace) -> str:
    """`supplied`, plus how it sits against this session's real start when one can be resolved."""
    try:
        started = resolve_transcript(args.session, args.job, args.expect, Path.cwd()).started
    except HarvestError:
        return "supplied — no session to compare it against"
    given, real = as_instant(args.since), as_instant(started or "")
    if given is None or real is None:
        return "supplied"
    minutes = round((given - real).total_seconds() / 60)
    if minutes == 0:
        return f"supplied — this session's own start, {started}"
    where = "before" if minutes < 0 else "after"
    wider = "wider" if minutes < 0 else "narrower"
    return f"supplied — {abs(minutes)} min {where} this session's start of {started}, so the window is {wider}"


def _print_skills_scope(payload: dict[str, Any]) -> None:
    """The header: where the comparison ran, and which skills it covers and why."""
    print(f"checkout: {payload['checkout']}\ninstalled: {payload['installed_root']}")
    if payload["worktree_of"]:
        print(f"worktree: a linked worktree of {payload['worktree_of']}")
        print("  the installer clones the remote's DEFAULT branch, so a push from here installs")
        print("  nothing until this branch is merged — offer that, not a re-install")
    if payload["file_a_fix"]:
        print(f"file a fix from another repo: {payload['file_a_fix']}")
    if payload.get("scope_note"):
        print(f"scope: {payload['scope_note']}")
    if payload.get("changed_this_session"):
        print(f"changed this session: {', '.join(payload['changed_this_session'])}  (added to the set)")
        print("  from edit-tool writes only — a skill changed by a shell command is not seen; add it with --skill")


def _print_skills_state(payload: dict[str, Any], since_given: bool) -> None:
    _print_skills_scope(payload)
    # The value used, always — the specific harm was never the wrong window but that a wrong one was
    # indistinguishable from a right one in the output, so nothing prompted a second look. An
    # operator overriding the default can still override it wrongly.
    if since_given:
        print(f"since: {payload.get('since')}  ({payload.get('since_from')})")
    else:
        print(f"since: unresolved — {payload.get('since_from')}")
    for state in payload["skills"]:
        print(f"\n== {state['skill']} ==")
        print(f"  {state['verdict']}")
        for sub in state.get("subdirs_differing", []):
            print(f"  also differing: {sub}/ — {SUBDIR_CONSEQUENCE[sub]}")
        for line in state.get("checkout_dirty", [])[:10]:
            print(f"  dirty: {line}")
        for line in state.get("unpushed_commits", []):
            print(f"  unpushed: {line}")
        for line in state.get("moves_since_session_start", []):
            print(f"  moved since start: {line}")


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


def started_after(etimes: int, cutoff: str | None) -> bool | None:
    """Whether a process began after a moment. Its age is the only start time the table carries.

    The comparison that separates "my leftover" from "somebody else's process": a listener that
    started after the harvested session's last transcript entry cannot be that session's, whatever
    else it looks like. Confirmed 2026-09-05 — an `http.server` whose start was 36 minutes after the
    session's last activity was nearly reported as that session's own litter.
    """
    moment = as_instant(cutoff) if cutoff else None
    if moment is None:
        return None
    return datetime.now(UTC) - timedelta(seconds=etimes) > moment


def is_harness(args: str) -> bool:
    """Whether a command line is the harness itself, judged by the executable, not by the line.

    A substring match on the whole line was the rule until 2026-09-27, and the first ancestor it
    matched was the Bash tool's own wrapper — `zsh -c source ~/.claude/shell-snapshots/…` — so the
    sweep attributed "this session's children" to the call running it and printed 0, while a poll
    loop parented to the real harness went unattributed. The executable is `claude`, or a path
    through `claude/versions/`, or a JS runtime whose script is Claude Code's.
    """
    stripped = args.strip()
    if stripped.startswith('"'):  # Windows quotes an executable path that contains a space
        first = stripped[1:].split('"', 1)[0]
    else:
        first = stripped.split(maxsplit=1)[0] if stripped else ""
    if "claude" in first.lower():
        return True
    runtime = PureWindowsPath(first).name.lower().removesuffix(".exe")
    return runtime in {"node", "bun"} and "claude" in args.lower()


def processes(
    runner: Runner, table: dict[int, Process] | None = None, last_activity: str | None = None
) -> dict[str, Any]:
    """Survivors of the turn that spawned them, plus everything holding a listening socket.

    Two populations, deliberately: descendants of this session's own harness process (the
    backgrounded poll nobody killed — confirmed 2026-08-28, four CI-poll loops 36 hours old whose
    exit condition could never be true), and anything machine-wide that looks like a watcher or a
    server. The second drops "this session started" on purpose: the harder case is a process this
    session *reused* because the port answered, whose own session ended without ever harvesting it.

    Matching is done on `ps` output rather than with `pgrep -f`, whose full-cmdline match hits the
    harness's own `zsh -c … eval` wrapper and reports it as a real process.
    """
    table = process_table(runner) if table is None else table
    # An empty table means the listing did not run — it cannot omit the process reading it.
    # Reporting zero survivors there would be the "clean bill of health from a tool that never ran"
    # this sweep exists to prevent.
    if not table:
        what = "Get-CimInstance Win32_Process" if WINDOWS else "`ps -eo`"
        return {"available": False, "why": f"no process listing — {what} produced nothing here"}
    mine = os.getpid()
    my_group = table[mine].pgid if mine in table else -1
    # Stop on a pid already walked, not on a depth cap: a stale ppid can point back into the chain
    # — PID reuse makes that reachable on any platform — and without this the walk appends until the
    # machine runs out of memory. Confirmed 2026-09-10 on a Windows CI runner: MemoryError here, so
    # the sweep printed no JSON at all and the failure surfaced downstream as an unrelated "Expecting
    # value: line 1 column 1" from the asserter reading its stdout. The descendant walk below caps at
    # a depth of 12 instead, which is right there and wrong here — `harness` is found by searching
    # this chain, so truncating it would silently stop recognising a harness that sits deeper.
    chain: list[int] = []
    seen: set[int] = set()
    cursor = mine
    while cursor in table and cursor > 1 and cursor not in seen:
        seen.add(cursor)
        chain.append(cursor)
        cursor = table[cursor].ppid
    harness = next((pid for pid in chain if is_harness(table[pid].args)), None)

    def row(pid: int, proc: Process, **extra: Any) -> dict[str, Any]:
        return {
            "pid": pid,
            "stat": proc.stat,
            "etimes": proc.etimes,
            "args": proc.args[:200],
            **parentage(table, proc),
            "started_after_last_activity": started_after(proc.etimes, last_activity),
            **extra,
        }

    # This call's own pipeline is not a survivor. Excluded by process group rather than by age: the
    # `ps` reading the table and whatever is filtering its output both show up as children of the
    # harness with an age of zero, and reporting them as "processes this session left running" is
    # the sweep measuring itself.
    descendants: list[dict[str, Any]] = []
    if harness is not None:
        for pid, proc in table.items():
            if pid in chain or pid == harness or proc.pgid == my_group:
                continue
            walker, depth = proc.ppid, 0
            while walker in table and depth < 12:
                if walker == harness:
                    descendants.append(row(pid, proc))
                    break
                walker, depth = table[walker].ppid, depth + 1

    interesting = [
        row(pid, proc, kind="server" if SERVER_RE.search(proc.args) else "watcher")
        for pid, proc in table.items()
        if (WATCHER_RE.search(proc.args) or SERVER_RE.search(proc.args)) and pid not in chain and proc.pgid != my_group
    ]
    return {
        "available": True,
        "harness_pid": harness,
        "session_children": sorted(descendants, key=lambda d: -int(d["etimes"])),
        "watchers_and_servers": sorted(interesting, key=lambda d: -int(d["etimes"])),
    }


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


def sockets(
    runner: Runner, table: dict[int, Process] | None = None, last_activity: str | None = None
) -> dict[str, Any]:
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
                held["started_after_last_activity"] = started_after(proc.etimes, last_activity)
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


def _docker_instant(row: str) -> datetime | None:
    """`2026-09-01 12:33:44 +0300 EEST` — docker's own `CreatedAt`, which no ISO parser takes."""
    parts = row.rsplit("\t", maxsplit=1)[-1].split()
    if len(parts) < 3:
        return None
    return as_instant(f"{parts[0]}T{parts[1]}{parts[2]}")


DOCKER_CALL_RE = re.compile(r"(?:^|[|;&]|\bsudo(?:\s+-A)?\s+)\s*docker\b", re.MULTILINE)
QUOTED_SPAN_RE = re.compile(r"'[^']*'|\"[^\"]*\"")


def bare_commands(entries: Iterable[dict[str, Any]]) -> list[str]:
    """This session's Bash commands with quoted spans blanked — the input every attribution reads.

    **A quoted span is where a name appears without being used**, and blanking it is not a detail:
    `rg "docker"` searches for the word, `git commit -m "absorbed <file>"` names a file in a
    sentence, `--expect "library.py add"` quotes a command it is looking for. Skipping this was a
    false positive on the very first live run of the docker check, 2026-09-06 — `rg -n "def
    sweep|docker|listener" harvest.py` matched, because an alternation inside a quoted search
    pattern is a pipe followed by the word, which is command position by every rule a regex knows.

    Searching for a name is the single most likely way it appears in a session that never ran it,
    which is exactly the session these checks exist to protect. Shared rather than repeated so the
    next check cannot be written without it.
    """
    return [QUOTED_SPAN_RE.sub(" ", command) for _, command in bash_calls(entries)]


def invoked_docker(entries: Iterable[dict[str, Any]]) -> bool:
    """Whether the session ran `docker` at all — the cross-check that turns a timestamp into an
    attribution.

    Matched at command position, so a `rg docker` or a sentence naming it is not an invocation.
    A form this misses (an env-assignment prefix, a wrapper script) costs an image reported as
    unattributed, which is the direction that cannot make a false claim.
    """
    return any(DOCKER_CALL_RE.search(command) for command in bare_commands(entries))


def entry_needles(name: str) -> tuple[str, ...]:
    """The spellings a transcript would name one research-library entry by.

    `github.com--seddonym--import-linter` is reached two ways in practice, and only one of them is
    the directory name. A session that *reads* an entry names the directory — an `rg` over the
    clone, `library.py update <entry>`. A session that *adds* one names a URL, and the entry's own
    name is derived from it afterwards, so `<owner>/<repo>` is what sits in argv and the directory
    name appears nowhere.

    Matching the directory name alone therefore attributes every entry a session read and none it
    added, which is exactly backwards: an add is the event worth attributing, and a read leaves the
    mtime alone anyway.
    """
    parts = name.split("--")
    return (name, "/".join(parts[1:])) if len(parts) >= 3 else (name,)


def attributable_entries(changed: Sequence[str], entries: Sequence[dict[str, Any]]) -> list[str]:
    """Which of the changed library entries this session can be *shown* to have touched.

    An mtime inside the session window is not an attribution. The library is refreshed wholesale by
    `library.py update` and cloned into by any parallel session, so the window catches the machine's
    work and the report presents it as this session's.

    Confirmed 2026-09-07: a sweep reported **30 entries** as changed — `cpython`, `node`, `ansible`,
    `git`, and a whole dotfile-manager cluster that was visibly another session's research topic.
    **Five were this session's**, and its own transcript said which: it ran `library.py add` exactly
    five times, for a coupling-tool survey. A harvest reading that output would have reported
    touching thirty reference clones, which is specific, plausible, and wrong in the direction
    nobody re-checks.

    **It under-attributes when a script does the work, and the session that wrote this check is the
    example.** 2026-09-08: a retrofit re-cloned seven entries from a `retrofit.py` holding the names
    in a list, so argv named two of the seven and the other five came back unattributed — this
    session's own work, filed under "something else". That is the conservative direction and it is
    the intended one, since the alternative is claiming a refresher's work; but it is the same blind
    spot the outside-any-repo check has, one door along, and the report has to say so rather than
    let a low count read as a small session. The seam is `SUBPROCESS_SEAM`, shared with the checks
    that print it; the three instances that made it a convention rather than a footnote are in
    `references/rationale.md`, "What the step-5 checks owed a reader".

    **A read names an entry and cannot have moved its mtime**, so a read-only command is not
    evidence (`read_only_call`). An `rg` over a clone a refresher updated in the same window was the
    plans store's command-door over-claim — a session credited with a commit it had only looked at —
    arriving one store along; not observed here, but the mechanism was identical.
    """
    commands = [QUOTED_SPAN_RE.sub(" ", command) for _, command in bash_calls(entries) if not read_only_call(command)]
    haystack = [*commands, *(str(path) for path in written_paths(entries))]
    return [
        item
        for item in changed
        if any(needle in text for needle in entry_needles(Path(item).name) for text in haystack)
    ]


def disk(runner: Runner, since: str | None, ran_docker: bool | None = None) -> dict[str, Any]:
    """Container images, build caches and interpreters — gigabytes no repository can see.

    Reported with sizes so the user can approve a removal line; never removed here. The build cache
    is shared with every other project on the machine, and an image another session is about to
    reuse costs a rebuild.

    **A timestamp inside the session window is not an attribution on a machine running parallel
    sessions.** Confirmed 2026-09-06: a sweep called twenty images — 2.4 GB — "new this session" for
    a session whose 183 Bash calls contained no `docker` at all; they were a parallel session's
    container-testing work. The report then proposes removing them, and the reason it gives for not
    deleting unasked is precisely that another session may be about to reuse one. So `ran_docker`
    decides which heading the rows land under, and rows that cannot be attributed are still
    reported: the sizes are worth seeing whoever made them.
    """
    out: dict[str, Any] = {}
    if shutil.which("docker"):
        df = runner(["docker", "system", "df"])
        out["docker_system_df"] = df.lines if df.ok else [f"docker system df exited {df.code}"]
        images = runner(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}\t{{.Size}}\t{{.CreatedAt}}"])
        rows = images.lines if images.ok else []
        out["images"] = rows[:40]
        cutoff = as_instant(since) if since else None
        if cutoff:
            out["images_in_window"] = [
                row for row in rows if (created := _docker_instant(row)) is not None and created > cutoff
            ]
            out["images_attribution"] = (
                "this session ran docker"
                if ran_docker
                else "no docker command in this session's transcript"
                if ran_docker is False
                else "no transcript to check this session's commands against"
            )
    else:
        out["docker"] = "not installed"
    if shutil.which("uv"):
        pythons = runner(["uv", "python", "list", "--only-installed"])
        out["uv_pythons"] = pythons.lines if pythons.ok else []
    return out


def store_state(
    runner: Runner, name: str, path: Path, since: str | None, entries: Sequence[dict[str, Any]] = ()
) -> dict[str, Any]:
    """A store outside every working tree. Two of them fail differently, so both are checked.

    The plans store is a git repository, so its failure is an *uncommitted* plan: not a commit, so
    no ahead-count anywhere sees it, and nothing walks to a directory outside every working tree.
    The research library is not version-controlled at all, so its failure is a half-finished entry —
    a clone without its metadata file, or one that failed partway.

    `entries` is this session's transcript, and it is what keeps the library half from reading a
    time window as an attribution — the same defect the disk section's image rows had, fixed the
    same way. Without a transcript the rows are still reported and no claim is made about whose
    they are.
    """
    if not path.is_dir():
        return {"store": name, "path": str(path), "present": False}
    state: dict[str, Any] = {"store": name, "path": str(path), "present": True}
    if (path / ".git").exists():
        state["dirty"] = runner(["git", "-C", str(path), "status", "--porcelain"]).lines
        upstream, why = upstream_of(runner, path)
        state["upstream"] = upstream
        if upstream:
            state["unpushed"] = runner(["git", "-C", str(path), "log", f"{upstream}..HEAD", "--format=%h %an %s"]).lines
        else:
            state["note"] = why + " (the sensitive tier deliberately has no remote)"
    else:
        cutoff = as_instant(since) if since else None
        library = _library_entries(path)
        # `as_posix()`, matching `entries_without_provenance` below rather than the `str()` this line
        # used to carry. On Windows `str()` yields `repos\github.com--a--b`, so the two lists in one
        # payload disagreed about their own separator — and no test covered this key until the
        # attribution split added one, which is how a Windows CI leg caught it on the first push.
        changed = [
            item.relative_to(path).as_posix()
            for item in library
            if cutoff is not None and datetime.fromtimestamp(item.stat().st_mtime, UTC) > cutoff
        ]
        attributed = attributable_entries(changed, entries) if entries else []
        state["changed_by_this_session"] = attributed
        # Kept as a list in the payload and printed as a bare count: a refresher moving every mtime
        # is the store working as designed, so twenty-five names are noise, while a reader who wants
        # to check the split should not have to re-derive it.
        state["changed_by_something_else"] = [item for item in changed if item not in set(attributed)]
        state["changed_attribution"] = (
            f"{len(attributed)} of {len(changed)} named in this session's own commands"
            if entries
            else "no transcript to check this session's commands against"
        )
        # A half-finished entry is this store's characteristic failure: a clone without its
        # provenance file, or one that failed partway. Nothing else on the machine can see it,
        # because the store is not version-controlled at all. Deliberately *not* attributed — it is
        # a per-entry fact that does not depend on who made it, and it is the check this section is
        # actually for.
        state["entries_without_provenance"] = [
            item.relative_to(path).as_posix() for item in library if not _has_provenance(item)
        ][:20]
    return state


def _library_entries(root: Path) -> list[Path]:
    """One level below each bucket — `repos/<entry>`, `pages/<entry>`, `docs/<file>`.

    The buckets themselves are not entries, and treating them as such reported the whole library as
    three unprovenanced entries: true of nothing, and it buries the one entry that really is
    missing its `SOURCE.md`.
    """
    buckets = [d for d in (root / "repos", root / "pages", root / "docs") if d.is_dir()]
    return sorted(
        entry
        for bucket in (buckets or [root])
        for entry in bucket.iterdir()
        if not entry.name.startswith(".") and not entry.name.endswith(".source.md")
    )


def _has_provenance(entry: Path) -> bool:
    if entry.is_dir():
        return (entry / "SOURCE.md").is_file()
    return entry.with_suffix(entry.suffix + ".source.md").is_file()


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


DEPENDS_ON_RE = re.compile(r"^depends_on:\s*(.+)$")


# Files whose basename is specific enough to be worth searching for, and which a plan would name
# because it describes a mechanism rather than because it cites a document. `.md` is deliberately
# absent: a plan naming another plan is a citation, which `plan-conveyor`' own `refs` already answers.
SOURCE_SUFFIXES = (".py", ".sh", ".toml", ".yml", ".yaml", ".json", ".cfg", ".ini", ".ts", ".js", ".rs", ".go")


# Package scaffolding: names a tool fixes for every package or project, whose content is always that
# package's own, so a plan naming one says only that it is about such a project. **Tool config is
# deliberately absent even where its name is just as fixed** — `pytest.ini`, `ruff.toml`,
# `dprint.json` — because one repo can own a canonical copy and propagate it to consumers, and then a
# consumer's plan naming it may well be about the change. `repo-tasks` distributes all three. A closed
# list rather than a count of checkouts carrying a name, for the same reason: a propagated file gains
# a checkout with every consumer, so any threshold eventually drops exactly that file.
SUBJECTLESS_NAMES = frozenset(
    {"__init__.py", "__main__.py", "conftest.py", "pyproject.toml", "setup.cfg", "setup.py", "tasks.py"}
    | {"package.json", "package-lock.json", "index.js", "index.ts"}
    | {"Cargo.toml", "lib.rs", "main.rs", "mod.rs", "main.go"}
)


def changed_source_names(entries: Sequence[dict[str, Any]]) -> list[str]:
    """Basenames of the source files this session wrote — what another repo's plan would name."""
    return sorted({p.name for p in written_paths(entries) if p.suffix in SOURCE_SUFFIXES})


def _owning_repo(path: Path) -> Path | None:
    """The nearest ancestor holding a `.git` — what a plan elsewhere would have to name."""
    return next((parent for parent in path.parents if (parent / ".git").exists()), None)


def changed_source_owners(entries: Sequence[dict[str, Any]]) -> dict[str, set[str]]:
    """Each changed source basename, with the name of every repo it was changed in; empty if none."""
    owners: dict[str, set[str]] = {}
    for path in written_paths(entries):
        if path.suffix in SOURCE_SUFFIXES:
            repo = _owning_repo(path)
            owners.setdefault(path.name, set()).update({repo.name} if repo else set())
    return owners


def _names_file_of_repo(text: str, name: str, repo: str) -> bool:
    """Whether one paragraph names both the file and its repo — a whole-file test is too loose, since
    a long plan mentions a widely-used repo somewhere and its own `ci.yml` somewhere else."""
    pattern = re.compile(rf"(?<![\w.-]){re.escape(repo)}(?![\w-])")
    return any(name in para and pattern.search(para) for para in re.split(r"\n\s*\n", text))


def plans_directories(root: Path, exclude: Path | None, depth: int = 3) -> list[Path]:
    """Every checkout under the projects root that keeps a `plans/`, except the session's own."""
    return [
        repo / "plans"
        for repo in checkouts(root, depth)
        if (repo / "plans").is_dir() and (exclude is None or repo.resolve() != exclude)
    ]


def superseded_candidates(
    entries: Sequence[dict[str, Any]], session_repo: Path | None, own_dirs: Sequence[Path] = ()
) -> dict[str, Any]:
    """Plans in *other* repos that name a source file this session changed.

    `own_dirs` are this repo's own plan directories (`own_plan_dirs`), its store mirror included,
    which the sibling check reads and this one therefore skips. Without it a store-routed repo's own
    design plan was reported here as somebody else's, 2026-11-27.

    **Every other check in the sweep asks what is dangling _for_ this session; this one asks the
    inverse.** A plan describing a mechanism this session just replaced is not dangling state, not a
    process, not git state and not an unkept promise — no check reaches it, and the plan cannot
    notice on its own because the session that wrote it is gone.

    Confirmed 2026-09-05: a session replaced a repo's gate-output mechanism, and a plan in a
    different repo recorded that mechanism as its landed layer 2. **The cost was not the stale
    prose** — it was that the plan's `## Verification` scheduled a comparison a week later against a
    baseline saved to isolate exactly that layer, so the run would have measured a week of sessions
    in neither mode and reported a null result as "the change did nothing". A human reading stale
    prose notices; a scheduled measurement whose subject moved emits a confident wrong number.

    **Candidates, never a verdict** — the same shape as the `depends_on` bullet, and for the same
    reason: whether a plan is actually stale needs reading it, since one naming `quality.py` may be
    about something else entirely.

    **The session's own repo is not searched.** The blind spot is elsewhere by construction — a
    session is already reading its own `plans/`, and including them turns every edit to a
    well-discussed file into a page of true-but-useless rows, which is how a section teaches its
    reader to skim.

    **A name every package has its own copy of is not searched (`SUBJECTLESS_NAMES`)** — the lesson
    the written-paths check learned first, in the same words: a section that has been
    all-false-positive once is one the next harvest skims. Confirmed 2026-09-13 on a `repo-tasks`
    session: 24 rows, 22 of them matching nothing but `__init__.py` or `pyproject.toml`, and the two
    real ones, both on `selfinstall.py`, below them. Measured the same day, those two names are
    tracked by 36 and 27 of this machine's 71 checkouts, while `plans.py`, `setup.toml` and
    `selfinstall.py` are each in one. Counting how many plans *mention* a name was rejected as the
    filter: `plans.py` is named by 38 plans across five repos precisely because it is one shared
    file, which is the signal. The skipped names are printed, so the omission is visible.

    **A plan must also name the repo the file lives in, in the same paragraph, unless it lives in that
    repo itself** — its checkout's `plans/` or its store mirror. Re-run on the 2026-09-20 session:
    19 rows by basename, 9 with a whole-file test, 4 by paragraph, each of the 4 about that repo's
    own files. The basename alone matched every sibling's own copy of
    a common name: 2026-09-13 and 2026-09-20 between them measured 0 true positives among the
    cross-repo rows, 12 of 12 noise on the second, all on `ci.yml`, `util.py` or `setup.toml`. Chosen
    2026-09-26 over growing `SUBJECTLESS_NAMES`, which cannot say "unique on disk but discussed
    everywhere", and over matching repo-relative paths, which is machinery for the rare case of one
    repo propagating files into others. A plan about another repo's mechanism names that repo or its
    own reader could not follow it; the confirmed `selfinstall.py` plan names `repo-tasks` in its
    title. What this gives up is a plan that refers to the repo only obliquely. A file outside every
    repository has no repo to name, so it is not searched and is listed as such.
    """
    owners = changed_source_owners(entries)
    skipped = sorted(name for name in owners if name in SUBJECTLESS_NAMES)
    unowned = sorted(name for name, repos in owners.items() if not repos and name not in SUBJECTLESS_NAMES)
    names = sorted(name for name, repos in owners.items() if repos and name not in SUBJECTLESS_NAMES)
    found: list[dict[str, Any]] = []
    searched: list[str] = []
    result = {"names": names, "not_searched": skipped, "unowned": unowned, "searched": searched, "candidates": found}
    if not names:
        return result
    # The shareable store only. A session has no business reading another party's plans to answer a
    # question about its own source file, and the confirmed instance sits in the shareable tier.
    store = next((path for label, path in _stores() if label == "plans"), None)
    directories = plans_directories(projects_root(), session_repo.resolve() if session_repo else None)
    own = {path.resolve() for path in own_dirs}
    for directory in [*directories, *([store] if store and store.is_dir() else [])]:
        searched.append(str(directory))
        for plan in sorted(directory.rglob("*.md")):
            if plan.parent.resolve() in own:
                continue
            try:
                text = plan.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            # Which repo the plan itself is about: the checkout for `<repo>/plans/`, the directory
            # names above it for a store mirror.
            home = (
                set(plan.relative_to(store).parts[:-1])
                if store is not None and directory == store
                else {directory.parent.name}
            )
            named = [
                name
                for name in names
                if name in text and any(repo in home or _names_file_of_repo(text, name, repo) for repo in owners[name])
            ]
            if named:
                found.append({"plan": str(plan), "names": named})
    return result


# Where a checkout records what it installs. A repo naming another repo in one of these is a
# consumer of it, whether or not either repo documents the relationship.
# `setup.toml` and `skills-lock.json` are not universal names; they are what the two installers in
# play here actually write, and a list that omitted them would have answered "no consumers" for the
# repo whose consumers prompted the check. A reader with neither file loses nothing by their being
# listed.
CONSUMER_MANIFESTS = ("pyproject.toml", "uv.lock", "requirements.txt", "package.json", "setup.toml", "skills-lock.json")
CONSUMER_MANIFEST_GLOBS = ("bootstrap-*.sh",)
# What a repo writes down for the people who install it, if it writes anything down at all.
CONSUMER_DOCS = ("contributing/consumer-sweep.md", "CONSUMERS.md", "docs/consumers.md")


def consumer_candidates(
    root: Path, repos: Sequence[Path], depth: int = 3, entries: Sequence[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """Repos on this machine that install a repo this session changed.

    **Every other check in step 5 is about this machine's own state; this one is about what a push
    obliges elsewhere, and it is the only category a push _creates_ rather than leaves behind.**
    Confirmed 2026-09-05: a session changed the module every gate step in a repo now calls, pushed
    it, and the sweep reported dirty 0, unpushed 0, CI green, nothing owed. By every check the skill
    ran, that session was finished. It was not — that repo's bootstrap is unpinned until a version
    tag exists, so every consumer's next CI run installs whatever `main` is at that moment, with no
    consumer-side action and no notice. Two consumers, plus every repo one of them generates, were
    running new code in their gate path that nothing had exercised there.

    The gap was never that a documented procedure was ignored. **Nothing asked**, and the harvest is
    the step whose whole job is asking; the trigger existed only in a file nobody had reason to open.
    The skill already recognised this shape for exactly one repo — a skill edit reaching nothing
    until pushed *and* re-installed — written as a special case rather than as the mechanism it is.

    Consumers are derived from the machine rather than from documentation, the same move `scan`
    makes for private terms: a manifest naming the repo is evidence whether or not either side
    documents the relationship, and it works for a repo that documents none. A consumer-facing doc,
    where one exists, is reported beside it because it is the precise answer where the derived list
    is only a candidate.

    **Reporting is the whole action.** Sweeping a consumer means running its tasks and touching its
    tree, which a session that does not belong to it must not do — so the finding's home is the
    report and the next-session prompt.
    """
    found: list[dict[str, Any]] = []
    others = checkouts(root, depth)
    stores = {path.resolve() for _, path in _stores()}
    for repo in repos:
        # A plans store is written to by every session and installed by nobody — it is a store, not
        # a distributable, so asking who consumes it can only produce noise.
        if repo.resolve() in stores:
            continue
        name = repo.name
        consumers = [str(other) for other in others if other.resolve() != repo.resolve() and _installs(other, name)]
        docs = [doc for doc in CONSUMER_DOCS if (repo / doc).is_file()]
        if consumers or docs:
            row: dict[str, Any] = {"repo": str(repo), "consumers": consumers, "docs": docs}
            if entries is not None:
                row["trigger"] = _consumer_trigger(repo, docs, written_paths(entries))
            found.append(row)
    return found


WHEN_TO_SWEEP_RE = re.compile(r"^#+\s*when to sweep\s*$", re.IGNORECASE | re.MULTILINE)


def _consumer_trigger(repo: Path, docs: Sequence[str], written: Sequence[Path]) -> dict[str, Any] | None:
    """What the repo's own consumer doc says obliges a sweep, against what this session changed there.

    **The doc the check already names says when a push obliges a consumer, and the check used to not
    read it.** Confirmed 2026-09-18: a `repo-tasks` harvest named five consumers and told the
    session to report an obligation, for a push of a CI workflow, docs, plans and one test — none of
    it under the paths the repo's own `contributing/consumer-sweep.md` lists under "When to sweep". A
    warning that fires on every push to a widely installed repo is one the reader stops reading.

    The trigger is read as the backticked paths in a "When to sweep" section: a trailing `/` is a
    directory, a `*` a basename glob, anything else a path or basename. None means no trigger could
    be read — no doc, no such section, no path in it — and the unconditional warning stands. One
    specimen exists to generalise from, so that fallback stays loud rather than quietly empty.
    """
    for doc in docs:
        try:
            text = (repo / doc).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        heading = WHEN_TO_SWEEP_RE.search(text)
        if heading is None:
            continue
        body = re.split(r"^#", text[heading.end() :], maxsplit=1, flags=re.MULTILINE)[0]
        patterns = [token for token in re.findall(r"`([^`\s]+)`", body) if "/" in token or "." in token]
        if not patterns:
            continue
        changed = sorted(
            path.relative_to(repo).as_posix() for path in written if path.is_relative_to(repo) and path.suffix != ".md"
        )
        matched = [path for path in changed if any(_trigger_matches(path, pattern) for pattern in patterns)]
        return {"doc": doc, "patterns": patterns, "matched": matched}
    return None


def _trigger_matches(path: str, pattern: str) -> bool:
    if pattern.endswith("/"):
        return path.startswith(pattern)
    if "*" in pattern:
        return fnmatch.fnmatch(path.rsplit("/", 1)[-1], pattern)
    return path == pattern or path.rsplit("/", 1)[-1] == pattern


COMMAND_NAME_RE = re.compile(r"<command-name>/([\w-]+)</command-name>")

OPEN_PLAN_STATUSES = ("idea", "planned", "in-progress", "blocked")


def own_plan_dirs(runner: Runner, plans_py: Path | None, repo: Path | None) -> list[Path]:
    """Every directory holding this repo's own plans: its `plans/`, and its store mirror when its
    route reads one — resolved by `plans.py where`, which reads the store's link table, rather than
    derived here from a clone path the mirror is no longer named after.

    **A repo whose plans live in the store has no `plans/` at all**, so reading only that directory
    found none of them. Confirmed 2026-11-27 on a store-routed repo: its own design plan, at `idea`
    while six of its pieces had merged, was sorted into "plans elsewhere" and this repo's section
    printed `none`. A `where` that cannot answer leaves `plans/` alone, which is the old behaviour.
    """
    if repo is None:
        return []
    found = [repo / "plans"]
    if plans_py is not None:
        # `where` exits 3 for a repo no rule routes, and still prints the JSON that says so.
        ran = runner([sys.executable, str(plans_py), "where", "--path", str(repo), "--json"])
        try:
            read_dirs = json.loads(ran.out or "{}").get("read_dirs") or {}
        except (json.JSONDecodeError, AttributeError):
            read_dirs = {}
        found += [Path(value) for value in read_dirs.values() if isinstance(value, str)]
    unique: dict[Path, Path] = {}
    for path in found:
        unique.setdefault(path.resolve(), path)
    return list(unique.values())


def plans_this_session_may_have_landed(
    entries: Sequence[dict[str, Any]],
    session_repo: Path | None,
    since: str | None,
    own_dirs: Sequence[Path] | None = None,
) -> dict[str, Any]:
    """This repo's own open plans naming a source file this session wrote.

    "Own" is every directory `own_plan_dirs` returns, the store mirror included, so a store-routed
    repo's plans are read here rather than as somebody else's. A plan this session *edited* whose
    `updated:` still predates the session is listed too, whatever it names: the frontmatter was
    changed by hand rather than by `set-status`, so its date, and probably its status, are stale.
    Confirmed 2026-11-27, the same plan: edited three times that session, still `updated:
    2026-11-08`.

    **The case is a session that builds everything a plan designed, documents it, and never touches
    the plan.** The plan keeps saying `idea` with open questions the code has answered, `absorb`
    never raises it because nothing is terminal, and the next session reading `list` sees live design
    work. Confirmed 2026-09-05: two plans in one repo were answered by six commits the same evening
    and the landing session ended without a status bump on either, so the next harvest nearly
    proposed building what already existed.

    **A prompt, never a gate, and the measurement is why.** Across 8 repos and 167 open plans,
    2026-09-08: 43% name a source file that moved after the plan was last touched, which is noise —
    a plan citing `plans.py` as context is not stale when `plans.py` changes. Requiring the name to
    look like the plan's *subject* (three or more mentions) puts it at 14%, and the residue is
    structural rather than fixable: a session that edits a file makes every plan about that file
    look stale, and no cheap signal separates a design that landed from a subject that merely moved.
    So this lists candidates and asks; `set-status` remains the only thing that changes a status.

    The sibling check for *other* repos' plans deliberately excludes this repo. This one is its
    complement and only reads this repo, because the failure is the opposite: there, a session
    cannot see plans it never opens; here, it does not think to open its own.
    """
    names = changed_source_names(entries)
    if session_repo is None:
        return {"names": names, "candidates": []}
    dirs = list(own_dirs) if own_dirs is not None else [session_repo / "plans"]
    edited = {path.resolve() for path in written_paths(entries) if path.suffix == ".md"}
    found: list[dict[str, Any]] = []
    open_plans = 0
    subject_of: Counter[str] = Counter()
    for directory in dirs:
        in_repo = directory.resolve() == (session_repo / "plans").resolve()
        for plan in sorted(directory.glob("*.md")):
            try:
                text = plan.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            status, updated = _plan_frontmatter(text)
            if not any(status.startswith(open_status) for open_status in OPEN_PLAN_STATUSES):
                continue
            open_plans += 1
            subjects = sorted({name for name in names if text.count(name) >= 3})
            subject_of.update(subjects)
            unstamped = bool(since and updated and updated < since[:10] and plan.resolve() in edited)
            # Only a plan that predates this session can have been landed *by* it and left behind.
            if since and updated and updated > since[:10]:
                continue
            # A design plan lists what it will change, once each, so several touched files named at
            # all is the other shape of "this is the plan's subject". Confirmed 2026-09-28: a CI-matrix
            # plan this session answered outright named three of its files, none three times, and was
            # missed while a plan naming one incidental `conftest.py` three times was listed.
            spread = sorted({name for name in names if name in text})
            if len(spread) >= SPREAD_MIN_FILES and len(spread) > len(subjects):
                subjects = spread
            if subjects or unstamped:
                found.append(
                    {
                        "plan": plan.name if in_repo else str(plan),
                        "status": status,
                        "updated": updated,
                        "names": subjects,
                        "unstamped": unstamped,
                    }
                )
    # The plan naming the most of what this session touched is the likeliest to be the one it built.
    found.sort(key=lambda row: (-len(row["names"]), row["plan"]))
    vocabulary = {
        name: count
        for name, count in subject_of.items()
        if count >= VOCABULARY_MIN_PLANS and count >= VOCABULARY_MIN_SHARE * open_plans
    }
    for row in found:
        # An unstamped plan is listed for its date, not for a name, so it is never folded away.
        row["vocabulary_only"] = (
            bool(row["names"]) and not row["unstamped"] and all(name in vocabulary for name in row["names"])
        )
    return {"names": names, "candidates": found, "open_plans": open_plans, "vocabulary": vocabulary}


# A changed file that is the subject of this many of the repo's open plans reads as the repo's
# vocabulary, and a row matching nothing else is folded into a count. Both floors, because share
# alone inflates in a small repo: 1 of 8 open plans is already 12%. Measured 2026-09-26: the setup
# repo's `setup.toml` at 15 of 65 (23%), real subjects there at 1 or 2 plans; no other repo in the family
# above 12%, each on a single plan. The same count also folds `plans.py` here (10 of 51), which is
# a real subject — accepted, since the counted line still names it and the session that landed a
# design is the one that knows which plan it built. Decided by the user the same day.
VOCABULARY_MIN_PLANS = 5
VOCABULARY_MIN_SHARE = 0.15
# Distinct touched files a plan must name, at any count, to be listed without a three-mention subject.
SPREAD_MIN_FILES = 3


def _plan_frontmatter(text: str) -> tuple[str, str]:
    parts = text.split("---", 2)
    if len(parts) < 3:
        return "", ""
    fields = {}
    for line in parts[1].splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields.get("status", ""), fields.get("updated", "")


def _installs(candidate: Path, name: str) -> bool:
    """Whether this checkout's manifests declare `name` — reading declarations, not commentary.

    **Comment lines are stripped, and that is not tidiness.** A manifest comment citing the repo's
    own `plans/` directory matched the plans store by its basename, so a sweep reported the store as
    "installed by" three repos that merely mention the word. Confirmed 2026-09-08 by this check's
    own first real run. A consumer relationship is declared in configuration; a repo that only talks
    about something in a comment is not installing it.

    **A prose value is commentary too, so a `description` or `summary` line is dropped the same
    way.** Confirmed 2026-09-28: a setup manifest's `copier` entry described itself as driving the
    scaffoldapy template, and a scaffoldapy harvest reported the setup repo as installing it, with
    "a push here is a deploy there". The entry installs copier from PyPI; nothing installs
    scaffoldapy.
    """
    manifests = [candidate / manifest for manifest in CONSUMER_MANIFESTS]
    manifests += [path for pattern in CONSUMER_MANIFEST_GLOBS for path in candidate.glob(pattern)]
    for manifest in manifests:
        try:
            text = manifest.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        declared = "\n".join(line.split("#", 1)[0] for line in text.splitlines() if not PROSE_KEY_RE.match(line))
        if name in declared:
            return True
    return False


# A manifest key whose value describes rather than declares — TOML `description = "…"`, JSON
# `"description": "…"`, YAML `summary: …`.
PROSE_KEY_RE = re.compile(r"""^\s*["']?(description|summary)["']?\s*[=:]""", re.IGNORECASE)


def depends_on(repo: Path) -> list[dict[str, Any]]:
    """`depends_on` plans, matched at line start and inside the frontmatter block only.

    A bare search for the word also hits a plan whose body tabulates a data schema having a field of
    that name, and a false positive here reads exactly like a real queue entry. The tag carries two
    meanings and they take opposite answers — work parked because that repo was mid-restructure
    (readiness is a question about that repo) and "this plan cannot land until that repo changes"
    (readiness is a question about the plan). This lists them with their targets; the sort into the
    two kinds is a reading, and belongs to the agent.
    """
    plans_dir = repo / "plans"
    if not plans_dir.is_dir():
        return []
    found: list[dict[str, Any]] = []
    for path in sorted(plans_dir.glob("*.md")):
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        if not lines or lines[0].strip() != "---":
            continue
        for line in lines[1:]:
            if line.strip() == "---":
                break
            match = DEPENDS_ON_RE.match(line)
            if match:
                raw = match.group(1).strip().strip("[]")
                found.append(
                    {
                        "plan": path.name,
                        "targets": [t.strip().strip("'\"") for t in raw.split(",") if t.strip()],
                    }
                )
    return found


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


HOME_PATH_RE = re.compile(r"(?:~|/home/[\w.-]+)/[\w./@-]+")
TEST_PATH_RE = re.compile(r"(^|/)(tests?|conftest)(/|\.py$)|(^|/)test_[\w-]+\.py$|_test\.py$")


# Anchored at the temp *root*, not at any `tmp` segment: a repo's own `tmp/` directory is part of
# that repo and a file in it instructs its readers like any other.
SCRATCH_PATH_RE = re.compile(r"^/(tmp|var/tmp)/|(^|/)(scratchpad|scratch)(/|$)", re.IGNORECASE)


def _is_test_path(path: str) -> bool:
    """A file whose contents are fixtures rather than instructions to anybody.

    Two kinds, one rule: a test, and a file under a scratch or temp directory. The second was added
    2026-09-07 after this check reported two invented `~/work/ops/...` paths as machine-wide
    instructions pointing at missing files — they were inside a throwaway `SKILL.md` written into
    the session's scratchpad to audit a portability tool against a synthetic corpus. Nothing will
    ever read that file, which is the same reason a test fixture is exempt: the finding is a path a
    *future session* is told to run, and a scratch file tells nobody anything.

    The paths are named in shortened form here on purpose. Spelled in full, this docstring is itself
    a non-test file naming a path that does not exist, and the check reports its own explanation —
    which it did, on the first run after the fix landed.
    """
    return bool(path) and bool(TEST_PATH_RE.search(path) or SCRATCH_PATH_RE.search(path))


def promised_paths(entries: Iterable[dict[str, Any]]) -> list[str]:
    """Paths this session wrote *into a file* that do not exist on this machine.

    A rule written into an always-loaded instructions file, or a `SKILL.md` command block, names a
    path — usually an installed copy, not the checkout the session was editing. Confirmed
    2026-08-29: a session deployed a `~/.agents/AGENTS.md` rule pointing at
    `~/.agents/skills/<name>/scripts/<file>` while the installed skill had no `scripts/` directory,
    so a machine-wide rule instructed every future session to run a file that did not exist. The
    checkout worked perfectly throughout, which is why nothing surfaced it.

    **Only files an agent loads unconditionally are read**, because "does this path exist" cannot
    tell a path the session *instructed* someone to run from one it *documented* as belonging to
    somebody else — and the second is correct content, not a defect. Confirmed 2026-09-04: a harvest
    of a session whose whole subject was where each coding agent reads its instructions reported ten
    paths, **all ten false positives** — vendor directories for agents not installed here, and a
    docs table recording where three other agents look, which will never exist on this machine and
    is right anyway. The check's own first paragraph already scoped it this way; the code did not,
    and the gap between them is the whole finding.

    The cost of that noise is not the noise. **A section that has been all-false-positive once is
    one the next harvest skims**, and the true positive it exists for looks identical in the list to
    a docs table entry — the 2026-08-29 instance would have been the eleventh line.
    """
    missing: dict[str, tuple[str, str]] = {}
    for _, block in iter_blocks(entries):
        if block.get("type") != "tool_use" or block.get("name") not in ("Edit", "Write"):
            continue
        payload = block.get("input")
        if not isinstance(payload, dict):
            continue
        # A path written into a *test* is a fixture: it is supposed not to exist, and that is
        # frequently the whole point of the test. Confirmed 2026-09-02 by this check reporting
        # `~/.agents/skills/demo/scripts/gone.py` — the literal argument of the test that pins this
        # very function — as a machine-wide instruction pointing at a missing file.
        target = str(payload.get("file_path", ""))
        # A block naming no target at all is not evidence that the write was harmless, so it is
        # kept — the same rule `_still_written` applies to a file it cannot read. The filter is
        # there to drop paths written into something demonstrably descriptive, and an unknown
        # destination demonstrates nothing.
        if _is_test_path(target) or (target and not _is_always_loaded(target)):
            continue
        body = " ".join(str(payload.get(key, "")) for key in ("new_string", "content"))
        for match in HOME_PATH_RE.finditer(body):
            candidate = match.group(0).rstrip(".,;:)`\"'")
            if "<" in candidate or "*" in candidate or "." not in Path(candidate).name:
                continue
            # Keyed by the expanded path, so `~/.codex`, `~/.codex/` and the absolute spelling are
            # one row rather than three. The literal spelling is kept for display and for
            # `_still_written`, which greps the file for the text that was actually written.
            resolved = Path(candidate).expanduser()
            if not resolved.exists() and str(resolved) not in missing:
                missing[str(resolved)] = (candidate, target)
    return sorted(shown for shown, target in missing.values() if _still_written(shown, target))


# The files an agent reads without being asked. A path named in one of these is an instruction to
# every future session; the same path in a docs page, a plan or a reference is a description, and
# describing where another vendor's agent looks is correct content on a machine that does not run it.
ALWAYS_LOADED_FILES = ("AGENTS.md", "CLAUDE.md", "SKILL.md")


def _is_always_loaded(target: str) -> bool:
    return bool(target) and Path(target).name in ALWAYS_LOADED_FILES


def _still_written(candidate: str, target: str) -> bool:
    """Whether the path is still in the file the session wrote it into.

    The check reads the session's **writes**, so a line edited away later is still in the transcript
    and still reported — and the finding is "a future session is told to run this", which a revised
    file no longer says. Confirmed 2026-09-07 in the run that added the scratch exemption above: the
    first version of that docstring spelled a missing path in full, the second did not, and the
    check went on reporting the first. A target that cannot be read is kept rather than dropped, on
    the same rule as everywhere else here — an unreadable file is not evidence of absence.
    """
    if not target:
        return True
    try:
        return candidate in Path(target).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return True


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
    """The repos to sweep: every git root the session wrote into or pointed a command at, plus
    `--repo`, and the current one when the transcript shows nothing.

    **A reference clone under `$RESEARCH_HOME` is excluded**, and the exclusion is not tidiness. Those
    are disposable vendor checkouts: fetching one asks a stranger's remote (which failed outright on
    a shallow single-branch clone), and reading its CI reports a stranger's workflow runs as though
    this session had pushed them. Neither is a loose end this session can own — `research-update`
    refreshes them and `research-library`'s `library.py check` is their checker. Confirmed
    2026-09-02: one `cd` into a clone to read its refspec pulled `astral-sh/uv` into the sweep, which
    then reported eight of that project's own CI runs and an untracked `SOURCE.md` (which every
    conformant entry has) as findings.

    **That exclusion keyed on `$RESEARCH_HOME`, and the identical failure recurred one path away.**
    Confirmed 2026-09-08: a session probing text-only clones built a second library under its own
    scratchpad, and the sweep fetched that clone's remote, read its CI, and reported the untracked
    `SOURCE.md` as dirt — the same two symptoms, in a tree the location test could not see. A
    library is recognisable by its **shape**, so that is what is matched now: an entry directory
    holding a `SOURCE.md`, sitting directly under a `repos/` bucket. Both halves are the store's own
    convention rather than a path, so a library anywhere is excluded and an ordinary project that
    happens to carry a `SOURCE.md` is not.

    **A repo under a scratch root is set aside too** — the temp directory or the harness's job
    directories — and named in `scratch` rather than dropped. Confirmed 2026-09-18: a throwaway
    repo a session `git init`-ed in its job scratchpad to probe one `git pull` question was swept as
    a touched repo; its git section had no upstream, its CI section no GitHub host, and the
    consumer check matched its basename, `clone`, in two unrelated repos' installers. Three sections
    of output for a directory the harness deletes with the job. `--repo` still sweeps one.
    """
    library = Path(os.environ.get("RESEARCH_HOME", str(Path.home() / "research"))).expanduser()
    repos: dict[str, Path] = {}
    for raw in extra:
        root = git_root(runner, Path(raw).expanduser())
        if root is not None:
            repos[str(root)] = root
    set_aside: dict[str, Path] = {}
    for raw in [*written_paths(entries), *shell_targets(entries)] or ([] if extra else [Path.cwd()]):
        root = git_root(runner, raw)
        if root is None or root.is_relative_to(library) or _is_library_entry(root):
            continue
        if _is_scratch(root):
            set_aside[str(root)] = root
        else:
            repos[str(root)] = root
    if not repos:
        root = git_root(runner, Path.cwd())
        if root is not None:
            repos[str(root)] = root
            set_aside.pop(str(root), None)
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
    """The two plans stores as `plan-conveyor` resolves them — variable, then its config, then its
    default — and the research library. Two readers of one source of truth, not two defaults."""
    cfg = plan_conveyor_config()
    store = Path(os.environ.get("PLANS_HOME") or str(cfg.get("store") or "~/plans")).expanduser()
    sensitive_default = store.parent / f"{store.name}-sensitive"
    sensitive = Path(os.environ.get("PLANS_SENSITIVE_HOME") or str(cfg.get("sensitive_store") or sensitive_default))
    return [
        ("plans", store),
        ("plans-sensitive", sensitive.expanduser()),
        ("research", Path(os.environ.get("RESEARCH_HOME", str(Path.home() / "research"))).expanduser()),
    ]


def _sweep_plans(
    runner: Runner,
    checkout: str | None,
    repos: Sequence[Path],
    entries: Sequence[dict[str, Any]],
    since: str | None,
    has_transcript: bool,
) -> dict[str, Any]:
    session_repo = git_root(runner, Path.cwd())
    own = own_plan_dirs(runner, find_plans_py(_checkout_or_none(checkout)), session_repo)
    return {
        "depends_on": {str(path): depends_on(path) for path in repos},
        "superseded": superseded_candidates(entries, session_repo, own),
        "consumers": consumer_candidates(projects_root(), repos, entries=entries if has_transcript else None),
        "may_have_landed": plans_this_session_may_have_landed(entries, session_repo, since, own),
    }


def cmd_sweep(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    transcript, transcript_note = _sweep_transcript(args)
    since = args.since or (transcript.started if transcript else None)
    entries = transcript.entries if transcript else []
    scratch: list[Path] = []
    repos = _touched_repos(runner, args.repo, entries, scratch)
    written = written_paths(entries)
    sections = set(args.only or [])

    def wanted(*names: str) -> bool:
        return not sections or bool(sections.intersection(names))

    # The two expensive inputs, shared by the sections that need them: one `ps` for processes and
    # sockets, one git pass for the repo report and CI.
    table = process_table(runner) if wanted("processes", "sockets") else {}
    states = [repo_state(runner, p, since, not args.no_fetch, written) for p in repos] if wanted("repos", "ci") else []
    # Both are the same question asked of two sections: can this artifact be this session's at all?
    # A transcript is what answers it, so without one neither claim is made.
    last = last_activity(entries) if transcript else None
    ran_docker = invoked_docker(entries) if transcript else None
    producers: dict[str, Callable[[], dict[str, Any]]] = {
        "processes": lambda: {"processes": processes(runner, table, last)},
        "sockets": lambda: {"sockets": sockets(runner, table, last)},
        "disk": lambda: {"disk": disk(runner, since, ran_docker)},
        "repos": lambda: {"repos": [asdict(state) for state in states]},
        "ci": lambda: {
            "ci": {s.path: ci_runs(runner, Path(s.path), s.branch, since, commit_receipts(entries)) for s in states}
        },
        "stores": lambda: _sweep_stores(runner, args.checkout, repos, since, entries),
        "plans": lambda: _sweep_plans(runner, args.checkout, repos, entries, since, transcript is not None),
        "paths": lambda: _sweep_loose_files(runner, entries, transcript is not None),
        "scans": lambda: _sweep_scans(runner, args.checkout, repos, entries, transcript is not None),
    }

    payload: dict[str, Any] = {
        "boundary": args.boundary,
        "session_started": since,
        "transcript": transcript.as_dict() if transcript else {"note": transcript_note},
    }
    if transcript is None:
        # The repo set comes from the transcript's own write paths and shell targets, so without one
        # it collapses to the working directory — which is a narrower sweep wearing a complete
        # report's clothes. Measured 2026-09-03: one repo where the resolved run covered three.
        payload["repo_scope"] = "the working directory only — with no transcript the session's repo set is unknown"
    if scratch:
        payload["scratch_repos"] = [str(path) for path in scratch]
    for name, produce in producers.items():
        if wanted(name):
            payload |= produce()

    if args.json:
        return payload
    _print_sweep(payload, getattr(args, "verbose", False))
    return payload


SCAN_HITS_RE = re.compile(r"^(\d+) hit\(s\) over ", re.MULTILINE)
SCAN_CALL_RE = re.compile(r"\bplans\.py\s+scan\b")


def _plans_json(runner: Runner, plans_py: Path, *args: str) -> Any:
    """A read-only `plans.py` subcommand's `--json` answer, or None when it gave none."""
    ran = runner([sys.executable, str(plans_py), *args, "--json"])
    try:
        return json.loads(ran.out) if ran.out.strip() else None
    except json.JSONDecodeError:
        return None


def _session_commits_in(runner: Runner, repo: Path, receipts: Sequence[str]) -> list[str]:
    """This session's commit receipts that exist in `repo`, oldest first, as full SHAs."""
    if not receipts:
        return []
    ran = runner(["git", "-C", str(repo), "log", "--no-walk", "--ignore-missing", "--format=%ct %H", *receipts])
    rows = sorted(line.split() for line in ran.lines if line.strip()) if ran.ok else []
    return [sha for _, sha in rows]


def public_repo_scan(
    runner: Runner,
    plans_py: Path,
    repo: Path,
    rel: str,
    receipts: Sequence[str],
    commands: Sequence[str],
    session_repo: Path | None = None,
) -> dict[str, Any]:
    """One public repo's commits this session, the scans that named it, and a scan of those commits.

    Filed 2026-09-26 from a session that made 13 commits and 8 pushes to a public repo and never ran
    the confidentiality scan. `sweep` reported everything clean, and the gap was found by accident in
    one audit sample line. The user decided 2026-11-29 that this row runs the scan itself, since it
    is read-only and is plan-conveyor's command rather than the repo's own.

    The scan is `--mode history --range <first session commit>^..HEAD`, so it covers the session's
    commits whether pushed or not, and never a repo's old, already-owned hits. Bare `--mode history`
    reported 55 of those and said nothing about the session's own work (2026-09-28).
    """
    commits = _session_commits_in(runner, repo, receipts)
    # A scan with no `--path` ran in the session's own directory, so it counts for that repo alone.
    here = session_repo is not None and _resolved(repo) == _resolved(session_repo)
    named = [c for c in commands if SCAN_CALL_RE.search(c) and (repo.name in c or (here and "--path" not in c))]
    row: dict[str, Any] = {"repo": str(repo), "rel": rel, "commits": len(commits), "scans_named": len(named)}
    if not commits:
        return row
    first = commits[0]
    parent = runner(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{first}^"])
    rev_range = f"{first}^..HEAD" if parent.ok else "HEAD"
    scan = ["scan", "--mode", "history", "--range", rev_range, "--path", str(repo)]
    ran = runner([sys.executable, str(plans_py), *scan])
    found = SCAN_HITS_RE.search(ran.out)
    row |= {"range": rev_range, "hits": int(found.group(1)) if found else None}
    if found is None:
        row["error"] = ran.err.strip() or f"scan exited {ran.code} without a count"
    return row


def _sweep_scans(
    runner: Runner, checkout: str | None, repos: Sequence[Path], entries: Sequence[dict[str, Any]], has_transcript: bool
) -> dict[str, Any]:
    if not has_transcript:
        return {"scans": {"available": False, "why": "no transcript — the session's commits come from it"}}
    plans_py = find_plans_py(_checkout_or_none(checkout))
    if plans_py is None:
        return {"scans": {"available": False, "why": "plans.py not found"}}
    listed = _plans_json(runner, plans_py, "repos", "--public-only", "--limit", "100000") or []
    public = {row.get("rel") for row in listed if isinstance(row, dict)}
    receipts = commit_receipts(entries)
    commands = [command for _, command in bash_calls(entries)]
    session_repo = git_root(runner, Path.cwd())
    rows: list[dict[str, Any]] = []
    for repo in repos:
        where = _plans_json(runner, plans_py, "where", "--path", str(repo))
        rel = where.get("rel") if isinstance(where, dict) else None
        if rel in public:
            rows.append(public_repo_scan(runner, plans_py, repo, str(rel), receipts, commands, session_repo))
    return {"scans": {"available": True, "repos": [row for row in rows if row["commits"]]}}


def _sweep_stores(
    runner: Runner,
    checkout: str | None,
    repos: Sequence[Path],
    since: str | None,
    entries: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    plans_py = find_plans_py(_checkout_or_none(checkout))
    return {
        "stores": [store_state(runner, name, path, since, entries) for name, path in _stores()],
        "absorb": {str(path): absorb_queue(runner, plans_py, path) for path in repos},
    }


# The seam every transcript-derived count shares: the tool call is the unit of evidence, so whatever
# a script does *inside* one is out of scope. Three independent instances by 2026-09-08 — a config
# rewritten by `inv catalogue.example --replace` rather than by `Edit`, a retrofit that re-cloned
# seven library entries from a list inside `retrofit.py` where argv named two, and a truncation
# counter that could not see the SIGPIPE its own verification script produced. None is reachable by
# fixing the others, so the count says its own limit rather than each reader learning it once per row.
SUBPROCESS_SEAM = "reads this session's own edit-tool writes; a file a subprocess wrote is out of scope"

# An interpreter handed an inline script: a heredoc into `python3 -`/`bash`, or a `-c` one-liner.
# Every write such a call makes is behind the seam above, so counting them says *how exposed this
# run is* rather than leaving the reader to assume a generic caveat did not apply to them.
INLINE_SCRIPT_RE = re.compile(r"<<-?\s*'?[A-Z_]{2,}'?|\b(?:python3?|bash|sh|zsh|perl|node)\s+-c\b")


def inline_script_calls(entries: Iterable[dict[str, Any]]) -> int:
    """How many Bash calls this session ran an inline script through.

    The seam is stated on every transcript-derived count, and a reader who has met it once reads the
    next occurrence as boilerplate. A number cannot be read that way: 0 says the limit did not bind
    on this run, and 40 says the write-path list below is probably missing files. Added 2026-09-26
    after a harvest whose plan edits went through `python3 - <<PY` heredocs — it listed one of the
    two plan files the session wrote, and marked the lines it *had* written in that one as
    `(authorship unestablished)`, because the writes happened inside a call rather than through
    `Edit`. The generic limit was printed correctly and directly under a list it had silently
    halved.
    """
    return sum(1 for _, command in bash_calls(entries) if INLINE_SCRIPT_RE.search(command))


def inline_script_exposure(entries: Iterable[dict[str, Any]]) -> str:
    """The one-line reading of `inline_script_calls`, printed under each list it qualifies."""
    inline = inline_script_calls(entries)
    if not inline:
        return "no inline-script calls this session, so the seam above did not bind"
    return (
        f"{inline} call(s) this session ran an inline script (heredoc or -c); writes inside those "
        "are invisible here, so treat the list as a floor"
    )


def _sweep_loose_files(runner: Runner, entries: Sequence[dict[str, Any]], have_transcript: bool) -> dict[str, Any]:
    """The two checks that read nothing but this session's own writes — and say when they could not.

    Both are named in step 5 as findings no other check reaches, and both used to vanish from the
    report when no transcript resolved: not empty, **absent**. A reader scanning a full-looking
    report has no gap to notice, because every other section prints normally and the sections that
    did not run leave no heading behind. Confirmed twice, 2026-09-03 and 2026-09-04, the second time
    by a harvest that read the whole sweep, moved on, and found the hole only when re-reading the
    skill for a later step.

    So availability is reported rather than implied, and it is reported the same way whether the
    answer is a finding, none, or "this did not run" — the distinction a clean-looking report
    otherwise destroys.
    """
    if not have_transcript:
        why = "no transcript — both checks read this session's own writes"
        return {"loose_files": {"available": False, "why": why}}
    exposure = inline_script_exposure(entries)
    outside = [p for p in written_paths(entries) if git_root(runner, p) is None and p.exists()]
    return {
        "loose_files": {"available": True, "limit": SUBPROCESS_SEAM, "exposure": exposure},
        "written_outside_any_repo": [str(p) for p in outside if not _harness_scratch(p)],
        "written_to_harness_scratch": [str(p) for p in outside if _harness_scratch(p)],
        "paths_named_but_missing": promised_paths(entries),
    }


def _harness_scratch(path: Path) -> bool:
    """Whether a file sits where the harness told a session to put throwaway files.

    Two such places: a session scratchpad, `<tmp>/claude-<uid>/<project>/<session>/scratchpad/`,
    and a background job's `~/.claude/jobs/<id>/tmp/`, which the job's own instructions name and
    say is deleted with it. A file there is ephemeral by design, and the outside-every-repo list is
    where those rows landed: 9 of 9 on one 2026-09-09 harvest, the only row of a 2026-09-13 one.
    Any session's, not only this one's. Plain `/tmp` is not included: a file written there directly
    has neither a recovery path nor a cleanup on the session's terms, which is the finding.

    **Grouped, not folded into a count**, which the plan asking for this proposed. Two later rules
    in the skill treat a scratchpad reproducer as the file to `attach` to its plan or promote into
    the repo (2026-09-18, 2026-09-20), so a count would hide the true positive those rules exist
    for. Under their own label with their own disposition, they stop crowding the rows that have no
    recovery at all without disappearing.
    """
    try:
        resolved = path.resolve()
    except OSError:
        return False
    temp = Path(tempfile.gettempdir()).resolve()
    if resolved.is_relative_to(temp):
        parts = resolved.relative_to(temp).parts
        return bool(parts) and parts[0].startswith("claude-") and "scratchpad" in parts[:-1]
    jobs = (Path.home() / ".claude" / "jobs").resolve()
    if resolved.is_relative_to(jobs):
        parts = resolved.relative_to(jobs).parts
        return len(parts) > 2 and parts[1] == "tmp"
    return False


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
    """The grouped report. One printer per section, because the sections are read separately."""
    print(f"# boundary: {payload.get('boundary') or '(none passed — pass --boundary)'}")
    print(f"# session started: {payload.get('session_started')}")
    transcript = payload.get("transcript", {})
    print(f"# transcript: {transcript.get('path', transcript.get('note'))}")
    if payload.get("repo_scope"):
        print(f"# repos swept: {payload['repo_scope']}")
    if payload.get("scratch_repos"):
        print(f"# not swept, under a temp or job directory: {', '.join(payload['scratch_repos'])} (--repo sweeps one)")
    _print_processes(payload.get("processes"), verbose)
    _print_sockets(payload.get("sockets"), verbose)
    _print_disk(payload.get("disk"))
    for state in payload.get("repos", []):
        _print_repo(state, verbose)
    for repo, result in (payload.get("ci") or {}).items():
        _print_ci(repo, result)
    swept_as_repos = {_resolved(state.get("path")) for state in payload.get("repos", [])}
    for state in payload.get("stores", []):
        _print_store(state, _resolved(state.get("path")) in swept_as_repos)
    for repo, result in (payload.get("absorb") or {}).items():
        _print_absorb(repo, result)
    for repo, tagged in (payload.get("depends_on") or {}).items():
        _print_depends_on(repo, tagged)
    _print_superseded(payload.get("superseded"))
    _print_consumers(payload.get("consumers"))
    _print_may_have_landed(payload.get("may_have_landed"), verbose)
    _print_loose_files(payload)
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
        print("  none — no commit receipt this session landed in a repo plans.py lists as public")
    for row in rows:
        print(f"  {row['rel']}: {row['commits']} commit(s), {row['scans_named']} scan call(s) naming it")
        if row.get("error"):
            print(f"      scan of {row.get('range')} FAILED: {row['error']} — not a clean result")
            continue
        hits = row.get("hits")
        print(f"      scan --mode history --range {row['range']}: {hits} hit(s)")
        if hits:
            print("      ^ a private name or secret is in this session's commits. Rerun that scan for the lines;")
            print("        if any of them is pushed, report the commits and let the user decide on a purge")
        elif not row["scans_named"]:
            print("      ^ clean, but only because this row checked: no scan ran before these commits went out")


def _print_may_have_landed(state: dict[str, Any] | None, verbose: bool = False) -> None:
    if state is None:
        return
    print("\n== this repo's open plans naming a file this session changed ==")
    rows = state.get("candidates") or []
    if not rows:
        print("  none")
        return
    folded = [] if verbose else [row for row in rows if row.get("vocabulary_only")]
    for row in rows:
        if row in folded:
            continue
        print(f"    {row['plan']}  [{row['status']}, updated {row['updated']}]")
        if row["names"]:
            print(f"      names: {', '.join(row['names'])}")
        if row.get("unstamped"):
            print(f"      edited this session, still updated {row['updated']} — set-status, not a hand edit, stamps it")
    if folded:
        vocabulary = state.get("vocabulary") or {}
        names = sorted({name for row in folded for name in row["names"]})
        shares = ", ".join(f"{name} is the subject of {vocabulary.get(name)}" for name in names)
        print(
            f"  + {len(folded)} more name only {' or '.join(names)} ({shares} of "
            f"{state.get('open_plans')} open plans here) — --verbose lists them"
        )
    print("  did this session land what any of these designed? if so, bump it with set-status")
    print("  limit: a prompt, not a verdict — measured 2026-09-08 at 14% of open plans family-wide")


def _print_consumers(rows: list[dict[str, Any]] | None) -> None:
    if rows is None:
        return
    print("\n== repos on this machine that install a repo this session changed ==")
    if not rows:
        print("  none")
        return
    owed = False
    for row in rows:
        print(f"    {row['repo']}")
        for consumer in row["consumers"]:
            print(f"      installed by: {consumer}")
        for doc in row["docs"]:
            print(f"      it documents what a consumer owes: {doc}")
        trigger = row.get("trigger")
        if trigger is None:
            owed = owed or bool(row["consumers"] or row["docs"])
            if row["docs"] and "trigger" in row:
                print("      no trigger could be read from it (no 'When to sweep' section naming paths) — read it")
        elif trigger["matched"]:
            owed = True
            print(f"      its own trigger fired: {', '.join(trigger['matched'])}")
        else:
            print(f"      its own trigger ({', '.join(trigger['patterns'])}) matches nothing this session wrote here")
    if owed:
        print("  a push here is a deploy there — report it and file it; sweeping their tree is not yours to do")
    else:
        print("  nothing owed by the repos' own triggers; the files compared are the ones written with edit tools")


def _print_superseded(state: dict[str, Any] | None) -> None:
    if state is None:
        return
    print("\n== plans elsewhere naming a source file this session changed ==")
    skipped = state.get("not_searched") or []
    if skipped:
        print(f"  not searched: {', '.join(skipped)} — every package has its own, so a match names no subject")
    unowned = state.get("unowned") or []
    if unowned:
        print(f"  not searched: {', '.join(unowned)} — outside every repository, so no plan can name its repo")
    if not state.get("names"):
        print(f"  none — this session changed no {'other ' if skipped or unowned else ''}source file")
        return
    for row in state["candidates"]:
        print(f"    {row['plan']}")
        print(f"      names: {', '.join(row['names'])}")
    if not state["candidates"]:
        print("  none")
    print(f"  searched: {len(state['searched'])} location(s), this repo's own plans excluded, store mirror included")
    print("  limit: candidates, not a verdict — a plan naming one of these may be about something else")
    print("  limit: a plan elsewhere counts only if a paragraph also names the file's repo; oblique ones are missed")


def _print_processes(procs: dict[str, Any] | None, verbose: bool = False) -> None:
    """A child held by another listed child is counted, not listed: one language server or one
    running command is a chain of launchers. Confirmed 2026-12-23: 23 rows for three trees."""
    if procs is None:
        return
    print("\n== processes ==")
    if not procs.get("available"):
        print(f"  unavailable: {procs.get('why')}")
        return
    children = procs["session_children"]
    if procs.get("harness_pid") is None:
        # The listing ran, but no harness process was found in this process's ancestry, so the set
        # of this session's descendants was never established. Printing 0 there would be a measured
        # zero's twin, which is the one thing this sweep must not produce.
        print("  this session's surviving children: unknown — no harness process in this call's ancestry")
    else:
        print(f"  this session's surviving children: {len(children)}")
    listed = {row["pid"] for row in children}
    tops = children if verbose else [row for row in children if row["ppid"] not in listed]
    if len(tops) < len(children):
        print(f"    {len(tops)} listed, {len(children) - len(tops)} started by one of them — --verbose lists all")
    for row in tops[:15]:
        print(f"    pid {row['pid']:>7} {row['stat']:<4} {row['etimes']:>7}s  {row['args']}")
        print(f"      {_holder(row)}")
    others = procs["watchers_and_servers"]
    print(f"  watchers and servers machine-wide: {len(others)}")
    for row in others[:15]:
        print(f"    pid {row['pid']:>7} {row['kind']:<8} {row['etimes']:>7}s  {row['args']}")
        print(f"      {_holder(row)}")


def _holder(row: dict[str, Any]) -> str:
    """Who holds a process and whether it can be this session's, in one line per row.

    Both facts are what the report reasons about and neither was printed before 2026-09-06, so
    every run that reached step 5's orphan rule went and fetched them by hand.
    """
    orphaned = row.get("orphaned")
    parent = f"parent {row.get('ppid')} {row.get('parent') or '(not in the listing)'}"
    if orphaned is True:
        held = f"ORPHANED — {parent}, so no session holds it"
    elif orphaned is None:
        held = f"holder unknown — {parent}"
    else:
        held = f"held by a live process — {parent}"
    if row.get("started_after_last_activity") is True:
        held += "; started AFTER this session's last activity, so it is not this session's"
    return held


def _is_unreadable(row: dict[str, Any]) -> bool:
    """Held only by processes whose command line this user cannot read: the operating system's or
    another user's, so never something this session started."""
    return bool(row["processes"]) and all(str(p["name"]).startswith("pid ") for p in row["processes"])


def _print_sockets(socks: dict[str, Any] | None, verbose: bool = False) -> None:
    if socks is None:
        return
    print("\n== listening sockets ==")
    if not socks.get("available"):
        print(f"  unavailable: {socks.get('why')}")
        return
    others = [] if verbose else [row for row in socks["listeners"] if _is_unreadable(row)]
    if others:
        print(f"    {len(others)} held by the system or another user — --verbose lists them")
    for row in socks["listeners"]:
        if row in others:
            continue
        flag = "EXPOSED beyond loopback" if row["exposed"] else "loopback"
        who = ", ".join(f"{p['name']}/{p['pid']}" for p in row["processes"])
        print(f"    {row['local']:<28} {flag:<24} {who}")
        for proc in row["processes"]:
            if "ppid" in proc:
                print(f"      {_holder(proc)}")
            if proc.get("is_repo_root") or proc.get("readable_secrets"):
                secrets = ", ".join(proc.get("readable_secrets", [])) or "none by name"
                print(f"      serves {proc['serves']} — repo root, readable: {secrets}")
                print("      a loopback bind narrows the audience; it does not close this finding")


def _print_disk(disks: dict[str, Any] | None) -> None:
    if disks is None:
        return
    print("\n== disk artifacts outside any repo ==")
    for line in disks.get("docker_system_df", [disks.get("docker", "")]):
        print(f"    {line}")
    rows = disks.get("images_in_window", [])
    if rows:
        why = disks.get("images_attribution", "")
        if why == "this session ran docker":
            print(f"  images created during the window, this session's ({len(rows)}):")
        else:
            print(f"  images created during the window, NOT attributable to this session ({len(rows)}):")
            print(f"      ^ {why} — a parallel session is the usual author; do not propose removing these")
        for line in rows:
            print(f"    {line}")


UNPUSHED_SHOWN = 10


def _print_repo(state: dict[str, Any], verbose: bool = False) -> None:
    """Unpushed commits are capped: a branch held back for days carries hundreds, all of them known.
    Confirmed 2026-12-23: 611 rows, 80 KB of a 95 KB sweep, none of them read."""
    print(f"\n== repo {state['path']} ==")
    print(f"  branch {state['branch']} -> upstream {state['upstream']}  (fetch: {state['fetch']})")
    print(f"  dirty: {len(state['dirty'])} path(s)")
    for line in state["dirty"][:10]:
        print(f"    {line}")
    print(f"  unpushed: {len(state['ahead'])} commit(s)")
    shown = state["ahead"] if verbose else state["ahead"][:UNPUSHED_SHOWN]
    for commit in shown:
        print(f"    {commit['sha']} {commit['when']} {commit['author']}: {commit['subject']}")
    if len(shown) < len(state["ahead"]):
        print(f"    + {len(state['ahead']) - len(shown)} older — --verbose lists them")
    if state["ahead"]:
        print("    ^ check who authored these before recommending a push: on a machine running")
        print("      parallel sessions the ahead-count is not necessarily this session's work")
    for path in state["overlap"]:
        print(f"  both sides of a push this session made: {path}")
    if state["overlap"]:
        print("    ^ a correction, or ordinary continued work on a file already published — the path")
        print("      sets cannot tell those apart; read the unpushed commit's diff before reporting")
    for note in state["notes"]:
        print(f"  note: {note}")


def _print_ci(repo: str, result: dict[str, Any]) -> None:
    if not result.get("available"):
        return
    print(f"\n== CI {repo} ==")
    if result.get("error"):
        print(f"  {result['error']}")
    runs = result.get("runs", [])
    elsewhere = result.get("elsewhere", [])
    if not runs and not elsewhere:
        print("  no runs since this session began")
    for run in runs[:8]:
        print(
            f"    {run.get('createdAt')} {run.get('workflowName')} "
            f"{run.get('status')}/{run.get('conclusion')} {str(run.get('headSha'))[:8]}"
        )
    if elsewhere:
        print("  on other branches, at commits this session made:")
    for run in elsewhere[:12]:
        gone = ", deleted on origin as last fetched" if run.get("branch_gone") else ""
        print(
            f"    {run.get('createdAt')} {run.get('workflowName')} {run.get('status')}/{run.get('conclusion')} "
            f"{str(run.get('headSha'))[:8]}  ({run.get('event')} on {run.get('headBranch')}{gone})"
        )
    if result.get("not_green"):
        print(f"  {len(result['not_green'])} run(s) did not succeed — read them before calling this session done")
    if result.get("in_flight"):
        print(f"  {len(result['in_flight'])} run(s) still in flight — perishable, name it in the report")


def _print_store_rows(state: dict[str, Any], key: str, listed_as_repo: bool) -> None:
    """One of the store's four row sets, with the note that says what that state costs."""
    rows = state.get(key) or []
    if key == "unpushed" and rows and listed_as_repo:
        print(f"  unpushed: {len(rows)} commit(s), listed with their timestamps under == repo {state['path']} ==")
    else:
        for line in rows:
            print(f"  {key}: {line}")
    if not rows:
        return
    if key == "dirty":
        print("    ^ every other session is in plan-conveyor' add-a-new-file fallback until this is")
        print("      committed — a live concurrency cost, and the urgent half of this row")
    if key == "unpushed":
        # The cost, printed rather than left to the reader — because the one run that had to
        # supply it invented "no future session gets offered them by absorb", which is false:
        # absorb reads a local directory and plans.py contains no fetch, pull or ls-remote.
        # A row that names only a state gets a consequence invented for it, and a small cost
        # stated cannot be inflated while an unstated one can.
        print("    ^ costs off-machine backup and nothing else: the store is the only copy of")
        print("      plans that live in no repo. Not a handoff failure — absorb reads this")
        print("      directory locally, so a filed plan is already visible to every session here")


def _print_store(state: dict[str, Any], listed_as_repo: bool = False) -> None:
    """`listed_as_repo` says this store's path was also swept as a git repo, so its unpushed commits
    are already printed above with their timestamps. Both sections stay — each note answers a
    question the other does not — but the rows print once. Confirmed 2026-09-18: a store 32 commits
    behind its remote filled about 64 lines of one report with the same 32 shas, and it is the store
    backlog rather than the session that sets how long that gets."""
    print(f"\n== store {state['store']} {state['path']} ==")
    if not state.get("present"):
        print("  not present")
        return
    rows = ("dirty", "unpushed", "changed_by_this_session", "entries_without_provenance")
    for key in rows:
        _print_store_rows(state, key, listed_as_repo)
    others = state.get("changed_by_something_else") or []
    if not (others or state.get("note") or any(state.get(key) for key in rows)):
        # A heading with nothing under it reads as a check that did not run. Confirmed 2026-09-22:
        # a clean store printed its heading and four blank-looking lines of nothing, in a report
        # whose every other section says what it found.
        print("  clean: nothing uncommitted, nothing unpushed, no entry changed")
    if others:
        # A count, not a list. A refresher moving every entry's mtime is the store working as
        # designed, and printing twenty-five names buries the handful that are this session's.
        print(f"  changed_by_something_else: {len(others)} entr(ies) — a refresher, a parallel session, or a script")
    if state.get("changed_attribution"):
        print(f"  attribution: {state['changed_attribution']}")
    if others:
        # The check's own limit, printed next to its result. Attribution is by name-in-argv, so work
        # done inside a script that holds the names itself lands here — under-reported, not absent.
        print("    ^ by name in this session's own commands, so entries a script named only")
        print("      internally are under-reported here. Check before reporting a low count as a small session")
    if state.get("note"):
        print(f"  note: {state['note']}")


def _print_absorb(repo: str, result: dict[str, Any]) -> None:
    queue = result.get("queue") or {}
    pending = queue.get("absorbable") or []
    owed = queue.get("retirements_owed") or []
    if not (pending or owed):
        return
    print(f"\n== plans store, for {repo} ==")
    for item in pending:
        print(f"    filed and not taken: {item.get('name', item)} [{item.get('status', '?')}]")
    for item in owed:
        print(f"    retirement owed: {item.get('name', item)}")


def _print_depends_on(repo: str, tagged: list[dict[str, Any]]) -> None:
    if not tagged:
        return
    print(f"\n== depends_on plans in {repo} ==")
    for row in tagged:
        print(f"    {row['plan']} -> {', '.join(row['targets'])}")
    print("    sort these into the tag's two meanings before reporting readiness for any of them")


def _print_loose_files(payload: dict[str, Any]) -> None:
    """Both headings always print, so "none" and "never looked" stop reading the same."""
    state = payload.get("loose_files")
    if state is None:
        return  # the section was not requested at all
    skipped = None if state.get("available") else f"  skipped: {state.get('why')}"

    def section(heading: str, rows: list[str], limit: str = "", suffix: str = "", scratch: Sequence[str] = ()) -> None:
        print(f"\n== {heading} ==")
        if skipped:
            print(skipped)
        elif not rows and not scratch:
            print("  none")
        for path in rows:
            print(f"    {path}{suffix}")
        if scratch and not skipped:
            print(f"  in a harness scratch directory ({len(scratch)}) — ephemeral by design; attach one only")
            print("  if a plan relies on it as evidence, promote it if its question recurs, else nothing to do:")
            for path in scratch:
                print(f"    {path}")
        if not skipped and limit:
            # Printed whether or not there were rows: an empty result and an unexaminable one look
            # identical otherwise, which is the property this whole sweep exists to refuse.
            print(f"  limit: {limit}")

    section(
        "files written outside every repository",
        payload.get("written_outside_any_repo") or [],
        limit=state.get("limit", ""),
        suffix="   (no diff, no history — attach it, promote it, or say plainly that nothing recovers it)",
        scratch=payload.get("written_to_harness_scratch") or [],
    )
    # Directly under that list rather than beside the generic limit: the number is only useful where
    # the reader is looking at the rows it qualifies.
    if exposure := state.get("exposure", ""):
        print(f"  exposure: {exposure}")
    reads = ", ".join(ALWAYS_LOADED_FILES)
    section(
        "paths this session wrote into files that do not exist",
        payload.get("paths_named_but_missing") or [],
        limit=f"only {reads} are read — a path in a docs page is a description, not an instruction",
    )


# --------------------------------------------------------------------------------------------
# subcommand: claims
# --------------------------------------------------------------------------------------------


def cmd_claims(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """Green-gate sentences said to the user, counted against the masked exits behind them.

    A re-run settles whether the greens were true. It does not touch the fact that they were
    asserted: a session with a non-zero `exit-masked` has usually told the user "gate green" several
    times, each time on evidence a filter had already discarded, and those sentences stand in the
    conversation whatever the re-run says. "Said the gate was green 15 times on masked calls; re-run
    exits 0, so the claims hold" is a footnote; the same sentence ending "re-run exits 1" is a live
    inaccuracy with a reader.
    """
    transcript = resolve_transcript(args.session, args.job, args.expect, Path.cwd())
    every = bash_calls(transcript.entries)
    # Both halves of the ratio describe one window. The denominator used to count the whole
    # transcript while the numerator honoured `--until`, so the harvest's own unpiped calls diluted
    # the rate: confirmed 2026-09-13, `0 of 39` where `audit.py --until` on the same boundary counted
    # 32 — the 7 being the harvest's own boundary, transcript, skills-state, turns, sweep and claims.
    window = [(stamp, command) for stamp, command in every if before(stamp, args.until)]
    masked = [{"timestamp": stamp, "command": command} for stamp, command in window if EXIT_MASKED_RE.search(command)]
    # Every match, not the first per message: a message often makes the claim twice, and an
    # undercount here is the same failure the rule exists to prevent, one level up.
    claims, ci_claims = _green_claims(transcript.entries, args.until)
    total_bash = len(window)
    excluded = len(every) - total_bash
    sampled = masked[: args.samples]
    payload = {
        "transcript": transcript.as_dict(),
        "bash_calls": total_bash,
        "bash_calls_excluded_by_until": excluded,
        "exit_masked": len(masked),
        "green_claims": claims,
        "green_ci_claims": ci_claims,
        "masked_calls": sampled,
    }
    if args.json:
        return payload
    print(f"# transcript: {transcript.path}")
    print(f"# {len(masked)} of {total_bash} Bash calls masked their exit code behind a filter")
    if args.until:
        print(f"#   excluding {excluded} at or after {args.until} — the run's own sweep")
    print(f"# {len(claims)} message(s) told the user a gate or suite was green")
    for claim in claims:
        print(f"    {claim['timestamp']}  {claim['line']}")
    # Reported beside the gate count and never added to it: a CI conclusion is read as JSON, so it
    # is not usually resting on the filtered evidence the pairing above is about.
    print(f"# {len(ci_claims)} message(s) told the user CI was green — counted apart, see below")
    for claim in ci_claims:
        print(f"    {claim['timestamp']}  {claim['line']}")
    for call in sampled:
        print(f"    masked: {call['command'][:160]}")
    if masked and claims:
        # The same order as the body, which reached it a revision earlier: the split is the cheap,
        # stronger exit and the shell check is the branch after it. Printed in the old order, a run
        # that read this block ran a command the body said it did not need — confirmed 2026-09-13,
        # a harvest that followed the body instead and ignored this. The split is pointed at rather
        # than computed here, so `audit.py`'s gate classification keeps one owner.
        print(
            "\nRead the gate/listing split first: `audit.py --session <id> --until <boundary>` prints\n"
            "`exit-masked  n  m wrapped a gate, k a listing`. When m is zero no green claim rested on a\n"
            "masked exit code, whatever the shell does — but read the samples under it before taking\n"
            "that exit, since m comes from a list of gate names and a gate missing from it scores as a\n"
            "listing.\n"
            "\nWhen a masked call did wrap a gate, ask the shell: `setopt | rg pipefail` (zsh) or\n"
            "`set -o | rg pipefail` (bash), as a Bash call in this session — a pipeline under pipefail\n"
            "reports the rightmost non-zero status, so those greens stood on real exit codes and no re-run\n"
            "is owed. The option can be guarded on a harness variable, so a config file is not the answer\n"
            "and neither is another shell. Without it, re-run the repo's own gate unpiped before believing\n"
            "any of those greens, and report the count with the re-run's verdict attached — the claims are\n"
            "in the conversation either way, and the conversation is the one artefact a later commit\n"
            "cannot amend."
        )
    elif not masked:
        print("\nno masked exits: the session's own green results stand on unfiltered evidence")
    if ci_claims:
        print(
            "\nThe CI count is separate on purpose and does not pair with the masked-exit number: a CI\n"
            "conclusion read from `gh run list --json` has no exit code for a pipe to eat. It earns its own\n"
            "check — was the run on the commit you actually pushed, and was it read as JSON rather than\n"
            "watched through a filter."
        )
    return payload


def _green_claims(
    entries: Sequence[dict[str, Any]], until: str | None
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Gate claims and CI claims, kept apart, each sentence counted once.

    Every match rather than the first per message: a message often makes the claim twice, and an
    undercount here is the same failure the check exists to prevent, one level up. One `seen` set
    across both patterns, so a sentence that satisfies each is attributed to the gate count alone
    rather than inflating both.
    """
    seen: set[tuple[str, str]] = set()
    found: tuple[list[dict[str, str]], list[dict[str, str]]] = ([], [])
    for stamp, text in assistant_text(entries):
        if not before(stamp, until):
            continue
        for pattern, into in ((GREEN_CLAIM_RE, found[0]), (GREEN_CI_RE, found[1])):
            for match in pattern.finditer(text):
                line = _claim_line(text, match.start())
                if (stamp, line) in seen:
                    continue
                seen.add((stamp, line))
                into.append({"timestamp": stamp, "text": match.group(0), "line": line})
    return found


def _claim_line(text: str, index: int) -> str:
    start = text.rfind("\n", 0, index) + 1
    end = text.find("\n", index)
    return text[start : end if end != -1 else len(text)].strip()[:200]


# --------------------------------------------------------------------------------------------
# subcommand: filed
# --------------------------------------------------------------------------------------------


# `boundary` is step 0 of every run, so counting those calls counts the harvests. `$H` is the alias
# the skill's own command block uses and a session that copied that block types it literally.
#
# **`(?<!-)` is the whole correctness of this pattern**, because `sweep --boundary <instant>` and
# `claims --until` carry the same word as a *flag*, and `\b` matches happily after a hyphen. Without
# it every sweep counted as a harvest: confirmed 2026-09-08, a session's first real harvest reported
# `harvest #10` off nine `sweep --boundary` calls, and printed the "an earlier harvest filed the
# artifacts below, re-derive each figure" block for eight harvests that never happened. The wrong
# count is the benign half; the instruction it triggers sends a reader looking for filings nobody
# made.
BOUNDARY_CALL_RE = re.compile(r"(?:harvest\.py|\$H)\b[^|;&\n]*(?<!-)\bboundary\b")

# What a filed measurement looks like in a plan: a rate, a labelled count, or a counted noun.
# Deliberately broad, the same choice `GREEN_CLAIM_RE` makes — an extra line is one the agent reads
# and discards, while a missed one is a number left standing at the value the first harvest took.
MEASUREMENT_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s?%"
    r"|\b[a-z][\w./-]*\s?=\s?\d+"
    r"|\b\d+\s+(?:calls|commits|files|plans|sessions|tests|errors|warnings|lines|rows|hits|images)\b",
    re.IGNORECASE,
)

# One record per commit, so `--name-only`'s file list can be split back off its own header. The
# separators are asked for as git's own `%xNN` escapes rather than passed as bytes: an argv element
# may not contain a NUL at all (`ValueError: embedded null byte`, and no test with a fake runner can
# see it), and the ASCII record/unit separators cannot occur in a subject or an author name.
COMMIT_RECORD = "\x1e"
COMMIT_FIELD = "\x1f"
COMMIT_FORMAT = "--format=%x1e%H%x1f%aI%x1f%an%x1f%s"

# What making a commit prints, as opposed to what reading history prints about one: git's own
# `[main 7e23df7] subject` (commit, amend, revert and cherry-pick all share it) and `plans.py
# commit`'s `committed: 8ee9226b2114`. Anchored to a line start, because `git log --oneline` prints
# the same id bare and a session that reads the log to confirm a filing is not the one that made it.
COMMIT_RECEIPT_RE = re.compile(r"^(?:\[[^\]\n]*?\b([0-9a-f]{7,40})\]|committed: ([0-9a-f]{7,40})\b)", re.MULTILINE)

# One hedge for both halves of `filed`: a store commit touching a file this session wrote, and a
# number-bearing line in a plan this session edited, are the same evidence — contact with a file —
# and read as a claim of authorship when printed without it.
UNESTABLISHED = "(authorship unestablished)"


def harvest_runs(entries: Iterable[dict[str, Any]], until: str | None = None) -> list[str]:
    """When this session ran a harvest, from its own `boundary` calls.

    Whether a run is the second harvest of a session is a fact about the transcript, not something
    the agent has to still be holding: the evidence for this whole subcommand is a session whose
    second harvest corrected the first's filed row only because it happened to remember filing it.

    Quoted spans are blanked first, as `store_commits` does for the files a command names: a search
    whose pattern mentions the subcommand is not a harvest. Confirmed 2026-09-28 — a session's first
    harvest was announced as #2, because hours earlier it had run
    `rg -n "harvest.py (boundary|transcript)|…" SKILL.md` while editing this skill.
    """
    return [
        stamp
        for stamp, command in bash_calls(entries)
        if BOUNDARY_CALL_RE.search(QUOTED_SPAN_RE.sub(" ", command)) and before(stamp, until)
    ]


def plan_roots(repos: Sequence[Path]) -> list[Path]:
    """Every directory a plan can be filed into: both plans stores, and each repo's own `plans/`.

    A path test against these roots rather than a `plans` component anywhere in the path — the
    stores are named by config and a repo directory called `plans-something` is not one of them.
    """
    return [path for name, path in _stores() if name.startswith("plans")] + [repo / "plans" for repo in repos]


def _under(path: Path, root: Path) -> bool:
    try:
        return path.expanduser().is_relative_to(root)
    except ValueError:
        return False


WHITESPACE_RE = re.compile(r"\s+")


def measurement_lines(path: Path, written: Sequence[str] = (), limit: int = 6) -> tuple[list[str], list[str]]:
    """The lines in a filed plan that carry a number, split by whether this session wrote them.

    **The whole file used to be sampled, and a plan the session only appended to is shared.**
    Confirmed 2026-09-12 in `repo-tasks`: one section appended to a plan several sessions accumulate,
    and all five sampled lines were other sessions' measurements from five and eighteen days earlier
    — which step 8's "re-derive each measurement it prints and edit the file" sends a harvest to
    correct. Reproduced 2026-09-13 in a second repo by the smallest possible edit, one paragraph. The
    limit made it worse than noise: a long shared plan's first six number lines are its oldest, so
    the lines this session did write were never printed at all.

    `written` is this session's own text for the file (`session_text`), compared with all whitespace
    removed, since the gate reflows prose and re-pads tables after every write. What that cannot
    follow — a formatter changing a character rather than a space, a write through a script — lands
    on the hedged side, which asks the reader to recognise the line rather than claiming it.
    """
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [], []
    mine: list[str] = []
    unestablished: list[str] = []
    for line in text.splitlines():
        if not MEASUREMENT_RE.search(line):
            continue
        key = WHITESPACE_RE.sub("", line)
        (mine if any(key in chunk for chunk in written) else unestablished).append(line.strip()[:200])
    return mine[:limit], unestablished[:limit]


def session_text(entries: Iterable[dict[str, Any]], path: Path) -> list[str]:
    """What this session itself put into one file, whitespace removed: each Write's content, and each
    Edit's runs of lines that its `old_string` did not already hold.

    An Edit's `new_string` repeats the lines around the change so the edit can anchor, and those
    lines are the file's existing text — counting them would claim exactly the neighbouring
    measurement this function exists to disown. A run is kept whole so a reflow joining two of its
    lines still matches; runs are kept apart so a line never matches across the gap between two.
    """
    target = os.path.normpath(str(path))
    chunks: list[str] = []
    for _, block in iter_blocks(entries):
        if block.get("type") != "tool_use" or block.get("name") not in ("Edit", "Write"):
            continue
        payload = block.get("input")
        if not isinstance(payload, dict) or os.path.normpath(str(payload.get("file_path", ""))) != target:
            continue
        if block.get("name") == "Write":
            chunks.append(WHITESPACE_RE.sub("", str(payload.get("content", ""))))
            continue
        old = {line.strip() for line in str(payload.get("old_string", "")).splitlines()}
        run: list[str] = []
        for line in [*str(payload.get("new_string", "")).splitlines(), None]:
            if line is not None and line.strip() not in old:
                run.append(line)
            elif run:
                chunks.append(WHITESPACE_RE.sub("", "".join(run)))
                run = []
    return [chunk for chunk in chunks if chunk]


ABSORBED_SUBJECT_RE = re.compile(r"\babsorb", re.IGNORECASE)


def missing_cause(runner: Runner, path: Path, receipts: Sequence[str]) -> str | None:
    """Why a plan this session wrote is gone, where the history can say so without judgement.

    Two causes, from the commit that deleted it: this session's own, by the same receipt rule
    `store_commits` applies, is a retirement; one whose subject says it absorbed is the landing,
    whoever made it. Anything else stays undetermined. Measured 2026-09-27: an invoke-stubs session
    retired eight plans, and `filed` listed all eight plus one absorption as `MISSING (cause not
    determined)`, leaving nine to be re-derived by reading the session — the common case for a
    well-run session, not the odd one. A rename is not a deletion to git's rename detection, so a
    plan moved elsewhere falls through to undetermined rather than reading as retired — which is
    why `rename_cause` reads a rename from the session's own command before this runs.
    """
    start = path.parent
    while not start.exists() and start != start.parent:
        start = start.parent
    top = git_root(runner, start)
    if top is None:
        return None
    try:
        rel = path.resolve().relative_to(top.resolve()).as_posix()
    except ValueError:
        return None
    ran = runner(["git", "-C", str(top), "log", "-1", "--diff-filter=D", "--format=%H%x1f%s", "--", rel])
    if ran.ok and not ran.out.strip():
        return _never_committed(runner, top, rel)
    if not ran.ok or COMMIT_FIELD not in ran.out:
        return None
    sha, subject = ran.out.strip().split(COMMIT_FIELD, 1)
    if any(sha.startswith(receipt) for receipt in receipts):
        return f"retired by this session ({sha[:9]})"
    if ABSORBED_SUBJECT_RE.search(subject):
        return f"absorbed ({sha[:9]})"
    if LINKS_SUBJECT_RE.match(subject):
        return _moved_by_links(runner, top, rel, sha, receipts)
    return None


# `plans.py links rename` commits one store folder's move as `links: <identity> -> <identity>, ...`.
LINKS_SUBJECT_RE = re.compile(r"links:\s")


def _moved_by_links(runner: Runner, top: Path, rel: str, sha: str, receipts: Sequence[str]) -> str | None:
    """`moved by links rename (<sha>) to <new>`, followed to what became of the new path.

    A pathspec naming only the old path hides the rename's other side, so git reports the `links`
    commit as a deletion; the rename is read from that commit's own file list. Confirmed 2026-11-27:
    a session's `filed` listed four plans `MISSING (cause not determined)`, every one moved from a
    `github.com-personal/<repo>/` folder to `github.com/TheodoreAD/<repo>/` by another session's
    `links rename`, and then absorbed by its repo — the store's `R100` lines said both in one read.
    """
    shown = runner(["git", "-C", str(top), "show", "-M", "--name-status", "--format=", sha])
    if not shown.ok:
        return None
    for line in shown.out.splitlines():
        status, _, paths = line.partition("\t")
        old, _, new = paths.partition("\t")
        if status.startswith("R") and old == rel and new:
            moved = f"moved by links rename ({sha[:9]}) to {new}"
            if (top / new).exists():
                return moved
            later = missing_cause(runner, top / new, receipts)
            return f"{moved}, then {later or 'gone, cause not determined'}"
    return None


NEVER_COMMITTED = "never committed — written and removed before any commit, so no history holds it"


def _never_committed(runner: Runner, top: Path, rel: str) -> str | None:
    """The third cause: no commit on any ref ever touched the path.

    Not a retirement and not an absorption, and the remedy differs from both: nothing in git can
    bring the file back, so the report has to say where its content went or that it is lost.
    Confirmed 2026-11-25: two plans a session wrote on its first day read `cause not determined`
    seventeen days later, and `git log --all` on either path was empty — the work had landed in a
    skill's references and a commit body, and the plans themselves had never been committed.
    """
    ever = runner(["git", "-C", str(top), "log", "-1", "--all", "--format=%H", "--", rel])
    return NEVER_COMMITTED if ever.ok and not ever.out.strip() else None


# `plans.py rename <file> <new-topic>`: the date prefix is kept, so the new name follows from the
# command alone. A topic never starts with `-`, which keeps a flag from being read as one.
RENAME_CALL_RE = re.compile(r"plans\.py\s+rename\s+(\S+)\s+(?!-)([\w.-]+)")
PLAN_DATE_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-")


def plan_renames(entries: Iterable[dict[str, Any]]) -> dict[str, str]:
    """Old plan basename to new, for every `plans.py rename` this session ran."""
    renamed: dict[str, str] = {}
    for _, command in bash_calls(entries):
        for match in RENAME_CALL_RE.finditer(command):
            old = Path(match.group(1).strip("'\"")).name
            prefix = PLAN_DATE_PREFIX_RE.match(old)
            if old.endswith(".md") and prefix is not None:
                renamed[old] = f"{prefix.group(0)}{match.group(2)}.md"
    return renamed


def rename_cause(path: Path, renames: dict[str, str], runner: Runner | None, receipts: Sequence[str]) -> str | None:
    """`renamed by this session to <new>`, following the new name to what became of it.

    **Read from the command, not from git, because the old name may never have been committed.**
    Confirmed 2026-09-28: an ingesta session absorbed a plan, merged a second into it and renamed it
    before its first commit — `plan-conveyor` says to keep the name describing the merged subject —
    and `filed` listed the old name as `MISSING (cause not determined)` beside the new one's
    correctly classified retirement. Both rows were one plan.
    """
    name, seen = path.name, set()
    while name in renames and name not in seen:
        seen.add(name)
        name = renames[name]
    if not seen:
        return None
    final = path.parent / name
    if final.exists():
        return f"renamed by this session to {name}"
    later = missing_cause(runner, final, receipts) if runner is not None else None
    return f"renamed by this session to {name}, then {later or 'gone, cause not determined'}"


def _cause(path: Path, renames: dict[str, str], runner: Runner | None, receipts: Sequence[str]) -> str | None:
    renamed = rename_cause(path, renames, runner, receipts)
    if renamed is not None or runner is None:
        return renamed
    return missing_cause(runner, path, receipts)


def filed_plans(
    entries: Sequence[dict[str, Any]], repos: Sequence[Path], runner: Runner | None = None
) -> list[dict[str, Any]]:
    """Plan files this session wrote, wherever they landed, each with its measurement lines — and,
    given a runner, the cause of any that are gone, where `missing_cause` can read one."""
    receipts = commit_receipts(entries) if runner else []
    renames = plan_renames(entries)
    roots = plan_roots(repos)
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for written in written_paths(entries):
        if written.suffix != ".md":
            continue
        path, root = written, next((r for r in roots if _under(written, r)), None)
        main = None if written.exists() else main_checkout_path(written)
        if main is not None:
            path, root = main
        if root is None or str(path) in seen:
            continue
        seen.add(str(path))
        # The text compared is what this session sent to the path it actually wrote; the file read
        # is wherever that plan lives now.
        mine, unestablished = measurement_lines(path, session_text(entries, written))
        exists = path.exists()
        found.append(
            {
                "path": str(path),
                "root": str(root),
                "exists": exists,
                "written_in_worktree": str(written) if main is not None else None,
                "cause": None if exists else _cause(path, renames, runner, receipts),
                "measurements": mine,
                "measurements_unestablished": unestablished,
            }
        )
    return found


def main_checkout_path(path: Path) -> tuple[Path, Path] | None:
    """Where a plan written in a linked worktree lives once that worktree is gone, and its root.

    `filed` resolves a plan by the literal path the edit tool wrote to, so a plan written inside a
    worktree the session then removed resolved to nothing and dropped out of the count, while the
    file sat on `main` exactly where a reader would look. Confirmed 2026-09-12: a background session
    — which cannot edit the shared checkout, so writes every plan through a worktree — got "plan
    files this session wrote (1)" for at least five. The worktree cannot be asked where its main
    checkout is once it is deleted, so the mapping comes from the path's shape, for both layouts
    `skill-authoring` names: Claude Code's `<repo>/.claude/worktrees/<name>/` and VS Code's sibling
    `<repo>.worktrees/<name>/`. Only a plan under the repo's own `plans/` is mapped.
    """
    parts = path.parts
    for i, part in enumerate(parts):
        if part == ".claude" and parts[i + 1 : i + 2] == ("worktrees",) and len(parts) > i + 3:
            repo, rest = Path(*parts[:i]), parts[i + 3 :]
            break
        if part.endswith(".worktrees") and len(part) > len(".worktrees") and len(parts) > i + 2:
            repo, rest = Path(*parts[:i], part.removesuffix(".worktrees")), parts[i + 2 :]
            break
    else:
        return None
    if not rest or rest[0] != "plans":
        return None
    return repo.joinpath(*rest), repo / "plans"


def store_commits(
    runner: Runner,
    name: str,
    path: Path,
    since: str | None,
    written: Sequence[Path],
    entries: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    """The store's own commits since this session began, each attributed or explicitly not.

    The store is shared, so a commit inside the window is not this session's by virtue of being
    there — the same trap the disk bullet's image rows fell into. Everything it cannot attribute is
    listed under its own heading and never proposed for correction.

    **Written paths alone cannot see a deletion, and a deletion is the commonest way any session
    commits here.** `plans.py absorb --apply` *moves* a plan out of the store into a repo: the
    session writes nothing at the store path, so no `Write` or `Edit` call names it, so a purely
    conservative reading calls the session's own removal commit somebody else's. Confirmed
    2026-09-07 — a session absorbed three plans, committed each removal minutes later, and `filed`
    reported `0 commit(s) this session, 20 from elsewhere` with all three of its own listed under
    `(another session)`.

    That is the one direction the conservative reading was argued to be safe in, and it is worse
    than a mislabelled row: step 8 gives the label authority over what the harvest may then do —
    "a row marked `(another session)` is reported, never edited" — so a harvest following the
    procedure correctly declines to correct its own filings. It is self-concealing in the usual way,
    since `0 commit(s) this session` is a plausible number for a session that did no store work.

    So argv was read as well as write paths, and **both doors over-claimed**, because a path is
    evidence that this session touched a file and never that it made the commit. The write door
    credited a filer with the owning repo's absorption of its plan (2026-09-09, twice) and with
    another session's in-place correction of it (2026-09-10, twice); the command door credited a
    session with an absorption it had only *read* the log of, running the very confirmation step 8
    prescribes (2026-09-12). Each fix to one door had moved the error to the other.

    **Authorship is the commit's receipt in this session's own tool output** — see
    `COMMIT_RECEIPT_RE`. Making a commit prints its id and reading one does not print it that way,
    so no command has to be classified. Measured 2026-09-13 over seven days of this machine's store:
    109 of 110 commits had a receipt in some transcript, none came from a command that was not a
    commit, and every one of the six recorded mis-attributions above resolved to the session that
    really made it. The one without a receipt was a `git commit … | tail -3` that cut the line off.

    A path match without a receipt is kept as its own bucket, `touched`, rather than folded into
    either neighbour: it is the filing that landed elsewhere, the correction someone made to it, the
    log this session read — or this session's own commit through a command whose output did not
    show it. The ordering proviso still applies to the command door (`_named_before`). What matches
    nothing is reported as unattributed rather than as another session's, because that is the only
    claim the evidence supports.
    """
    state: dict[str, Any] = {"store": name, "path": str(path)}
    if not path.is_dir() or not (path / ".git").exists():
        state["present"] = False
        return state
    state["present"] = True
    if not since:
        state["note"] = "no session start: pass --since, or a transcript the script can date"
        return state
    ran = runner(["git", "-C", str(path), "log", f"--since={since}", "--name-only", COMMIT_FORMAT])
    if not ran.ok:
        state["error"] = ran.err.strip() or f"git log exited {ran.code}"
        return state
    mine = {os.path.normpath(str(p)) for p in written}
    receipts = commit_receipts(entries)
    # Paired with their instants, because naming a file is not enough — see `_named_before`.
    named = [(as_instant(stamp), QUOTED_SPAN_RE.sub(" ", command)) for stamp, command in bash_calls(entries)]
    commits: list[dict[str, Any]] = []
    for chunk in ran.out.split(COMMIT_RECORD):
        lines = [line for line in chunk.splitlines() if line.strip()]
        if not lines:
            continue
        header = lines[0].split(COMMIT_FIELD)
        if len(header) != 4:
            continue
        sha, when, author, subject = header
        files = lines[1:]
        made = any(sha.startswith(receipt) for receipt in receipts)
        wrote = any(os.path.normpath(str(path / f)) in mine for f in files)
        mentioned = _named_before(files, when, named)
        commits.append(
            {
                "sha": sha[:9],
                "when": when,
                "author": author,
                "subject": subject,
                "files": files,
                "this_session": made,
                "touched": not made and (wrote or mentioned),
                "evidence": "reported making it"
                if made
                else "wrote a file in it"
                if wrote
                else "named a file in a command"
                if mentioned
                else "",
            }
        )
    state["commits"] = commits
    state["attribution"] = (
        "a commit is this session's when its own output reported making it; "
        "writing or naming a file in it establishes contact, not authorship"
        if entries
        else "no transcript: nothing here is attributable, whatever the timestamps say"
    )
    return state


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


def _named_before(files: Sequence[str], when: str, commands: Sequence[tuple[datetime | None, str]]) -> bool:
    """Whether this session named one of a commit's files in a command that ran *before* it.

    **The ordering is the whole check, and leaving it out was a false positive on this function's
    own first live run, 2026-09-08.** A bare name match attributed two commits a parallel session
    made at 00:18 and 00:20 to this session, because this session ran `absorb --only <file>` on the
    same filenames at 00:45. Both sessions legitimately name the same plan; only one of them made
    each commit, and a command cannot have caused a commit that already existed when it ran.

    That is the exact error the write-path-only version was guarding against, arriving through the
    door opened to fix its opposite — so the two evidence sources are not interchangeable and this
    one needs the timestamp the other never did.

    Unparseable on either side means no attribution, which keeps the original conservative default
    where the ordering cannot be established.
    """
    stamp = as_instant(when)
    if stamp is None:
        return False
    names = [Path(f).name for f in files if Path(f).name]
    # The basename rather than the full path: a plan filename carries its own date and topic
    # (`2026-09-07-stub-authoring-skill.md`), so a substring hit is evidence, and it matches however
    # the command spelled the directory in front of it.
    return any(
        moment is not None and moment <= stamp and any(name in command for name in names)
        for moment, command in commands
    )


def cmd_filed(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """What this session has already written into a plans store, and how many harvests wrote it.

    A harvest's report dies with the terminal; the plans it filed do not. So a second harvest owes
    the first one's artifacts a correction, and this is where it finds them rather than remembering
    them. Confirmed 2026-09-07: two harvests of one session 2h40m apart, the first filing an
    adherence row of `n=211 chain=36% head/tail=20%` that the whole session measured at
    `n=306 chain=44% head/tail=27%` — every rate moved, because a mid-session row is a *prefix* of
    the session and the last third was a different kind of work.
    """
    transcript = resolve_transcript(args.session, args.job, args.expect, Path.cwd())
    entries = transcript.entries
    since = args.since or transcript.started
    repos = _touched_repos(runner, args.repo, entries)
    written = written_paths(entries)
    runs = harvest_runs(entries, args.until)
    plans = filed_plans(entries, repos, runner)
    stores = [
        store_commits(runner, name, path, since, written, entries)
        for name, path in _stores()
        if name.startswith("plans")
    ]

    payload = {
        "transcript": transcript.as_dict(),
        "session_started": since,
        "harvest_runs": runs,
        "plans_written": plans,
        # The same seam `sweep` states on its write-path rows. This list is the one step 8 opens the
        # report with, and without these two lines it read as complete: an ingesta session listed 11
        # plan files of about 30 it touched, most through `git rm` and heredoc edits (2026-09-29).
        "plans_written_limit": SUBPROCESS_SEAM,
        "plans_written_exposure": inline_script_exposure(entries),
        "stores": stores,
    }
    if args.json:
        return payload
    _print_filed(payload, getattr(args, "verbose", False))
    return payload


def _print_filed(payload: dict[str, Any], verbose: bool = False) -> None:
    transcript = payload.get("transcript", {})
    print(f"# transcript: {transcript.get('path')}")
    print(f"# session started: {payload.get('session_started')}")
    runs = payload.get("harvest_runs") or []
    if not runs:
        print("# no `boundary` call in this transcript — step 0 has not run, or it has not flushed yet")
    else:
        print(f"# harvest #{len(runs)} of this session; step-0 boundaries at: {', '.join(runs)}")
    if len(runs) > 1:
        print(
            "# an earlier harvest filed the artifacts below. A measurement taken then is a PREFIX of\n"
            "# this session, not a smaller version of it — re-derive each figure and correct the file\n"
            "# before writing the delta report. The report is the cheap half; the file is the durable one."
        )
    _print_plans_written(payload)
    for state in payload.get("stores") or []:
        _print_store_commits(state, verbose)


def _print_plans_written(payload: dict[str, Any]) -> None:
    plans = payload.get("plans_written") or []
    print(f"\n## plan files this session wrote ({len(plans)})")
    hedged = False
    # A plan this session retired and one another repo absorbed are both "written here, now gone",
    # and only the second owes a correction. The label names a cause only where the deleting commit
    # establishes it (`missing_cause`), and otherwise states the absence and nothing more, as
    # `(not attributed)` does; the footer says what each cause asks of the reader.
    missing = False
    for plan in plans:
        mark = "" if plan.get("exists") else f"  MISSING ({plan.get('cause') or 'cause not determined'})"
        missing = missing or not plan.get("exists")
        print(f"    {plan['path']}{mark}")
        if plan.get("written_in_worktree"):
            print(f"        written as {plan['written_in_worktree']}, a worktree since removed")
        for line in plan.get("measurements") or []:
            print(f"        {line}")
        for line in plan.get("measurements_unestablished") or []:
            print(f"        {UNESTABLISHED} {line}")
            hedged = True
    if missing:
        print("    MISSING is only 'this session wrote it and it is gone', and the cause decides the remedy:")
        print("    a plan retired by this session needs nothing; one absorbed out of a store into its repo")
        print("    is corrected there by a new filing; anything else, find where it went before naming it")
    if hedged:
        print(f"    lines marked {UNESTABLISHED} are in a plan this session wrote to, but not in anything")
        print("    it wrote there: re-derive the unmarked ones. Not this session's to correct — unless you")
        print("    recognise one as yours through a write this check cannot see, and then say so")
    if limit := payload.get("plans_written_limit"):
        print(f"  limit: {limit}")
    if exposure := payload.get("plans_written_exposure"):
        print(f"  exposure: {exposure}")


# How many `(not attributed)` store commits `filed` prints before folding the rest into a count. The
# rows are worth seeing — a parallel session may be working on the same files — but on a session
# resumed after days they are a wall: ~190 to find this session's 3, and 116 to find 1 (2026-09-27).
# Newest first, so the ones kept are the ones most likely to be live.
UNATTRIBUTED_SHOWN = 10


def _print_store_commits(state: dict[str, Any], verbose: bool = False) -> None:
    print(f"\n## store {state['store']}: {state['path']}")
    if not state.get("present"):
        print("    not present")
        return
    for key in ("note", "error"):
        if state.get(key):
            print(f"    {key}: {state[key]}")
    commits = state.get("commits") or []
    ours = [c for c in commits if c["this_session"]]
    touched = [c for c in commits if c.get("touched")]
    theirs = [c for c in commits if not c["this_session"] and not c.get("touched")]
    print(
        f"    {len(ours)} commit(s) this session, {len(touched)} of authorship unestablished, "
        f"{len(theirs)} not attributable, since session start"
    )
    if state.get("attribution"):
        print(f"    ^ {state['attribution']}")
    for commit in ours:
        print(f"    {commit['sha']}  {commit['when']}  {commit['subject'][:100]}")
    for commit in touched:
        print(f"    {UNESTABLISHED} {commit['sha']}  {commit['when']}  {commit['subject'][:100]}")
        print(f"        ^ this session {commit['evidence']}")
    if touched:
        # The label names the evidence rather than an outcome. "Your filing, absorbed elsewhere" is
        # right for one of the recorded shapes and wrong for the other two — a correction made in
        # place, and a log this session only read — so a label naming the outcome needs as many
        # labels as there are outcomes.
        print(f"    rows marked {UNESTABLISHED} touch a file this session wrote or named, but no output of")
        print("    its own reported making them: often the owning repo absorbing or correcting a filing, which")
        print("    means it landed. Not this session's output to count or to correct — unless you know one is")
        print("    yours through a command whose output did not show the commit, and then say so")
    _print_unattributed(theirs, verbose)


def _print_unattributed(theirs: list[dict[str, Any]], verbose: bool) -> None:
    shown = theirs if verbose else theirs[:UNATTRIBUTED_SHOWN]
    for commit in shown:
        print(f"    (not attributed) {commit['sha']}  {commit['when']}  {commit['subject'][:100]}")
    if len(shown) < len(theirs):
        print(f"    + {len(theirs) - len(shown)} older (not attributed) — --verbose lists them")
    if theirs:
        # Deliberately not "(another session)". The evidence establishes only that nothing tied the
        # commit to this session, and the two readings — somebody else's work, versus this session's
        # through a door the check cannot see — call for opposite next steps.
        print("    rows marked (not attributed) may be another session's live work: report, do not edit.")
        print("    If one is yours through a path this check cannot see, say so rather than assuming either way")


# --------------------------------------------------------------------------------------------
# cli
# --------------------------------------------------------------------------------------------


def _add_transcript_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--session", help="session id or transcript path")
    parser.add_argument("--job", help="background job id, whose state.json names the real transcript")
    parser.add_argument(
        "--expect",
        help="a string this session definitely produced; selects the transcript when no id is given, "
        "and verifies it when one is",
    )


def build_parser() -> argparse.ArgumentParser:
    # The shared flags are on a parent parser rather than on the top-level one, so
    # `harvest.py turns --json` works. With them declared only above the subcommand, argparse
    # accepts them only *before* it — which reads as the flag having been ignored.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output instead of the report")
    common.add_argument("--boundary", help="the step 0 instant, echoed back so a report says which one is in force")

    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[common],
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("boundary", parents=[common], help="print the step 0 instant — the harvest's first command")

    transcript = subparsers.add_parser(
        "transcript", parents=[common], help="resolve THIS session's transcript and say how"
    )
    _add_transcript_flags(transcript)

    turns = subparsers.add_parser("turns", parents=[common], help="user turns and AskUserQuestion answers, in order")
    _add_transcript_flags(turns)
    turns.add_argument("--chars", type=int, default=0, help="cap each turn's text (0 = whole text, the default)")
    turns.add_argument("--all", action="store_true", help="include slash-command wrappers and meta turns")

    skills = subparsers.add_parser(
        "skills-state", parents=[common], help="installed copy vs checkout, dirt, unpushed work, moves"
    )
    skills.add_argument(
        "--skill", action="append", help="skill name; repeatable, ADDED to the ones a harvest uses (--all replaces)"
    )
    skills.add_argument("--all", action="store_true", help="every skill in the checkout")
    skills.add_argument("--checkout", help="path to the agent-skills checkout")
    skills.add_argument("--installed", help="installed skills root (default ~/.agents/skills)")
    skills.add_argument(
        "--since",
        help="override the session start this resolves for itself; for a harness exporting no id, "
        "or to audit a window that is not this session's",
    )
    _add_transcript_flags(skills)

    sweep = subparsers.add_parser(
        "sweep", parents=[common], help="processes, sockets, disk, git, CI, stores — one report"
    )
    _add_transcript_flags(sweep)
    sweep.add_argument("--repo", action="append", default=[], help="add a repo the transcript cannot show")
    sweep.add_argument("--since", help="session start (default: the transcript's first timestamp)")
    sweep.add_argument("--no-fetch", action="store_true", help="skip git fetch (offline, or no ssh agent)")
    sweep.add_argument("--checkout", help="path to the agent-skills checkout, for plans.py")
    sweep.add_argument(
        "--verbose", action="store_true", help="list every row, including those folded into a count line"
    )
    sweep.add_argument(
        "--only",
        action="append",
        choices=["processes", "sockets", "disk", "repos", "ci", "stores", "plans", "paths", "scans"],
        help="run only these sections; repeatable",
    )

    claims = subparsers.add_parser(
        "claims", parents=[common], help="green-gate assertions made to the user, and the masked exits"
    )
    _add_transcript_flags(claims)
    claims.add_argument("--until", help="ignore anything at or after this instant (the boundary)")
    claims.add_argument("--samples", type=int, default=8, help="masked commands to print (default 8)")

    filed = subparsers.add_parser(
        "filed", parents=[common], help="what an earlier harvest in this session already filed, and where"
    )
    _add_transcript_flags(filed)
    filed.add_argument("--since", help="session start (default: the transcript's first timestamp)")
    filed.add_argument("--until", help="ignore harvest runs at or after this instant (the boundary)")
    filed.add_argument("--repo", action="append", default=[], help="add a repo the transcript cannot show")
    filed.add_argument(
        "--verbose",
        action="store_true",
        help=f"list every unattributed store commit, not only the newest {UNATTRIBUTED_SHOWN}",
    )
    return parser


COMMANDS = {
    "boundary": cmd_boundary,
    "transcript": cmd_transcript,
    "turns": cmd_turns,
    "skills-state": cmd_skills_state,
    "sweep": cmd_sweep,
    "claims": cmd_claims,
    "filed": cmd_filed,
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
