"""Since you left: what the person had asked for, and what came of it, from records and not from anybody's memory.

It is there when they come back after a while without a word, and stays until they press Seen. What was asked
for stands in `_unscoped/requests.jsonl` of the plans store, a line each, in the person's words and with the names of
the sessions that work on it. A later line with the same id adds sessions, or says that it is `done`. How a session
ended is read from the records of the skill `parallel-agents-taudelta`, where that is in use. Without either, only the
answers that were carried out are told. Nothing here writes to those; its own file is `news.json` beside the desks.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from desk_state import DONE_WITH, desks_home, read_json, write_json

AWAY = 3 * 3600.0  # seconds without a word, after which there is something to tell
DAY = 24 * 3600.0  # what is told goes back so far at least; what came since they were here is marked
REQUESTS = Path("_unscoped") / "requests.jsonl"


def moment(at: object) -> float:
    try:
        return datetime.fromisoformat(str(at)).timestamp()
    except ValueError:
        return 0.0


@dataclass(frozen=True)
class Request:
    id: str
    at: float
    asked: str
    jobs: tuple[str, ...]
    done: float = 0.0  # when somebody wrote that it is; a session may go on with other work
    said: str = ""  # what came of it
    short: str = ""  # a title of a few words, for a page that is read at a glance
    doing: str = ""  # what is being done for it
    trouble: str = ""  # why it stands still
    waits: str = ""  # what comes before it, when only its turn has not come


def requests(store: Path | None) -> list[Request]:
    """What was asked for, the oldest first. A line that cannot be read is passed over: others write this file."""
    found: dict[str, Request] = {}
    try:
        lines = (store / REQUESTS).read_text(encoding="utf-8").splitlines() if store else []
    except OSError:
        lines = []
    for line in lines:
        try:
            data = json.loads(line)
            number, jobs = str(data["id"]), tuple(str(job) for job in data.get("jobs") or ())
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if old := found.get(number):
            # Sessions that join after it was done take it up again.
            done, said = (moment(data["done"]), str(data.get("said") or "")) if data.get("done") else (0.0, "")
            if not done and not jobs:
                done, said = old.done, old.said
            all_jobs = tuple(dict.fromkeys((*old.jobs, *jobs)))
            found[number] = _told_of(replace(old, jobs=all_jobs, done=done, said=said), data)
        elif data.get("asked"):
            found[number] = _told_of(Request(number, moment(data.get("at")), str(data["asked"]), jobs), data)
    return list(found.values())


def _told_of(asked: Request, data: dict[str, Any]) -> Request:
    """With what a line says beside its sessions. Trouble and waiting hold until the next line that says how it
    goes."""
    short, doing = str(data.get("short") or asked.short), str(data.get("doing") or asked.doing)
    trouble, waits = str(data.get("trouble") or ""), str(data.get("waits") or "")
    if not any(data.get(key) for key in ("trouble", "waits", "doing", "done")):
        trouble, waits = asked.trouble, asked.waits
    return replace(asked, short=short, doing=doing, trouble=trouble, waits=waits)


def request_of(asked: Sequence[Request], session: str) -> str:
    """The newest request on which that session works."""
    return next((one.short or one.asked for one in reversed(asked) if session and session in one.jobs), "")


@dataclass(frozen=True)
class Job:
    closed: float  # 0 while it is at work
    left: int  # things it did not finish
    name: str = ""


def jobs() -> dict[str, Job]:
    """Every session by its own id, and the newest of each name by that name."""
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "parallel-agents-taudelta"
    records = [read_json(file) for file in (base / "sessions").glob("*.json")]
    out: dict[str, Job] = {}
    for record in sorted(records, key=lambda one: moment(one.get("started"))):
        closed = moment(record.get("closed")) if record.get("state") == "closed" else 0.0
        left = record.get("open_items")
        name = str(record.get("name"))
        job = Job(closed, len(left) if isinstance(left, list) else 0, name)
        out |= {key: job for key in (name, str(record.get("session") or "")) if key}
    return out


def _of_a_request(asked: Request, known: dict[str, Job], since: float) -> dict[str, object] | None:
    """None for one that had already come to its end before the person left."""
    own = {name: known[name] for name in asked.jobs if name in known}
    working = [name for name, job in own.items() if not job.closed]
    line: dict[str, object] = {"title": asked.short or asked.asked, "jobs": list(asked.jobs), "at": asked.at}
    line |= {"words": asked.asked} if asked.short else {}
    if asked.done:
        done = {**line, "at": asked.done, "sign": "state-done", "said": asked.said or "Done."}
        return done if asked.done >= since else None
    if asked.trouble:
        return {**line, "sign": "trouble", "said": asked.trouble}
    if asked.waits:
        return {**line, "sign": "idle", "said": asked.waits}
    # The name of a session tells the person nothing. A subagent has no record, so nobody can say how it stands.
    if working or (asked.jobs and not own):
        return {**line, "sign": "state-doing", "said": asked.doing}
    if not own:
        return {**line, "sign": "idle", "said": "Nobody is on it yet."}
    ended = max(job.closed for job in own.values())
    if ended < since:
        return None
    left = sum(job.left for job in own.values())
    more = f" {left} thing{'' if left == 1 else 's'} left open." if left else ""
    return {**line, "at": ended, "sign": "state-done", "said": f"Done.{more}"}


def told(
    asked: Iterable[Request], known: dict[str, Job], after: Iterable[dict[str, Any]], since: float
) -> list[dict[str, object]]:
    """The lines, requests and answers that were carried out alike, the newest first: by when a thing was done, or
    asked for while it is not."""
    lines = [line for one in asked if (line := _of_a_request(one, known, since))]
    for entry in after:
        reply = entry["reply"]
        if entry["state"] == DONE_WITH and reply and (at := moment(reply["at"])) >= since:
            said = reply["doing"] or reply["understood"] or "Done."
            line = {"sign": "carried", "title": entry["short"], "said": said, "go": f"a{entry['id']}", "at": at}
            lines.append(line)
    return sorted(lines, key=lambda line: cast("float", line["at"]), reverse=True)


def _file() -> Path:
    return desks_home() / "news.json"


def tell(last_word: float, store: Path | None, after: Sequence[dict[str, Any]], at: float) -> dict[str, Any]:
    """What there is to tell; {} for nothing. `last_word`: when the person last gave an answer.

    It goes back a day at least, so that it reads as what was done and when, and `new` marks what they have not seen.
    Once seen it goes on being true: it is told anew each time, and comes back to the Inbox after the next absence.
    """
    kept = read_json(_file())
    waiting = bool(kept) and not kept["seen"]
    since = float(kept["from"]) if waiting else max(last_word, float(kept.get("to", 0)))
    again = bool(since) and at - since >= AWAY
    if not kept and not again:
        return {}
    lines = [
        {**line, "new": _is_new(line, since)} for line in told(requests(store), jobs(), after, min(since, at - DAY))
    ]
    if waiting or (again and any(line["new"] or line["sign"] in UNDER_WAY for line in lines)):
        news = {"from": since, "to": at, "seen": False}
        write_json(_file(), news)
    else:
        news = kept
    return {"from": news["from"], "to": at, "seen": news["seen"], "lines": lines} if lines else {}


UNDER_WAY = ("state-doing", "idle", "trouble")


def _is_new(line: dict[str, object], since: float) -> bool:
    return cast("float", line["at"]) > since


def seen() -> None:
    """It leaves the Inbox, and can still be looked up."""
    if kept := read_json(_file()):
        write_json(_file(), {**kept, "seen": True})
