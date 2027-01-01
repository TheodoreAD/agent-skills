#!/usr/bin/env python3
"""The decision ledger: one small Markdown file for each question put to somebody and its answer.

A record is `<number>.md`, and the number is permanent. It holds the question, its options, every
answer with its date and the user's own words, and the links to other records. The state, the
reverse of each link and the faults are worked out on reading and written nowhere, so two ends of a
link cannot disagree.

Two sessions cannot get one number: `new` claims it as a git ref, which git creates only when it is
not there, and every worktree of a clone sees the same refs. Two clones that never met can still
both take one. The file is named by the number alone, so git then reports a conflict instead of
merging both; `renumber` settles it.

Where records live follows the plans (`plans.py where`): `docs/decisions/` in a repo that keeps its
own plans, `_decisions/<repo>/` in the store otherwise.

Run `decisions.py <command> --help`. Exit codes: 0 done, 1 an error or a fault found, 3 a routing
decision is needed.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import re
import sys
import textwrap
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from functools import cached_property
from pathlib import Path
from typing import Any, NamedTuple, cast

import plans

SCHEMA = "decisions/1"
REPO_DIR = Path("docs") / "decisions"
STORE_AREA = "_decisions"
OFFICE_AREA = "decisions"  # in the store's unscoped area: what belongs to no repo, or to several
# A question on another project's page, as evidence: `/bakery-1a2b3c/#q12`.
ELSEWHERE_RE = re.compile(r"/[\w.-]+/#q\d+[a-z]?")
ID_RE = re.compile(r"^\d+[a-z]?$")
WHO = ("user", "agent", "council")
SURE = ("sure", "leaning", "taste")  # taste: it depends on what the person likes, so nothing is marked
UNDO = ("easy", "some work", "hard")
OPEN, WAITING, DECIDED, REPLACED, WITHDRAWN = "open", "waiting", "decided", "replaced", "withdrawn"
STATES = (OPEN, WAITING, DECIDED, REPLACED, WITHDRAWN)
# The frontmatter keys, in the order they are written. All are optional.
KEYS = (
    "asked",
    "asked-by",
    "short",
    "topic",
    "round",
    "also",
    "other-words",
    "waiting-for",
    "put-off",
    "new",
    "undo",
    "will",
    "acting-on",
    "replaces",
    "depends-on",
    "related",
    "blocks",
    "carried-out",
    "evidence",
    "withdrawn",
)
UNCHANGED = "unchanged"  # `put-off: unchanged 3f9c21ab07`: until the question is another one
DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
CHANGES = ("new", "answer", "reply", "set", "import", "renumber")  # the commands that can change a record
# What an answer settles, so that it leaves the record with it.
ANSWER_ENDS = ("acting-on", "waiting-for", "put-off")
LISTS = ("also", "replaces", "depends-on", "related", "blocks", "carried-out", "evidence")


class DecisionError(plans.PlanError):
    """Something the caller can correct: said in one line, exit 1."""


# ---------------------------------------------------------------- the record


class Link(NamedTuple):
    """A target and what is said about it: `60 (only the soups)`."""

    ref: str
    note: str = ""

    def text(self) -> str:
        return f"{self.ref} ({self.note})" if self.note else self.ref


NO_LINK = Link("")


class Option(NamedTuple):
    key: str
    name: str
    differs: str = ""  # the one thing that sets it apart
    label: str = ""  # its name in a few words, where `name` is long: what a page's button and a reply say


class Row(NamedTuple):
    """What differs between the options: a label and one cell for each option."""

    label: str
    cells: tuple[str, ...]


@dataclass(frozen=True)
class Answer:
    on: str
    by: str
    option: str = ""
    exact: bool = True
    words: str = ""  # a paragraph for each line that the user wrote
    effect: str = ""
    to: str = ""  # `text_mark` of the question as it was shown
    given: str = ""  # which answer of the desk's this is, so that none is written twice

    def __post_init__(self) -> None:
        object.__setattr__(self, "effect", _unwrapped_paragraphs(self.effect))


@dataclass(frozen=True)
class Record:
    id: str
    title: str
    path: Path | None = None
    ask: str = ""
    context: str = ""
    options: tuple[Option, ...] = ()
    rows: tuple[Row, ...] = ()
    recommended: Link = NO_LINK
    sure: str = ""
    otherwise: str = ""
    answers: tuple[Answer, ...] = ()
    front: dict[str, str] = field(default_factory=dict)
    unknown: tuple[str, ...] = ()  # headings in its file that no field holds

    def links(self, key: str) -> list[Link]:
        return split_links(self.front.get(key, ""))

    @property
    def own_state(self) -> str:
        """The state by this record alone; only the ledger knows whether another replaced it."""
        if self.front.get("withdrawn"):
            return WITHDRAWN
        if self.answers:
            return DECIDED
        return WAITING if self.front.get("waiting-for") else OPEN


def split_links(value: str) -> list[Link]:
    """`60, 93 (only the soups, for now)` as links: a comma inside brackets does not separate."""
    parts: list[str] = []
    depth, start = 0, 0
    for i, char in enumerate(value):
        depth += (char == "(") - (char == ")")
        if char == "," and depth == 0:
            parts.append(value[start:i])
            start = i + 1
    parts.append(value[start:])
    out: list[Link] = []
    for part in (p.strip() for p in parts):
        if match := re.match(r"^(.*?)\s+\((.*)\)$", part, re.DOTALL):
            out.append(Link(match[1], match[2]))
        elif part:
            out.append(Link(part))
    return out


ANSWER_RE = re.compile(r"^## Answered (\S+) by (?:the )?(\w+)(?:: (\S+?)(, changed)?)?\s*$")
OPTION_RE = re.compile(r"^- \*\*([^,*]+), (.+?)\*\*(?: \(([^)]+)\))?(?:: (.+?))?\s*$")
ADVICE_RE = re.compile(rf"^Recommended: ([^\s.(]+)(?: \(({'|'.join(SURE)})\))?\.?\s*(.*)$", re.DOTALL)


MARK_RE = re.compile(r"^<!-- to (\w*)(?: given (\S+))? -->$")


def one_line(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def spoken(text: str) -> str:
    """The user's words as a record keeps them: every line of theirs is a paragraph, since a formatter
    joins lines that stand together."""
    return "\n\n".join(line for line in map(one_line, text.splitlines()) if line)


def _paragraphs(lines: Sequence[str]) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", "\n".join(lines)) if p.strip()]


def _cells(line: str) -> tuple[str, ...]:
    return tuple(c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|")))


def parse(text: str, number: str, path: Path | None = None) -> Record:
    """The record in `text`. The headings of sections it does not know stand in `unknown`: `check` reports
    them, and `save` writes no file that has some, since it would leave them out."""
    front = {k: v for k, v in plans.parse_frontmatter(text).items() if v}
    body = text.splitlines()
    if body and body[0].strip() == "---":
        body = body[body.index("---", 1) + 1 :] if "---" in body[1:] else body
    title, sections, current = "", [], ("", list[str]())
    sections.append(current)
    for line in body:
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        elif line.startswith("## "):
            current = (line.rstrip(), [])
            sections.append(current)
        else:
            current[1].append(line)
    record = Record(number, title, path, front=front)
    unknown: list[str] = []
    answers: list[Answer] = []
    for heading, lines in sections:
        if match := ANSWER_RE.match(heading):
            words = [ln[1:].strip() for ln in lines if ln.startswith(">")]
            mark = next((m for ln in lines if (m := MARK_RE.match(ln.strip()))), None)
            rest = [ln for ln in lines if not ln.startswith(">") and not MARK_RE.match(ln.strip())]
            answers.append(
                Answer(
                    match[1],
                    match[2],
                    match[3] or "",
                    not match[4],
                    "\n\n".join(map(one_line, _paragraphs(words))),
                    "\n\n".join(_paragraphs(rest)),
                    mark[1] if mark else "",
                    (mark[2] or "") if mark else "",
                )
            )
        elif heading == "## Options":
            record = _with_options(record, lines)
        elif heading in ("", "## Asked"):
            paragraphs = _paragraphs(lines)
            if paragraphs:
                record = replace(record, ask=one_line(paragraphs[0]), context="\n\n".join(paragraphs[1:]))
        else:
            unknown.append(heading)
    return replace(record, answers=tuple(answers), unknown=tuple(unknown))


def _with_options(record: Record, lines: Sequence[str]) -> Record:
    options: list[Option] = []
    rows: list[Row] = []
    recommended, sure, otherwise = NO_LINK, "", ""
    for paragraph in _paragraphs(lines):
        flat = one_line(paragraph)
        if advice := ADVICE_RE.match(flat):
            recommended = Link("" if advice[1] == "none" else advice[1], advice[3])
            sure = advice[2] or ""
        elif flat.startswith("Without an answer: "):
            otherwise = flat.removeprefix("Without an answer: ")
        elif paragraph.startswith("|"):
            rows = [Row(c[0], c[1:]) for c in map(_cells, paragraph.splitlines()[2:]) if c]
        else:
            joined = re.sub(r"\n\s+", " ", paragraph)
            options += [
                Option(m[1], m[2], m[4] or "", m[3] or "") for ln in joined.splitlines() if (m := OPTION_RE.match(ln))
            ]
    return replace(
        record, options=tuple(options), rows=tuple(rows), recommended=recommended, sure=sure, otherwise=otherwise
    )


WIDTH = 100  # the columns a Markdown formatter wraps prose at
# What begins a block that is not prose, and what a wrapped line may therefore not begin with.
BLOCK_RE = re.compile(r"^(?:[-*+](?:\s|$)|--|[>|#!`~<=]|\d+[.)](?:\s|$)| )")
LINK_RE = re.compile(r"!?\[[^\]]*\]\([^)]*\)")


def wrapped(text: str, first: str = "", rest: str = "") -> str:
    """A paragraph of prose on lines as a formatter writes them, its links whole. Anything else as it is.
    `first` and `rest` begin its first line and the others, and count in their width."""
    if not text or "\n" in text or BLOCK_RE.match(text):
        return first + text
    held = LINK_RE.sub(lambda m: m[0].replace(" ", "\0"), text)
    lines = textwrap.wrap(
        held, WIDTH, initial_indent=first, subsequent_indent=rest, break_long_words=False, break_on_hyphens=False
    )
    if any(BLOCK_RE.match(line[len(rest) :]) for line in lines[1:]):
        return first + text
    return "\n".join(lines).replace("\0", " ")


def _wrapped_paragraphs(text: str) -> str:
    return "\n\n".join(map(wrapped, text.split("\n\n")))


def _unwrapped_paragraphs(text: str) -> str:
    """Each paragraph of prose on one line, as it was before it was wrapped; a list or a table as it stands."""
    parts = _paragraphs(text.split("\n"))
    return "\n\n".join(p if any(map(BLOCK_RE.match, p.split("\n"))) else one_line(p) for p in parts)


def _front_line(key: str, value: str) -> str:
    """One key of the front matter, quoted as a formatter quotes it: double, where that needs no escape."""
    scalar = plans.yaml_scalar(value)
    if scalar.startswith("'") and '"' not in value and "\\" not in value:
        scalar = f'"{value}"'
    return f"{key}: {scalar}"


def render(record: Record) -> str:
    """The file for a record. `parse(render(r))` gives the same record back."""
    front = [_front_line(key, record.front[key]) for key in KEYS if record.front.get(key)]
    out = ["---", *front, "---", "", f"# {record.title}", ""]
    if record.ask or record.context:
        out += ["## Asked", ""]
        out += [part for text in (wrapped(record.ask), record.context) if text for part in (text, "")]
    if record.options or record.otherwise:
        out += ["## Options", ""]
        out += [*(wrapped(_option_line(o)[2:], "- ", "  ") for o in record.options), ""] if record.options else []
        if record.rows:
            head = ["", *(o.key for o in record.options)]
            out += [*_table([head, *([row.label, *row.cells] for row in record.rows)]), ""]
        if record.recommended != NO_LINK or record.sure:
            sure = f" ({record.sure})" if record.sure else ""
            advice = f"Recommended: {record.recommended.ref or 'none'}{sure}. {record.recommended.note}"
            out += [wrapped(advice.rstrip()), ""]
        if record.otherwise:
            out += [wrapped(f"Without an answer: {record.otherwise}"), ""]
    for answer in record.answers:
        by = "the user" if answer.by == "user" else answer.by
        choice = f": {answer.option}{'' if answer.exact else ', changed'}" if answer.option else ""
        out += [f"## Answered {answer.on} by {by}{choice}", ""]
        if answer.to or answer.given:
            out += [f"<!-- to {answer.to}{f' given {answer.given}' if answer.given else ''} -->", ""]
        said = (wrapped(line, "> ", "> ").rstrip() for line in answer.words.split("\n"))
        out += [*said, ""] if answer.words else []
        out += [_wrapped_paragraphs(answer.effect), ""] if answer.effect else []
    return "\n".join(out).rstrip("\n") + "\n"


def _option_line(option: Option) -> str:
    label = f" ({option.label})" if option.label else ""
    return f"- **{option.key}, {option.name}**{label}{f': {option.differs}' if option.differs else ''}"


def _table(rows: Sequence[Sequence[str]]) -> list[str]:
    """A table with its columns as wide as a formatter makes them. The first row is the head."""
    cells = [[one_line(c).replace("|", "\\|") for c in row] for row in rows]
    widths = [max(1, *(len(row[i]) for row in cells if i < len(row))) for i in range(max(map(len, cells)))]
    cells.insert(1, ["-" * width for width in widths])
    return ["| " + " | ".join(c.ljust(w) for c, w in zip(row, widths, strict=False)) + " |" for row in cells]


def _sections(text: str) -> dict[tuple[str, int], str]:
    """The parts of a record by their headings, each as it stands in the file; "" is the title's."""
    parts = re.split(r"(?m)^(?=## )", text.split("\n---\n", 1)[-1])
    found: dict[tuple[str, int], str] = {}
    for part in parts:
        heading = part.split("\n", 1)[0] if part.startswith("## ") else ""
        found[heading, sum(1 for known, _ in found if known == heading)] = part.strip("\n")
    return found


