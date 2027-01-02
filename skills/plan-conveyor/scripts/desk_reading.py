"""The pieces of a project's Reading: one Markdown file each, `<number>.md`, in git beside the decisions.

A piece is something the person reads: a study in short, or a thing they were shown, with all that was said
on it. It has a lasting name, "reading 12", for speech, commits, plans and decisions. The short version is in
the file; a long page stays where the repo has it, named by `page:`, and is read from there. It is the lasting
copy of what was said: the desk's state folder is on one computer only. Where the file lies:

- `docs/reading/` in the repo, or `_reading/<repo>/` in the plans store where the repo's records live there;
- a shown thing of a repo that anybody can read goes to the store too, since what was shown and what the
  person said are not for everybody. Without a store the piece is in the repo, holding neither.

Pictures of a shown thing lie outside git, with those of the questions, and a piece names them `pic:<name>`.

Pieces link to one another by wikilinks, `[[./3|Its title]]`: the file `3.md` beside this one, whatever other
`3.md` a vault of many projects holds. What another tool adds to the frontmatter stays.
They stand under `## Links`, one a line, `- Answers [[1]]` for a follow-up; one in the short version or the
text counts too. Only one end is written: "linked from" is worked out on reading.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import decisions

import plans

REPO_FOLDER = "reading"  # beside `decisions`, in a repo and in the store's unscoped area
STORE_AREA = "_reading"
KEYS = ("day", "labels", "asked-by", "sure", "page", "decisions", "plans", "shown")
SURE = ("sure", "leaning", "guess")
# The short version is read in three minutes at most: a sentence, five points, two pictures.
MOST_WORDS = {"title": 15, "sentence": 30, "point": 25}
MOST_POINTS, MOST_PICTURES = 5, 2
SAID_RE = re.compile(r"^## Said (\S+): (.+?)\s*$")
GIVEN_RE = re.compile(r"^<!-- given (\S+) -->$")
TEXT_HEADING = "## Text"  # all after it is the text, whatever it holds
LINKS_HEADING = "## Links"
# A wikilink to a piece: `[[./3|words]]`, and as typed by hand `[[3]]` or `[[reading/3.md|words]]`.
WIKI_RE = re.compile(r"\[\[(?:\./|(?:[^\[\]|]*/)?reading/)?(\d+)(?:\.md)?(?:\|([^\[\]]*))?\]\]")
ANSWERS = "Answers "
PICTURE_LINE_RE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)$")
# How a decision or a plan cites a piece.
CITE_RE = re.compile(r"\breading (\d+)\b|\bdocs/reading/(\d+)\.md\b", re.IGNORECASE)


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
    note: str = ""  # the short version: a sentence, then its points
    pictures: tuple[tuple[str, str], ...] = ()  # what each shows, and its name
    said: tuple[Said, ...] = ()
    text: str = ""
    links: tuple[str, ...] = ()  # the lines under `## Links`, as they stand
    extra: tuple[str, ...] = ()  # the frontmatter lines of keys that are not ours, as they stand


def picture_name(name: str) -> str:
    """As it can stand in `![name](file)`: a bracket would end it, and the line would be read as no picture."""
    return name.translate(str.maketrans("[]", "()"))


def parse(text: str, number: str, path: Path | None = None) -> Piece:
    text = text.replace("\r\n", "\n")
    front = {key: value for key, value in plans.parse_frontmatter(text).items() if key in KEYS and value}
    body = text.split("\n")
    extra = list[str]()
    if body and body[0] == "---" and "---" in body[1:]:
        end = body.index("---", 1)
        extra = _others(body[1:end], front)
        body = body[end + 1 :]
    rest = ""
    if TEXT_HEADING in body:
        at = body.index(TEXT_HEADING)
        body, rest = body[:at], "\n".join(body[at + 1 :]).strip()
    title, head, said = "", list[str](), list[tuple[str, str, list[str]]]()
    links, linking = list[str](), False
    for line in body:
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        elif line.rstrip() == LINKS_HEADING:
            linking = True
        elif found := SAID_RE.match(line):
            said.append((found[1], found[2], []))
            linking = False
        elif linking:
            links += [line.rstrip()] if line.strip() else []
        elif said:
            said[-1][2].append(line)
        else:
            head.append(line)
    pictures = tuple((m[1], m[2]) for line in head if (m := PICTURE_LINE_RE.match(line)))
    note = "\n".join(line for line in head if not PICTURE_LINE_RE.match(line)).strip()
    kept = tuple(_said(*one) for one in said)
    return Piece(number, title, path, front, note, pictures, kept, rest, tuple(links), tuple(extra))


def _others(lines: Sequence[str], front: dict[str, str]) -> list[str]:
    """The lines of keys that are not ours. A key of ours that another tool made a list is read into `front`."""
    other, key, listed_values = list[str](), "", list[str]()
    for line in (*lines, "end:"):
        if found := re.match(r"([^\s:#-][^:]*):", line):
            if key in KEYS and listed_values:
                front[key] = ", ".join(listed_values)
            key, listed_values = found[1], []
        elif key in KEYS and (item := re.match(r"\s*- +(.*)", line)):
            listed_values.append(item[1].strip().strip("\"'"))
        if key not in KEYS and line != "end:":
            other.append(line)
    return other


def _said(day: str, what: str, lines: Sequence[str]) -> Said:
    words = "\n\n".join(decisions.one_line(line[1:]) for line in lines if line.startswith(">") and line[1:].strip())
    given = next((m[1] for line in lines if (m := GIVEN_RE.match(line.strip()))), "")
    other = [line for line in lines if not line.startswith(">") and not GIVEN_RE.match(line.strip())]
    return Said(day, what, words, "\n".join(other).strip(), given)


def render(piece: Piece) -> str:
    """The file for a piece. `parse(render(p))` gives the same piece back."""
    front = [f"{key}: {plans.yaml_scalar(piece.front[key])}" for key in KEYS if piece.front.get(key)]
    out = ["---", *front, *piece.extra, "---", "", f"# {piece.title}", ""]
    out += [piece.note, ""] if piece.note else []
    out += [line for alt, name in piece.pictures for line in (f"![{alt}]({name})", "")]
    out += [LINKS_HEADING, "", *piece.links, ""] if piece.links else []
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


def links_of(piece: Piece) -> dict[str, str]:
    """The pieces that this one names: each number with "answers" or "related"."""
    found: dict[str, str] = {}
    for line in (*piece.links, piece.note, piece.text):
        how = "answers" if line.lstrip("-* ").startswith(ANSWERS) else "related"
        for match in WIKI_RE.finditer(line):
            if match[1] != piece.number and found.get(match[1]) != "answers":
                found[match[1]] = how
    return found


def add_link(piece: Piece, number: str, title: str = "", *, answers: bool = False) -> Piece:
    """With a line under Links for `number`, where none of them names it yet."""
    if number == piece.number or any(m[1] == number for line in piece.links for m in WIKI_RE.finditer(line)):
        return piece
    words = re.sub(r"[\[\]|]+", " ", title).strip()
    target = f"[[./{number}|{words}]]" if words else f"[[./{number}]]"
    return replace(piece, links=(*piece.links, f"- {ANSWERS if answers else ''}{target}"))


def listed(value: str) -> list[str]:
    """`labels:`, `decisions:` and `plans:` hold several, with commas between."""
    return [part.strip() for part in value.split(",") if part.strip()]


def mark(piece: Piece) -> str:
    """What there is to read. What was said on it does not make it new again."""
    said = [piece.title, piece.note, *(name for _, name in piece.pictures), piece.text, piece.front.get("page", "")]
    return hashlib.sha256("\n".join(said).encode("utf-8")).hexdigest()[:10]


def sentence_and_points(note: str) -> tuple[str, list[str]]:
    points = [decisions.one_line(line[2:]) for line in note.split("\n") if line.startswith(("- ", "* "))]
    other = "\n".join(line for line in note.split("\n") if not line.startswith(("- ", "* ", "  ")))
    return decisions.one_line(other), points


def faults(piece: Piece) -> list[str]:
    """Why the short version is not short. A thing that was shown is as it was shown."""
    if piece.front.get("shown"):
        return []
    sentence, points = sentence_and_points(piece.note)
    counted = [("title", piece.title), ("sentence", sentence), *(("point", point) for point in points)]
    found = [
        f"its {name} has {len(text.split())} words, at most {MOST_WORDS[name]}"
        for name, text in counted
        if len(text.split()) > MOST_WORDS[name]
    ]
    if not sentence:
        found.append("it has no sentence that says what was found")
    if len(points) > MOST_POINTS:
        found.append(f"it has {len(points)} points, at most {MOST_POINTS}")
    if len(piece.pictures) > MOST_PICTURES:
        found.append(f"it has {len(piece.pictures)} pictures, at most {MOST_PICTURES}")
    if (sure := piece.front.get("sure", "")) and sure not in SURE:
        found.append(f"sure is {sure!r}, not one of {', '.join(SURE)}")
    return found


# ---------------------------------------------------------------- where


def folder_of(at: decisions.Place) -> Path:
    """Beside the records of `at`: `docs/reading`, or `_reading/<repo>` for `_decisions/<repo>` in the store."""
    parts = at.folder.parts
    if decisions.STORE_AREA in parts:
        cut = parts.index(decisions.STORE_AREA)
        return Path(*parts[:cut], STORE_AREA, *parts[cut + 1 :])
    return at.folder.with_name(REPO_FOLDER)


def store_folder(repo: Path) -> Path | None:
    """Where the shown things of a published repo are kept: its place in the plans store, if there is a store."""
    routing = plans.Workspace(repo).require_routable()
    if routing.store is None or routing.writes_refused:
        return None
    store = routing.store.path.expanduser()
    return store / STORE_AREA / (routing.folder or routing.rel or repo.name) if store.is_dir() else None


def next_number(folder: Path, others: Sequence[Path]) -> str:
    """Claimed like a decision's, so that no other session of this clone takes it too."""
    floor = max((int(p.stem) for other in others for p in other.glob("*.md") if p.stem.isdigit()), default=0)
    return decisions.claim_number(folder, "reading", area="refs/reading/id/", floor=floor)


