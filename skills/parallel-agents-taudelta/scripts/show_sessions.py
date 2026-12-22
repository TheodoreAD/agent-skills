"""Show Claude Code's background sessions as tabs in the Herdr desktop app.

    show_sessions.py              # every running background session that has no tab yet
    show_sessions.py 3b930860     # only these, by the id `claude --bg` printed
    show_sessions.py --dry-run    # say what would be opened, open nothing

A session started with `claude --bg` has no terminal, so Herdr's lists cannot show it. This opens one
tab per session, running `claude attach <id>`, in the space of the repository the session works in, or
in a new space when no space has that folder. The person's view does not move. The tab only watches:
closing it leaves the session running. Running this again opens nothing twice.

Reads `claude agents`, `herdr-app ls`, `hc ls` and `hc get`; opens tabs through `herdr-app do`; writes no
file. Stdlib only.

Exit codes: 0 every session asked for has a tab, 1 a tab could not be opened or an id is not a running
background session, 2 argparse usage, 3 Claude Code or Herdr could not be asked (not installed, or no
open window).
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

Runner = Callable[[Sequence[str]], str]

ATTACH = re.compile(r"\battach\b['\"\s]+([0-9a-f]{6,})")


class Unavailable(Exception):
    """A program this script asks is missing, or did not answer."""


def run(command: Sequence[str]) -> str:
    program = shutil.which(command[0])
    if program is None:
        raise Unavailable(f"{command[0]} is not installed")
    try:
        done = subprocess.run(
            [program, *command[1:]],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise Unavailable(f"{command[0]} did not answer in 30 seconds") from error
    if done.returncode != 0:
        said = (done.stderr.strip() or done.stdout.strip() or "no message").splitlines()
        raise Unavailable(f"{' '.join(command[:3])}: {' '.join(said)}")
    return done.stdout


def ask(runner: Runner, *command: str) -> Any:
    try:
        return json.loads(runner(command))
    except json.JSONDecodeError as error:
        raise Unavailable(f"{' '.join(command[:3])} did not print JSON") from error


def running_background(sessions: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """A finished session keeps its row and loses its pid; there is nothing left to watch in it."""
    return [s for s in sessions if s.get("kind") == "background" and s.get("pid") and s.get("id")]


def watched(argvs: Iterable[Sequence[str]]) -> set[str]:
    """The session ids some live terminal is already attached to."""
    return {found for argv in argvs for found in ATTACH.findall(" ".join(argv))}


def parts(folder: str) -> tuple[str, ...]:
    """Compared case-insensitively with either slash: Herdr and Claude spell one Windows path both ways."""
    return tuple(p for p in folder.replace("\\", "/").casefold().split("/") if p)


def space_for(cwd: str, spaces: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    """The space of the deepest folder holding cwd. A session's worktree sits inside its repository.

    A space on another machine is skipped: the same path there is a different folder.
    """
    here = parts(cwd)
    holding = [
        s
        for s in spaces
        if not s.get("machine") and (folder := parts(s.get("folder") or "")) and here[: len(folder)] == folder
    ]
    return max(holding, key=lambda s: len(parts(s["folder"])), default=None)


def repository(cwd: str) -> str:
    """The checkout a session's worktree belongs to; any other folder is itself."""
    return re.split(r"[\\/]\.claude[\\/]worktrees[\\/]", cwd, maxsplit=1)[0]


def open_command(session: dict[str, Any], space: dict[str, Any] | None) -> list[str]:
    name = session.get("name") or session["id"]
    argv = json.dumps(["claude", "attach", session["id"]])
    if space is not None:
        where = ["tab.new", "--space", space["id"], "--name", name, "--folder", space["folder"]]
    else:
        folder = repository(session["cwd"])
        where = ["space.new", "--name", Path(folder).name, "--folder", folder, "--tab", name]
    return ["herdr-app", "do", *where, "--argv", argv, "--focus", "false"]


def show(ids: Sequence[str], dry_run: bool, runner: Runner = run) -> int:
    sessions = running_background(ask(runner, "claude", "agents", "--json", "--all"))
    failed = False
    if ids:
        for missing in sorted(set(ids) - {s["id"] for s in sessions}):
            print(f"not running in the background: {missing}")
            failed = True
        sessions = [s for s in sessions if s["id"] in ids]
    if not sessions:
        print("no background session to show")
        return int(failed)

    terminals = ask(runner, "hc", "ls", "--json")["terminals"]
    seen = watched(ask(runner, "hc", "get", t["address"], "--json").get("argv") or [] for t in terminals)
    for session in sessions:
        label = f"{session.get('name') or 'unnamed'} ({session['id']})"
        if session["id"] in seen:
            print(f"already shown: {label}")
            continue
        # Read again for every tab, so a second session finds the space the first one opened.
        space = space_for(session["cwd"], ask(runner, "herdr-app", "ls")["spaces"])
        place = f"space {space.get('name') or space['folder']}" if space else "a new space"
        if dry_run:
            print(f"would show: {label} in {place}")
            continue
        try:
            runner(open_command(session, space))
        except Unavailable as error:
            print(f"not shown: {label}: {error}")
            failed = True
        else:
            print(f"shown: {label} in {place}")
    return int(failed)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ids", nargs="*", metavar="ID", help="session ids (default: every running background session)")
    parser.add_argument("--dry-run", action="store_true", help="print what would be opened, open nothing")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return show(args.ids, args.dry_run)
    except Unavailable as error:
        print(f"cannot show sessions in Herdr: {error}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
