"""What did sessions leave in their scratch folders, and may it go?

    python3 closing.py old                 # every scratch folder: whose, in use or not, what kinds of files
    python3 closing.py old <folder>        # one folder: each entry with its kind, size and date
    python3 closing.py old --root <path>   # look here instead of where Claude Code puts them
    python3 closing.py old --json

`old` deletes nothing and has no option to. Each folder gets the first of these that holds:

    in use          a running process works in it or has it in its command, or a running session has it
                    as its own scratch folder
    written today   something in it changed within a day
    free            neither; whether it may go is for a person to say

Whose folder it is comes from what Claude Code told the session at its start, and not from the folder's
name: a conversation that goes on under a new session id keeps the folder of the old one. A folder that a
running session names in a command, without owning it, is marked `named by`. When the running sessions or
processes cannot be listed, nothing is called free. A program that only holds a file open, without
working there, is not seen. If a running session does not say which folder is its own, no folder without a
known owner is called free.

Folders of sessions under a client's root (plan-conveyor's config, [activity]) are counted, not listed. One
whose session is not known is listed with "owner not known".

Reads the scratch folders, the transcripts under ~/.claude/projects, `claude agents --json` and the process
table. Writes nothing. Stdlib only.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

# Standalone scripts importing their siblings by bare name: Python puts the script's folder on the path.
import harvest  # pyrefly: ignore[missing-import]
import leftovers  # pyrefly: ignore[missing-import]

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
CLONE, PROFILE, AGAIN = "clones", "browser profiles", "environments and caches"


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


def roots() -> list[Path]:
    """Where Claude Code puts scratch folders: `claude` on Windows and `claude-<user id>` elsewhere."""
    temp = Path(os.path.realpath(tempfile.gettempdir()))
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


class Seen(NamedTuple):
    folders: list[str]  # folded, as the session was told
    named: set[str]
    title: str


def read_transcript(path: Path, whole: bool) -> Seen:
    """A running session's is read to its end, since one that was opened again is told a new folder."""
    folders: list[str] = []
    named: set[str] = set()
    title = b""
    read = 0
    with path.open("rb") as lines:
        for line in lines:
            read += len(line)
            if folder := told_folder(line):
                folders.append(folder)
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
    return Seen(folders, named, words)


@dataclass
class Sessions:
    owners: dict[str, list[Owner]]  # by the folded path of the scratch folder
    by_id: dict[str, Owner]
    named: dict[str, list[str]]  # by the folder's own name, the running sessions that name it
    running: Mapping[str, tuple[str, str]] | None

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
    if not folder.owners and (silent := sessions.silent()):
        return f"it may be the one of a running session that does not say which is its own: {leftovers.shown(silent)}"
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


def entry_rows(path: Path) -> list[tuple[str, Folder]]:
    """Each entry of the scratchpad, and of the folder beside it, looked into by itself."""
    pad = path / "scratchpad"
    rows: list[tuple[str, Folder]] = []
    for base in (path, pad) if pad.is_dir() else (path,):
        for row in sorted(base.iterdir()):
            facts = row.lstat()
            if row == pad:
                continue
            name = row.relative_to(path).as_posix()
            if leftovers.is_link(facts):
                rows.append((name, Folder(str(row), newest=facts.st_mtime, kinds={"link": Group(1, 0)})))
            elif row.is_dir():
                inner = look_into(row)
                if row.name in leftovers.BUILT_IN:
                    inner.kinds = {AGAIN: Group(inner.files, inner.size)}
                elif (row / ".git").is_dir():
                    history = look_into(row / ".git")  # which `contents` leaves out of a checkout
                    inner.files, inner.size = inner.files + history.files, inner.size + history.size
                    inner.newest = max(inner.newest, history.newest)
                    inner.kinds = {CLONE: Group(inner.files, inner.size)}
                rows.append((name, inner))
            else:
                kinds = {kind_of(name, set(), set()): Group(1, facts.st_size)}
                rows.append(
                    (name, Folder(str(row), "", files=1, size=facts.st_size, newest=facts.st_mtime, kinds=kinds))
                )
    return sorted(rows, key=lambda row: -row[1].size)


def old(args: argparse.Namespace) -> int:
    projects = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    if args.folder and not args.folder.is_dir():
        print(f"error: no folder {args.folder}", file=sys.stderr)
        return 1
    paths = [args.folder.resolve()] if args.folder else [p for r in args.root or roots() for p in scratch_folders(r)]
    sessions = sessions_of(projects, leftovers.running_sessions())
    folders = survey(paths, sessions, leftovers.running_processes())
    clients = client_slugs()
    ours = [folder for folder in folders if not of_a_client(folder, clients)]
    hidden = len(folders) - len(ours)
    if args.json:
        print(json.dumps({"folders": [asdict(folder) for folder in ours], "under_a_client": hidden}, indent=1))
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
    empty = Counter(folder.status for folder in ours if not (folder.files or folder.size))
    print(
        f"{len(full)} folders with files, {leftovers.readable_size(sum(folder.size for folder in full))};"
        f" {empty.total()} empty, {empty[IN_USE]} of them in use"
        + (f"; {hidden} of sessions under a client's root, not listed" if hidden else "")
        + ". Nothing was deleted."
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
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
    except OSError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):  # a Windows pipe defaults to the console's code page
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
