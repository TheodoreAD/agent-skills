"""What the sessions of some days cost, what woke them, and what the user's requests waited for. Reads only.

    measure.py --since 2026-01-01                    # from that day until now
    measure.py --since 2026-01-01 --until 2026-01-02T06:00 --requests ~/plans/_unscoped/requests.jsonl
    measure.py --since 2026-01-01 --json             # the same numbers, to compare two runs

It reads the records of `sessions.py`, the transcripts of Claude Code (never one whose folder lies under a client's
root), and what the status line wrote down of each session's cost. Nothing is sent anywhere and nothing is written.
The output names sessions, so look at it before any of it goes into a public repository.

- **A wake** is one turn of a session: from what woke it to its last word. It *changed nothing* when it called no
  tool but its own wait: it read its whole context again to say that there was nothing to do.
- **Cost** is a session's own, as Claude Code counted it at list price, shared out over its steps by what each read
  and wrote. A session without that number gets the middle rate of its model. Subagents are inside their session's.
- **Queued** counts the `[ledger] waiting for a slot` lines that a test run printed, one for every 20 seconds, and
  the time a start was refused for lack of room. A run whose output nobody read is missing, so it is a lower bound.
- **A request** is a line of the file given with --requests: `id`, `at`, and `jobs`, the names of the sessions that
  did it. It is delivered at `done`, where the line has that; else with the first report that ends in a LEFT list,
  or with the close of the session. A later line with the same `id` adds to the first.

Exit codes: 0 done, 2 argparse usage.
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from typing import Any

import sessions

Span = tuple[float, float]

# What a token costs beside a fresh one of the prompt. The same for every model so far, so it shares a cost out fairly.
WEIGHTS = {
    "input_tokens": 1.0,
    "cache_creation_input_tokens": 2.0,
    "cache_read_input_tokens": 0.1,
    "output_tokens": 5.0,
}
WAITING = re.compile(r"\[ledger\] waiting for a slot[^\n\"\\]*")
WAITING_SECONDS = 20  # how often such a line is printed
# What a background command that ended had been waiting for, by its own words. The first that fits.
AWAITED = (
    ("the user", re.compile(r"crowley\.py[\"']?\s+wait")),
    ("another session", re.compile(r"sessions\.py[\"']?\s+(?:wait|watch)")),
    ("tests or a check", re.compile(r"\b(?:pytest|inv|invoke|gh run watch|gh pr checks|tsc|dprint|npm)\b")),
    ("a timer", re.compile(r"Start-Sleep|\bsleep \d")),
)
WOKEN_BY = {"user": "the user", "session": "another session", "its brief": "its start"}
TASK_ID = re.compile(r"<task-id>([^<]+)</task-id>")
RE_ARMS = re.compile(r"(sessions\.py[\"']?\s+(?:wait|watch)|crowley\.py[\"']?\s+wait|Start-Sleep|\bsleep \d)")
SHELLS = ("PowerShell", "Bash")


@dataclass
class Wake:
    cause: str
    start: float
    end: float
    steps: int = 0
    units: float = 0.0
    context: float = 0.0  # tokens it held at its largest
    acted: bool = False
    awaited: str = ""  # what the time before it was spent on


@dataclass
class Told:
    """What one transcript says of its session."""

    session: str
    folder: str = ""
    model: str = ""
    wakes: list[Wake] = field(default_factory=list[Wake])
    whole: float = 0.0  # the units of the whole transcript, outside the span too
    queued: list[Span] = field(default_factory=list[Span])
    asked: list[Span] = field(default_factory=list[Span])
    reports: list[float] = field(default_factory=list[float])  # messages that ended in a LEFT list
    compactions: int = 0
    waiting_lines: int = 0


def seconds(stamp: object) -> float:
    return sessions.jobs.seconds(stamp) or 0.0


def blocks_of(row: dict[str, Any]) -> list[dict[str, Any]]:
    content = (row.get("message") or {}).get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [block for block in content or [] if isinstance(block, dict)]


def cause_of(row: dict[str, Any], blocks: Iterable[dict[str, Any]]) -> str | None:
    """Who woke the session with this row, or None when it wakes nobody."""
    if row.get("type") != "user" or any(block.get("type") == "tool_result" for block in blocks):
        return None
    kind = (row.get("origin") or {}).get("kind")
    if kind is None and (row.get("isMeta") or row.get("isCompactSummary")):
        return None
    return {"human": "user", "peer": "session", "task-notification": "own command"}.get(str(kind), "other")


def awaited(cause: str, text: str, commands: dict[str, str]) -> str:
    """What a session had been waiting for when this woke it."""
    if cause != "own command":
        return WOKEN_BY.get(cause, "something else")
    command = next((commands[task] for task in TASK_ID.findall(text) if task in commands), "")
    return next((what for what, form in AWAITED if form.search(command)), "a command of its own")


def only_waits(block: dict[str, Any]) -> bool:
    """A call that starts the wait again, or fetches a tool for it."""
    given = block.get("input") or {}
    if block.get("name") in SHELLS:
        return bool(RE_ARMS.search(str(given.get("command") or ""))) and bool(given.get("run_in_background"))
    return block.get("name") in ("ToolSearch", "TaskOutput")


def units_of(usage: dict[str, Any]) -> float:
    return sum(float(usage.get(key) or 0) * weight for key, weight in WEIGHTS.items())


def held(usage: dict[str, Any]) -> float:
    return sum(float(usage.get(key) or 0) for key in WEIGHTS if key != "output_tokens")


def result_text(block: dict[str, Any]) -> str:
    content = block.get("content")
    if isinstance(content, list):
        return "\n".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
    return str(content or "")


class Reader:
    """Goes through one transcript, and keeps what a later row needs of an earlier one."""

    def __init__(self, session: str, begin: float, end: float) -> None:
        self.told = Told(session)
        self.begin, self.end = begin, end
        self.wake: Wake | None = None
        # The newest usage of a message counts, since its blocks are written as separate rows.
        self.usages: dict[str, tuple[dict[str, Any], Wake]] = {}
        self.asking: dict[str, float] = {}
        self.lines: set[str] = set()
        self.given: dict[str, str] = {}  # the command of each call
        self.commands: dict[str, str] = {}  # and of each background task

    def begins(self, cause: str, at: float, blocks: Iterable[dict[str, Any]]) -> Wake:
        first = not self.usages and not self.told.wakes
        wake = Wake("its brief" if first and cause != "other" else cause, at, at)
        wake.awaited = awaited(wake.cause, "\n".join(str(b.get("text") or "") for b in blocks), self.commands)
        if self.begin <= at <= self.end:
            self.told.wakes.append(wake)
        return wake

    def row(self, row: dict[str, Any]) -> None:
        at, blocks = seconds(row.get("timestamp")), blocks_of(row)
        self.told.folder = self.told.folder or str(row.get("cwd") or "")
        if row.get("subtype") == "compact_boundary":
            self.told.compactions += self.begin <= at <= self.end
        if row.get("subtype") == "turn_duration":
            self.wake = None
        if not at or row.get("type") not in ("user", "assistant"):
            return
        self.wake = wake = self.wake or self.begins(cause_of(row, blocks) or "other", at, blocks)
        wake.end = at
        message = row.get("message") or {}
        if row["type"] == "assistant" and message.get("usage"):
            self.told.model = self.told.model or sessions.family(message.get("model"))
            self.usages[str(message.get("id"))] = (message["usage"], wake)
        result = row.get("toolUseResult")
        for block in blocks:
            if block.get("type") == "tool_use":
                self.call(block, wake, at)
            elif block.get("type") == "tool_result":
                self.result(block, at, result.get("backgroundTaskId") if isinstance(result, dict) else None)

    def call(self, block: dict[str, Any], wake: Wake, at: float) -> None:
        given, name = block.get("input") or {}, block.get("name")
        self.given[str(block.get("id"))] = str(given.get("command") or "")
        wake.acted |= not only_waits(block)
        if name == "AskUserQuestion":
            self.asking[str(block.get("id"))] = at
        delivers = name == "SendMessage" and sessions.left_items(str(given.get("message") or "")) is not None
        if delivers and self.begin <= at <= self.end:
            self.told.reports.append(at)

    def result(self, block: dict[str, Any], at: float, task: object) -> None:
        call, inside = str(block.get("tool_use_id")), self.begin <= at <= self.end
        if task:
            self.commands[str(task)] = self.given.get(call, "")
        since = self.asking.pop(call, None)
        if since and inside:
            self.told.asked.append((since, at))
        new = {line for line in WAITING.findall(result_text(block)) if line not in self.lines}
        self.lines |= new
        if new and inside:
            self.told.queued.append((at - len(new) * WAITING_SECONDS, at))
            self.told.waiting_lines += len(new)

    def done(self) -> Told:
        for usage, wake in self.usages.values():
            units = units_of(usage)
            self.told.whole += units
            wake.units += units
            wake.steps += 1
            wake.context = max(wake.context, held(usage))
        return self.told


def read(session: str, rows: Iterable[dict[str, Any]], begin: float, end: float) -> Told:
    """One transcript, as far as it lies in the span; its price is that of the whole."""
    reader = Reader(session, begin, end)
    for row in rows:
        reader.row(row)
    return reader.done()


# --- spans of time -----------------------------------------------------------------------------------


def joined(spans: Iterable[Span]) -> list[Span]:
    out: list[Span] = []
    for start, end in sorted(span for span in spans if span[1] > span[0]):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out


def within(spans: Iterable[Span], begin: float, end: float) -> list[Span]:
    return joined((max(start, begin), min(stop, end)) for start, stop in spans)


def without(spans: Iterable[Span], gone: Iterable[Span]) -> list[Span]:
    """The spans minus the others."""
    left = joined(spans)
    for start, end in joined(gone):
        left = [
            part for one, two in left for part in ((one, min(two, start)), (max(one, end), two)) if part[1] > part[0]
        ]
    return left


def length(spans: Iterable[Span]) -> float:
    return sum(end - start for start, end in spans)


def gaps(wakes: Sequence[Wake], begin: float, end: float) -> dict[str, list[Span]]:
    """The time between a session's wakes, by what ended it. After the last one it is at rest."""
    found: dict[str, list[Span]] = defaultdict(list)
    at = begin
    for wake in sorted(wakes, key=lambda w: w.start):
        if wake.start > end:
            break
        if wake.start > at:
            found[wake.awaited or "something else"].append((at, wake.start))
        at = max(at, wake.end)
    if at < end:
        found["at rest"].append((at, end))
    return found


