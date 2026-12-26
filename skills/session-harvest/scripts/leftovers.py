"""What did agents leave behind here: worktrees that are done with, folders git has forgotten, processes?

    python3 leftovers.py                   # this repo: what would be removed, and what is kept and why
    python3 leftovers.py --apply           # remove it, and say so
    python3 leftovers.py --clean-up        # the same in one line, for another program to call
    python3 leftovers.py --repo <path>     # another one; may be given more than once
    python3 leftovers.py --all             # every repo under plan-conveyor's projects root
    python3 leftovers.py --who <folder>    # the processes that use a folder, one a line
    python3 leftovers.py --json

Three answers, and a thing gets the first only when every proof holds. What cannot be found out counts
against removing it.

    useless   merged (squashed too), clean, unlocked, nobody's, untouched for a day, and ignored files only where the
              repo says they can be made again
    waits     somebody is at work in it, or was within a day: it settles itself
    named     something speaks against it, said in one line with the command that settles it

Only what lies under the main checkout's `.claude/worktrees` is looked at; other worktrees are counted.
What can be made again is `BUILT_IN` plus the lines of `.worktree-rebuildable` at the root of the
default branch: a folder's name, or a path from the root, `*` allowed, `#` for a comment. An ignored file
that the main checkout holds byte for byte at the same path is a copy, and no reason to keep a worktree.

--apply judges each thing once more, renames its folder, deletes that without following a link, and
drops git's record and the branch, if that is merged and named `worktree-*`. A folder that Windows does
not let it rename is in use and stays whole. Every removal is written to
~/.local/state/session-harvest/leftovers.jsonl ($XDG_STATE_HOME honoured) before it happens, with the
commit, so `git branch <name> <head>` brings a branch back.

A process is only ever named: a python, node, bun, uv or headless browser whose parent is gone and which a
session started that has ended, by the session id in its environment. That says whose it was and not that
nobody uses it. The whole machine is looked at, whatever the repo.

Reads git, `claude agents --json`, the records of Claude Code's subagents and the process table; skips
the repos under a client's root with --all.
"""

from __future__ import annotations

import argparse
import ctypes
import filecmp
import fnmatch
import hashlib
import io
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path
from typing import Any, NamedTuple

# A standalone script importing its sibling by bare name: Python puts the script's folder on the path.
import harvest  # pyrefly: ignore[missing-import]

WINDOWS = os.name == "nt"
DAY = 24 * 3600
PLACE = ".claude/worktrees"
REBUILDABLE_FILE = ".worktree-rebuildable"
# Ignored folders that a setup command or a test run makes again. `sessions.py close` has the same list,
# and a test keeps the two equal.
BUILT_IN = frozenset(
    {
        ".venv",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".pyrefly_cache",
        ".hypothesis",
    }
)
UNDER_WAY = ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG")
USELESS, WAITS, NAMED, REMOVED = "useless", "waits", "named", "removed"
WORKERS = 6
MANY = 12  # from here on, starting processes to walk the folders costs less than it saves
SHOWN = 3
PATIENCE = 60  # seconds after which a flow starts no further removal and leaves the rest to the next run
FRESH = 10  # seconds a look at what runs is good for while things are being removed
# What agents start and leave: runtimes, and browsers without a window. A program of the user's is neither.
RUNTIME = re.compile(r"(python[\d.]*w?|node|bun|uvx?)(\.exe)?", re.IGNORECASE)
BROWSER = re.compile(
    r"(chrome|chromium|msedge|firefox|headless_shell|chrome-headless-shell)[\w-]*(\.exe)?", re.IGNORECASE
)
SESSION = "CLAUDE_CODE_SESSION_ID"
GOING = ".going-"  # what a folder is called while it is deleted


class LeftoversError(Exception):
    """A question that could not be answered, so nothing may be concluded from it."""


class Why(NamedTuple):
    text: str
    settle: str = ""  # the command that settles it


@dataclass
class Finding:
    repo: str
    path: str
    kind: str  # "worktree", "folder" or "process"
    verdict: str
    why: list[Why] = field(default_factory=list)
    size: int = 0
    head: str = ""
    branch: str = ""


# --- git -----------------------------------------------------------------------------------------


