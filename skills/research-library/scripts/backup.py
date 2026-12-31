#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""A small, verified backup of the library's roots (and any other folder) to a drive named by its label.

    backup.py status                            what is a source, where each destination is now, what is backed up
    backup.py add-source NAME PATH              a folder to back up
    backup.py register-roots                    every library root becomes a source (idempotent)
    backup.py add-destination LABEL [--folder F] [--keep N]
    backup.py run [--dry-run] [--source NAME]   mirror new and changed files; what a run replaces or no longer
                                                finds at the source is moved to a dated history folder, never deleted
    backup.py verify [--source NAME] [--sample N | --full]    a restore test: files are copied back out of the
                                                backup to a temporary folder and compared by sha256
    backup.py register-transcripts LABEL [--home PATH --as SUFFIX]
                                                every agent harness's conversations become sources of the set
                                                `transcripts`, which is an archive: nothing is ever removed
    backup.py run --set transcripts             only that set

The config is `backup.toml` beside the library's `roots.toml` (`~/.config/research-library/` on every
OS). Destinations are volume LABELS, never drive letters: a letter changes when drives are plugged in
a different order, a label does not. A verified run is recorded in `backup-state.json` in the state
directory (`~/.local/state/research-library/`), which `library.py roots`, `check` and `ask` read to
say "backed up" or "NOT BACKED UP". Files are only ever written under a destination's own backup
folder; the only deletion is the pruning of old history folders beyond `keep`.

A source marked `archive` differs: a file deleted at the source stays in `current/`, a file that only
grew is replaced, any other earlier version goes to history, and `keep` never prunes it.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import random
import shutil
import sqlite3
import sys
import tempfile
import tomllib
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _sibling(name: str) -> Any:
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().with_name(f"{name}.py"))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


library = _sibling("library")
transcripts = _sibling("transcripts")
SKIP_NAMES = {".part"}
HISTORY = "_history"
MTIME_SLACK = 2.0  # seconds: FAT and exFAT keep two-second times
SQLITE_SUFFIXES = {".db", ".sqlite", ".vscdb"}
TRANSCRIPTS = "transcripts"
TRANSCRIPTS_FOLDER = "_backups/agent-transcripts"


class BackupError(Exception):
    pass


def config_path() -> Path:
    return library.roots_config_path().with_name("backup.toml")


def state_path() -> Path:
    return library.state_dir() / "backup-state.json"


def _read_config() -> dict[str, list[dict[str, Any]]]:
    path = config_path()
    if not path.is_file():
        return {"source": [], "destination": []}
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return {"source": list(data.get("source", [])), "destination": list(data.get("destination", []))}


def _write_config(data: dict[str, list[dict[str, Any]]]) -> None:
    lines = ["# research-library backup: folders to copy, and the drives (by label) that receive them.\n"]
    for kind in ("source", "destination"):
        for item in data[kind]:
            # a JSON string, number, boolean or list of strings is also a TOML one
            fields = "".join(f"{key} = {json.dumps(value, ensure_ascii=False)}\n" for key, value in item.items())
            lines.append(f"\n[[{kind}]]\n{fields}")
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(lines), encoding="utf-8", newline="\n")


volume_labels = library.volume_labels


def _destination_dir(dest: dict[str, Any], source: str, labels: dict[str, Path]) -> Path | None:
    drive = labels.get(dest["label"])
    return None if drive is None else drive / dest.get("folder", "backups") / source


def _files(root: Path) -> Iterator[tuple[str, Path]]:
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file() or path.suffix in SKIP_NAMES:
            continue
        yield path.relative_to(root).as_posix(), path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _same(source: Path, copy: Path) -> bool:
    a, b = source.stat(), copy.stat()
    return a.st_size == b.st_size and abs(a.st_mtime - b.st_mtime) <= MTIME_SLACK