def _kept(before: str, record: Record) -> str:
    """The file for a record that had the text `before`: what did not change stands as it did, so that a
    formatter's work on it is not undone."""
    old = parse(before, record.id, record.path)
    was, now = _sections(render(old)), _sections(render(record))
    stands = _sections(before)
    body = "\n\n".join(stands[key] if key in stands and was.get(key) == part else part for key, part in now.items())
    lines = {m[1]: m[0] for m in re.finditer(r"(?m)^([\w-]+):.*(?:\n[ \t]+.*)*", before.split("\n---\n", 1)[0])}
    keys = [key for key in lines if record.front.get(key)]
    keys += [key for key in KEYS if record.front.get(key) and key not in keys]
    front = [
        lines[k] if k in lines and old.front.get(k) == record.front[k] else _front_line(k, record.front[k])
        for k in keys
    ]
    return "\n".join(["---", *front, "---", "", body]) + "\n"


# ---------------------------------------------------------------- the ledger


class Fault(NamedTuple):
    id: str
    what: str


@dataclass(frozen=True)
class Ledger:
    """Every record of one folder, and what only the whole of them can say."""

    records: tuple[Record, ...]
    folder: Path
    root: Path | None = None  # the repo that paths in the records are relative to

    @cached_property
    def by_id(self) -> dict[str, Record]:
        return {record.id: record for record in self.records}

    @cached_property
    def by_name(self) -> dict[str, list[Record]]:
        """Records by their number and by each other name (`also`)."""
        out: dict[str, list[Record]] = {}
        for record in self.records:
            for name in (record.id, *(link.ref for link in record.links("also"))):
                out.setdefault(name, []).append(record)
        return out

    def group(self, name: str) -> list[Record]:
        """The records that a bare number stands for when it was a group of lettered questions."""
        lettered = [r for known, found in self.by_name.items() if re.fullmatch(rf"{name}[a-z]", known) for r in found]
        return sorted({r.id: r for r in lettered}.values(), key=sort_key) if name.isdigit() else []

    def named(self, name: str) -> list[Record]:
        """Every record a citation of `name` can mean: by its number, another name, or its group."""
        return self.by_name.get(name) or self.group(name)

    def _reverse(self, key: str) -> dict[str, list[Link]]:
        out: dict[str, list[Link]] = {}
        for record in self.records:
            for link in record.links(key):
                out.setdefault(link.ref, []).append(Link(record.id, link.note))
        return out

    @cached_property
    def replaced_by(self) -> dict[str, list[Link]]:
        # A replacement that is only asked replaces nothing yet.
        links = self._reverse("replaces")
        decided = {r.id for r in self.records if r.own_state == DECIDED}
        return {ref: kept for ref, found in links.items() if (kept := [ln for ln in found if ln.ref in decided])}

    @cached_property
    def needed_by(self) -> dict[str, list[Link]]:
        return self._reverse("depends-on")

    def state(self, record: Record) -> str:
        whole = any(not link.note for link in self.replaced_by.get(record.id, ()))
        return REPLACED if whole and record.own_state != WITHDRAWN else record.own_state

    def get(self, name: str) -> Record:
        if name in self.by_id:
            return self.by_id[name]
        found = self.by_name.get(name, [])
        if len(found) == 1:
            return found[0]
        if found:
            raise DecisionError(f"{name} is a name of {', '.join(r.id for r in found)}: say which")
        if group := self.group(name):
            raise DecisionError(f"{name} is a group of questions: {', '.join(r.id for r in group)}")
        raise DecisionError(f"no decision {name} in {self.folder}")

    def successors(self, record: Record) -> list[Record]:
        return [self.by_id[link.ref] for link in self.replaced_by.get(record.id, ())]

    @cached_property
    def faults(self) -> list[Fault]:
        return [fault for record in self.records for fault in self._faults_of(record)]

    def _faults_of(self, record: Record) -> Iterator[Fault]:
        found = [
            *self._name_faults(record),
            *self._link_faults(record),
            *self._missing_files(record),
            *content_faults(record),
            *([_unheard(record)] if record.unknown else []),
        ]
        yield from (Fault(record.id, what) for what in found)

    def _name_faults(self, record: Record) -> Iterator[str]:
        if not record.title:
            yield "has no title"
        yield from (f"has a key nobody reads: {key}" for key in record.front if key not in KEYS)
        for link in record.links("also"):
            if len(self.by_name.get(link.ref, ())) > 1:
                yield f"is also called {link.ref}, and so is another record"

    def _link_faults(self, record: Record) -> Iterator[str]:
        for key in ("replaces", "depends-on", "related"):
            for link in record.links(key):
                if link.ref not in self.by_id:
                    yield f"{key} {link.ref}, which is not there"
                elif link.ref == record.id:
                    yield f"{key} itself"
        for link in record.links("depends-on"):
            target = self.by_id.get(link.ref)
            if target and self.state(target) == REPLACED and record.own_state != WITHDRAWN:
                now = ", ".join(r.id for r in self.successors(target))
                yield f"rests on {link.ref}, which {now} replaced"
        if self._replaces_in_a_circle(record):
            yield "replaces itself in a circle"

    def _missing_files(self, record: Record) -> Iterator[str]:
        """Pages of the repo that are gone. One in the home folder (`~/notes/x.md`) is there on one machine only."""
        for key in ("carried-out", "evidence", "blocks"):
            for link in record.links(key):
                if not self.root or link.ref.startswith("~") or not looks_like_path(link.ref):
                    continue
                if ELSEWHERE_RE.fullmatch(link.ref):
                    continue
                if not (self.root / link.ref).exists():
                    yield f"{key} {link.ref}, which is not there"

    def _replaces_in_a_circle(self, record: Record) -> bool:
        seen: set[str] = set()
        todo = [link.ref for link in record.links("replaces")]
        while todo:
            ref = todo.pop()
            if ref == record.id:
                return True
            if ref in self.by_id and ref not in seen:
                seen.add(ref)
                todo += [link.ref for link in self.by_id[ref].links("replaces")]
        return False


