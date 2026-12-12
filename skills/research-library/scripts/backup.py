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

The config is `backup.toml` beside the library's `roots.toml` (`~/.config/research-library/` on every
OS). Destinations are volume LABELS, never drive letters: a letter changes when drives are plugged in
a different order, a label does not. A verified run is recorded in `backup-state.json` in the state
directory (`~/.local/state/research-library/`), which `library.py roots`, `check` and `ask` read to
say "backed up" or "NOT BACKED UP". Files are only ever written under a destination's own backup
folder; the only deletion is the pruning of old history folders beyond `keep`.
"""

import argparse
import hashlib
import importlib.util
import json
import random
import shutil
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
SKIP_NAMES = {".part"}
HISTORY = "_history"
MTIME_SLACK = 2.0  # seconds: FAT and exFAT keep two-second times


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
    lines.extend(
        f"\n[[source]]\nname = {json.dumps(i['name'])}\npath = {json.dumps(i['path'])}\n" for i in data["source"]
    )
    lines.extend(
        f"\n[[destination]]\nlabel = {json.dumps(i['label'])}\nfolder = {json.dumps(i.get('folder', 'backups'))}\n"
        f"keep = {int(i.get('keep', 3))}\n"
        for i in data["destination"]
    )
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


def run_one(source: dict[str, Any], dest: dict[str, Any], labels: dict[str, Path], dry_run: bool) -> dict[str, Any]:  # noqa: C901
    origin = Path(source["path"])
    target = _destination_dir(dest, source["name"], labels)
    if target is None:
        raise BackupError(f"destination {dest['label']} is not connected")
    if not origin.is_dir():
        raise BackupError(f"source {source['name']} is not there: {origin}")
    _check_apart(origin, labels[dest["label"]])
    current = target / "current"
    stamp = datetime.now(UTC).strftime("%Y-%m-%d-%H%M%S")
    result = {"source": source["name"], "destination": dest["label"], "copied": 0, "bytes": 0, "kept": 0, "retired": 0}
    wanted: set[str] = set()
    for relative, path in _files(origin):
        wanted.add(relative)
        copy = current / relative
        if copy.is_file() and _same(path, copy):
            result["kept"] += 1
            continue
        result["copied"] += 1
        result["bytes"] += path.stat().st_size
        if dry_run:
            continue
        if copy.is_file():
            _retire(copy, target / HISTORY / stamp / relative)
            result["retired"] += 1
        copy.parent.mkdir(parents=True, exist_ok=True)
        partial = copy.with_name(copy.name + ".part")
        shutil.copy2(path, partial)
        partial.replace(copy)
    if current.is_dir():
        for relative, path in list(_files(current)):
            if relative not in wanted:
                result["retired"] += 1
                if not dry_run:
                    _retire(path, target / HISTORY / stamp / relative)
    if not dry_run:
        _prune_history(target / HISTORY, int(dest.get("keep", 3)))
    return result


def _retire(path: Path, to: Path) -> None:
    to.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), to)


def _prune_history(history: Path, keep: int) -> None:
    if history.is_dir():
        dated = sorted(p for p in history.iterdir() if p.is_dir())
        for old in dated[: max(0, len(dated) - keep)]:
            shutil.rmtree(old, ignore_errors=True)


def verify_one(
    source: dict[str, Any], dest: dict[str, Any], labels: dict[str, Path], sample: int | None
) -> dict[str, Any]:
    """Restore test: copy files out of the backup into a temporary folder and compare their sha256 with
    the source's. A file changed at the source since the backup is skipped, not counted as bad."""
    origin = Path(source["path"])
    target = _destination_dir(dest, source["name"], labels)
    if target is None:
        raise BackupError(f"destination {dest['label']} is not connected")
    present = list(_files(target / "current"))
    chosen = present if sample is None else random.sample(present, min(sample, len(present)))
    bad: list[str] = []
    checked = skipped = 0
    with tempfile.TemporaryDirectory() as scratch:
        for relative, copy in chosen:
            original = origin / relative
            if not original.is_file() or not _same(original, copy):
                skipped += 1
                continue
            restored = Path(scratch) / "restored"
            shutil.copyfile(copy, restored)
            checked += 1
            if _sha256(restored) != _sha256(original):
                bad.append(relative)
    ok = not bad and checked > 0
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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("register-roots")
    add_source = sub.add_parser("add-source")
    add_source.add_argument("name")
    add_source.add_argument("path")
    add_dest = sub.add_parser("add-destination")
    add_dest.add_argument("label")
    add_dest.add_argument("--folder", default="backups")
    add_dest.add_argument("--keep", type=int, default=3, help="dated history folders kept (default 3)")
    for name in ("run", "verify"):
        item = sub.add_parser(name)
        item.add_argument("--source")
        item.add_argument("--destination")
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
    if args.command == "add-destination":
        if args.label not in labels:
            raise BackupError(f"no connected volume is labelled {args.label}; connected: {', '.join(labels) or 'none'}")
        if any(d["label"] == args.label for d in config["destination"]):
            raise BackupError(f"{args.label} is a destination already")
        config["destination"].append({"label": args.label, "folder": args.folder, "keep": args.keep})
        _write_config(config)
        return {"added": args.label, "drive": str(labels[args.label])}
    if args.command == "status":
        return _status(args, config, labels)
    sources = _lookup(config, args.source)
    dests = [d for d in config["destination"] if args.destination in (None, d["label"])]
    if not dests:
        raise BackupError("no destination: `add-destination LABEL` first")
    results = []
    for source in sources:
        for dest in dests:
            if args.command == "run":
                outcome = run_one(source, dest, labels, args.dry_run)
                if not args.dry_run and not args.no_verify:
                    check = verify_one(source, dest, labels, 25)
                    outcome["verified"] = check["ok"]
                    if check["ok"]:
                        _record(source, dest, outcome["kept"] + outcome["copied"])
            else:
                outcome = verify_one(source, dest, labels, None if args.full else args.sample)
                if outcome["ok"]:
                    _record(source, dest, outcome["checked"])
            results.append(outcome)
            if not args.json:
                print(json.dumps(outcome))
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