def _lookup(config: dict[str, list[dict[str, Any]]], names: str | None) -> list[dict[str, Any]]:
    sources = [s for s in config["source"] if names in (None, s["name"])]
    if not sources:
        raise BackupError("no such source" if names else "no sources: `add-source` or `register-roots` first")
    return sources


def _check_apart(source: Path, drive: Path) -> None:
    if source.exists() and drive.exists() and source.stat().st_dev == drive.stat().st_dev:
        raise BackupError(f"{source} and {drive} are on the same volume: a copy there is not a backup")


def _is_database(path: Path) -> bool:
    if path.suffix not in SQLITE_SUFFIXES:
        return False
    with path.open("rb") as handle:
        return handle.read(16) == b"SQLite format 3\x00"


def _database_mtime(path: Path) -> float:
    """A database in WAL mode changes in its `-wal` file first. An empty one holds nothing, and reading
    the database is enough to create it, so it does not count."""
    wal = path.with_name(path.name + "-wal")
    written = [wal] if wal.is_file() and wal.stat().st_size else []
    return max(p.stat().st_mtime for p in (path, *written))


def _snapshot(path: Path, to: Path) -> None:
    """One consistent copy of a database that its owner may be writing to."""
    changed = _database_mtime(path)
    to.unlink(missing_ok=True)
    source = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
    try:
        target = sqlite3.connect(to)
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()
    os.utime(to, (changed, changed))


def _digest_start(path: Path, length: int) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while length > 0 and (block := handle.read(min(length, 1 << 20))):
            digest.update(block)
            length -= len(block)
    return digest.hexdigest()


def _grew(old: Path, new: Path) -> bool:
    """Whether `new` is `old` with more written after it, so replacing `old` loses nothing."""
    length = old.stat().st_size
    return new.stat().st_size >= length and _digest_start(new, length) == _sha256(old)


def _source_files(source: dict[str, Any]) -> Iterator[tuple[str, Path]]:
    origin = Path(source["path"])
    return transcripts.files(origin, source["include"]) if "include" in source else _files(origin)


def run_one(source: dict[str, Any], dest: dict[str, Any], labels: dict[str, Path], dry_run: bool) -> dict[str, Any]:  # noqa: C901
    origin = Path(source["path"])
    archive = bool(source.get("archive"))
    target = _destination_dir(dest, source["name"], labels)
    if target is None:
        raise BackupError(f"destination {dest['label']} is not connected")
    result = {"source": source["name"], "destination": dest["label"], "copied": 0, "bytes": 0, "kept": 0, "retired": 0}
    if not origin.is_dir():
        if archive:  # a harness removed, or a distro switched off: the archive keeps what it has
            return {**result, "missing": True}
        raise BackupError(f"source {source['name']} is not there: {origin}")
    _check_apart(origin, labels[dest["label"]])
    current = target / "current"
    stamp = datetime.now(UTC).strftime("%Y-%m-%d-%H%M%S-%f")
    wanted: set[str] = set()
    failed: list[str] = []
    for relative, path in _source_files(source):
        wanted.add(relative)
        copy = current / relative
        partial = copy.with_name(copy.name + ".part")
        try:
            database = archive and _is_database(path)
            if copy.is_file() and (
                abs(copy.stat().st_mtime - _database_mtime(path)) <= MTIME_SLACK if database else _same(path, copy)
            ):
                result["kept"] += 1
                continue
            size = path.stat().st_size
            if not dry_run:
                copy.parent.mkdir(parents=True, exist_ok=True)
                if database:
                    _snapshot(path, partial)
                else:
                    shutil.copy2(path, partial)
                if copy.is_file() and not (archive and not database and _grew(copy, partial)):
                    _retire(copy, target / HISTORY / stamp / relative)
                    result["retired"] += 1
                partial.replace(copy)
            result["copied"] += 1
            result["bytes"] += size
        except (OSError, sqlite3.Error) as error:
            # one file held open or gone must not stop the rest
            failed.append(f"{relative}: {error}")
            partial.unlink(missing_ok=True)
    if current.is_dir() and not archive:
        for relative, path in list(_files(current)):
            if relative not in wanted:
                result["retired"] += 1
                if not dry_run:
                    _retire(path, target / HISTORY / stamp / relative)
    if not dry_run and not archive:
        _prune_history(target / HISTORY, int(dest.get("keep", 3)))
    if failed:
        result["failed"] = failed
    return result