def content_faults(record: Record) -> Iterator[str]:
    """What is wrong inside one record, whatever the others say."""
    keys = [option.key for option in record.options]
    if len(set(keys)) != len(keys):
        yield "has two options with one key"
    if record.recommended.ref and record.recommended.ref not in keys:
        yield f"recommends {record.recommended.ref}, which is no option"
    for row in record.rows:
        if len(row.cells) != len(keys):
            yield f"row {row.label!r} has {len(row.cells)} cells for {len(keys)} options"
    for answer in record.answers:
        yield from _answer_faults(answer, keys)
    # Two branches, one with the answer and one with other words for the question, merge without a conflict.
    if record.answers and (seen := record.answers[-1].to) and seen != text_mark(record):
        yield "read differently when it was answered: does the answer still fit?"
    if record.sure == "taste" and record.recommended.ref:
        yield "is a matter of taste and recommends an option"
    if (undo := record.front.get("undo")) and not undo.startswith(UNDO):
        yield f"undo is {undo!r}, not one of {', '.join(UNDO)}"
    if record.own_state in (OPEN, WAITING) and not record.ask:
        yield "is open and asks nothing"


def _answer_faults(answer: Answer, keys: Sequence[str]) -> Iterator[str]:
    if answer.by not in WHO:
        yield f"is answered by {answer.by}, not one of {', '.join(WHO)}"
    if answer.option and keys and answer.option not in keys:
        yield f"is answered {answer.option}, which is no option"
    if answer.words and answer.by != "user":
        yield f"quotes words that are not the user's ({answer.by})"
    if not answer.words and not answer.option and not answer.effect:
        yield f"has an empty answer ({answer.on})"


def looks_like_path(ref: str) -> bool:
    return "/" in ref and "://" not in ref and " " not in ref


def sort_key(record: Record) -> tuple[int, str]:
    digits = re.match(r"\d+", record.id)
    return (int(digits[0]) if digits else 0, record.id)


def load(folder: Path, root: Path | None = None) -> Ledger:
    paths = [path for path in folder.glob("*.md") if ID_RE.match(path.stem)] if folder.is_dir() else []
    records = [parse(path.read_text(encoding="utf-8"), path.stem, path) for path in paths]
    return Ledger(tuple(sorted(records, key=sort_key)), folder, root)


# ---------------------------------------------------------------- putting off


def text_mark(record: Record) -> str:
    """What somebody reads and chooses between, and nothing else: an answer is given to this."""
    said = [
        record.front.get("short") or record.ask,
        *(f"{o.key}|{o.label or o.name}|{o.differs}" for o in record.options),
    ]
    return hashlib.sha256("\n".join(said).encode("utf-8")).hexdigest()[:10]


def fingerprint(ledger: Ledger, record: Record, *, rests_on: bool = True) -> str:
    """What the question is to whoever answers it. A context mended or a link added does not change it;
    other words, another advice, other work held up, or an answer to what it rests on does."""
    said = [
        record.front.get("short") or record.ask,
        *(f"{o.key}|{o.label or o.name}|{o.differs}" for o in record.options),
        f"{record.recommended.ref}|{record.sure}",
        *(link.text() for link in record.links("blocks")),
        *(
            f"{link.ref}|{ledger.state(ledger.by_id[link.ref])}"
            for link in record.links("depends-on")
            if rests_on and link.ref in ledger.by_id
        ),
    ]
    return hashlib.sha256("\n".join(said).encode("utf-8")).hexdigest()[:10]


def looks(record: Record) -> str:
    """All that a look at the question shows but its context, where the words that put it off are noted."""
    said = [record.ask, *map(repr, record.options), *map(repr, record.rows)]
    return hashlib.sha256("\n".join(said).encode("utf-8")).hexdigest()[:10]


def until_it_changes(ledger: Ledger, record: Record) -> str:
    """What `put-off` holds for that, after a "not now"."""
    return f"{UNCHANGED} {fingerprint(ledger, record)}"


def is_put_off(ledger: Ledger, record: Record, today: str) -> bool:
    """Until the question changes, until a day, or until something happens that no program can see."""
    until = record.front.get("put-off", "").strip()
    if until.startswith(f"{UNCHANGED} "):
        mark, _, seen = until.split()[1].rstrip(":").partition("+")
        if not seen:
            return mark == fingerprint(ledger, record)
        # Written by an earlier version where they asked for more: an answer
        # to what it rests on brings nothing new to choose. A mark written
        # before that was so has the states of those in it.
        marks = (fingerprint(ledger, record, rests_on=False), fingerprint(ledger, record))
        return mark in marks and seen == looks(record)
    return bool(until) and not (DAY_RE.fullmatch(until) and until <= today)


# ---------------------------------------------------------------- numbers


def claim_number(folder: Path, namespace: str, *, area: str = "", floor: int = 0) -> str:
    """The next number, taken so that no other session of this clone can take it too.

    The floor is every number that this clone has seen: in the folder, in the last commit, on the
    remote's default branch, and claimed by a session whose branch is not merged yet. `area` is where
    the claims of another kind of file are kept, and `floor` a number that is taken somewhere else.
    """
    root = plans.repo_root_of(folder)
    seen = {int(m[0]) for p in folder.glob("*.md") if (m := re.match(r"\d+", p.name))} | {floor}
    if root is None:
        return str(max(seen, default=0) + 1)
    rel = folder.resolve().relative_to(root.resolve()).as_posix()
    for ref in ("HEAD", "origin/HEAD"):
        listed = plans.git(["ls-tree", "--name-only", ref, f"{rel}/"], root) or ""
        seen |= {int(m[1]) for line in listed.splitlines() if (m := re.match(r".*/(\d+)[a-z]?\.md$", line))}
    area = area or (f"refs/decisions/{namespace}/" if namespace else "refs/decisions/id/")
    # Windows refuses one of two sessions that write the same object at the same moment ("Permission denied",
    # 1 of 960). The other one has written it by then, so asking again finds it there.
    writes = (plans.git(["hash-object", "-w", "--stdin"], root) for _ in range(3))
    target = next((written.strip() for written in writes if written), "")
    if not target:
        raise DecisionError(f"git could not write in {root}, so no number can be claimed")
    for _ in range(1000):
        claimed = plans.git(["for-each-ref", "--format=%(refname)", area], root) or ""
        seen |= {int(name.rsplit("/", 1)[1]) for name in claimed.split()}
        number = max(seen, default=0) + 1
        if plans.git(["update-ref", f"{area}{number}", target, "0" * len(target)], root) is not None:
            return str(number)
        seen.add(number)
    raise DecisionError("a thousand numbers in a row were taken: something else is wrong")


# ---------------------------------------------------------------- finding


STOP = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "can",
        "do",
        "for",
        "from",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "make",
        "more",
        "must",
        "not",
        "of",
        "on",
        "one",
        "or",
        "our",
        "own",
        "shall",
        "she",
        "so",
        "some",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "they",
        "this",
        "to",
        "too",
        "up",
        "us",
        "use",
        "was",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "would",
        "you",
        "your",
        "should",
        "could",
        "than",
        "only",
        "just",
        "all",
        "any",
        "each",
        "let",
    ]
)
WEIGHT = {"title": 3.0, "topic": 2.0}


def stem(word: str) -> str:
    """A rough stem: enough that `doors` finds `door` and `sizing` finds `size`."""
    for end in ("ations", "ation", "ings", "ing", "ies", "ers", "er", "ed", "es", "s", "ly"):
        if word.endswith(end) and len(word) - len(end) >= 3:
            word = word[: -len(end)] + ("y" if end == "ies" else "")
            break
    return word[:-1] if len(word) > 4 and word[-1] == word[-2] else word.rstrip("e")


def terms(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"[a-z][a-z0-9]+|\d+[a-z]?", text.lower()) if w not in STOP]


class Hit(NamedTuple):
    score: float
    entry: Entry


class Entry(NamedTuple):
    """Something `find` can return: a record, or a decision tagged in a plan."""

    record: Record | None
    title: str
    where: str
    fields: dict[str, str]


