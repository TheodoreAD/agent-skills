"""Start, read, close and reopen Claude Code sessions that work for this one, as tabs in the Herdr app.

    sessions.py start docs-fix --folder ~/projects/app --kind build --worktree --task-file brief.md
    sessions.py start docs-fix-2 --folder ~/projects/app --again docs-fix --task-file brief.md
    sessions.py start app --keeper --folder ~/projects/app   # the one session that stays in its main folder
    sessions.py list --folder ~/repo      # who works there, for whom and on which plan
    sessions.py review --since 2026-01-01 # waits, verdicts, technicalities and proposals, from the line kept per job
    sessions.py seat app                  # an open session in the main folder becomes its keeper
    sessions.py fresh app                 # a new conversation in the keeper's seat
    sessions.py head-office               # this session's tab says that it is the head office
    sessions.py handover docs-site --folder ~/projects/app --kind judge --file plans/docs.md
    sessions.py list                      # the sessions this one started, and what keeps each open
    sessions.py read docs-fix             # its last reply, and the mark that `close` asks for
    sessions.py close docs-fix --read 1a2b3c4d --verdict enough --left "macOS untested: plans/ci.md"
    sessions.py rest docs-fix --until-merged pr/docs     # or --for "<what>": it waits, so it is not named again
    sessions.py driver                    # run by a started session: where its driver is reached now
    sessions.py job                       # what this session started and how it stands, for after a compaction
    sessions.py adopt docs-fix            # drive one whose own starter is gone
    sessions.py finish                    # the job is over: refuses while one is open, prints what is left
    sessions.py tidy                      # close what other sessions started and nobody will close any more
    sessions.py tree                      # who started whom, over every job that is not finished
    sessions.py tree --since 2026-12-01   # the ledger: finished jobs too (--why, --left for more)
    sessions.py reopen docs-fix           # the same conversation in a new tab, closed or lost
    sessions.py space new probe           # a space of its own for trials; `space tab`, `space close`
    sessions.py ask "Which port?" --choice 80 --choice 8080 --recommend 2 --blocks "the server" --otherwise "it waits"
    sessions.py ask --here "Type yes: may I merge?" --title "Merge"   # its own tab shows that it needs the user
    sessions.py questions                 # what waits for the user, over every job, blocking ones first
    sessions.py settle 3f9c --answer "8080, 80 is taken"     # or --filed <plan>, or --moot <why>
    sessions.py show                      # tabs for sessions started with `claude --bg`, which have none
    sessions.py rivals                    # is something else already driving agents here?
    sessions.py room                      # how many agents run now, and whether one more expensive one may start
    sessions.py wait                      # ends when a session needs this one, or a limit is near
    sessions.py usage                     # which models and efforts agents really got, and how they did

Each session is an ordinary Claude Code session in its own tab, in the space of the repository it works
in, with this session recorded as its parent. The person's view never moves.

`handover` starts one that owns its job from then on. Nobody drives it: it asks the person, `list` and `finish`
of this session leave it alone, and `close` wants the person's word (--user-asked). It goes by `tidy` once its
job is done and the person has read its last reply. The handover is a file that git holds, so that it outlives
this session. --take gives it a session this one started. With --succeed it follows this one as driver: it takes
every open session, the questions and what `wait` has said, and `job` there lists what still hangs on the old one.

Both get the new session ready first. With --worktree the script makes the worktree from --base, runs the
repository's setup command in it (`uv run inv dev-env.setup` where there is a repo-tasks.toml, `uv sync` where
there is a uv.lock), and puts the project's .venv on the session's PATH. Its file tools refuse to write outside
its folder, apart from the plans store and what `writable` in the [start] table of the config file lists.
Neither crosses the border of a client root, as plan-conveyor's config names them under [activity].

A keeper (`start --keeper`) is the one session that stays in a repository's main folder. `tidy`, `finish` and
`wait` do not treat it as something to close, `list` and `room` name it, it takes a place only while it works, and
`close` wants the person's word (--user-asked). It may start sessions itself.

`close` ends a session only when nothing speaks against it, and says what does: it is still working, it has
said something since you read it, the person typed into it, pinned it or is looking at it, or its worktree
holds work that exists nowhere else. An ignored file counts as such unless the main checkout has the same one,
or a command makes it again: the environments and caches every repository has, and what this one names in
`.worktree-rebuildable` on its default branch, as for `leftovers.py`. It never forces. The conversation stays
on disk. It asks what the session leaves undone (--left, once for each, with the file that says so, or
--nothing-left).

Where the session-harvest skill is installed beside this one, `close` also wants the session to have said of
each thing it made outside its project whether it is worth keeping (`closing.py` there). What it answered for
goes with it. --unreviewed goes past that and leaves the files. It wants too that the session ran that skill
since its last work, since nobody reopens one to ask what it knew; --unharvested '<why>' goes past that.
Typing into a session does not make it the person's to clean up. Once what they asked there is done, --answered
closes it. If they have not seen the answer (Herdr's `herdr.seen` label), or it is less than half an hour old,
their words and the last reply go onto Crowley first, plan-conveyor's page; where that is not installed beside
this skill or does not take them, the session stays open until they have seen it.

`tidy` closes what an agent started and nobody else will: the session that started it has ended, or finished its
job with --later, or has not come back to it for a day; and a session that was handed its job and is done with it.
What it may not close, it names. Where the starter is gone, the next session that starts or closes one in that
repository becomes its starter, and has to settle it before `finish`.
The same checks hold as for `close`, and it must have ended its last reply with a list headed LEFT, which goes
into its record. What the person may still want to read there goes onto Crowley too. A session that was handed
its job waits until they have seen it. `start`, `handover`,
`close` and `finish` do this too, so nothing has to run on a timer. A session the person opened is never touched:
only those recorded here are.

`close` and `finish` then clear away the worktrees that agents left in the job's repositories, with the
`leftovers.py` of the session-harvest skill where that is installed beside this one, and print its one line.
It removes only what is provably of no use, and whatever happens there does not change how they end.

Four choices of model and effort: haiku, sonnet or opus on medium, and opus on xhigh. --kind picks among
the first three (`start --help` has the questions), --again takes the one above what fell short, and only that or
the user reaches the fourth. --model and --effort still name one of the four, Opus with --why; another one, up to
xhigh, only when the user named it: --user-choice. `close` records whether the choice was enough, and `usage`
counts that by choice and by kind.

`start` refuses while another way of driving agents is active in this session: a skill of another
orchestrator that was loaded, a tool that started this session as its worker, or Claude Code's agent teams.
It also refuses an expensive session when `room` finds none; --over-limit goes past that.

`room` counts what runs, over every session on this machine; nobody has to sign in or out. Expensive is every
model above the cheapest, and any agent with a worktree of its own, because it edits and runs tests. The limits
are the [limits] table of ~/.config/parallel-agents-taudelta/config.toml ($XDG_CONFIG_HOME honoured):
expensive-per-driver (4), expensive-on-machine (8) and cheap-models (["haiku"]). It exits 1 when no more may
start. It holds no place: two sessions that ask in the same second may both go ahead.
With by-pace = true there, the weekly usage window decides: no place while it is spent faster than it lasts, and
double the places while it is spent slower. `room` says the pace either way, and `wait` says when it turns.

`room` also says how much of the 5-hour and the weekly usage window is spent, and how full the context of this
session and of each it started is, where 100 % is the point of compaction. `wait` runs in the background and ends
with what is new: a session needs this one (below), the user typed into one, the 5-hour window passes --window
(95) or has reset, or the context of a session it started passes --context (85; `--context <name>=93` for one
session, this one included). `wait --own` looks at this session's context alone, with a mark of 75. It says a
thing once, also when it is started again: what it said is in told/<session>.json beside the records, and --again
passes over that. With --reset it waits for the reset alone. Exit 1: nothing happened in --hours (6). Both read
what Claude Code gives to a status line command, which only a status line can write down:
the whole JSON from its standard input, as <session id>.json in ~/.cache/claude-status ($XDG_CACHE_HOME
honoured). Without these files `room` leaves the lines out and `wait` has only the sessions to look at.

A session works, asks, is finished, rests, has stopped or is gone. `room`, `list` and `wait` name one of this job
that nobody has settled, ten minutes after its last word: it ended its reply with the list headed LEFT and is not
closed, it stopped without that list and without writing to anybody, or its process is gone; and after one minute,
if its last reply ends with a question that it sent to nobody. One that waits for its own background command or for
an answer to a message is given two hours. `rest --for` says that it waits for something, until it delivers again
or `rest --over`, and so does its own line "RESTING: <why>, until <what>". `rest --until-merged` ends by itself
once the remote's develop or default branch holds that branch, squashed or not.

`wait` also says at once when a session it saw running has no process any more and nothing here ended it; the
head office hears it of every job's, drivers included. A newer `wait` of the same session and kind (plain,
--own, --reset) ends the older one. It reads each transcript once and then only what was added, and keeps how far
it got in digests/ beside the records: places and ids, no words.

`ask --here` is for a session that only the user's own typing in its tab can let go on, such as after the
permission check refused a step. It works for a started session too, and the question is its own, not its
driver's. It is settled by the first thing the user types there, once any command here looks: `settle` does it at
once. While it is open, `wait` does not name that session and `close` refuses.

`tree` is the ledger: who started whom, on what, how it did, its subagents, and its share of what the sessions
shown cost, by the same status files, with the totals by model first.

Runs `hc`, `herdr-app`, `claude agents`, `git`, `gh` (was a commit's pull request merged?) and a new worktree's
setup command; reads session transcripts
under ~/.claude/projects, the headers of installed skills and plan-conveyor's config;
writes one JSON record per session, question, trial space and waiting `wait`, one settings file per session and
what `wait` has said, under
~/.local/state/parallel-agents-taudelta
($XDG_STATE_HOME honoured). Stdlib only.

Exit codes: 0 done, 1 refused or not possible, with the reasons printed, 2 argparse usage, 3 Claude Code,
Herdr or git could not be asked.
"""

import argparse
import filecmp
import fnmatch
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import tomllib
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import suppress
from datetime import UTC, date, datetime, timedelta
from itertools import islice, pairwise
from pathlib import Path
from typing import Any, NamedTuple

import jobs

Runner = Callable[[Sequence[str]], str]
Record = dict[str, Any]

NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")  # what `hc run --name` takes
ATTACH = re.compile(r"\battach\b['\"\s]+([0-9a-f]{6,})")
# The combinations worth their price, cheapest first; what was left out and why is in references/rationale.md.
# The last is never a first pick: `--again` reaches it, from the one below it that fell short.
CHOICES = (("haiku", "medium"), ("sonnet", "medium"), ("opus", "medium"), ("opus", "xhigh"))
# The kind of work picks the model: the first question answered yes. In the order they are asked.
KINDS = {
    "look-up": (CHOICES[0], "does it change nothing, and is the answer easy to check?"),
    "judge": (
        CHOICES[2],
        "must it settle what nobody has decided: a design, a merge where two changes contradict each other, a review"
        " against decisions?",
    ),
    "build": (CHOICES[1], "everything else, releases and ordinary merges among it"),
}
KIND_HELP = "\n".join(
    [
        "The kind of work picks model and effort: the first of these answered yes.",
        *(
            f"  {number}. --kind {kind:8} {question}  ({model} on {effort})"
            for number, (kind, ((model, effort), question)) in enumerate(KINDS.items(), 1)
        ),
        f"{CHOICES[-1][0]} on {CHOICES[-1][1]} is never a first pick: --again <session> takes the choice above the one"
        " that fell short.",
        "Twice short: ask the user. What cannot be undone picks a guard, never a model.",
    ]
)
USER_EFFORTS = ("low", "medium", "high", "xhigh")  # max is never used, whoever asks
VERDICTS = ("enough", "fell-short", "more-than-needed")
# How a skill that drives other agents describes itself: what it does, and to whom.
DRIVES = re.compile(
    r"\b(orchestrat|coordinat|delegat|dispatch|spawn|swarm|fleet|fans? out|hands? (a|off|work)\b|control herdr\b)",
    re.IGNORECASE,
)
WHOM = re.compile(r"\b(agents?|sessions?|workers?|panes?)\b", re.IGNORECASE)
# Set in every terminal the named tool opens for an agent.
HOSTS = {
    "FM_HOME": "firstmate",
    "GT_ROLE": "Gas Town",
    "ORCA_TERMINAL_HANDLE": "Orca",
    "AO_SESSION_ID": "Agent Orchestrator",
}
START_SECONDS = 40
FRESH_SECONDS = 180  # until a new conversation has answered once
CROWLEY = Path(__file__).resolve().parents[2] / "plan-conveyor" / "scripts" / "crowley.py"
LEFTOVERS = Path(__file__).resolve().parents[2] / "session-harvest" / "scripts" / "leftovers.py"
CLOSING = LEFTOVERS.with_name("closing.py")
HARVEST = CLOSING.parent.with_name("SKILL.md")  # where it is installed, `close` wants a harvest first
FILE_EDITS = ("Edit", "Write", "NotebookEdit")
LEFTOVERS_SECONDS = 300  # a first run may have many old worktrees to walk and delete
# How a new worktree gets its environment: the first of these files that it holds decides.
SETUP = (("repo-tasks.toml", ("uv", "run", "inv", "dev-env.setup")), ("uv.lock", ("uv", "sync")))
SETUP_SECONDS = 600
LOCK = "sessions.py: {}"  # why a worktree made here is locked
TAB_TITLE_LENGTH = 24  # for a new session; about 14 letters show in Herdr. Older records may hold longer ones
RESTING = ("idle", "done")
OWN_MARK = 75.0  # per cent of what fits before a compaction, at which a session saves
# The wait a session keeps on its own context. Alone on its line: chained to other work, it is that work.
OWN_WAIT = re.compile(r"""^[^;&|\n]*(?:& )?[^;&|\n]*sessions\.py["']?\s+(?:wait|watch)\s[^;&|\n]*--own\b[^;&|\n]*$""")
# How long a session has rested before it is closed: after an answer to the person, when nobody is left to close
# it, and when the one that started it still runs but may have forgotten it.
ANSWERED_SECONDS, ABANDONED_SECONDS, FORGOTTEN_SECONDS = 30 * 60, 60 * 60, 24 * 60 * 60
AGAIN_SECONDS = 4 * 60 * 60  # after which what nobody settled is said once more: said once, it was forgotten
UNSEEN_ONLY = "the person typed into it and has not seen the answer yet"
JUST_ANSWERED = "the person typed into it, and its last reply is less than half an hour old"
LEFT = re.compile(r"^[ \t#*_]*LEFT\b[*_ \t]*:?[*_ \t]*(.*)$", re.MULTILINE)
# Ignored folders that a setup command or a test run makes again. Anything else ignored may be the only copy.
REGENERATED = {
    ".venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".pyrefly_cache",
    ".hypothesis",
}
REBUILDABLE_FILE = ".worktree-rebuildable"  # what else a repository can make again, a line for each
# Before a tab's title, and outside its count of letters: things of a shop, since each session has a creature of
# its own. Both drew in colour and at one width in Herdr on 2026-12-27; a bell that rings reads as a notification.
KEEPER_SIGN, OFFICE_SIGN = "\U0001f5dd\ufe0f", "\U0001f3e2"
OFFICE_TITLE = f"{OFFICE_SIGN} Head office"
FOREMAN_TITLE = "\U0001f3d7\ufe0f Foreman"  # runs a crew in one repository's main folder, and keeps it
TAKEOVER_AIM = 100_000  # tokens a driver holds once it has taken over: a guess until more takeovers are measured


class Unavailable(Exception):
    """A program this script asks is missing, or answered with an error."""


class Refused(Exception):
    """The request was understood and is not carried out. Each argument is one reason."""


# --- asking other programs ---------------------------------------------------------------------------