def load(folders: Iterable[Path]) -> list[Piece]:
    """The pieces of these folders, by number; where two hold one number, the first folder's counts."""
    found: dict[str, Piece] = {}
    for folder in folders:
        for path in sorted(folder.glob("*.md")) if folder.is_dir() else ():
            if path.stem.isdigit() and path.stem not in found:
                found[path.stem] = read(path)
    return sorted(found.values(), key=lambda piece: int(piece.number))


# ---------------------------------------------------------------- links, both ways


def cited(text: str) -> set[str]:
    return {m[1] or m[2] for m in CITE_RE.finditer(text)}


def links(
    pieces: Sequence[Piece], ledger: decisions.Ledger, plan_folders: Iterable[Path]
) -> dict[str, tuple[list[str], list[str]]]:
    """For each piece the decisions and the plans that rest on it: those it names, and those that cite it."""
    found = {
        piece.number: (
            dict.fromkeys(listed(piece.front.get("decisions", ""))),
            dict.fromkeys(listed(piece.front.get("plans", ""))),
        )
        for piece in pieces
    }
    if not found:
        return {}
    for record in ledger.records:
        for number in cited(decisions.render(record)) & found.keys():
            found[number][0][record.id] = None
    for folder in plan_folders:
        for path in sorted(folder.glob("*.md")) if folder.is_dir() else ():
            for number in cited(path.read_text(encoding="utf-8", errors="replace")) & found.keys():
                found[number][1][f"plans/{path.name}"] = None
    return {number: (list(records), list(named)) for number, (records, named) in found.items()}