def record_entry(record: Record) -> Entry:
    fields = {
        "title": record.title,
        "topic": record.front.get("topic", "").replace("-", " "),
        "asked": f"{record.ask} {record.context}",
        "options": " ".join(o.name for o in record.options),
        "answered": " ".join(f"{a.words} {a.effect}" for a in record.answers),
        "names": f"{record.id} {record.front.get('also', '')} {record.front.get('other-words', '')}",
    }
    return Entry(record, record.title, record.path.name if record.path else record.id, fields)


def rank(entries: Sequence[Entry], query: str) -> list[Hit]:
    """Entries by BM25 over their words, the title and the topic counting for more."""
    counts: list[Counter[str]] = []
    weights: list[Counter[str]] = []
    for entry in entries:
        weighted: Counter[str] = Counter()
        for name, text in entry.fields.items():
            for term in terms(text):
                weighted[term] += WEIGHT.get(name, 1.0)  # type: ignore[assignment]
        weights.append(weighted)
        counts.append(Counter(weighted.keys()))
    if not entries:
        return []
    document_count = Counter(term for count in counts for term in count)
    lengths = [sum(w.values()) for w in weights]
    average = sum(lengths) / len(lengths) or 1.0
    hits: list[Hit] = []
    for entry, weighted, length in zip(entries, weights, lengths, strict=True):
        score = 0.0
        for term in set(terms(query)):
            if tf := weighted[term]:
                rarity = math.log(1 + (len(entries) - document_count[term] + 0.5) / (document_count[term] + 0.5))
                score += rarity * tf * 2.2 / (tf + 1.2 * (0.4 + 0.6 * length / average))
        if score:
            hits.append(Hit(score, entry))
    return sorted(hits, key=lambda hit: -hit.score)


def passage(entry: Entry, query: str) -> str:
    """The sentence of an entry that has most of the words asked for: why it was found."""
    wanted = set(terms(query))
    text = " ".join(entry.fields.get(name, "") for name in ("answered", "asked", "options"))
    sentences = [s for s in re.split(r"(?<=[.;:?!])\s+", one_line(text)) if s]
    return max(sentences, key=lambda s: len(wanted & set(terms(s))), default="")


def unknown_words(entries: Sequence[Entry], words: Sequence[str]) -> list[str]:
    """The words of a query that no entry has: a search by them found nothing, whatever it shows."""
    known = {term for entry in entries for text in entry.fields.values() for term in terms(text)}
    return [word for word in words if (found := terms(word)) and not known & set(found)]


def tag_entries(folder: Path, root: Path) -> list[Entry]:
    """The `[DECISION: …]` tags of the plans, which `find` reads and nothing copies."""
    out: list[Entry] = []
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for number, tag, _ in plans.tag_lines("\n".join(lines)):
            if tag != "DECISION":
                continue
            text = lines[number - 1].split("[DECISION:", 1)[1]
            for line in lines[number : number + 12]:
                if text.count("]") > text.count("[") or not line.strip():
                    break
                text += " " + line.strip()
            text = one_line(text.rstrip("] "))
            where = path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)
            fields = {"title": text[:90], "topic": path.stem[11:].replace("-", " "), "answered": text}
            out.append(Entry(None, text, f"{where}:{number}", fields))
    return out


# ---------------------------------------------------------------- citations


# A number in a sentence, never the year of a date: "decision 13c, 2026-12-21" names one decision.
CITED = r"\d{1,4}[a-z]?(?![\w-]*\d)\b"
CITE_RE = re.compile(rf"\b(?:decisions?|questions?)\s+({CITED}(?:(?:, | and | or | to ){CITED})*)", re.IGNORECASE)
PLAN_LINKS = ("blocks", "carried-out", "evidence")  # what a record can say of a plan
TEXT_SUFFIXES = (".md", ".py", ".js", ".ts", ".yaml", ".yml", ".toml", ".txt", ".rs", ".go")


class Citation(NamedTuple):
    where: str
    name: str
    line: str


def citations(root: Path, ledger: Ledger) -> Iterator[Citation]:
    """Each place in the tracked files that names a decision by number, the ledger itself left out."""
    listed = plans.git(["ls-files"], root) or ""
    for rel in listed.splitlines():
        path = root / rel
        if path.suffix not in TEXT_SUFFIXES or path.is_relative_to(ledger.folder) or not path.is_file():
            continue
        yield from _cited_in(path, rel)


def _cited_in(path: Path, shown: str) -> Iterator[Citation]:
    for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        for match in CITE_RE.finditer(line):
            for name in re.findall(r"\d+[a-z]?", match[1]):
                yield Citation(f"{shown}:{number}", name, line)


def plans_naming(folder: Path | None, ledger: Ledger, record: Record) -> list[str]:
    """The plans that say "decision 417", worked out on reading: nobody keeps this end of the link."""
    files = sorted(folder.glob("*.md")) if folder and folder.is_dir() else []
    return [path.name for path in files if any(record in ledger.named(c.name) for c in _cited_in(path, path.name))]


def of_plan(folder: Path | None, ledger: Ledger, plan: str) -> list[Record]:
    """The decisions of a plan: those that link to it, and those it names. A plan that was retired and is
    gone still has the first kind, so its name is enough."""
    name = Path(plan).name.removesuffix(".md")
    files = sorted(folder.glob("*.md")) if folder and folder.is_dir() else []
    stems = {path.stem for path in files} | {
        Path(link.ref).stem for r in ledger.records for key in PLAN_LINKS for link in r.links(key) if "/" in link.ref
    }
    found = sorted(stem for stem in stems if stem == name) or sorted(stem for stem in stems if name in stem)
    if len(found) != 1:
        which = f"is part of {', '.join(found)}: say which" if found else "is no plan here, and no decision links to it"
        raise DecisionError(f"{plan} {which}")
    cited = [c for path in files if path.stem == found[0] for c in _cited_in(path, path.name)]
    named = {record.id for c in cited for record in ledger.named(c.name)}
    linked = {
        r.id for r in ledger.records for key in PLAN_LINKS for ln in r.links(key) if Path(ln.ref).stem == found[0]
    }
    return [record for record in ledger.records if record.id in named | linked]


def in_week(record: Record, week: str) -> bool:
    """Whether it was asked or answered in that ISO week, `2026-W52`."""
    return week in {_week(record.front.get("asked", "")), *(_week(answer.on) for answer in record.answers)}


def _week(day: str) -> str:
    try:
        year, number, _ = date.fromisoformat(day).isocalendar()
    except ValueError:  # not written down, or not a day
        return ""
    return f"{year}-W{number:02}"


def commits_naming(root: Path, number: str) -> list[tuple[str, str]]:
    """The commits whose message names a decision: by a `Decision: 414` trailer or in a sentence."""
    pattern = rf"(decisions?|questions?):? ([0-9a-z]+(, | and | to ))*{number}([^0-9a-z]|$)"
    found = plans.git(["log", "-i", "-E", f"--grep={pattern}", "--format=%h%x09%s"], root) or ""
    return [(sha, subject) for sha, _, subject in (line.partition("\t") for line in found.splitlines())]


# ---------------------------------------------------------------- output


def as_json(ledger: Ledger, records: Iterable[Record]) -> dict[str, object]:
    chosen = list(records)
    ids = {record.id for record in chosen}
    return {
        "schema": SCHEMA,
        "records": [_record_json(ledger, record) for record in chosen],
        "faults": [fault._asdict() for fault in ledger.faults if fault.id in ids],
    }


def _record_json(ledger: Ledger, record: Record) -> dict[str, object]:
    front = record.front
    out: dict[str, object] = {
        "id": record.id,
        "aliases": [link.ref for link in record.links("also")],
        "title": record.title,
        "topic": front.get("topic", ""),
        "state": ledger.state(record),
        "asked": front.get("asked", ""),
        "asked_by": front.get("asked-by", ""),
        "short": front.get("short", ""),
        "ask": record.ask,
        "context": record.context,
        "options": [option._asdict() for option in record.options],
        "rows": [row_json(row) for row in record.rows],
        "recommendation": {
            "option": record.recommended.ref,
            "why": record.recommended.note,
            "sure": record.sure,
        },
        "otherwise": record.otherwise,
        "waiting_for": front.get("waiting-for", ""),
        "blocks": [_ref_json(link) for link in record.links("blocks")],
        "answers": [_answer_json(answer) for answer in record.answers],
        "replaces": [{"id": link.ref, "part": link.note} for link in record.links("replaces")],
        "replaced_by": [{"id": link.ref, "part": link.note} for link in ledger.replaced_by.get(record.id, ())],
        "depends_on": [link.ref for link in record.links("depends-on")],
        "needed_by": [link.ref for link in ledger.needed_by.get(record.id, ())],
        "related": [{"id": link.ref, "why": link.note} for link in record.links("related")],
        "carried_out": [_ref_json(link) for link in record.links("carried-out")],
        "evidence": [{"label": link.note or link.ref, "ref": link.ref} for link in record.links("evidence")],
        "other_words": front.get("other-words", ""),
        "source": record.path.as_posix() if record.path else "",
    }
    if acting := front.get("acting-on"):
        option, _, rest = acting.partition(" since ")
        on, _, by = rest.partition(" by ")
        out["acting_on"] = {"option": option, "on": on, "by": by or "agent"}
    if group := front.get("round"):
        out["round"] = group
    if undo := front.get("undo"):
        how, _, why = undo.partition(": ")
        out["undo"] = {"how": how, "why": why}
    if will := front.get("will"):
        out["will"] = will
    if new := front.get("new"):
        out["new"] = new
    if put_off := front.get("put-off"):
        out["put_off"] = {"until": put_off}
    if front.get("withdrawn"):
        out["withdrawn"] = front["withdrawn"]
    return out


