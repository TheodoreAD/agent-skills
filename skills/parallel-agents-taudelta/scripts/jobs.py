"""One line for each job that ended, and what the lines say together.

`sessions.py` calls this: `line` when it closes a record, `page` for `review`. Nothing here reads anything but
what it is given, and the file of lines it is told to use.
"""

import json
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any

ENOUGH_JOBS = 5  # fewer of a sort says nothing about it
SHOWN = 5


def seconds(stamp: object) -> float | None:
    try:
        return datetime.fromisoformat(str(stamp)).timestamp()
    except ValueError:
        return None


def measure(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """What a transcript says of a job: its reports, what came back to it, and what it waited on the user for."""
    found: dict[str, Any] = {
        "started": None,
        "reported": None,
        "sent": 0,
        "received": 0,
        "sent_back": 0,
        "approvals": 0,
        "waited_user": 0.0,
    }
    asked: dict[str, float] = {}
    typed = 0
    for row in rows:
        stamp = row.get("timestamp")
        found["started"] = found["started"] or stamp
        queued = row.get("attachment") or {}
        kind = (row.get("origin") or queued.get("origin") or {}).get("kind")
        if kind == "peer":
            found["received"] += 1
            found["sent_back"] += bool(found["reported"])
        typed += kind == "human"
        content = (row.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block.get("name") == "SendMessage":
                found["sent"] += 1
                found["reported"] = found["reported"] or stamp
            if block.get("type") == "tool_use" and block.get("name") == "AskUserQuestion":
                asked[str(block.get("id"))] = seconds(stamp) or 0.0
            since = asked.pop(str(block.get("tool_use_id")), None) if block.get("type") == "tool_result" else None
            if since and (answered := seconds(stamp)):
                found["approvals"] += 1
                found["waited_user"] += answered - since
    found["approvals"] += max(typed - 1, 0)  # the first words are the task
    return found


def line(
    record: dict[str, Any],
    rows: Iterable[dict[str, Any]],
    questions: Iterable[dict[str, Any]],
    cost: float | None,
    filled: bool,
) -> dict[str, Any]:
    """Everything about one job, enough to judge it after its transcript is gone."""
    seen = measure(rows)
    closed = seconds(record.get("closed"))
    for one in questions:
        asked, settled = seconds(one.get("started")), seconds(one.get("settled"))
        if asked and (settled or closed):
            seen["waited_user"] += (settled or closed or asked) - asked
            seen["approvals"] += bool(settled)
    rest = record.get("resting") or {}
    waited = float(record.get("waited") or 0)
    if rest.get("since") and closed:
        waited += max(closed - rest["since"], 0)
    merged = record.get("merged_at") or (rest.get("merged") and closed)
    reported = seconds(seen["reported"])
    return {
        "session": record["session"],
        "name": record["name"],
        "repo": Path(record["folder"]).name,
        "folder": record["folder"],
        "at": "counter" if record.get("counter") else "worktree" if record.get("worktree") else "main folder",
        "kind": record.get("kind"),
        "model": record.get("model"),
        "effort": record.get("effort"),
        "ordered_by": record.get("driver_name") or (record.get("driver") and str(record["driver"])[:8]) or "user",
        "ordered": record.get("started"),
        "started": seen["started"],
        "reported": seen["reported"],
        "merged": merged or None,
        "closed": record.get("closed"),
        "sent_back": seen["sent_back"],
        "relays": seen["sent"] + seen["received"],
        "approvals": seen["approvals"],
        "technical": record.get("technical"),
        "waited": {
            "user": round(seen["waited_user"]),
            "another session": round(waited),
            "merge": round(max(merged - reported, 0)) if merged and reported else 0,
            "place": round(float(record.get("waited_place") or 0)),
        },
        "cost": cost,
        "verdict": record.get("verdict"),
        "filled": filled,
    }


def read(path: Path) -> list[dict[str, Any]]:
    """The newest line of each job. A job that was reopened and closed again has two."""
    found: dict[str, dict[str, Any]] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    for one in text.splitlines():
        try:
            row = json.loads(one)
        except ValueError:
            continue
        found[row["session"]] = row
    return list(found.values())


def keep(path: Path, row: dict[str, Any]) -> None:
    """Appends, and never rewrites."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as lines:
        lines.write(json.dumps(row, ensure_ascii=False) + "\n")


def hours(amount: float) -> str:
    return f"{amount / 3600:.1f} h" if amount >= 3600 else f"{amount / 60:.0f} min"


def ran(row: dict[str, Any]) -> float | None:
    start, end = seconds(row.get("ordered")), seconds(row.get("closed"))
    return end - start if start and end else None


def middle(values: Iterable[float | None]) -> float | None:
    known = [value for value in values if value is not None]
    return median(known) if known else None


def slowest(rows: list[dict[str, Any]]) -> list[str]:
    waits = [(amount, whom, row) for row in rows for whom, amount in (row.get("waited") or {}).items() if amount]
    out = [
        f"  {hours(amount)} for {whom}: {row['name']} ({row['repo']})"
        for amount, whom, row in sorted(waits, key=lambda w: -w[0])[:SHOWN]
    ]
    return ["Slowest waits:", *(out or ["  none on record"])]


def by_kind(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row.get("verdict"):
            found.setdefault(row.get("kind") or "no kind", []).append(row)
    return found


def count(rows: list[dict[str, Any]], verdict: str) -> int:
    return sum(row["verdict"] == verdict for row in rows)


def kinds(rows: list[dict[str, Any]]) -> list[str]:
    out = [
        f"  {kind}: {len(some)} judged, {count(some, 'fell-short')} fell short,"
        f" {count(some, 'more-than-needed')} more than needed"
        for kind, some in sorted(by_kind(rows).items())
    ]
    return ["Kinds of work:", *(out or ["  none judged"])]


def places(rows: list[dict[str, Any]]) -> list[str]:
    out = []
    for at in ("counter", "worktree", "main folder"):
        if some := [row for row in rows if row["at"] == at]:
            took, cost = middle(map(ran, some)), middle(row.get("cost") for row in some)
            said = f"  {'keeper' if at == 'counter' else at}: {len(some)} jobs"
            said += f", half under {hours(took)}" if took is not None else ""
            said += f", middle cost ${cost:.2f}" if cost is not None else ""
            out.append(f"{said}, {sum(row['approvals'] for row in some)} answers of the user's")
    return ["Keepers against worktrees:", *out]


def proposals(rows: list[dict[str, Any]], behind: dict[str, int]) -> list[str]:
    """At most three, each with its numbers. A verdict moves a kind by the rule agreed; the rest is the user's."""
    found: list[tuple[float, str]] = []
    for kind, some in by_kind(rows).items():
        if len(some) < ENOUGH_JOBS:
            continue
        for verdict, share, way in (("fell-short", 0.3, "up"), ("more-than-needed", 0.5, "down")):
            if (part := count(some, verdict) / len(some)) >= share:
                said = f"move {kind} one choice {way}: {count(some, verdict)} of {len(some)} {verdict} (agreed rule)"
                found.append((part, said))
    technical = sum(row.get("technical") or 0 for row in rows)
    if technical >= 3:
        found.append(
            (1.0, f"ask fewer technicalities: {technical} answers of the user's decided nothing (ask the user)")
        )
    for repo, commits in behind.items():
        if commits >= 10:
            found.append((commits / 100, f"give {repo} a keeper: its main folder is {commits} behind (ask the user)"))
    out = [f"  {said}" for _, said in sorted(found, key=lambda f: -f[0])[:3]]
    if not out:
        judged = sum(len(some) for some in by_kind(rows).values())
        out = [f"  none: {judged} judged jobs, too few to say anything" if judged < ENOUGH_JOBS else "  none"]
    return ["Proposals:", *out]


def page(rows: list[dict[str, Any]], since: str, behind_of: Callable[[str], int | None]) -> str:
    """The review of every job ordered since a date, on one page."""
    rows = [row for row in rows if str(row.get("ordered") or "") >= since]
    filled = sum(bool(row.get("filled")) for row in rows)
    head = f"{len(rows)} jobs since {since}" + (f", {filled} of them filled in from older records" if filled else "")
    behind = {}
    for folder in sorted({row["folder"] for row in rows}):
        if commits := behind_of(folder):
            behind[Path(folder).name] = commits
    technical = sum(row.get("technical") or 0 for row in rows)
    unjudged = sum(bool(row["approvals"]) and row.get("technical") is None for row in rows)
    return "\n".join(
        [
            head,
            *slowest(rows),
            *kinds(rows),
            f"Technicalities asked of the user: {technical} ({unjudged} jobs with answers, not judged)",
            "Main folders behind what was last fetched: "
            + (", ".join(f"{repo} {commits}" for repo, commits in behind.items()) or "none"),
            *places(rows),
            *proposals(rows, behind),
        ]
    )