def git_ran(folder: Path, *args: str, stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    # A hook's or a caller's GIT_DIR would answer for another repository.
    clean = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    settings = ("-c", "core.longpaths=true", "-c", "core.fsmonitor=false", "-c", "core.quotepath=off")
    return subprocess.run(
        ["git", "--no-optional-locks", "-C", str(folder), *settings, *args],
        capture_output=True,
        input=stdin,
        stdin=subprocess.DEVNULL if stdin is None else None,
        env=clean,
        check=False,
    )


def git(folder: Path, *args: str, stdin: bytes | None = None) -> str:
    """What git printed. A warning is a failure too: it says that git did not see everything."""
    ran = git_ran(folder, *args, stdin=stdin)
    said = ran.stderr.decode("utf-8", "replace").strip()
    if ran.returncode or said:
        raise LeftoversError(f"git {args[0]}: {(said or f'exit {ran.returncode}').splitlines()[0]}")
    return ran.stdout.decode("utf-8", "surrogateescape")


def git_yes(folder: Path, *args: str) -> bool:
    ran = git_ran(folder, *args)
    if ran.returncode not in (0, 1):
        raise LeftoversError(f"git {args[0]}: {ran.stderr.decode('utf-8', 'replace').strip()}")
    return ran.returncode == 0


@dataclass(frozen=True)
class Tree:
    """One entry of `git worktree list`."""

    path: Path
    head: str
    branch: str  # "" when detached
    locked: str | None


def worktrees(folder: Path) -> list[Tree]:
    """The main checkout first, then the others."""
    found: list[Tree] = []
    for block in git(folder, "worktree", "list", "--porcelain", "-z").split("\0\0"):
        rows = [line.partition(" ") for line in block.split("\0") if line]
        said = {key: value for key, _, value in rows}
        if "worktree" in said:
            branch = said.get("branch", "").removeprefix("refs/heads/")
            found.append(Tree(Path(said["worktree"]), said.get("HEAD", ""), branch, said.get("locked")))
    return found


def default_refs(main: Path) -> list[str]:
    """The default branch as it is on the remote and here. Empty when nobody says which one it is."""
    said = git_ran(main, "symbolic-ref", "-q", "refs/remotes/origin/HEAD").stdout.decode().strip()
    for name in [said.removeprefix("refs/remotes/origin/")] if said else ["main", "master"]:
        refs = [f"refs/remotes/origin/{name}", f"refs/heads/{name}"]
        if known := [ref for ref in refs if git_yes(main, "show-ref", "--verify", "--quiet", ref)]:
            return known
    return []


def merged_into(main: Path, head: str, refs: Sequence[str]) -> str | None:
    return next((ref for ref in refs if git_yes(main, "merge-base", "--is-ancestor", head, ref)), None)


GITHUB = re.compile(r"(?:https://(?:[^/@]+@)?|(?:ssh://)?git@)([^/:]+)[/:]([^/]+/[^/]+?)(?:\.git)?/?")


def squashed_into(main: Path, head: str, refs: Sequence[str]) -> str | None:
    """The branch that holds what these commits changed, though not the commits: a squash merge makes one new one.
    `sessions.py` of parallel-agents-taudelta asks the same two questions, and a test keeps the answers equal."""
    for ref in refs:
        merged = git_ran(main, "merge-tree", "--write-tree", ref, head)
        if merged.returncode == 0 and merged.stdout.split() == [
            git(main, "rev-parse", f"{ref}^{{tree}}").strip().encode()
        ]:
            return ref
    return refs[0] if refs and merged_on_host(main, head) else None


def merged_on_host(main: Path, head: str) -> bool:
    """Whether a merged pull request ended with this very commit. Without `gh`, or on another host, no."""
    origin = GITHUB.fullmatch(git_ran(main, "remote", "get-url", "origin").stdout.decode("utf-8", "replace").strip())
    program = shutil.which("gh")
    if origin is None or program is None:
        return False
    # An SSH alias for a second account, as in github.com-work, is that host too.
    host = "github.com" if origin[1].startswith("github.com") else origin[1]
    command = [program, "api", "--hostname", host, f"repos/{origin[2]}/commits/{head}/pulls"]
    try:
        rows = json.loads(subprocess.run(command, capture_output=True, check=True, timeout=30).stdout)
        return any(row["merged_at"] and row["head"]["sha"] == head for row in rows)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return False


def merged_at(main: Path, head: str, ref: str) -> float:
    """When the default branch got this commit: the oldest step of its own line that has it."""
    after = set(git(main, "rev-list", "--ancestry-path", f"{head}..{ref}").split())
    line = git(main, "log", "--first-parent", "--format=%H %ct", f"{head}..{ref}").splitlines()
    steps = [row.split() for row in line]
    times = [int(when) for sha, when in steps if sha in after]
    return float(times[-1] if times else git(main, "show", "-s", "--format=%ct", head).strip())


def on_default_branch(main: Path, refs: Sequence[str], name: str) -> str:
    """A file as the default branch has it, not a checkout, so that no agent's unmerged edit decides what
    may go. "" when there is none."""
    for ref in refs:
        ran = git_ran(main, "show", f"{ref}:{name}")
        if ran.returncode == 0:
            return ran.stdout.decode("utf-8", "replace")
    return ""


def rebuildable(main: Path, refs: Sequence[str]) -> list[str]:
    """The names every repo has, and those this one adds."""
    lines = on_default_branch(main, refs, REBUILDABLE_FILE).splitlines()
    named = [line.split("#", 1)[0].strip().strip("/") for line in lines]
    # A line of wildcards alone would name everything, scratch included.
    return [*sorted(BUILT_IN), *(line for line in named if re.search(r"\w", line))]


# --- the files of one folder ---------------------------------------------------------------------


def long(path: Path) -> Path:
    """A path Windows takes at any length."""
    text = str(path.absolute())
    if not WINDOWS or text.startswith("\\\\?\\"):
        return path.absolute()
    return Path("\\\\?\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\\\?\\" + text)


def fold(path: Path | str) -> str:
    """One spelling per folder, for comparing."""
    text = os.path.realpath(path).removeprefix("\\\\?\\")
    return os.path.normcase(text).replace("\\", "/").rstrip("/")


def inside(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder + "/")


def can_be_made_again(rel: str, patterns: Iterable[str]) -> bool:
    parts = rel.split("/")
    for pattern in patterns:
        wanted = pattern.split("/")
        have = parts[-1:] if len(wanted) == 1 else parts
        if len(have) == len(wanted) and all(fnmatch.fnmatchcase(h, w) for h, w in zip(have, wanted, strict=True)):
            return True
    return False


def is_link(entry: os.stat_result) -> bool:
    """A symlink, a junction, or anything else on Windows that stands for something elsewhere."""
    return stat.S_ISLNK(entry.st_mode) or bool(getattr(entry, "st_reparse_tag", 0))


@dataclass
class Contents:
    size: int = 0
    newest: float = 0
    files: list[tuple[str, int]] = field(default_factory=list)  # without what can be made again
    again: set[str] = field(default_factory=set)  # the topmost folders and files that can be made again
    links: list[str] = field(default_factory=list)  # that lead out, and lie outside what can be made again
    unread: list[str] = field(default_factory=list)


def leads_out(link: Path, home: str) -> bool:
    try:
        target = str(link.readlink()).removeprefix("\\\\?\\")
    except (OSError, ValueError):  # Windows has more that stands for something else, such as a link made in WSL
        return True
    return not inside(fold(Path(str(link.parent).removeprefix("\\\\?\\")) / target), home)


class Entry(NamedTuple):
    path: Path
    name: str  # from the top of the folder, with slashes
    facts: os.stat_result
    elsewhere: bool  # on another disk, mounted here


def is_folder(entry: Entry) -> bool:
    return stat.S_ISDIR(entry.facts.st_mode) and not is_link(entry.facts)


def take_in(told: Contents, entry: Entry, home: str, patterns: Sequence[str]) -> bool:
    """Count one entry. Returns whether it can be made again."""
    made_again = can_be_made_again(entry.name, patterns)
    if made_again:
        told.again.add(entry.name)
    if entry.elsewhere or (is_link(entry.facts) and not made_again and leads_out(entry.path, home)):
        told.links.append(entry.name)
    elif not is_link(entry.facts) and not is_folder(entry):
        told.size += entry.facts.st_size
        if not made_again:
            told.files.append((entry.name, entry.facts.st_size))
    return made_again


def contents(folder: Path, patterns: Sequence[str], enough: Callable[[str], bool] | None = None) -> Contents:
    """Everything in a folder except its own `.git`. No link is followed.

    Ends early at a file for which `enough` says so. What can be made again is walked last, since it is
    most of a worktree and never such a file.
    """
    told, home, top = Contents(), fold(folder), long(folder)
    device = top.lstat().st_dev
    waiting: deque[tuple[Path, str, bool]] = deque([(top, "", False)])
    while waiting:
        at, rel, again = waiting.pop()
        try:
            with os.scandir(at) as listing:
                rows = [(row.name, row.stat(follow_symlinks=False)) for row in listing]
        except OSError:
            told.unread.append(rel or ".")
            continue
        told.newest = max(told.newest, *(facts.st_mtime for _, facts in rows), 0)
        for name, facts in rows:
            elsewhere = not WINDOWS and facts.st_dev != device
            if again and not elsewhere:
                # Only sizes and dates matter here.
                if not stat.S_ISDIR(facts.st_mode):
                    told.size += facts.st_size
                elif not is_link(facts):
                    waiting.append((at / name, rel, True))
                continue
            entry = Entry(at / name, f"{rel}/{name}" if rel else name, facts, elsewhere)
            if entry.name == ".git":
                continue
            made_again = take_in(told, entry, home, patterns)
            if is_folder(entry) and not elsewhere:
                (waiting.appendleft if made_again else waiting.append)((entry.path, entry.name, made_again))
        if enough and any(enough(name) for name, _ in told.files):
            return told
    return told


def readable_size(size: float) -> str:
    for unit in ("B", "KB", "MB"):
        if size < 1000:
            return f"{size:.0f} {unit}"
        size /= 1000
    return f"{size:.1f} GB"


def shown(rows: Sequence[str]) -> str:
    return ", ".join(rows[:SHOWN]) + (f", +{len(rows) - SHOWN} more" if len(rows) > SHOWN else "")


def largest(files: Iterable[tuple[str, int]]) -> str:
    """Files by their first two folders, the largest first."""
    sizes: dict[str, int] = {}
    for rel, size in files:
        parts = rel.split("/")
        top = "/".join(parts[:2]) + ("/" if len(parts) > 2 else "")
        sizes[top] = sizes.get(top, 0) + size
    return shown([f"{top} ({readable_size(size)})" for top, size in sorted(sizes.items(), key=lambda row: -row[1])])


# --- who is at work ------------------------------------------------------------------------------


class Process(NamedTuple):
    pid: int
    cwd: str  # folded; "" when it cannot be read
    command: str  # with forward slashes, folded like a path
    parent: int = 0
    started: float = 0
    session: str = ""  # of Claude Code, from its environment
    args: str = ""  # the command as it is


class Agent(NamedTuple):
    """A subagent with a worktree, from Claude Code's own record of it."""

    session: str
    name: str
    finished: bool
    log: Path


@dataclass(frozen=True)
class World:
    """What runs on this machine at one moment."""

    now: float
    sessions: Mapping[str, tuple[str, str]] | None  # id to (name, folded folder); None when not to be had
    processes: Sequence[Process] | None
    agents: Mapping[str, Sequence[Agent]]  # by the folded path of the worktree
    projects: Path  # Claude Code's transcripts
    kept: Mapping[str, str] = field(default_factory=dict)  # folded worktree to the session it is kept for


def running_sessions() -> dict[str, tuple[str, str]] | None:
    program = shutil.which("claude")
    if program is None:
        return None
    try:
        ran = subprocess.run([program, "agents", "--json"], capture_output=True, check=False, timeout=60)
        rows = json.loads(ran.stdout)
        return {row["sessionId"]: (row.get("name") or row["sessionId"][:8], fold(row["cwd"])) for row in rows}
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return None


def agents_with_a_worktree(projects: Path) -> dict[str, list[Agent]]:
    found: dict[str, list[Agent]] = {}
    for meta in projects.glob("*/*/subagents/**/agent-*.meta.json"):
        try:
            said = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        log = meta.with_name(meta.name.removesuffix(".meta.json") + ".jsonl")
        for key in ("worktreePath", "inheritedWorktreePath"):
            if said.get(key):
                session = meta.relative_to(projects).parts[1]
                agent = Agent(session, log.stem, bool(said.get("finished")), log)
                found.setdefault(fold(said[key]), []).append(agent)
    return found


def kept_for_a_session() -> dict[str, str]:
    """The worktrees of sessions that `sessions.py` of parallel-agents-taudelta started and has not closed.
    One that was handed over is the user's, and is opened again in its folder also when nothing runs."""
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    found: dict[str, str] = {}
    for path in (base / "parallel-agents-taudelta" / "sessions").glob("*.json"):
        try:
            said = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if said.get("state") == "open" and said.get("worktree"):
            found[fold(said["worktree"])] = said.get("name") or path.stem
    return found


def waits_for_its_own(log: Path) -> bool:
    """Whether a background command of a finished agent has not reported back. It wakes the agent."""
    started: set[str] = set()
    ended: set[str] = set()
    with log.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if '"backgroundTaskId"' in line:
                started |= set(re.findall(r'"backgroundTaskId":\s*"([^"]+)"', line))
            if "task-id>" in line or '"KillShell"' in line or '"TaskStop"' in line:
                ended |= set(re.findall(r"<task-id>([^<]+)</task-id>", line))
                ended |= set(re.findall(r'"(?:shell_id|task_id)":\s*"([^"]+)"', line))
    return bool(started - ended)


def windows_facts(pid: int) -> tuple[str, str]:
    """The working directory of a process and its environment, NUL between the entries, out of its own
    memory: Windows tells them no other way."""
    if sys.platform == "win32" and ctypes.sizeof(ctypes.c_void_p) == 8:
        kernel, native = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(kernel.OpenProcess(0x1000 | 0x0010, False, pid))  # limited information, read memory
        if not handle:
            return "", ""

        def read(at: int, size: int) -> bytes:
            into, got = ctypes.create_string_buffer(size), ctypes.c_size_t()
            place, wanted = ctypes.c_void_p(at), ctypes.c_size_t(size)
            ok = kernel.ReadProcessMemory(handle, place, into, wanted, ctypes.byref(got))
            return into.raw if ok and got.value == size else b""

        def number(at: int, size: int = 8) -> int:
            return int.from_bytes(read(at, size), "little")

        try:
            basic = (ctypes.c_void_p * 6)()
            if native.NtQueryInformationProcess(handle, 0, basic, ctypes.sizeof(basic), None):
                return "", ""
            # PEB.ProcessParameters. In it CurrentDirectory, a length in bytes and a pointer to UTF-16, and
            # Environment with its EnvironmentSize.
            parameters = number((basic[1] or 0) + 0x20)
            if not parameters:
                return "", ""
            cwd = read(number(parameters + 0x40), number(parameters + 0x38, 2))
            environment = read(number(parameters + 0x80), min(number(parameters + 0x3F0), 1 << 20))
            return cwd.decode("utf-16-le", "replace"), environment.decode("utf-16-le", "replace")
        finally:
            kernel.CloseHandle(handle)
    return "", ""


def facts_of(pid: int) -> tuple[str, str]:
    """The working directory of a process and the session it was started in; "" for what cannot be read."""
    if WINDOWS:
        cwd, environment = windows_facts(pid)
    else:
        try:
            cwd = str(Path(f"/proc/{pid}/cwd").readlink()).removesuffix(" (deleted)")
            environment = Path(f"/proc/{pid}/environ").read_bytes().decode("utf-8", "replace")
        except OSError:
            return "", ""
    # Nothing else of the environment is looked at or kept: it may hold secrets.
    session = next((row for row in environment.split("\0") if row.startswith(f"{SESSION}=")), "")
    return cwd, session.partition("=")[2]


def as_written(command: str) -> str:
    text = re.sub(r"[\\/]+", "/", command)
    return text.lower() if WINDOWS else text


def running_processes() -> list[Process] | None:
    table = harvest.process_table(harvest.LiveRunner())
    # This process counts by its folder alone: its command names the repo it was asked about.
    mine, now = os.getpid(), time.time()
    found: list[Process] = []
    for pid, proc in table.items():
        cwd, session = facts_of(pid)
        command = as_written(proc.args) if pid != mine else ""
        row = Process(pid, fold(cwd) if cwd else "", command, proc.ppid, now - proc.etimes, session, proc.args)
        found.append(row)
    return found or None


def look() -> World:
    projects = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    agents = agents_with_a_worktree(projects)
    return World(time.time(), running_sessions(), running_processes(), agents, projects, kept_for_a_session())


def agent_at_work(here: str, world: World) -> tuple[str, list[Why]]:
    """Only agents of a running session count: with their session's process they end too."""
    unknown: list[Why] = []
    for agent in world.agents.get(here, ()):
        if world.sessions is None or agent.session not in world.sessions:
            continue
        who = f"{agent.name} of the session {world.sessions[agent.session][0]}"
        if not agent.finished:
            return f"{who} has not finished", []
        if not agent.log.is_file():
            unknown.append(Why(f"{who} has no transcript to look at"))
        elif waits_for_its_own(agent.log):
            return f"{who} waits for its own background command", []
    return "", unknown


def using(folder: Path, processes: Iterable[Process]) -> Iterator[Process]:
    """Those that stand in a folder, or were started with its path."""
    here = fold(folder)
    # By the end of the path, so that a relative or a POSIX spelling of it counts too.
    spelled = re.compile(re.escape(as_written(f"{PLACE}/{folder.name}")) + r"(?![\w.-])")
    return (row for row in processes if inside(row.cwd, here) or spelled.search(row.command))


def who(folder: Path, processes: Sequence[Process]) -> Iterator[str]:
    """A line for each process that uses a folder, and whether this very session started it."""
    by_pid = {process.pid: process for process in processes}
    above, pid = set[int](), os.getpid()
    while pid in by_pid and pid not in above:
        above.add(pid)
        pid = by_pid[pid].parent
    # What led to this question names the folder in its command, so there only standing in it counts.
    rows = [row._replace(command="") if row.pid in above else row for row in processes]
    for row in using(folder, (row for row in rows if row.pid != os.getpid())):
        started = datetime.fromtimestamp(row.started).astimezone().strftime("%Y-%m-%d %H:%M")
        own = ", of this very session" if row.session and row.session == os.environ.get(SESSION) else ""
        yield f"process {row.pid} ({program(row.args)}), started {started}{own}"


def at_work(folder: Path, world: World) -> tuple[str, list[Why]]:
    """Who uses a folder, and what about that could not be found out."""
    here = fold(folder)
    for name, cwd in (world.sessions or {}).values():
        if inside(cwd, here):
            return f"the session {name} runs in it", []
    user, unknown = agent_at_work(here, world)
    if not user and (found := next(using(folder, world.processes or ()), None)):
        user = f"process {found.pid} uses it: {found.command[:80]}"
    if world.sessions is None:
        unknown.append(Why("the running sessions could not be listed", "claude agents --json"))
    if world.processes is None:
        unknown.append(Why("the running processes could not be listed"))
    return user, unknown


def last_word(folder: Path, world: World) -> float:
    """When somebody who worked in this folder last said something."""
    logs = [agent.log for agent in world.agents.get(fold(folder), ())]
    logs += (world.projects / harvest.project_slug(folder)).glob("*.jsonl")
    return max((log.stat().st_mtime for log in logs if log.is_file()), default=0.0)


# --- processes -----------------------------------------------------------------------------------


def program(args: str) -> str:
    first = args[1:].split('"', 1)[0] if args.startswith('"') else args.split(" ", 1)[0]
    return re.split(r"[\\/]", first)[-1]


def is_ours_by_kind(process: Process) -> bool:
    name = program(process.args)
    return bool(RUNTIME.fullmatch(name) or (BROWSER.fullmatch(name) and "--headless" in process.args))


def has_lost_its_parent(process: Process, by_pid: Mapping[int, Process]) -> bool:
    parent = by_pid.get(process.parent)
    if parent is None or process.parent <= 1:
        return True
    if parent.started > process.started + 2:  # another program has the number now; ages are in whole seconds
        return True
    return bool(harvest.REPARENTED_RE.search(program(parent.args)))


def listening() -> dict[int, list[str]]:
    said = harvest.sockets(harvest.LiveRunner(), {})
    found: dict[int, list[str]] = {}
    for listener in said.get("listeners", ()):
        for process in listener["processes"]:
            found.setdefault(process["pid"], []).append(listener["local"])
    return found


def orphans(world: World) -> tuple[list[Finding], int]:
    """The processes that a session left behind, and how many others of their kind have no parent."""
    by_pid = {process.pid: process for process in world.processes or ()}
    alone = [p for p in by_pid.values() if is_ours_by_kind(p) and has_lost_its_parent(p, by_pid)]
    ours = [p for p in alone if p.session and p.session not in (world.sessions or {})]
    ports = listening() if ours else {}
    found: list[Finding] = []
    for process in ours:
        started = datetime.fromtimestamp(process.started).astimezone().strftime("%Y-%m-%d %H:%M")
        ended = "has ended" if world.sessions is not None else "may still run: the sessions could not be listed"
        serves = f", listens on {shown(ports[process.pid])}" if process.pid in ports else ""
        text = (
            f"process {process.pid}, started {started}{serves}; its parent is gone, session {process.session} {ended}"
        )
        stop = f"Stop-Process -Id {process.pid}" if WINDOWS else f"kill {process.pid}"
        why = Why(text, f"{stop}, if nobody uses it")
        found.append(Finding("", process.args[:200], "process", NAMED, [why]))
    return found, sum(not process.session for process in alone)


# --- judging -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Repo:
    main: Path
    trees: tuple[Tree, ...]
    refs: tuple[str, ...]
    patterns: tuple[str, ...]

    @property
    def place(self) -> Path:
        return self.main / PLACE


def open_repo(folder: Path, more: Sequence[str] = ()) -> Repo:
    trees = worktrees(folder)
    main = trees[0].path
    refs = default_refs(main)
    return Repo(main, tuple(trees[1:]), tuple(refs), (*rebuildable(main, refs), *more))


def younger_than_a_day(times: Mapping[str, float], world: World) -> str:
    what, when = max(times.items(), key=lambda row: row[1])
    hours = (world.now - when) / 3600
    return f"{what} {max(hours, 0):.0f} hours ago" if hours < DAY / 3600 else ""


def unfit_contents(told: Contents) -> list[Why]:
    found: list[Why] = []
    if told.unread:
        found.append(Why(f"could not be read: {shown(told.unread)}"))
    if told.links:
        found.append(Why(f"links lead out of it: {shown(told.links)}"))
    return found


def work_in(tree: Tree) -> tuple[list[Why], set[str]]:
    """Work that git knows of and that is in no commit, and the files `status` lists."""
    found: list[Why] = []
    ask = f"git -C {tree.path} status"
    # Without its `.git` file, git would answer for the checkout around it, which may well be clean.
    if fold(git(tree.path, "rev-parse", "--show-toplevel").strip()) != fold(tree.path):
        raise LeftoversError("its .git file is gone, so git takes it for a part of the checkout around it")
    listed = git(tree.path, "status", "--porcelain", "-z", "--untracked-files=all", "--ignore-submodules=none")
    changed = [row[3:] for row in listed.split("\0") if row[2:3] == " "]
    if changed:
        found.append(Why(f"changed or new: {shown(changed)}", ask))
    marks = [row.split(" ", 1) for row in git(tree.path, "ls-files", "-v", "-z").split("\0") if row]
    # A lower-case letter or an S: git was told not to look at this file, so `status` says nothing of it.
    unseen = [name for mark, name in marks if (mark.islower() or mark == "S") and (tree.path / name).exists()]
    if unseen:
        found.append(Why(f"git was told not to report changes in: {shown(unseen)}", f"git -C {tree.path} ls-files -v"))
    own = Path(git(tree.path, "rev-parse", "--absolute-git-dir").strip())
    if under_way := [name for name in UNDER_WAY if (own / name).exists()]:
        found.append(Why(f"in the middle of something: {shown(under_way)}", ask))
    return found, set(changed)


def ignored_work(files: Sequence[tuple[str, int]]) -> list[Why]:
    if not files:
        return []
    size = readable_size(sum(size for _, size in files))
    add = f"look at it, then name it in {REBUILDABLE_FILE} or remove it"
    return [Why(f"ignored files that git has no copy of, {size}: {largest(files)}", add)]


def judge_worktree(repo: Repo, tree: Tree, world: World, brief: bool = False) -> Finding:
    found = Finding(str(repo.main), str(tree.path), "worktree", NAMED, head=tree.head, branch=tree.branch)
    try:
        user, found.why = at_work(tree.path, world)
        if user:
            found.verdict, found.why = WAITS, [Why(user)]
            return found
        if tree.locked is not None:
            unlock = f"git -C {repo.main} worktree unlock {tree.path}"
            found.why.append(Why(f"locked: {tree.locked or 'no reason given'}", unlock))
        if name := world.kept.get(fold(tree.path)):
            found.why.append(Why(f"the session {name} may be opened again in it", f"sessions.py close {name}"))
        here = fold(tree.path)
        if inner := [t.path.name for t in repo.trees if t != tree and inside(fold(t.path), here)]:
            found.why.append(Why(f"other worktrees lie in it: {shown(inner)}"))
        into = merged_into(repo.main, tree.head, repo.refs) or squashed_into(repo.main, tree.head, repo.refs)
        if not repo.refs:
            found.why.append(Why("no default branch is known", f"git -C {repo.main} remote set-head origin --auto"))
        elif into is None:
            name = repo.refs[0].split("/", 2)[-1]
            alone = f"git -C {tree.path} log --oneline {name}..HEAD"
            found.why.append(Why(f"not merged into {name}", alone))
        work, known = work_in(tree)
        found.why += work
        known |= set(git(tree.path, "ls-files", "-z").split("\0"))

        def nowhere_else(rel: str) -> bool:
            return rel not in known and not same_in_main(repo.main, tree.path, rel)

        told = contents(tree.path, repo.patterns, nowhere_else if brief else None)
        found.size = told.size
        found.why += unfit_contents(told)
        # Whatever is neither tracked nor new is ignored: git has no copy of it.
        found.why += ignored_work([row for row in told.files if nowhere_else(row[0])])
        if found.why or into is None:
            return found
        times = {
            "written": told.newest,
            "an agent's last message": last_word(tree.path, world),
            "merged": merged_at(repo.main, tree.head, into),
        }
        young = younger_than_a_day(times, world)
        found.verdict, found.why = (WAITS, [Why(young)]) if young else (USELESS, [])
    except (LeftoversError, OSError) as error:
        found.verdict = NAMED
        found.why.append(Why(f"could not be checked: {error}"))
    return found


def same_in_main(main: Path, folder: Path, rel: str) -> bool:
    """Whether the main checkout has this very file, byte for byte. Claude Code copies the local settings into
    a worktree it makes, and what `.worktreeinclude` names, such as `.env`."""
    here, there = long(folder) / rel, long(main) / rel
    try:
        if not (stat.S_ISREG(here.lstat().st_mode) and stat.S_ISREG(there.lstat().st_mode)):
            return False
        return filecmp.cmp(here, there, shallow=False)
    except OSError:
        return False


def content_ids(path: Path, size: int, algorithm: str) -> set[str]:
    """The names git would give this content: as it is, and with the line ends git stores for text."""
    data = path.read_bytes()
    if len(data) != size:
        raise LeftoversError(f"{path} changed while it was read")
    ways = {data, data.replace(b"\r\n", b"\n")}
    return {hashlib.new(algorithm, b"blob %d\0" % len(way) + way).hexdigest() for way in ways}


def only_copies(repo: Repo, folder: Path, files: Sequence[tuple[str, int]], brief: bool) -> list[tuple[str, int]]:
    """The files whose content no branch or tag holds, or the first of them. An object that nothing
    refers to does not count: git throws it away one day."""
    if not files:
        return []
    algorithm = git(repo.main, "rev-parse", "--show-object-format").strip()
    held = set(git(repo.main, "rev-list", "--objects", "--no-object-names", "--all").split())
    top = long(folder)
    alone = (
        row
        for row in files
        if row[1]
        and not content_ids(top / row[0], row[1], algorithm) & held
        and not same_in_main(repo.main, folder, row[0])
    )
    return list(islice(alone, 1 if brief else None))


def whose_checkout(repo: Repo, folder: Path) -> list[Why]:
    """What the `.git` of a folder says that git does not list: another repository's, or a moved worktree."""
    marker = folder / ".git"
    if not os.path.lexists(marker):
        return []
    if not marker.is_file() or marker.is_symlink():
        return [Why("it is a repository of its own", f"git -C {folder} status")]
    said = marker.read_text(encoding="utf-8", errors="replace").strip()
    record = folder / said.removeprefix("gitdir:").strip()
    common = Path(git(repo.main, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())
    if not said.startswith("gitdir:") or fold(record.parent) != fold(common / "worktrees"):
        return [Why("it belongs to another repository", f"git -C {folder} status")]
    if record.exists():
        return [Why("git knows it under another path", f"git -C {repo.main} worktree repair {folder}")]
    return []


def judge_folder(repo: Repo, folder: Path, world: World, brief: bool = False) -> Finding:
    """A folder where worktrees are kept that git does not list."""
    found = Finding(str(repo.main), str(folder), "folder", NAMED)
    try:
        if is_link(os.lstat(folder)):
            found.why.append(Why("it is a link"))
            return found
        user, found.why = at_work(folder, world)
        if user:
            found.verdict, found.why = WAITS, [Why(user)]
            return found
        found.why += whose_checkout(repo, folder)
        told = contents(folder, repo.patterns)
        found.size = told.size
        found.why += unfit_contents(told)
        # A name counts only for what git ignores there, as in the worktree this once was.
        plain = [name for name in sorted(told.again) if not git_yes(repo.main, "check-ignore", "-q", f"{name}/x")]
        if plain:
            found.why.append(Why(f"not ignored here, so it may be work: {shown(plain)}"))
        if alone := only_copies(repo, folder, told.files, brief):
            size = readable_size(sum(size for _, size in alone))
            text = f"{len(alone)} files that exist nowhere else, {size}: {largest(alone)}"
            found.why.append(Why(text, f"look at them, then name them in {REBUILDABLE_FILE} or remove the folder"))
        if found.why:
            return found
        young = younger_than_a_day({"written": told.newest, "an agent's last message": last_word(folder, world)}, world)
        found.verdict, found.why = (WAITS, [Why(young)]) if young else (USELESS, [])
    except (LeftoversError, OSError) as error:
        found.verdict = NAMED
        found.why.append(Why(f"could not be checked: {error}"))
    return found


def candidates(repo: Repo) -> tuple[list[Tree], list[Path], int]:
    """The agents' worktrees, the folders beside them that git does not list, and how many other worktrees."""
    place = fold(repo.place)
    known = {fold(tree.path): tree for tree in repo.trees}
    agents = [tree for path, tree in known.items() if inside(path, place) and tree.path.is_dir()]
    forgotten: list[Path] = []
    if repo.place.is_dir() and not is_link(os.lstat(repo.place)):
        for folder in sorted(repo.place.iterdir()):
            # `a/b` as a worktree's name makes a folder `a` that is only the way to it.
            here = f"{place}/{os.path.normcase(folder.name)}"
            if folder.is_dir() and not any(inside(path, here) for path in known):
                forgotten.append(folder)
    return agents, forgotten, sum(not inside(path, place) for path in known)


def judge_one(repo: Repo, what: Tree | Path, world: World, brief: bool = False) -> Finding:
    """`brief` says no more than one reason and no size of what is kept, for a caller that only counts."""
    if isinstance(what, Tree):
        return judge_worktree(repo, what, world, brief)
    return judge_folder(repo, what, world, brief)


def judge(repo: Repo, world: World, brief: bool = False) -> tuple[list[Finding], int]:
    agents, forgotten, others = candidates(repo)
    jobs = [*agents, *forgotten]
    many = len(jobs)
    with (ProcessPoolExecutor if many >= MANY else ThreadPoolExecutor)(WORKERS) as pool:
        return list(pool.map(judge_one, [repo] * many, jobs, [world] * many, [brief] * many)), others


# --- removing ------------------------------------------------------------------------------------


def log_file() -> Path:
    base = os.environ.get("XDG_STATE_HOME")
    return (Path(base) if base else Path.home() / ".local" / "state") / "session-harvest" / "leftovers.jsonl"


def write_down(found: Finding, step: str) -> None:
    path = log_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    said = {name: getattr(found, name) for name in ("repo", "path", "kind", "head", "branch", "size")}
    with path.open("a", encoding="utf-8", newline="\n") as log:
        log.write(json.dumps({"at": datetime.now(UTC).isoformat(timespec="seconds"), "step": step, **said}) + "\n")


def delete(top: Path) -> list[str]:
    """Deletes a folder. A link is taken away and never followed. Returns what could not be deleted."""
    kept: list[str] = []
    for row in list(os.scandir(top)):
        facts, path = row.stat(follow_symlinks=False), top / row.name
        if stat.S_ISDIR(facts.st_mode) and not is_link(facts):
            kept += delete(path)
            continue
        try:
            try:
                path.unlink()
            except PermissionError:
                if is_link(facts):
                    raise
                path.chmod(stat.S_IWRITE | stat.S_IREAD)  # git writes its files read-only
                path.unlink()
        except OSError as error:
            kept.append(f"{path.name}: {error.strerror}")
    if not kept:
        try:
            top.rmdir()
        except OSError as error:
            kept.append(f"{top.name}: {error.strerror}")
    return kept


def drop_branch(repo: Repo, found: Finding) -> str:
    """Returns what is to be said about a branch that stays."""
    if not found.branch:
        return ""
    name = f"refs/heads/{found.branch}"
    if not found.branch.startswith("worktree-"):
        return f"its branch {found.branch} was not made for an agent and stays"
    if git(repo.main, "rev-parse", "--verify", name).strip() != found.head:
        return f"its branch {found.branch} has moved on and stays"
    # `-d` would compare with what the main checkout has out, which may be older than the remote. That this
    # commit is in the default branch has been proved, and git still refuses a branch that is in use.
    ran = git_ran(repo.main, "branch", "-D", found.branch)
    return f"its branch stays: {ran.stderr.decode('utf-8', 'replace').strip()}" if ran.returncode else ""


def what_was_written(folder: Path, repo: Repo) -> tuple[object, ...]:
    """What shows that a folder was written to. Not where its links lead: a junction holds a whole path,
    so one to the inside points at the folder's old name once that has moved."""
    told = contents(folder, repo.patterns)
    return told.size, told.newest, sorted(told.files), sorted(told.again), sorted(told.unread)


def remove(repo: Repo, found: Finding) -> Finding:
    """Takes away what was judged useless a moment ago."""
    folder = Path(found.path)
    going = folder.with_name(f"{GOING}{folder.name.removeprefix(GOING)}-{os.getpid()}")
    before = what_was_written(folder, repo)
    try:
        folder.rename(going)
    except OSError as error:
        return replace(found, verdict=WAITS, why=[Why(f"it cannot be moved, so something uses it: {error.strerror}")])
    # From here on nobody finds it under its name. Whoever wrote to it until then gets it back.
    if what_was_written(going, repo) != before:
        going.rename(folder)
        return replace(found, verdict=WAITS, why=[Why("it was written to this moment")])
    write_down(found, "removing")
    kept = delete(long(going))
    whole = not os.path.lexists(long(going))  # looked at, whatever the deleting said
    said = [] if whole else [Why(f"{len(kept)} files could not be deleted and are in {going}: {shown(kept)}")]
    if found.kind == "worktree":
        try:
            git(repo.main, "worktree", "remove", str(folder))  # its record alone: the folder is gone
            if stays := drop_branch(repo, found):
                said.append(Why(stays))
        except LeftoversError as error:
            said.append(Why(f"its record in git stays: {error}", f"git -C {repo.main} worktree prune"))
    write_down(found, "removed" if whole else "removed in part")
    return replace(found, verdict=REMOVED if whole else NAMED, why=said)


def judge_and_remove(repo: Repo, found: Finding, world: World) -> Finding | None:
    """None when somebody else has removed it meanwhile."""
    path = Path(found.path)
    now: Tree | Path | None = path if path.is_dir() else None
    if found.kind == "worktree":
        now = next((tree for tree in worktrees(repo.main) if str(tree.path) == found.path), None)
    if now is None:
        return None
    again = judge_one(repo, now, world)
    if again.verdict != USELESS:
        return again
    try:
        return remove(repo, again)
    except (LeftoversError, OSError) as error:
        return replace(again, verdict=NAMED, why=[Why(f"could not be removed: {error}")])


def clean(
    repo: Repo, findings: Sequence[Finding], world: World, look_again: Callable[[], World], patience: float = math.inf
) -> list[Finding]:
    """The findings after the useless ones were removed. Each is judged again right before. After `patience`
    seconds the rest stays useless, for another run."""
    began = seen = time.monotonic()
    done: list[Finding] = []
    for found in findings:
        if found.verdict != USELESS or time.monotonic() - began > patience:
            done.append(found)
            continue
        if time.monotonic() - seen > FRESH:
            world, seen = look_again(), time.monotonic()
        if after := judge_and_remove(repo, found, world):
            done.append(after)
    return done


def clean_up(folder: Path) -> str:
    """Removes what is useless in one repo, and says it in one line. For the flows; "" when there is nothing."""
    began = time.monotonic()
    try:
        repo, world = open_repo(folder), look()
        findings = clean(repo, judge(repo, world, brief=True)[0], world, look, PATIENCE) + orphans(world)[0]
    except (LeftoversError, OSError) as error:
        return f"cleaned: nothing, {error}"
    if not findings:
        return ""
    counted = tally(findings)
    many, size = counted[REMOVED]
    took = f"{time.monotonic() - began:.0f} s"
    gone = f"{many} worktree{'s' * (many != 1)}, {readable_size(size)}, in {took}" if many else "nothing"
    rest = [
        f"{counted[verdict][0]} {word}"
        for verdict, word in ((USELESS, "left for the next run"), (NAMED, "named"), (WAITS, "in use or not a day old"))
        if counted[verdict][0]
    ]
    return (
        f"cleaned: {gone}"
        + (f"; {', '.join(rest)}" if rest else "")
        + (" (leftovers.py says why)" if counted[NAMED][0] else "")
    )


# --- the command ---------------------------------------------------------------------------------


def repos_on_this_machine() -> tuple[list[Path], int]:
    """Every checkout under the projects root, and how many were left out for lying under a client's."""
    root = harvest.projects_root()
    activity: dict[str, str] = harvest.plan_conveyor_config().get("activity", {})
    clients = [key.strip("/") for key, value in activity.items() if value == "contractor"]
    every = harvest.checkouts(root)
    ours = [path for path in every if not any(inside(path.relative_to(root).as_posix(), key) for key in clients)]
    return ours, len(every) - len(ours)


def tally(findings: Iterable[Finding]) -> dict[str, tuple[int, int]]:
    counted: dict[str, tuple[int, int]] = dict.fromkeys((USELESS, WAITS, NAMED, REMOVED), (0, 0))
    for finding in findings:
        many, size = counted[finding.verdict]
        counted[finding.verdict] = (many + 1, size + finding.size)
    return counted


def report(findings: Sequence[Finding]) -> Iterator[str]:
    headings = {USELESS: "would remove", REMOVED: "removed", WAITS: "waits", NAMED: "named"}
    for verdict, heading in headings.items():
        for finding in (f for f in findings if f.verdict == verdict):
            size = f" ({readable_size(finding.size)})" if finding.size else ""
            yield f"{heading}: {finding.kind} {finding.path}{size}"
            for why in finding.why:
                yield f"    {why.text}{f'  -> {why.settle}' if why.settle else ''}"


def main(argv: Sequence[str] | None = None, world: World | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", type=Path, action="append", help="a path inside the repo (default: here)")
    parser.add_argument("--all", action="store_true", help="every repo under the projects root")
    parser.add_argument(
        "--rebuildable",
        action="append",
        default=[],
        metavar="NAME",
        help=f"judge as if {REBUILDABLE_FILE} had this line too",
    )
    parser.add_argument("--apply", action="store_true", help="remove what is useless")
    parser.add_argument("--clean-up", action="store_true", help="like --apply, and say it in one line")
    parser.add_argument("--json", action="store_true", help="machine-readable, every row")
    parser.add_argument("--who", type=Path, metavar="FOLDER", help="only name the processes that use this folder")
    args = parser.parse_args(argv)
    if (args.apply or args.clean_up) and args.rebuildable:
        parser.error(f"--rebuildable is for trying a line out: to remove by it, add it to {REBUILDABLE_FILE}")
    if args.who:
        print("\n".join(who(args.who, (world.processes if world else running_processes()) or ())))
        return 0
    folders, skipped = repos_on_this_machine() if args.all else (args.repo or [Path()], 0)
    if args.clean_up:
        for line in filter(None, map(clean_up, folders)):
            print(line)
        return 0
    began = time.monotonic()
    look_again = (lambda: world) if world else look
    world = world or look()
    findings, strangers = orphans(world)
    others = failed = 0
    for folder in folders:
        try:
            repo = open_repo(folder, args.rebuildable)
            judged, elsewhere = judge(repo, world)
            if args.apply:
                judged = clean(repo, judged, world, look_again)
        except (LeftoversError, OSError) as error:
            print(f"error: {folder}: {error}", file=sys.stderr)
            failed += 1
            continue
        findings += judged
        others += elsewhere
    counted = tally(findings)
    if args.json:
        rows: list[dict[str, Any]] = [{**vars(f), "why": [why._asdict() for why in f.why]} for f in findings]
        print(
            json.dumps(
                {
                    "findings": rows,
                    "worktrees_elsewhere": others,
                    "processes_not_ours": strangers,
                    "repos_skipped": skipped,
                },
                indent=1,
            )
        )
        return 1 if failed else 0
    for line in report(findings):
        print(line)
    useless, waits, named = (counted[verdict] for verdict in (REMOVED if args.apply else USELESS, WAITS, NAMED))
    print(
        f"{useless[0]} {'removed' if args.apply else 'to remove'} ({readable_size(useless[1])}), {waits[0]} wait,"
        f" {named[0]} named, in {time.monotonic() - began:.0f} s;"
        f" not ours: {others} worktrees elsewhere, {strangers} processes"
        + (f"; {skipped} repos under a client's root not looked at" if skipped else "")
    )
    return 1 if failed else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):  # a Windows pipe defaults to the console's code page
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
