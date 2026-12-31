"""What did a session make outside its project, is any of it worth keeping, and then away with the rest.

    python3 closing.py list                # what this session made, and what nobody has answered for yet
    python3 closing.py answer "keep map.png -> docs/map.png: the plan shows it" "drop *: one-off probes"
    python3 closing.py apply               # removes what was answered for; says each path
    python3 closing.py check               # exits 1 while something has no answer; for another program
    python3 closing.py dropped <word>      # what became of a thing, and where it is until when
    python3 closing.py old                 # every session's scratch folder: whose, in use or not, what kinds
    python3 closing.py old <folder>        # one folder: each entry with its kind, size and date

`list`, `answer`, `check` and `apply` are about this session: its scratch folder, the ignored files in
its worktree, and what is declared (below). --session <id> names another one, --folder <path> any scratch
folder, --worktree <path> the worktree, --declared everything declared, whoever made it.

An answer is one of these, and the first that fits an entry counts. A pattern takes * and ?.

    keep <entry> -> <place>: <why>     move it there and commit it first; it may lie inside an entry
    drop <pattern>: <why>
    ask <pattern>: <why>               stays where it is, for a person to judge

An entry is what `list` prints at the left margin, named as written there. What it shows indented under
one is part of that entry: `drop` and `ask` take the whole entry, and only `keep` takes a part.

No answer is needed for what is empty, for environments, caches and browser profiles, for a clone with
nothing in it that its remote lacks, for a file the project's git holds, and for output of background
commands with no file over 5 MB. Every command writes there, the answering one too, so an answer for `tasks`
or `started` holds whatever is added later, until one more file over 5 MB is in it.

`apply` refuses while an entry has no answer or has changed since, while a kept thing is not committed at its
place, and while anybody else uses the folder. What can be made again, or is larger than 5 MB, is gone at
once. The rest lies in ~/.local/state/session-harvest/held for 14 days, and the next `apply` of any session
empties what is older. No link is followed. The answers are written to ~/.local/state/session-harvest/closings
($XDG_STATE_HOME honoured) before anything goes, a line for every entry.

A skill or a repo declares what its commands leave in the temp folder, in references/leaves-behind.toml of the
skill or .leaves-behind.toml at the root of the repo's default branch:

    [[leaves]]
    what = "Pictures the page check takes"
    where = "{temp}/page-check-*"          one name in the temp folder; it begins with four plain characters
    review = "Nothing to keep: the report is in build/"

That is data, and nothing in it is run. It only puts things on the list, by the name temp/<name>. A thing made
before the session began is left alone. Another session may have made one that is younger, so `drop *` does not
cover these: `drop temp/page-check-*: <why>`, or `ask`. The profile Edge makes for one start without a window
needs no answer. One in use stays. With --declared each needs an answer, since the caller made none of them.

`old` deletes nothing and has no option to. It ends with what is declared and there. Each
folder gets the first of these that holds:

    in use          a running process works in it or has it in its command, or a running session has it
                    as its own scratch folder or has its background commands write there
    written today   something in it changed within a day
    free            neither; whether it may go is for a person to say

Whose folder it is comes from what Claude Code told the session at its start, and not from the folder's
name: a conversation that goes on under a new session id keeps the folder of the old one. A folder that a
running session names in a command, without owning it, is marked `named by`. When the running sessions or
processes cannot be listed, nothing is called free. A program that only holds a file open, without
working there, is not seen. If a running session does not say which folder is its own, no folder without a
known owner is called free.

Folders and records of sessions under a client's root (plan-conveyor's config, [activity]) are counted, not
shown, except to a session under the same root. A folder whose session is not known is listed with "owner
not known".

Reads the scratch folders, the transcripts under ~/.claude/projects, `claude agents --json`, git and the
process table. Stdlib only. Exit codes: 0 done, 1 refused or something is open, with the reasons, 2 usage.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import fnmatch
import io
import json
import os
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import time
import tomllib
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

# Standalone scripts importing their siblings by bare name: Python puts the script's folder on the path.
import harvest  # pyrefly: ignore[missing-import]
import leftovers  # pyrefly: ignore[missing-import]

KEEP, DROP, ASK = "keep", "drop", "ask"
HELD, GONE = "held", "gone"
LISTED = 25  # so many entries get a line of their own; the rest is summed up by kind
DEEPER = 8  # so many folders inside an entry get a line
SMALL = 5_000_000  # what is dropped and no larger is held; three of four closes then hold 4 MB or less
OUTPUTS = ("tasks", "started")  # the harness's folders of what background commands printed
HELD_DAYS = 14
ANSWER = re.compile(r"(keep|drop|ask)\s+(.+?)(?:\s+->\s+(.+?))?:\s+(.+)", re.DOTALL)
IN_USE, TODAY, FREE = "in use", "written today", "free"
WORKERS = 8
MANY = 12  # from here on, starting processes to walk the folders costs less than it saves
HEAD = 1 << 20  # what a session is told at its start stands this far into its transcript (at most 0.4 MB seen)
SESSION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
SHORT_ID = re.compile(r"\d{6,}")
TOLD = re.compile(r"cratchpad directory: (.+?)[\\/]scratchpad\b")
TITLE = re.compile(rb'"aiTitle":\s*"((?:[^"\\]|\\.)*)"')
# The first that fits a file's name. What fits none is "other".
KINDS = {
    "pictures": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".bmp", ".ico"},
    "sound and video": {".wav", ".mp3", ".ogg", ".flac", ".mp4", ".webm"},
    "scripts": {".py", ".js", ".mjs", ".cjs", ".ts", ".ps1", ".sh", ".bat", ".cmd"},
    "texts": {".md", ".txt", ".html", ".pdf", ".patch", ".diff"},
    "data": {".json", ".jsonl", ".csv", ".toml", ".yaml", ".yml", ".xml", ".sqlite", ".db", ".pickle"},
    "output": {".output", ".log", ".out", ".err"},
    "programs and archives": {".exe", ".dll", ".pyd", ".so", ".msi", ".zip", ".tar", ".gz", ".whl", ".7z"},
}
TEMP = "temp/"  # how the name of a declared thing begins
LEAVES = "leaves-behind.toml"
SKILLS = Path(__file__).resolve().parents[2]  # this skill and those installed beside it
WHERE = re.compile(r"\{temp\}/(\w[\w.-]{3,}[\w.*?-]*)")
ONE_START = re.compile(r"HeadlessEdge\d{8,}")  # what Edge calls a profile it makes for itself, tried 2026-12-25
HOUR = 3600
CLONE, PROFILE, AGAIN = "clones", "browser profiles", "environments and caches"
# Edge without a profile of its own signs into the user's account and copies their data in, 2026-12-27.
COPIED = (
    ("saved logins", "Login Data", "SELECT count(*) FROM logins"),
    ("visits synced from another browser", "History", "SELECT count(*) FROM visit_source WHERE source = 0"),
)


class Refused(Exception):
    """The request was understood and is not carried out. Each argument is one reason."""


class Owner(NamedTuple):
    session: str
    project: str  # Claude Code's folder name for it
    title: str
    last: float


@dataclass
class Group:
    files: int = 0
    size: int = 0


@dataclass
class Folder:
    path: str
    status: str = FREE
    why: str = ""
    named_by: list[str] = field(default_factory=list)
    owners: list[Owner] = field(default_factory=list)  # who had it last comes first
    files: int = 0
    size: int = 0
    newest: float = 0
    kinds: dict[str, Group] = field(default_factory=dict)
    entries: dict[str, Group] = field(default_factory=dict)  # by the first name below the scratchpad
    links: int = 0
    unread: int = 0


# --- the folders ---------------------------------------------------------------------------------


def temp_folder() -> Path:
    return Path(os.path.realpath(tempfile.gettempdir()))


def roots() -> list[Path]:
    """Where Claude Code puts scratch folders: `claude` on Windows and `claude-<user id>` elsewhere."""
    temp = temp_folder()
    return [path for path in (temp / "claude", *temp.glob("claude-*")) if path.is_dir()]


def scratch_folders(root: Path) -> list[Path]:
    """One folder for each session, plus whatever else somebody made there. A link is not one."""
    found: list[Path] = []
    for path in sorted(root.iterdir()):
        if leftovers.is_link(path.lstat()) or not path.is_dir():
            continue
        inner = [row for row in path.iterdir() if row.is_dir() and not leftovers.is_link(row.lstat())]
        ids = [row for row in inner if SESSION_ID.fullmatch(row.name) or SHORT_ID.fullmatch(row.name)]
        found += ids or [path]
    return found


def place_of(name: str, inside: Iterable[str]) -> str | None:
    """The outermost of the given folders that holds a file."""
    steps = name.split("/")
    tops = ("/".join(steps[:end]) for end in range(1, len(steps)))
    wanted = set(inside)
    return next((top for top in tops if top in wanted), None)


def kind_of(name: str, clones: set[str], profiles: set[str]) -> str:
    if place_of(name, profiles) is not None:
        return PROFILE
    if place_of(name, clones) is not None:
        return CLONE
    ending = Path(name).suffix.lower()
    return next((kind for kind, endings in KINDS.items() if ending in endings), "other")


def entry_of(name: str) -> str:
    """The name a reader knows it by: what stands first below `scratchpad`, or beside it."""
    steps = name.split("/")
    return "/".join(steps[: 2 if steps[0] == "scratchpad" and len(steps) > 1 else 1])


def add(groups: dict[str, Group], name: str, size: int, files: int = 1) -> None:
    group = groups.setdefault(name, Group())
    group.files += files
    group.size += size


def look_into(path: Path) -> Folder:
    """What a folder holds. No link is followed."""
    found = Folder(str(path))
    told = leftovers.contents(path, sorted(leftovers.BUILT_IN))
    names = [name for name, _ in told.files]
    clones = {name.rsplit("/.git/", 1)[0] for name in names if name.endswith("/.git/HEAD")}
    profiles = {name.removesuffix("/Local State") for name in names if name.endswith("/Local State")}
    for name, size in told.files:
        add(found.kinds, kind_of(name, clones, profiles), size)
        add(found.entries, entry_of(name), size)
    if told.again:
        # `contents` gives their size as one sum. For one folder alone, `entry_sizes` splits it up.
        add(found.kinds, AGAIN, told.size - sum(size for _, size in told.files), len(told.again))
    found.files, found.size, found.newest = len(told.files), told.size, told.newest
    found.links, found.unread = len(told.links), len(told.unread)
    return found


# --- whose they are ------------------------------------------------------------------------------


def told_folder(line: bytes) -> str | None:
    """The scratch folder in the record of what Claude Code told a session about its surroundings.

    Only that record counts. The same words in a message or a command's output may be about any session."""
    if b"cratchpad directory" not in line or b'"environment"' not in line:
        return None
    try:
        record = json.loads(line)
        kind = (record.get("attachment") or {}).get("type")
    except (ValueError, AttributeError):
        return None
    if kind != "environment":
        return None
    texts = [value for value in _strings(record) if "cratchpad directory" in value]
    found = TOLD.search(texts[0]) if texts else None
    return leftovers.fold(found[1]) if found else None