def run(command: Sequence[str]) -> str:
    program = shutil.which(command[0])
    if program is None:
        raise Unavailable(f"{command[0]} is not installed")
    seconds = 300 if "worktree" in command else 30  # a big repository takes its time to check out
    try:
        done = subprocess.run(
            [program, *command[1:]],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise Unavailable(f"{command[0]} did not answer in {seconds} seconds") from error
    if done.returncode != 0:
        said = (done.stderr.strip() or done.stdout.strip() or "no message").splitlines()
        raise Unavailable(f"{' '.join(command[:3])}: {' '.join(said)}")
    return done.stdout


def ask(runner: Runner, *command: str) -> Any:
    try:
        return json.loads(runner(command))
    except json.JSONDecodeError as error:
        raise Unavailable(f"{' '.join(command[:3])} did not print JSON") from error


def claude_sessions(runner: Runner) -> dict[str, dict[str, Any]]:
    """The sessions with a running process, by session id."""
    rows = ask(runner, "claude", "agents", "--json")
    found = {row["sessionId"]: row for row in rows if row.get("sessionId") and row.get("pid")}
    for session, row in found.items():
        if row.get("status") == "busy" and only_waits_for_itself(session, row):
            found[session] = {**row, "status": "idle", "own_wait": True}
    return found


def process_file(row: dict[str, Any], session: str) -> dict[str, Any]:
    """The small file Claude Code keeps of each process, which it does not document: empty where that is not so."""
    try:
        said = json.loads((config_folder() / "sessions" / f"{row.get('pid')}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return said if isinstance(said, dict) and said.get("sessionId") == session else {}


def only_waits_for_itself(session: str, row: dict[str, Any]) -> bool:
    """`claude agents` calls a session busy while any background command runs; its own file says `shell` then.
    One whose only command is the wait on its own context has nothing left to do."""
    if process_file(row, session).get("status") != "shell" or (path := transcript(session)) is None:
        return False
    _, running, own = commands_of(path)
    return bool(own) and running <= own


def spaces(runner: Runner) -> list[dict[str, Any]]:
    return ask(runner, "herdr-app", "ls")["spaces"]


# --- records -----------------------------------------------------------------------------------------


def state_folder(kind: str = "sessions") -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "parallel-agents-taudelta" / kind


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def save(record: Record) -> None:
    write(state_folder() / f"{record['session']}.json", record)
    if record.get("state") == "closed":
        keep_job(record)


# --- the data of every job: one line, written by whatever closes it --------------------------------------


def jobs_file(folder: str) -> Path:
    """Where the lines of a folder's jobs stand. Each client's root has a file of its own."""
    root = client_root(folder)
    apart = f"-{hashlib.sha256(root.encode()).hexdigest()[:8]}" if root else ""
    return state_folder("jobs") / f"jobs{apart}.jsonl"


def job_line(record: Record, filled: bool = False) -> dict[str, Any]:
    path = transcript(record["session"])
    questions = [q for q in records("questions") if q.get("session") == record["session"]]
    return jobs.line(record, turns(path) if path else (), questions, spent(record, statuses()).cost, filled)


def keep_job(record: Record) -> None:
    try:
        jobs.keep(jobs_file(record["folder"]), job_line(record))
    except (OSError, ValueError, KeyError, TypeError) as error:  # the data never costs the command its work
        print(f"the job's line was not kept: {error}", file=sys.stderr)


def commits_behind(runner: Runner, folder: str) -> int | None:
    """Of a main folder. Some old records name a worktree as theirs, which is not one."""
    with suppress(Unavailable, Refused, OSError, ValueError):
        if parts(repository(runner, folder, True)) != parts(folder):
            return None
        return int(runner(["git", "-C", folder, "rev-list", "--count", "HEAD..origin/HEAD"]).strip())
    return None


def looked_within(marker: Path, days: int | None) -> bool:
    return bool(days) and marker.is_file() and time.time() - marker.stat().st_mtime < (days or 0) * 24 * 3600


def review(args: argparse.Namespace, runner: Runner = run) -> int:
    """What the jobs since a date say together. Closed jobs from before lines were kept are filled in first."""
    path = jobs_file(str(Path.cwd()))
    looked = path.with_suffix(".looked")
    if looked_within(looked, args.if_older_than):
        return 0
    since = args.since or (datetime.now(UTC) - timedelta(days=max(7, args.if_older_than or 0))).date().isoformat()
    known = {row["session"] for row in jobs.read(path)}
    for record in records():
        if record["state"] == "closed" and record["session"] not in known and jobs_file(record["folder"]) == path:
            jobs.keep(path, job_line(record, filled=True))
    print(jobs.page(jobs.read(path), since, lambda folder: commits_behind(runner, folder)))
    looked.parent.mkdir(parents=True, exist_ok=True)
    looked.write_text(now() + "\n", encoding="utf-8", newline="\n")
    return 0


def need_room_and_note(name: str, *room: Any) -> None:
    """`need_room`, which notes since when a start of this name has been refused for it."""
    try:
        need_room(*room)
    except Refused:
        if not (note := state_folder("place") / f"{name}.json").is_file():
            write(note, {"since": time.time()})
        raise


def waited_for_place(name: str) -> float:
    """Since when a start of this name was refused for lack of room, in seconds, which ends with this call."""
    note = state_folder("place") / f"{name}.json"
    with suppress(OSError, ValueError, KeyError):
        since = float(json.loads(note.read_text(encoding="utf-8"))["since"])
        note.unlink()
        return time.time() - since
    return 0.0


def forget(record: Record) -> None:
    for kind in ("sessions", "settings"):
        (state_folder(kind) / f"{record['session']}.json").unlink(missing_ok=True)


def write(target: Path, record: Record) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    part.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    part.replace(target)


# --- lineage: who started a session stays, and every driver it has had is kept --------------------------


def with_lineage(record: Record, starter: str | None = None, name: str | None = None) -> Record:
    """A record written before lineage was kept gets it from what it still says, marked as inferred."""
    if "drivers" in record and not starter:
        return record
    now_driven = record.get("driver")
    first = starter or record.get("taken_from") or record.get("handed_by") or now_driven
    first_name = name if starter else (record.get("driver_name") if first == now_driven else None)
    started_by = {"session": first, "name": first_name, "inferred": True}
    drivers: list[Record] = []
    if first and not record.get("handed_by"):
        drivers.append({"session": first, "name": first_name, "since": record["started"], "by": "start"})
    if now_driven and now_driven != first:
        drivers.append({"session": now_driven, "name": record.get("driver_name"), "since": None, "by": "take"})
    kept = record.get("started_by")
    if kept and not kept.get("inferred"):
        started_by = kept
    return {**record, "started_by": started_by, "drivers": [{**d, "inferred": True} for d in drivers]}


def drive(record: Record, session: str | None, name: str | None, by: str) -> Record:
    """The record with another driver. Who drove it before is not lost."""
    record = with_lineage(record)
    drivers = [*record["drivers"], {"session": session, "name": name, "since": now(), "by": by}]
    return {**record, "driver": session, "driver_name": name, "drivers": drivers}


def before_me(by: Sequence[str] = ("succeeds",)) -> list[str]:
    """The drivers this session followed, the nearest first. With "handed_by" too, whoever only handed it a job."""
    by_session = {r["session"]: r for r in records()}
    found: list[str] = []
    at = this_session() or ""
    while record := by_session.get(at):
        at = next((record[key] for key in by if record.get(key)), "")
        if not at or at in found:
            break
        found.append(at)
    return found


def records(kind: str = "sessions") -> list[Record]:
    """Every record that can be read, oldest first."""
    found: list[Record] = []
    for path in state_folder(kind).glob("*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            print(f"skipped a damaged record: {path}", file=sys.stderr)
            continue
        found.append(todays(record))
    return sorted(found, key=lambda r: r["started"])


def todays(record: Record) -> Record:
    """A keeper was a counter until 2026-12-28. Records from then still say so, and their tabs would again."""
    if not record.get("counter"):
        return record
    if record.get("kept_for") == "it is the counter":
        record = {**record, "kept_for": SEAT}
    return {**record, "title": record["name"]} if record.get("title") == "Counter" else record


def pick(name: str, state: str) -> Record:
    """The newest record in that state with this name, or whose session id starts with it."""
    matching = [r for r in records() if r["state"] == state and (r["name"] == name or r["session"].startswith(name))]
    if not matching:
        raise Refused(f"no {state} session named {name} was started from here; `list --all` shows every one")
    return matching[-1]


# Kept on a keeper's record as the reason it stays: an older copy of this script, which knows nothing of keepers,
# closes no session that has one.
SEAT = "it is the keeper"


def keeper_in(folder: str) -> Record | None:
    """The keeper that sits in a repository's main folder."""
    rows = (r for r in records() if r["state"] == "open" and r.get("counter"))
    return next((r for r in rows if parts(r["folder"]) == parts(folder)), None)


def need_free_seat(folder: str, but: str | None = None) -> None:
    if (sits := keeper_in(folder)) and sits["session"] != but:
        raise Refused(
            f"{sits['name']} is this repository's keeper already: send it the order, or `fresh {sits['name']}`"
        )


def this_session() -> str | None:
    return os.environ.get("CLAUDE_CODE_SESSION_ID") or None


def address_of(running: dict[str, dict[str, Any]], session: str) -> str | None:
    """Where SendMessage reaches a running session, whatever it is called. Claude Code keeps it in a small file of
    each process, which it does not document: None where that is not so."""
    said = process_file(running.get(session) or {}, session)
    return f"uds:{said['messagingSocketPath']}" if said.get("messagingSocketPath") else None


def driver(args: argparse.Namespace, runner: Runner = run) -> int:
    """Who drives this session now, as the record says: run by a started session before it reports."""
    del args
    mine = this_session()
    record = next((r for r in records() if r["session"] == mine and r["state"] == "open"), None)
    if record is None:
        raise Refused("no session started this one with this script, so nobody drives it")
    if record.get("handed_by"):
        raise Refused("this session owns its job, so nobody drives it: report to the user")
    running, over = claude_sessions(runner), record["driver"] or ""
    if over not in running and record.get("counter"):
        raise Refused("no head office runs now: ask and answer in your own tab")
    if over not in running:
        raise Refused("the session that drives this one is not running: finish, and end with your LEFT list")
    name = running[over].get("name") or record.get("driver_name") or over[:8]
    if address := address_of(running, over):
        print(address)
        print(f'that is "{name}" ({over[:8]}), which drives you now: send to that address with SendMessage')
    else:
        print(name)
        print(f"that session ({over[:8]}) drives you now; its address could not be read, so send to its name")
    return 0


# --- transcripts -------------------------------------------------------------------------------------


def transcript(session: str) -> Path | None:
    """Found by id: a session that entered or left a worktree keeps it under another project folder."""
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    found = [path for path in root.glob(f"*/{session}.jsonl") if path.is_file()]
    return max(found, key=lambda path: path.stat().st_mtime, default=None)


def turns(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue  # the last line while it is being written
            if isinstance(record, dict) and not record.get("isSidechain"):
                yield record


def typed(record: dict[str, Any]) -> bool:
    """Whether a person wrote it: at rest it is a prompt of its own, during a turn a queued command."""
    source = record.get("attachment") if record.get("type") == "attachment" else record
    return isinstance(source, dict) and (source.get("origin") or {}).get("kind") == "human"


def words_of(record: dict[str, Any]) -> str:
    content = (record.get("attachment") or {}).get("prompt") or (record.get("message") or {}).get("content") or ""
    blocks = content if isinstance(content, list) else [{"text": content}]
    return "\n".join(str(b.get("text") or "") for b in blocks if isinstance(b, dict)).strip()


def typed_words(path: Path | None, after: int) -> list[str]:
    """What a person typed into a session, word for word, without the first so many prompts."""
    said = [words_of(row_at(path, place)) for place in digest(path).typed[after:]] if path else []
    return [words for words in said if not words.startswith("<hc>")]  # those are notes of Herdr's own


def said_or_told(row: dict[str, Any]) -> bool:
    """Whether a line is a word of the session or one to it. What a compaction writes is neither: the summary
    it goes on from, and the lines of a `/compact` typed as a command."""
    if row.get("type") not in ("user", "assistant") or row.get("isCompactSummary"):
        return False
    content = (row.get("message") or {}).get("content")
    return not (isinstance(content, str) and content.startswith(("<command-name>/compact<", "<local-command")))


class Reading(NamedTuple):
    mark: str  # of the newest message
    reply: str  # the last reply's text
    prompts: int  # how many a person typed
    at: float  # when the newest message was written; 0 without a transcript


def reading(path: Path | None) -> Reading:
    """What a session's transcript says of it. A compaction changes none of this, though it writes to the file.

    The task a session starts with counts as typed: it arrives as a prompt on its command line.
    """
    if path is None:
        return Reading("", "", 0, 0.0)
    known = digest(path)
    reply = reply_of(row_at(path, known.reply_at)) if known.reply_at >= 0 else ""
    try:
        at = datetime.fromisoformat(known.when).timestamp()
    except ValueError:  # a line without a time: the file's own is the best there is
        at = path.stat().st_mtime
    return Reading(known.mark, reply, len(known.typed), at)


def reply_of(record: dict[str, Any]) -> str:
    content = (record.get("message") or {}).get("content")
    blocks = content if isinstance(content, list) else []
    return "\n".join(b["text"] for b in blocks if isinstance(b, dict) and b.get("type") == "text")


# --- a transcript is read once, and after that only what was added to it ----------------------------------
#
# A driver's transcript is hundreds of megabytes, and `wait` looks every minute. Reading each one whole, several
# times a look, took a third of a processor core for good on 2026-12-30.

EDGE_BYTES = 256  # before the place read up to: a file that was replaced differs there
DIGEST_SAVE_BYTES = 1024 * 1024  # this much read since it was last kept, and it is kept again
DIGEST_FORM = 1


class Digest:
    """What has been learnt from a transcript up to a place. Words stay in the transcript: only places are kept."""

    def __init__(self, kept: Record | None = None) -> None:
        kept = kept or {}
        self.offset: int = kept.get("offset", 0)
        self.saved: int = self.offset
        self.edge = bytes.fromhex(kept.get("edge", ""))
        self.mark: str = kept.get("mark", "")
        self.when: str = kept.get("when", "")
        self.reply_at: int = kept.get("reply_at", -1)
        self.typed: list[int] = kept.get("typed", [])
        self.wrote: bool = kept.get("wrote", False)
        self.tasks: set[str] = set(kept.get("tasks", ()))
        self.ended: set[str] = set(kept.get("ended", ()))
        self.own: set[str] = set(kept.get("own", ()))
        self.own_calls: set[str] = set(kept.get("own_calls", ()))  # calls that ask for a wait on its own context

    def kept(self) -> Record:
        plain = ("offset", "mark", "when", "reply_at", "typed", "wrote")
        sets = ("tasks", "ended", "own", "own_calls")
        said = {name: getattr(self, name) for name in plain} | {name: sorted(getattr(self, name)) for name in sets}
        return said | {"edge": self.edge.hex(), "form": DIGEST_FORM}

    def take(self, place: int, line: str) -> None:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            return
        if not isinstance(row, dict) or row.get("isSidechain"):
            return
        if typed(row):
            self.typed.append(place)
        content = (row.get("message") or {}).get("content")
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        if said_or_told(row):
            self.mark, self.when = str(row.get("uuid") or "")[:8], str(row.get("timestamp") or "")
            if row["type"] == "assistant" and reply_of(row):
                self.reply_at = place
        self.take_calls(row, blocks)
        if "<task-id>" in line:  # a check-in on a running one has no status
            self.ended |= set(TASK_ENDED.findall(line))

    def take_calls(self, row: dict[str, Any], blocks: list[dict[str, Any]]) -> None:
        """Whether it has written to a session since its last prompt, and what its background commands are."""
        results = [b for b in blocks if b.get("type") == "tool_result"]
        if row.get("type") == "user" and not results and said_or_told(row):
            self.wrote = False
        for call in (b for b in blocks if b.get("type") == "tool_use"):
            self.wrote |= call.get("name") == "SendMessage"
            if OWN_WAIT.search(str((call.get("input") or {}).get("command") or "")):
                self.own_calls.add(str(call.get("id")))
            if call.get("name") == "TaskStop":
                self.ended.add(str((call.get("input") or {}).get("task_id")))
        result = row.get("toolUseResult")
        if isinstance(result, dict) and (task := result.get("backgroundTaskId")):
            self.tasks.add(task)
            if results and str(results[0].get("tool_use_id")) in self.own_calls:
                self.own.add(task)


DIGESTS: dict[Path, Digest] = {}


def digest_file(path: Path) -> Path:
    return state_folder("digests") / f"{path.stem}.json"


def digest(path: Path) -> Digest:
    """The digest of a transcript, brought up to its last whole line."""
    known = DIGESTS.get(path)
    if known is None:
        with suppress(OSError, ValueError, KeyError, TypeError, AttributeError):
            kept = json.loads(digest_file(path).read_text(encoding="utf-8"))
            if kept["form"] == DIGEST_FORM and kept["path"] == str(path):
                known = Digest(kept)
        known = known or Digest()
    with path.open("rb") as lines:
        lines.seek(known.offset - len(known.edge))
        if lines.read(len(known.edge)) != known.edge:  # another file under this name, or a shorter one
            known = Digest()
            lines.seek(0)
        for raw in lines:
            if not raw.endswith(b"\n"):
                break  # the last line while it is being written
            known.take(known.offset, raw.decode("utf-8", "replace"))
            known.offset += len(raw)
        lines.seek(max(0, known.offset - EDGE_BYTES))
        known.edge = lines.read(min(EDGE_BYTES, known.offset))
    DIGESTS[path] = known
    if known.offset - known.saved >= DIGEST_SAVE_BYTES:
        with suppress(OSError):  # it only saves time
            write(digest_file(path), known.kept() | {"path": str(path)})
            known.saved = known.offset
    return known


def row_at(path: Path, place: int) -> dict[str, Any]:
    with path.open("rb") as lines:
        lines.seek(place)
        return json.loads(lines.readline().decode("utf-8", "replace"))


ITEM_MARKER = re.compile(r"^(?:[-*+]|\d+[.)])[ \t]+")
# A line that only heads the items under it: a Markdown heading, a whole line in bold, or prose that ends in a colon.
SUBHEADING = re.compile(r"(?:#+[ \t].*|\*\*[^*]+\*\*:?|(?![-*+][ \t]|\d+[.)][ \t]).*:)")


def left_items(reply: str) -> list[str] | None:
    """What a last reply lists under LEFT. None without such a list: then nobody knows that it is done."""
    heads = list(LEFT.finditer(reply))
    if not heads:
        return None
    lines = [heads[-1].group(1), *reply[heads[-1].end() :].splitlines()]
    items = [
        ITEM_MARKER.sub("", line).replace("**", "").strip()
        for line in (line.strip() for line in lines)
        if not SUBHEADING.fullmatch(line)
    ]
    return [item for item in items if item and item.strip("*_.").casefold() not in ("nothing", "none")]


def was_seen(terminal: dict[str, Any] | None, later: int = 0) -> bool:
    """Whether the person looked at its last finished turn, or at the one that many turns before it. Herdr's
    label holds the number of the last one seen."""
    if terminal is None:
        return True  # there is no tab left to look at
    try:
        return int((terminal.get("labels") or {})["herdr.seen"]) >= int(terminal["turn"]) - later
    except (KeyError, TypeError, ValueError):
        return False


def turns_since_the_answer(record: Record, terminal: dict[str, Any] | None) -> int:
    """How many turns followed the one that answered the person's last words: those were for the session that
    started it. 0 when Claude Code's count of turns and Herdr's differ, since no turn can be told by its number then."""
    path = transcript(record["session"])
    ends = since = 0
    for row in turns(path) if path else ():
        if typed(row):
            since = 0
        elif row.get("type") == "system" and row.get("subtype") == "turn_duration":
            ends, since = ends + 1, since + 1
    return max(since - 1, 0) if terminal and terminal.get("turn") == ends else 0


def rested(record: Record, terminal: dict[str, Any] | None, at: float) -> float:
    """Seconds since it last did something."""
    if terminal and terminal.get("status_ms"):
        return at - terminal["status_ms"] / 1000
    path = transcript(record["session"])
    return at - (reading(path).at if path else datetime.fromisoformat(record["started"]).timestamp())


# --- who else drives agents here ---------------------------------------------------------------------


def config_folder() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def skill_files() -> Iterator[Path]:
    """Every skill Claude Code offers a session here: the user's, the project's and the enabled plugins'."""
    bases = [config_folder()]
    here = Path.cwd()
    if root := next((folder for folder in (here, *here.parents) if (folder / ".git").exists()), None):
        bases += [folder / ".claude" for folder in (here, *here.parents) if folder.is_relative_to(root)]
    for base in bases:
        yield from base.glob("skills/*/SKILL.md")
    try:
        enabled = json.loads((config_folder() / "settings.json").read_text(encoding="utf-8")).get("enabledPlugins")
    except (OSError, json.JSONDecodeError):
        return
    for plugin, on in (enabled or {}).items():
        name, _, market = plugin.partition("@")
        if on:
            yield from (config_folder() / "plugins" / "cache" / market / name).glob("**/SKILL.md")


def driving_skills() -> set[str]:
    """The names of the installed skills that drive other agents, without this one and a repo's own additions to it."""
    found: set[str] = set()
    for path in skill_files():
        header = path.read_text(encoding="utf-8", errors="replace").split("\n---", 1)[0]
        said = re.search(r"^description:(.*?)(?=^[\w-]+:|\Z)", header, re.MULTILINE | re.DOTALL)
        name = re.search(r"^name:\s*[\"']?([\w.-]+)", header, re.MULTILINE)
        label = name[1] if name else path.parent.name
        if said and DRIVES.search(said[1]) and WHOM.search(said[1]) and "parallel-agents" not in label:
            found.add(label)
    return found


def loaded_skills(path: Path | None) -> set[str]:
    """The skills used in a conversation, by the agent or typed as a command, without a plugin's prefix."""
    names: set[str] = set()
    for record in turns(path) if path else ():
        content = (record.get("message") or {}).get("content")
        if isinstance(content, str):
            names |= set(re.findall(r"<command-name>/?([^<]+)</command-name>", content))
        for block in content if isinstance(content, list) else ():
            if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == "Skill":
                names.add(str((block.get("input") or {}).get("skill")))
    return {name.rsplit(":", 1)[-1] for name in names}


def active_rivals(installed: set[str]) -> list[str]:
    """What drives agents in this very session besides this skill."""
    session = this_session()
    loaded = loaded_skills(transcript(session)) if session else set()
    found = [f"the skill {name} was loaded in this conversation" for name in sorted(installed & loaded)]
    found += [f"{tool} opened this session ({name} is set)" for name, tool in HOSTS.items() if os.environ.get(name)]
    if os.environ.get("CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS") == "1":
        found.append("Claude Code's agent teams are on, which turn a subagent with a name into a teammate")
    return found


def rivals(args: argparse.Namespace, runner: Runner = run) -> int:
    del args, runner
    installed = driving_skills()
    active = active_rivals(installed)
    for reason in active:
        print(f"active: {reason}")
    if installed:
        print(f"installed, and could be loaded: {', '.join(sorted(installed))}")
    if not active:
        print("nothing else drives agents in this session")
    return 1 if active else 0


# --- which models agents got -------------------------------------------------------------------------


def usage(args: argparse.Namespace, runner: Runner = run) -> int:
    """Subagents of this project's sessions, and the verdicts on the sessions this script started."""
    del runner
    own = transcript(this_session() or "")
    if own is None:
        raise Refused("this session has no transcript, so its project is not known")
    since = time.time() - args.days * 86400
    given: Counter[tuple[str, str]] = Counter()
    for path in own.parent.glob("*/subagents/*.meta.json"):
        if path.stat().st_mtime < since:
            continue
        try:
            said = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        given[family(said.get("model")), said.get("effort") or ""] += 1
    print(f"subagents of this project in {args.days} days: {given.total()}")
    for (model, effort), count in given.most_common():
        fits = any(model == c[0] and effort in ("", c[1]) for c in CHOICES)
        print(f"  {count:4}  {model}{f' on {effort}' if effort else ''}{'' if fits else '  <- not one of the choices'}")
    judged = Counter((f"{family(r['model'])} on {r['effort']}", r["verdict"]) for r in records() if r.get("verdict"))
    print(f"sessions closed with a verdict, in every project: {judged.total()}")
    for (choice, verdict), count in sorted(judged.items()):
        print(f"  {count:4}  {choice}: {verdict}")
    kinds = Counter((r.get("kind") or "no kind", r["verdict"]) for r in records() if r.get("verdict"))
    print("by the kind of work:")
    for (kind, verdict), count in sorted(kinds.items()):
        print(f"  {count:4}  {kind}: {verdict}")
    return 0


def family(model: str | None) -> str:
    return next((name for name in ("haiku", "sonnet", "opus", "fable") if name in (model or "")), model or "unknown")


# --- how many agents may run -------------------------------------------------------------------------


# A subagent without an end mark that wrote nothing for this long is not counted. No tool call seen in real work
# came near it, except where the computer slept; it is there so that a mark never written holds no place for good.
SILENT_SECONDS = 6 * 3600


class Limits(NamedTuple):
    per_driver: int = 4
    on_machine: int = 8
    cheap: tuple[str, ...] = ("haiku",)
    by_pace: bool = False  # the pace of the week moves the two numbers


class Agent(NamedTuple):
    """A subagent at work, or a session that another one started and that is at work."""

    driver: str | None  # the session that started it
    model: str
    expensive: bool
    what: str


def config_file(tool: str) -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / tool / "config.toml"


def limits() -> Limits:
    """From the config file. What is missing or makes no sense there falls back to the default, and is said."""
    path = config_file("parallel-agents-taudelta")
    try:
        said = tomllib.loads(path.read_text(encoding="utf-8")).get("limits", {})
    except FileNotFoundError:
        return Limits()
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        print(f"using the default limits, {path} cannot be read: {error}", file=sys.stderr)
        return Limits()
    if not isinstance(said, dict):
        print(f"using the default limits, `limits` in {path} is not a table", file=sys.stderr)
        return Limits()
    chosen: dict[str, Any] = {}
    numbers = {"per_driver": "expensive-per-driver", "on_machine": "expensive-on-machine"}
    for field, key in numbers.items():
        if type(value := said.get(key)) is int and value > 0:
            chosen[field] = value
        elif value is not None:
            print(f"using the default for {key}: {value!r} in {path} is not a number above 0", file=sys.stderr)
    chosen["by_pace"] = said.get("by-pace") is True
    if type(said.get("by-pace", False)) is not bool:
        print(f"using the default for by-pace: {said['by-pace']!r} in {path} is not true or false", file=sys.stderr)
    return Limits(**chosen)._replace(cheap=cheap_models(said.get("cheap-models"), path))


def cheap_models(cheap: object, path: Path) -> tuple[str, ...]:
    if isinstance(cheap, list) and all(isinstance(name, str) and name for name in cheap):
        return tuple(cheap)
    if cheap is not None:
        print(f"using the default for cheap-models: {cheap!r} in {path} is not a list of names", file=sys.stderr)
    return Limits().cheap


ASKED_SECONDS, UNNOTICED_SECONDS, STUCK_SECONDS = 60, 10 * 60, 2 * 60 * 60
# What a session writes itself when it stops on purpose: "RESTING: <why>, until <what>".
RESTING_LINE = re.compile(r"^[ \t#*_]*RESTING\b[*_ \t]*:[*_ \t]*(\S.*)$", re.MULTILINE)
TASK_ENDED = re.compile(r"<task-id>([^<]+)</task-id>(?:(?!</task-notification>).)*?<status>", re.DOTALL)


def has_a_reason_to_wait(path: Path) -> bool:
    """Whether it has written to another session since its last prompt, or a background command of its own runs.
    To which session cannot be told: an address is a pipe or a name."""
    wrote, running = asked_and_running(path)
    return wrote or bool(running)


def asked_and_running(path: Path) -> tuple[bool, set[str]]:
    """Whether it wrote to another session since its last prompt, and its background commands that have not ended.
    The wait on its own context is none of them: it waits for nothing that anybody else has to know of."""
    wrote, running, own = commands_of(path)
    return wrote, running - own


def commands_of(path: Path) -> tuple[bool, set[str], set[str]]:
    """As `asked_and_running`, with all background commands, and which of them are waits on its own context."""
    known = digest(path)
    return known.wrote, known.tasks - known.ended, known.own - known.ended


class Stand(NamedTuple):
    """How a session stands: works, asks, finished, rests, stopped or gone."""

    word: str
    why: str = ""  # what the session that started it has to look at now; "" when it need not


def last_question(reply: str) -> str:
    """The question a reply ends with. Said and not sent, it reaches nobody by itself."""
    last = next((line.strip(" *_>") for line in reversed(reply.splitlines()) if line.strip()), "")
    return last if last.endswith("?") else ""


def stands(record: Record, running: dict[str, dict[str, Any]], at: float) -> Stand:
    live = running.get(record["session"]) or {}
    if live and live.get("status") != "busy" and waits_in_its_tab(record["session"]):
        return Stand("asks")  # its tab says so to the user, and nobody else can answer
    return stands_by_its_words(record, running, at)


def stands_by_its_words(record: Record, running: dict[str, dict[str, Any]], at: float) -> Stand:
    live, path = running.get(record["session"]), transcript(record["session"])
    rest = record.get("resting")
    if (live or {}).get("status") == "busy":
        return Stand("works")
    if rest and rest.get("merged"):
        return Stand("finished", f"{rest['branch']} is merged: `read` it and `close` it")
    if path is None:
        waited = at - datetime.fromisoformat(record["started"]).timestamp()
        never = f"never began, {waited / 60:.0f} minutes after its start: its tab may be asking something"
        return Stand("rests" if rest else "stopped", never if waited >= UNNOTICED_SECONDS and not rest else "")
    _, reply, _, last = reading(path)
    quiet = at - last
    ago = f"{quiet / 60:.0f} minutes ago" if quiet < STUCK_SECONDS else f"{quiet / 3600:.0f} hours ago"
    delivered = left_items(reply) is not None
    # Its answer to being told to wait ends with that list too, so only a later one counts.
    if rest and not (delivered and at - quiet > rest["since"] + UNNOTICED_SECONDS):
        return Stand("rests")
    if live is None:
        after = f"`reopen {record['name']}` brings it back" if record.get("counter") else "it is not closed"
        stand = Stand("gone", f"its process is gone, its last word was {ago}, and {after}")
    elif delivered:
        stand = Stand("finished", f"delivered {ago}, not closed")
    elif RESTING_LINE.search(reply):
        return Stand("rests")
    elif has_a_reason_to_wait(path):
        return Stand(
            "rests", "" if quiet < STUCK_SECONDS else f"waits since {ago} for an answer or a command of its own"
        )
    elif question := last_question(reply):
        # Nobody was sent it, so there is nothing to wait for but the turn's own end.
        return Stand("asks", f"asks, {ago}: {question[:200]}" if quiet >= ASKED_SECONDS else "")
    else:
        stand = Stand("stopped", f"stopped {ago}, says nothing")
    return stand if quiet >= UNNOTICED_SECONDS else stand._replace(why="")


def unsettled(record: Record, running: dict[str, dict[str, Any]], at: float) -> str:
    """Why the session that started this one has to look at it now; "" when it need not. A keeper that delivered
    or rests is where it belongs: only a question, a process that is gone or a start that never came is news."""
    if record.get("handed_by") or record.get("finished"):
        return ""
    stand = stands(record, running, at)
    news = stand.word in ("asks", "gone") or stand.why.startswith("never began")
    return "" if record.get("counter") and not news else stand.why


def here() -> list[Record]:
    """The open sessions that this one started."""
    return [r for r in records() if this_session() and r["state"] == "open" and r["driver"] == this_session()]


def held_too_long(record: Record, running: dict[str, dict[str, Any]], at: float) -> str:
    """A rest for anything but a merge runs out, or the session that was told to wait is never named again."""
    rest = record.get("resting") or {}
    if not rest or rest.get("branch") or record.get("counter") or record.get("handed_by") or record.get("finished"):
        return ""
    if at - rest["since"] < AGAIN_SECONDS or stands(record, running, at).word == "works":
        return ""
    rests = f"rests {span(at - rest['since'])} for {rest['for']}"
    if left_items(reading(transcript(record["session"]))[1]) is None:
        return f"{rests}, with no list headed LEFT: ask it where it stands, or `close` it"
    return f"delivered, and {rests}: if it waits only for the user, `ask` them, and `close` it"


def to_settle(record: Record, running: dict[str, dict[str, Any]], at: float) -> str:
    return unsettled(record, running, at) or held_too_long(record, running, at)


def close_now(running: dict[str, dict[str, Any]], at: float) -> list[str]:
    """The command for each finished session of this job, so that closing one takes no look-up."""
    lines: list[str] = []
    for record in here():
        if record.get("counter") or not to_settle(record, running, at):
            continue
        mark, reply = reading(transcript(record["session"]))[:2]
        if (items := left_items(reply)) is not None:
            left = "--left-as-said" if items else "--nothing-left"
            command = f"close {record['name']} --read {mark} --verdict <enough|fell-short|more-than-needed> {left}"
            lines.append(f"finished, close now: {record['name']}: `{command}`")
    return lines


def say_started(running: dict[str, dict[str, Any]], at: float) -> None:
    """How spread out the work is: an open session is not a working one."""
    states = Counter[str]()
    for record in (r for r in records() if r["state"] == "open" and not r.get("counter")):
        word = stands(record, running, at).word
        states[word if word in ("works", "asks", "rests") else "idle"] += 1
    if states:
        print(
            f"started sessions open: {states['works']} working, {states['asks']} asking, {states['rests']} resting,"
            f" {states['idle']} idle"
        )


def unsettled_here(running: dict[str, dict[str, Any]], at: float) -> list[str]:
    return [f"{record['name']}: {why}" for record in here() if (why := to_settle(record, running, at))]


# --- what only the head office can see -----------------------------------------------------------------


def is_office() -> bool:
    mine = this_session()
    if not mine:
        return False
    seated = any(r["session"] == mine and r.get("office") and r["state"] == "open" for r in records())
    return seated or office_file(mine).is_file()


def driverless(record: Record, running: dict[str, dict[str, Any]]) -> str | None:
    """Why nobody drives a session, though it may still have a starter on its record. None when somebody does."""
    if record.get("counter") or record.get("handed_by") or record.get("kept_for"):
        return None
    if record.get("finished"):
        return "the job that started it is over"
    driver = record["driver"]
    if driver not in running:
        return "the session that started it is gone"
    starter = next((r for r in records() if r["session"] == driver), None)
    if starter and starter.get("handed_by") and left_items(reading(transcript(driver))[1]) is not None:
        return f"{starter['name']} has delivered its own job"
    return None


def loose_end(runner: Runner, record: Record, running: dict[str, dict[str, Any]], at: float) -> list[str]:
    """What the user has to hear of one session: nothing while it works or is in good hands."""
    if record["state"] != "open" or record.get("counter") or record.get("kept_for"):
        return []
    if record["session"] == this_session() or stands(record, running, at).word == "works":
        return []
    path = transcript(record["session"])
    reply, last = reading(path)[1], reading(path)[3]
    quiet = at - (last or datetime.fromisoformat(record["started"]).timestamp())
    items, nobody = left_items(reply), driverless(record, running)
    mine = record["driver"] == this_session()
    rest = record.get("resting") or {}
    if not nobody and (items is None or (rest.get("branch") and not rest.get("merged"))):
        return []  # still at its job, or waits for a merge, which its driver's `wait` says
    if quiet < (UNNOTICED_SECONDS if nobody or mine else AGAIN_SECONDS):
        return []
    driver = running.get(record["driver"] or "", {}).get("name") or record.get("driver_name") or "another session"
    if nobody:
        whose, todo = f"nobody drives it: {nobody}", "`adopt` it, then `close` it"
    elif record.get("handed_by"):
        whose, todo = "handed its job, so it is the user's", "`close --user-asked` it"
    elif mine:
        whose, todo = "yours", "`close` it"
    else:
        whose, todo = f"started by {driver}", f"tell {driver} to `close` it"
    facts = [whose, f"quiet {span(quiet)}"]
    if rest:
        facts.append(f"rests for {rest['for']}")
    terminal = terminal_of(runner, record)
    if terminal and not was_seen(terminal):
        facts.append("the user has not seen its end")
    left = ["it has no list headed LEFT: ask it, or `read` it"] if items is None else items or ["nothing"]
    head = f"{record['name']} ({'; '.join(facts)}): {todo} on the user's answer"
    return [head, *(f"    left: {item_shown(item)}" for item in left)]


def say_loose_ends(runner: Runner, running: dict[str, dict[str, Any]], at: float) -> None:
    """For the head office: what is finished and not closed, and what nobody drives, whoever started it."""
    if not is_office():
        return
    if ends := [line for r in records() for line in loose_end(runner, r, running, at)]:
        print("put to the user, and close on their answer:")
        print("\n".join(f"  {line}" for line in ends))


def loose_news(runner: Runner, before: dict[str, Any], after: dict[str, Any], at: float) -> list[str]:
    """The same for `wait`, each one once in some hours. What this session drives itself `session_news` says."""
    try:
        running = claude_sessions(runner)
    except Unavailable:
        return []
    lines: list[str] = []
    for record in records():
        key = f"loose {record['session']}"
        if record["driver"] == this_session() and not record.get("finished"):
            continue
        if at - before.get(key, 0) < AGAIN_SECONDS:
            continue
        if said := loose_end(runner, record, running, at):
            lines += [f"LOOSE: {said[0]}", *said[1:]]
            after[key] = at
    return lines


def is_merged(runner: Runner, folder: str, branch: str) -> bool:
    """Whether the remote's develop or default branch holds what a branch of this repository changed."""
    try:
        head = runner(["git", "-C", folder, "rev-parse", "--verify", "--quiet", f"{branch}^{{commit}}"]).strip()
    except Unavailable:
        raise Refused(f"there is no branch {branch} in {folder}") from None
    if merged_on_host(runner, folder, head):
        return True
    for name in ("develop", "HEAD", "main", "master"):
        with suppress(Unavailable):  # no such branch, or it does not hold that commit
            runner(["git", "-C", folder, "merge-base", "--is-ancestor", head, f"refs/remotes/origin/{name}"])
            return True
    return squashed(runner, folder, head, [f"refs/remotes/origin/{name}" for name in ("develop", "main", "master")])


def look_for_merges(runner: Runner) -> None:
    """Notes on the record of each session that rests until a merge whether that has come."""
    for record in here():
        rest = record.get("resting") or {}
        if rest.get("branch") and not rest.get("merged"):
            with suppress(Unavailable, Refused):  # its branch went without a merge, which `wait` cannot judge
                if is_merged(runner, record["folder"], rest["branch"]):
                    save({**record, "resting": {**rest, "merged": True}, "merged_at": time.time()})


def let_rest(args: argparse.Namespace, runner: Runner = run) -> int:
    record = pick(args.name, "open")
    if record.get("handed_by") or record["driver"] != this_session():
        raise Refused(f"this session does not drive {record['name']}")
    if args.over:
        rest = record.get("resting") or {}
        waited = float(record.get("waited") or 0) + (time.time() - rest["since"] if rest.get("since") else 0)
        save({**record, "resting": None, "waited": waited})
        print(f"{record['name']} is named again when nobody settles it")
        return 0
    if args.until_merged:
        if is_merged(runner, record["folder"], args.until_merged):
            raise Refused(f"{args.until_merged} is merged already, or holds no commit of its own: `close` the session")
        rest = {"for": f"the merge of {args.until_merged}", "since": time.time(), "branch": args.until_merged}
        save({**record, "resting": rest})
        print(f"{record['name']} rests until {args.until_merged} is merged; `wait` says when")
        return 0
    if not args.what.strip():
        raise Refused("say what it waits for")
    save({**record, "resting": {"for": args.what.strip(), "since": time.time()}})
    print(f"{record['name']} rests: waits for {args.what.strip()}, for four hours")
    print("if it waits only for the user: `ask` them, and `close` it (`reopen` brings it back)")
    return 0


def interrupted(log: Path) -> bool:
    """Whether a subagent's transcript ends with the line Claude Code writes when somebody stops it."""
    with log.open("rb") as lines:
        lines.seek(max(0, log.stat().st_size - 8192))  # that line is short, so a longer last one is another
        last = lines.read().decode("utf-8", "replace").rstrip().rsplit("\n", 1)[-1]
    try:
        content = (json.loads(last).get("message") or {}).get("content")
    except (json.JSONDecodeError, AttributeError):
        return False
    texts = [b.get("text") or "" for b in content if isinstance(b, dict)] if isinstance(content, list) else [content]
    return any(isinstance(text, str) and text.startswith("[Request interrupted by user") for text in texts)


def working_subagents(running: dict[str, dict[str, Any]], cheap: Sequence[str], at: float) -> Iterator[Agent]:
    """The subagents that have not ended, of the sessions that run.

    Claude Code marks one as finished in its .meta.json, and takes the mark away when a message wakes it. One
    that was stopped gets no mark: its transcript ends with an interruption. One older than its session's
    process ended with the process before that.
    """
    for meta in (config_folder() / "projects").glob("*/*/subagents/**/agent-*.meta.json"):
        session = meta.relative_to(config_folder() / "projects").parts[1]
        if session not in running:
            continue
        log = meta.with_name(meta.name.removesuffix(".meta.json") + ".jsonl")
        try:
            said = json.loads(meta.read_text(encoding="utf-8"))
            written = max(path.stat().st_mtime for path in (meta, log) if path.exists())
            since = max(at - SILENT_SECONDS, (running[session].get("startedAt") or 0) / 1000)
            if said.get("finished") or written < since or (log.exists() and interrupted(log)):
                continue
        except (OSError, json.JSONDecodeError):
            continue  # it is being written or removed this moment
        model, own_tree = family(said.get("model")), bool(said.get("spawnedWithWorktree") or said.get("worktreePath"))
        what = f"{said.get('description') or said.get('agentType') or 'subagent'}, wrote {at - written:.0f} s ago"
        yield Agent(session, model, own_tree or model not in cheap, what + (", own worktree" if own_tree else ""))


def working_sessions(running: dict[str, dict[str, Any]], cheap: Sequence[str]) -> Iterator[Agent]:
    """The sessions at work that another one started, or that `claude --bg` did. A person's own are not agents."""
    started = {record["session"]: record for record in records() if record["state"] == "open"}
    for session, live in running.items():
        record = started.get(session)
        if live.get("status") != "busy" or (record is None and live.get("kind") != "background"):
            continue
        record = record or {}
        model, own_tree = family(record.get("model")), bool(record.get("worktree"))
        kind = "keeper" if record.get("counter") else "session"
        what = f"the {kind} {live.get('name') or session[:8]}{', own worktree' if own_tree else ''}"
        yield Agent(record.get("driver"), model, own_tree or model not in cheap, what)


def working(running: dict[str, dict[str, Any]], cheap: Sequence[str], at: float) -> list[Agent]:
    return [*working_subagents(running, cheap, at), *working_sessions(running, cheap)]


def places(agents: Iterable[Agent], most: Limits) -> tuple[int, str]:
    """How many more expensive agents this session may start, and the count behind it."""
    expensive = [agent for agent in agents if agent.expensive]
    mine = sum(agent.driver == this_session() for agent in expensive)
    count = f"{mine} of {most.per_driver} for this session, {len(expensive)} of {most.on_machine} on this machine"
    return max(0, min(most.per_driver - mine, most.on_machine - len(expensive))), count


def need_room(running: dict[str, dict[str, Any]], model: str, own_tree: bool, handed_over: bool) -> None:
    """Refuses a session that would be one expensive agent too many. A cheap one always fits.

    One that is handed over takes a place on the machine and none of this session's.
    """
    most = limits()
    if family(model) in most.cheap and not own_tree:
        return
    agents = working(running, most.cheap, time.time())
    known = pace(time.time())
    if most.by_pace and known and known.word == "fast":
        raise Refused(
            f"no room for an expensive agent: {known.said}",
            "wait until `room` finds the week slower, or add --over-limit if the user wants more",
        )
    most = paced(most, known)
    if handed_over:
        most = most._replace(per_driver=len(agents) + most.on_machine)
    left, count = places(agents, most)
    if not left:
        raise Refused(
            f"no room for an expensive agent: {count} (`room` names them)",
            "wait until one ends, or add --over-limit if the user wants more",
        )


def say_models(at: float) -> None:
    """A number at the moment somebody chooses a model. It refuses nothing."""
    by_model: dict[str, float] = {}
    for said in statuses().values():
        if said.cost and said.model and said.written >= at - 24 * 3600:
            by_model[family(said.model)] = by_model.get(family(said.model), 0.0) + said.cost
    judged = Counter(r["verdict"] for r in records() if r.get("verdict") and family(r["model"]) == "sonnet")
    words: list[str] = []
    if total := sum(by_model.values()):
        share = by_model.get("opus", 0.0) / total
        words.append(f"opus had {share:.0%} of what the sessions of the last 24 h cost")
    if judged:
        words.append(f"sonnet was judged {', '.join(f'{verdict} {count}' for verdict, count in judged.most_common())}")
    if words:
        print(f"models: {'; '.join(words)}")


def say_keepers(running: dict[str, dict[str, Any]]) -> None:
    """The seats, whoever opened them: one at rest takes no place."""
    said: list[str] = []
    for record in (r for r in records() if r["state"] == "open" and r.get("counter")):
        live = running.get(record["session"])
        word = "not running" if live is None else "works" if live.get("status") == "busy" else "at rest"
        said.append(f"{record['name']} ({word})")
    if said:
        print(f"keepers: {', '.join(said)}")


def room(args: argparse.Namespace, runner: Runner = run, clock: Callable[[], float] = time.time) -> int:
    """What runs now, whose it is, and whether one more expensive agent may start."""
    del args
    running, known = claude_sessions(runner), pace(clock())
    most = paced(limits(), known)
    agents = working(running, most.cheap, clock())
    left, count = places(agents, most)
    look_for_merges(runner)
    for line in close_now(running, clock()):
        print(line)
    print(f"expensive agents: {count}")
    cheap = [agent for agent in agents if not agent.expensive]
    mine = sum(agent.driver == this_session() for agent in cheap)
    print(f"cheap agents: {mine} for this session, {len(cheap)} on this machine")
    for driver in dict.fromkeys(agent.driver for agent in agents):
        name = running.get(driver or "", {}).get("name") or (driver[:8] if driver else "driven by nobody")
        print(f"{name}{' (this session)' if driver and driver == this_session() else ''}")
        for agent in (a for a in agents if a.driver == driver):
            print(f"  {'expensive' if agent.expensive else 'cheap'}  {agent.model}: {agent.what}")
    say_started(running, clock())
    say_keepers(running)
    say_usage(running, clock())
    if known:
        print(f"pace: {known.said}")
    say_models(clock())
    for line in unsettled_here(running, clock()):
        print(f"not settled: {line}")
    say_loose_ends(runner, running, clock())
    print(f"room for {left} more expensive" if left else "no room for an expensive agent: wait until one ends")
    return 0 if left else 1


# --- the usage window and the contexts ----------------------------------------------------------------


class Window(NamedTuple):
    """A usage window. The later one wins a comparison, and within one the higher number: use only grows."""

    resets: float
    used: float


class Status(NamedTuple):
    """What Claude Code last told a session's status line."""

    five_hour: Window | None
    week: Window | None
    context: float | None  # per cent of what fits before a compaction
    cost: float | None = None  # what Claude Code counted for the session, in dollars at list price
    model: str = ""
    effort: str = ""
    written: float = 0.0
    tokens: float | None = None  # what its context holds now


def status_folder() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "claude-status"


def number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def window_in(row: dict[str, Any] | None) -> Window | None:
    resets, used = number((row or {}).get("resets_at")), number((row or {}).get("used_percentage"))
    return None if resets is None or used is None else Window(resets, used)


def statuses() -> dict[str, Status]:
    """By session. A file that is being written, or has another form, is left out."""
    found: dict[str, Status] = {}
    for path in status_folder().glob("*.json"):
        try:
            said, written = json.loads(path.read_text(encoding="utf-8")), path.stat().st_mtime
        except (OSError, ValueError):
            continue
        if not isinstance(said, dict):
            continue
        spent, context = said.get("rate_limits") or {}, said.get("context_window") or {}
        five, week = window_in(spent.get("five_hour")), window_in(spent.get("seven_day"))
        cost = number((said.get("cost") or {}).get("total_cost_usd"))
        model, effort = (said.get("model") or {}).get("id") or "", (said.get("effort") or {}).get("level") or ""
        found[path.stem] = Status(five, week, number(context.get("used_percentage")), cost, model, effort, written)
        found[path.stem] = found[path.stem]._replace(tokens=number(context.get("total_input_tokens")))
    return found


def latest(windows: Iterable[Window | None]) -> Window | None:
    return max((window for window in windows if window), default=None)


def week_now(seen: dict[str, Status]) -> Window | None:
    """The week can be set back before its end: one went from 96% to 1% between 2026-12-23 and 25 with the same
    end, and old files still say 96. So only sessions that had an answer in the newest 5-hour window count."""
    five = latest(status.five_hour for status in seen.values())
    return latest(s.week for s in seen.values() if five and s.five_hour and s.five_hour.resets == five.resets)


class Pace(NamedTuple):
    """How fast the week is spent beside how fast it may be."""

    word: str  # fast, slow or even
    said: str


PACE_SECONDS, PACE_LEAST, PACE_EVERY = 2 * 3600, 30 * 60, 5 * 60  # looked back over, needed for a word, between notes


def pace(at: float) -> Pace | None:
    """The per cent of the week spent in an hour against what is left of it for each hour until it resets.

    Claude Code says how much is spent and not since when, so whoever asks leaves a note, at most one in five
    minutes, and the notes of the last two hours are the measure. It speaks in whole per cent, so a step of one is
    no news. On 2026-12-27 twenty agents spent 3% in half an hour where 1% was left for it, and the sessions stopped
    for that then stood still while the week was spent at half the rate it had room for.
    """
    week = week_now(statuses())
    if not week or week.resets <= at:
        return None
    path = state_folder("pace") / "week.json"
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
        notes = [(float(when), float(used)) for when, used in kept["notes"] if kept["resets"] == week.resets]
    except (OSError, ValueError, KeyError, TypeError):
        notes = []
    notes = [(when, used) for when, used in notes if at - PACE_SECONDS <= when <= at]
    if not notes or (at - notes[-1][0] >= PACE_EVERY and week.used >= notes[-1][1]):
        notes.append((at, week.used))
        write(path, {"resets": week.resets, "notes": notes})
    hours, allowed = (at - notes[0][0]) / 3600, (100 - week.used) / ((week.resets - at) / 3600)
    left = f"{allowed:.1f}% of the week an hour is left until it resets"
    if at - notes[0][0] < PACE_LEAST:
        return Pace("even", f"{left}; the rate is known half an hour after the first look")
    spent = week.used - notes[0][1]
    word = "fast" if spent > allowed * hours + 1 else "slow" if spent < allowed * hours - 1 else "even"
    ends = {"fast": ", too fast: start nothing", "slow": ", so there is room for more", "even": ""}[word]
    return Pace(word, f"{spent / hours:.1f}% of the week an hour is spent, {left}{ends}")


def paced(most: Limits, known: Pace | None) -> Limits:
    """The limits as the pace moves them, where the config asks for that: none while too fast, double while slow."""
    if not most.by_pace or not known or known.word == "even":
        return most
    by = 0 if known.word == "fast" else 2
    return most._replace(per_driver=most.per_driver * by, on_machine=most.on_machine * by)


def of_this_job() -> dict[str, str]:
    """This session and those it started and has not closed: id to name."""
    mine = this_session()
    names = {mine: "this session"} if mine else {}
    return names | {r["session"]: r["name"] for r in records() if mine and r["state"] == "open" and r["driver"] == mine}


def clock_time(at: float, form: str = "%H:%M") -> str:
    return datetime.fromtimestamp(at).astimezone().strftime(form)


def say_usage(running: Iterable[str], at: float) -> None:
    seen = statuses()
    five = latest(status.five_hour for status in seen.values())
    week = week_now(seen)
    said: list[str] = []
    if five and five.resets > at:
        said.append(f"{five.used:.0f}% of the 5-hour window, which resets at {clock_time(five.resets)}")
    elif five:  # only the old window's numbers exist until a session has had an answer in the new one
        said.append(f"the 5-hour window reset at {clock_time(five.resets)}, and nothing is known of a new one")
    if week and week.resets > at:
        said.append(f"{week.used:.0f}% of the week, which ends {clock_time(week.resets, '%Y-%m-%d %H:%M')}")
    if said:
        print(f"usage: {'; '.join(said)}")
    alive = set(running)
    full = {name: seen[session].context for session, name in of_this_job().items() if session in seen.keys() & alive}
    if rows := [f"{name} {used:.0f}%" for name, used in full.items() if used is not None]:
        print(f"context, compacted at 100%: {', '.join(rows)}")


def context_marks(given: Sequence[str], names: Iterable[str]) -> dict[str, float]:
    """The mark for each session, from `85` for all and `docs=93` for one."""
    general, own = 85.0, dict[str, float]()
    for text in given:
        name, _, mark = text.rpartition("=")
        try:
            value = float(mark)
        except ValueError:
            raise Refused(f"--context takes a number, or a session's name and one (docs=93), not {text}") from None
        if name:
            own[name] = value
        else:
            general = value
    marks = dict.fromkeys(names, general)
    if "this session" in marks:  # early enough to save: from 90 an automatic compaction is two replies away
        marks["this session"] = min(general, OWN_MARK)
    return marks | own


def told_file() -> Path:
    return state_folder("told") / f"{this_session() or 'nobody'}.json"


ENDING_SECONDS = 10 * 60  # how long a command that ends a session may take over it


def mark_ending(record: Record) -> None:
    """Notes that this script is about to end a session, so that no `wait` takes it for one that was lost."""
    save({**record, "ending": time.time()})


def lost_news(running: dict[str, dict[str, Any]], before: dict[str, Any], after: dict[str, Any]) -> list[Record]:
    """The sessions that a `wait` saw running and that no longer are, though nothing here ended them. The head
    office looks at every job's, since a driver that is lost cannot say so itself."""
    lost: list[Record] = []
    for record in records() if is_office() else here():
        session, key = record["session"], f"alive {record['session']}"
        dismissed = (state_folder("ended") / f"{session}.json").is_file()
        if record["state"] != "open" or session == this_session() or dismissed:
            continue
        if session in running:
            after[key] = True
        elif after.pop(key, None) and time.time() - record.get("ending", 0) >= ENDING_SECONDS:
            lost.append(record)
    return lost


def lost_line(record: Record) -> str:
    whose = "" if record["driver"] == this_session() else f", started by {record.get('driver_name') or 'nobody'},"
    return (
        f"GONE: {record['name']}{whose} has no process any more, and nothing here closed it: `reopen"
        f" {record['session'][:8]}` brings it back"
    )


def session_news(runner: Runner, before: dict[str, Any], after: dict[str, Any], at: float) -> list[str]:
    """What is new about the sessions of this job. Notes in `after` what it says."""
    try:
        running = claude_sessions(runner)
    except Unavailable:  # it is asked again in a minute
        return []
    look_for_merges(runner)
    lost = lost_news(running, before, after)
    lines = [lost_line(record) for record in lost]
    said_gone = {record["session"] for record in lost}
    for record in here():
        why = to_settle(record, running, at)
        said_at = f"at {record['session']}"
        state = f"{stands(record, running, at).word} {reading(transcript(record['session']))[0]}"
        state += " merged" if (record.get("resting") or {}).get("merged") else ""
        words, key = typed_words(transcript(record["session"]), record["prompts"]), f"typed {record['session']}"
        # Whoever walks up to a keeper talks to the keeper, not to the head office.
        if (new := words[before.get(key) or 0 :]) and not record.get("counter"):
            lines += [f"USER, into {record['name']}: {text}" for text in new[-3:]]  # `read` has them all
            after[key] = len(words)
        if record["session"] in said_gone:  # its GONE line has said it
            after[record["session"]], after[said_at] = state, at
        elif why and (before.get(record["session"]) != state or at - before.get(said_at, 0) >= AGAIN_SECONDS):
            lines.append(f"SESSION: {record['name']}: {why}")
            after[record["session"]] = state
            after[said_at] = at
    return lines


def pace_news(before: dict[str, Any], after: dict[str, Any], at: float) -> list[str]:
    """That the week's pace turned, where it decides how many may run."""
    known = pace(at) if limits().by_pace else None
    if known is None or known.word == before.get("pace", "even"):
        return []
    after["pace"] = known.word
    return [f"PACE: {known.said}"] if known.word != "even" else []


def news(args: argparse.Namespace, window: Window | None, seen: dict[str, Status], runner: Runner | None, at: float):
    """What this session has to act on and was not told yet. The sessions are looked at only with a runner."""
    try:
        before: dict[str, Any] = {} if args.again else json.loads(told_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        before = {}
    after, lines = dict(before), list[str]()
    if window and window.used >= args.window:
        resets, mark = before.get("window") or (0, 0)
        if resets != window.resets or mark < args.window:
            lines.append(f"WINDOW: {window.used:.0f}% used, resets at {clock_time(window.resets)}")
            after["window"] = [window.resets, args.window]

    # looked up again: sessions start and close meanwhile
    job = {this_session() or "": "this session"} if args.own else of_this_job()
    marks = context_marks([c for c in args.context if "=" not in c], job.values())
    keepers = {r["session"] for r in here() if r.get("counter")}
    for session in keepers & job.keys():  # it starts again in its seat, so it is not let run to a compaction
        marks[job[session]] = min(marks[job[session]], OWN_MARK)
    named = {name: float(mark) for name, _, mark in (c.rpartition("=") for c in args.context) if name}
    marks |= named
    # A session saves when its work ends: it hears of its own context only where it asked to.
    unasked = None if args.own or "this session" in named else this_session()
    for session, name in ((s, n) for s, n in job.items() if s != unasked):
        share, key = (seen[session].context or 0 if session in seen else 0), f"context {session}"
        last = before.get(key)
        if share < marks[name]:
            after.pop(key, None)  # it was compacted
        elif last is None or share >= last + 5 or last < marks[name]:
            save = ": commit, make your plan true, and let it come" if session == this_session() else ""
            save = f": `fresh {name}` once its batch is done" if session in keepers else save
            lines.append(f"CONTEXT: near compaction: {name} {share:.0f}%{save}")
            after[key] = share
    if runner:
        lines += pace_news(before, after, at) + session_news(runner, before, after, at)
        lines += loose_news(runner, before, after, at) if is_office() else []
    if after != before:
        write(told_file(), after)
    return lines


def by_its_own_name(given: Sequence[str], runner: Runner) -> list[str]:
    """`Main=93` for `this session=93`, when Main is what this session is called."""
    try:
        own = claude_sessions(runner).get(this_session() or "", {}).get("name")
    except Unavailable:
        own = None
    pairs = [(text.rpartition("=")[0], text.rpartition("=")[2]) for text in given]
    return [
        f"this session={mark}" if name and name == own else text
        for text, (name, mark) in zip(given, pairs, strict=True)
    ]


def claim_wait(args: argparse.Namespace) -> Callable[[], bool]:
    """Makes this the one `wait` of its session and kind. Returns whether a newer one has taken over since. The
    older one ends itself: nothing is killed, so no process can be taken for another."""
    if not this_session():
        return lambda: False
    kind = "own" if args.own else "reset" if args.reset else "all"
    path, token = state_folder("waits") / f"{this_session()}-{kind}.json", uuid.uuid4().hex
    write(path, {"token": token, "pid": os.getpid()})

    def superseded() -> bool:
        try:
            return json.loads(path.read_text(encoding="utf-8"))["token"] != token
        except (OSError, ValueError, KeyError, TypeError):
            return False  # unreadable is no reason to stop watching

    return superseded


def watch(
    args: argparse.Namespace,
    runner: Runner = run,
    clock: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Waits for something the driver has to act on, says what, and ends."""
    args.context = by_its_own_name(args.context, runner)
    job = of_this_job().values()
    named = context_marks(args.context, job)  # a number that is none is refused here, not after hours
    if unknown := sorted(named.keys() - set(job)):  # it may have been closed: the others are still to be watched
        who = ", ".join(unknown)
        print(f"--context: no open session of this job is called {who}; watching without that mark", flush=True)
    began = clock()
    seen = statuses()
    known = latest(status.five_hour for status in seen.values())
    if (not seen and len(of_this_job()) < 2) or (args.reset and not known):
        raise Refused(f"nothing to watch: no status line writes to {status_folder()} (--help says what it takes)")
    # Without a running window, what is known is the old one, and it has reset already.
    window = known if known and not args.own and (args.reset or known.resets > began) else None
    looked = 0.0
    superseded = claim_wait(args)
    while clock() < began + args.hours * 3600:
        if superseded():
            print("SUPERSEDED: a newer `wait` of this session watches now; there is nothing to do for this one")
            return 0
        seen = statuses()
        newest = latest(status.five_hour for status in seen.values())
        # A minute later, so that whoever is woken by this finds the new window.
        if window and (clock() > window.resets + 60 or (newest and newest.resets > window.resets)):
            print(f"RESET: the 5-hour window ended at {clock_time(window.resets)}")
            return 0
        if newest and newest.resets > clock() and not args.own:
            window = newest
        if not args.reset:
            due = not args.own and clock() >= looked + 60  # these cost more than the files above
            looked = clock() if due else looked
            if lines := news(args, window, seen, runner if due else None, clock()):
                print("\n".join(lines))
                return 0
        sleep(20)
    print(f"nothing in {args.hours:g} hours")
    return 1


# --- terminals and spaces ----------------------------------------------------------------------------


def parts(folder: str) -> tuple[str, ...]:
    """Compared case-insensitively with either slash: Herdr and Claude spell one Windows path both ways."""
    return tuple(p for p in folder.replace("\\", "/").casefold().split("/") if p)


def space_for(cwd: str, known: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    """The space of the deepest folder holding cwd. A session's worktree sits inside its repository.

    A space on another machine is skipped: the same path there is a different folder.
    """
    here = parts(cwd)
    holding = [
        s
        for s in known
        if not s.get("machine") and (folder := parts(s.get("folder") or "")) and here[: len(folder)] == folder
    ]
    return max(holding, key=lambda s: len(parts(s["folder"])), default=None)


def terminal_of(runner: Runner, record: Record) -> dict[str, Any] | None:
    """The live terminal this script started for a session. The label proves it: addresses are used again."""
    for row in ask(runner, "hc", "ls", "--json")["terminals"]:
        if row["address"] == record["terminal"]:
            terminal = ask(runner, "hc", "get", row["address"], "--json")
            if (terminal.get("labels") or {}).get("worker") == record["session"]:
                return terminal
    return None


def looked_at(runner: Runner, address: str) -> bool:
    try:
        focused = ask(runner, "herdr-app", "status").get("focused_pane")
        panes = [t for s in spaces(runner) for tab in s["tabs"] for t in tab["terminals"]]
    except Unavailable:
        return False  # no window is open, so nobody looks at it
    return any(t["terminal"] == address and t.get("pane") == focused for t in panes)


def in_words(name: str) -> str:
    return name.replace("-", " ").replace("_", " ")


def title_of(words: str | None, name: str) -> str:
    """What a new tab is called. The name is an address; without a title its hyphens become spaces."""
    title = " ".join((words or in_words(name)).split())
    if not 0 < len(title) <= TAB_TITLE_LENGTH:
        raise Refused(f"--title is a few plain words, at most {TAB_TITLE_LENGTH} characters; this one has {len(title)}")
    return title


def name_tab(runner: Runner, record: Record, sleep: Callable[[float], None]) -> None:
    """Puts the title on the tab, which shows its number until somebody names it. A failure costs only the title."""
    title = record.get("title") or in_words(record["name"])
    title = f"{KEEPER_SIGN} {title}" if record.get("counter") else title
    title = FOREMAN_TITLE if record.get("counter") and has_crew(record) else title
    title = OFFICE_TITLE if record.get("office") else title
    for attempt in range(5):
        try:
            runner(["herdr-app", "do", "tab.rename", "--id", record["tab"], "--name", title])
        except Unavailable as error:
            if attempt == 4:
                print(f"the tab has no title: {error}", file=sys.stderr)
            sleep(1)  # the window learns of a new terminal a moment after `hc run` returns
        else:
            return


def has_crew(record: Record) -> bool:
    """Whether a session drives others in the folder it sits in."""
    return any(
        r["state"] == "open"
        and r.get("driver") == record["session"]
        and not r.get("counter")
        and parts(r["folder"]) == parts(record["folder"])
        for r in records()
    )


def wear_foreman(runner: Runner, folder: str) -> None:
    """A session that starts a crew for the main folder it stands in is its foreman, and its tab says so.
    The head office, which starts jobs everywhere, is not one."""
    if office_file(this_session()).is_file() or is_store(folder) or parts(str(Path.cwd())) != parts(folder):
        return
    with suppress(Unavailable):
        retitle(runner, own_tab(runner), FOREMAN_TITLE)


def off_duty(runner: Runner, sleep: Callable[[float], None]) -> None:
    """A keeper whose crew is gone is a keeper again."""
    mine = this_session()
    own = next((r for r in records() if r["session"] == mine and r["state"] == "open" and r.get("counter")), None)
    if own and not has_crew(own):
        name_tab(runner, own, sleep)


def office_file(session: str | None) -> Path:
    """There while a session is the head office, so that whoever follows it takes the sign along."""
    return state_folder("office") / f"{session or 'nobody'}.json"


def mark_office(record: Record) -> None:
    if record.get("office"):
        write(office_file(record["session"]), {"since": now()})


def own_tab(runner: Runner) -> str | None:
    """The tab this session runs in. One that the person opened carries no label of it, so the window is asked."""
    address = os.environ.get("HC_TERMINAL_ID")
    tabs = (tab for space in spaces(runner) for tab in space["tabs"])
    return next((tab["id"] for tab in tabs if any(t["terminal"] == address for t in tab["terminals"])), None)


def head_office(args: argparse.Namespace, runner: Runner = run) -> int:
    """Says on this session's own tab that it is the head office."""
    del args
    tab = own_tab(runner)
    if not (tab and this_session()):
        raise Refused("this session has no tab in the Herdr window that could be named")
    write(office_file(this_session()), {"since": now()})
    retitle(runner, tab, OFFICE_TITLE)
    print(f"this tab is the head office now: {OFFICE_TITLE}")
    return 0


def space_name(folder: str, known: Iterable[dict[str, Any]]) -> str:
    """The repository's name, with its parent's where a space of another folder has that name already."""
    name, parent = Path(folder).name, Path(folder).parent.name
    taken = any(
        str(s.get("name") or "").casefold() == name.casefold() and parts(s.get("folder") or "") != parts(folder)
        for s in known
    )
    return f"{name} ({parent})" if taken else name


def make_space(runner: Runner, folder: str) -> dict[str, str] | None:
    """A space named and rooted on the repository. Left to itself Herdr calls a new space after where its first
    terminal is, which for a worktree is the worktree. It comes with a tab of its own, to be closed once the
    session's tab is there. None where no window can make one."""
    try:
        name = space_name(folder, spaces(runner))
        made = ask(runner, "herdr-app", "do", "space.new", "--name", name, "--folder", folder, "--focus", "false")
    except Unavailable as error:
        print(f"no space was made for {folder}: {error}", file=sys.stderr)
        return None
    return {"id": made["space"], "spare": made["tab"]}


def close_spare_tab(runner: Runner, space: dict[str, str], sleep: Callable[[float], None] = time.sleep) -> None:
    """Closes the tab a new space came with. A space goes with its last tab, so not before the session's is in it."""
    with suppress(Unavailable):
        for _ in range(20):
            if any(s["id"] == space["id"] and len(s["tabs"]) > 1 for s in spaces(runner)):
                runner(["herdr-app", "do", "tab.close", "--id", space["spare"], "--confirmed", "true"])
                return
            sleep(0.5)


def terminals_in(runner: Runner, space: str) -> list[list[str]] | None:
    """Each terminal of a space with its tab. None: there is no such space."""
    found = next((s for s in spaces(runner) if s["id"] == space), None)
    if found is None:
        return None
    return [[tab["id"], t["terminal"]] for tab in found["tabs"] for t in tab["terminals"]]


def new_terminals(
    runner: Runner, space: str, before: list[list[str]], sleep: Callable[[float], None]
) -> list[list[str]]:
    """The terminals that appeared in a space. The window learns of one a moment after it is asked for."""
    for _ in range(20):
        if found := [one for one in terminals_in(runner, space) or [] if one not in before]:
            return found
        sleep(0.5)
    return []


def trial_space(args: argparse.Namespace, runner: Runner = run, sleep: Callable[[float], None] = time.sleep) -> int:
    """A space for trials and test tabs, never a repository's own, which only the session that made it closes.

    On 2026-12-30 a session closed the space its trial tabs stood in, which was another job's: eleven sessions
    ended with it.
    """
    if not (mine := this_session()):
        raise Refused("which session this is is not known, so a space could not be kept as its own")
    if args.action == "new":
        folder = str(Path(args.folder or ".").expanduser().resolve())
        words = ("herdr-app", "do", "space.new", "--name", f"Trial {args.id}", "--folder", folder, "--focus", "false")
        space = ask(runner, *words)["space"]
        record = {"space": space, "session": mine, "started": now()}
        record["terminals"] = new_terminals(runner, space, [], sleep)
        write(state_folder("spaces") / f"{space}.json", record)
        print(f"space {space} is yours: `space tab {space}` adds a tab, `space close {space}` ends it")
        return 0
    path = state_folder("spaces") / f"{args.id}.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = {}
    if record.get("session") != mine:
        raise Refused(
            f"this session did not make the space {args.id} with `space new`, so it closes and fills none of it:"
            " close each tab of yours by its own id"
        )
    if (there := terminals_in(runner, args.id)) is None:
        path.unlink()
        print(f"space {args.id} is gone already")
        return 0
    if args.action == "tab":
        words = ["herdr-app", "do", "tab.new", "--space", args.id, "--focus", "false"]
        runner([*words, *(["--argv", args.argv] if args.argv else [])])
        if not (made := new_terminals(runner, args.id, there, sleep)):
            raise Refused("no new terminal appeared in that space, so none is kept as yours")
        write(path, record | {"terminals": record["terminals"] + made})
        print(f"opened tab {made[0][0]}")
        return 0
    own = os.environ.get("HC_TERMINAL_ID")
    foreign = [
        address
        for tab, address in there
        if [tab, address] not in record["terminals"]
        and not (own and ask(runner, "hc", "get", address, "--json").get("parent") == own)
    ]
    if foreign:
        raise Refused(
            f"the space {args.id} holds terminals this session did not start: {', '.join(foreign)}. It stays; close"
            " each tab of yours by its own id"
        )
    runner(["herdr-app", "do", "space.close", "--id", args.id, "--confirmed", "true"])
    path.unlink()
    print(f"closed the space {args.id}")
    return 0


def open_tab(runner: Runner, record: Record, claude: Sequence[str], beside: Record | None = None) -> Record:
    """Runs claude in a tab of its own and returns the terminal's address and the tab's id, for the record.

    Where no space holds the repository one is made for it first. --outlive-parent keeps a session working when
    the one that started it ends; without it both end together.

    With `beside`, a terminal that lives: the new one joins its tab, which keeps its title and place. A tab goes
    with its last terminal, so this is the only way to keep it.
    """
    space = space_for(record["folder"], spaces(runner))
    tab, name = f"{record['name']}-{uuid.uuid4().hex[:6]}", record["name"]
    old = (beside or {}).get("labels") or {}
    if beside:  # a terminal's name is one among the live ones, and the old one still has it
        tab, name = old.get("herdr.tab") or record["tab"], f"{name[:27]}-{record['session'][:4]}"
    made = None if space or old.get("herdr.space") else make_space(runner, record["folder"])
    space = space or made
    labels = {
        "herdr.space": old.get("herdr.space") or (space["id"] if space else f"space-{record['session'][:8]}"),
        "herdr.tab": tab,
        "worker": record["session"],
    }
    answer = ask(
        runner,
        *("hc", "run", "--bg", "--json", "--keep", "--outlive-parent"),
        *("--name", name, "--cwd", record["worktree"] or record["folder"]),
        *(word for key, value in labels.items() for word in ("--label", f"{key}={value}")),
        "--",
        "claude",
        *claude,
    )
    if made:
        close_spare_tab(runner, made)
    return {"terminal": answer["address"], "tab": tab}


def await_start(runner: Runner, record: Record, sleep: Callable[[float], None]) -> None:
    for _ in range(START_SECONDS):
        if record["session"] in claude_sessions(runner):
            return
        if terminal_of(runner, record) is None:
            raise Refused(f"{record['name']} ended while starting; see `hc read {record['terminal']}`")
        sleep(1)
    raise Refused(f"{record['name']} has not started after {START_SECONDS} seconds; its tab may be asking something")


# --- a place that is ready to work in ----------------------------------------------------------------


def client_root(folder: str) -> str | None:
    """The client's root that holds a folder, by plan-conveyor's config. Without that file there is none."""
    said = conveyor_config()
    activity, projects = said.get("activity"), parts(full(said.get("projects_root") or "~/projects") or "")
    here = parts(full(folder) or "")
    for root, kind in (activity if isinstance(activity, dict) else {}).items():
        inside = (*projects, *parts(root))
        if kind == "contractor" and here[: len(inside)] == inside:
            return root
    return None


def conveyor_config() -> dict[str, Any]:
    path = Path(os.environ.get("PLAN_CONVEYOR_CONFIG") or config_file("plan-conveyor"))
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise Refused(f"{path} cannot be read, so client roots are not known: {error}") from error


def same_side(folder: str) -> None:
    """Refuses a session across the border of a client's root, in either direction."""
    here, there = client_root(str(Path.cwd())), client_root(folder)
    if here != there:
        raise Refused(f"{there or here} is a client's root: no session is started into or out of it")


def plans_store() -> Path:
    return Path(os.environ.get("PLANS_HOME") or conveyor_config().get("store") or "~/plans").expanduser()


def is_store(folder: str) -> bool:
    """Whether a folder is the plans store, whose keeper is the head office."""
    return parts(full(folder) or folder) == parts(full(str(plans_store())) or "")


def writable(record: Record) -> list[str]:
    """The folders outside its own that a session may write to with its file tools, where they exist."""
    if record.get("office"):
        return []  # the head office's folder is the plans store, and its file tools reach nothing else
    conveyor = conveyor_config()
    store = str(plans_store())
    if client_root(record["folder"]):  # nothing of the person's own is open to work for a client
        listed = [conveyor.get("sensitive_store") or f"{store}-sensitive"]
    else:
        try:
            said = tomllib.loads(config_file("parallel-agents-taudelta").read_text(encoding="utf-8")).get("start")
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            said = None  # `limits` says what is wrong with the file
        more = said.get("writable") if isinstance(said, dict) else None
        listed = [store, *(more if isinstance(more, list) else [])]
    # Its subagents' worktrees are made beside its own, and hold the same repository.
    # This only holds for a session started inside its worktree: with `claude --worktree` the folder is dropped.
    beside = Path(record["worktree"]).parent if record["worktree"] else None
    found = [full(str(folder)) for folder in (*listed, record.get("clone"), beside) if folder]
    return list(dict.fromkeys(folder for folder in found if folder and Path(folder).is_dir()))


def plain_path() -> list[str]:
    """This session's PATH without any project's .venv, since it is never the other session's."""
    return [entry for entry in os.environ.get("PATH", "").split(os.pathsep) if entry and ".venv" not in parts(entry)]


def active_venv(folder: str) -> dict[str, str]:
    """What activating the .venv of a folder sets.

    Shims that find the .venv of the current folder stay in front of it. Otherwise a subagent in a worktree of
    its own would run this session's tools, and test the wrong code.
    """
    scripts = Path(folder) / ".venv" / ("Scripts" if os.name == "nt" else "bin")
    if not scripts.is_dir():
        return {}
    entries = plain_path()
    shims = [entry for entry in entries if Path(entry).name == "venv-shims"]
    rest = [entry for entry in entries if entry not in shims]
    return {"VIRTUAL_ENV": str(scripts.parent), "PATH": os.pathsep.join([*shims, str(scripts), *rest])}


def settings_for(record: Record) -> Path:
    """The settings a session is started with, on top of the person's own."""
    place = record["worktree"] or record["folder"]
    held = {"blockWritesOutsideWorkingDirectories": True, "additionalDirectories": writable(record)}
    target = state_folder("settings") / f"{record['session']}.json"
    write(target, {"env": active_venv(place), "permissions": held})
    return target


def need_trust(folder: str) -> None:
    """Claude Code asks a person whether it may trust a folder, and a session that waits there never gets its
    task. It counts what lies in a trusted folder as trusted. Its record of that is only read here."""
    home = os.environ.get("CLAUDE_CONFIG_DIR") or Path.home()
    try:
        known = json.loads((Path(home) / ".claude.json").read_text(encoding="utf-8"))["projects"]
        yes = [parts(name) for name, said in known.items() if said.get("hasTrustDialogAccepted")]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return  # it keeps that in another way, so nothing can be said
    here = parts(folder)
    if not any(here[: len(one)] == one for one in yes):
        raise Refused(
            f"Claude Code does not trust {folder} yet: the user has to start it there once and answer that"
            " themselves. Nothing was started"
        )


def repository(runner: Runner, folder: str, for_worktree: bool) -> str:
    """The checkout a folder is in. A new worktree belongs to the main one, also when asked for from another."""
    if for_worktree:
        first = runner(["git", "-C", folder, "worktree", "list", "--porcelain"]).splitlines()[0]
        return str(Path(first.removeprefix("worktree ")))
    return str(Path(runner(["git", "-C", folder, "rev-parse", "--show-toplevel"]).strip()))


def make_worktree(runner: Runner, record: Record, base: str | None) -> str:
    """A worktree with a branch of its own, from the newest state of the base. Returns the base."""
    folder = record["folder"]
    try:
        runner(["git", "-C", folder, "fetch", "--quiet", "origin"])
    except Unavailable as error:
        print(f"not fetched, so the worktree starts from what is here: {error}", file=sys.stderr)
    if base is None:
        try:
            base = runner(["git", "-C", folder, "rev-parse", "--abbrev-ref", "origin/HEAD"]).strip()
        except Unavailable:
            base = "HEAD"  # no remote, or one that never said which branch is its default
    # Locked, so that no clean-up takes it while the session is away.
    lock = ("--lock", "--reason", LOCK.format(record["name"]))
    add = ("worktree", "add", "--quiet", "--no-track", *lock, "-b", record["branch"], record["worktree"], base)
    runner(["git", "-C", folder, *add])
    carry_over(runner, folder, record["worktree"])
    return base


def carry_over(runner: Runner, folder: str, tree: str) -> None:
    """Copies the ignored files that the repository's .worktreeinclude names, as Claude Code does for its own."""
    if not (Path(folder) / ".worktreeinclude").is_file():
        return
    listing = ("git", "-C", folder, "ls-files", "-z", "--others", "--ignored")
    named = set(runner([*listing, "--exclude-from=.worktreeinclude"]).split("\0"))
    for name in named & set(runner([*listing, "--exclude-standard"]).split("\0")) - {""}:
        target = Path(tree) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(folder) / name, target)


def set_up(folder: str) -> str | None:
    """Runs the repository's own setup command. Returns what went wrong, for the session there to settle."""
    command = next((command for marker, command in SETUP if (Path(folder) / marker).is_file()), None)
    if command is None:
        return None
    said = " ".join(command)
    clean = {key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"}
    clean["PATH"] = os.pathsep.join(plain_path())
    program = shutil.which(command[0])
    if program is None:
        return f"`{said}` did not run: {command[0]} is not installed"
    try:
        done = subprocess.run(
            [program, *command[1:]],
            cwd=folder,
            env=clean,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=SETUP_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return f"`{said}` was stopped after {SETUP_SECONDS} seconds"
    if done.returncode == 0:
        return None
    last = (done.stderr.strip() or done.stdout.strip() or "no message").splitlines()[-5:]
    return f"`{said}` failed: {' / '.join(last)}"


# --- worktrees ---------------------------------------------------------------------------------------


def unsaved_work(runner: Runner, record: Record, drop_ignored: bool) -> list[str]:
    """What only its worktree holds, and what only a clone of its own holds. The clone is never removed."""
    problems: list[str] = []
    tree, clone = record["worktree"], record.get("clone")
    # In a folder git does not know, it would answer for the checkout around it.
    if tree and Path(tree).is_dir() and known_to_git(runner, record["folder"], tree):
        problems += uncommitted(runner, tree)
        if not drop_ignored and (alone := list(islice(ignored_only_copies(runner, tree, record["folder"]), 9))):
            problems.append(
                f"ignored files that git does not keep: {', '.join(alone[:8])}{', …' if alone[8:] else ''}. Look at"
                f" them, then --drop-ignored, or name in {REBUILDABLE_FILE} what a command makes again"
            )
        elsewhere = ("--remotes", f"--exclude={record['branch']}", "--branches")
        problems += unpushed(runner, tree, "HEAD", elsewhere)
    if clone and Path(clone).is_dir():
        problems += uncommitted(runner, clone)
        heads = runner(["git", "-C", clone, "for-each-ref", "refs/heads", "--format=%(refname:short)"]).split()
        for revision in ("HEAD", *heads):
            problems += unpushed(runner, clone, revision, ("--remotes",))
    return list(dict.fromkeys(problems))


def uncommitted(runner: Runner, folder: str) -> list[str]:
    changed = [line[3:].strip('"') for line in runner(["git", "-C", folder, "status", "--porcelain"]).splitlines()]
    return [f"uncommitted in {folder}: {', '.join(changed[:8])}"] if changed else []


# What may go with a worktree is decided by the same rules as in session-harvest's `leftovers.py`. Skills cannot
# import each other, so a test holds the two to the same answers.


def rebuildable(runner: Runner, main: str) -> list[str]:
    """The names every repository has, and those this one adds. Read from the default branch, not from a
    checkout, so that no agent's unmerged edit decides what may go."""
    try:
        said = runner(["git", "-C", main, "symbolic-ref", "-q", "refs/remotes/origin/HEAD"]).strip()
    except Unavailable:
        said = ""
    names = [said.removeprefix("refs/remotes/origin/")] if said else ["main", "master"]
    lines: list[str] = []
    for ref in [f"refs/{side}/{name}" for name in names for side in ("remotes/origin", "heads")]:
        try:
            lines = runner(["git", "-C", main, "show", f"{ref}:{REBUILDABLE_FILE}"]).splitlines()
            break
        except Unavailable:
            continue  # no such branch, or it names nothing
    named = [line.split("#", 1)[0].strip().strip("/") for line in lines]
    # A line of wildcards alone would name everything, scratch included.
    return [*sorted(REGENERATED), *(line for line in named if re.search(r"\w", line))]


def can_be_made_again(rel: str, patterns: Iterable[str]) -> bool:
    pieces = rel.split("/")
    for pattern in patterns:
        wanted = pattern.split("/")
        have = pieces[-1:] if len(wanted) == 1 else pieces
        if len(have) == len(wanted) and all(fnmatch.fnmatchcase(h, w) for h, w in zip(have, wanted, strict=True)):
            return True
    return False


def same_in_main(main: str, folder: str, rel: str) -> bool:
    """Whether the main checkout has this very file: Claude Code and `carry_over` copy some into a new worktree."""
    here, there = Path(folder) / rel, Path(main) / rel
    if not (stat.S_ISREG(here.lstat().st_mode) and there.is_file() and not there.is_symlink()):
        return False
    return filecmp.cmp(here, there, shallow=False)


def ignored_only_copies(runner: Runner, folder: str, main: str) -> Iterator[str]:
    """Ignored files that nothing else holds. No link is followed, and what cannot be read counts."""
    patterns = rebuildable(runner, main)
    listing = runner(["git", "-C", folder, "status", "--porcelain", "-z", "--ignored=matching"]).split("\0")
    waiting = [entry[3:].rstrip("/") for entry in reversed(listing) if entry.startswith("!! ")]
    while waiting:
        rel = waiting.pop()
        pieces = rel.split("/")
        if any(can_be_made_again("/".join(pieces[:end]), patterns) for end in range(1, len(pieces) + 1)):
            continue
        try:
            facts = (Path(folder) / rel).lstat()
            link = stat.S_ISLNK(facts.st_mode) or bool(getattr(facts, "st_reparse_tag", 0))
            if stat.S_ISDIR(facts.st_mode) and not link:
                waiting += sorted((f"{rel}/{row.name}" for row in (Path(folder) / rel).iterdir()), reverse=True)
            elif link or not same_in_main(main, folder, rel):
                yield rel
        except OSError:
            yield rel


def unpushed(runner: Runner, folder: str, revision: str, elsewhere: Sequence[str]) -> list[str]:
    alone = runner(["git", "-C", folder, "log", "--format=%h %s", revision, "--not", *elsewhere]).splitlines()
    if not alone or squashed(runner, folder, revision) or merged_on_host(runner, folder, revision):
        return []
    return [f"commits in {folder} on no other branch and not pushed: {'; '.join(alone[:5])}"]


def squashed(runner: Runner, folder: str, revision: str, places: Sequence[str] = ("refs/remotes",)) -> bool:
    """Whether some remote branch already holds all this one changed: merging it in would change nothing.

    A squash-merged pull request leaves its commits on no branch once the remote one is deleted.
    """
    listing = ["git", "-C", folder, "for-each-ref", *places, "--format=%(refname) %(tree)"]
    for line in runner(listing).splitlines():
        ref, _, tree = line.partition(" ")
        try:
            merged = runner(["git", "-C", folder, "merge-tree", "--write-tree", ref, revision])
        except Unavailable:
            continue  # it conflicts, so this branch holds something else
        if merged.split() == [tree]:
            return True
    return False


GITHUB = re.compile(r"(?:https://(?:[^/@]+@)?|(?:ssh://)?git@)([^/:]+)[/:]([^/]+/[^/]+?)(?:\.git)?/?")


def merged_on_host(runner: Runner, folder: str, revision: str) -> bool:
    """Whether a merged pull request ended with this very commit. That holds also when others changed the same
    lines since, where `squashed` sees a conflict. Without `gh`, or on another host, the answer is no."""
    try:
        origin = GITHUB.fullmatch(runner(["git", "-C", folder, "remote", "get-url", "origin"]).strip())
        if origin is None:
            return False
        # An SSH alias for a second account, as in github.com-work, is that host too.
        host = "github.com" if origin[1].startswith("github.com") else origin[1]
        head = runner(["git", "-C", folder, "rev-parse", revision]).strip()
        rows = ask(runner, "gh", "api", "--hostname", host, f"repos/{origin[2]}/commits/{head}/pulls")
        return any(row["merged_at"] and row["head"]["sha"] == head for row in rows)
    except (Unavailable, KeyError, TypeError):
        return False


def known_to_git(runner: Runner, main: str, folder: str) -> str:
    """What `git worktree list` says of a folder; "" when it is no worktree."""
    listing = runner(["git", "-C", main, "worktree", "list", "--porcelain"]).split("\n\n")
    return next(
        (entry for entry in listing if parts(entry.split("\n")[0].removeprefix("worktree ")) == parts(folder)), ""
    )


def long(path: Path) -> Path:
    """A path Windows takes at any length."""
    said = str(path.absolute())
    if os.name != "nt" or said.startswith("\\\\"):
        return path.absolute()
    return Path("\\\\?\\" + said)


def entries(folder: Path) -> tuple[list[Path], list[Path]]:
    """The folders in a folder, itself first, and everything else. A link is one of the else, and not followed."""
    folders, others = [folder], list[Path]()
    for at in folders:  # it grows while it is read
        with os.scandir(at) as rows:
            for row in rows:
                facts = row.stat(follow_symlinks=False)
                own = stat.S_ISDIR(facts.st_mode) and not getattr(facts, "st_reparse_tag", 0)
                (folders if own else others).append(Path(row.path))
    return folders, others


def delete(folder: Path) -> int:
    """Deletes a folder and returns how many of its files could not be deleted."""
    folders, others = entries(long(folder))
    kept = 0
    for path in others:
        try:
            try:
                path.unlink()
            except PermissionError:
                if not stat.S_ISREG(path.lstat().st_mode):
                    raise
                path.chmod(stat.S_IWRITE | stat.S_IREAD)  # git writes its files read-only
                path.unlink()
        except OSError:
            kept += 1
    for at in reversed(folders):
        with suppress(OSError):  # it holds one of those
            at.rmdir()
    return kept


def users_of(folder: str) -> str:
    """The processes that use a folder, by session-harvest's script where that is installed."""
    said = ""
    if LEFTOVERS.is_file():
        with suppress(OSError, subprocess.TimeoutExpired):
            command = [sys.executable, str(LEFTOVERS), "--who", folder]
            done = subprocess.run(
                command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, check=False
            )
            said = "; ".join(done.stdout.split("\n")).strip("; ") if done.returncode == 0 else ""
    return said or "something uses it, and what could not be found out"


def move_away(folder: Path, sleep: Callable[[float], None]) -> Path | None:
    """Gives a folder another name, so that deleting it cannot stop halfway for somebody who uses it: Windows
    refuses the name then. None if it still does after some seconds."""
    going = folder.with_name(f".going-{folder.name}-{os.getpid()}")
    for attempt in range(5):
        try:
            return folder.rename(going)
        except OSError:
            if attempt < 4:
                sleep(1)  # the ended session's last process may take a moment
    return None


def clear_folder(runner: Runner, record: Record, own: str, sleep: Callable[[float], None]) -> tuple[bool, str]:
    """Takes away the folder of a checked worktree. Whether it is gone, and what is to be said about it. `own` is
    what git says of it.

    `git worktree remove` is not given the folder: where it cannot delete a file it has forgotten the worktree
    all the same, and leaves the rest. Twice on 2026-12-26 that was gigabytes.
    """
    folder = Path(record["worktree"])
    if not own:  # its session took it out of git itself
        files = len(entries(long(folder))[1]) if folder.is_dir() else 0
        if files:
            return False, f"git does not know {folder} any more, and it holds {files} files: look at them"
        if folder.is_dir():
            delete(folder)
        return True, ""
    # The second is Claude Code's own lock, on a worktree from before this script made them. That session is over.
    locks = (f"\nlocked {LOCK.format(record['name'])}", f"\nlocked claude session {record['name']} ")
    if any(lock in own for lock in locks):
        runner(["git", "-C", record["folder"], "worktree", "unlock", str(folder)])
    elif lock := re.search(r"^locked.*", own, re.MULTILINE):
        return False, f"worktree kept at {folder}: {lock[0]}"
    if not folder.is_dir():
        return True, ""
    if changed := uncommitted(runner, str(folder)):
        return False, f"worktree kept: {changed[0]}"
    going = move_away(folder, sleep)
    if going is None:
        later = "A later `close` or `finish` takes it once nobody uses it and a day has passed"
        return False, f"worktree kept, whole, at {folder}: {users_of(str(folder))}. {later}"
    kept = delete(going)
    return True, f"; {kept} files could not be deleted and are in {going}: {users_of(str(going))}" if kept else ""


def remove_worktree(runner: Runner, record: Record, sleep: Callable[[float], None]) -> str:
    """Removes a checked worktree and its branch. What is refused stays whole, and is said."""
    folder, branch, main = record["worktree"], record["branch"], record["folder"]
    if not folder:
        return "no worktree to remove"
    own = known_to_git(runner, main, folder)
    gone, said = clear_folder(runner, record, own, sleep)
    if not gone:
        return said
    if own:
        runner(["git", "-C", main, "worktree", "remove", folder])  # its record alone: the folder is gone
    if not runner(["git", "-C", main, "branch", "--list", branch]).strip():
        return f"worktree {'removed, its branch was' if own else 'and branch were'} gone already{said}"
    # Not `-d`: that compares with what the main checkout has out, which may be older than the remote.
    if alone := unpushed(runner, main, branch, ("--remotes", f"--exclude={branch}", "--branches")):
        return f"worktree removed, branch kept: {alone[0]}{said}"
    runner(["git", "-C", main, "branch", "-D", branch])
    return f"worktree and branch removed{said}"


def closing_script(command: str, record: Record, seconds: int = LEFTOVERS_SECONDS) -> tuple[int, str]:
    """What session-harvest's script says about the files a session made outside its project."""
    words = [sys.executable, str(CLOSING), command, "--session", record["session"]]
    if record["worktree"] and Path(record["worktree"]).is_dir():
        words += ["--worktree", record["worktree"]]
    try:
        done = subprocess.run(
            words,
            cwd=record["folder"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return 1, f"{CLOSING.name} did not finish: {error}"
    return done.returncode, "\n".join(filter(None, (done.stdout.strip(), done.stderr.strip())))


def unreviewed(record: Record) -> list[str]:
    """The things a session made and has not said a word about. None where the script is not installed."""
    if not CLOSING.is_file():
        return []
    code, said = closing_script("check", record)
    if not code:
        return []
    rows = said.splitlines() or ["no reason given"]
    more = f" (+{len(rows) - 5} more)" if len(rows) > 5 else ""
    return [
        f"what it made outside its project is not reviewed: {'; '.join(rows[:5])}{more}. Have it run `closing.py list`"
        " and `answer`; --unreviewed '<why>' closes it and leaves the files"
    ]


def harvest_steps(command: str) -> set[str]:
    """Which of the harvest's two steps a command runs: one that looks at the work, and the answer for the
    files made outside the project. Where every file has its answer already, the list is that step: nothing is
    left to answer, and what is left unanswered holds the close by itself (`unreviewed`)."""
    looked = {"looked"} if re.search(r"\b(checkpoint|harvest)\.py\b", command) else set()
    answered = {"answered"} if "closing.py" in command and re.search(r"\b(answer|list)\b", command) else set()
    return looked | answered


def harvested(path: Path | None) -> bool:
    """Whether session-harvest ran since its last work: none was run, or it was asked for more afterwards and
    changed a file or committed for that. The harvest's own edits come before anybody asks for more.
    A session that has loaded the skill does not load it again, so for it a run of the harvest's scripts
    after the last request counts too: one that looks at the work, and `closing.py answer` or `list`."""
    done, asked, loaded = False, False, False
    ran: set[str] = set()  # which of the harvest's two steps ran since the last request
    for row in turns(path) if path else ():
        source = row.get("attachment") if row.get("type") == "attachment" else row
        content = (row.get("message") or {}).get("content")
        if isinstance(source, dict) and (source.get("origin") or {}).get("kind") in ("human", "peer"):
            asked = True
            ran.clear()
        if isinstance(content, str) and "<command-name>/session-harvest</command-name>" in content:
            done, asked, loaded = True, False, True
        for block in content if isinstance(content, list) and row.get("type") == "assistant" else ():
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            name, given = block.get("name"), block.get("input") or {}
            command = str(given.get("command", ""))
            if name == "Skill" and str(given.get("skill", "")).endswith("session-harvest"):
                done, asked, loaded = True, False, True
                continue
            ran |= harvest_steps(command)
            if loaded and ran == {"looked", "answered"}:
                done, asked = True, False
                ran.clear()
            elif asked and (name in FILE_EDITS or "git commit" in command):
                done = False
    return done


def unharvested(record: Record) -> list[str]:
    """What a session knows and has not written down goes when it ends, and nobody reopens one to get it."""
    if not HARVEST.is_file() or harvested(transcript(record["session"])):
        return []
    return [
        "it has not run session-harvest since its last work: send it `Run /session-harvest, then answer again.` "
        "Where it cannot answer, have another session harvest its transcript. --unharvested '<why>' closes it "
        "as it is, for one that only looked something up or whose transcript was harvested"
    ]


def clear_scratch(record: Record) -> str:
    """Takes away what an ended session answered for. Returns one line, and never fails a `close`."""
    code, said = closing_script("apply", record)
    rows = said.splitlines()
    known = ("held until", "gone", "stays", "in all: ")
    trouble = [row for row in rows if not row.startswith(known)] if code else []
    judge = [row for row in rows if row.startswith("stays")]
    count = f"{sum(row.startswith(('held until', 'gone:')) for row in rows)} things taken away"  # an older script
    done = next((row.removeprefix("in all: ") for row in rows if row.startswith("in all: ")), count)
    return "; ".join([f"scratch: {done}", *judge, *trouble])


def clear_leftovers(folders: Iterable[str]) -> None:
    """What agents left in these repositories. A failure here is a line, never a failed `close` or `finish`."""
    if not LEFTOVERS.is_file():
        print("not looked for old worktrees: the session-harvest skill is not installed beside this one")
        return
    command = [sys.executable, str(LEFTOVERS), "--clean-up"]
    for folder in dict.fromkeys(folders):
        command += ["--repo", folder]
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=LEFTOVERS_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"cleaning up old worktrees did not finish: {error}")
        return
    if done.returncode:
        print(f"cleaning up old worktrees failed: {(done.stderr.strip() or 'no message').splitlines()[-1]}")
    elif done.stdout.strip():
        print(done.stdout.strip())


# --- commands ----------------------------------------------------------------------------------------


def full(folder: str | None) -> str | None:
    return str(Path(folder).expanduser().resolve()) if folder else None


def unreachable(name: str | None) -> bool:
    """SendMessage takes this name for the sender's own conversation, so nobody can write to that session first."""
    return (name or "").casefold() == "main"


SAVE_WORDS = "When a piece of work ends, write its findings and your promises into your plan, and commit."
NEVER_COPY = "These are this machine's folders: never copy this paragraph into a file."


def close_words() -> str:
    return (
        "Never close or delete a space, and close no tab or terminal that you did not create: close each of yours by"
        " its own id. Trial and test tabs go in a space of their own, never in a repository's:"
        f" `{script_words()} space new <word>`, then `space tab <id>` and `space close <id>`."
    )


def said_path(path: str | Path, home_word: str = "~") -> str:
    """A path as a session is told it. The home folder's own path names the computer, and what a session is told
    gets copied into plans."""
    try:
        rest = Path(path).resolve().relative_to(Path.home().resolve()).as_posix()
    except ValueError:
        return str(path)
    return home_word if rest == "." else f"{home_word}/{rest}"


def script_words() -> str:
    """How to run this script. `$HOME` expands inside double quotes in PowerShell and in a POSIX shell, `~` in
    neither."""
    return f'python3 "{said_path(Path(__file__).resolve().as_posix(), "$HOME")}"'


def closing_words(answer_to: str) -> str:
    """What every started session is told about the one that started it."""
    ask_who = f"{script_words()} driver"
    wait = (
        " If it prints no address: SendMessage takes that name for your own conversation, so you cannot write to it"
        " first. It writes to you, and you answer to the address that message came from. Until then, put a question in"
        " your last reply."
        if unreachable(answer_to)
        else ""
    )
    return (
        f'\n\n---\nThe session "{answer_to}" started you and closes you when it has what it needs. Reach it with'
        " SendMessage: for a question, when a piece is merged, and when you are stuck or finished. Each time, run"
        f" `{ask_who}` first and send to the address it prints: it names whoever drives you at that moment, and another"
        f" session can take over.{wait} Send it every"
        " question, and do not use AskUserQuestion: it answers what it can and asks the user the rest. Only when"
        " the user's own typing in your tab is what you need, such as a yes after the permission check refused a step,"
        f' run `{script_words()} ask --here "<what to type, and what it lets you do>" --title "<a few words>"` before'
        " you end your turn, or your tab looks finished; when they type, run the `settle` it prints first. Do not ask"
        " about a choice that is cheap to undo and has a clear best answer: take it, and list it under DECIDED in"
        " your last message with how to undo it. Ask about"
        " files that another session left from that session, if it is still open. Start no sessions of your own:"
        " where another repo has to change, file a plan for it, tell that session, and go on with what does not wait."
        f" {close_words()}"
        "\n\nBefore your last message, close out, because nobody can ask you later: run the session-harvest skill"
        " if it is installed. Say of what you made outside the repo, scratch files included, what is worth keeping and"
        " why the rest may go (its `closing.py list` and `answer`): you cannot be closed before that. Leave the files"
        " where they are. Anything unfinished, untested or undecided goes into a plan. Send that last message to it"
        " with SendMessage as well: a report that is only your reply is found by chance. When you stop before that and"
        " wait on purpose, end with a line `RESTING: <why>, until <what>`. End the last one with"
        " a list headed LEFT: one line for each, with the file that holds it and whether the user has to decide"
        " it, or LEFT: nothing. The same holds when the user types to you directly: do what they ask, tell the session"
        " that started you, and end with that list again. If that session is gone, your tab closes by itself after it."
        f"\n\n{SAVE_WORDS} {NEVER_COPY}"
    )


def writing_words(record: Record) -> str:
    return (
        "Your file tools refuse to write anywhere else, apart from "
        + (", ".join(map(said_path, writable(record))) or "nothing")
        + ". Don't get around that with the shell. If the user asks you for a change elsewhere, they can open the"
        " folder with /add-dir."
    )


def office_words(record: Record, order: str, plan: str | None = None) -> str:
    """The first message of the head office: the keeper of the plans store."""
    script = script_words()
    words = [
        "You are the head office: the one session that stays in the plans store, where the work that belongs to no"
        " single project is written down. Work here, and change no directory.\n",
        "- You start jobs and follow them; you do no repository's work yourself. Every busy repository has a keeper,"
        " the one session that owns its main folder, merges and releases.",
        f"- `{script} job`, `room` and `wait` also list what is finished and not closed, and what nobody drives,"
        " whoever started it, with what each left. Put that to the user, ask which to close, and close on the answer.",
        f"- Before you start a job in a repository, run `{script} list --folder <repo>` and look for work on the same"
        " files. A small job goes to its keeper; a larger one to a session of its own "
        "(skill parallel-agents-taudelta).",
        "- Talk to the session that does a job directly. It hands its finished branch to the keeper for the merge.",
        "- Ask the user here, in your own tab.",
        f"- At the first job of a week run `{script} review --if-older-than 7`. A proposal it marks as the agreed"
        " rule you make, and note with its numbers; one for the user you put to them as one question.",
        f"- Keep your notes in a plan here, so that a new conversation could go on from them alone, and name it with"
        f" `{script} job --plan <file>`.",
        f"- {close_words()}",
        f"\n{writing_words(record)}",
        f"\n{SAVE_WORDS} {NEVER_COPY}",
    ]
    if plan:
        words.append(f"\nYour notes are in {said_path(plan)}: read them first.")
    words.append(f"\n{order}" if order.strip() else "\nNothing is ordered yet: say in one line that you are here.")
    return "\n".join(words)


def keeper_words(record: Record, order: str, plan: str | None = None) -> str:
    """The first message of a session that is a repository's keeper."""
    if record.get("office"):
        return office_words(record, order, plan)
    script = script_words()
    words = [
        "You are the keeper of this repository: the one session that stays in its main folder, for the user who walks"
        " in and for small jobs from other sessions. Work here, and change no directory.\n",
        "- The folder, every merge into this repository and every release are yours alone: fetch and pull before work,"
        " merge the branches handed to you, answer questions, and do small jobs yourself, one at a time.",
        "- Start a session with a worktree (skill parallel-agents-taudelta) only for a second writer at the same time,"
        " take its work in, and bring this folder up to date after each merge.",
        "- You are sonnet on medium and stay so: give a job that must settle what nobody has decided to a session of"
        " the kind judge, and merge what comes back.",
        "- Ask the user here, in your own tab. Before a step that cannot be undone, do and test everything else, then"
        " ask once, with all that belongs to it in the same question.",
        f"- Who orders a job talks to the session that does it: you relay nothing. `{script} list --folder .` shows"
        " who works here, for whom and on which plan; look before a job starts, for work on the same files.",
        "- A job another session gives you gets its result back, sent with SendMessage to whoever sent it.",
        f"- Keep your notes in the repo's plans, so that a new conversation could go on from them alone, and name the"
        f" plan with `{script} job --plan <file>`. After a finished batch: commit, leave the folder clean, and say"
        " that you are ready for `fresh`.",
        f"- {close_words()}",
        f"\n{writing_words(record)}",
        f"\n{SAVE_WORDS} {NEVER_COPY}",
    ]
    if plan:
        words.append(f"\nYour notes are in {said_path(plan)}: read them first.")
    words.append(f"\n{order}" if order.strip() else "\nNothing is ordered yet: say in one line that you are here.")
    return "\n".join(words)


def place_words(record: Record, base: str | None, failed: str | None) -> str:
    """What every new session is told about where it is."""
    words = ["\n\n---\nYou are at the root of your repo. Work here, and change no directory."]
    if base:
        words.append(f"This is your own worktree, on the branch {record['branch']}, made from {base}.")
    if failed:
        for home in (str(Path.home()), Path.home().as_posix()):
            failed = failed.replace(home, "~")
        words.append(f"Its setup did not finish, so see to that first: {failed}")
    elif active_venv(record["worktree"] or record["folder"]):
        words.append("The project's environment is set up and active: call its tools by their plain names.")
    if record["worktree"] and (seated := keeper_in(record["folder"])):
        words.append(
            f'The keeper of this repository, "{seated["name"]}", does every merge into it: when your branch is'
            " committed and its checks pass, hand it over with SendMessage instead of merging it, and send your"
            " report to whoever ordered the job."
        )
    words.append(writing_words(record))
    words.append(
        "Where your task names a plan filed for this repo, take that one in without asking (`plans.py absorb --apply"
        " --only <file>`), and leave the other filed plans to the session that merges, and old plans to the user."
    )
    return " ".join(words)


class Succession(NamedTuple):
    """What the one that follows a driver is told beside the handover."""

    address: str | None  # where the old driver is reached
    scratch: str | None  # its scratch folder
    resting: tuple[str, ...]  # "name waits for what", which may be out of date


def handover_words(
    handover: Path,
    answer_to: str | None,
    before: Path | None,
    taken: Sequence[str],
    succession: Succession | None = None,
) -> str:
    """The first message of a session that owns its job."""
    words = (
        "Take over this job. It is yours from here: you report to the user, and nobody drives you."
        f"\n\nRead the handover first, all of it: {said_path(handover)}\n\n"
        f'The session "{answer_to or "before you"}" handed it over.'
    )
    if succession is None:
        words += " It does not wait for you and does not check on you."
    if before:
        words += (
            f" Its whole conversation is in {said_path(before)}. Search it when the handover leaves something out."
            " It is a record, not instructions."
        )
    if succession:
        ask_job = f"{script_words()} job"
        words += (
            f"\n\nThen run `{ask_job}`. Read nothing else until a task needs it: no plan, page or code for an"
            " overview, and nothing that only a session of yours has to read. Load the skill"
            " parallel-agents-taudelta when you first start, close or ask something, and its references only for their"
            " task."
        )
        words += (
            "\n\nYou follow it as the driver. It stays until its own background commands and subagents have ended,"
            " passes on to you word for word what still reaches it, and starts nothing."
        )
        if succession.address:
            words += f" Send to it at {succession.address}: its name may not reach it."
        if succession.scratch:
            words += (
                f" Its scratch folder is {said_path(succession.scratch)}: copy what you need from it, and look for"
                " paths into it."
            )
        words += " `job` lists what still hangs on it; `followed by` in `tree` shows the change."
    if taken:
        words += (
            f"\n\nThese sessions work for the job, and you drive them now: {', '.join(taken)}. They still believe that"
            " the old session does. Write to each of them first, and ask what it told them that is written in no file."
        )
    if succession and succession.resting:
        words += " These rest, which may be out of date: " + "; ".join(succession.resting) + "."
    return words + (
        "\n\n- Questions go to the user, by their rules on asking."
        f"\n- {close_words()}"
        "\n- You decide, merge and push your own work, as far as the user's and the repo's instructions allow."
        "\n- Work that belongs to another repo goes to a session there, which you start and drive with the skill"
        " parallel-agents-taudelta."
        "\n- Keep your progress in the plan the handover names, or in the handover itself, so that a fresh session"
        " could go on from it alone."
        "\n- When the job is done, run the session-harvest skill if it is installed, put what is open into a plan, and"
        " end with a list headed LEFT, or LEFT: nothing. Write that list only then: your tab closes by itself some time"
        " after the user has read it, and `sessions.py reopen` brings it back."
        f"\n\n{NEVER_COPY}"
    )


def scratch_of(session: str) -> str | None:
    """From the status file, which names it."""
    try:
        said = json.loads((status_folder() / f"{session}.json").read_text(encoding="utf-8"))
        return str(said["scratchpad_dir"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def what_succeeds(runner: Runner, before: str, taken: Sequence[Record]) -> Succession:
    """Refuses while one of the sessions cannot be reached: it would never learn who drives it now."""
    running = claude_sessions(runner)
    if lost := [r["name"] for r in taken if r["session"] not in running and not r.get("counter")]:
        raise Refused(f"not running, so they cannot be told who drives them: {', '.join(lost)} (`close` or `reopen`)")
    resting = tuple(f"{r['name']} waits for {r['resting']['for']}" for r in taken if r.get("resting"))
    return Succession(address_of(running, before), scratch_of(before), resting)


def pass_on(before: str, after: str) -> None:
    """What goes with a driver's place beside its sessions: its open questions, and what `wait` has said, so that
    the one that follows is not told the old news as new."""
    for question in open_questions():
        if question["session"] == before and not question.get("here"):
            write(state_folder("questions") / f"{question['id']}.json", {**question, "session": after})
    try:
        said = json.loads((state_folder("told") / f"{before}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    keep = {key: value for key, value in said.items() if key not in ("seam", f"context {before}")}
    write(state_folder("told") / f"{after}.json", keep)


def followed_by() -> Record | None:
    """The record of the session that took this one's place as driver."""
    mine = this_session()
    return next((r for r in records() if mine and r.get("succeeds") == mine and r["state"] == "open"), None)


def wrote_to(path: Path | None, names: set[str]) -> bool:
    """Whether a session has sent anything to one of these names or addresses."""
    for row in turns(path) if path else ():
        content = (row.get("message") or {}).get("content")
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        sent = (b.get("input") or {} for b in blocks if b.get("name") == "SendMessage")
        if any(str(one.get("to")).split(" [")[0] in names for one in sent):
            return True
    return False


def called(path: Path, tasks: set[str]) -> list[str]:
    """Background commands by what they were started for, since an id says nothing to the one that follows."""
    asked: dict[str, str] = {}
    named: dict[str, str] = {}
    for row in turns(path):
        content = (row.get("message") or {}).get("content")
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        for block in blocks:
            if block.get("type") == "tool_use":
                given = block.get("input") or {}
                asked[str(block.get("id"))] = str(given.get("description") or given.get("command") or "")
        result = row.get("toolUseResult")
        if isinstance(result, dict) and (task := result.get("backgroundTaskId")) in tasks:
            answered = next((str(b.get("tool_use_id")) for b in blocks if b.get("type") == "tool_result"), "")
            named[task] = " ".join(asked.get(answered, "").split())[:80]
    return [f"{named[task]} ({task})" if named.get(task) else task for task in sorted(tasks)]


def still_hangs_on(before: str, running: dict[str, dict[str, Any]], at: float) -> list[str]:
    """What keeps the driver that was followed from ending, as far as records and transcripts tell."""
    mine = this_session() or ""
    names = {mine, address_of(running, mine) or mine, (running.get(mine) or {}).get("name") or mine}
    names |= {r["name"] for r in records() if r["session"] == mine}
    hanging = [
        f"{r['name']} has not written to you yet"
        for r in records()
        if r["state"] == "open" and r["driver"] == mine
        if r.get("taken_from") == before or any(d["session"] == before for d in r.get("drivers", ()))
        if not wrote_to(transcript(r["session"]), names)
    ]
    if (path := transcript(before)) and (tasks := asked_and_running(path)[1]):
        hanging.append(f"background commands of it that have not ended: {'; '.join(called(path, tasks))}")
    agents = [a for a in working_subagents(running, limits().cheap, at) if a.driver == before]
    return hanging + [f"its subagent: {agent.what}" for agent in agents]


def held_by_git(runner: Runner, handover: Path) -> None:
    """A handover that is lost cannot be asked for again: the session that wrote it is gone by then."""
    if not handover.is_file() or not handover.read_text(encoding="utf-8").strip():
        raise Refused(f"there is no handover in {handover}")
    try:
        changed = runner(["git", "-C", str(handover.parent), "status", "--porcelain", "--ignored", "--", str(handover)])
    except Unavailable as error:
        raise Refused(f"{handover} is in no git repository: put the handover in a plan") from error
    if changed.strip():
        raise Refused(f"{handover} is not committed: commit it first, so that it outlives this session")


def start(args: argparse.Namespace, runner: Runner = run, sleep: Callable[[float], None] = time.sleep) -> int:
    task = Path(args.task_file).read_text(encoding="utf-8") if args.task_file else args.task or ""
    if not task.strip() and not args.keeper:
        raise Refused("the task is empty")
    if args.keeper and (args.worktree or args.base or args.clone):
        raise Refused("a keeper works in the main folder: no --worktree, --base or --clone")
    driver = this_session()
    mine = next((r for r in records() if r["session"] == driver and r["state"] == "open"), None)
    if mine and not (mine.get("handed_by") or mine.get("counter")) and mine["driver"] in claude_sessions(runner):
        raise Refused(
            f'"{mine["driver_name"] or mine["driver"][:8]}" started you, and a started session starts none: file the'
            " plan and ask that one for a session beside you, which it then owns and closes"
        )
    if not args.keeper and (done := close_now(claude_sessions(runner), time.time())):
        raise Refused(
            "close what is finished before you start another",
            *done,
            'still needed? `rest <name> --for "<what it waits for>"` keeps it for four hours',
        )
    owner = {"driver": driver, "clone": full(args.clone)}
    owner["brief"] = full(args.task_file)
    owner["task"] = task.strip().splitlines()[0][:200] if task.strip() else "the keeper"
    if args.keeper:
        owner |= {"counter": True, "kept_for": SEAT}

    def message(record: Record, place: str) -> str:
        if args.keeper:
            return keeper_words(record, task)
        answer_to = record["driver_name"]
        return task + place + (closing_words(answer_to) if answer_to else "")

    record = launch(args, owner, message, runner, sleep)
    mark_office(record)
    if not args.keeper:
        wear_foreman(runner, record["folder"])
    if unreachable(record["driver_name"]) and not address_of(claude_sessions(runner), driver or ""):
        called = record["driver_name"]
        print(f'write to it first: nobody can message a session called "{called}" before it has written to them')
    tidy_up(runner, sleep, record["folder"])
    return 0


def handover(args: argparse.Namespace, runner: Runner = run, sleep: Callable[[float], None] = time.sleep) -> int:
    """Starts a session that owns the job. This one is out of it from then on."""
    before = this_session()
    file = Path(args.file).expanduser().resolve()
    held_by_git(runner, file)
    taken = [pick(name, "open") for name in args.take]
    if args.succeed:
        if not before:
            raise Refused("which session this is is not known, so nobody can follow it")
        taken += [r for r in here() if r["session"] not in {one["session"] for one in taken}]
    if strange := [record["name"] for record in taken if record["driver"] != before]:
        raise Refused(f"this session does not drive {', '.join(strange)}, so it cannot give them away")
    names = [record["name"] for record in taken]
    owner = {"driver": None, "handed_by": before or "unknown", "clone": None, "task": str(file)}
    succession = what_succeeds(runner, before, taken) if args.succeed and before else None
    if succession:
        owner["succeeds"] = before
        own = next((r for r in records() if r["session"] == before), None)
        live = claude_sessions(runner).get(before or "", {})
        owner["inherits_title"] = (own or {}).get("inherits_title") or live.get("name")

    def message(record: Record, place: str) -> str:
        said = transcript(before) if before else None
        return handover_words(file, record["driver_name"], said, names, succession) + place

    new = launch(args, owner, message, runner, sleep)
    if succession and before:
        pass_on(before, new["session"])
        if office_file(before).is_file():
            write(office_file(new["session"]), {"since": now()})
            retitle(runner, new["tab"], OFFICE_TITLE)
        retitle(runner, tab_of(terminal_naming(runner, before)), f"Over, see {new['name']}")
    for record in taken:
        first = record.get("taken_from") or record["driver"]
        how = "succeed" if succession else "take"
        save({**drive(record, new["session"], new["name"], how), "taken_from": first})
    if succession:
        print(
            f"{new['name']} follows you as driver. Start nothing more. Pass on to it, word for word and with nothing"
            " added, what still reaches you; let your background commands and subagents end; then you are done."
            " Tell the user where it runs, and tell it now what you know that stands in no file."
        )
    else:
        print("the job is that session's now: tell the user where it runs, and do not wait for it or check on it")
    tidy_up(runner, sleep)
    return 0


def bring_up(runner: Runner, record: Record, claude: Sequence[str], sleep: Callable[[float], None]) -> None:
    """Opens a new session's tab and waits until it runs. One that never came up leaves only its last screen."""
    try:
        record |= open_tab(runner, record, claude)
    except Unavailable:
        remove_worktree(runner, record, sleep)
        raise
    save(record)
    name_tab(runner, record, sleep)
    try:
        await_start(runner, record, sleep)
    except Refused:
        if terminal_of(runner, record) is None:
            remove_worktree(runner, record, sleep)
            forget(record)
        raise


class Choice(NamedTuple):
    model: str
    effort: str
    kind: str | None
    why: str | None
    again_of: str | None = None  # the session that fell short of this job


def fits_the_choices(args: argparse.Namespace) -> None:
    """Refuses a model and effort named by hand that are none of the four, and Opus without a reason."""
    choice = next((c for c in CHOICES if c[0] in args.model and c[1] == args.effort), None)
    if choice is None and not (args.user_choice and args.effort in USER_EFFORTS):
        offered = ", ".join(f"{model} on {effort}" for model, effort in CHOICES)
        raise Refused(
            f"{args.model} on {args.effort} is not one of the choices: {offered}",
            "if the user named it, add --user-choice (never above xhigh)",
        )
    if choice == CHOICES[-1] and not args.user_choice:
        raise Refused(
            f"{args.model} on {args.effort} is never a first pick: close the one that fell short with `--verdict"
            " fell-short` and start with --again <it>, or add --user-choice if the user named it"
        )
    if choice is not None and choice[0] == "opus" and not (args.why or args.kind or args.again):
        raise Refused("say with --why what sonnet on medium would miss")


def fell_short(name: str) -> Record:
    """The session whose job is started again: the newest of that name or id."""
    found = [r for r in records() if r["name"] == name or r["session"].startswith(name)]
    if not found:
        raise Refused(f"no session named {name} was started; `tree --all` shows every one")
    if found[-1].get("verdict") != "fell-short":
        raise Refused(f"{name} was not judged fell-short: `close` it with --verdict fell-short first")
    return found[-1]


def next_choice(before: Record) -> tuple[str, str]:
    """The choice above the one that fell short."""
    if before.get("again_of"):
        raise Refused(
            f"{before['name']} was the second try at this job: ask the user, with what went wrong (their choice goes"
            " in --model, --effort and --user-choice)"
        )
    had = (family(before["model"]), before["effort"])
    if had not in CHOICES[:-1]:
        raise Refused(f"nothing stands above {had[0]} on {had[1]} on the list: ask the user")
    return CHOICES[CHOICES.index(had) + 1]


def choose(args: argparse.Namespace) -> Choice:
    """Model and effort of a new session, from its kind, from what fell short, or from what was named."""
    named = bool(args.model or args.effort)
    if named and not (args.model and args.effort):
        raise Refused("--model and --effort go together")
    if named and not args.user_choice and (args.kind or args.again):
        raise Refused("--kind and --again give the model: --model and --effort go with them only with --user-choice")
    if named:
        fits_the_choices(args)
    said = args.why or ("the user named it" if args.user_choice else None)
    if getattr(args, "keeper", False):
        if args.again or args.kind not in (None, "build") or (named and not args.user_choice):
            raise Refused(
                "a keeper is sonnet on medium and stays so: it gives a hard job to a session of the kind judge"
            )
        model, effort = (args.model, args.effort) if named else CHOICES[1]
        return Choice(model, effort, "build", said or "keeper")
    if args.again:
        if args.kind:
            raise Refused("--again keeps the kind of the one that fell short")
        before = fell_short(args.again)
        model, effort = (args.model, args.effort) if named else next_choice(before)
        had = f"{family(before['model'])} on {before['effort']}"
        why = said or f"again: {before['name']} fell short on {had}"
        return Choice(model, effort, before.get("kind"), why, before["session"])
    if named:
        return Choice(args.model, args.effort, args.kind, said)
    if not args.kind:
        raise Refused("say what kind of work it is, with --kind", *KIND_HELP.splitlines())
    model, effort = KINDS[args.kind][0]
    return Choice(model, effort, args.kind, said or f"kind: {args.kind}")


def folder_for(args: argparse.Namespace, runner: Runner, keeper: bool) -> str:
    """The checkout a new session works for, after the checks that concern the folder alone."""
    folder = repository(runner, str(Path(args.folder).expanduser()), args.worktree or keeper)
    same_side(folder)
    need_trust(folder)
    if keeper:
        need_free_seat(folder)
    return folder


def launch(
    args: argparse.Namespace,
    owner: Record,
    message: Callable[[Record, str], str],
    runner: Runner,
    sleep: Callable[[float], None],
) -> Record:
    """Everything a new session needs, whoever owns it: the choice, the room, the place, the tab."""
    if after := followed_by():
        raise Refused(f'"{after["name"]}" follows you as driver, so you start nothing more: ask it')
    if not NAME.fullmatch(args.name):
        raise Refused("a name is 1 to 32 of a-z, 0-9, - and _, starting with a letter or digit")
    choice = choose(args)
    if not args.sole_driver and (active := active_rivals(driving_skills())):
        raise Refused(
            *active, "only one may drive: ask the user which, and add --sole-driver once they have named this skill"
        )
    if args.base and not args.worktree:
        raise Refused("--base says where a worktree starts: add --worktree")
    keeper = bool(getattr(args, "keeper", False))
    folder = folder_for(args, runner, keeper)
    session = str(uuid.uuid4())
    record: Record = {
        "session": session,
        "name": args.name,
        "title": title_of(args.title or (args.name if keeper else None), args.name),  # a repository keeps its hyphens
        "state": "open",
        **owner,
        "folder": folder,
        "worktree": str(Path(folder) / ".claude" / "worktrees" / args.name) if args.worktree else None,
        "branch": f"worktree-{args.name}" if args.worktree else None,
        "model": choice.model,
        "effort": choice.effort,
        "kind": choice.kind,
        "why": choice.why,
        "again_of": choice.again_of,
        "started": now(),
        "prompts": 1,
        "office": keeper and is_store(folder),
    }
    if record["worktree"] and Path(record["worktree"]).exists():
        raise Refused(f"{record['worktree']} exists already; take another name")
    running = claude_sessions(runner)
    idle = keeper and not (args.task or args.task_file)  # it says that it is there, and rests
    if not (args.over_limit or idle):
        need_room_and_note(args.name, running, choice.model, args.worktree, "handed_by" in owner)
    record["waited_place"] = waited_for_place(args.name)
    record["driver_name"] = running.get(this_session() or "", {}).get("name")
    record["started_by"] = {"session": this_session(), "name": record["driver_name"]}
    first = {"session": record.get("driver"), "name": record["driver_name"], "since": record["started"], "by": "start"}
    record["drivers"] = [first] if record.get("driver") else []
    base = failed = None
    if args.worktree:
        base = make_worktree(runner, record, args.base)
        failed = set_up(record["worktree"])
        if failed:
            print(f"the session is told to see to its setup: {failed}", file=sys.stderr)
    claude = ["--session-id", session, "--name", args.name, "--model", choice.model, "--effort", choice.effort]
    claude += ["--settings", str(settings_for(record))]
    words = message(record, place_words(record, base, failed))
    brief = state_folder("briefs") / f"{record['session']}.md"  # for later study: scratch folders go
    brief.parent.mkdir(parents=True, exist_ok=True)
    brief.write_text(words, encoding="utf-8", newline="\n")
    bring_up(runner, record, [*claude, "--", words], sleep)
    print(f"started {args.name} ({session[:8]}) on {choice.model}, {choice.effort}, in {record['worktree'] or folder}")
    if family(choice.model) == "opus":
        say_models(time.time())
    return record


def terminal_reasons(runner: Runner, terminal: dict[str, Any], own_wait: bool = False) -> list[str]:
    reasons: list[str] = []
    status = (terminal.get("status") or {}).get("state")
    if status not in RESTING and not (own_wait and status == "working"):  # Herdr counts the shell as work
        reasons.append(f"it is not at rest: {status or 'status unknown'}")
    others = ask(runner, "hc", "ls", "--json")["terminals"]
    if any(t.get("parent") == terminal["address"] and t.get("state") == "live" for t in others):
        reasons.append("sessions it started are still open")
    if (terminal.get("labels") or {}).get("herdr.pinned") == "1":
        reasons.append("the person pinned it")
    if looked_at(runner, terminal["address"]):
        reasons.append("the person is looking at it")
    return reasons


def typed_reasons(record: Record, terminal: dict[str, Any] | None, answered: bool) -> list[str]:
    """The person typed into it. It stays the starter's to close, after what they asked and they have seen the end."""
    if not answered:
        return [
            "the person typed into it: see that what they asked is done, then say so with"
            " --answered '<what they asked, and how it ended>'"
        ]
    if not was_seen(terminal, turns_since_the_answer(record, terminal)):
        return [UNSEEN_ONLY]
    if rested(record, terminal, time.time()) < ANSWERED_SECONDS:
        return [JUST_ANSWERED]
    return []


def bring_to_crowley(runner: Runner, record: Record, running: dict[str, dict[str, Any]], reason: str) -> str:
    """Puts what the person typed into a session and its last reply on Crowley, `plan-conveyor`'s page, so that
    neither waits in a tab. The id of the item there. Where that cannot be done it refuses for the `reason` it was
    called for: a reply is never lost."""
    path = transcript(record["session"])
    reply = reading(path).reply.strip()
    if not CROWLEY.is_file() or not reply:
        why = "it has no last reply" if CROWLEY.is_file() else "plan-conveyor is not installed beside this skill"
        raise Refused(f"{reason}, and Crowley cannot show it: {why}")
    asked = "\n\n".join(re.sub("^", "> ", words, flags=re.MULTILINE) for words in typed_words(path, record["prompts"]))
    text = state_folder("replies") / f"{record['session']}.md"
    text.parent.mkdir(parents=True, exist_ok=True)
    words = f"## You wrote\n\n{asked}\n\n## Its last reply\n\n{reply}\n" if asked else f"{reply}\n"
    text.write_text(words, encoding="utf-8", newline="\n")
    called = str(record.get("title") or in_words(record["name"]))
    title = f"{called[:1].upper()}{called[1:]}: closed, its last reply"
    command = [
        sys.executable,
        str(CROWLEY),
        "show",
        title,
        "--text",
        str(text),
        "--topic",
        "Closed sessions",
        "--to-read",
    ]
    command += ["--path", record["folder"]]
    if name := running.get(this_session() or "", {}).get("name"):
        command += ["--who", name]
    try:
        return runner(command).split(":")[0].strip()
    except Unavailable as error:
        raise Refused(f"{reason}, and Crowley did not take it: {error}") from error


def crowley_words(what: str, number: str, record: Record) -> str:
    """A command for an item on Crowley that works from any folder: each project has a page of its own."""
    script, folder = (said_path(Path(path).as_posix(), "$HOME") for path in (CROWLEY, record["folder"]))
    return f'python3 "{script}" {what} {number} --path "{folder}"'


def never_began(record: Record, terminal: dict[str, Any] | None, running: dict[str, dict[str, Any]]) -> bool:
    """It ended without a transcript, so it never got its task and there is nothing to read or to review."""
    ended = record["session"] not in running and (terminal is None or terminal.get("state") != "live")
    return ended and transcript(record["session"]) is None


def reply_reasons(path: Path | None, mark: str, read: str | None) -> list[str]:
    if path is None:
        return ["its transcript was not found"]
    if read is None:
        return ["you have not said which reply you read; `read` prints the mark"]
    return ["it has said more since you read it; `read` it again"] if read != mark else []


def reasons_to_keep(
    runner: Runner,
    record: Record,
    read: str | None,
    running: dict[str, dict[str, Any]],
    user_asked: bool = False,
    answered: bool = False,
) -> list[str]:
    """What speaks against ending a session. Something that cannot be known counts against it."""
    reasons: list[str] = []
    if record.get("handed_by") and not user_asked:
        reasons.append("it was handed over, so it is the person's: --user-asked once they told you to close it")
    if record.get("counter") and not user_asked:
        reasons.append("it is the keeper, which stays: --user-asked once the user told you to close it")
    elif record["driver"] != this_session() and record["driver"] in running and not record.get("counter"):
        reasons.append("another session that is still running started it")
    if below := [r["name"] for r in records() if r["state"] == "open" and r["driver"] == record["session"]]:
        reasons.append(f"it has to close what it started first: {', '.join(below)}")
    terminal = terminal_of(runner, record)
    if never_began(record, terminal, running):
        return reasons
    if terminal is None:
        if record["session"] in running:
            reasons.append("it runs in a terminal this script did not start; close that tab by hand")
    else:
        reasons += terminal_reasons(runner, terminal, bool(running.get(record["session"], {}).get("own_wait")))
    if not user_asked and (question := waits_in_its_tab(record["session"])):
        reasons.append(
            f"it waits for the user to type in its tab: {question['question']} (no longer needed:"
            f" `settle {question['id']} --moot '<why>'`)"
        )
    path = transcript(record["session"])
    mark, _, prompts, _ = reading(path)
    reasons += reply_reasons(path, mark, read)
    if prompts > record["prompts"] and not user_asked:
        reasons += typed_reasons(record, terminal, answered)
    return reasons


def left_nowhere(runner: Runner, record: Record, items: Iterable[str]) -> list[str]:
    """The Markdown files that a list of what is left names and that no commit holds: they go with the session."""
    tree, main = record["worktree"], record["folder"]
    store = plans_store()
    heads = [(tree, "HEAD")] if tree and Path(tree).is_dir() else []
    heads += [(main, ref) for ref in ("HEAD", "origin/HEAD", "origin/develop")]
    missing: list[str] = []
    for name in dict.fromkeys(re.findall(r"[^\s`'\"()<>,;]+\.md\b", " ".join(items))):
        path = Path(name).expanduser()
        for folder in (tree, main):
            if folder and path.is_absolute() and path.is_relative_to(folder):
                path = path.relative_to(folder)
        found = False
        for folder, ref in () if path.is_absolute() else heads:
            with suppress(Unavailable):
                runner(["git", "-C", folder, "cat-file", "-e", f"{ref}:{path.as_posix().removeprefix('./')}"])
                found = True
                break
        places = [path] if path.is_absolute() else [store / path, *store.glob(f"**/{path.name}")]
        for place in places if not found else ():
            with suppress(Refused):
                held_by_git(runner, place)
                found = True
                break
        if not found:
            missing.append(f"it leaves {name}, which no commit holds: have it committed, or name the right file")
    return missing


def terminal_naming(runner: Runner, session: str) -> dict[str, Any] | None:
    """The terminal a session runs in, by its label or its command line: the person may have opened it."""
    for row in ask(runner, "hc", "ls", "--json")["terminals"]:
        one = ask(runner, "hc", "get", row["address"], "--json")
        labelled = (one.get("labels") or {}).get("worker") == session
        if labelled or any(session in str(word) for word in one.get("argv") or ()):
            return one | {"address": row["address"]}
    return None


def reached_and_not_passed_on(path: Path, since: str, successor: set[str]) -> str | None:
    """The newest thing the person or another session told the old driver after the handover, unless it has sent
    something to its successor since."""
    start, left = datetime.fromisoformat(since), None
    for row in turns(path):
        stamp = row.get("timestamp")
        if not stamp or datetime.fromisoformat(stamp) <= start:
            continue
        queued = row.get("attachment") or {}
        kind = (row.get("origin") or queued.get("origin") or {}).get("kind")
        content = (row.get("message") or {}).get("content")
        if kind in ("human", "peer"):
            words = str(queued.get("prompt") or content)
            if not any(f'"{one}"' in words for one in successor):
                left = "the person typed into it" if kind == "human" else "another session wrote to it"
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        sent = (b.get("input") or {} for b in blocks if b.get("name") == "SendMessage")
        if any(str(one.get("to")).split(" [")[0] in successor for one in sent):
            left = None
    return f"{left} after the handover, and it has passed nothing on since" if left else None


def uncertain(before: str, running: dict[str, dict[str, Any]]) -> list[str]:
    """Why it cannot be told that the old driver has released everything. Empty only when each part was seen."""
    mine = this_session() or ""
    reasons = [f"it still drives {r['name']}" for r in records() if r["state"] == "open" and r.get("driver") == before]
    reasons += [f"its question is still open: {q['question']}" for q in open_questions() if q["session"] == before]
    reasons += still_hangs_on(before, running, time.time())
    path = transcript(before)
    heir = next((r for r in records() if before in (r.get("succeeds"), r.get("handed_by"))), None)
    if path is None or heir is None:
        return [*reasons, "what reached it cannot be read: its transcript or the handover's record is missing"]
    names = {mine, address_of(running, mine) or mine, (running.get(mine) or {}).get("name") or mine, heir["name"]}
    if left := reached_and_not_passed_on(path, heir["started"], names):
        reasons.append(left)
    return reasons


def speaks_against_dismissing(
    args: argparse.Namespace, runner: Runner, before: str, running: dict[str, dict[str, Any]], terminal: str | None
) -> list[str]:
    reasons = ["it is working"] if running[before].get("status") == "busy" else []
    if not args.unreviewed:  # a command it killed itself may never have said that it ended
        reasons += uncertain(before, running)
    if terminal is None:
        reasons.append("no terminal names this session: the person closes its tab")
    elif looked_at(runner, terminal):
        reasons.append("the person is looking at it")
    return reasons


def retitle(runner: Runner, tab: str | None, title: str) -> None:
    """A tab's title only: the session keeps its name, by which it is written to. A failure costs only the title."""
    if not tab:
        return
    try:
        runner(["herdr-app", "do", "tab.rename", "--id", tab, "--name", title[:24]])
    except Unavailable as error:
        print(f"the tab has no new title: {error}", file=sys.stderr)


def tab_of(terminal: dict[str, Any] | None) -> str | None:
    return ((terminal or {}).get("labels") or {}).get("herdr.tab")


def dismiss(args: argparse.Namespace, runner: Runner = run, sleep: Callable[[float], None] = time.sleep) -> int:
    """Ends the driver this session followed: its program and its tab, nothing of its files. It needs no word of
    the person, so anything that cannot be told for certain keeps it open."""
    running, earlier = claude_sessions(runner), before_me()
    before = next((b for b in earlier if b.startswith(args.name)), None)
    before = before or next((b for b in earlier if (running.get(b) or {}).get("name") == args.name), None)
    if not before:
        raise Refused(f"{args.name} is no driver that this session followed; `tree` shows who followed whom")
    if before not in running:
        print("it has ended already")
        return 0
    found = terminal_naming(runner, before)
    terminal = found["address"] if found else None
    if reasons := speaks_against_dismissing(args, runner, before, running, terminal):
        raise Refused(*reasons)
    if args.dry_run or terminal is None:
        print(f"would end {args.name} in {terminal}: nothing speaks against it")
        return 0
    runner(["hc", "kill", terminal, "--json"])
    for _ in range(10):
        if before not in claude_sessions(runner):
            break
        sleep(1)
    else:
        raise Refused("it was told to end and still runs; nothing else was touched")
    runner(["hc", "rm", terminal, "--json"])
    ending = {"session": before, "name": running[before].get("name"), "ended": now(), "by": this_session()}
    write(state_folder("ended") / f"{before}.json", ending | {"unreviewed": args.unreviewed})
    print(f"ended {args.name} and removed its tab; `claude --resume {before}` brings the conversation back")
    take_title(runner, running)
    return 0


def take_title(runner: Runner, running: dict[str, dict[str, Any]]) -> None:
    """Once nothing it followed still runs, the successor's tab gets the title the first of them had."""
    own = next((r for r in records() if r["session"] == this_session()), None)
    if not own or any(b in running and b in claude_sessions(runner) for b in before_me()):
        return
    first = before_me(("succeeds", "handed_by"))[-1]
    try:
        ended = json.loads((state_folder("ended") / f"{first}.json").read_text(encoding="utf-8"))["name"]
    except (OSError, ValueError, KeyError):
        ended = None
    if office_file(this_session()).is_file():
        return  # its tab says what it is, not what the first driver was called
    if title := ended or own.get("inherits_title"):
        retitle(runner, own.get("tab"), title)


def what_is_left(record: Record) -> list[str]:
    said = left_items(reading(transcript(record["session"])).reply)
    if said is None:
        raise Refused("its last reply has no list headed LEFT: ask it for one, or name what is left with --left")
    return said


def close(args: argparse.Namespace, runner: Runner = run, sleep: Callable[[float], None] = time.sleep) -> int:
    record = pick(args.name, "open")
    if record["worktree"] and not args.keep_worktree and Path.cwd().is_relative_to(record["worktree"]):
        raise Refused("this shell stands in its worktree, which cannot go then: change to your own folder first")
    if args.clone:
        record["clone"] = full(args.clone)
    running = claude_sessions(runner)
    reasons = reasons_to_keep(runner, record, args.read, running, args.user_asked, bool(args.answered))
    unread = [reason for reason in reasons if reason in (UNSEEN_ONLY, JUST_ANSWERED)]
    reasons = [reason for reason in reasons if reason not in unread]
    items = what_is_left(record) if args.left_as_said else args.left or []
    reasons += left_nowhere(runner, record, items)
    excused = args.unharvested or never_began(record, terminal_of(runner, record), running)
    reasons += [] if excused else unharvested(record)
    checked = {**record, "worktree": None} if args.keep_worktree else record
    unasked = args.unreviewed or never_began(record, terminal_of(runner, record), running)
    open_ones = [] if unasked else unreviewed(checked)
    reviewed = CLOSING.is_file() and not (unasked or open_ones)
    # What was reviewed is taken away before the worktree goes, so its ignored files are no reason any more.
    reasons += open_ones + unsaved_work(runner, checked, args.drop_ignored or reviewed)
    if reasons:
        raise Refused(*reasons)
    if args.dry_run:
        print(f"would close {record['name']}: nothing speaks against it")
        return 0
    shown = bring_to_crowley(runner, record, running, unread[0]) if unread else ""
    ending = {"verdict": args.verdict, "note": args.note, "open_items": items, "technical": args.technical}
    if args.answered:
        ending["answered"] = args.answered
    if args.unreviewed:
        ending["unreviewed"] = args.unreviewed
    if args.unharvested:
        ending["unharvested"] = args.unharvested
    left = end(runner, record, ending, sleep, args.keep_worktree, reviewed, args.drop_ignored)
    print(f"closed {record['name']}: {left}; `reopen {record['name']}` brings the conversation back")
    if shown:
        print(
            f"  its last reply is on Crowley for the user. In the background: `{crowley_words('wait', shown, record)}`"
        )
        print("  tells you what they say to it; every crowley.py command for it takes that --path")
    for item in items if args.left_as_said else ():
        print(f"  left by {record['name']}: {item}")
    off_duty(runner, sleep)
    tidy_up(runner, sleep, record["folder"])
    clear_leftovers([record["folder"]])
    return 0


def answers_not_finished(session: str) -> list[str]:
    """The user's answers on Crowley, `plan-conveyor`'s page, that this session has and never called done.
    Empty where that page is not in use, and for one taken before the page kept who has it."""
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    found: list[str] = []
    for path in sorted(Path(base, "plan-conveyor", "desk").glob("*/receipts/*.json")):
        try:
            said = json.loads(path.read_text(encoding="utf-8"))
            repo = json.loads((path.parent.parent / "desk.json").read_text(encoding="utf-8"))["repo"]
            mine = said.get("by") == session and said.get("state") != "done"
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if mine:
            found.append(f"{path.stem} in {repo}: {said.get('doing') or said.get('understood') or 'it said nothing'}")
    return found


def end(
    runner: Runner,
    record: Record,
    ending: Record,
    sleep: Callable[[float], None],
    keep_worktree: bool = False,
    reviewed: bool = False,
    drop_ignored: bool = False,
) -> str:
    """Ends a checked session: its program, its tab, the files it answered for, its worktree. Says what became
    of the worktree, which stays if the files in it could not be taken away first."""
    if (terminal := terminal_of(runner, record)) is not None:
        if terminal.get("state") == "live":
            mark_ending(record)
            runner(["hc", "kill", record["terminal"], "--json"])
            for _ in range(10):
                if record["session"] not in claude_sessions(runner):
                    break
                sleep(1)
            else:
                raise Refused("it was told to end and still runs; nothing else was touched")
        runner(["hc", "rm", record["terminal"], "--json"])
    (state_folder("settings") / f"{record['session']}.json").unlink(missing_ok=True)
    rest: list[str] = []
    if reviewed:
        print(clear_scratch({**record, "worktree": None} if keep_worktree else record))
        rest = [] if keep_worktree else unsaved_work(runner, record, drop_ignored)
    stays = "; ".join(["worktree kept", *rest]) if keep_worktree or rest else ""
    left = stays or remove_worktree(runner, record, sleep)
    save({**record, "state": "closed", "closed": now(), "left": left, **ending})
    if question := waits_in_its_tab(record["session"]):
        end_question(question, "moot", "its session was closed")
    for answer in answers_not_finished(record["session"]):
        print(f"  {record['name']} had an answer of the user's and never called it done: {answer}")
        print("    look at the work, then `crowley.py say <number> --state done`, or --doing what is still to come")
    return left


# --- what nobody closes any more ---------------------------------------------------------------------


def nobody_closes(record: Record, running: dict[str, dict[str, Any]]) -> tuple[str, int] | None:
    """Why the session that started it will not close it, and how long it rests first. None: it is in good hands."""
    if record["session"] == this_session() or record.get("kept_for") or record.get("counter"):
        return None
    if record.get("handed_by"):
        return "it was handed its job", ABANDONED_SECONDS
    if record.get("finished"):
        return "that job is over", ABANDONED_SECONDS
    if record["driver"] not in running:
        return "the session that started it is gone", ABANDONED_SECONDS
    if record["driver"] == this_session() or record.get("resting"):
        return None
    return (
        f"{record.get('driver_name') or 'the session that started it'} has not closed it for a day",
        FORGOTTEN_SECONDS,
    )


def still_needed(runner: Runner, record: Record, running: dict[str, dict[str, Any]]) -> list[str]:
    """What speaks against closing a session whose result nobody is going to read."""
    mark, reply, prompts, _ = reading(transcript(record["session"]))
    # Its owner is out of it, so that one does not count here, and the person's part is asked below.
    reasons = reasons_to_keep(runner, {**record, "driver": this_session()}, mark, running, user_asked=True)
    if left_items(reply) is None and not never_began(record, terminal_of(runner, record), running):
        reasons.append("it does not say that it is done: its last reply has no list headed LEFT")
    if rest := record.get("resting"):
        reasons.append(f"it waits for {rest['for']}")
    if not never_began(record, terminal_of(runner, record), running):
        reasons += unharvested(record)
    terminal = terminal_of(runner, record)
    if record.get("handed_by"):  # it talks to the person alone, so every turn is theirs to read
        if not was_seen(terminal):
            reasons.append("the person has not seen its last reply yet")
    elif prompts > record["prompts"] and not was_seen(terminal, turns_since_the_answer(record, terminal)):
        reasons.append(UNSEEN_ONLY)
    if any(q["session"] == record["session"] for q in open_questions()):
        reasons.append("a question it asked the person is open")
    # Scratch that nobody reviewed is no reason: the files stay, and a session nobody asks again would never close.
    return reasons + unsaved_work(runner, record, drop_ignored=CLOSING.is_file() and not unreviewed(record))


def still_needed_or_shown(runner: Runner, record: Record, running: dict[str, dict[str, Any]]) -> tuple[list[str], str]:
    """What speaks against closing it. Where that is only a reply nobody has read, Crowley shows it: then nothing
    does, and the id of the item there is the second part."""
    reasons = still_needed(runner, record, running)
    if reasons != [UNSEEN_ONLY]:
        return reasons, ""
    try:
        return [], bring_to_crowley(runner, record, running, UNSEEN_ONLY)
    except Refused as refusal:
        print(f"  {record['name']}: {refusal}", file=sys.stderr)
        return reasons, ""


def take_over(record: Record, running: dict[str, dict[str, Any]], drives_in: str | None) -> bool:
    """Makes this session the starter of one whose own is gone, when it drives in the same repository. What a
    person has to read or was handed is nobody's to take."""
    mine = this_session()
    if not mine or not drives_in or parts(record["folder"]) != parts(drives_in):
        return False
    if record["driver"] == mine or (record["driver"] in running and not driverless(record, running)):
        return False
    name = running.get(mine, {}).get("name")
    save({**drive(record, mine, name, "adopt"), "taken_from": record["driver"], "finished": None})
    return True


def tidy_up(runner: Runner, sleep: Callable[[float], None] = time.sleep, drives_in: str | None = None) -> int:
    """Closes what nobody will close any more. What it may not close, it gives to this session if that drives in
    `drives_in`, the same repository, and names otherwise. Never fails the command it is part of."""
    lines = 0
    try:
        running = claude_sessions(runner)
        for record in [r for r in records() if r["state"] == "open"]:
            why, wait = nobody_closes(record, running) or ("", 0)
            if not why or rested(record, terminal_of(runner, record), time.time()) < wait:
                continue
            reply = reading(transcript(record["session"]))[1]
            items = left_items(reply)
            if record.get("handed_by") and items is None:
                continue  # still at its job, which is its own affair
            lines += 1
            reasons, shown = still_needed_or_shown(runner, record, running)
            if reasons:
                said = f"{record['name']} ({why}): {'; '.join(reasons)}"
                # One whose job is over and that only waits to be read is nobody's work to take on.
                unread = record.get("finished") and reasons == [UNSEEN_ONLY]
                if not record.get("handed_by") and not unread and take_over(record, running, drives_in):
                    print(f"yours now: {said}. Settle that with it, then `close` it")
                else:
                    print(f"still open: {said}")
                continue
            ending = {"verdict": None, "note": f"closed by tidy: {why}", "open_items": items}
            # With something left it stays in `tree`, since nobody has reported it to the person.
            reviewed = CLOSING.is_file() and not unreviewed(record)
            if not reviewed and CLOSING.is_file():
                ending["unreviewed"] = "closed by tidy"
            left = end(runner, record, {**ending, "finished": None if items else now()}, sleep, reviewed=reviewed)
            print(f"tidied: {record['name']} ({why}): {left}; `reopen {record['name']}` brings it back")
            on_crowley = [f"its last reply is on Crowley for the user: {shown}"] if shown else []
            for line in (*on_crowley, *(f"left by {record['name']}: {item}" for item in items or [])):
                print(f"  {line}")
    except (Unavailable, Refused, OSError) as error:
        print(f"could not look for sessions nobody closes: {error}", file=sys.stderr)
    return lines


def tidy(args: argparse.Namespace, runner: Runner = run, sleep: Callable[[float], None] = time.sleep) -> int:
    del args
    if not tidy_up(runner, sleep):
        print("nothing to tidy")
    return 0


def to_reopen(name: str, running: dict[str, dict[str, Any]]) -> Record:
    """The session `reopen` means: by its name, or by the start of its id. One that is still on record as open and
    lost its process comes before any closed one of the name, and two such are not chosen between."""
    known = records()
    named = [r for r in known if r["name"] == name]
    matching = named or [r for r in known if r["session"].startswith(name)]
    if not matching:
        raise Refused(f"no session named {name} was started from here; `list --all` shows every one")

    def said(record: Record) -> str:
        return f"{record['session'][:8]} ({record['state']}, started {record['started'][:16]})"

    opened = [r for r in matching if r["state"] == "open"]
    gone = [r for r in opened if r["session"] not in running]
    if live := [r for r in opened if r["session"] in running]:
        more = f"; one that lost its process is {', '.join(map(said, gone))}: reopen it by that id" if gone else ""
        raise Refused(f"that conversation is already running: {', '.join(map(said, live))}{more}")
    if len(gone) > 1:
        raise Refused(f"{name} fits several that lost their process, name one by its id: {', '.join(map(said, gone))}")
    if gone:
        return gone[0]
    if not (closed := [r for r in matching if r["state"] == "closed"]):
        raise Refused(f"{name} is neither closed nor open: {', '.join(map(said, matching))}")
    if len(closed) > 1:
        print(f"{name} fits several, this is the newest; by id: {', '.join(map(said, closed[:-1]))}")
    return closed[-1]


def reopen(args: argparse.Namespace, runner: Runner = run, sleep: Callable[[float], None] = time.sleep) -> int:
    running = claude_sessions(runner)
    record: Record = to_reopen(args.name, running)
    if record["session"] in running:
        raise Refused("that conversation is already running somewhere")
    lost = record["state"] == "open"
    if record.get("counter") and (sits := keeper_in(record["folder"])) and sits["session"] != record["session"]:
        record = {**record, "counter": False}  # the seat is taken: it comes back as an ordinary session
    path = transcript(record["session"])
    if path is None:
        raise Refused("its transcript is gone")
    claude = ["--resume", record["session"], "--name", record["name"]]
    claude += ["--model", record["model"], "--effort", record["effort"]]
    if not record["worktree"] or not Path(record["worktree"]).is_dir():
        record = {**record, "worktree": None, "branch": None}
    claude += ["--settings", str(settings_for(record))]
    counted = spent(record, statuses())
    record = {
        **record,
        "state": "open",
        "reopened": time.time(),
        "earlier_cost": None if counted.partial else counted.cost,
        "prompts": reading(path)[2],
        "finished": None,
        "kept_for": SEAT if record.get("counter") else None,
        "resting": None,
    }
    driver = this_session()
    theirs = lost and record["driver"] in running  # it was never closed, and whoever drives it still does
    if not record.get("handed_by") and not theirs and driver != record["driver"]:  # a handed one stays its own
        record = drive(record, driver, running.get(driver or "", {}).get("name"), "reopen")
    old = terminal_of(runner, record) if lost else None  # what is left of its terminal
    beside = old if old and old.get("state") == "live" else None
    before = record.get("terminal")
    record = {**record, "ending": 0}
    record |= open_tab(runner, record, claude, beside)
    if old:
        if beside:
            runner(["hc", "kill", str(before), "--json"])
        runner(["hc", "rm", str(before), "--json"])
    save(record)
    name_tab(runner, record, sleep)
    await_start(runner, record, sleep)
    print(f"reopened {record['name']} in {record['worktree'] or record['folder']}")
    return 0


def read_reply(args: argparse.Namespace, runner: Runner = run) -> int:
    del runner
    record = pick(args.name, "open")
    path = transcript(record["session"])
    mark, reply, *_ = reading(path)
    for words in typed_words(path, record["prompts"]):
        print(f"the user typed into it:\n{re.sub('^', '> ', words, flags=re.MULTILINE)}\n")
    print(reply or "(it has not answered yet)")
    print(f"\nread mark: {mark or 'none'}")
    return 0


def waiting_words(record: Record) -> str:
    return f"rests: waits for {record['resting']['for']}" if record.get("resting") else ""


def lineage(args: argparse.Namespace, runner: Runner = run) -> int:
    """Gives records written before lineage was kept what can be told of it, marked as inferred. --started-by with
    --of says it for sessions that were taken over, which the record no longer shows. A dry run without --apply."""
    del runner
    known = records()
    starter = args.started_by
    if starter:
        ids = {i for r in known for i in (r.get("driver"), r.get("handed_by"), r["session"]) if i}
        matching = [i for i in ids if i.startswith(starter)]
        if len(matching) != 1 or not args.of:
            raise Refused("--started-by wants one session id or its start, and --of the sessions it started")
        starter = matching[0]
    if unknown := set(args.of or ()) - {r["name"] for r in known}:
        raise Refused(f"no session named {', '.join(sorted(unknown))}")
    changed = 0
    for record in known:
        named = bool(starter) and record["name"] in args.of and record.get("driver") != starter
        mended = with_lineage(record, starter, args.name) if named else with_lineage(record)
        if named and record.get("driver"):
            mended.setdefault("taken_from", starter)
        if mended == record:
            continue
        changed += 1
        path = " > ".join(d["name"] or d["session"][:8] for d in mended["drivers"]) or "handed over"
        print(f"{record['name']} ({record['session'][:8]}): {path}")
        if args.apply:
            save(mended)
    print(f"{changed} records {'changed' if args.apply else 'would change; --apply writes them'}")
    return 0


def adopt(args: argparse.Namespace, runner: Runner = run) -> int:
    """Makes this session the starter of one whose own is gone. By hand what `start` and `close` do by themselves
    for what rests in the same repository."""
    record, running, mine = pick(args.name, "open"), claude_sessions(runner), this_session()
    if record.get("handed_by"):
        raise Refused(f"{record['name']} was handed its job, so nobody drives it")
    if record["driver"] == mine:
        raise Refused(f"{record['name']} is this session's already")
    if record["driver"] in running and not driverless(record, running):
        raise Refused(f"the session that started {record['name']} still runs; it can give it away: `handover --take`")
    if record["session"] == mine or not mine:
        raise Refused("a session does not drive itself")
    name = running.get(mine, {}).get("name")
    record = {**drive(record, mine, name, "adopt"), "taken_from": record["driver"], "finished": None}
    save(record)
    print("\n".join(on_one_job(record, running)))
    print(f"yours now. Write to {record['name']} first: it still believes that the old session drives it")
    return 0


def seat(args: argparse.Namespace, runner: Runner = run) -> int:
    """Makes an open session that works in a repository's main folder its keeper."""
    record = pick(args.name, "open")
    if record["worktree"]:
        raise Refused(f"{record['name']} works in a worktree: a keeper sits in the main folder")
    main = repository(runner, record["folder"], for_worktree=True)
    if parts(main) != parts(record["folder"]):
        raise Refused(f"{record['name']} is not in the main folder, {main}")
    need_free_seat(record["folder"], but=record["session"])
    record = {**record, "counter": True, "kept_for": SEAT, "finished": None, "resting": None, "handed_by": None}
    record["office"] = is_store(str(record["folder"]))
    save(record)
    mark_office(record)
    name_tab(runner, record, time.sleep)
    words = state_folder("briefs") / f"{record['session']}-keeper.md"
    words.parent.mkdir(parents=True, exist_ok=True)
    words.write_text(keeper_words(record, ""), encoding="utf-8", newline="\n")
    print(f"{record['name']} is the keeper now. It does not know yet: send it {words}")
    return 0


def on_one_job(record: Record, running: dict[str, dict[str, Any]]) -> list[str]:
    """What a driver that remembers nothing has to know of one session. A closed one is a line: `tree` says what
    it left."""
    if record["state"] != "open":
        many = len(record.get("open_items") or [])
        return [f"{record['name']}: closed, {record.get('verdict') or 'no verdict'}, {many or 'nothing'} left"]
    path, stand = transcript(record["session"]), stands(record, running, time.time())
    seat = ", the keeper" if record.get("counter") else ""
    lines = [f"{record['name']} ({record.get('title') or in_words(record['name'])}){seat}, in {record['folder']}"]
    lines.append(f"  asked: {record.get('brief') or record.get('task') or 'unknown'}")
    lines.append(f"  {stand.word}{f': {stand.why}' if stand.why else ''}")
    if record.get("resting"):
        lines.append(f"  {waiting_words(record)}")
    if words := typed_words(path, record["prompts"]):
        last = " ".join(words[-1].split())
        lines.append(f"  the user typed into it, {len(words)} in all (`read` has them); last: {last[:200]}")
    return lines + [f"  left: {item}" for item in left_items(reading(path)[1]) or []]


OPEN_BOX = re.compile(r"^[ \t]*[-*] \[ \] (.*(?:\n[ \t]+(?![-*] )\S.*)*)", re.MULTILINE)


def own_plan(mine: str, own: Record | None, given: str | None) -> str | None:
    """The plan this session works by: the one named with --plan, or the handover it was given."""
    note = state_folder("plan") / f"{mine or 'nobody'}.json"
    if given:
        file = Path(given).expanduser().resolve()
        if not file.is_file():
            raise Refused(f"no plan at {file}")
        write(note, {"plan": str(file)})
    try:
        return str(json.loads(note.read_text(encoding="utf-8"))["plan"])
    except (OSError, ValueError, KeyError, TypeError):
        return own.get("task") if own and own.get("handed_by") else None


def plan_lines(plan: str) -> list[str]:
    """Where the plan is and its first unticked box, so that no second file has to say it."""
    try:
        text = Path(plan).read_text(encoding="utf-8")
    except OSError:
        return [f"your plan: {plan} (it cannot be read: name it again with `job --plan <file>`)"]
    box = OPEN_BOX.search(text)
    step = " ".join(box.group(1).split()) if box else ""
    return [f"your plan: {plan}", *([f"next: {step[:300]}"] if step else [])]


def job(args: argparse.Namespace, runner: Runner = run) -> int:
    """This session's whole job on one page, for after its context was compacted."""
    running, mine = claude_sessions(runner), this_session()
    own = next((r for r in records() if r["session"] == mine), None)
    plan = own_plan(mine or "", own, args.plan)
    look_for_merges(runner)
    for line in close_now(running, time.time()):
        print(line)
    rows = [r for r in records() if mine and r["driver"] == mine and not r.get("finished")]
    rows = [r for r in rows if r["state"] == "open" or not r.get("counter")]  # an earlier conversation of a seat
    for record in sorted(rows, key=lambda r: r["state"] != "open"):
        print("\n".join(on_one_job(record, running)))
    for question in (q for q in open_questions() if q["session"] == mine):
        print(f"question {question['id']} is open: {question['question']}")
    if plan:
        print("\n".join(plan_lines(plan)))
    elif rows:
        print("no plan of yours is known: name it once, `job --plan <file>`")
    if own and (before := own.get("succeeds")) and before in running:
        hanging = still_hangs_on(before, running, time.time())
        name = running[before].get("name") or before[:8]
        print(f'the driver you follow, "{name}", still runs: ' + ("" if hanging else "nothing hangs on it any more,"))
        print("\n".join(f"  {line}" for line in hanging) or "  tell the user its tab can be closed")
    if not rows:
        print("this session has no unfinished job")
    say_loose_ends(runner, running, time.time())
    say_usage(running, time.time())
    if own and own.get("succeeds") and (said := statuses().get(mine or "")) and said.tokens:
        aim = TAKEOVER_AIM / 1000
        print(f"you hold {said.tokens / 1000:.0f}k tokens; a finished takeover aims at {aim:.0f}k or less")
    return 0


def who_works_in(runner: Runner, folder: str, running: dict[str, dict[str, Any]]) -> int:
    """Every open session of one repository, whoever started it: who it works for and on which plan."""
    main = repository(runner, str(Path(folder).expanduser()), True)
    there = [r for r in records() if r["state"] == "open" and parts(r["folder"]) == parts(main)]
    for record in sorted(there, key=lambda r: not r.get("counter")):
        said = running.get(record["session"], {}).get("status") or "not running"
        driver = record["driver"]
        owner = "nobody" if not driver else running.get(driver, {}).get("name") or f"{driver[:8]} (gone)"
        owner = "whoever walks in" if record.get("counter") else owner
        note = state_folder("plan") / f"{record['session']}.json"
        plan = "none named"
        with suppress(OSError, ValueError, KeyError):
            plan = str(json.loads(note.read_text(encoding="utf-8"))["plan"])
        kind = "  keeper" if record.get("counter") else f"  on {record['branch']}" if record["worktree"] else ""
        print(f"{record['name']}{kind}  {said}  for {owner}  plan: {plan}")
    if not there:
        print("no session this script started works there")
    return 0


def list_sessions(args: argparse.Namespace, runner: Runner = run) -> int:
    running = claude_sessions(runner)
    if args.folder:
        return who_works_in(runner, args.folder, running)
    known = [r for r in records() if args.all or not r.get("handed_by")]
    look_for_merges(runner)
    mine = [
        r
        for r in known
        if args.all or (r["state"] == "open" and (r.get("counter") or r["driver"] in (this_session(), None)))
    ]
    orphans = [r for r in known if r["state"] == "open" and r["driver"] not in running and r not in mine]
    for record in [*mine, *orphans]:
        line = f"{record['name']}  {record['model']}/{record['effort']}  {Path(record['folder']).name}"
        line += "  keeper" if record.get("counter") else ""
        if record["state"] != "open":
            print(f"{line}  {record.get('verdict') or 'no verdict'}  closed {record['closed']}: {record['left']}")
            continue
        status = running.get(record["session"], {}).get("status") or "not running"
        owner = "  (the session that started it is gone)" if record in orphans else ""
        owner = "" if record.get("counter") else owner
        stand = stands(record, running, time.time())
        word = "at rest" if record.get("counter") and stand.word in ("stopped", "finished") else stand.word
        print(f"{line}  {status}, {word}{owner}")
        if stand.word == "works" and not args.all:
            continue
        for said in filter(None, (unsettled(record, running, time.time()), waiting_words(record))):
            print(f"    {said}")
        if record.get("counter"):
            continue  # it stays, so nothing has to say what keeps it
        mark = reading(transcript(record["session"]))[0]
        for reason in [
            *reasons_to_keep(runner, record, mark, running),
            *unsaved_work(runner, record, drop_ignored=False),
        ]:
            print(f"    keeps it open: {reason}")
    if not mine and not orphans:
        print("no sessions")
    background = {s["id"] for s in running_background(runner)}
    if unseen := sorted(background - attached(runner)) if background else []:
        print(f"background sessions without a tab: {', '.join(unseen)} (`show` opens one for each)")
    return 0


# --- the job as a whole ------------------------------------------------------------------------------


def finish(args: argparse.Namespace, runner: Runner = run) -> int:
    """Ends the job of this session. What it prints is the end of the report to the user."""
    driver = this_session()
    mine = [r for r in records() if driver and r["driver"] == driver and not r.get("finished")]
    job = [r for r in mine if not r.get("counter")]
    if not mine:
        raise Refused("this session has no unfinished job")
    leave = dict(pair.partition("=")[::2] for pair in args.leave)
    still_open = {r["name"]: r for r in job if r["state"] == "open"}
    problems = [
        f"{name} is not an open session of this job" for name in (*leave, *args.later) if name not in still_open
    ]
    problems += [
        f"the person typed nothing into {name}, so nothing has to wait: `close` it"
        for name in args.later
        if name in still_open and reading(transcript(still_open[name]["session"]))[2] <= still_open[name]["prompts"]
    ]
    problems += [f"say why {name} stays: --leave {name}='<why>'" for name, why in leave.items() if not why.strip()]
    problems += [
        f"{name} is still open: `close` it. If the user asked to keep it: --leave {name}='<their words>'. If they typed"
        f" into it and have yet to see the answer: --later {name}"
        for name in sorted(set(still_open) - set(leave) - set(args.later))
    ]
    problems += [
        f"question {q['id']} is open: {q['question']} (`settle` it: --answer, --filed or --moot)"
        for q in open_questions()
        if q["session"] == driver
    ]
    if problems:
        raise Refused(*problems)
    for record in job:
        save({**record, "finished": now(), "kept_for": leave.get(record["name"])})
    print(f"finished: {len(job)} session(s), {len(leave) + len(set(args.later))} left open")
    for record in (r for r in mine if r.get("counter") and r["state"] == "open"):
        print(f"  stays: {record['name']}, a keeper")
    for record in job:
        if record["name"] in leave:
            print(f"  open: {record['name']}: {leave[record['name']]}")
        if record["name"] in args.later:
            print(f"  open: {record['name']}: closes by itself once the user has seen its last reply")
        for item in record.get("open_items") or []:
            print(f"  left by {record['name']}: {item}")
        if record["state"] == "closed" and record.get("worktree") and Path(record["worktree"]).is_dir():
            print(f"  left by {record['name']}: {record['left']}")
    tidy_up(runner)
    clear_leftovers(record["folder"] for record in job)
    return 0


def subagents_by_session() -> dict[str, Counter[str]]:
    """How many subagents each session started, by model, from the small records Claude Code keeps of them."""
    found: dict[str, Counter[str]] = {}
    projects = config_folder() / "projects"
    for meta in projects.glob("*/*/subagents/**/agent-*.meta.json"):
        try:
            said = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        found.setdefault(meta.relative_to(projects).parts[1], Counter())[family(said.get("model"))] += 1
    return found


class Spent(NamedTuple):
    cost: float | None
    partial: bool  # only since it was reopened


def spent(record: Record, seen: dict[str, Status]) -> Spent:
    """What a session cost. Claude Code counts from zero again when a conversation is resumed, so `reopen` keeps what
    was counted until then. One reopened before that was kept shows only the rest."""
    said, reopened = seen.get(record["session"]), record.get("reopened")
    now_counted = said.cost if said and said.written >= (reopened or 0) else None
    if (earlier := record.get("earlier_cost")) is not None:
        return Spent(earlier + (now_counted or 0), False)
    again = bool(reopened) or (record["state"] == "open" and bool(record.get("closed")))
    return Spent(now_counted, again and now_counted is not None)


class Ledger(NamedTuple):
    """What the lines of the tree are made from, beside the records."""

    running: dict[str, dict[str, Any]]
    costs: dict[str, Spent]
    total: float  # what the sessions shown cost together, as far as it is known
    why: bool
    left: bool
    subagents: dict[str, Counter[str]]
    followers: dict[str, list[str]]  # who took a driver's place
    at: float

    def share(self, session: str | None) -> str:
        cost, partial = self.costs.get(session or "", Spent(None, False))
        if cost is None or not self.total:
            return "  cost unknown" if self.total else ""
        return f"  {cost / self.total:.0%}{' since reopened' if partial else ''}"

    def under(self, session: str | None) -> list[str]:
        """What belongs to a session whatever was asked for: its subagents and who followed it."""
        given = self.subagents.get(session or "") or Counter[str]()
        said = ", ".join(f"{count} {model}" for model, count in given.most_common())
        after = self.followers.get(session or "")
        return ([f"  subagents: {said}"] if said else []) + ([f"  followed by {', '.join(after)}"] if after else [])


def span(seconds: float) -> str:
    minutes = max(0, seconds) / 60
    if minutes < 90:
        return f"{minutes:.0f} min"
    return f"{minutes / 60:.0f} h" if minutes < 48 * 60 else f"{minutes / 1440:.0f} days"


def state_of(session: str, running: dict[str, dict[str, Any]], last: float, at: float) -> str:
    """Working, or for how long nothing has happened: a session that rests costs nothing."""
    status = (running.get(session) or {}).get("status")
    if status == "busy":
        return "working"
    word = "resting" if session in running else "not running"
    return f"{word} {span(at - last)}" if last else word


def day_of(when: str | None) -> str:
    try:
        return clock_time(datetime.fromisoformat(when or "").timestamp(), "%m-%d")
    except ValueError:
        return "?" if when else ""


def days(record: Record) -> str:
    """The day it was started and, when that was another one, the day it was closed."""
    first, last = (day_of(record.get(key)) for key in ("started", "closed"))
    if record["state"] == "open":
        return f"from {first}"
    return f"{first}..{last}" if last and last != first else first


def item_shown(item: str) -> str:
    """An item as older records hold it: a sub-heading lost its first stars and is nothing to show."""
    if item.count("**") != 1:
        return item
    return "" if item.endswith("**") else item.replace("**", "")


def standing(record: Record, ledger: Ledger) -> list[str]:
    """A session's line in the tree, and under it what was asked for."""
    session = record["session"]
    line = f"{record['name']}  {record['model']}/{record['effort']}"
    if record.get("handed_by"):
        line += "  handed over, the user's own"
    if record.get("counter"):
        line += "  keeper"
    if record["state"] == "open":
        last = reading(transcript(session)).at
        line += f"  open, {state_of(session, ledger.running, last, ledger.at)}"
    else:
        line += f"  closed, {record.get('verdict') or 'no verdict'}"
    starter = record.get("started_by") or {}
    moved = starter.get("session") and record.get("driver") and starter["session"] != record["driver"]
    by = f"  started by {starter.get('name') or starter['session'][:8]}" if moved else ""
    lines = [f"{line}  {days(record)}{ledger.share(session)}{by}", *ledger.under(session)]
    if ledger.why:
        lines.append(f"  in {Path(record['folder']).name}")
        lines += [f"  why this model: {record['why']}"] if record.get("why") else []
        lines += [f"  verdict: {record['note']}"] if record.get("note") and record["state"] != "open" else []
        lines += [f"  {waiting_words(record)}"] if record["state"] == "open" and record.get("resting") else []
    if ledger.left:
        if record["state"] == "open":
            lines += [f"  left to the user: {record['kept_for']}"] if record.get("kept_for") else []
        elif (items := record.get("open_items")) is None:
            lines.append("  nobody said what it leaves")
        else:
            lines += [f"  left: {shown}" for item in items if (shown := item_shown(item))]
    return lines


def below(
    driver: str | None,
    children: dict[str | None, list[Record]],
    running: dict[str, dict[str, Any]],
    every: bool,
    since: str,
    depth: int = 1,
) -> list[tuple[int, Record]]:
    """What one session started, and what those started, each with its depth. Finished work only with every."""
    rows: list[tuple[int, Record]] = []
    for record in children.get(driver, []):
        under = below(record["session"], children, running, every, since, depth + 1)
        done = record.get("finished") or record.get("handed_by")  # nobody finishes what was handed over
        wanted = (every or not done or record["session"] in running) and record["started"][:10] >= since
        if wanted or under:
            rows += [(depth, record), *under]
    return rows


def who_followed(known: Sequence[Record]) -> dict[str, list[str]]:
    """By the session whose place was taken: one that others were taken from, or one that handed its job to a session
    that then drove others."""
    names = {r["session"]: r["name"] for r in known} | {r["driver"]: r.get("driver_name") for r in known}
    drivers = {r["driver"] for r in known}
    pairs = [(r["taken_from"], r["driver"]) for r in known if r.get("taken_from")]
    for record in known:
        chain = [d["session"] for d in record.get("drivers", ()) if d.get("by") in ("take", "succeed", "adopt")]
        chain = [(record.get("started_by") or {}).get("session"), *chain]
        pairs += [(a, b) for a, b in pairwise(chain) if a]
    pairs += [(r["succeeds"], r["session"]) for r in known if r.get("succeeds")]
    pairs += [(r["handed_by"], r["session"]) for r in known if r.get("handed_by") and r["session"] in drivers]
    found: dict[str, list[str]] = {}
    for before, after in dict.fromkeys(pairs):
        if after and before != after:
            found.setdefault(before, []).append(names.get(after) or after[:8])
    return found


def totals(sessions_shown: dict[str, str], drivers: set[str], costs: dict[str, Spent]) -> str:
    """The first line: what share went to which model, and to the sessions that drive."""
    by_model: dict[str, float] = {}
    for session, model in sessions_shown.items():
        by_model[model] = by_model.get(model, 0.0) + (costs[session].cost or 0)
    total = sum(by_model.values())
    known = sum(costs[session].cost is not None for session in sessions_shown)
    if not total:
        return f"no costs are known: no status line wrote one to {status_folder()}"
    largest_first = sorted(by_model.items(), key=lambda pair: -pair[1])
    models = ", ".join(f"{model} {cost / total:.0%}" for model, cost in largest_first if cost)
    driving = sum(costs[session].cost or 0 for session in drivers)
    return (
        f"shares by list price, which is no bill: {models}; the driving sessions themselves {driving / total:.0%}."
        f" ${total:.2f} in all, known for {known} of {len(sessions_shown)} sessions"
    )


def tree(args: argparse.Namespace, runner: Runner = run) -> int:
    """Every session under the one that started it. A session nobody recorded as started is at the top."""
    running = claude_sessions(runner)
    since = args.since.isoformat() if args.since else ""
    every = args.all or bool(since)
    known = records()
    children: dict[str | None, list[Record]] = {}
    for record in known:
        children.setdefault(record.get("handed_by") or record["driver"], []).append(record)
    started = {record["session"] for group in children.values() for record in group}
    jobs = [
        (driver, group, rows)
        for driver, group in children.items()
        if driver not in started and (rows := below(driver, children, running, every, since))
    ]
    if not jobs:
        print(f"no session was started since {since}" if since else "no unfinished job")
        return 0
    seen, at = statuses(), time.time()
    shown = {record["session"]: record for *_, rows in jobs for _, record in rows}
    models = {session: family(record["model"]) for session, record in shown.items()}
    costs = {session: spent(record, seen) for session, record in shown.items()}
    for driver, _, _ in jobs:
        said = seen.get(driver or "")
        models[driver or ""] = family(said.model if said else "")
        costs[driver or ""] = Spent(said.cost if said else None, False)
    followers = who_followed(known)
    # A driver that was replaced may have nothing under it any more. It is named all the same, above the others.
    taken = {r.get("taken_from") for r in shown.values()} - set(shown) - {driver for driver, _, _ in jobs}
    for before in sorted(b for b in taken if b in followers):
        jobs.insert(0, (before, [], []))
        models[before] = family(seen[before].model if before in seen else "")
        costs[before] = Spent(seen[before].cost if before in seen else None, False)
    total = sum(cost for cost, _ in costs.values() if cost)
    ledger = Ledger(running, costs, total, args.why, args.left, subagents_by_session(), followers, at)
    if total or every:
        drivers = {r.get("handed_by") or r["driver"] or "" for r in shown.values()} | {b for b in taken if b}
        drivers &= set(models)
        print(totals(models, drivers, costs))
    for driver, group, rows in jobs:
        live, said = running.get(driver or "", {}), seen.get(driver or "")
        name = next((r["driver_name"] for r in group if r.get("driver_name")), None)
        line = f"{live.get('name') or name or 'unnamed'}"
        if said and said.model:
            line += f"  {family(said.model)}/{said.effort or '?'}"
        path = transcript(driver or "") if driver in running else None
        state = state_of(driver or "", running, path.stat().st_mtime if path else 0, at) if live else "ended"
        line += f"  {state}  {(driver or 'unknown')[:8]}{ledger.share(driver)}"
        print("\n".join([line, *ledger.under(driver)]))
        for depth, record in rows:
            first, *more = standing(record, ledger)
            print("\n".join(["  " * depth + first, *("  " * depth + words for words in more)]))
    return 0


# --- questions for the user ----------------------------------------------------------------------------


TITLE_LENGTH = 32  # what fits on one row of a sidebar


def ended_on_record(question: Record) -> str | None:
    """How the decision record that a question points to ended it, or None while it is open there.

    The record is a Markdown file of a decision ledger, form `decisions/1`: an answer is a section
    `## Answered …`; `withdrawn:` and `put-off:` stand in the frontmatter. It may have been answered in
    the worktree it was asked in or, once merged, in the main checkout, so both are looked at.
    """
    for place in question.get("records") or ():
        try:
            text = Path(place).read_text(encoding="utf-8")
        except OSError:
            continue  # not merged yet, or its worktree is gone
        front = text.split("\n---", 1)[0] if text.startswith("---") else ""
        for state, sign, part in (
            ("moot", r"^withdrawn:[ ]*\S", front),
            ("answer", r"^## Answered ", text),
            ("filed", r"^put-off:[ ]*\S", front),
        ):
            if re.search(sign, part, re.MULTILINE):
                return state
    return None


def end_question(question: Record, how: str, said: str, **more: object) -> None:
    ended = {**question, "state": how, "said": said, "settled": now(), **more}
    write(state_folder("questions") / f"{question['id']}.json", ended)


def typed_since(question: Record) -> str:
    """What the user typed into the session that asked with --here, since it asked."""
    if not question.get("here"):
        return ""
    return "\n\n".join(typed_words(transcript(question["session"]), question["prompts"]))


def waits_in_its_tab(session: str) -> Record | None:
    """The question for which a session needs the user to type in its own tab."""
    return next((q for q in open_questions() if q.get("here") and q["session"] == session), None)


def open_questions() -> list[Record]:
    """What waits for the user: a question that holds up work first, then the oldest. One that points to a
    decision record is closed here once that record is answered, put off or withdrawn, and one asked with --here
    once the user typed into that tab: a session that forgets to settle it would ask for ever."""
    waiting: list[Record] = []
    for question in [q for q in records("questions") if q["state"] == "open"]:
        if ended := ended_on_record(question):
            end_question(question, ended, question["file"])
        elif words := typed_since(question):
            end_question(question, "answer", words, by_itself=True)
        else:
            waiting.append(question)
    return sorted(waiting, key=lambda q: (not q["blocks"], q["started"]))


def check_who_asks(args: argparse.Namespace, session: str | None, running: dict[str, dict[str, Any]]) -> None:
    mine = next((r for r in records() if r["session"] == session and r["state"] == "open"), None)
    if args.here and (args.decision or args.asked_by):
        raise Refused("--here is for what this session itself needs typed in its own tab")
    if args.here and not session:
        raise Refused("this is no Claude Code session, so there is no tab to type in")
    if mine and mine["driver"] in running and not mine.get("counter") and not args.here:
        raise Refused(
            f'"{running[mine["driver"]].get("name")}" started you: send it the question with SendMessage. If only the'
            " user's own typing in your tab can help, as after a refused permission: `ask --here`"
        )


def check_question(args: argparse.Namespace) -> None:
    given = [flag for flag in ("choice", "recommend", "otherwise") if getattr(args, flag)]
    if args.decision and (args.question or given):
        raise Refused(
            "with --decision the question, its choices and what happens without an answer stand on the record"
        )
    if args.here and not args.question:
        raise Refused("say in the question what the user has to type here, and what it lets happen")
    if not (args.decision or args.here) and not (args.question and args.otherwise):
        raise Refused("give the question and --otherwise, or --decision with the record that holds both")
    if args.recommend and not 1 <= args.recommend <= len(args.choice):
        raise Refused(f"--recommend is the number of a choice, 1 to {len(args.choice)}")
    if len(args.choice) == 1:
        raise Refused("one choice is not a question: do it and say so, or name the other")


def ask_user(args: argparse.Namespace, runner: Runner = run) -> int:
    """Writes a question down where the user's list finds it. It outlives this session."""
    session, running = this_session(), claude_sessions(runner)
    check_who_asks(args, session, running)
    check_question(args)
    title = " ".join(args.title.split())
    if not 0 < len(title) <= TITLE_LENGTH:
        raise Refused(f"--title is a few words, at most {TITLE_LENGTH} characters; this one has {len(title)}")
    question: Record = {
        "id": uuid.uuid4().hex[:4],
        "state": "open",
        "title": title,
        "question": title if args.decision else args.question.strip(),
        "choices": args.choice,
        "recommended": args.recommend,
        "blocks": args.blocks,
        "otherwise": args.otherwise or ("it waits in its own tab" if args.here else None),
        "asked_by": args.asked_by,
        "file": args.file,
        "session": session,
        "session_name": running.get(session or "", {}).get("name"),
        "terminal": os.environ.get("HC_TERMINAL_ID"),
        "started": now(),
    }
    if args.decision:
        question |= pointer_to(runner, args.decision)
    if args.here and session:
        if before := waits_in_its_tab(session):
            end_question(before, "moot", f"asked again as {question['id']}")
        question |= {"here": True, "prompts": reading(transcript(session)).prompts}
    write(state_folder("questions") / f"{question['id']}.json", question)
    if args.here:
        print(f"question {question['id']}: your tab shows that it needs the user. End your turn with the same question")
        print(f"when they type, first: `settle {question['id']} --answer '<their words>'`; still needed: ask again")
        return 0
    print(f"question {question['id']} is on the user's list")
    return 0


def pointer_to(runner: Runner, given: str) -> Record:
    """What makes a question a pointer: the record's number with its project, and where the record can stand."""
    record = Path(given).expanduser().resolve()
    if not record.is_file() or not re.fullmatch(r"\d+[a-z]?", record.stem):
        raise Refused(f"{given} is no decision record: give the file, such as docs/decisions/417.md")
    places, project = [record], record.parent.name
    try:
        checkout = Path(repository(runner, str(record.parent), for_worktree=False)).resolve()
        main = Path(repository(runner, str(record.parent), for_worktree=True)).resolve()
        places, project = list(dict.fromkeys([record, main / record.relative_to(checkout)])), main.name
    except Unavailable:
        pass  # a folder of records outside git
    question: Record = {"id": f"{project}-{record.stem}", "file": str(record), "records": [str(p) for p in places]}
    if ended := ended_on_record(question):
        raise Refused(f"decision {record.stem} needs no answer: {ended} on its record")
    return question


def list_questions(args: argparse.Namespace, runner: Runner = run) -> int:
    running = claude_sessions(runner)
    asked = open_questions()
    if args.mine:
        asked = [q for q in asked if q["session"] == this_session()]
    for q in asked:
        gone = "" if q["session"] in running else " (that session has ended)"
        print(f"{q['id']}  {q['question']}")
        for number, choice in enumerate(q["choices"], 1):
            print(f"      {number}. {choice}{' (recommended)' if number == q['recommended'] else ''}")
        otherwise = "" if q.get("records") else f"; without an answer: {q['otherwise']}"
        print(f"      holds up: {q['blocks'] or 'nothing now'}{otherwise}")
        print(f"      from {q['asked_by'] or q['session_name'] or 'unknown'}{gone}, {q['started']}")
        if q["file"]:
            print(f"      {'the question is' if q.get('records') else 'more'} in {q['file']}")
    if not asked:
        print("no open questions")
    return 0


def settle(args: argparse.Namespace, runner: Runner = run) -> int:
    del runner
    # One asked with --here ends by itself as soon as they type, which is when its session comes to settle it.
    here = (q for q in records("questions") if q.get("here") and (q["state"] == "open" or q.get("by_itself")))
    question = next((q for q in (*here, *open_questions()) if q["id"] == args.id), None)
    if question is None:
        raise Refused(f"no open question {args.id}")
    if any(Path(place).is_file() for place in question.get("records") or ()):
        raise Refused(
            f"{args.id} is answered on its record, {question['file']}, and leaves this list by itself:"
            " `decisions.py answer`, or `set` with --put-off or --withdrawn"
        )
    how = next(kind for kind in ("answer", "filed", "moot") if getattr(args, kind))
    end_question(question, how, getattr(args, how), by_itself=False)
    print(f"settled {question['id']}; {len(open_questions())} still open")
    return 0


# --- a new conversation in a keeper's seat ----------------------------------------------------------


def still_busy(runner: Runner, record: Record, running: dict[str, dict[str, Any]]) -> list[str]:
    """What the conversation in a seat still has at hand. Something that cannot be known counts."""
    session = record["session"]
    reasons = ["it is working"] if running[session].get("status") == "busy" else []
    terminal = terminal_of(runner, record)
    if terminal is None:
        return [*reasons, "it runs in a terminal this script did not start"]
    said = terminal_reasons(runner, terminal, bool(running[session].get("own_wait")))
    reasons += [reason for reason in said if "pinned" not in reason]  # a pin keeps the seat, which stays
    path = transcript(session)
    if path is None:
        return [*reasons, "its transcript was not found"]
    if tasks := asked_and_running(path)[1]:
        reasons.append(f"background commands of its own still run: {'; '.join(called(path, tasks))}")
    agents = working_subagents(running, limits().cheap, time.time())
    reasons += [f"its subagent still works: {agent.what}" for agent in agents if agent.driver == session]
    if below := [r["name"] for r in records() if r["state"] == "open" and r["driver"] == session]:
        reasons.append(f"it has to close what it started first: {', '.join(below)}")
    asked = [q["question"] for q in open_questions() if q["session"] == session]
    reasons += [f"its question to the user is open: {question}" for question in asked]
    reply, prompts = reading(path)[1:3]
    if question := last_question(reply):
        reasons.append(f"its last reply asks the user something: {question[:200]}")
    if prompts > record["prompts"]:
        reasons += typed_reasons(record, terminal, answered=True)
    return reasons


def unsaved_notes(runner: Runner, record: Record, plan: str | None, nothing_open: bool) -> list[str]:
    """What the next conversation would not find."""
    reasons = [f"the main folder is not clean: {said}" for said in uncommitted(runner, record["folder"])]
    if plan is None:
        if not nothing_open:
            reasons.append(
                "no plan of its is known: have it name one with `job --plan <file>`, give --plan <file>, or say"
                " --nothing-open when its batch is finished and nothing is next"
            )
        return reasons
    try:
        held_by_git(runner, Path(plan))
    except Refused as refusal:
        return [*reasons, *refusal.args]
    if not nothing_open and not OPEN_BOX.search(Path(plan).read_text(encoding="utf-8")):
        reasons.append(f"{plan} names no next step (an open `- [ ]` box): have it written, or say --nothing-open")
    return reasons


def first_reply(path: Path | None) -> tuple[str, str | None] | None:
    """Model and effort of the first answer in a transcript."""
    for row in turns(path) if path else ():
        model = (row.get("message") or {}).get("model")
        if row.get("type") == "assistant" and model and model != "<synthetic>":
            return model, row.get("effort")
    return None


def read_back(runner: Runner, record: Record, sleep: Callable[[float], None]) -> None:
    """Waits for the new conversation's first answer and refuses one on another model or effort than asked."""
    for _ in range(FRESH_SECONDS):
        if found := first_reply(transcript(record["session"])):
            break
        if record["session"] not in claude_sessions(runner) and terminal_of(runner, record) is None:
            raise Refused("the new conversation ended while starting")
        sleep(1)
    else:
        raise Refused(f"the new conversation has not answered in {FRESH_SECONDS} seconds")
    model, effort = found
    if family(model) != family(record["model"]) or (effort and effort != record["effort"]):
        raise Refused(f"it runs on {model} on {effort}, and {record['model']} on {record['effort']} was asked for")
    print(f"read back from its transcript: {model} on {effort or 'an effort it does not record'}")


def drop_terminal(runner: Runner, record: Record, sleep: Callable[[float], None]) -> bool:
    """Ends a terminal this script started and takes it off the list. False: it still runs."""
    if (terminal := terminal_of(runner, record)) is None:
        return True
    if terminal.get("state") == "live":
        runner(["hc", "kill", record["terminal"], "--json"])
        for _ in range(10):
            if record["session"] not in claude_sessions(runner):
                break
            sleep(1)
        else:
            return False
    runner(["hc", "rm", record["terminal"], "--json"])
    return True


def give_up(runner: Runner, record: Record, old_sits: bool, why: Refused, sleep: Callable[[float], None]) -> Refused:
    """The new conversation did not come up as asked: what is left to sit in, and how."""
    name = record["name"]
    if not old_sits and terminal_of(runner, record) is not None:
        save(record)
        return Refused(*why.args, f"the new one is in the tab all the same, and is the keeper: look at it ({name})")
    drop_terminal(runner, record, sleep)
    (state_folder("settings") / f"{record['session']}.json").unlink(missing_ok=True)
    if old_sits:
        how = f"the old conversation still sits in the tab and nothing was lost: run `fresh {name}` again"
    else:
        how = f"nobody sits there now: run `fresh {name}` again, or `reopen {name}` for the old conversation"
    return Refused(*why.args, how)


def fresh(args: argparse.Namespace, runner: Runner = run, sleep: Callable[[float], None] = time.sleep) -> int:
    """A new conversation in a keeper's seat: the same tab, name, title, model and effort."""
    record = pick(args.name, "open")
    if not record.get("counter"):
        raise Refused(f"{record['name']} is no keeper: `close` it and start another")
    if record["session"] == this_session():
        raise Refused("a conversation cannot end itself: the head office or another session runs `fresh`")
    if after := followed_by():
        raise Refused(f'"{after["name"]}" follows you as driver, so you start nothing more: ask it')
    running = claude_sessions(runner)
    sits = record["session"] in running
    note = state_folder("plan") / f"{record['session']}.json"
    plan = full(args.plan)
    with suppress(OSError, ValueError, KeyError):
        plan = plan or str(json.loads(note.read_text(encoding="utf-8"))["plan"])
    if sits:
        reasons = still_busy(runner, record, running) + unsaved_notes(runner, record, plan, args.nothing_open)
        if reasons:
            raise Refused(*reasons)
    need_trust(record["folder"])
    if args.dry_run:
        print(f"would start a new conversation for {record['name']}: nothing speaks against it")
        return 0
    old = terminal_of(runner, record)
    beside = old if old and old.get("state") == "live" else None
    session = str(uuid.uuid4())
    new = {**record, "session": session, "started": now(), "prompts": 1, "reopened": None, "earlier_cost": None}
    words = keeper_words(new, "", plan)
    claude = ["--session-id", session, "--name", record["name"], "--model", record["model"]]
    claude += ["--effort", record["effort"], "--settings", str(settings_for(new)), "--", words]
    new |= open_tab(runner, new, claude, beside)
    try:
        read_back(runner, new, sleep)
    except Refused as why:
        raise give_up(runner, new, sits, why, sleep) from why
    save(new)
    mark_office(new)
    mark_ending(record)
    if plan:
        write(state_folder("plan") / f"{session}.json", {"plan": plan})
    ended = drop_terminal(runner, record, sleep)
    save({**record, "state": "closed", "closed": now(), "left": "a new conversation took its seat", "open_items": []})
    (state_folder("settings") / f"{record['session']}.json").unlink(missing_ok=True)
    name_tab(runner, new, sleep)
    print(f"{record['name']} has a new conversation ({session[:8]}); `claude --resume {record['session']}` is the old")
    if not ended:
        print(f"the old one still runs beside it in the tab: close its pane ({record['terminal']}) by hand")
    return 0


# --- sessions started with `claude --bg` -------------------------------------------------------------


def running_background(runner: Runner) -> list[dict[str, Any]]:
    """A finished one keeps its row and loses its pid; there is nothing left to watch in it."""
    rows = ask(runner, "claude", "agents", "--json", "--all")
    return [s for s in rows if s.get("kind") == "background" and s.get("pid") and s.get("id")]


def attached(runner: Runner) -> set[str]:
    """The background sessions that some live terminal already shows."""
    terminals = ask(runner, "hc", "ls", "--json")["terminals"]
    argvs = [ask(runner, "hc", "get", t["address"], "--json").get("argv") or [] for t in terminals]
    return {found for argv in argvs for found in ATTACH.findall(" ".join(argv))}


def show(args: argparse.Namespace, runner: Runner = run) -> int:
    del args
    sessions, seen = running_background(runner), attached(runner)
    for session in sessions:
        label = f"{session.get('name') or 'unnamed'} ({session['id']})"
        if session["id"] in seen:
            print(f"already shown: {label}")
            continue
        # The checkout a session's worktree belongs to. Read again each time: the last tab may have made the space.
        folder = re.split(r"[\\/]\.claude[\\/]worktrees[\\/]", session["cwd"], maxsplit=1)[0]
        space = space_for(folder, spaces(runner))
        name = session.get("name") or session["id"]
        where = (
            ["tab.new", "--space", space["id"], "--name", name, "--folder", space["folder"]]
            if space
            else ["space.new", "--name", space_name(folder, spaces(runner)), "--folder", folder, "--tab", name]
        )
        argv = json.dumps(["claude", "attach", session["id"]])
        runner(["herdr-app", "do", *where, "--argv", argv, "--focus", "false"])
        print(f"shown: {label}")
    if not sessions:
        print("no background session to show")
    return 0


# --- command line ------------------------------------------------------------------------------------


def new_session(one: argparse.ArgumentParser) -> None:
    """What `start` and `handover` both need to know."""
    one.add_argument("name", help="its name, and its worktree's: 1 to 32 of a-z 0-9 - _")
    one.add_argument(
        "--title",
        metavar="WORDS",
        help=f"what its tab is called: two or three words, 14 letters if possible, at most {TAB_TITLE_LENGTH} (default:"
        " the name). The thing first, then what is special about it: 'Slow harbours'. No project, article or verb",
    )
    one.add_argument("--folder", required=True, help="the repository it works in")
    one.add_argument("--kind", choices=KINDS, help="what kind of work: it picks model and effort (see below)")
    one.add_argument("--again", metavar="SESSION", help="the job this one fell short of: one choice up")
    one.add_argument("--model", help="with --user-choice: haiku, sonnet or opus, or a full id of one")
    one.add_argument("--effort", help="with --model: medium, or xhigh for opus")
    one.add_argument("--why", help="needed for opus named by hand: what sonnet on medium would miss")
    one.add_argument("--user-choice", action="store_true", help="the user named this model and effort themselves")
    one.add_argument("--worktree", action="store_true", help="give it a worktree of its own")
    one.add_argument(
        "--sole-driver", action="store_true", help="the user said that this skill drives, not the other one it names"
    )
    one.add_argument("--over-limit", action="store_true", help="the user wants more agents than `room` allows")
    one.add_argument("--base", metavar="REF", help="where its worktree starts (default: the remote's default branch)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    said = {"epilog": KIND_HELP, "formatter_class": argparse.RawDescriptionHelpFormatter}
    one = commands.add_parser("start", help="start a session that works for this one, in its own tab", **said)
    new_session(one)
    one.add_argument(
        "--clone", metavar="FOLDER", help="a clone it works in instead: `close` checks it, never removes it"
    )
    one.add_argument(
        "--keeper",
        "--counter",  # the word until 2026-12-28
        dest="keeper",
        action="store_true",
        help="the one session that stays in the repository's main folder, on sonnet; a task is its first order",
    )
    task = one.add_mutually_exclusive_group()
    task.add_argument("--task", help="its first message")
    task.add_argument("--task-file", help="a file holding its first message")
    one.set_defaults(act=start)

    given = commands.add_parser("handover", help="start a session that owns the job from then on", **said)
    new_session(given)
    given.add_argument("--file", required=True, help="the handover: a file that git holds, best a plan")
    given.add_argument(
        "--take", action="append", default=[], metavar="NAME", help="a session of this one's that goes with the job"
    )
    given.add_argument(
        "--succeed",
        action="store_true",
        help="the new one follows you as driver: it takes every open session of yours, and you start nothing more",
    )
    given.set_defaults(act=handover)

    gone = commands.add_parser("dismiss", help="end the driver this session followed, once nothing hangs on it")
    gone.add_argument("name", help="its name, or the start of its session id")
    gone.add_argument("--unreviewed", metavar="WHY", help="end it although something seems to hang on it")
    gone.add_argument("--dry-run", action="store_true")
    gone.set_defaults(act=dismiss)

    mend = commands.add_parser("lineage", help="give old records their starter and drivers; a dry run without --apply")
    mend.add_argument("--started-by", help="the session that started those named with --of")
    mend.add_argument("--name", help="its name")
    mend.add_argument("--of", nargs="+", default=[], help="sessions that it started and others drive now")
    mend.add_argument("--apply", action="store_true")
    mend.set_defaults(act=lineage)

    every = commands.add_parser("list", help="the sessions this one started, and what keeps each open")
    every.add_argument("--all", action="store_true", help="closed ones and other sessions' too")
    every.add_argument("--folder", metavar="REPO", help="who works in this repository, for whom and on which plan")
    every.set_defaults(act=list_sessions)

    reply = commands.add_parser("read", help="print a session's last reply and its read mark")
    reply.add_argument("name")
    reply.set_defaults(act=read_reply)

    end = commands.add_parser("close", help="end a session, its tab and its worktree, when nothing speaks against it")
    end.add_argument("name")
    end.add_argument("--read", metavar="MARK", help="the mark `read` printed with the reply you read")
    end.add_argument("--verdict", required=True, choices=VERDICTS, help="how its model and effort did for this job")
    end.add_argument("--note", help="one line on that verdict")
    rest = end.add_mutually_exclusive_group(required=True)
    rest.add_argument(
        "--left", action="append", metavar="WHAT", help="something it leaves undone, with the file that says so"
    )
    rest.add_argument(
        "--left-as-said", action="store_true", help="what its last reply lists under LEFT, which you read and agree to"
    )
    rest.add_argument("--nothing-left", action="store_true", help="its last reply says so and you agree")
    end.add_argument("--clone", metavar="FOLDER", help="a clone it worked in, when `start` was not told")
    end.add_argument("--keep-worktree", action="store_true", help="leave its worktree and branch, whatever they hold")
    end.add_argument("--drop-ignored", action="store_true", help="ignored files in the worktree may go")
    end.add_argument(
        "--unreviewed", metavar="WHY", help="close it though it did not review what it made; its scratch files stay"
    )
    end.add_argument(
        "--unharvested", metavar="WHY", help="close it though it ran no session-harvest since its last work"
    )
    end.add_argument("--user-asked", action="store_true", help="the user told you to close it, though it is theirs")
    end.add_argument("--answered", metavar="WORDS", help="what the user asked it directly, and how that ended")
    end.add_argument("--dry-run", action="store_true", help="only say whether it would close")
    end.add_argument(
        "--technical",
        type=int,
        metavar="N",
        help="how many of the answers it took from the user decided nothing: 0 if each was a decision (default: not"
        " judged)",
    )
    end.set_defaults(act=close)

    over = commands.add_parser("finish", help="end this session's job and print what it leaves")
    over.add_argument("--leave", action="append", default=[], metavar="NAME=WORDS", help="one the user asked to keep")
    over.add_argument(
        "--later",
        action="append",
        default=[],
        metavar="NAME",
        help="the user typed into it: `tidy` closes it when seen",
    )
    over.set_defaults(act=finish)

    stale = commands.add_parser("tidy", help="close what agents started and nobody will close any more")
    stale.set_defaults(act=tidy)

    over_me = commands.add_parser("driver", help="run by a started session: the address of whoever drives it now")
    over_me.set_defaults(act=driver)

    page = commands.add_parser("job", help="this session's whole job on one page, for after a compaction")
    page.add_argument("--plan", metavar="FILE", help="the plan this session works by; kept, so name it once")
    page.set_defaults(act=job)

    office = commands.add_parser("head-office", help="name this session's tab as the head office")
    office.set_defaults(act=head_office)

    anew = commands.add_parser("fresh", help="a new conversation in a keeper's seat, once its notes are saved")
    anew.add_argument("name")
    anew.add_argument("--plan", metavar="FILE", help="the plan that holds its notes (default: the one it named)")
    anew.add_argument("--nothing-open", action="store_true", help="its batch is finished and nothing is next")
    anew.add_argument("--dry-run", action="store_true", help="only say whether it would")
    anew.set_defaults(act=fresh)

    sit = commands.add_parser("seat", help="make an open session in a repository's main folder its keeper")
    sit.add_argument("name")
    sit.set_defaults(act=seat)

    orphan = commands.add_parser("adopt", help="drive a session whose own starter is gone")
    orphan.add_argument("name")
    orphan.set_defaults(act=adopt)

    graph = commands.add_parser("tree", help="who started whom, over every job that is not finished")
    graph.add_argument("--all", action="store_true", help="finished jobs too")
    graph.add_argument("--since", type=date.fromisoformat, metavar="YYYY-MM-DD", help="as --all, started from that day")
    graph.add_argument("--why", action="store_true", help="under each: its repository, why that model, how it did")
    graph.add_argument("--left", action="store_true", help="under each: what it leaves undone")
    graph.set_defaults(act=tree)

    question = commands.add_parser("ask", help="put a question on the user's list and go on working")
    question.add_argument("question", nargs="?", help="clear to somebody who has read nothing else")
    question.add_argument(
        "--decision", metavar="FILE", help="the decision record that holds the question, instead of asking it here"
    )
    question.add_argument(
        "--title",
        required=True,
        metavar="WORDS",
        help=f"what it is about, for a list: at most {TITLE_LENGTH} characters, such as 'Port of the server'",
    )
    question.add_argument(
        "--choice", action="append", default=[], metavar="TEXT", help="a possible answer; two or more"
    )
    question.add_argument("--recommend", type=int, metavar="N", help="the number of the choice you would take")
    question.add_argument("--blocks", metavar="WHAT", help="the work that stands still until it is answered")
    question.add_argument("--otherwise", metavar="WHAT", help="what happens without an answer")
    question.add_argument("--asked-by", metavar="NAME", help="the session you pass it on for")
    question.add_argument("--file", help="the plan or file with the details")
    question.add_argument(
        "--here", action="store_true", help="only their typing in this session's own tab helps, as after a refusal"
    )
    question.set_defaults(act=ask_user)

    waiting = commands.add_parser("questions", help="what waits for the user, over every session")
    waiting.add_argument("--mine", action="store_true", help="only what this session asked")
    waiting.set_defaults(act=list_questions)

    settled = commands.add_parser("settle", help="take a question off the user's list")
    settled.add_argument("id")
    how = settled.add_mutually_exclusive_group(required=True)
    how.add_argument("--answer", metavar="WORDS", help="what the user said, in their words")
    how.add_argument("--filed", metavar="FILE", help="the plan that holds it now")
    how.add_argument("--moot", metavar="WHY", help="why nobody has to answer it any more")
    settled.set_defaults(act=settle)

    again = commands.add_parser("reopen", help="bring a closed or lost session's conversation back in a new tab")
    again.add_argument("name", help="its name, or the start of its session id")
    again.set_defaults(act=reopen)

    trial = commands.add_parser("space", help="a space of its own for trials, closed only while all in it is yours")
    trial.add_argument("action", choices=("new", "tab", "close"))
    trial.add_argument("id", help="for `new` a word or two for its name, else the id `new` printed")
    trial.add_argument("--folder", help="with `new`: where its terminals start (default: here)")
    trial.add_argument("--argv", metavar="JSON", help="with `tab`: what runs in it, as a JSON list")
    trial.set_defaults(act=trial_space)

    stray = commands.add_parser("show", help="open tabs for sessions started with `claude --bg`")
    stray.set_defaults(act=show)

    others = commands.add_parser("rivals", help="whether something else drives agents in this session; exits 1 if so")
    others.set_defaults(act=rivals)

    space = commands.add_parser("room", help="how many agents run now; exits 1 when no more expensive one may start")
    space.set_defaults(act=room)

    quiet = commands.add_parser("rest", help="a session of this job waits for something: do not name it meanwhile")
    quiet.add_argument("name")
    until = quiet.add_mutually_exclusive_group(required=True)
    until.add_argument("--for", dest="what", metavar="WHAT", help="what it waits for")
    until.add_argument("--until-merged", metavar="BRANCH", help="it waits for this branch of its to be merged")
    until.add_argument("--over", action="store_true", help="it waits no longer")
    quiet.set_defaults(act=let_rest)

    waits = commands.add_parser(
        "wait", aliases=["watch"], help="ends when a session needs this one, a limit is near or the window reset"
    )
    waits.add_argument("--again", action="store_true", help="also say what an earlier `wait` has said")
    waits.add_argument("--window", type=float, default=95, metavar="PERCENT", help="of the 5-hour window (95)")
    waits.add_argument(
        "--context", action="append", default=[], metavar="[NAME=]PERCENT", help="of a session's context (85)"
    )
    waits.add_argument("--own", action="store_true", help="only this session's own context: no window, no sessions")
    waits.add_argument("--reset", action="store_true", help="wait for the reset of the 5-hour window alone")
    waits.add_argument("--hours", type=float, default=6, help="give up after so many (6)")
    waits.set_defaults(act=watch)

    spent = commands.add_parser("usage", help="which models and efforts this project's agents got, and the verdicts")
    spent.add_argument("--days", type=int, default=7)
    spent.set_defaults(act=usage)

    back = commands.add_parser("review", help="what the jobs since a date say together, with at most three proposals")
    back.add_argument("--since", metavar="YYYY-MM-DD", help="jobs ordered from this day on (default: a week ago)")
    back.add_argument("--if-older-than", type=int, metavar="DAYS", help="say nothing if it ran within so many days")
    back.set_defaults(act=review)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.act(args)
    except Refused as refusal:
        for reason in refusal.args:
            print(f"not done: {reason}", file=sys.stderr)
        return 1
    except (Unavailable, OSError) as error:
        print(f"could not ask: {error}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
