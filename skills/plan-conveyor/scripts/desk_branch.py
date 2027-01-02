"""What the default branch has and the main checkout has not had: written in a worktree, pushed and removed,
while nobody has brought the main checkout up to date. Without this it leaves the page until somebody does.

The files are copied into the cache, each under its own path, and read there like a checkout's. Nothing is
written into a repo, and nothing here is the only copy of anything.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import plans

SUFFIXES = (".md", ".txt", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")
MOST = 5_000_000  # bytes in one file


def cache_home() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "plan-conveyor" / "branch"


def ahead_refs(root: Path) -> list[str]:
    """The default branch, the remote's and the local one, each only while it holds what the checkout has not:
    what the checkout has already had and no longer has was dropped there on purpose."""
    head = plans.git(["symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"], root)
    names = [head.strip().removeprefix("origin/")] if head else ["main", "master"]
    refs = (f"{prefix}/{name}" for prefix in ("refs/remotes/origin", "refs/heads") for name in names)
    return [
        ref
        for ref in refs
        if plans.git(["rev-parse", "--verify", "--quiet", ref], root) is not None
        and plans.git(["merge-base", "--is-ancestor", ref, "HEAD"], root) is None
    ]


def newer(root: Path) -> Path | None:
    """A folder that holds, under their paths from `root`, the files that a default branch has added or changed
    and `root` has as they were before, or not at all. None where there are none. `root` may be a folder of
    its repo."""
    found: Path | None = None
    for ref in ahead_refs(root):
        base = (plans.git(["merge-base", "HEAD", ref], root) or "").strip()
        at = (plans.git(["rev-parse", ref], root) or "").strip()
        if not base or not at:
            continue
        diff = ["diff", "--name-only", "--no-renames", "--diff-filter=AM", "--relative", "-z", base, ref]
        names = (plans.git(diff, root) or "").split("\0")
        own = hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:8]
        # One folder for both refs, by what they point at: the first that has a file gives it.
        folder = found or cache_home() / own / at[:12]
        for name in filter(None, (name.strip("\n") for name in names)):
            if not name.lower().endswith(SUFFIXES) or not _news(root, base, name):
                continue
            if (folder / name).is_file() or _copy(root, f"{at}:./{name}", folder / name):
                found = folder
    return found


def _news(root: Path, base: str, name: str) -> bool:
    """Whether the checkout still has `name` as both had it, or never had it."""
    if (root / name).is_file():
        return plans.git(["diff", "--quiet", base, "--", name], root) is not None
    return plans.git(["cat-file", "-e", f"{base}:./{name}"], root) is None


def _copy(root: Path, what: str, target: Path) -> bool:
    flags = 0x08000000 if sys.platform == "win32" else 0  # no window
    try:
        shown = subprocess.run(
            ["git", "show", what], cwd=root, capture_output=True, timeout=20, check=False, creationflags=flags
        )
        if shown.returncode or len(shown.stdout) > MOST:
            return False
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        part = target.with_name(f"{target.name}.{os.getpid()}.part")
        part.write_bytes(shown.stdout)
        part.replace(target)
    except (OSError, subprocess.TimeoutExpired):
        return target.is_file()
    return True