def _strings(value: object) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for inner in value.values():
            yield from _strings(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _strings(inner)


def named_in_calls(line: bytes) -> set[str]:
    """The ids of scratch folders in the calls a session made. What a command printed does not count, or
    this script's own list would mark every folder."""
    if b'"tool_use"' not in line or b"claude" not in line:
        return set()
    try:
        content = (json.loads(line).get("message") or {}).get("content")
    except (ValueError, AttributeError):
        return set()
    calls = (
        [b.get("input") for b in content if isinstance(b, dict) and b.get("type") == "tool_use"]
        if isinstance(content, list)
        else []
    )
    text = "\n".join(value for call in calls for value in _strings(call))
    return {found[1] for found in re.finditer(r"claude(?:-\d+)?[\\/]+[\w-]+[\\/]+([\w-]{6,})", text)}


def output_folder(line: bytes) -> str | None:
    """The folder that a session's background command writes its output to. After a conversation went on under a
    new session id, that is still the one of the old (told by such a session, 2026-12-25)."""
    if b'"backgroundOutputPath"' not in line:
        return None
    try:
        said = json.loads(line).get("toolUseResult")
    except (ValueError, AttributeError):
        return None
    path = said.get("backgroundOutputPath") if isinstance(said, dict) else None
    return leftovers.fold(Path(path).parent.parent) if isinstance(path, str) and path else None


class Seen(NamedTuple):
    folders: list[str]  # folded, as the session was told
    outputs: set[str]  # folded, where its background commands write
    named: set[str]
    title: str
    began: float | None = None


STAMP = re.compile(rb'"timestamp":\s*"(\d{4}-\d\d-\d\dT[\d:.]+Z)"')


def read_transcript(path: Path, whole: bool) -> Seen:
    """A running session's is read to its end, since one that was opened again is told a new folder."""
    folders: list[str] = []
    outputs: set[str] = set()
    named: set[str] = set()
    title = b""
    began: float | None = None
    read = 0
    with path.open("rb") as lines:
        for line in lines:
            read += len(line)
            if began is None and (stamp := STAMP.search(line)):
                began = datetime.fromisoformat(stamp[1].decode()).timestamp()
            if folder := told_folder(line):
                folders.append(folder)
            if output := output_folder(line):
                outputs.add(output)
            if whole:
                named |= named_in_calls(line)
            if b'"aiTitle"' in line[:400] and (found := TITLE.search(line)):
                title = found[1]
            if not whole and read > HEAD:
                break
    try:
        words = str(json.loads(b'"' + title + b'"'))
    except ValueError:
        words = ""
    return Seen(folders, outputs, named, words, began)


@dataclass
class Sessions:
    owners: dict[str, list[Owner]]  # by the folded path of the scratch folder
    by_id: dict[str, Owner]
    named: dict[str, list[str]]  # by the folder's own name, the running sessions that name it
    running: Mapping[str, tuple[str, str]] | None
    outputs: dict[str, Owner] = field(default_factory=dict)  # by the folded path, the running session writing there

    def silent(self) -> list[str]:
        """The running sessions of which nobody knows the scratch folder. One without a transcript has not begun,
        and has made nothing; but when none has one, they are kept in a place unknown to this script."""
        told = {owner.session for owners in self.owners.values() for owner in owners}
        running = self.running or {}
        begun = [session for session in running if session in self.by_id] or list(running)
        return [running[session][0] for session in begun if session not in told]


def sessions_of(projects: Path, running: Mapping[str, tuple[str, str]] | None) -> Sessions:
    paths = list(projects.glob("*/*.jsonl"))
    whole = [path.stem in (running or {}) for path in paths]
    found = Sessions({}, {}, {}, running)
    if len(paths) < MANY:
        read = list(map(read_transcript, paths, whole))
    else:
        with ProcessPoolExecutor(WORKERS) as pool:
            read = list(pool.map(read_transcript, paths, whole, chunksize=4))
    for path, seen in zip(paths, read, strict=True):
        name = (running or {}).get(path.stem, ("", ""))[0]
        owner = Owner(path.stem, path.parent.name, name or seen.title, path.stat().st_mtime)
        found.by_id[path.stem] = owner
        for folder in dict.fromkeys(seen.folders):
            found.owners.setdefault(folder, []).append(owner)
        if path.stem in (running or {}):
            found.outputs |= dict.fromkeys(seen.outputs, owner)
        for folder in seen.named:
            found.named.setdefault(folder, []).append(owner.title or path.stem[:8])
    return found


def client_slugs() -> list[str]:
    """How Claude Code's folder names begin for the projects under a client's root."""
    activity = harvest.plan_conveyor_config().get("activity", {})
    root = harvest.projects_root()
    return [harvest.project_slug(root / key).lower() for key, kind in activity.items() if kind == "contractor"]


def of_a_client(folder: Folder, clients: Sequence[str]) -> bool:
    return any(
        owner.project.lower() == slug or owner.project.lower().startswith(slug + "-")
        for owner in folder.owners
        for slug in clients
        if slug
    )


# --- may it go -----------------------------------------------------------------------------------


def used_by(path: Path, folder: Folder, sessions: Sessions, processes: Sequence[Any] | None) -> str:
    """Who uses a folder at this moment, or why that cannot be said."""
    if sessions.running is None:
        return "the running sessions could not be listed"
    if processes is None:
        return "the running processes could not be listed"
    if path.name in sessions.running:
        return f'the folder of the running session "{sessions.running[path.name][0]}"'
    if owner := next((owner for owner in folder.owners if owner.session in sessions.running), None):
        return f'the scratch folder of the running session "{owner.title}"'
    if writer := sessions.outputs.get(leftovers.fold(path)):
        return f'the background commands of the running session "{writer.title}" write there'
    if not folder.owners and (silent := sessions.silent()):
        return f"it may be the one of a running session that does not say which is its own: {leftovers.shown(silent)}"
    return process_in(path, processes)


def process_in(path: Path, processes: Sequence[Any]) -> str:
    here = leftovers.fold(path)
    # By the end of the path, since Windows has a second, shorter spelling for the part before it.
    spelled = re.compile(re.escape(leftovers.as_written(f"/{path.parent.name}/{path.name}")) + r"(?![\w.-])")
    for process in processes:
        if leftovers.inside(process.cwd, here):
            return f"process {process.pid} works in it: {process.args[:80]}"
        if spelled.search(process.command):
            return f"process {process.pid} has it in its command: {process.args[:80]}"
    return ""


def judge(path: Path, folder: Folder, sessions: Sessions, processes: Sequence[Any] | None, now: float) -> None:
    owners = list(sessions.owners.get(leftovers.fold(path), ()))
    if (same_id := sessions.by_id.get(path.name)) and same_id not in owners:
        owners.append(same_id)
    folder.owners = sorted(owners, key=lambda owner: -owner.last)
    if user := used_by(path, folder, sessions, processes):
        folder.status, folder.why = IN_USE, user
    elif now - folder.newest < leftovers.DAY and folder.files:
        folder.status, folder.why = TODAY, f"{max(now - folder.newest, 0) / 3600:.0f} hours ago"
    own = {owner.title for owner in folder.owners}
    folder.named_by = [name for name in sessions.named.get(path.name, ()) if name not in own]


def survey(paths: Sequence[Path], sessions: Sessions, processes: Sequence[Any] | None) -> list[Folder]:
    if len(paths) < MANY:
        folders = list(map(look_into, paths))
    else:
        with ProcessPoolExecutor(WORKERS) as pool:
            folders = list(pool.map(look_into, paths))
    for path, folder in zip(paths, folders, strict=True):
        judge(path, folder, sessions, processes, time.time())
    return folders


# --- the report ----------------------------------------------------------------------------------


def day(when: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(when)) if when else "never"


def in_words(groups: Mapping[str, Group], most: int) -> str:
    rows = sorted(groups.items(), key=lambda row: -row[1].size)
    said = [f"{name} {group.files} ({leftovers.readable_size(group.size)})" for name, group in rows[:most]]
    return ", ".join(said) + (f", +{len(rows) - most} more" if len(rows) > most else "")


def lines_for(folder: Folder) -> list[str]:
    said = f"{folder.status}{f' ({folder.why})' if folder.why else ''}"
    lines = [
        f"{leftovers.readable_size(folder.size)}  {folder.files} files  last written {day(folder.newest)}"
        f"  {folder.path}",
        f"    {said}",
    ]
    if folder.owners:
        first = folder.owners[0]
        more = f", and {len(folder.owners) - 1} before it" if len(folder.owners) > 1 else ""
        title = f'"{first.title}" ' if first.title else ""
        lines.append(f"    of {title}{first.session} in {first.project}, last word {day(first.last)}{more}")
    else:
        lines.append("    owner not known")
    lines.append(f"    {in_words(folder.kinds, 6)}")
    if folder.named_by:
        lines.append(f"    named by {', '.join(dict.fromkeys(folder.named_by))}")
    if folder.links:
        lines.append(f"    {folder.links} links lead out of it")
    if folder.unread:
        lines.append(f"    {folder.unread} folders in it could not be read")
    return lines


def one_entry(path: Path) -> Folder:
    """One thing looked into by itself, whether it is a file, a folder or a link."""
    facts = path.lstat()
    if leftovers.is_link(facts):
        return Folder(str(path), newest=facts.st_mtime, kinds={"link": Group(1, 0)})
    if not path.is_dir():
        kinds = {kind_of(path.name, set(), set()): Group(1, facts.st_size)}
        return Folder(str(path), "", files=1, size=facts.st_size, newest=facts.st_mtime, kinds=kinds)
    found = look_into(path)
    if path.name in leftovers.BUILT_IN:
        found.kinds = {AGAIN: Group(found.files, found.size)}
    elif (path / ".git").is_dir():
        history = look_into(path / ".git")  # which `contents` leaves out of a checkout
        found.files, found.size = found.files + history.files, found.size + history.size
        found.newest = max(found.newest, history.newest)
        found.kinds = {CLONE: Group(found.files, found.size)}
    return found


def entry_rows(path: Path) -> list[tuple[str, Folder]]:
    """Each entry of the scratchpad, and of the folder beside it."""
    pad = path / "scratchpad"
    tops = [row for base in ((path, pad) if pad.is_dir() else (path,)) for row in sorted(base.iterdir()) if row != pad]
    rows = [(row.relative_to(path).as_posix(), one_entry(row)) for row in tops]
    return sorted(rows, key=lambda row: -row[1].size)


def in_json(folder: Folder) -> dict[str, Any]:
    return {**asdict(folder), "owners": [owner._asdict() for owner in folder.owners]}


def old(args: argparse.Namespace) -> int:
    projects = projects_folder()
    if args.folder and not args.folder.is_dir():
        print(f"error: no folder {args.folder}", file=sys.stderr)
        return 1
    paths = [args.folder.resolve()] if args.folder else [p for r in args.root or roots() for p in scratch_folders(r)]
    sessions = sessions_of(projects, leftovers.running_sessions())
    folders = survey(paths, sessions, leftovers.running_processes())
    clients = client_slugs()
    ours = [folder for folder in folders if not of_a_client(folder, clients)]
    hidden = len(folders) - len(ours)
    things = [] if args.folder else [(said, one_entry(path)) for path, said, _ in declared_things(Path.cwd())]
    if args.json:
        declared = [{"what": said.what, "review": said.review, **in_json(looked)} for said, looked in things]
        told = {"folders": [in_json(folder) for folder in ours], "under_a_client": hidden, "declared": declared}
        print(json.dumps(told, indent=1))
        return 0
    full = sorted((folder for folder in ours if folder.files or folder.size), key=lambda folder: -folder.size)
    for status in (IN_USE, TODAY, FREE):
        rows = [folder for folder in full if folder.status == status]
        if rows:
            print(f"== {status}: {len(rows)} folders, {leftovers.readable_size(sum(f.size for f in rows))}")
        for folder in rows:
            print("\n".join(lines_for(folder)))
    if args.folder and not hidden:
        print("== entries, the largest first")
        for name, entry in entry_rows(paths[0]):
            size = leftovers.readable_size(entry.size)
            print(f"{size}  {day(entry.newest)}  {name}  {in_words(entry.kinds, 3)}")
    for said in dict.fromkeys(said for said, _ in things):
        rows = [looked for one, looked in things if one == said]
        size = leftovers.readable_size(sum(row.size for row in rows))
        dates = sorted(row.newest for row in rows)
        print(f"== declared: {said.what}\n{size}  {len(rows)} at {temp_folder() / said.pattern}")
        print(f"    last written {day(dates[0])} to {day(dates[-1])}. {said.review}")
        if copies := [row.path for row in rows if users_data(Path(row.path))]:
            print(f"    !! {len(copies)} of them hold saved logins or synced visits, likely the user's own")
    empty = Counter(folder.status for folder in ours if not (folder.files or folder.size))
    print(
        f"{len(full)} folders with files, {leftovers.readable_size(sum(folder.size for folder in full))};"
        f" {empty.total()} empty, {empty[IN_USE]} of them in use"
        + (f"; {hidden} of sessions under a client's root, not listed" if hidden else "")
        + ". Nothing was deleted."
    )
    return 0


# --- what a session made -------------------------------------------------------------------------


@dataclass
class Entry:
    name: str
    path: str
    files: int
    size: int
    newest: float
    kinds: str
    proof: str = ""  # why nobody has to answer for it
    again: bool = False  # it can be made again, so it is gone at once
    answer: str = ""
    why: str = ""
    place: str = ""
    state: str = ""  # "", HELD or GONE
    held_at: str = ""
    until: str = ""
    said: str = ""  # what its declaration says of it
    holds: str = ""  # what a browser's profile has that is likely the user's own
    large: list[str] = field(default_factory=list)  # of the harness's outputs, the files that have to be answered for


@dataclass
class Record:
    key: str
    project: str
    title: str = ""
    entries: list[Entry] = field(default_factory=list)
    kept: list[dict[str, str]] = field(default_factory=list)  # things inside an entry: name, path, place, why


@dataclass
class Scope:
    """Whose things are looked at."""

    key: str
    project: str
    title: str
    folders: list[Path]
    worktree: Path | None
    began: float | None = None  # when the session did; without it nothing declared counts as its own
    declared: bool = False  # everything declared, whoever made it


def today() -> date:
    return datetime.now().astimezone().date()


def state_folder(kind: str) -> Path:
    return leftovers.log_file().parent / kind


def record_file(key: str) -> Path:
    found = sorted(state_folder("closings").glob(f"*-{key}.json"))
    return found[-1] if found else state_folder("closings") / f"{today().isoformat()}-{key}.json"


def load(path: Path) -> Record:
    said = json.loads(path.read_text(encoding="utf-8"))
    entries = [Entry(**row) for row in said["entries"]]
    return Record(said["key"], said["project"], said["title"], entries, said["kept"])


def save(record: Record) -> Path:
    path = record_file(record.key)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps(asdict(record), indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    part.replace(path)
    return path


def projects_folder() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


def client_of(project: str) -> str:
    """The client's root a project lies under, by Claude Code's name for it; "" for none."""
    low = project.lower()
    return next((slug for slug in client_slugs() if slug and (low == slug or low.startswith(slug + "-"))), "")


def scope_of(args: argparse.Namespace) -> Scope:
    here = harvest.project_slug(Path.cwd())
    if args.declared:
        return Scope("declared", here, "what is declared", [], None, declared=True)
    if args.folder:
        folder = args.folder.resolve()
        if not folder.is_dir() or folder not in [p.resolve() for r in args.root or roots() for p in scratch_folders(r)]:
            raise Refused(f"{folder} is no scratch folder; `old` lists them")
        owners = sessions_of(projects_folder(), {}).owners.get(leftovers.fold(folder), [])
        project = max(owners, key=lambda owner: owner.last).project if owners else ""
        scope = Scope(folder.name, project, owners[-1].title if owners else "", [folder], None)
    else:
        session = args.session or os.environ.get(leftovers.SESSION, "")
        paths = [path for path in projects_folder().glob("*/*.jsonl") if session and path.stem == session]
        if not paths:
            raise Refused("this session is not known here: name its scratch folder with --folder")
        seen = read_transcript(paths[0], whole=True)
        named = [path for root in args.root or roots() for path in root.glob(f"*/{session}")]
        # A path a session was told is kept in the spelling for comparing; `resolve` gives the one on the disk.
        folders = {leftovers.fold(path): path.resolve() for path in [*map(Path, seen.folders), *named] if path.is_dir()}
        scope = Scope(session, paths[0].parent.name, seen.title, list(folders.values()), None, seen.began)
        scope.worktree = args.worktree or (None if args.session else own_worktree())
    if client_of(scope.project) not in ("", client_of(here)):
        raise Refused("that session worked under a client's root, and this one does not")
    return scope


def own_worktree() -> Path | None:
    """The agent's worktree this command runs in."""
    here = Path.cwd().resolve()
    return next((path for path in (here, *here.parents) if path.parent.as_posix().endswith(leftovers.PLACE)), None)


def ignored_in(worktree: Path) -> list[tuple[str, Folder]]:
    """What git ignores there and neither a command nor the main checkout has."""
    repo = leftovers.open_repo(worktree)
    listed = leftovers.git(worktree, "status", "--porcelain", "-z", "--ignored=matching").split("\0")
    rows: list[tuple[str, Folder]] = []
    for name in (row[3:].rstrip("/") for row in listed if row.startswith("!! ")):
        path, steps = worktree / name, name.split("/")
        if any(leftovers.can_be_made_again("/".join(steps[:end]), repo.patterns) for end in range(1, len(steps) + 1)):
            continue
        if leftovers.same_in_main(repo.main, worktree, name):
            continue
        # `.cache` holds a folder for each thing an agent tried, so each is an entry.
        parts = sorted(path.iterdir()) if steps[-1] == ".cache" and path.is_dir() else [path]
        rows += [(f"worktree/{part.relative_to(worktree).as_posix()}", one_entry(part)) for part in parts]
    return rows


class Leaves(NamedTuple):
    what: str
    pattern: str
    review: str


def declared_in(text: str, source: str) -> list[Leaves]:
    """What a declaration says. One that is not understood is named and counts for nothing."""
    try:
        rows = tomllib.loads(text).get("leaves", [])
    except tomllib.TOMLDecodeError as error:
        print(f"not read: {source}: {error}", file=sys.stderr)
        return []
    found: list[Leaves] = []
    for row in rows if isinstance(rows, list) else [rows]:
        plain = isinstance(row, dict) and row.keys() == {"what", "where", "review"}
        where = WHERE.fullmatch(row["where"]) if plain and isinstance(row["where"], str) else None
        if where:
            found.append(Leaves(str(row["what"]), where[1], str(row["review"])))
        else:
            print(f"not read: {source}: wants what, where = {{temp}}/name* and review, not {row}", file=sys.stderr)
    return found


def declarations(at: Path) -> list[Leaves]:
    """Of the skills installed beside this one, and of the repository a command is run for."""
    found: list[Leaves] = []
    for path in sorted(SKILLS.glob(f"*/references/{LEAVES}")):
        found += declared_in(path.read_text(encoding="utf-8"), str(path))
    try:
        main = leftovers.worktrees(at)[0].path
        text = leftovers.on_default_branch(main, leftovers.default_refs(main), f".{LEAVES}")
    except leftovers.LeftoversError:  # no repository
        return found
    return found + declared_in(text, f"{main} .{LEAVES}")


def made_at(path: Path) -> float:
    """When a thing was made, or something earlier: Linux does not tell, so what lies in it counts too."""
    facts = path.lstat()
    times = [facts.st_mtime, getattr(facts, "st_birthtime", facts.st_ctime)]
    if stat.S_ISDIR(facts.st_mode) and not leftovers.is_link(facts):
        times += [inner.lstat().st_mtime for inner in path.iterdir()]
    return min(times)


def declared_things(at: Path) -> list[tuple[Path, Leaves, float]]:
    """What lies in the temp folder under a declared name, with when it was made. Never the scratch folders, and
    nothing of another user of the machine."""
    rows, scratch, me = declarations(at), roots(), Path.home().stat().st_uid
    found: list[tuple[Path, Leaves, float]] = []
    for path in sorted(temp_folder().iterdir()) if rows else ():
        said = next((row for row in rows if fnmatch.fnmatchcase(path.name, row.pattern)), None)
        try:
            if said and path not in scratch and path.lstat().st_uid == me:
                found.append((path, said, made_at(path)))
        except OSError:  # gone meanwhile, or not to be read
            continue
    return found


def declared_for(scope: Scope) -> tuple[list[tuple[Path, Leaves]], int]:
    """What a scope has to answer for, and how many are older than its session."""
    if not scope.declared and scope.began is None:
        return [], 0
    things = declared_things(scope.worktree or Path.cwd())
    ours = [(path, said) for path, said, made in things if scope.declared or made >= (scope.began or 0)]
    return ours, len(things) - len(ours)


def nothing_only_here(clone: Path) -> bool:
    """Whether a clone's remote has all that is in it. A repository's own settings can name programs that git
    would run, so one with such a setting is not asked."""
    try:
        settings = leftovers.git(clone, "config", "--local", "--name-only", "--list").split("\n")
        if any(re.match(r"(filter|include|includeif)\.", name.lower()) for name in settings):
            return False
        address = leftovers.git_ran(clone, "remote", "get-url", "origin").stdout.decode("utf-8", "replace").strip()
        if not re.match(r"(https?|ssh|git)://|[\w.-]+@[\w.-]+:", address):  # one on this machine may go too
            return False
        listed = leftovers.git(clone, "status", "--porcelain", "-z", "--ignored=matching", "--untracked-files=all")
        rows = [row for row in listed.split("\0") if row]
        changed = [row for row in rows if row[:2] != "!!" or not leftovers.BUILT_IN & set(row[3:].split("/"))]
        alone = leftovers.git(clone, "log", "--format=%h", "--branches", "--tags", "HEAD", "--not", "--remotes")
        stashed = leftovers.git(clone, "stash", "list")
    except (leftovers.LeftoversError, OSError):
        return False
    return not (changed or alone.strip() or stashed.strip())


def users_data(path: Path) -> str:
    """How many saved logins and synced visits a browser's profile holds; "" for none. Only counted: no
    address, name or password is read."""
    found: list[str] = []
    for words, name, query in COPIED:
        database = path / "Default" / name
        try:
            if not database.is_file() or leftovers.is_link((path / "Default").lstat()):
                continue
            # `immutable` takes no lock and writes no journal, so a browser still running is left alone.
            with contextlib.closing(sqlite3.connect(f"{database.as_uri()}?mode=ro&immutable=1", uri=True)) as opened:
                count = opened.execute(query).fetchone()[0]
        except (OSError, sqlite3.Error):
            continue
        if count:
            found.append(f"{count} {words}")
    return " and ".join(found)


def prove(name: str, path: Path, looked: Folder, project_has: Callable[[Path, int], bool]) -> tuple[str, bool]:
    """Why nobody has to answer for an entry, and whether it can be made again."""
    if leftovers.is_link(path.lstat()):
        return "a link; what it leads to stays", False
    if not (looked.files or looked.size or looked.links or looked.unread):
        return "empty", True
    if name.rsplit("/", 1)[-1] in leftovers.BUILT_IN:
        return "a command makes it again", True
    if name in OUTPUTS and not large_files(path):
        return "the harness's copy of what background commands printed", False
    if name.startswith(TEMP) and not (ONE_START.fullmatch(path.name) and (path / "Default").is_dir()):
        return "", False  # a profile with a name of its own may hold somebody's logins
    if name.startswith(TEMP) or (path / "Local State").is_file():
        return "a browser's profile", True
    if (path / ".git").is_dir() and nothing_only_here(path):
        return "a clone, and its remote has all of it", True
    if path.is_file() and project_has(path, looked.size):
        return "the project's git has it", True
    return "", False


def large_files(path: Path) -> dict[str, int]:
    files = leftovers.contents(path, sorted(leftovers.BUILT_IN)).files
    return {name: size for name, size in files if size > SMALL}


def held_by_project(scope: Scope) -> Callable[[Path, int], bool]:
    """Whether a file's content is in the repository this command runs in. Its objects are listed once."""
    known: list[tuple[str, set[str]]] = []

    def has(path: Path, size: int) -> bool:
        if size > SMALL:
            return False
        try:
            if not known:
                at = scope.worktree or Path.cwd()
                algorithm = leftovers.git(at, "rev-parse", "--show-object-format").strip()
                objects = leftovers.git(at, "rev-list", "--objects", "--no-object-names", "--all").split()
                known.append((algorithm, set(objects)))
            return bool(leftovers.content_ids(path, size, known[0][0]) & known[0][1])
        except (leftovers.LeftoversError, OSError):
            return False

    return has


def entries_now(scope: Scope) -> list[Entry]:
    rows = [row for folder in scope.folders for row in entry_rows(folder)]
    if scope.worktree:
        rows += ignored_in(scope.worktree)
    has = held_by_project(scope)
    found: list[Entry] = []
    for name, looked in rows:
        proof, again = prove(name, Path(looked.path), looked, has)
        size = (looked.files, looked.size, looked.newest)
        holds = users_data(Path(looked.path))
        entry = Entry(name, looked.path, *size, in_words(looked.kinds, 3), proof, again, holds=holds)
        if name in OUTPUTS and not proof and (large := large_files(Path(looked.path))):
            entry.large = sorted(large)
            named = (f"{file} {leftovers.readable_size(size)}" for file, size in large.items())
            entry.said = f"large: {leftovers.shown(list(named))}"
        found.append(entry)
    for path, said in declared_for(scope)[0]:
        name, looked = f"{TEMP}{path.name}", one_entry(path)
        proof, again = prove(name, path, looked, has)
        size = (looked.files, looked.size, looked.newest)
        words = f"{said.what}. {said.review}"
        proof = "" if scope.declared else proof
        kinds, holds = in_words(looked.kinds, 3), users_data(path)
        found.append(Entry(name, str(path), *size, kinds, proof, again, said=words, holds=holds))
    return found


def with_answers(scope: Scope) -> Record:
    """The record as it stands: old answers count for what has not changed since."""
    path = record_file(scope.key)
    record = load(path) if path.is_file() else Record(scope.key, scope.project)
    record.title = scope.title or record.title
    settled = [entry for entry in record.entries if entry.state]
    before = {entry.path: entry for entry in record.entries if not entry.state}
    now = entries_now(scope)
    for entry in now:
        old_one = before.get(entry.path)
        same = old_one and (old_one.files, old_one.size, old_one.newest) == (entry.files, entry.size, entry.newest)
        if old_one and entry.name in OUTPUTS:
            same = set(entry.large) <= set(old_one.large)
        if old_one and (same or entry.proof):
            entry.answer, entry.why, entry.place = old_one.answer, old_one.why, old_one.place
    record.entries = settled + now
    return record


# --- answers -------------------------------------------------------------------------------------


def not_kept_yet(source: Path, place: str) -> str:
    """Why a kept thing is not safe at its place yet; "" when it is."""
    target = Path(place).expanduser().resolve()
    if target.is_dir() and source.is_file():
        target /= source.name
    if not target.exists():
        return f"nothing is at {target}"
    if source.is_dir():
        names = [name for name, _ in leftovers.contents(source, sorted(leftovers.BUILT_IN)).files]
        if missing := [name for name in names if not (target / name).exists()]:
            return f"{len(missing)} files are not in {target}: {leftovers.shown(missing)}"
    if "_attachments" in target.parts:
        return ""  # plan-conveyor keeps large ones there, and git ignores them on purpose
    try:
        at = target.parent
        listed = leftovers.git(at, "ls-files", "--", str(target)).strip()
        open_there = leftovers.git(at, "status", "--porcelain", "--ignored", "--", str(target)).strip()
    except leftovers.LeftoversError as error:
        return f"{target} is in no repository: {error}"
    return "" if listed and not open_there else f"{target} is not committed"


def fits(pattern: str, name: str) -> bool:
    if name.startswith(TEMP) and not pattern.startswith(TEMP):
        return False  # another session may have made it, so no answer takes it along
    short = name.removeprefix("scratchpad/")
    return any(fnmatch.fnmatchcase(way, pattern) for way in (name, short))


def source_of(name: str, scope: Scope) -> Path | None:
    ways = [folder / at / name for folder in scope.folders for at in ("scratchpad", ".")]
    if scope.worktree:
        ways.append(scope.worktree / name.removeprefix("worktree/"))
    return next((way for way in ways if way.exists()), None)


def holding(pattern: str, entries: Sequence[Entry]) -> Entry | None:
    """The entry that `pattern` names something inside of, written from the entry's own folder or
    from any folder above it."""
    inner = pattern.removeprefix("scratchpad/").removesuffix("*").strip("/")
    for entry in entries:
        above = entry.name.removeprefix("scratchpad/").strip("/").split("/")
        leads = ("", *("/".join(above[start:]) + "/" for start in range(len(above))))
        if any(
            inner.startswith(lead) and (rest := inner.removeprefix(lead)) and (Path(entry.path) / rest).exists()
            for lead in leads
        ):
            return entry
    return None


def take_answers(record: Record, scope: Scope, answers: Sequence[str]) -> list[str]:
    """Writes the answers into the record. Returns what is wrong with them."""
    wrong: list[str] = []
    waiting = [entry for entry in record.entries if not entry.state]
    taken: set[str] = set()
    for text in answers:
        said = ANSWER.fullmatch(text.strip())
        if said is None or (said[1] == KEEP) != bool(said[3]):
            wrong.append(f"not an answer: {text!r} (keep <entry> -> <place>: <why>, drop <pattern>: <why>, ask …)")
            continue
        kind, pattern, place, why = said[1], said[2].strip().replace("\\", "/"), said[3] or "", said[4].strip()
        hit = [entry for entry in waiting if fits(pattern, entry.name)]
        if kind == KEEP and not hit and (source := source_of(pattern, scope)):
            record.kept = [row for row in record.kept if row["path"] != str(source)]
            record.kept.append({"name": pattern, "path": str(source), "place": full_place(place), "why": why})
        elif not hit and pattern != "*":
            outer = holding(pattern, waiting)
            wrong.append(
                f"{pattern} lies inside {outer.name}, and an answer takes a whole entry: answer {outer.name}, "
                "after keeping any part of it first with `keep <path> -> <place>: <why>`"
                if outer
                else f"nothing is called {pattern}"
            )
        elif kind == KEEP and len(hit) > 1:
            wrong.append(f"{pattern} is {len(hit)} entries: keep each at a place of its own")
        for entry in hit:
            if entry.path not in taken:
                taken.add(entry.path)
                entry.answer, entry.why, entry.place = kind, why, full_place(place)
    return wrong


def full_place(place: str) -> str:
    return str(Path(place).expanduser().resolve()) if place else ""


def warned(entry: Entry) -> str:
    return f"  !! holds {entry.holds}, likely the user's own" if entry.holds else ""


def still_open(record: Record) -> list[str]:
    """What keeps a record from being settled, a line each."""
    waiting = [entry for entry in record.entries if not entry.state]
    found = [
        f"no answer: {entry.name}  {leftovers.readable_size(entry.size)}  {day(entry.newest)}  {entry.kinds}"
        + (f"  ({entry.said})" if entry.said else "")
        + warned(entry)
        for entry in waiting
        if not (entry.answer or entry.proof)
    ]
    found += [
        f"`ask` leaves a thing where it is, and {entry.name} goes with its worktree: move it to the scratch folder"
        " first, and `ask` it there"
        for entry in waiting
        if entry.answer == ASK and entry.name.startswith("worktree/")
    ]
    keeps = [(e.name, e.path, e.place) for e in waiting if e.answer == KEEP]
    keeps += [(row["name"], row["path"], row["place"]) for row in record.kept if Path(row["path"]).exists()]
    return found + [f"not kept yet: {name}: {why}" for name, at, to in keeps if (why := not_kept_yet(Path(at), to))]


def say(waits: Sequence[str]) -> None:
    for wait in waits[:LISTED]:
        print(wait)
    if len(waits) > LISTED:
        print(f"and {len(waits) - LISTED} more (`list` sums them up)")


def one_level_deeper(entry: Entry) -> list[str]:
    """What lies in a folder that is large or mixed, where one line would hide the thing worth keeping: each
    folder in it, and the loose files by kind."""
    path = Path(entry.path)
    mixed = "," in entry.kinds
    if entry.answer or entry.proof or not path.is_dir() or not (mixed or entry.size > SMALL):
        return []
    if entry.kinds.startswith((CLONE, PROFILE)) and not mixed:
        return []
    folders: list[tuple[int, str]] = []
    loose: dict[str, list[tuple[str, int]]] = {}
    for inner in sorted(path.iterdir()):
        looked = one_entry(inner)
        if inner.is_dir() or leftovers.is_link(inner.lstat()):
            words = f"{inner.name}/  {in_words(looked.kinds, 3)}"
            folders.append((looked.size, words))
        else:
            loose.setdefault(kind_of(inner.name, set(), set()), []).append((inner.name, looked.size))
    folders.sort(key=lambda row: -row[0])
    lines = [f"    {leftovers.readable_size(size)}  {words}" for size, words in folders[:DEEPER]]
    if len(folders) > DEEPER:
        lines.append(f"    and {len(folders) - DEEPER} more folders")
    for kind, rows in loose.items():
        size = leftovers.readable_size(sum(size for _, size in rows))
        lines.append(f"    {size}  {len(rows)} {kind}: {leftovers.shown([name for name, _ in rows])}")
    return lines


def show_list(args: argparse.Namespace) -> int:
    scope = scope_of(args)
    record = with_answers(scope)
    waiting = [entry for entry in record.entries if not entry.state]
    # What is open comes first, folders before loose files, since a folder says less by its name.
    waiting.sort(key=lambda e: (not e.holds, bool(e.answer or e.proof), Path(e.path).is_file(), -e.size))
    for entry in waiting[:LISTED]:
        said = f"{entry.answer}: {entry.why}" if entry.answer else entry.proof or "no answer yet"
        said += f"; {entry.said}" if entry.said else ""
        size = leftovers.readable_size(entry.size)
        print(f"{size}  {day(entry.newest)}  {entry.name}  {entry.kinds}  [{said}]{warned(entry)}")
        for line in one_level_deeper(entry):
            print(line)
    by_kind: dict[str, list[Entry]] = {}
    for entry in waiting[LISTED:]:
        kind = entry.kinds.split(" (")[0].rsplit(" ", 1)[0] if not (entry.answer or entry.proof) else "settled"
        by_kind.setdefault(kind, []).append(entry)
    for kind, entries in by_kind.items():
        names = [entry.name.removeprefix("scratchpad/") for entry in entries]
        size = leftovers.readable_size(sum(entry.size for entry in entries))
        print(f"and {len(entries)} more, {kind}, {size}: {leftovers.shown(names)}")
    if older := declared_for(scope)[1]:
        print(f"{older} declared things in the temp folder are older than this session and stay (`old` counts them)")
    waits = still_open(record)
    print(f"{len(waits)} open" if waits else "nothing is open")
    return 0


def answer(args: argparse.Namespace) -> int:
    scope = scope_of(args)
    record = with_answers(scope)
    if wrong := take_answers(record, scope, args.answers):
        raise Refused(*wrong)
    path = save(record)
    waits = still_open(record)
    say(waits)
    print(f"{len(waits)} open" if waits else f"every entry has an answer: {path}")
    return 1 if waits else 0


def check(args: argparse.Namespace) -> int:
    waits = still_open(with_answers(scope_of(args)))
    say(waits)
    return 1 if waits else 0


# --- taking away ---------------------------------------------------------------------------------


def other_processes() -> list[Any] | None:
    """All but this command and the shells it was started from, which name the folder too."""
    processes = leftovers.running_processes()
    parents = {process.pid: process.parent for process in processes or ()}
    line, pid = set[int](), os.getpid()
    while pid and pid not in line:
        line.add(pid)
        pid = parents.get(pid, 0)
    return None if processes is None else [process for process in processes if process.pid not in line]


def somebody_else(scope: Scope, others: Sequence[Any] | None) -> str:
    """Who uses the folders besides the session that asks. That one counts only for its own."""
    if others is None:
        return "the running processes could not be listed"
    running = leftovers.running_sessions()
    asking = os.environ.get(leftovers.SESSION, "")
    if running and scope.key == asking:
        running = {session: said for session, said in running.items() if session != asking}
    if not scope.folders:
        return ""
    sessions = sessions_of(projects_folder(), running)
    for folder in scope.folders:
        looked = Folder(str(folder), owners=sessions.owners.get(leftovers.fold(folder), []))
        if user := used_by(folder, looked, sessions, others):
            return f"{folder}: {user}"
    return ""


def busy(entry: Entry, others: Sequence[Any]) -> str:
    """Who may be using a declared thing. Only Windows refuses to move what is open, so elsewhere it has to have
    been quiet for an hour."""
    if user := process_in(Path(entry.path), others):
        return user
    return "written to within the hour" if not leftovers.WINDOWS and time.time() - entry.newest < HOUR else ""


def put_away(entry: Entry, record: Record) -> str:
    """Holds an entry or deletes it. Returns what was in the way."""
    path = Path(entry.path)
    facts = path.lstat()
    going = path.with_name(f"{leftovers.GOING}{path.name}")
    try:
        path.rename(going)  # on Windows this fails while anybody uses it
    except OSError as error:
        return f"something uses it: {error.strerror}"
    if entry.again or entry.size > SMALL:
        if stat.S_ISDIR(facts.st_mode) and not leftovers.is_link(facts):
            kept = leftovers.delete(leftovers.long(going))
        else:
            kept = remove_file(going)
        entry.state = GONE
        return f"{len(kept)} files stay in {going}: {leftovers.shown(kept)}" if kept else ""
    target = state_folder("held") / f"{today().isoformat()}-{record.key}" / entry.name
    while os.path.lexists(target):
        target = target.with_name(target.name + "-again")
    leftovers.long(target).parent.mkdir(parents=True, exist_ok=True)
    try:
        move(leftovers.long(going), leftovers.long(target))
    except OSError as error:
        going.rename(path)
        return f"could not be moved: {error}"
    entry.state, entry.held_at = HELD, str(target)
    entry.until = (today() + timedelta(days=HELD_DAYS)).isoformat()
    return ""


def remove_file(path: Path) -> list[str]:
    try:
        path.unlink()
    except OSError as error:
        return [f"{path.name}: {error.strerror}"]
    return []


def move(source: Path, target: Path) -> None:
    try:
        source.rename(target)
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
        shutil.move(source, target)  # the state folder is on another disk


def empty_held() -> None:
    """Whatever has lain there for its time goes, whoever put it there."""
    for folder in sorted(state_folder("held").glob("????-??-??-*")):
        if date.fromisoformat(folder.name[:10]) + timedelta(days=HELD_DAYS) < today():
            kept = leftovers.delete(leftovers.long(folder))
            print(f"gone after {HELD_DAYS} days: {folder}" + (f"; {len(kept)} files stay" if kept else ""))


def in_all(entries: Sequence[Entry], folder: Path) -> str:
    """What one `apply` did, in the line that `sessions.py close` shows."""
    gone, held = ([entry for entry in entries if entry.state == state] for state in (GONE, HELD))
    parts = [f"{len(gone)} gone, {leftovers.readable_size(sum(entry.size for entry in gone))}"] if gone else []
    if held:
        size = leftovers.readable_size(sum(entry.size for entry in held))
        parts.append(f"{len(held)} held until {held[0].until}, {size}, in {folder}")
    return f"in all: {'; '.join(parts)}" if parts else ""


def apply(args: argparse.Namespace) -> int:
    scope = scope_of(args)
    record = with_answers(scope)
    if waits := still_open(record):
        raise Refused(*waits[:LISTED], *([f"and {len(waits) - LISTED} more"] if len(waits) > LISTED else []))
    others = other_processes()
    if user := somebody_else(scope, others):
        raise Refused(user)
    mine = scope.key == os.environ.get(leftovers.SESSION, "")
    save(record)
    failed = 0
    waiting = [entry for entry in record.entries if not entry.state]
    for entry in waiting:
        # What lies beside the scratchpad belongs to the harness while the session runs.
        if entry.answer == ASK or (mine and "/" not in entry.name):
            print(f"stays: {entry.path}" + (f" ({entry.why})" if entry.why else ""))
            continue
        declared = entry.name.startswith(TEMP)
        problem = (busy(entry, others or ()) if declared else "") or put_away(entry, record)
        save(record)
        if declared and problem and not entry.state:  # another session's, most likely, and no fault of this one
            print(f"stays: {entry.path} ({problem})" + warned(entry))
            continue
        failed += bool(problem)
        said = f"held until {entry.until}" if entry.state == HELD else entry.state or "stays"
        print(f"{said}: {entry.path}" + (f": {problem}" if problem else "") + warned(entry))
    if not mine:
        for folder in (at for top in scope.folders for at in (top / "scratchpad", top)):
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
    empty_held()
    if line := in_all(waiting, state_folder("held") / f"{today().isoformat()}-{record.key}"):
        print(line)
    return 1 if failed else 0


def dropped(args: argparse.Namespace) -> int:
    here = client_of(harvest.project_slug(Path.cwd()))
    hidden = found = 0
    for path in sorted(state_folder("closings").glob("*.json"), reverse=True):
        record = load(path)
        rows = [e for e in record.entries if e.state and args.word.lower() in f"{e.name} {e.why} {e.place}".lower()]
        if rows and client_of(record.project) not in ("", here):
            hidden += len(rows)
            continue
        for entry in rows:
            found += 1
            there = entry.state == HELD and os.path.lexists(leftovers.long(Path(entry.held_at)))
            now = f"until {entry.until} in {entry.held_at}" if there else "gone"
            kept = f"; kept as {entry.place}" if entry.place else ""
            print(f"{path.name[:10]}  {entry.name}  ({entry.why or entry.proof}): {now}{kept}")
    print(f"{found} found" + (f"; {hidden} of a client's sessions, not shown" if hidden else ""))
    return 0 if found else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, act, words in (
        ("list", show_list, "what this session made outside the project, and what is still open"),
        ("answer", answer, "keep, drop or ask, each with a reason"),
        ("check", check, "exits 1 while something is open"),
        ("apply", apply, "take away what was answered for"),
    ):
        one = commands.add_parser(name, help=words)
        if name == "answer":
            one.add_argument(
                "answers",
                nargs="+",
                metavar="ANSWER",
                help="such as: drop *.py: one-off probes (an entry as `list` names it)",
            )
        whose = one.add_mutually_exclusive_group()
        whose.add_argument("--session", metavar="ID", help="another session than this one")
        whose.add_argument("--folder", type=Path, help="this scratch folder, whoever had it")
        whose.add_argument("--declared", action="store_true", help="all that is declared, for when the user agreed")
        one.add_argument("--worktree", type=Path, help="with the ignored files in this worktree")
        one.add_argument("--root", type=Path, action="append", help="where scratch folders lie")
        one.set_defaults(act=act)
    gone = commands.add_parser("dropped", help="what became of a thing that was dropped")
    gone.add_argument("word", help="a part of its name or of the reason")
    gone.set_defaults(act=dropped)
    one = commands.add_parser("old", help="what lies in the scratch folders of all sessions; deletes nothing")
    one.add_argument("folder", nargs="?", type=Path, help="one folder, to see each entry in it")
    one.add_argument(
        "--root", type=Path, action="append", help="where scratch folders lie; may be given more than once"
    )
    one.add_argument("--json", action="store_true", help="machine-readable, every row")
    one.set_defaults(act=old)
    args = parser.parse_args(argv)
    try:
        return args.act(args)
    except Refused as refusal:
        for reason in refusal.args:
            print(f"not done: {reason}", file=sys.stderr)
        return 1
    except (OSError, leftovers.LeftoversError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):  # a Windows pipe defaults to the console's code page
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
