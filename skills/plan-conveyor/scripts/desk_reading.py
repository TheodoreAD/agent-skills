"""The pieces of a project's Reading: one Markdown file each, `<number>.md`, in git beside the decisions.

A piece is what somebody was shown or has to read, with all that was said on it. It is the lasting copy: the
desk's state folder is on one computer only. Where it lies:

- `docs/reading/` in the repo, or `_reading/<repo>/` in the plans store where the repo's records live there;
- a repo that anybody can read keeps them in the store too, since what was shown and what the person said are
  not for everybody. Without a store the piece is in the repo, holding neither.

Pictures lie outside git, with those of the questions, and a piece names them `pic:<name>`.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import decisions

import plans

REPO_FOLDER = "reading"  # beside `decisions`, in a repo and in the store's unscoped area
STORE_AREA = "_reading"
KEYS = ("day", "labels", "asked-by", "shown")
SAID_RE = re.compile(r"^## Said (\S+): (.+?)\s*$")
GIVEN_RE = re.compile(r"^<!-- given (\S+) -->$")
TEXT_HEADING = "## Text"  # all after it is the text, whatever it holds
PICTURE_LINE_RE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)$")


@dataclass(frozen=True)
class Said:
    """One thing the person said. `words` stays empty where the file may be read by anybody."""

    day: str
    what: str
    words: str = ""
    understood: str = ""
    given: str = ""  # the key of the answer, so that it is written once


@dataclass(frozen=True)
class Piece:
    number: str
    title: str
    path: Path | None = None
    front: dict[str, str] = field(default_factory=dict)
    note: str = ""
    pictures: tuple[tuple[str, str], ...] = ()  # what each shows, and its name
    said: tuple[Said, ...] = ()
    text: str = ""


def parse(text: str, number: str, path: Path | None = None) -> Piece:
    text = text.replace("\r\n", "\n")
    front = {key: value for key, value in plans.parse_frontmatter(text).items() if value}
    body = text.split("\n")
    if body and body[0] == "---" and "---" in body[1:]:
        body = body[body.index("---", 1) + 1 :]
    rest = ""
    if TEXT_HEADING in body:
        at = body.index(TEXT_HEADING)
        body, rest = body[:at], "\n".join(body[at + 1 :]).strip()
    title, head, said = "", list[str](), list[tuple[str, str, list[str]]]()
    for line in body:
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        elif found := SAID_RE.match(line):
            said.append((found[1], found[2], []))
        elif said:
            said[-1][2].append(line)
        else:
            head.append(line)
    pictures = tuple((m[1], m[2]) for line in head if (m := PICTURE_LINE_RE.match(line)))
    note = "\n".join(line for line in head if not PICTURE_LINE_RE.match(line)).strip()
    return Piece(number, title, path, front, note, pictures, tuple(_said(*one) for one in said), rest)


def _said(day: str, what: str, lines: Sequence[str]) -> Said:
    words = "\n\n".join(decisions.one_line(line[1:]) for line in lines if line.startswith(">") and line[1:].strip())
    given = next((m[1] for line in lines if (m := GIVEN_RE.match(line.strip()))), "")
    other = [line for line in lines if not line.startswith(">") and not GIVEN_RE.match(line.strip())]
    return Said(day, what, words, "\n".join(other).strip(), given)


def render(piece: Piece) -> str:
    """The file for a piece. `parse(render(p))` gives the same piece back."""
    front = [f"{key}: {plans.yaml_scalar(piece.front[key])}" for key in KEYS if piece.front.get(key)]
    out = ["---", *front, "---", "", f"# {piece.title}", ""]
    out += [piece.note, ""] if piece.note else []
    out += [line for alt, name in piece.pictures for line in (f"![{alt}]({name})", "")]
    for said in piece.said:
        out += [f"## Said {said.day}: {said.what}", ""]
        out += [f"<!-- given {said.given} -->", ""] if said.given else []
        out += [*(f"> {line}".rstrip() for line in said.words.split("\n")), ""] if said.words else []
        out += [said.understood, ""] if said.understood else []
    out += [TEXT_HEADING, "", piece.text] if piece.text else []
    return "\n".join(out).rstrip("\n") + "\n"


def save(piece: Piece) -> None:
    if piece.path is None:
        raise decisions.DecisionError(f"reading {piece.number} has no file")
    piece.path.parent.mkdir(parents=True, exist_ok=True)
    piece.path.write_text(render(piece), encoding="utf-8", newline="\n")


def read(path: Path) -> Piece:
    return parse(path.read_text(encoding="utf-8"), path.stem, path)


def add_said(piece: Piece, said: Sequence[Said]) -> Piece:
    """With those that it does not hold yet."""
    known = {one.given for one in piece.said if one.given}
    return replace(piece, said=(*piece.said, *(one for one in said if one.given not in known)))


# ---------------------------------------------------------------- where


def folder_of(at: decisions.Place) -> Path:
    """Beside the records of `at`: `docs/reading`, or `_reading/<repo>` for `_decisions/<repo>` in the store."""
    parts = at.folder.parts
    if decisions.STORE_AREA in parts:
        cut = parts.index(decisions.STORE_AREA)
        return Path(*parts[:cut], STORE_AREA, *parts[cut + 1 :])
    return at.folder.with_name(REPO_FOLDER)


def store_folder(repo: Path) -> Path | None:
    """Where the pieces of a published repo are kept: its place in the plans store, if there is a store."""
    routing = plans.Workspace(repo).require_routable()
    if routing.store is None or routing.writes_refused:
        return None
    store = routing.store.path.expanduser()
    return store / STORE_AREA / (routing.folder or routing.rel or repo.name) if store.is_dir() else None


def next_number(folder: Path, others: Sequence[Path]) -> str:
    """Claimed like a decision's, so that no other session of this clone takes it too."""
    floor = max((int(p.stem) for other in others for p in other.glob("*.md") if p.stem.isdigit()), default=0)
    return decisions.claim_number(folder, "reading", area="refs/reading/id/", floor=floor)
