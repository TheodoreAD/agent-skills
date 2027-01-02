"""Finished plans, so that the person can see what was cleared away and have one opened again.

A plan counts for some days after it ended: one with a final status that is still in its folder, and one that
was retired, which is a file that git has deleted. Both are read from the checkout and from a default branch
that is ahead of it. Nothing here writes but `reopen`, which a session runs on the person's word.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date, timedelta
from pathlib import Path

import desk_branch

import plans

DAYS = 14
ID = "p-"  # how the id of a finished plan begins
ENDED = ("landed", "abandoned", "superseded")
RETIRED = "retired"
REOPENED = "in-progress"  # where git tells of no status before the final one
PLAN_RE = re.compile(r"^(\d{4}-\d\d-\d\d)-(.+)\.md$")


def id_of(name: str) -> str:
    return ID + hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]


def _status(text: str) -> str:
    return plans.parse_frontmatter(text).get("status") or ""


def _title(name: str, text: str = "") -> str:
    heading = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), "")
    found = PLAN_RE.match(name)
    return heading or (found[2] if found else name).replace("-", " ").capitalize()


def _there(folder: Path) -> tuple[Path, str] | None:
    """The repo that holds `folder`, and the folder's path in it."""
    up = next((one for one in (folder, *folder.parents) if one.is_dir()), None)
    root = plans.repo_root_of(up) if up else None
    return (root, folder.resolve().relative_to(root.resolve()).as_posix()) if root else None


def finished(folder: Path, today: str) -> list[dict[str, str]]:
    """The plans of `folder` that ended in the last days, the newest first."""
    there = _there(folder)
    if there is None:
        return []
    root, rel = there
    since = (date.fromisoformat(today) - timedelta(days=DAYS)).isoformat()
    found: dict[str, dict[str, str]] = {}
    newer = desk_branch.newer(root)
    paths = {
        path.name: path for place in (folder, newer / rel if newer else None) if place for path in place.glob("*.md")
    }
    for name, path in paths.items():
        if not PLAN_RE.match(name):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        front = plans.parse_frontmatter(text)
        status, day = front.get("status") or "", front.get("updated") or ""
        if status.startswith(ENDED) and day >= since:
            found[name] = {"name": name, "title": _title(name, text), "how": status, "day": day}
    ahead = desk_branch.ahead_refs(root)
    for ref in ("HEAD", *ahead):
        log = ["log", ref, f"--since={since}T00:00:00", "--diff-filter=D", "-M", "--name-only", "--format=@%cs"]
        day = ""
        for line in (plans.git([*log, "--", rel], root) or "").splitlines():
            if line.startswith("@"):
                day = line[1:]
                continue
            name = line.rsplit("/", 1)[-1]
            if not PLAN_RE.match(name) or name in found or line != f"{rel}/{name}":
                continue
            # Put back since, here or there.
            back = (
                (folder / name).is_file()
                if ref == "HEAD"
                else plans.git(["cat-file", "-e", f"{ref}:{line}"], root) is not None
            )
            if not back:
                found[name] = {"name": name, "title": _title(name), "how": RETIRED, "day": day}
    listed = [{"id": id_of(name), **one} for name, one in found.items()]
    return sorted(listed, key=lambda one: (one["day"], one["name"]), reverse=True)


def _before_it_ended(root: Path, ref: str, path: str) -> str:
    for at in (plans.git(["log", "--format=%H", ref, "--", path], root) or "").split():
        status = _status(plans.git(["show", f"{at}:{path}"], root) or "")
        if status and not status.startswith(ENDED):
            return status
    return REOPENED


def reopen(folder: Path, name: str, today: str) -> tuple[Path, str]:
    """Gives a finished plan its status from before, and restores the file where it was retired. Returns the
    file and the status."""
    there = _there(folder)
    if there is None or not PLAN_RE.match(name):
        raise plans.PlanError(f"no plan {name!r} in {folder}")
    root, rel = there
    path, file = f"{rel}/{name}", folder / name
    if not file.is_file():
        gone = plans.git(["log", "-1", "--diff-filter=D", "--format=%H", "HEAD", "--", path], root)
        at = (gone or "").strip()
        if not at:
            raise plans.PlanError(f"{path} is not deleted in this checkout: bring it up to date, then try again")
        text = plans.git(["show", f"{at}^:{path}"], root)
        if text is None:
            raise plans.PlanError(f"git cannot give {path} as it was before {at}")
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"{text.rstrip()}\n", encoding="utf-8", newline="\n")
    text = file.read_text(encoding="utf-8")
    status = _status(text)
    if status.startswith(ENDED):
        status = _before_it_ended(root, "HEAD", path)
        file.write_text(
            plans.rewrite_frontmatter(text, {"status": status, "updated": today}), encoding="utf-8", newline="\n"
        )
    return file, status