def _retire(path: Path, to: Path) -> None:
    to.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), to)


def _prune_history(history: Path, keep: int) -> None:
    if history.is_dir():
        dated = sorted(p for p in history.iterdir() if p.is_dir())
        for old in dated[: max(0, len(dated) - keep)]:
            shutil.rmtree(old, ignore_errors=True)


def _database_opens(path: Path) -> bool:
    try:
        connection = sqlite3.connect(path)
        try:
            return connection.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally:
            connection.close()
    except sqlite3.Error:
        return False


def _restores(original: Path, copy: Path, scratch: Path, archive: bool) -> bool | None:
    """Copy one file back out and check it. None when the source has changed too much to compare."""
    restored = scratch / "restored"
    if archive and _is_database(copy):
        # a snapshot is not byte for byte its source, so the test is that it opens and checks out
        if abs(copy.stat().st_mtime - _database_mtime(original)) > MTIME_SLACK:
            return None
        shutil.copyfile(copy, restored)
        return _database_opens(restored)
    same = _same(original, copy)
    if not same and not (archive and original.stat().st_size >= copy.stat().st_size):
        return None
    shutil.copyfile(copy, restored)
    if same:
        return _sha256(restored) == _sha256(original)
    # still being written: the copy must be the start of the source
    return True if _digest_start(original, restored.stat().st_size) == _sha256(restored) else None


def verify_one(
    source: dict[str, Any], dest: dict[str, Any], labels: dict[str, Path], sample: int | None
) -> dict[str, Any]:
    """Restore test: copy files out of the backup into a temporary folder and compare their sha256 with
    the source's. A file changed at the source since the backup is skipped, not counted as bad."""
    origin = Path(source["path"])
    archive = bool(source.get("archive"))
    target = _destination_dir(dest, source["name"], labels)
    if target is None:
        raise BackupError(f"destination {dest['label']} is not connected")
    present = list(_files(target / "current"))
    if sample is not None:
        present = random.sample(present, len(present))
    bad: list[str] = []
    checked = skipped = deleted = 0
    with tempfile.TemporaryDirectory() as scratch:
        for relative, copy in present:
            if checked == sample:
                break
            original = origin / relative
            if not original.is_file():
                skipped += 1
                deleted += 1
                continue
            outcome = _restores(original, copy, Path(scratch), archive)
            if outcome is None:
                skipped += 1
                continue
            checked += 1
            if not outcome:
                bad.append(relative)
    # an archive whose every source file is gone has nothing left to compare with, which is its purpose
    ok = not bad and (checked > 0 or (archive and deleted > 0 and deleted == skipped))
    return {
        "source": source["name"],
        "destination": dest["label"],
        "checked": checked,
        "skipped": skipped,
        "bad": bad,
        "ok": ok,
    }


def _record(source: dict[str, Any], dest: dict[str, Any], files: int) -> None:
    state: dict[str, Any] = {"sources": {}}
    if state_path().is_file():
        state = json.loads(state_path().read_text(encoding="utf-8"))
    key = str(Path(source["path"]).resolve()).casefold()
    state.setdefault("sources", {})[key] = {
        "name": source["name"],
        "verified": datetime.now(UTC).date().isoformat(),
        "destination": dest["label"],
        "files": files,
    }
    state_path().parent.mkdir(parents=True, exist_ok=True)  # the state directory is no longer the config's
    state_path().write_text(json.dumps(state, indent=1), encoding="utf-8", newline="\n")