# A cell of a row of pictures: the picture, or words in the place of one, `=the same as today`.
CELL_RE = re.compile(r"!\[[^\]]*\]\((?:(=.*)|([^)\"]+?)(?: \"[^\"]*\")?)\)", re.DOTALL)


def row_json(row: Row) -> dict[str, object]:
    """Pictures where any cell is one; words beside them then begin with `=`."""
    found = [CELL_RE.fullmatch(cell) for cell in row.cells]
    if any(m and m[2] for m in found):
        cells = [m[1] or m[2] if m else f"={cell}" if cell else "" for m, cell in zip(found, row.cells, strict=True)]
        return {"label": row.label, "kind": "pictures", "cells": cells}
    return {"label": row.label, "kind": "words", "cells": list(row.cells)}


def _answer_json(answer: Answer) -> dict[str, object]:
    out: dict[str, object] = {
        "on": answer.on,
        "by": answer.by,
        "option": answer.option,
        "words": answer.words,
        "effect": answer.effect,
        **({"to": answer.to} if answer.to else {}),
        **({"given": answer.given} if answer.given else {}),
    }
    return out if answer.exact else {**out, "exact": False}


def _ref_json(link: Link) -> dict[str, str]:
    if ID_RE.match(link.ref):
        kind = "decision"
    elif re.fullmatch(r"[0-9a-f]{7,40}", link.ref):
        kind = "commit"
    elif looks_like_path(link.ref):
        kind = "plan" if link.ref.startswith("plans/") else "page" if link.ref.endswith(".md") else "file"
    else:
        kind = "text"
    return {"kind": kind, "ref": link.ref, "why": link.note}


def shorten(text: str, width: int) -> str:
    flat = one_line(text)
    return flat if len(flat) <= width else flat[: width - 1].rstrip() + "…"


def headline(ledger: Ledger, record: Record) -> str:
    state = ledger.state(record)
    last = record.answers[-1] if record.answers else None
    when = f" {last.on} by {'the user' if last.by == 'user' else last.by}" if last else ""
    if state == REPLACED:
        when = f" by {', '.join(r.id for r in ledger.successors(record))}"
    elif state in (OPEN, WAITING):
        if until := record.front.get("put-off"):
            when += ", put off until it changes" if until.startswith(UNCHANGED) else f", put off until {until}"
        when += f", acting on {record.front['acting-on']}" if record.front.get("acting-on") else ""
    return f"{record.id:<5} [{state}{when}] {record.title}"


def brief(ledger: Ledger, record: Record) -> list[str]:
    """A record in two to four lines: enough to know whether it binds the work at hand."""
    out = [headline(ledger, record)]
    if record.answers:
        last = record.answers[-1]
        if last.option:
            name = next((o.name for o in record.options if o.key == last.option), "")
            out.append(f"      {last.option}{'' if last.exact else ' (changed)'}{': ' + name if name else ''}")
        if last.words:
            out.append(f'      "{shorten(last.words, 220)}"')
        if last.effect:
            out.append(f"      {shorten(last.effect, 260)}")
    elif record.ask:
        out.append(f"      {shorten(record.ask, 260)}")
    out += [f"      in part replaced by {ln.ref}: {ln.note}" for ln in ledger.replaced_by.get(record.id, ()) if ln.note]
    return out


# ---------------------------------------------------------------- where


class Place(NamedTuple):
    folder: Path
    root: Path | None  # what paths in a record are relative to
    plans: Path | None
    namespace: str  # keeps the claims of several repos apart in one store


def store_at(path: Path) -> plans.Store | None:
    """The plans store when `path` is in it. It belongs to no project, so no rule routes it."""
    config = plans.Workspace(path).config
    root = plans.repo_root_of(path) if config.exists else None
    own = config.store.path.expanduser()
    return replace(config.store, path=root) if root and root.resolve() == own.resolve() else None


def place(args: argparse.Namespace) -> Place:
    if args.dir:
        folder = Path(args.dir).expanduser().resolve()
        root = plans.repo_root_of(folder if folder.is_dir() else folder.parent)
        return Place(folder, root, root / "plans" if root else None, "")
    if store := store_at(args.path):
        area = store.path / plans.UNSCOPED_DIR
        return Place(area / OFFICE_AREA, store.path, area, plans.UNSCOPED_DIR)
    routing = plans.Workspace(args.path).require_routable()
    root = routing.repo_root
    if routing.rule and routing.rule.write == "store":
        if routing.writes_refused or routing.store is None:
            raise plans.NeedsDecision("the plans store refuses writes for this repo: see plans.py where")
        store = routing.store.path.expanduser()
        rel = routing.write_dir.relative_to(store).as_posix()
        return Place(store / STORE_AREA / rel, root, routing.write_dir, rel)
    if root is None:
        raise DecisionError("not inside a repo: pass --path <repo> or --dir <folder>")
    return Place(root / REPO_DIR, root, root / "plans", "")


# ---------------------------------------------------------------- commands


# A line of dashes under text makes that text a heading, which a Markdown formatter then writes as `##`.
UNDERLINE_RE = re.compile(r"^.*\S.*\n {0,3}(?:-+|=+)[ \t]*$", re.MULTILINE)


def reads_back(record: Record) -> bool:
    """Whether the file gives this very record again, also after a formatter: a heading in a field does not."""
    fields = (record.ask, record.context, *(answer.effect for answer in record.answers))
    if any(UNDERLINE_RE.search(field) for field in fields):
        return False
    return parse(render(record), record.id, record.path) == record


def _unheard(record: Record) -> str:
    named = ", ".join(repr(heading) for heading in record.unknown)
    return (
        f"no field holds what stands under {named}. What is said around a question goes under `## Asked`, "
        "after its first paragraph; what came later, into another answer"
    )


def save(record: Record) -> None:
    if record.path is None:
        raise DecisionError(f"decision {record.id} has no file")
    if record.unknown:
        raise DecisionError(f"{record.id} is not written, or text would be lost: {_unheard(record)}")
    if not reads_back(record):
        raise DecisionError(f"decision {record.id} would not read back as given: a heading or a quote inside a field?")
    record.path.parent.mkdir(parents=True, exist_ok=True)
    try:
        before = record.path.read_text(encoding="utf-8")
    except FileNotFoundError:
        before = ""
    text = render(record)
    if before and parse(kept := _kept(before, record), record.id, record.path) == record:
        text = kept
    record.path.write_text(text, encoding="utf-8", newline="\n")


def _links(values: Sequence[str]) -> str:
    return ", ".join(values)


def _front_from(args: argparse.Namespace, old: dict[str, str]) -> dict[str, str]:
    """The frontmatter with what the flags say: a list flag adds, a single one replaces."""
    front = dict(old)
    for key in KEYS:
        given = getattr(args, key.replace("-", "_"), None)
        if not given:
            continue
        if key in LISTS:
            held = [link.text() for link in split_links(front.get(key, ""))]
            front[key] = _links([*held, *(v for v in given if v not in held)])
        else:
            front[key] = one_line(given)
    return front


def _answer_from(args: argparse.Namespace) -> Answer | None:
    if not (args.words or args.effect or args.option):
        return None
    by = args.by or ("user" if args.words else "")
    if not by:
        raise DecisionError("no --words of the user: say who decided with --by agent, council or user")
    if args.words and by != "user":
        raise DecisionError("--words is for the user's own words; put anybody else's reading in --effect")
    return Answer(
        args.on or plans.today(),
        by,
        args.option or "",
        not args.changed,
        spoken(args.words or ""),
        (args.effect or "").strip(),
    )


def _report(ledger: Ledger, record: Record, did: str) -> int:
    fresh = load(ledger.folder, ledger.root)
    now = fresh.by_id[record.id]
    print(f"{did}: {now.path}")
    print("\n".join(brief(fresh, now)))
    faults = [f for f in fresh.faults if f.id == record.id]
    for fault in faults:
        print(f"FAULT {fault.id} {fault.what}")
    for why in _not_to_be_shown(fresh, now):
        print(f"NOT YET FIT TO BE SHOWN: {why}")
    return 1 if faults else 0


def _not_to_be_shown(ledger: Ledger, record: Record) -> list[str]:
    """What a page would refuse of an open question, in the desk's words: its limits stand there alone."""
    if ledger.state(record) != OPEN:
        return []
    import desk_questions  # noqa: PLC0415 - it imports this module, so not at the top

    return desk_questions.word_faults(record)


def _room_in_round(ledger: Ledger, front: dict[str, str], number: str = "") -> None:
    """Refuses a question that may not join its round: one too many, or one that holds work up."""
    if not (name := front.get("round", "")):
        return
    import desk_questions  # noqa: PLC0415 - it imports this module, so not at the top

    if front.get("blocks"):
        raise DecisionError("what holds work up is asked by itself: leave --round or --blocks out")
    key, most = desk_questions.round_key(name), desk_questions.MOST_IN_A_ROUND
    there = [
        record.id
        for record in ledger.records
        if record.id != number
        and ledger.state(record) in (OPEN, WAITING)
        and desk_questions.round_key(record.front.get("round", "")) == key
    ]
    if len(there) >= most:
        raise DecisionError(f"the round {name!r} is full, {most} at most: {', '.join(there)}. Name another round")


