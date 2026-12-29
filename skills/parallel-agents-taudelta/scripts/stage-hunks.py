#!/usr/bin/env python3
"""Stage only some of a file's changes, for when one file holds two commits or another session's work.

`list` numbers a file's changes (index against working tree). `stage` writes the chosen ones into
git's index, and never touches the working tree, so the rest stays there for a later commit or for
whoever made it.

  python3 stage-hunks.py list README.md
  python3 stage-hunks.py stage README.md 1,4,7-9
  git diff --cached README.md        # check, then `git commit` with no paths

- Commit what was staged without naming the file: `git commit -- README.md` takes the whole file.
- Line endings don't count as changes, and what is staged has LF, so this is for a repository that
  stores LF.
- Numbers change after each `stage`: run `list` again before the next one.
- A hunk can't be split. Where one holds both changes, write the version to commit, `git add` it and
  put the finished file back.
- A new file has no hunks: `git add` it.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)


class Hunk(NamedTuple):
    """Lines `start` to `end` of the indexed version, and what the working tree has in their place."""

    start: int
    end: int
    old: list[str]
    new: list[str]


def git(*args: str, stdin: bytes | None = None) -> bytes:
    done = subprocess.run(["git", *args], check=False, capture_output=True, input=stdin)
    if done.returncode:
        sys.exit(f"stage-hunks: git {' '.join(args)} failed:\n{done.stderr.decode(errors='replace')}")
    return done.stdout


def lines_of(text: str) -> list[str]:
    """Split at line feeds only, as git does: a form feed or U+2028 does not end a line."""
    return [line for line in re.split(r"(?<=\n)", text.replace("\r\n", "\n")) if line]


def indexed(path: str) -> tuple[str, str, str]:
    """The file's mode, blob and path from the root, as the index has them."""
    entries = git("ls-files", "-s", "-z", "--full-name", "--", path).decode().split("\0")[:-1]
    if len(entries) != 1:
        sys.exit(f"stage-hunks: {path} is not one tracked file (a new file is staged with `git add`)")
    meta, name = entries[0].split("\t", 1)
    mode, blob, stage = meta.split()
    if stage != "0":
        sys.exit(f"stage-hunks: {path} has a merge conflict: resolve it first")
    return mode, blob, name


def hunks(path: str) -> tuple[list[str], list[Hunk]]:
    """The indexed version's lines, and the changes the working tree has against it."""
    _, blob, _ = indexed(path)
    old = lines_of(git("cat-file", "blob", blob).decode("utf-8"))
    new = lines_of(Path(path).read_bytes().decode("utf-8"))
    diff = git(
        "-c", "core.autocrlf=false", "diff", "--histogram", "-U0", "--ignore-cr-at-eol", "--no-color",
        "--no-ext-diff", "--no-textconv", "--", path,
    ).decode("utf-8", errors="replace")  # fmt: skip
    found: list[Hunk] = []
    for match in HUNK.finditer(diff):
        old_start, old_count = int(match[1]), int(match[2] or 1)
        new_start, new_count = int(match[3]), int(match[4] or 1)
        # A pure insertion or deletion names the line it comes after.
        i = old_start if old_count == 0 else old_start - 1
        j = new_start if new_count == 0 else new_start - 1
        found.append(Hunk(i, i + old_count, old[i : i + old_count], new[j : j + new_count]))
    return old, found


def chosen_from(spec: str, count: int) -> set[int]:
    chosen: set[int] = set()
    for part in spec.split(","):
        first, _, last = part.strip().partition("-")
        if not (first.isdecimal() and (last or first).isdecimal()):
            sys.exit(f"stage-hunks: {spec!r} is not a list of numbers and ranges, such as 1,4,7-9")
        chosen.update(range(int(first), int(last or first) + 1))
    if not chosen or min(chosen) < 1 or max(chosen) > count:
        sys.exit(f"stage-hunks: {spec!r} names no hunk, or one that is not there: there are {count}")
    return chosen


def show(path: str) -> None:
    _, found = hunks(path)
    for number, hunk in enumerate(found, 1):
        first = (hunk.new or hunk.old)[0].rstrip()[:90]
        sign = "+" if hunk.new else "-"
        print(f"{number:>3}: line {hunk.start + 1:>4}  -{len(hunk.old)} +{len(hunk.new)}  {sign} {first}")


def stage(path: str, spec: str) -> None:
    old, found = hunks(path)
    chosen = chosen_from(spec, len(found))
    result = list(old)
    for number, hunk in reversed(list(enumerate(found, 1))):  # from the bottom, so positions stay right
        if number in chosen:
            result[hunk.start : hunk.end] = hunk.new
    mode, _, name = indexed(path)
    blob = git("hash-object", "-w", "--stdin", stdin="".join(result).encode("utf-8")).decode().strip()
    git("update-index", "--cacheinfo", f"{mode},{blob},{name}")
    print(f"staged {len(chosen)} of {len(found)} hunk(s) of {name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("list", help="number the file's changes")
    one.add_argument("file")
    two = commands.add_parser("stage", help="stage the chosen changes")
    two.add_argument("file")
    two.add_argument("hunks", help="numbers and ranges from `list`, such as 1,4,7-9")
    args = parser.parse_args()
    if args.command == "list":
        show(str(args.file))
    else:
        stage(str(args.file), str(args.hunks))


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    main()