# --- the span of days as a whole ----------------------------------------------------------------------


def transcripts(begin: float) -> Iterator[Path]:
    root = sessions.config_folder() / "projects"
    yield from (path for path in root.glob("*/*.jsonl") if path.stat().st_mtime >= begin)


def under_a_client(path: Path) -> bool:
    """Read from the first rows that name a folder, before anything else of the file is looked at."""
    for row in sessions.turns(path):
        if folder := row.get("cwd"):
            return sessions.client_root(str(folder)) is not None
    return True  # it says nothing of where it ran, so it is left alone


def rates(all_told: Iterable[Told], costs: dict[str, float]) -> dict[str, float]:
    """Dollars for a unit, by model: the middle of the sessions whose cost is known."""
    known: dict[str, list[float]] = defaultdict(list)
    for told in all_told:
        if told.whole and (cost := costs.get(told.session)):
            known[told.model].append(cost / told.whole)
    return {model: median(some) for model, some in known.items()}


def priced(told: Told, costs: dict[str, float], by_model: dict[str, float]) -> float:
    """What a unit of this session cost."""
    cost = costs.get(told.session)
    return cost / told.whole if cost and told.whole else by_model.get(told.model, 0.0)


def role(session: str, records: Sequence[dict[str, Any]], drivers: set[str]) -> str:
    record = next((r for r in records if r["session"] == session), None)
    if session in drivers:
        return "drives others"
    return "started by another" if record else "the user's own"


