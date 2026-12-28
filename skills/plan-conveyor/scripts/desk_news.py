"""Since you left: what the person had asked for, and what came of it, from records and not from anybody's memory.

It is there when they come back after a while without a word, and stays until they press Seen. What was asked
for stands in `_unscoped/requests.jsonl` of the plans store, a line each, in the person's words and with the names of
the sessions that work on it; a later line with the same id adds sessions. How a session ended is read from the
records of the skill `parallel-agents-taudelta`, where that is in use. Without either, only the answers that were
carried out are told. Nothing here writes to those; its own file is `news.json` beside the desks.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from desk_state import DONE_WITH, desks_home, read_json, write_json

AWAY = 3 * 3600.0  # seconds without a word, after which there is something to tell
SHOWN = 6  # lines; the others are folded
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
            found[number] = replace(old, jobs=tuple(dict.fromkeys((*old.jobs, *jobs))))
        elif data.get("asked"):
            found[number] = Request(number, moment(data.get("at")), str(data["asked"]), jobs)
    return list(found.values())


def request_of(asked: Sequence[Request], session: str) -> str:
    """The newest request on which that session works."""
    return next((one.asked for one in reversed(asked) if session and session in one.jobs), "")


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
        left = record.get("left")
        name = str(record.get("name"))
        job = Job(closed, len(left) if isinstance(left, list) else 0, name)
        out |= {key: job for key in (name, str(record.get("session") or "")) if key}
    return out


def _of_a_request(asked: Request, known: dict[str, Job], since: float) -> dict[str, object] | None:
    """None for one that had already come to its end before the person left."""
    own = {name: known[name] for name in asked.jobs if name in known}
    working = [name for name, job in own.items() if not job.closed]
    line: dict[str, object] = {"title": asked.asked, "jobs": list(asked.jobs)}
    if working:
        return {**line, "sign": "state-doing", "said": f"At work: {', '.join(working)}."}
    if not own:
        return {**line, "sign": "idle", "said": "Nobody is on it yet."}
    ended = max(job.closed for job in own.values())
    if ended < since:
        return None
    left = sum(job.left for job in own.values())
    more = f" {left} thing{'' if left == 1 else 's'} left open." if left else ""
    return {
        **line,
        "sign": "state-done",
        "said": f"Done at {datetime.fromtimestamp(ended, UTC).astimezone():%H:%M}.{more}",
    }


def told(
    asked: Iterable[Request], known: dict[str, Job], after: Iterable[dict[str, Any]], since: float
) -> list[dict[str, object]]:
    """The lines: requests first, those with an end before those at work, then answers that were carried out."""
    found = [line for one in asked if (line := _of_a_request(one, known, since))]
    order = ("state-done", "state-doing", "idle")
    lines = sorted(found, key=lambda line: order.index(str(line["sign"])))
    for entry in after:
        reply = entry["reply"]
        if entry["state"] == DONE_WITH and reply and moment(reply["at"]) >= since:
            said = reply["doing"] or reply["understood"] or "Done."
            lines.append({"sign": "state-done", "title": entry["short"], "said": said, "go": f"a{entry['id']}"})
    return lines


def _file() -> Path:
    return desks_home() / "news.json"


def tell(last_word: float, store: Path | None, after: Sequence[dict[str, Any]], at: float) -> dict[str, Any]:
    """What there is to tell, or was told last; {} for nothing. `last_word`: when the person last gave an answer."""
    kept = read_json(_file())
    if not kept or kept["seen"]:
        since = max(last_word, float(kept.get("to", 0)))
        if not since or at - since < AWAY:
            return kept
    else:
        since = float(kept["from"])
    lines = told(requests(store), jobs(), after, since)
    if not lines:
        return kept
    news = {"from": since, "to": at, "seen": False, "shown": SHOWN, "lines": lines}
    write_json(_file(), news)
    return news


def seen() -> None:
    """It stays as it was told last, to be looked up."""
    if kept := read_json(_file()):
        write_json(_file(), {**kept, "seen": True})