def _discover(config: dict[str, list[dict[str, Any]]], home: Path, suffix: str) -> list[str]:
    """Add a source for each harness under `home` that has none, and give known ones today's patterns."""
    added = []
    for harness, base, include in transcripts.find(home):
        known = next((s for s in config["source"] if s["path"] == str(base)), None)
        if known is not None:
            known["include"] = include
            continue
        name = f"{harness}-{suffix}" if suffix else harness
        if any(s["name"] == name for s in config["source"]):
            raise BackupError(f"{name} is a source already, at another path: give this home its own `--as` suffix")
        config["source"].append(
            {
                "name": name,
                "path": str(base),
                "set": TRANSCRIPTS,
                "archive": True,
                "home": str(home),
                "suffix": suffix,
                "include": include,
            }
        )
        added.append(name)
    return added


def _record_run(results: list[dict[str, Any]]) -> None:
    """The last run's outcome, for a scheduled run that has no console."""
    path = state_path().with_name("backup-last-run.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"finished": datetime.now(UTC).isoformat(timespec="seconds"), "results": results}
    path.write_text(json.dumps(record, indent=1), encoding="utf-8", newline="\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("register-roots")
    add_source = sub.add_parser("add-source")
    add_source.add_argument("name")
    add_source.add_argument("path")
    register = sub.add_parser("register-transcripts")
    register.add_argument("label")
    register.add_argument("--home", help="a home directory to search (default: yours)")
    register.add_argument("--as", dest="suffix", default="", help="suffix for the sources of another home")
    register.add_argument("--folder", default=TRANSCRIPTS_FOLDER)
    add_dest = sub.add_parser("add-destination")
    add_dest.add_argument("label")
    add_dest.add_argument("--folder", default="backups")
    add_dest.add_argument("--keep", type=int, default=3, help="dated history folders kept (default 3)")
    for name in ("run", "verify"):
        item = sub.add_parser(name)
        item.add_argument("--source")
        item.add_argument("--destination")
        item.add_argument("--set", help="only the sources of one set, such as `transcripts`")
        if name == "run":
            item.add_argument("--dry-run", action="store_true")
            item.add_argument("--no-verify", action="store_true", help="skip the restore test after the copy")
        else:
            item.add_argument("--sample", type=int, default=25)
            item.add_argument("--full", action="store_true")
    args = parser.parse_args(argv)
    config = _read_config()
    labels = volume_labels()
    try:
        payload = _dispatch(args, config, labels)
    except BackupError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(payload, indent=1, default=str))
    return 0 if payload.get("ok", True) else 2


def _dispatch(  # noqa: C901 — one branch per command
    args: argparse.Namespace, config: dict[str, list[dict[str, Any]]], labels: dict[str, Path]
) -> dict[str, Any]:
    if args.command == "add-source":
        path = Path(args.path).expanduser()
        if not path.is_absolute():
            raise BackupError("a source is a full path")
        if any(s["name"] == args.name for s in config["source"]):
            raise BackupError(f"{args.name} is a source already")
        config["source"].append({"name": args.name, "path": str(path)})
        _write_config(config)
        return {"added": args.name}
    if args.command == "register-roots":
        added = []
        for root in library.configured_roots():
            if not any(Path(s["path"]) == root.path for s in config["source"]):
                config["source"].append({"name": f"library-{root.name}", "path": str(root.path)})
                added.append(root.name)
        _write_config(config)
        if not args.json:
            print(f"registered {', '.join(added) or 'nothing new'} as backup sources")
        return {"registered": added}
    if args.command == "register-transcripts":
        if args.label not in labels:
            raise BackupError(f"no connected volume is labelled {args.label}; connected: {', '.join(labels) or 'none'}")
        home = Path(args.home).expanduser() if args.home else Path.home()
        if not home.is_dir():
            raise BackupError(f"no such home directory: {home}")
        added = _discover(config, home, args.suffix)
        if not any(d["label"] == args.label and d.get("set") == TRANSCRIPTS for d in config["destination"]):
            config["destination"].append({"label": args.label, "folder": args.folder, "set": TRANSCRIPTS})
        _write_config(config)
        if not args.json:
            print(f"registered {', '.join(added) or 'nothing new'} as transcript sources")
        return {"registered": added}
    if args.command == "add-destination":
        if args.label not in labels:
            raise BackupError(f"no connected volume is labelled {args.label}; connected: {', '.join(labels) or 'none'}")
        if any(d["label"] == args.label and not d.get("set") for d in config["destination"]):
            raise BackupError(f"{args.label} is a destination already")
        config["destination"].append({"label": args.label, "folder": args.folder, "keep": args.keep})
        _write_config(config)
        return {"added": args.label, "drive": str(labels[args.label])}
    if args.command == "status":
        return _status(args, config, labels)
    if args.command == "run" and args.set == TRANSCRIPTS:
        # a harness installed since registration is picked up without anybody registering it
        homes = {(s["home"], s.get("suffix", "")) for s in config["source"] if "home" in s}
        added = [n for home, suffix in sorted(homes) for n in _discover(config, Path(home), suffix)]
        if added and not args.dry_run:
            _write_config(config)
    sources = [s for s in _lookup(config, args.source) if args.set in (None, s.get("set"))]
    dests = [d for d in config["destination"] if args.destination in (None, d["label"])]
    # a destination serves one set: transcripts go only to theirs, and nothing else lands there
    pairs = [(s, d) for s in sources for d in dests if s.get("set") == d.get("set")]
    if not pairs:
        raise BackupError("no source with a destination: `add-destination LABEL` or `register-transcripts LABEL`")
    results = []
    for source, dest in pairs:
        if args.command == "run":
            outcome = run_one(source, dest, labels, args.dry_run)
            if not args.dry_run and not args.no_verify and not outcome.get("missing"):
                check = verify_one(source, dest, labels, 25)
                outcome["verified"] = check["ok"]
                if check["ok"] and not outcome.get("failed"):
                    _record(source, dest, outcome["kept"] + outcome["copied"])
            if outcome.get("failed"):
                outcome["ok"] = False
        else:
            outcome = verify_one(source, dest, labels, None if args.full else args.sample)
            if outcome["ok"]:
                _record(source, dest, outcome["checked"])
        results.append(outcome)
        if not args.json:
            print(json.dumps(outcome))
    if args.command == "run" and not args.dry_run:
        _record_run(results)
    return {"results": results, "ok": all(r.get("ok", r.get("verified", True)) for r in results)}


def _status(
    args: argparse.Namespace, config: dict[str, list[dict[str, Any]]], labels: dict[str, Path]
) -> dict[str, Any]:
    state = json.loads(state_path().read_text(encoding="utf-8")) if state_path().is_file() else {}
    rows = []
    for source in config["source"]:
        saved = state.get("sources", {}).get(str(Path(source["path"]).resolve()).casefold(), {})
        rows.append(
            {
                "source": source["name"],
                "path": source["path"],
                "backed_up": saved.get("verified", ""),
                "to": saved.get("destination", ""),
            }
        )
    drives = [
        {"label": d["label"], "connected": d["label"] in labels, "drive": str(labels.get(d["label"], ""))}
        for d in config["destination"]
    ]
    if not args.json:
        for row in rows:
            done = f"backed up {row['backed_up']} to {row['to']}" if row["backed_up"] else "NOT BACKED UP"
            print(f"{row['source']:<24} {done}")
        for d in drives:
            print(f"destination {d['label']}: {'connected at ' + d['drive'] if d['connected'] else 'NOT CONNECTED'}")
        if not rows:
            print("no sources: `register-roots` adds the library's roots")
    return {"sources": rows, "destinations": drives, "connected_volumes": {k: str(v) for k, v in labels.items()}}


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