def summary(wakes: Iterable[tuple[Wake, float]]) -> dict[str, Any]:
    """Wakes with the price of a unit in their session."""
    known = list(wakes)
    idle = [(wake, rate) for wake, rate in known if not wake.acted]
    return {
        "wakes": len(known),
        "steps": sum(wake.steps for wake, _ in known),
        "cost": sum(wake.units * rate for wake, rate in known),
        "context": median([wake.context for wake, _ in known if wake.context] or [0.0]),
        "nothing": len(idle),
        "nothing_cost": sum(wake.units * rate for wake, rate in idle),
    }


def overall(all_told: Sequence[Told], records: Sequence[dict[str, Any]], costs: dict[str, float]) -> dict[str, Any]:
    by_model = rates(all_told, costs)
    drivers = {str(r["driver"]) for r in records if r.get("driver")}
    roles: dict[str, list[tuple[Wake, float]]] = defaultdict(list)
    causes: dict[str, list[tuple[Wake, float]]] = defaultdict(list)
    for told in all_told:
        rate = priced(told, costs, by_model)
        for wake in told.wakes:
            roles[role(told.session, records, drivers)].append((wake, rate))
            causes[f"{role(told.session, records, drivers)}, woken by {wake.cause}"].append((wake, rate))
    return {
        "roles": {name: summary(wakes) for name, wakes in roles.items()},
        "causes": {name: summary(wakes) for name, wakes in causes.items()},
        "queued": sum(length(joined(told.queued)) for told in all_told),
        "queued_sessions": sum(bool(told.queued) for told in all_told),
        "waiting_lines": sum(told.waiting_lines for told in all_told),
        "asked": sum(length(joined(told.asked)) for told in all_told),
        "compactions": sum(told.compactions for told in all_told),
        "sessions": sum(bool(told.wakes) for told in all_told),
    }


