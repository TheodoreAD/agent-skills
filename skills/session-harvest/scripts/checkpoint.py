"""After a batch of work: the plans that later commits speak against, and finished agents' worktrees away.

    python3 checkpoint.py --since <commit>    # after a batch
    python3 checkpoint.py                     # everything since each plan's last edit
    python3 checkpoint.py --all               # also plans that only name a file that changed
    python3 checkpoint.py --keep              # read only: remove no worktree

The plan list is `plans.py check` of plan-conveyor, called here with the same options. What this script adds is
`leftovers.py` beside it: it removes this repo's worktrees that are provably of no use, and the last line says
how many went and how many it kept. Without plan-conveyor it says that there is no plan list.
"""

from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

# A standalone script importing its sibling by bare name: Python puts the script's folder on the path.
import leftovers  # pyrefly: ignore[missing-import]

PLANS_PY = Path(__file__).resolve().parents[2] / "plan-conveyor" / "scripts" / "plans.py"
NO_LIST = "no plan list: plan-conveyor is not installed beside this skill, so nothing was checked"


def plan_list(repo: Path, options: Sequence[str]) -> tuple[int, str]:
    """What `plans.py check` answered, as it printed it."""
    if not PLANS_PY.is_file():
        return 1, NO_LIST
    argv = [sys.executable, str(PLANS_PY), "check", "--path", str(repo), *options]
    ran = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return ran.returncode, (ran.stdout if ran.returncode == 0 else ran.stderr or ran.stdout).strip()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", type=Path, default=Path(), help="a path inside the repo (default: here)")
    parser.add_argument("--since", metavar="COMMIT", help="only what the commits after this one did")
    parser.add_argument("--all", action="store_true", help="also plans that only name a file that changed")
    parser.add_argument("--keep", action="store_true", help="remove no worktree")
    parser.add_argument("--json", action="store_true", help="machine-readable, every row")
    args = parser.parse_args(argv)
    options = [*(["--since", args.since] if args.since else []), *(["--all"] if args.all else [])]
    code, said = plan_list(args.repo, [*options, *(["--json"] if args.json else [])])
    # A list that failed (no repo, an unknown commit) stops here; a missing plan-conveyor does not.
    if code and said != NO_LIST:
        print(said, file=sys.stderr)
        return code
    cleaned = "" if args.keep else leftovers.clean_up(args.repo)
    if args.json:
        listed: dict[str, Any] = json.loads(said) if code == 0 else {"error": said}
        print(json.dumps({**listed, "cleaned": cleaned}, indent=1))
        return code
    print(said, file=sys.stderr if code else sys.stdout)
    if code == 0:
        print("\n(the list is `plans.py check` of plan-conveyor; this script only adds the cleaning up)")
    if cleaned:
        print(f"\n{cleaned}")
    return code


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):  # a Windows pipe defaults to the console's code page
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