def cmd_new(args: argparse.Namespace, at: Place) -> int:
    ledger = load(at.folder, at.root)
    options = tuple(_option(value) for value in args.options or ())
    rows = tuple(Row(label.strip(), _cells(cells)) for label, _, cells in (v.partition(":") for v in args.row or ()))
    key, _, why = (args.recommend or "").partition(":")
    answer = _answer_from(args)
    if answer is None and not args.ask:
        raise DecisionError("say what is asked with --ask, or what was decided with --words or --effect")
    similar = [] if args.anyway else rank([record_entry(r) for r in ledger.records], args.title)[:3]
    front = _front_from(args, {"asked": args.on or plans.today()})
    if answer is None:
        _room_in_round(ledger, front)
    number = claim_number(at.folder, at.namespace)
    record = Record(
        number,
        one_line(args.title),
        at.folder / f"{number}.md",
        one_line(args.ask or ""),
        _wrapped_paragraphs((args.context or "").strip()),
        options,
        rows,
        Link("" if args.sure == "taste" else key.strip(), one_line(why)),
        args.sure or "",
        one_line(args.otherwise or ""),
        (answer,) if answer else (),
        front,
    )
    save(record)
    code = _report(ledger, record, "wrote")
    replaced = split_links(front.get("replaces", ""))
    for link in replaced:
        print(f"replaces {link.text()}, which now says so by itself")
    linked = {link.ref for link in replaced}
    near = [hit.entry.record for hit in similar if hit.entry.record and hit.entry.record.id not in linked]
    for old in near:
        print(f"near:  {headline(ledger, old)}")
    if near:
        print(f"       if it changes one of these: decisions.py set {number} --replaces '<id> (<which part>)'")
    return code


def _option(value: str) -> Option:
    key, sep, rest = value.partition(":")
    if not sep or not key.strip() or "," in key:
        raise DecisionError(f"an option is 'A: its name | what sets it apart | a short label', not {value!r}")
    name, differs, label = (*map(one_line, rest.split("|", 2)), "", "")[:3]
    return Option(key.strip(), name, differs, label)


def cmd_answer(args: argparse.Namespace, at: Place) -> int:
    ledger = load(at.folder, at.root)
    record = ledger.get(args.id)
    answer = _answer_from(args)
    if answer is None:
        raise DecisionError("an answer needs --words, --option or --effect")
    front = {k: v for k, v in _front_from(args, record.front).items() if k not in ANSWER_ENDS}
    changed = replace(record, answers=(*record.answers, answer), front=front)
    save(changed)
    return _report(ledger, changed, "answered")


REPLY_RE = re.compile(r"(?:^|(?<=[\s.;,]))(\d{1,4}[a-z]?(?:(?:, | and | to )\d{1,4}[a-z]?)*)\s*:\s*")
QUOTED = r'"(?:\\.|[^"\\])*"'  # the user's own words, as a page writes them (JSON)
NOT_NOW = ("not now", "later", "skip")
NONE_OF = "none of these"
OWN_WORDS = "in my words"
SHOW_MORE = "show me more"


class Reply(NamedTuple):
    """One answer of a pasted message. `problem` says why it was not understood; then nothing is written."""

    id: str
    words: str
    option: str = ""
    put_off: bool = False
    problem: str = ""
    changed: bool = False  # an option with words of their own: the words hold


def read_reply(text: str, ledger: Ledger) -> list[Reply]:
    """`390: on the front page. 414: yes. 392: not now.` as answers, matched and never guessed.

    A number inside quotes is the user's own text and starts no answer.
    """
    marks = list(REPLY_RE.finditer(re.sub(QUOTED, lambda quoted: "_" * len(quoted[0]), text)))
    out: list[Reply] = []
    for i, mark in enumerate(marks):
        words = one_line(text[mark.end() : marks[i + 1].start() if i + 1 < len(marks) else None])
        names = re.findall(r"\d+[a-z]?", mark[1])
        for first, last in re.findall(r"(\d+) to (\d+)", mark[1]):
            names += [str(n) for n in range(int(first) + 1, int(last))]
        out += [_match(name, words, ledger) for name in sorted(names, key=lambda n: (len(n), n))]
    given: dict[str, set[Reply]] = {}
    for reply in out:
        given.setdefault(reply.id, set()).add(reply)
    once = {number: replies.pop() for number, replies in given.items() if len(replies) == 1}
    twice = [Reply(number, "", problem="is answered twice, differently") for number in given if number not in once]
    return [*once.values(), *twice]


def _match(name: str, words: str, ledger: Ledger) -> Reply:
    try:
        record = ledger.get(name)
    except DecisionError as exc:
        return Reply(name, words, problem=str(exc))
    if ledger.state(record) not in (OPEN, WAITING):
        return Reply(record.id, words, problem=f"is {ledger.state(record)} already: use `answer` to correct it")
    said, own = words, ""
    if quoted := re.fullmatch(rf"(.*?)\s*:?\s*({QUOTED})[.,;]?", words):
        said, own = quoted[1], _unquoted(quoted[2])
    if not _plain(said) and not own:
        return Reply(record.id, words, problem="has no answer after its number")
    return _phrase(record, words, said, own) or _choice(record, words, said, own)


def _phrase(record: Record, words: str, said: str, own: str) -> Reply | None:
    """An answer that is no option: not now, show me more, none of these, in my words."""
    plain = _plain(said)
    if plain in NOT_NOW:
        return Reply(record.id, own or words, put_off=True)
    if plain == SHOW_MORE:
        return Reply(record.id, words, problem="asks to see more before it is answered")
    for phrase in (NONE_OF, OWN_WORDS):
        if plain.startswith(phrase):
            own = own or said[len(phrase) :].lstrip(" :")
            return Reply(record.id, own, problem="" if own else f"says {phrase}, and not what")
    return None if record.options and plain else Reply(record.id, own or words)


def _choice(record: Record, words: str, said: str, own: str) -> Reply:
    plain = _plain(said)
    options = [o for o in record.options if plain in _names_of(o)]
    if not options and plain in ("yes", "ok", "accept", "as you recommend") and record.recommended.ref:
        options = [o for o in record.options if o.key == record.recommended.ref]
    if len(options) == 1:
        return Reply(record.id, own or words, options[0].key, changed=bool(own))
    known = "; ".join(f"{o.key}, {o.label or o.name}" for o in record.options)
    return Reply(record.id, words, problem=f"is none of: {known}")


def _unquoted(text: str) -> str:
    try:
        return spoken(str(json.loads(text)))
    except json.JSONDecodeError:  # typed by hand, with a backslash that means itself
        return one_line(text[1:-1])


def _names_of(option: Option) -> set[str]:
    return {_plain(name) for name in (option.key, option.name, f"{option.key} {option.name}", option.label)} - {""}


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", one_line(text).lower()).strip()


def cmd_reply(args: argparse.Namespace, at: Place) -> int:
    """The user's pasted answers: what each was understood as, and with --apply written down."""
    ledger = load(at.folder, at.root)
    text = Path(args.file).read_text(encoding="utf-8") if args.file else " ".join(args.text)
    replies = read_reply(text, ledger)
    if not replies:
        raise DecisionError("no answer in it: each starts with a number and a colon, '414: yes'")
    for reply in replies:
        if reply.problem:
            print(f"{reply.id:<5} NOT UNDERSTOOD: {reply.words!r} {reply.problem}")
            continue
        meant = "put off" if reply.put_off else f"option {reply.option}" if reply.option else "their own words"
        print(f"{reply.id:<5} {meant}: {reply.words!r}")
        if args.apply:
            save(_with_reply(ledger, ledger.get(reply.id), reply, args.on or plans.today()))
    wrong = sum(bool(reply.problem) for reply in replies)
    print(
        f"{len(replies) - wrong} understood, {wrong} not" + ("" if args.apply else "; nothing written without --apply")
    )
    return 1 if wrong else 0


def _with_reply(ledger: Ledger, record: Record, reply: Reply, on: str) -> Record:
    if reply.put_off:
        why = "" if _plain(reply.words) in NOT_NOW else f": {reply.words}"
        return replace(record, front={**record.front, "put-off": f"{UNCHANGED} {fingerprint(ledger, record)}{why}"})
    front = {k: v for k, v in record.front.items() if k not in ANSWER_ENDS}
    answer = Answer(on, "user", reply.option, exact=not reply.changed, words=reply.words)
    return replace(record, answers=(*record.answers, answer), front=front)


def cmd_set(args: argparse.Namespace, at: Place) -> int:
    ledger = load(at.folder, at.root)
    record = ledger.get(args.id)
    front = _front_from(args, record.front)
    for key in args.drop or ():
        front.pop(key, None)
    said = (args.ask, args.context, args.otherwise)
    if record.answers and any(text is not None for text in said):
        raise DecisionError(f"{record.id} is answered, and an answer is to what was asked: write a new one")
    if args.ask is not None and not one_line(args.ask):
        raise DecisionError("--ask is empty: a question asks something")
    if (args.round or args.blocks) and not record.answers:
        _room_in_round(ledger, front, record.id)
    changed = replace(
        record,
        front=front,
        ask=record.ask if args.ask is None else one_line(args.ask),
        context=record.context if args.context is None else _wrapped_paragraphs(args.context.strip()),
        otherwise=record.otherwise if args.otherwise is None else one_line(args.otherwise),
    )
    if args.put_off == UNCHANGED:
        # Of the question as it stands after the other flags, so that this very call does not wake it.
        front["put-off"] = f"{UNCHANGED} {fingerprint(ledger, changed)}"
    if changed == record:
        raise DecisionError("nothing to set: see decisions.py set --help")
    save(changed)
    return _report(ledger, changed, "set")


