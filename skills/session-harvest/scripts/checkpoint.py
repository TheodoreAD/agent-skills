"""Which plans has the work since their last edit made untrue? Read-only, a few seconds, no transcript.

    python3 checkpoint.py                  # every open plan of this repo
    python3 checkpoint.py --since <ref>    # only what the commits after <ref> did
    python3 checkpoint.py --json

Every reason but the first is an event later than the plan's own last edit, so correcting a plan
silences it. A check on the text alone ("names a file that does not exist") goes on firing on a
correct plan that mentions its history, and is not made here.

Reads the repo's git log and the plan files. Plans are found by `plan-conveyor`'s `plans.py where`
when that skill is installed beside this one, else in the repo's `plans/`.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# plan-conveyor's words. A status outside them is invisible to every listing that groups by status.
STATUS_RE = re.compile(r"(?:idea|planned|in-progress|landed|abandoned|blocked on \S.*|superseded by \S.*)")
CLOSED = ("landed", "abandoned", "superseded")
PLAN_NAME_RE = re.compile(r"\d{4}-\d{2}-\d{2}-[\w.-]+?\.md")
PATH_RE = re.compile(r"[\w.-]+(?:/[\w.-]+)+")
MERGE_RE = re.compile(r"^Merge (?:remote-tracking )?branch '([^']+)'")
SHOWN = 4  # events named per reason; the rest are a count
SHORTEST_BRANCH = 8  # `main` or `dev` in a sentence is no reference to a branch


@dataclass(frozen=True)
class Commit:
    sha: str
    when: int
    message: str
    files: tuple[tuple[str, str], ...]  # (git's status letter, path)


@dataclass(frozen=True)
class Plan:
    path: Path
    text: str
    edited: int | None  # when it was last committed; None while it is uncommitted or edited


@dataclass
class Finding:
    plan: str
    status: str
    reasons: dict[str, list[str]] = field(default_factory=dict)


def frontmatter_status(text: str) -> str:
    head = text.split("---", 2)
    if len(head) < 3 or head[0].strip():
        return ""
    found = re.search(r"^status:[ \t]*(.*)$", head[1], re.MULTILINE)
    return found[1].strip().strip("\"'") if found else ""


def is_closed(status: str) -> bool:
    return status.startswith(CLOSED)


def _names_branch(text: str, branch: str) -> bool:
    return any(len(name) >= SHORTEST_BRANCH and name in text for name in {branch, branch.removeprefix("worktree-")})


def find(plans: Iterable[Plan], commits: Sequence[Commit]) -> list[Finding]:
    """The open plans that disagree with `commits`, most reasons first."""
    changed: dict[str, Commit] = {}  # the newest commit touching each path
    gone: set[str] = set()
    named: dict[str, list[Commit]] = {}
    merged: list[tuple[str, Commit]] = []
    for commit in sorted(commits, key=lambda c: -c.when):
        touched = {Path(path).name for _, path in commit.files}
        for letter, path in commit.files:
            if path not in changed and letter == "D":
                gone.add(path)
            changed.setdefault(path, commit)
        for name in set(PLAN_NAME_RE.findall(commit.message)) - touched:
            named.setdefault(name, []).append(commit)
        if merge := MERGE_RE.match(commit.message):
            merged.append((merge[1], commit))

    found: list[Finding] = []
    for plan in plans:
        status = frontmatter_status(plan.text)
        finding = Finding(plan.path.name, status)
        if not STATUS_RE.fullmatch(status):
            finding.reasons["status is not one of plan-conveyor's words"] = [status or "(none)"]
        if plan.edited is not None and not is_closed(status):
            since = plan.edited
            cited = {path.rstrip(".") for path in PATH_RE.findall(plan.text)}  # one may end a sentence
            events = {p: c for p in cited if (c := changed.get(p)) and c.when > since}
            events = {p: c for p, c in events.items() if not p.endswith(".md")}  # prose moves without the work moving
            reasons = {
                "a file it names was removed since": [f"{p} ({c.sha})" for p, c in events.items() if p in gone],
                "a file it names changed since": [f"{p} ({c.sha})" for p, c in events.items() if p not in gone],
                "a commit named it and left it alone": [
                    f"{c.sha} {c.message.splitlines()[0]}" for c in named.get(plan.path.name, ()) if c.when > since
                ],
                "a branch it names was merged since": [
                    f"{branch} ({c.sha})" for branch, c in merged if c.when > since and _names_branch(plan.text, branch)
                ],
            }
            finding.reasons |= {why: sorted(rows) for why, rows in reasons.items() if rows}
        if finding.reasons:
            found.append(finding)
    return sorted(found, key=lambda f: (-len(f.reasons), f.plan))


# --- git and the plan files ---------------------------------------------------------------------


class CheckpointError(Exception):
    """The answer could not be worked out, said rather than printed as an empty list."""


def git(repo: Path, *args: str) -> str:
    ran = subprocess.run(
        ["git", "-C", str(repo), "-c", "core.quotepath=off", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if ran.returncode:
        raise CheckpointError(f"git {args[0]} in {repo}: {ran.stderr.strip() or f'exit {ran.returncode}'}")
    return ran.stdout


def read_commits(repo: Path, since_ref: str | None, not_before: int | None) -> list[Commit]:
    window = [f"{since_ref}..HEAD"] if since_ref else ["HEAD"]
    if not_before is not None:
        window.append(f"--since={not_before}")
    log = git(repo, "log", *window, "--no-renames", "--name-status", "--format=%x01%h%x02%ct%x02%B%x02")
    found: list[Commit] = []
    for block in log.split("\x01")[1:]:
        sha, when, message, files = block.split("\x02", 3)
        rows = (line.split("\t", 1) for line in files.splitlines() if "\t" in line)
        found.append(Commit(sha, int(when), message.strip(), tuple((letter, path) for letter, path in rows)))
    return found


def plan_dirs(repo: Path) -> list[Path]:
    """Where this repo keeps its plans, asked of plan-conveyor: a repo routed to the plans store has
    no `plans/` of its own."""
    found = [repo / "plans"]
    plans_py = Path(__file__).resolve().parents[2] / "plan-conveyor" / "scripts" / "plans.py"
    if plans_py.is_file():
        argv = [sys.executable, str(plans_py), "where", "--path", str(repo), "--json"]
        ran = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        try:
            answer: Any = json.loads(ran.stdout or "{}")
            found += [Path(value) for value in answer["read_dirs"].values()]
        except (json.JSONDecodeError, AttributeError, KeyError, TypeError):
            pass  # an unrouted repo has no answer: its `plans/` alone
    return list({path.resolve(): path for path in found if path.is_dir()}.values())


def read_plans(directory: Path) -> list[Plan]:
    """The plans of one directory, each with the time of its last commit in the repo that holds it."""
    top = Path(git(directory, "rev-parse", "--show-toplevel").strip())
    log = git(directory, "log", "--format=%x01%ct", "--name-only", "--", ".")
    edited: dict[str, int] = {}
    for block in log.split("\x01")[1:]:
        when, *paths = block.splitlines()
        for path in filter(None, paths):
            edited.setdefault(path, int(when))
    dirty = {line[3:].strip('"') for line in git(directory, "status", "--porcelain", "--", ".").splitlines()}
    found: list[Plan] = []
    for path in sorted(directory.glob("*.md")):
        if not PLAN_NAME_RE.fullmatch(path.name):
            continue
        rel = path.resolve().relative_to(top.resolve()).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        found.append(Plan(path, text, None if rel in dirty else edited.get(rel)))
    return found


def ready_to_retire(repo: Path, plans: Iterable[Plan]) -> list[str]:
    """Closed plans whose closing is on the remote. plan-conveyor's gate is `pushed`, so an
    unpushed one is not named, and neither is any without an upstream to ask."""
    try:
        ahead = set(git(repo, "log", "@{upstream}..HEAD", "--format=", "--name-only").splitlines())
    except CheckpointError:
        return []
    held = {Path(path).name for path in ahead}
    return [
        p.path.name
        for p in plans
        if p.edited is not None and is_closed(frontmatter_status(p.text)) and p.path.name not in held
    ]


# --- the report ---------------------------------------------------------------------------------


def report(payload: Mapping[str, object], findings: Sequence[Finding], retire: Sequence[str]) -> None:
    print(f"{len(findings)} of {payload['plans']} plans to look at, against {payload['commits']} commits")
    for finding in findings:
        print(f"\n{finding.plan}  [{finding.status[:60]}]")
        for why, rows in finding.reasons.items():
            more = f", +{len(rows) - SHOWN} more" if len(rows) > SHOWN else ""
            print(f"  {why}: {', '.join(rows[:SHOWN])}{more}")
    if findings:
        print(
            "\nEach is a question: is the plan still true? Correct it, or set `updated:` to today when it is.\n"
            "Not seen here: work that moved to another plan, and a question that has been answered."
        )
    if retire:
        print(f"\nclosed and pushed, ready to retire ({len(retire)}): {', '.join(retire)}")


def run(repo: Path, since_ref: str | None) -> tuple[dict[str, object], list[Finding], list[str]]:
    top = Path(git(repo, "rev-parse", "--show-toplevel").strip())
    plans = [plan for directory in plan_dirs(top) for plan in read_plans(directory)]
    edits = [plan.edited for plan in plans if plan.edited is not None]
    commits = read_commits(top, since_ref, min(edits, default=None))
    findings, retire = find(plans, commits), ready_to_retire(top, plans)
    payload: dict[str, object] = {
        "repo": str(top),
        "plans": len(plans),
        "commits": len(commits),
        "findings": [vars(finding) for finding in findings],
        "ready_to_retire": retire,
    }
    return payload, findings, retire


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", type=Path, default=Path(), help="a path inside the repo (default: here)")
    parser.add_argument("--since", metavar="REF", help="only events in the commits after this one")
    parser.add_argument("--json", action="store_true", help="machine-readable, every row")
    args = parser.parse_args(argv)
    try:
        payload, findings, retire = run(args.repo, args.since)
    except CheckpointError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(payload, indent=1))
    else:
        report(payload, findings, retire)
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):  # a Windows pipe defaults to the console's code page
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