# --- the requests -------------------------------------------------------------------------------------


def requests_in(path: Path) -> list[dict[str, Any]]:
    """One of each id. A later line with the same id adds its jobs."""
    found: dict[str, dict[str, Any]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        kept = found.get(row["id"], {})
        jobs = dict.fromkeys([*(kept.get("jobs") or []), *(row.get("jobs") or [])])
        found[row["id"]] = {**kept, **row, "jobs": list(jobs)}
    return list(found.values())


def one_job(name: str, at: float, records: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """The session of that name which did it: the first one started after the request, else the one already open."""
    named = [r for r in records if r["name"] == name]
    later = [r for r in named if seconds(r["started"]) >= at - 60]
    if later:
        return later[0]
    still = [r for r in named if not r.get("closed") or seconds(r["closed"]) > at]
    return still[-1] if still else None


def request_line(
    request: dict[str, Any],
    records: Sequence[dict[str, Any]],
    told: dict[str, Told],
    questions: Sequence[dict[str, Any]],
    price: dict[str, float],
    end: float,
) -> dict[str, Any]:
    at = seconds(request["at"])
    done, working, queued, user, cost, starts, back = [], list[Span](), list[Span](), list[Span](), 0.0, [], 0
    between: dict[str, list[Span]] = defaultdict(list)
    for name in request["jobs"]:
        record = one_job(name, at, records)
        if record is None:
            continue
        ran, started = told.get(record["session"]), max(seconds(record["started"]), at)
        starts.append(started)
        reports = [when for when in ran.reports if when > started] if ran else []
        closed = seconds(record.get("closed"))
        finished = min([*reports, *([closed] if closed else [])], default=None)
        done.append(finished)
        until = finished or end
        if waited := float(record.get("waited_place") or 0):
            queued.append((started - waited, started))
        for one in questions:
            if one.get("session") == record["session"]:
                user.append((seconds(one.get("started")), seconds(one.get("settled")) or end))
        if ran:
            # An open dialog holds its own session up; the others of the job may go on.
            working += without(within([(wake.start, wake.end) for wake in ran.wakes], at, until), ran.asked)
            queued += within(ran.queued, at, until)
            user += within(ran.asked, at, until)
            for what, spans in gaps(ran.wakes, started, until).items():
                between[what] += spans
            spent = [wake for wake in ran.wakes if at <= wake.start <= until]
            cost += sum(wake.units for wake in spent) * price.get(record["session"], 0.0)
        back += record.get("verdict") == "fell-short" or bool(record.get("again_of"))
    said = seconds(request.get("done"))  # whoever keeps the list knows best when it could be used
    delivered = said or (max(done) if done and all(done) else None)
    whole = [(at, delivered or end)]
    user += between.pop("the user", [])
    asked = without(within(user, *whole[0]), working)
    held_up = without(within(queued, *whole[0]), asked)
    worked = without(within(working, *whole[0]), [*asked, *held_up])
    taken, idle = [*worked, *held_up, *asked], dict[str, float]()
    for what in ("tests or a check", "a command of its own", "another session", "a timer", "something else", "at rest"):
        idle[what] = length(mine := without(within(between[what], *whole[0]), taken))
        taken += mine
    idle["nobody"] = length(without(whole, taken))
    return {
        "id": request["id"],
        "jobs": len(starts),
        "unknown": len(request["jobs"]) - len(starts),
        "to_start": min(starts) - at if starts else None,
        "first": min((when for when in done if when), default=at) - at or None,
        "delivered": delivered - at if delivered else None,
        "open": sum(when is None for when in done),
        "span": length(whole),
        "working": length(worked),
        "queued": length(held_up),
        "user": length(asked),
        "idle": {what: amount for what, amount in idle.items() if amount},
        "cost": cost,
        "again": back,
    }


# --- on a page ----------------------------------------------------------------------------------------


def hours(amount: float | None) -> str:
    return "-" if amount is None else sessions.jobs.hours(amount)


def page(found: dict[str, Any]) -> str:
    whole = found["whole"]
    total = sum(row["cost"] for row in whole["roles"].values()) or 1.0
    out = [
        f"{found['since']} to {found['until']}: {whole['sessions']} sessions, ${total:.0f} at list price,"
        f" {whole['compactions']} compactions, {found['clients']} transcripts left alone",
        "",
        "Who spent it, and what woke them:",
    ]
    for group in ("roles", "causes"):
        for name, row in sorted(whole[group].items(), key=lambda item: -item[1]["cost"]):
            out.append(
                f"  {row['cost'] / total:4.0%}  {name}: {row['wakes']} wakes, {row['steps']} steps,"
                f" middle context {row['context'] / 1000:.0f}k; {row['nothing']} changed nothing"
                f" ({row['nothing_cost'] / total:.1%})"
            )
        out.append("")
    out += [
        f"Queued for a test slot: {hours(whole['queued'])} in {whole['queued_sessions']} sessions, at least;"
        f" {whole['waiting_lines']} lines read that said only that",
        f"Dialogs that waited for the user: {hours(whole['asked'])}",
        "",
    ]
    if found["requests"]:
        out.append("Requests: time until all of it was delivered = working + queued + the user + nobody at it")
    for row in found["requests"]:
        state = f"{hours(row['delivered'])}" if row["delivered"] else f"open after {hours(row['span'])}"
        out.append(
            f"  {row['id']}: {state} = {hours(row['working'])} + {hours(row['queued'])} + {hours(row['user'])}"
            f" + {hours(sum(row['idle'].values()))}; begun after {hours(row['to_start'])},"
            f" first delivery {hours(row['first'])},"
            f" {row['jobs']} jobs, {row['open']} open, ${row['cost']:.0f}, {row['again']} done again"
        )
        if slow := sorted(row["idle"].items(), key=lambda item: -item[1]):
            out.append(
                f"    nobody at it, waiting for: {', '.join(f'{what} {hours(amount)}' for what, amount in slow)}"
            )
    return "\n".join(out).rstrip()


def when(text: str) -> float:
    moment = datetime.fromisoformat(text)
    return (moment if moment.tzinfo else moment.astimezone()).timestamp()


def gather(begin: float, end: float, requests: Path | None) -> dict[str, Any]:
    records, questions = sessions.records(), sessions.records("questions")
    clients, all_told = 0, list[Told]()
    for path in transcripts(begin):
        if under_a_client(path):
            clients += 1
            continue
        all_told.append(read(path.stem, sessions.turns(path), begin, end))
    costs = {session: status.cost for session, status in sessions.statuses().items() if status.cost}
    by_model = rates(all_told, costs)
    price = {told.session: priced(told, costs, by_model) for told in all_told}
    by_session = {told.session: told for told in all_told}
    wanted = [r for r in requests_in(requests) if begin <= seconds(r["at"]) <= end] if requests else []
    return {
        "since": datetime.fromtimestamp(begin, UTC).isoformat(timespec="minutes"),
        "until": datetime.fromtimestamp(end, UTC).isoformat(timespec="minutes"),
        "clients": clients,
        "whole": overall(all_told, records, costs),
        "requests": [request_line(r, records, by_session, questions, price, end) for r in wanted],
        "verdicts": dict(Counter(r["verdict"] for r in records if r.get("verdict") and seconds(r["started"]) >= begin)),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="measure.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--since", required=True, type=when, help="a day or a time, local unless it names a zone")
    parser.add_argument("--until", type=when, help="the same; now when left out")
    parser.add_argument("--requests", type=Path, help="the user's requests, one JSON object a line")
    parser.add_argument("--json", action="store_true", help="the numbers instead of the page")
    args = parser.parse_args(argv)
    found = gather(args.since, args.until or datetime.now(UTC).timestamp(), args.requests)
    print(json.dumps(found, indent=2) if args.json else page(found))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