def cmd_show(args: argparse.Namespace, at: Place) -> int:
    ledger = load(at.folder, at.root)
    chosen = [ledger.get(name) for name in args.id]
    if args.json:
        payload = as_json(ledger, chosen)
        for shown in cast("list[dict[str, list[dict[str, str]]]]", payload["records"]) if at.root else ():
            named = commits_naming(cast("Path", at.root), str(shown["id"]))
            held = {link["ref"] for link in shown["carried_out"]}
            shown["carried_out"] += [{"kind": "commit", "ref": s, "why": w} for s, w in named if s not in held]
        for shown, record in zip(cast("list[dict[str, object]]", payload["records"]), chosen, strict=True):
            shown["cited_by"] = plans_naming(at.plans, ledger, record)
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0
    for record in chosen:
        print(headline(ledger, record))
        for link in ledger.replaced_by.get(record.id, ()):
            print(
                f"      {'in part ' if link.note else ''}replaced by {link.ref}{': ' + link.note if link.note else ''}"
            )
        for link in ledger.needed_by.get(record.id, ()):
            print(f"      {link.ref} rests on it")
        for sha, subject in commits_naming(at.root, record.id) if at.root else ():
            print(f"      {sha} {shorten(subject, 100)}")
        for plan in plans_naming(at.plans, ledger, record):
            print(f"      named in {plan}")
        print()
        print(record.path.read_text(encoding="utf-8") if record.path else "")
    return 0


def cmd_list(args: argparse.Namespace, at: Place) -> int:
    ledger = load(at.folder, at.root)
    if args.week and not re.fullmatch(r"\d{4}-W\d{2}", args.week):
        raise DecisionError(f"{args.week} is no week: write it as 2026-W52")
    # Who names a plan or a week wants what was decided too.
    wanted = args.state or (STATES if args.all or args.plan or args.week else (OPEN, WAITING))
    chosen = of_plan(at.plans, ledger, args.plan) if args.plan else list(ledger.records)
    chosen = [r for r in chosen if ledger.state(r) in wanted and (not args.week or in_week(r, args.week))]
    if args.topic:
        chosen = [r for r in chosen if r.front.get("topic") == args.topic]
    if args.json:
        print(json.dumps(as_json(ledger, chosen), indent=2, ensure_ascii=False))
        return 0
    for record in chosen:
        print(headline(ledger, record))
        if record.front.get("waiting-for"):
            print(f"      waits for {record.front['waiting-for']}")
        if record.front.get("blocks") and ledger.state(record) in (OPEN, WAITING):
            print(f"      holds up {record.front['blocks']}")
    counted = chosen if args.plan or args.week else ledger.records
    tally = Counter(ledger.state(r) for r in counted)
    print(f"{len(counted)} decision(s): " + ", ".join(f"{tally[s]} {s}" for s in STATES if tally[s]))
    return 0


def cmd_find(args: argparse.Namespace, at: Place) -> int:
    ledger = load(at.folder, at.root)
    entries = [record_entry(record) for record in ledger.records]
    if at.plans and not args.records_only:
        entries += tag_entries(at.plans, at.root or at.plans.parent)
    words = " ".join(args.words).split()
    query = " ".join(words)
    hits = rank(entries, query)
    if args.json:
        found = [hit.entry.record for hit in hits[: args.limit] if hit.entry.record]
        print(json.dumps(as_json(ledger, found), indent=2, ensure_ascii=False))
        return 0
    shown: set[str] = set()
    for hit in hits[: args.limit]:
        _print_hit(ledger, hit.entry, query, shown)
    if len(hits) > args.limit:
        print(f"{len(hits) - args.limit} more have one of these words: --limit {args.limit * 3}")
    if unknown := unknown_words(entries, words):
        print(f"nothing recorded has: {', '.join(unknown)}")
    print("not there? try the plain names of the things it touches, or `list --all`: every title, one line each")
    return 0


def _print_hit(ledger: Ledger, entry: Entry, query: str, shown: set[str]) -> None:
    if entry.record is None:
        print(f"-     [in a plan] {entry.where}\n      {shorten(entry.title, 240)}")
        return
    for record in (entry.record, *ledger.successors(entry.record)):
        if record.id in shown:
            continue
        shown.add(record.id)
        print(headline(ledger, record))
        why = passage(record_entry(record), query)
        if why and one_line(why) != record.title:
            print(f"      {shorten(why, 240)}")


def cmd_check(args: argparse.Namespace, at: Place) -> int:
    ledger = load(at.folder, at.root)
    faults = [f"{fault.id} {fault.what}" for fault in ledger.faults]
    if args.citations:
        if at.root is None:
            raise DecisionError("--citations needs a repo to read")
        for cite in citations(at.root, ledger):
            found = ledger.named(cite.name)
            if not found:
                faults.append(f"{cite.where} names decision {cite.name}, which is not there")
            elif len(found) == 1 and ledger.state(found[0]) == REPLACED:
                now = [r.id for r in ledger.successors(found[0])]
                if not any(re.search(rf"\b{n}\b", cite.line) for n in now):
                    faults.append(f"{cite.where} names decision {cite.name}, which {', '.join(now)} replaced")
    print("\n".join(faults) if faults else f"{len(ledger.records)} decision(s), no fault")
    unfit = {record.id: why for record in ledger.records if (why := _not_to_be_shown(ledger, record))}
    unwritten = [number for number in unfit if not ledger.by_id[number].front.get("short")]
    for number in (number for number in unfit if number not in unwritten):
        print(f"NOTE {number} is not yet fit to be shown: {'; '.join(unfit[number])}")
    if unwritten:
        print(f"NOTE no short question yet, so no page can show them: {', '.join(unwritten)}")
    return 1 if faults else 0


def from_json(data: dict[str, Any], folder: Path) -> Record:
    """A record from its `--json` form. What is worked out on reading (`replaced_by`, `state`) is ignored."""

    def refs(key: str, name: str, note: str) -> str:
        return ", ".join(Link(str(i[name]), one_line(str(i.get(note) or ""))).text() for i in data.get(key) or ())

    acting = data.get("acting_on") or {}
    front = {
        "asked": data.get("asked"),
        "asked-by": data.get("asked_by"),
        "short": data.get("short"),
        "topic": data.get("topic"),
        "round": data.get("round"),
        "also": ", ".join(data.get("aliases") or ()),
        "other-words": data.get("other_words"),
        "waiting-for": data.get("waiting_for"),
        "acting-on": f"{acting['option']} since {acting['on']} by {acting.get('by', 'agent')}" if acting else "",
        "replaces": refs("replaces", "id", "part"),
        "depends-on": ", ".join(data.get("depends_on") or ()),
        "related": refs("related", "id", "why"),
        "blocks": refs("blocks", "ref", "why"),
        "carried-out": refs("carried_out", "ref", "why"),
        "evidence": refs("evidence", "ref", "label"),
        "withdrawn": data.get("withdrawn"),
        "will": data.get("will"),
        "new": data.get("new"),
    }
    undo = data.get("undo") or {}
    front["undo"] = ": ".join(part for part in (undo.get("how"), undo.get("why")) if part)
    front["put-off"] = (data.get("put_off") or {}).get("until")
    advice = data.get("recommendation") or {}
    number = str(data.get("id") or "")
    return Record(
        number,
        one_line(data.get("title") or ""),
        folder / f"{number}.md",
        one_line(data.get("ask") or ""),
        (data.get("context") or "").strip(),
        tuple(
            Option(*(one_line(str(o.get(name) or "")) for name in Option._fields)) for o in data.get("options") or ()
        ),
        tuple(Row(one_line(r["label"]), _row_cells(r)) for r in data.get("rows") or ()),
        Link(advice.get("option") or "", one_line(advice.get("why") or "")),
        advice.get("sure") or "",
        one_line(data.get("otherwise") or ""),
        tuple(
            Answer(
                a["on"],
                a["by"],
                a.get("option") or "",
                a.get("exact", True),
                spoken(a.get("words") or ""),
                a.get("effect") or "",
                a.get("to") or "",
                a.get("given") or "",
            )
            for a in data.get("answers") or ()
        ),
        {key: one_line(value) for key, value in front.items() if value},
    )


def _row_cells(row: dict[str, Any]) -> tuple[str, ...]:
    pictures = row.get("kind") == "pictures"
    words = [not pictures or not cell or cell.startswith("=") for cell in row["cells"]]
    return tuple(
        one_line(cell.removeprefix("=") if pictures else cell) if plain else f"![]({cell})"
        for plain, cell in zip(words, row["cells"], strict=True)
    )


def _records_in(source: Path, folder: Path) -> list[Record]:
    data = json.loads(source.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise DecisionError(f"{source} is not {SCHEMA}")
    given = [from_json(item, folder) for item in data["records"]]
    twice = [number for number, count in Counter(r.id for r in given if r.id).items() if count > 1]
    if twice:
        raise DecisionError(f"the file has these numbers more than once: {', '.join(twice)}")
    if bad := [r.id for r in given if r.id and not ID_RE.match(r.id)]:
        raise DecisionError(f"not a number, or a number and one letter: {', '.join(bad)}")
    return given


def cmd_import(args: argparse.Namespace, at: Place) -> int:
    """Records from a JSON file in the `--json` form: a list of what would happen, then `--apply`."""
    held = load(at.folder, at.root)
    given = _records_in(Path(args.file), at.folder)
    fresh = [r for r in given if r.id not in held.by_id]
    numbered = [r for r in fresh if r.id]
    after = Ledger(tuple(sorted([*held.records, *numbered], key=sort_key)), at.folder, at.root)
    print(f"{len(given)} in the file: {len(given) - len(fresh)} already here, {len(numbered)} keep their number,")
    print(f"{len(fresh) - len(numbered)} have none and get the next free ones")
    broken = [record for record in fresh if not reads_back(record)]
    lines = [f"FAULT {fault.id} {fault.what}" for fault in after.faults]
    lines += [f"FAULT {r.id or shorten(r.title, 60)}: a heading or a quote inside a field" for r in broken]
    if args.apply and broken:
        raise DecisionError("nothing written, these would not read back:\n" + "\n".join(lines[-len(broken) :]))
    if args.apply:
        _write_all(fresh, at)
        lines.append(f"wrote {len(fresh)} record(s) in {at.folder}")
    else:
        lines += [f"would write {headline(after, record)}" for record in fresh]
        lines.append("nothing written: --apply writes them")
    print("\n".join(lines))
    return 0


def _write_all(records: Sequence[Record], at: Place) -> None:
    """The numbered ones first, so that a new number is higher than any of theirs."""
    for record in sorted(records, key=lambda r: not r.id):
        number = record.id or claim_number(at.folder, at.namespace)
        save(replace(record, id=number, path=at.folder / f"{number}.md"))


def cmd_renumber(args: argparse.Namespace, at: Place) -> int:
    ledger = load(at.folder, at.root)
    source = Path(args.file) if args.file else ledger.get(args.id).path
    if source is None or not source.is_file():
        raise DecisionError(f"no file {source}")
    number = claim_number(at.folder, at.namespace)
    target = at.folder / f"{number}.md"
    target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    if not args.file:
        source.unlink()
    print(f"decision {args.id} is now {number}: {target}")
    for record in ledger.records:
        for key in ("replaces", "depends-on", "related", "blocks"):
            if any(link.ref == args.id for link in record.links(key)):
                print(f"look at {record.id}: {key} names {args.id}")
    if at.root:
        for cite in citations(at.root, ledger):
            if cite.name == args.id:
                print(f"look at {cite.where}: {shorten(cite.line, 120)}")
    return 0


# ---------------------------------------------------------------- the command line


def _add_answer_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--words", help="the user's own words, verbatim")
    parser.add_argument("--option", help="the option chosen, or the nearest one with --changed")
    parser.add_argument("--changed", action="store_true", help="the words change that option (B, but smaller)")
    parser.add_argument("--effect", help="what it means for the work, in your words")
    parser.add_argument("--by", choices=WHO, help="who decided (default: the user, when --words is given)")
    parser.add_argument("--on", metavar="DATE", help="the day, YYYY-MM-DD (default: today)")


def _add_front_flags(parser: argparse.ArgumentParser) -> None:
    link = "ID"
    parser.add_argument("--topic", help="a kebab-case word that groups records")
    parser.add_argument("--round", help="plain words: up to 5 questions of one round are asked on one screen")
    parser.add_argument("--replaces", action="append", metavar=link, help="'60', or '60 (only the soups)' for a part")
    parser.add_argument("--depends-on", action="append", metavar=link, help="a decision this one rests on")
    parser.add_argument("--related", action="append", metavar=link, help="'93 (the same oven)'")
    parser.add_argument("--blocks", action="append", metavar="REF", help="what waits for it: a plan, an id, words")
    parser.add_argument("--carried-out", action="append", metavar="REF", help="a page, a file, a commit or a plan")
    parser.add_argument("--evidence", action="append", metavar="PATH", help="'docs/x.md (the study)'")
    parser.add_argument("--also", action="append", metavar="NAME", help="another number it was called by")
    parser.add_argument("--asked-by", metavar="WHO", help="the session that asks, where several do")
    parser.add_argument("--short", help="the question in at most 15 words")
    parser.add_argument("--undo", metavar="'HOW: WHY'", help=f"how hard to undo: {', '.join(UNDO)}")
    parser.add_argument("--will", metavar="WHAT", help="what will happen if the recommended option is taken")
    parser.add_argument(
        "--put-off",
        metavar="UNTIL",
        help=f"still open, not now: `{UNCHANGED}` (until it changes), a date, or what has to happen",
    )
    parser.add_argument("--other-words", help="8 to 12 words that somebody else might search it by")
    parser.add_argument("--waiting-for", metavar="WHAT", help="why it cannot be asked yet")
    parser.add_argument("--acting-on", metavar="OPTION", help="'A since 2026-12-22 by agent': work goes on as if")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="decisions.py", description="The decision ledger.")
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, func: Callable[[argparse.Namespace, Place], int], summary: str) -> argparse.ArgumentParser:
        # A flag cut short is refused: `set --ask` once went into `asked-by`, and nothing said so.
        sub = commands.add_parser(name, help=summary, description=summary, allow_abbrev=False)
        sub.add_argument("--path", type=Path, default=Path.cwd(), help="the repo (default: here)")
        sub.add_argument("--dir", help="the folder of records, instead of the routed one")
        sub.set_defaults(func=func)
        return sub

    find = add("find", cmd_find, "what was decided about something: the records and the plans' tags")
    find.add_argument("words", nargs="+")
    find.add_argument("--limit", type=int, default=10, help="how many to show (default: 10)")
    find.add_argument("--records-only", action="store_true", help="leave the plans' [DECISION:] tags out")
    find.add_argument("--json", action="store_true")

    show = add("show", cmd_show, "whole records, with what replaced them and what rests on them")
    show.add_argument("id", nargs="+")
    show.add_argument("--json", action="store_true")

    listing = add("list", cmd_list, "what waits for an answer; --all for every record")
    listing.add_argument("--all", action="store_true")
    listing.add_argument("--state", action="append", choices=STATES)
    listing.add_argument("--topic")
    listing.add_argument("--plan", help="those that link to this plan or are named in it, in every state")
    listing.add_argument("--week", metavar="2026-W52", help="those asked or answered in this week, in every state")
    listing.add_argument("--json", action="store_true")

    new = add("new", cmd_new, "a question, or a decision just made; takes the next number")
    new.add_argument("title")
    new.add_argument("--ask", help="what is asked, in one or two plain sentences")
    new.add_argument("--context", help="what somebody needs who has read nothing else")
    new.add_argument(
        "--choice",
        dest="options",
        action="append",
        metavar="'A: NAME | WHAT SETS IT APART | SHORT LABEL'",
        help="the label is for a long name: what a button says",
    )
    new.add_argument("--row", action="append", metavar="'LABEL: a | b'", help="what differs, one cell an option")
    new.add_argument("--recommend", metavar="'A: WHY'")
    new.add_argument("--sure", choices=SURE, help="how sure the recommendation is; taste: no option is marked")
    new.add_argument("--otherwise", help="what happens without an answer")
    new.add_argument("--anyway", action="store_true", help="do not look for near ones")
    _add_answer_flags(new)
    _add_front_flags(new)

    answer = add("answer", cmd_answer, "the answer to a question, or a correction of one")
    answer.add_argument("id")
    _add_answer_flags(answer)
    _add_front_flags(answer)

    reply = add("reply", cmd_reply, "the user's pasted answers, '390: yes. 414: B', matched to the options")
    reply.add_argument("text", nargs="*")
    reply.add_argument("--file", help="read the message from a file")
    reply.add_argument("--on", metavar="DATE", help="the day, YYYY-MM-DD (default: today)")
    reply.add_argument("--apply", action="store_true", help="write what was understood")

    setting = add(
        "set",
        cmd_set,
        "links, fields and words of a record; a list flag adds, any other takes the place of what was there",
    )
    setting.add_argument("id")
    setting.add_argument("--ask", help="what is asked, in the place of what stands there")
    setting.add_argument("--context", help="what is said around it, in the place of what stands there")
    setting.add_argument("--otherwise", help="what happens without an answer")
    setting.add_argument("--withdrawn", metavar="WHY", help="nobody has to answer it any more")
    setting.add_argument(
        "--new", metavar="LINE", help="what is new since they answered it, shown when it is asked again"
    )
    setting.add_argument("--drop", action="append", choices=KEYS, help="remove a field")
    _add_front_flags(setting)

    check = add("check", cmd_check, "what is broken or stale in the records")
    check.add_argument("--citations", action="store_true", help="also every 'decision 60' in the repo's files")

    importing = add("import", cmd_import, "records from a file in the --json form; a dry run unless --apply")
    importing.add_argument("file")
    importing.add_argument("--apply", action="store_true", help="write them")

    renumber = add("renumber", cmd_renumber, "give one of two records with one number the next free one")
    renumber.add_argument("id")
    renumber.add_argument("--file", help="your version of the record, when git left theirs in place")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = cast("Callable[[argparse.Namespace, Place], int]", args.func)
    try:
        code = run(args, place(args))
        if args.command in CHANGES and not args.dir:
            import desk  # noqa: PLC0415 - it imports this module, so not at the top

            desk.refresh_if_any(args.path)
    except plans.NeedsDecision as exc:
        print(f"verdict: needs-decision\n{exc}", file=sys.stderr)
        return plans.NEEDS_DECISION
    except plans.PlanError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    else:
        return code


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
