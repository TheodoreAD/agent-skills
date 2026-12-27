#!/usr/bin/env python3
"""The desk: the open questions of one project by subject, fit to be decided with the least to read.

Loading a subject costs a person more than answering, so a subject's questions stand together, in an
order that builds up. A question is a record of the decision ledger (`decisions.py`), its `topic` is
the subject, and `<topic>.md` beside the records may say once what one needs to know about it. What
only the page needs comes from a JSON file that the project writes, `--extras`: pictures, tables and
what stands beside an option. The desk starts nothing of the project's. The command is `crowley.py`;
this file still answers to its old name.

    crowley.py check                          # which open questions can be shown, and why others cannot
    crowley.py check --extras build/desk.json
    crowley.py subjects                       # what waits, by subject; --json for other programs
    crowley.py subjects --all --json          # over every project that has a desk

    crowley.py open                           # the page, in the browser; its listener ends by itself
    crowley.py wait 427 428                   # a session waits for its own questions; ends with the answer
    crowley.py take 427                       # the answer goes into the record, in this checkout
    crowley.py say 427 --doing "..."          # what the person reads about their answer
    crowley.py next "Three colours for the oven"        # what is being prepared, where nothing waits
    crowley.py show "The new shelf" --file shelf.png      # a finished thing to look at, nothing asked
    crowley.py keep oven.png --shows "..."     # a picture for a question, outside git
    crowley.py give 427 --from answer.json    # for a page: keeps an answer; it is safe when this returns

`subjects`, and every command that changes something, writes `desk.json`, `screens.json` and
`waiting.json` in the project's folder under `~/.local/state/plan-conveyor/desk/`. `screens.json` holds
each question ready to be drawn, so that a page or a sidebar only draws, and the rules stand here alone.
What a page gives and what sessions say lies beside them: `desk_state.py`.

Exit codes: 0 done, 1 an error, or for `check` a question that cannot be shown, 3 a routing decision is
needed, 4 look again: nobody answered in the time given, or the question reads differently now.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import re
import struct
import subprocess
import sys
import time
import webbrowser
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, NamedTuple, cast

import decisions
import desk_ground
from desk_state import (
    AFTER,
    CORRECTION,
    FINE,
    LATER,
    MORE,
    NONE,
    OPTION,
    REPLY,
    SIGHT,
    STATES,
    WORDS,
    WRONG,
    Given,
    StateError,
    Store,
    read_json,
    write_json,
)

import plans

EXTRAS_SCHEMA = "desk/1"
BLOCKS, EYE, YES = "blocks", "eye", "yes"
HEAPS = (BLOCKS, EYE, YES)
HEAP_TITLES = {BLOCKS: "work stands still", EYE: "for the eye", YES: "probably yes"}
# Words the person has to read, at most.
MOST = {
    "short": 15,
    "asked": 40,
    "label": 6,
    "differs": 12,
    "say": 12,
    "why": 20,
    "otherwise": 15,
    "undo_why": 10,
    "blocks": 15,
    "will": 12,
    "explains": 40,
}
FEWEST_OPTIONS, MOST_OPTIONS = 2, 4
MANY_OPTIONS = 4  # allowed, and `check` says so
MOST_PARTS = 2  # things to understand first: with more, it is more than one question
# What an answer says that is no option: an option named so could not be told from it.
RESERVED = ("yes", "none of these", "not now", "show me more", "in my words")
# A picture in a record: what it shows, an id or a file, and how to make it again.
PICTURE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\"]+?)(?: \"([^\"]*)\")?\)")
KEPT = "pic:"  # one that is kept outside every repo: `![Stone oven](pic:3f9c21ab07de4410.png)`
PART_RE = re.compile(r"^### +(.+?) *$", re.MULTILINE)
PICTURE_DAYS = 14  # after the answer, for those of what was not chosen
FULL = 7  # open questions in one subject, above which `check` says so
OLD = 14  # days
NO_SUBJECT = "No subject"
UNORDERED = 10**6  # the place of a subject to which the project gives none
SINGLES, FEWEST_SINGLES = "singles", 3  # subjects of one question that then stand under one heading
MOST_OF_THE_LAST, FEW_WORDS = 12, 3  # words of the person's last answer; too few to say anything
WAITING_SCHEMA = "desk-waiting/1"
SCREENS_SCHEMA = "desk-screens/1"
LOOK_AGAIN = 4
# Words of an agent's receipt, which the person has to read too.
MOST_SAID = {"understood": 30, "doing": 25, "ask": 25, "explain": 90, "choice": 6, "next": 15}
MOST_CHOICES = 4
TITLE_LETTERS = 24  # of a subject, for a list beside other things
# How long a question takes, until the page has measured it: reading speed, a look, making up one's mind.
WORDS_A_MINUTE, PICTURE_SECONDS, CHOICE_SECONDS = 200, 8, 15


# ---------------------------------------------------------------- what a project adds


@dataclass(frozen=True)
class Picture:
    """`views` is a file for each way to see it: one named "", or one for each screen size. Where `moving`
    has a file for a view, the one in `views` is its still: a page moves nothing until it is told to."""

    alt: str
    caption: str = ""
    views: dict[str, Path] = field(default_factory=dict)
    heading: str = ""  # over it beside a question's options, where it is not today's
    crop: tuple[float, ...] = ()  # the share of it to see: left, top, right, bottom, each 0 to 1
    moving: dict[str, Path] = field(default_factory=dict)
    small: Path | None = None  # a small copy, for the list of questions


class Table(NamedTuple):
    title: str
    head: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    note: str = ""


class Pair(NamedTuple):
    """One thing as it is now and as it would be: two picture ids, either may be empty."""

    name: str
    now: str
    new: str


class Part(NamedTuple):
    """One thing to understand before choosing: a line, a few sentences and its pictures."""

    title: str
    words: str
    pictures: tuple[str, ...] = ()


class Beside(NamedTuple):
    """What stands with one option: its picture, what to write when choosing it needs words, and the
    title of a table to read before writing."""

    picture: str = ""
    say: str = ""
    opens: str = ""


@dataclass(frozen=True)
class Extra:
    look: bool = False  # it is about how something looks, so it needs a picture
    options: dict[str, Beside] = field(default_factory=dict)
    show: tuple[str, ...] = ()
    compare: tuple[Pair, ...] = ()
    figures: tuple[str, ...] = ()
    tables: tuple[Table, ...] = ()
    switch: tuple[str, ...] = ()  # views to change between, the first one shown
    explains: tuple[Part, ...] = ()  # after those of the record itself
    group: str = ""  # the title of the subject it stands under, where that is not its topic's
    context: str = ""  # said around it, after what the record says
    evidence: tuple[tuple[str, str], ...] = ()  # a label and where it lies, after those of the record


NO_EXTRA = Extra()


@dataclass(frozen=True)
class Extras:
    title: str = ""
    questions: dict[str, Extra] = field(default_factory=dict)
    pictures: dict[str, Picture] = field(default_factory=dict)
    kept: Path | None = None  # where the pictures lie that records name with `pic:`
    subjects: dict[str, tuple[str, str]] = field(default_factory=dict)  # title and intro, by topic
    order: dict[str, int] = field(default_factory=dict)  # which subject comes first, by topic


def read_extras(path: Path, root: Path) -> Extras:
    """The project's file. Paths in it are relative to `root`, and none may lead out of it."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise decisions.DecisionError(f"cannot read {path}: {exc.strerror}") from exc
    except ValueError as exc:
        raise decisions.DecisionError(f"{path} is no JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != EXTRAS_SCHEMA:
        raise decisions.DecisionError(f'{path} does not say "schema": "{EXTRAS_SCHEMA}"')
    try:
        return Extras(
            title=str(data.get("title", "")),
            questions={str(n): _extra(q) for n, q in data.get("questions", {}).items()},
            pictures={str(n): _picture(p, root.resolve()) for n, p in data.get("pictures", {}).items()},
            subjects={str(t): (s["title"], s.get("intro", "")) for t, s in data.get("subjects", {}).items()},
            order={str(t): int(s["order"]) for t, s in data.get("subjects", {}).items() if "order" in s},
        )
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise decisions.DecisionError(f"{path} is not in the form {EXTRAS_SCHEMA}: {exc!r}") from exc


def _extra(data: dict[str, Any]) -> Extra:
    return Extra(
        look=bool(data.get("look")),
        group=str(data.get("group", "")),
        context=str(data.get("context", "")).strip(),
        evidence=tuple((str(link["label"]), str(link["ref"])) for link in data.get("evidence", [])),
        options={
            key: Beside(o.get("picture", ""), o.get("say", ""), o.get("opens", ""))
            for key, o in data.get("options", {}).items()
        },
        show=_texts(data.get("show", [])),
        compare=tuple(Pair(p["name"], p.get("now", ""), p.get("new", "")) for p in data.get("compare", [])),
        figures=_texts(data.get("figures", [])),
        tables=tuple(
            Table(t["title"], _texts(t["head"]), tuple(_texts(row) for row in t["rows"]), t.get("note", ""))
            for t in data.get("tables", [])
        ),
        switch=_texts(data.get("switch", [])),
        explains=tuple(
            Part(p["title"], p.get("words", ""), _texts(p.get("pictures", []))) for p in data.get("explains", [])
        ),
    )


def _texts(values: object) -> tuple[str, ...]:
    # A bare string would come apart into its letters.
    if not isinstance(values, list):
        raise TypeError(f"{values!r} is no list")
    return tuple(str(value) for value in values)


def _picture(data: dict[str, Any], root: Path) -> Picture:
    files = data["views"] if "views" in data else {"": data["file"]}
    moves = data.get("moving", {})
    views, moving = (
        {str(view): (root / file).resolve() for view, file in found.items()}
        for found in (files, moves if isinstance(moves, dict) else {"": moves})
    )
    small = (root / data["small"]).resolve() if data.get("small") else None
    if not moving.keys() <= views.keys():
        raise TypeError(f"what moves has no still: {', '.join(moving.keys() - views.keys())}")
    for file in (*views.values(), *moving.values(), *([small] if small else [])):
        if not file.is_relative_to(root):
            raise decisions.DecisionError(f"{file} is outside {root}")
    crop = tuple(float(share) for share in data.get("crop", ()))
    if crop and not (len(crop) == 4 and 0 <= crop[0] < crop[2] <= 1 and 0 <= crop[1] < crop[3] <= 1):
        raise TypeError(f"{list(crop)} is no part of a picture")
    alt, caption, heading = (str(data.get(name, "")) for name in ("alt", "caption", "heading"))
    return Picture(alt, caption, views, heading, crop, moving, small)


# ---------------------------------------------------------------- a question


@dataclass(frozen=True)
class Question:
    """A record and what the project adds to it."""

    record: decisions.Record
    extra: Extra = NO_EXTRA

    @property
    def id(self) -> str:
        return self.record.id

    def label(self, option: decisions.Option) -> str:
        return option.label or option.name

    def beside(self, option: decisions.Option) -> Beside:
        return self.extra.options.get(option.key, Beside())

    def holds_up(self) -> list[str]:
        """What stands still until it is answered, in words: a path tells the person nothing."""
        links = self.record.links("blocks")
        if links and not any(link.note or "/" in link.ref or link.ref[0].isdigit() for link in links):
            return [self.record.front["blocks"]]  # words alone: a comma in them separates nothing
        return [link.note or ("a plan waits for this" if "/" in link.ref else link.ref) for link in links]

    def undo(self) -> tuple[str, str]:
        how, _, why = self.record.front.get("undo", "").partition(": ")
        return how, why

    def _picture_rows(self) -> list[tuple[str, ...]]:
        """The record's own rows of pictures, a name for each option, "" where it has none."""
        rows = [[PICTURE_RE.fullmatch(cell) for cell in row.cells] for row in self.record.rows]
        # `=` begins words in the place of a picture.
        named = [tuple(m[2] if m and not m[2].startswith("=") else "" for m in row) for row in rows]
        return [row for row in named if any(row)]

    @property
    def context(self) -> str:
        """What is said around the question, without the parts that explain it."""
        return PART_RE.split(self.record.context)[0].strip()

    @property
    def explains(self) -> tuple[Part, ...]:
        """What to read above the choice: each `### heading` in the record's context, then the project's."""
        found = PART_RE.split(self.record.context)[1:]
        own = (
            Part(title, PICTURE_RE.sub("", text).strip(), tuple(m[2] for m in PICTURE_RE.finditer(text)))
            for title, text in zip(found[::2], found[1::2], strict=True)
        )
        return (*own, *self.extra.explains)

    def pictures_in_words(self) -> list[str]:
        """Those that stand in what is asked, `![A loaf](docs/loaf.png)`: the way for a question without options."""
        return [m[2] for text in (self.record.ask, self.context) for m in PICTURE_RE.finditer(text)]

    def beside_options(self) -> list[str]:
        """The picture that stands with each option: the project's choice, else the record's first row."""
        rows = self._picture_rows()
        first = dict(zip((o.key for o in self.record.options), rows[0] if rows else (), strict=False))
        return [self.beside(o).picture or first.get(o.key, "") for o in self.record.options]

    def picture_ids(self) -> list[str]:
        """Every picture named for it, in the record or in the project's file, each once."""
        named = [
            *(name for part in self.explains for name in part.pictures),
            *self.pictures_in_words(),
            *(beside.picture for beside in self.extra.options.values()),
            *(name for row in self._picture_rows() for name in row),
            *self.extra.show,
            *(name for pair in self.extra.compare for name in (pair.now, pair.new)),
            *self.extra.figures,
        ]
        return list(dict.fromkeys(name for name in named if name))

    def has_picture(self) -> bool:
        """Whether one is in sight at once: a figure is a step down, so it does not count."""
        return bool(self.in_sight())

    def in_sight(self) -> list[str]:
        """The pictures on its screen before anything is unfolded."""
        compared = [name for pair in self.extra.compare for name in (pair.now, pair.new)]
        explained = [name for part in self.explains for name in part.pictures]
        named = [*explained, *self.pictures_in_words(), *self.beside_options(), *self.extra.show, *compared]
        return list(dict.fromkeys(name for name in named if name))

    @property
    def only_look(self) -> bool:
        """ "Look at this and say what you see": nothing to choose, so nothing to advise or undo."""
        return not self.record.options and self.has_picture()

    def seconds(self) -> int:
        """About how long it takes: what is in sight is read and looked at, then decided."""
        record, (_, undo_why) = self.record, self.undo()
        asked = PICTURE_RE.sub("", record.ask)
        texts = [
            record.front.get("short", ""),
            asked,
            record.recommended.note,
            record.otherwise,
            undo_why,
            *self.holds_up(),
        ]
        texts += [f"{self.label(option)} {option.differs}" for option in record.options]
        texts += [f"{part.title} {part.words}" for part in self.explains]
        read = sum(map(words, texts)) * 60 / WORDS_A_MINUTE
        return round(read + PICTURE_SECONDS * len(self.in_sight()) + CHOICE_SECONDS)

    @property
    def heap(self) -> str:
        """Worked out, never written: it holds work up, else only the person can know, else one
        option is probably right."""
        if self.record.links("blocks"):
            return BLOCKS
        return EYE if self.record.sure == "taste" or self.only_look else YES


def words(text: str) -> int:
    """Words as a reader counts them: runs between spaces that hold a letter or a digit."""
    return sum(any(c.isalnum() for c in part) for part in text.split())


def _sentences(text: str) -> int:
    return len([part for part in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", text.strip()) if part])


def _too_long(name: str, text: str, limit: str) -> Iterator[str]:
    if (count := words(text)) > MOST[limit]:
        yield f"{name} has {count} words, at most {MOST[limit]}"


def refusals(question: Question, pictures: dict[str, Picture]) -> list[str]:
    """Why a question may not be put to somebody; empty when it may."""
    return [*_word_faults(question), *_picture_faults(question, pictures)]


def word_faults(record: decisions.Record) -> list[str]:
    """What the record alone shows to be wrong: the project's pictures are known only to the desk."""
    return list(_word_faults(Question(record)))


def _word_faults(question: Question) -> Iterator[str]:
    yield from _question_faults(question)
    yield from _option_faults(question)
    if not question.only_look:
        yield from _advice_faults(question)
        yield from _undo_faults(question)
    yield from _stake_faults(question)


def _question_faults(question: Question) -> Iterator[str]:
    short = question.record.front.get("short", "")
    if not short:
        yield "no short question"
    yield from _too_long("the question", short, "short")
    yield from _too_long("what is asked", PICTURE_RE.sub("", question.record.ask), "asked")
    if not question.record.options and not question.only_look:
        yield "no options, and no picture to look at"
    elif question.record.options and not FEWEST_OPTIONS <= len(question.record.options) <= MOST_OPTIONS:
        yield f"{len(question.record.options)} options, {FEWEST_OPTIONS} to {MOST_OPTIONS}"
    if len(question.explains) > MOST_PARTS:
        yield f"{len(question.explains)} things to understand first, at most {MOST_PARTS}: ask them one after the other"
    for part in question.explains:
        yield from _too_long("the title of what is explained", part.title, "short")
        yield from _too_long(f"what {part.title!r} explains", part.words, "explains")
        if not part.pictures:
            yield f"{part.title!r} explains without a picture"


def _option_faults(question: Question) -> Iterator[str]:
    options = question.record.options
    labels = [question.label(option).casefold() for option in options]
    if len(set(labels)) != len(labels):
        yield "two options have the same label"
    for option in options:
        name, label, beside = f"option {option.key}", question.label(option), question.beside(option)
        if not option.differs:
            yield f"{name} does not say what sets it apart"
        yield from _too_long(f"what sets {name} apart", option.differs, "differs")
        yield from _too_long(f"{name}'s label", label, "label")
        if label.casefold() in RESERVED or '"' in label:
            yield f"{name}'s label cannot be told from another answer"
        yield from _too_long(f"what {name} asks to be written", beside.say, "say")
        if beside.opens and beside.opens not in {table.title for table in question.extra.tables}:
            yield f"{name} opens a table that is not there"
    yield from (
        f"the extras name option {key}, which is not there"
        for key in question.extra.options
        if key not in {option.key for option in options}
    )


def _advice_faults(question: Question) -> Iterator[str]:
    record = question.record
    why = record.recommended.note
    if not record.sure:
        yield "does not say how sure the advice is"
    elif record.sure != "taste" and not record.recommended.ref:
        yield f"{record.sure} of no option"
    if record.sure and not why:
        yield "advice without a reason"
    yield from _too_long("the reason", why, "why")
    if _sentences(why) > 1:
        yield "the reason is more than one sentence"


def _stake_faults(question: Question) -> Iterator[str]:
    if not question.record.otherwise:
        yield "does not say what happens without an answer"
    yield from _too_long("what happens without an answer", question.record.otherwise, "otherwise")
    for held in question.holds_up():
        yield from _too_long("what it holds up", held, "blocks")


def _undo_faults(question: Question) -> Iterator[str]:
    how, why = question.undo()
    if not how:
        yield "does not say how hard it is to undo"
    yield from _too_long("why it can be changed", why, "undo_why")
    if question.heap == YES:
        will = question.record.front.get("will", "")
        if how == "hard":
            yield '"probably yes" on something hard to undo'
        if not will:
            yield '"probably yes" without what will happen'
        yield from _too_long("what will happen", will, "will")


def _light(file: Path) -> str:
    """Why a picture that lies in a repo is too light to be shown. Measuring takes a second or two, so each
    file is measured once. One that cannot be looked into is measured by the page itself."""
    if file.suffix.lower() != ".png":
        return ""
    found = file.stat()
    of = f"{found.st_size} {found.st_mtime_ns} {file}"
    known = desks_home() / "grounds" / f"{hashlib.sha256(of.encode()).hexdigest()[:16]}.json"
    share = read_json(known).get("light")
    if share is None:
        try:
            share = desk_ground.light_share(file)
        except desk_ground.UnreadableError:
            return ""
        write_json(known, {"light": share})
    return desk_ground.too_light(file.name, share)


def _picture_faults(question: Question, pictures: dict[str, Picture]) -> Iterator[str]:
    if question.extra.look and not question.has_picture():
        yield "about a look, with no picture"
    named = question.picture_ids()
    if missing := [name for name in named if name not in pictures]:
        yield f"no such picture, in the extras or as a file of the repo: {', '.join(missing)}"
    for name in (name for name in named if name in pictures):
        if not pictures[name].alt:
            yield f"picture {name!r} has no alt text"
        picture = pictures[name]
        for file in (*picture.views.values(), *picture.moving.values(), *([picture.small] if picture.small else [])):
            if not file.is_file():
                yield f"{file} is not there"
            elif light := _light(file):
                yield light
    if question.extra.switch and not any(
        set(question.extra.switch) <= set(pictures[n].views) for n in named if n in pictures
    ):
        yield f"no picture has the views {', '.join(question.extra.switch)}"


# ---------------------------------------------------------------- the whole desk


class Refused(NamedTuple):
    question: Question
    why: list[str]


@dataclass(frozen=True)
class Subject:
    """What one loads into one's mind at once. `intro` is said once, above all its questions."""

    topic: str
    title: str
    intro: str = ""
    questions: tuple[Question, ...] = ()  # in the order that builds up
    later: tuple[Question, ...] = ()  # put off, or not to be asked yet
    topics: tuple[str, ...] = ()  # those of the records in it

    def blocking(self) -> list[Question]:
        return [question for question in self.questions if question.heap == BLOCKS]

    def minutes(self) -> int:
        return math.ceil(sum(question.seconds() for question in self.questions) / 60)


@dataclass(frozen=True)
class Desk:
    subjects: tuple[Subject, ...]  # those that hold work up first, then by title
    refused: tuple[Refused, ...]
    faults: tuple[str, ...]  # of the extras alone
    notes: tuple[str, ...] = ()  # what is old or too much: worth a look, and no reason to refuse

    @property
    def shown(self) -> list[Question]:
        return [question for subject in self.subjects for question in subject.questions]

    @property
    def later(self) -> list[Question]:
        return [question for subject in self.subjects for question in subject.later]


def in_order(questions: Iterable[Question]) -> list[Question]:
    """What a question rests on comes before it; else what holds work up, then taste, then by number."""
    todo = sorted(questions, key=lambda q: (HEAPS.index(q.heap), decisions.sort_key(q.record)))
    out: list[Question] = []
    while todo:
        open_ids = {question.id for question in todo}
        ready = (q for q in todo if not any(ln.ref in open_ids - {q.id} for ln in q.record.links("depends-on")))
        chosen = next(ready, todo[0])  # two that rest on each other: the first by the other order
        todo.remove(chosen)
        out.append(chosen)
    return out


class Page(NamedTuple):
    """What is said once about a subject, the group it belongs to and its place among the others."""

    title: str
    intro: str = ""
    group: str = ""
    order: int = UNORDERED


def _page_of(folder: Path, topic: str) -> Page:
    """From `<topic>.md` where there is one."""
    page = folder / f"{topic}.md"
    if not topic or not page.is_file():
        return Page(topic.replace("-", " ").capitalize() or NO_SUBJECT)
    text = page.read_text(encoding="utf-8")
    lines = text.splitlines()
    if lines and lines[0] == "---" and "---" in lines[1:]:
        lines = lines[lines.index("---", 1) + 1 :]
    title = next((line[2:].strip() for line in lines if line.startswith("# ")), topic)
    intro = "\n".join(line for line in lines if not line.startswith("# ")).strip()
    front = plans.parse_frontmatter(text)
    order = front.get("order") or ""
    return Page(title, intro, front.get("group") or "", int(order) if order.isdecimal() else UNORDERED)


def _subjects(folder: Path, extras: Extras, shown: Sequence[Question], later: Sequence[Question]) -> list[Subject]:
    """Topics, joined where the project says that they belong together. Loading a subject costs a person the
    most, so what is left with a single question that holds nothing up goes under one heading."""
    pages: dict[str, Page] = {}
    held: dict[str, list[Question]] = {}
    for question in (*shown, *later):
        topic = question.record.front.get("topic", "")
        if topic not in pages:
            page = _page_of(folder, topic)
            title, intro = extras.subjects.get(topic) or (page.title, page.intro)
            pages[topic] = Page(title, intro, page.group, extras.order.get(topic, page.order))
        held.setdefault(question.extra.group or pages[topic].group or pages[topic].title, []).append(question)
    waits = {question.id for question in shown}
    made = [_subject(title, questions, pages, waits) for title, questions in held.items()]
    single = [s for s in made if len(s.questions) == 1 and not s.blocking() and not s.later]
    if len(single) >= FEWEST_SINGLES:
        joined = in_order(question for subject in single for question in subject.questions)
        topics = tuple(topic for subject in single for topic in subject.topics)
        made = [s for s in made if s not in single]
        made.append(Subject(SINGLES, "One question each", questions=tuple(joined), topics=topics))

    def place(subject: Subject) -> tuple[bool, bool, int, bool, str]:
        order = min(pages[topic].order for topic in subject.topics)
        return not subject.blocking(), subject.topic == SINGLES, order, not subject.topic, subject.title.casefold()

    return sorted(made, key=place)


def _subject(title: str, asked: Sequence[Question], pages: dict[str, Page], waits: set[str]) -> Subject:
    topics = tuple(dict.fromkeys(question.record.front.get("topic", "") for question in asked))
    alone = len(topics) == 1 and title == pages[topics[0]].title
    return Subject(
        topics[0] if alone else re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-"),
        title,
        pages[topics[0]].intro if alone else "\n\n".join(pages[topic].intro for topic in topics if pages[topic].intro),
        tuple(in_order(question for question in asked if question.id in waits)),
        tuple(question for question in asked if question.id not in waits),
        topics,
    )


def _notes(ledger: decisions.Ledger, still_open: Sequence[Question], today: str) -> Iterator[str]:
    counted = Counter(question.record.front.get("topic", "") for question in still_open)
    if lost := [question.id for question in still_open if not question.record.front.get("topic")]:
        yield f"without a subject: {', '.join(lost)}"
    for topic, count in counted.items():
        if topic and count > FULL:
            yield f"{topic} has {count} open questions: decide the small ones yourself, or split it"
    for question in still_open:
        asked = question.record.front.get("asked", "")
        if (age := _days(asked, today)) > OLD:
            yield f"{question.id} was asked {age} days ago: does the work still need it?"
        if len(question.record.options) >= MANY_OPTIONS:
            yield f"{question.id} has {len(question.record.options)} options: is each one that somebody would take?"
        for link in question.record.links("blocks"):
            if ended := _ended_plan(ledger.root, link.ref):
                yield f"{question.id} holds up {link.ref}, which is {ended}"


def _loose_wishes(ledger: decisions.Ledger, today: str) -> Iterator[str]:
    """What the person asked for beyond their choice, and nobody has said where it goes."""
    for record in ledger.records:
        loose = [p for a in record.answers for p in points(a.effect) if not p.closed and not p.goes_somewhere]
        if loose and _days(record.answers[-1].on, today) > 0:
            yield f"{record.id} has {len(loose)} wish(es) that name no plan and no commit: {loose[0].text}"


def _day(at: str) -> str:
    """The person's own day: shortly after midnight the one in UTC is still yesterday."""
    return datetime.fromisoformat(at).astimezone().date().isoformat()


def _days(since: str, today: str) -> int:
    try:
        return (date.fromisoformat(today) - date.fromisoformat(since)).days
    except ValueError:  # not written down, or not a day
        return 0


def _ended_plan(root: Path | None, ref: str) -> str:
    """How a plan ended, or "" when it is open or no plan. One that is gone is a fault of the ledger."""
    path = root / ref if root and ref.endswith(".md") else None
    if path is None or not path.is_file():
        return ""
    status = plans.parse_frontmatter(path.read_text(encoding="utf-8")).get("status") or ""
    return status if status.startswith(("landed", "abandoned", "superseded")) else ""


def _own_pictures(record: decisions.Record, root: Path | None, kept: Path | None) -> dict[str, Picture]:
    """Files that the record itself shows, `![A loaf](docs/loaf.png)`; none may lead out of the repo."""
    cells = [m for row in record.rows for cell in row.cells if (m := PICTURE_RE.fullmatch(cell))]
    cells += [m for text in (record.ask, record.context) for m in PICTURE_RE.finditer(text)]
    stored = {
        m[2]: Picture(m[1], views={"": kept / Path(m[2].removeprefix(KEPT)).name})
        for m in cells
        if kept and m[2].startswith(KEPT)
    }
    if root is None:
        return stored
    files = {m[2]: (m[1], (root / m[2]).resolve()) for m in cells if not m[2].startswith(KEPT)}
    return stored | {
        name: Picture(alt, views={"": file})
        for name, (alt, file) in files.items()
        if file.is_file() and file.is_relative_to(root.resolve())
    }


def lay_out(ledger: decisions.Ledger, extras: Extras, today: str) -> Desk:
    shown: list[Question] = []
    refused: list[Refused] = []
    later: list[Question] = []
    for record in ledger.records:
        state = ledger.state(record)
        if state not in (decisions.OPEN, decisions.WAITING):
            continue
        question = Question(record, extras.questions.get(record.id, NO_EXTRA))
        if state == decisions.WAITING or decisions.is_put_off(ledger, record, today):
            later.append(question)
        elif why := refusals(question, _own_pictures(record, ledger.root, extras.kept) | extras.pictures):
            refused.append(Refused(question, why))
        else:
            shown.append(question)
    unknown = (f"the extras name {n}, which has no record" for n in extras.questions if n not in ledger.by_id)
    still_open = [*shown, *(r.question for r in refused)]
    return Desk(
        tuple(_subjects(ledger.folder, extras, shown, later)),
        tuple(refused),
        tuple(unknown),
        (*_notes(ledger, still_open, today), *_loose_wishes(ledger, today)),
    )


# ---------------------------------------------------------------- the wishes in an answer


class Point(NamedTuple):
    text: str
    closed: bool

    @property
    def goes_somewhere(self) -> bool:
        return bool(re.search(r"\bplans/\S|\b[0-9a-f]{7,40}\b", self.text))


POINT_RE = re.compile(r"^- \[([ x])\] (.*)$", re.DOTALL)


def _pieces(effect: str) -> list[str]:
    """The lines of an effect, with those that a formatter wrapped under a list item joined to it."""
    out: list[str] = []
    for line in effect.splitlines():
        if out and POINT_RE.match(out[-1]) and line.startswith("  "):
            out[-1] += f" {line.strip()}"
        else:
            out.append(line)
    return out


def points(effect: str) -> list[Point]:
    return [Point(m[2], m[1] == "x") for piece in _pieces(effect) if (m := POINT_RE.match(piece))]


def with_point_ended(effect: str, number: int, how: str) -> str:
    """The effect with its `number`-th wish closed by a plan, a commit or a no with its reason."""
    pieces = _pieces(effect)
    places = [i for i, piece in enumerate(pieces) if POINT_RE.match(piece)]
    if not 1 <= number <= len(places):
        raise decisions.DecisionError(f"there are {len(places)} wishes, and no number {number}")
    match = POINT_RE.match(pieces[places[number - 1]])
    pieces[places[number - 1]] = f"- [x] {match[2] if match else ''}: {how}"
    return "\n".join(pieces)


# ---------------------------------------------------------------- every checkout of the project


def gather(at: decisions.Place) -> decisions.Ledger:
    """The ledger as the person should see it, whichever checkout asks.

    The main checkout's records hold. A question that was asked in another worktree and is not merged yet
    is added, and so is an answer taken there, "not now" included. Every number taken is a git ref that all
    worktrees see, so only the numbers the main checkout lacks are looked for.
    """
    if at.root is None or not at.folder.is_relative_to(at.root):
        return decisions.load(at.folder, at.root)  # no git, or records in a store, which has one checkout
    rel = at.folder.relative_to(at.root)
    main, *others = _checkouts(at.root)
    ledger = decisions.load(main / rel, main)
    others = [checkout / rel for checkout in others if (checkout / rel).is_dir()]
    records = [_as_taken_elsewhere(ledger, record, others) for record in ledger.records]
    for number in sorted(_claimed(at.root) - set(ledger.by_id), key=int):
        paths = (folder / f"{number}.md" for folder in others)
        found = [_parsed(path) for path in paths if path.is_file()][:1]
        # Several worktrees may have it, and only one of them the answer.
        records += [_as_taken_elsewhere(decisions.Ledger((r,), main / rel, main), r, others) for r in found]
    return decisions.Ledger(tuple(sorted(records, key=decisions.sort_key)), ledger.folder, main)


def _checkouts(root: Path) -> list[Path]:
    """Every worktree of the repo, the main one first."""
    listed = plans.git(["worktree", "list", "--porcelain"], root) or ""
    found = [Path(line.removeprefix("worktree ")) for line in listed.splitlines() if line.startswith("worktree ")]
    return found or [root]


def _claimed(root: Path) -> set[str]:
    listed = plans.git(["for-each-ref", "--format=%(refname)", "refs/decisions/id/"], root) or ""
    return {name.rsplit("/", 1)[1] for name in listed.split()}


def _parsed(path: Path) -> decisions.Record:
    return decisions.parse(path.read_text(encoding="utf-8"), path.stem, path)


def _as_taken_elsewhere(ledger: decisions.Ledger, record: decisions.Record, others: Sequence[Path]) -> decisions.Record:
    """An open record as another worktree ended it, or put off as it is there while the question here is still
    the one that was put off. What the main checkout says about putting it off holds. One of the same size
    there is taken as the same."""
    if record.path is None or ledger.state(record) not in (decisions.OPEN, decisions.WAITING):
        return record
    size = record.path.stat().st_size
    put_off = record
    for path in (folder / record.path.name for folder in others):
        if path.is_file() and path.stat().st_size != size:
            other = _parsed(path)
            if other.own_state in (decisions.DECIDED, decisions.WITHDRAWN):
                return other
            until = other.front.get("put-off", "")
            of_an_answer = until.startswith(decisions.UNCHANGED) or decisions.DAY_RE.fullmatch(until)
            if of_an_answer and "put-off" not in record.front:
                there = replace(record, front={**record.front, "put-off": until})
                put_off = there if decisions.is_put_off(ledger, there, plans.today()) else put_off
    return put_off


# ---------------------------------------------------------------- what a sidebar reads


def desks_home() -> Path:
    return plans.state_home() / "desk"


@dataclass(frozen=True)
class Project:
    """A project that has a desk. `private`: under a client's root, or one nobody has classified, so its
    very name must not stand beside others."""

    repo: Path
    home: Path
    private: bool
    title: str
    first: bool = False  # stands before all others


OFFICE = "Head office"  # the desk of the plans store: what belongs to no project, or to several


def project_of(path: Path) -> Project:
    if store := decisions.store_at(path):
        return Project(store.path, _home_of(store.path), store.tier != plans.SHAREABLE, OFFICE, first=True)
    space = plans.Workspace(path)
    routing = space.require_routable()
    if routing.repo_root is None:
        raise decisions.DecisionError(f"{path} is in no repo")
    main = _checkouts(routing.repo_root)[0]
    root = (routing.rel or "").split("/")[0]
    return Project(main, _home_of(main), root not in space.config.public_root_names(), main.name)


def _home_of(main: Path) -> Path:
    # By its place, not its identity: two clones of one project have one identity and a ledger each.
    own = hashlib.sha256(str(main).encode("utf-8")).hexdigest()[:6]
    return desks_home() / f"{re.sub(r'[^A-Za-z0-9._-]+', '-', main.name)}-{own}"


def pictures_of(path: Path) -> Path:
    """Where the pictures of this project's questions lie: outside git, where thousands of them would stay
    in every clone for good, and in a public repo be published."""
    pictures = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "plan-conveyor" / "pictures"
    if decisions.store_at(path):
        return pictures / plans.UNSCOPED_DIR
    routing = plans.Workspace(path).require_routable()
    return pictures / (routing.folder or routing.rel or (routing.repo_root or path).name)


def keep_picture(folder: Path, file: Path) -> str:
    """Copies `file` into the store by its content, and gives the name that a record holds."""
    content = file.read_bytes()
    target = folder / f"{hashlib.sha256(content).hexdigest()[:16]}{file.suffix.lower()}"
    if not target.is_file():
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        target.write_bytes(content)
    return f"{KEPT}{target.name}"


def _names_kept(text: str) -> set[str]:
    return set(re.findall(rf"{KEPT}([0-9a-f]{{16}}\.\w+)", text))


def not_chosen(ledger: decisions.Ledger, today: str) -> set[str]:
    """The kept pictures of options that nobody chose, some time after the answer. One that any record
    still needs is not among them, nor one that no record names: somebody may be about to use it. After an
    answer in other words than an option's all stay, since those words may speak of any of them."""
    done: set[str] = set()
    needed: set[str] = set()
    for record in ledger.records:
        named = _names_kept(decisions.render(record))
        last = record.answers[-1] if record.answers else None
        if last is None or not (last.option and last.exact) or _days(last.on, today) <= PICTURE_DAYS:
            needed |= named
            continue
        columns = [
            (o.key, [row.cells[i] for row in record.rows if i < len(row.cells)]) for i, o in enumerate(record.options)
        ]
        others = {name for key, cells in columns if key != last.option for name in _names_kept(" ".join(cells))}
        chosen = [option.key == last.option for option in record.options]
        rows = [[c if own else "" for own, c in zip(chosen, row.cells, strict=False)] for row in record.rows]
        kept_rows = replace(record, rows=tuple(decisions.Row("", tuple(cells)) for cells in rows))
        done |= others
        needed |= _names_kept(decisions.render(kept_rows))
    return done - needed


def _shorter(title: str) -> str:
    if len(title) <= TITLE_LETTERS:
        return title
    kept = title[:TITLE_LETTERS].rsplit(" ", 1)[0]
    return f"{kept[: TITLE_LETTERS - 1].rstrip(' ,;:')}…"


def _picture_json(picture: Picture) -> dict[str, object]:
    views: dict[str, dict[str, object]] = {
        name: {"file": str(file), **_size(file)} for name, file in picture.views.items()
    }
    for name, file in picture.moving.items():
        views[name]["moving"] = str(file)
    return {
        "alt": picture.alt,
        "caption": picture.caption,
        "heading": picture.heading,
        "crop": list(picture.crop),
        "views": views,
        **({"small": str(picture.small)} if picture.small else {}),
    }


def _size(file: Path) -> dict[str, int]:
    """Width and height of a PNG or GIF, so that a page can leave room for it; nothing for other kinds."""
    try:
        with file.open("rb") as opened:
            head = opened.read(24)
    except OSError:
        return {}
    if head.startswith(b"\x89PNG\r\n\x1a\n") and len(head) == 24:
        width, height = struct.unpack(">II", head[16:24])
    elif head[:6] in (b"GIF87a", b"GIF89a"):
        width, height = struct.unpack("<HH", head[6:10])
    else:
        return {}
    return {"width": width, "height": height}


def _screen(question: Question, ledger: decisions.Ledger) -> dict[str, object]:
    """All that a page draws of one question. What it may answer stands in `may`."""
    record, extra = question.record, question.extra
    how, why = question.undo()
    pictures = question.beside_options()
    return {
        "id": record.id,
        "topic": record.front.get("topic", "").replace("-", " ").capitalize(),
        "to": decisions.text_mark(record),
        "title": record.title,
        "short": record.front.get("short", ""),
        "about": record.ask,
        "context": "\n\n".join(text for text in (question.context, extra.context) if text),
        "explains": [part._asdict() for part in question.explains],
        "heap": question.heap,
        "holds_up": question.holds_up(),
        "options": [
            {
                "key": option.key,
                "label": question.label(option),
                "name": option.name,
                "differs": option.differs,
                "picture": picture,
                "say": question.beside(option).say,
                "opens": question.beside(option).opens,
            }
            for option, picture in zip(record.options, pictures, strict=True)
        ],
        "advice": {"option": record.recommended.ref, "sure": record.sure, "why": record.recommended.note},
        "otherwise": record.otherwise,
        "undo": {"how": how, "why": why},
        "will": record.front.get("will", ""),
        "may": [*([OPTION, NONE] if record.options else []), WORDS, LATER, MORE],
        "show": [*question.pictures_in_words(), *extra.show],
        "compare": [pair._asdict() for pair in extra.compare],
        "rows": [decisions.row_json(row) for row in record.rows],
        "figures": list(extra.figures),
        "tables": [table._asdict() for table in extra.tables],
        "switch": list(extra.switch),
        "evidence": [
            *({"label": link.note or link.ref, "ref": link.ref} for link in record.links("evidence")),
            *({"label": label, "ref": ref} for label, ref in extra.evidence),
        ],
        "related": [
            {"id": link.ref, "title": ledger.by_id[link.ref].title, "why": link.note}
            for link in record.links("related")
            if link.ref in ledger.by_id
        ],
        "asked_by": record.front.get("asked-by", ""),
        "seconds": question.seconds(),
    }


def _last_said(ledger: decisions.Ledger, topics: Sequence[str]) -> dict[str, object]:
    """The way back into a subject: the person's own last answer in it, short. What an agent settled there
    tells them nothing, so then there is no such line."""
    found = [
        (answer.on if answer.on != "undated" else "", decisions.sort_key(record), record, answer)
        for record in ledger.records
        if record.front.get("topic") in topics and record.front.get("topic")
        for answer in record.answers
        if answer.by == "user"
    ]
    if not found:
        return {}
    *_, record, answer = max(found, key=lambda entry: entry[:2])
    option = next((o.label or o.name for o in record.options if o.key == answer.option), "")
    own = decisions.one_line(answer.words)
    # "yes" and "do it" say less than what they said it to.
    said = own if words(own) > FEW_WORDS or not option else option
    if not said:
        return {}
    parts = said.split()
    short = " ".join(parts[:MOST_OF_THE_LAST]) + ("\u2026" if len(parts) > MOST_OF_THE_LAST else "")
    return {"id": record.id, "on": answer.on, "said": short, "own": said is own}


def screens(desk: Desk, ledger: decisions.Ledger, extras: Extras, project: Project, title: str) -> dict[str, Any]:
    """Everything the fronts draw, as `screens.json` holds it, but for what was given meanwhile."""
    later = [
        q for q in desk.later if not refusals(q, _own_pictures(q.record, ledger.root, extras.kept) | extras.pictures)
    ]
    drawn = [*desk.shown, *later]
    own = [_own_pictures(question.record, ledger.root, extras.kept) for question in drawn]
    known = {name: picture for found in (*own, extras.pictures) for name, picture in found.items()}
    named = dict.fromkeys(name for question in drawn for name in question.picture_ids())
    return {
        "schema": SCREENS_SCHEMA,
        "written": datetime.now(UTC).isoformat(timespec="seconds"),
        "repo": str(project.repo),
        "title": title,
        "private": project.private,
        "first": project.first,
        "subjects": [
            {
                "topic": subject.topic,
                "title": subject.title,
                "intro": subject.intro,
                "last": _last_said(ledger, subject.topics),
                "questions": [q.id for q in subject.questions],
                "later": [q.id for q in subject.later],
            }
            for subject in desk.subjects
        ],
        "questions": {question.id: _screen(question, ledger) for question in drawn},
        "pictures": {name: _picture_json(known[name]) for name in named if name in known},
        "not_shown": len(desk.refused),
    }


def _with_what_was_given(drawn: dict[str, Any], store: Store) -> dict[str, Any]:
    """The screens with the answers that no record has yet, the receipts and the things to see."""
    untaken = store.untaken()
    for number, question in drawn["questions"].items():
        given, receipt = untaken.get(number), store.receipt(number)
        question["given"] = asdict(given) if given else None
        # What was sent is shown as said, and never stands in the field again to be sent a second time.
        said = store.taken(number)
        question["said_before"] = {**asdict(said), "said": said.you_said} if said and not given else None
        question["receipt"] = asdict(receipt) if receipt else None
    sights = [sight for sight in store.sights() if sight.id not in untaken]
    drawn["sights"] = [asdict(sight) for sight in sights]
    # Also those of questions that have left the screens, with their record answered.
    receipts = [(path.stem, store.receipt(path.stem)) for path in sorted((store.home / "receipts").glob("*.json"))]
    drawn["receipts"] = {number: asdict(receipt) for number, receipt in receipts if receipt}
    drawn["not_picked_up"] = [asdict(given) for given in untaken.values()]
    return drawn


def waiting_of(drawn: dict[str, Any]) -> dict[str, object]:
    """The counts for a sidebar, `waiting.json`, all from the screens: what was given does not wait."""
    subjects: list[dict[str, object]] = []
    for subject in drawn["subjects"]:
        asked = [drawn["questions"][number] for number in subject["questions"]]
        still = [question for question in asked if not question["given"]]
        put_off = [q for q in asked if q["given"] and q["given"]["kind"] == LATER]
        if not still and not put_off and not subject["later"]:
            continue
        held = [question for question in still if question["heap"] == BLOCKS]
        subjects.append(
            {
                "topic": subject["topic"],
                "title": _shorter(subject["title"]),
                "questions": len(still),
                "blocking": len(held),
                "holds_up": [text for question in held for text in question["holds_up"]],
                "minutes": math.ceil(sum(question["seconds"] for question in still) / 60),
                "put_off": len(subject["later"]) + len(put_off),
                "sessions": list(dict.fromkeys(q["asked_by"] for q in still if q["asked_by"])),
                "last": subject["last"],
            }
        )
    kept = {name: drawn[name] for name in ("written", "repo", "title", "private")}
    return {
        "schema": WAITING_SCHEMA,
        **kept,
        "first": drawn.get("first", False),  # not in a file that was written before the head office
        "subjects": subjects,
        "not_shown": drawn["not_shown"],
        "to_see": len(drawn["sights"]),
        "not_picked_up": len(drawn["not_picked_up"]),
    }


def publish(home: Path, drawn: dict[str, Any]) -> dict[str, object]:
    """Writes both files. An answer given while they were being written is put in before this returns."""
    store = Store(home)
    for _ in range(5):
        counted = waiting_of(_with_what_was_given(drawn, store))
        write_json(home / "screens.json", drawn, indent=None)
        write_json(home / "waiting.json", counted)
        if set(store.untaken()) == {given["id"] for given in drawn["not_picked_up"]}:
            break
    return counted


def _look(path: Path, extras: str | None = None) -> tuple[Project, decisions.Ledger, Desk, dict[str, object]]:
    """Reads the project at `path` anew and writes its three files."""
    project = project_of(path)
    at = decisions.place(argparse.Namespace(dir=None, path=project.repo))
    before = read_json(project.home / "desk.json")
    # Remembered, so that whoever refreshes later counts the questions whose pictures it names.
    file = str(Path(extras).resolve()) if extras else before.get("extras")
    given = read_extras(Path(file), project.repo) if file and Path(file).is_file() else Extras()
    given = replace(given, kept=pictures_of(project.repo))
    title = given.title or project.title
    ledger = gather(at)
    desk = lay_out(ledger, given, plans.today())
    about = {"repo": str(project.repo), "title": title, "private": project.private, "port": before.get("port")}
    run = [sys.executable, str(Path(__file__).resolve().with_name("crowley.py"))]
    write_json(project.home / "desk.json", {**about, "extras": file, "run": run})
    return project, ledger, desk, publish(project.home, screens(desk, ledger, given, project, title))


def refresh(path: Path, extras: str | None = None) -> dict[str, object]:
    """Brings the desk of the project at `path` up to date, and gives what waits there."""
    return _look(path, extras)[3]


def refresh_if_any(path: Path) -> None:
    """For `decisions.py`, after it changed a record: only where there is a desk, and never a reason to fail."""
    try:
        if (project_of(path).home / "desk.json").is_file():
            refresh(path)
    except (plans.PlanError, StateError, OSError) as exc:
        print(f"the desk's list was not brought up to date: {exc}", file=sys.stderr)


# ---------------------------------------------------------------- commands


def cmd_subjects(args: argparse.Namespace) -> int:
    if args.all:
        found = [Path(str(read_json(file).get("repo"))) for file in sorted(desks_home().glob("*/desk.json"))]
        listed = sorted(
            (refresh(repo) for repo in found if repo.is_dir()),
            key=lambda desk: (not desk["first"], str(desk["title"]).casefold()),
        )
    else:
        listed = [refresh(args.path, args.extras)]
    if args.json:
        print(json.dumps({"desks": listed} if args.all else listed[0], ensure_ascii=False, indent=1))
        return 0
    for desk in listed:
        print(f"{desk['title']}:")
        for subject in cast("list[dict[str, Any]]", desk["subjects"]):
            stands = f", {subject['blocking']} hold work up" if subject["blocking"] else ""
            later = f", {subject['put_off']} put off" if subject["put_off"] else ""
            print(f"  {subject['title']}: {subject['questions']}, about {subject['minutes']} min{stands}{later}")
        if desk["not_shown"]:
            print(f"  {desk['not_shown']} open ones cannot be shown yet: crowley.py check says why")
    return 0


def _home(args: argparse.Namespace) -> Path:
    """The desk's folder: by its name, which a page knows and which costs no look at git, or by the repo."""
    if not args.desk:
        return project_of(args.path).home
    home = desks_home() / args.desk
    if home.parent != desks_home() or not (home / "desk.json").is_file():
        raise decisions.DecisionError(f"no desk called {args.desk}")
    return home


def cmd_give(args: argparse.Namespace) -> int:
    """Keeps an answer from a page. What a page may send is checked here, so that no front has rules of its own."""
    home = _home(args)
    drawn = read_json(home / "screens.json")
    try:
        data = json.loads(Path(args.file).read_text(encoding="utf-8"))
        names = ("kind", "option", "words", "why", "to", "front", "about")
        texts = {name: str(data.get(name) or "") for name in names}
    except (OSError, ValueError, AttributeError) as exc:
        raise decisions.DecisionError(f"{args.file} holds no answer: {exc}") from exc
    given = Given(args.id, **texts)
    if args.draft:
        Store(home).draft(args.id, {name: texts[name] for name in ("option", "words")} if given.words else None)
        return 0
    kept, changed = keep_answer(home, given, drawn)
    print(json.dumps({"changed": True, "to": changed} if changed else {"kept": kept}))
    return LOOK_AGAIN if changed else 0


def keep_answer(home: Path, given: Given, drawn: dict[str, Any]) -> tuple[str, str]:
    """Checks an answer and keeps it: its key, or else the mark of the text as it reads now."""
    store = Store(home)
    if given.id.startswith(SIGHT):
        _check_sight(given, drawn)
    elif given.kind in AFTER:
        if not (store.untaken().get(given.id) or store.taken(given.id)):
            raise decisions.DecisionError(f"nobody has answered {given.id} yet, so there is nothing to add to")
        if not given.words.strip():
            raise decisions.DecisionError(f"a {given.kind} to {given.id}, without any words")
    elif changed := _check_answer(given, drawn):
        return "", changed
    kept = store.give(_in_words(given, drawn))
    publish(home, drawn)
    return kept.key, ""


def _in_words(given: Given, drawn: dict[str, Any]) -> Given:
    question = drawn.get("questions", {}).get(given.id, {})
    titles = {sight["id"]: sight["title"] for sight in drawn.get("sights", ())}
    label = next((o["label"] for o in question.get("options", ()) if o["key"] == given.option), "")
    said = label if given.kind == OPTION else SAID[given.kind]
    return replace(given, short=question.get("short") or titles.get(given.id, ""), said=said)


def _check_sight(given: Given, drawn: dict[str, Any]) -> None:
    if given.id not in {sight["id"] for sight in drawn.get("sights", ())}:
        raise decisions.DecisionError(f"there is nothing to see called {given.id}")
    if given.kind not in (FINE, WRONG) or (given.kind == WRONG and not given.words):
        raise decisions.DecisionError("a thing to see is fine, or wrong with words that say what")


def _check_answer(given: Given, drawn: dict[str, Any]) -> str:
    """The mark of the text as it reads now when it is another one than was answered, else ""."""
    question = drawn.get("questions", {}).get(given.id)
    if question is None:
        raise decisions.DecisionError(f"question {given.id} is not on the desk")
    if given.to != question["to"]:
        return str(question["to"])
    if given.kind not in question["may"]:
        raise decisions.DecisionError(f"{given.kind!r} is no answer to {given.id}, only {', '.join(question['may'])}")
    if given.kind == OPTION and given.option not in {option["key"] for option in question["options"]}:
        raise decisions.DecisionError(f"{given.id} has no option {given.option!r}")
    if given.kind == WORDS and not given.words.strip():
        raise decisions.DecisionError(f"an answer to {given.id} in words, without any")
    return ""


def cmd_open(args: argparse.Namespace) -> int:
    """The project's page. The listener is started when none runs, and an older one is replaced."""
    import desk_listen  # noqa: PLC0415 - it imports this module, so not at the top

    project = project_of(args.path)
    only = project.home.name if project.private else ""
    at = desk_listen.port_for(only)
    if args.stop:
        print(f"ended on port {at}" if desk_listen.stop(at) else f"no listener on port {at}")
        return 0
    refresh(args.path, args.extras)
    desk_listen.ensure(only, at)
    address = f"http://127.0.0.1:{at}/{project.home.name}/{f'#q{args.id}' if args.id else ''}"
    print(address)
    if not args.no_browser:
        webbrowser.open(address)
    return 0


def cmd_wait(args: argparse.Namespace) -> int:
    """Until the person answers. Without numbers: anything that no other session waits for by number."""
    project, _, desk, _ = _look(args.path)
    store = Store(project.home)
    began = f"{time.time_ns()}"
    reasons = {refused.question.id: refused.why for refused in desk.refused}
    on_desk = {question.id for question in (*desk.shown, *desk.later)} | {sight.id for sight in store.sights()}
    for number in args.ids:
        if number in reasons:
            raise decisions.DecisionError(f"{number} cannot be shown to anybody: {'; '.join(reasons[number])}")
        if number not in on_desk and number not in store.untaken():
            raise decisions.DecisionError(f"{number} is no open question here")
    until = time.monotonic() + args.seconds if args.seconds else math.inf
    with store.waiting(args.ids, args.who or "") as sign:
        while time.monotonic() < until:
            if news := _news(store, args.ids):
                time.sleep(args.gather)  # what the person sends with it comes along
                _tell(_news(store, args.ids) or news, args.json)
                return 0
            if gone := [n for n in args.ids if (t := store.taken(n)) and t.key > began]:
                print(f"{', '.join(gone)}: answered, and another session has taken it: read the record")
                return 0
            time.sleep(args.every)
            sign.touch()
    print("nobody answered in that time", file=sys.stderr)
    return LOOK_AGAIN


def _news(store: Store, numbers: Sequence[str]) -> list[Given]:
    untaken = store.untaken()
    if numbers:
        return [untaken[number] for number in numbers if number in untaken]
    if not untaken:
        return []
    claimed = store.waited_for()
    return [given for number, given in untaken.items() if number not in claimed]


SAID = {
    NONE: "none of these",
    LATER: "not now",
    MORE: "show me more",
    WORDS: "in their own words",
    REPLY: "answers your question",
    CORRECTION: "corrects what you understood",
    FINE: "looked at it: fine",
    WRONG: "looked at it: something is wrong",
}


def _tell(news: Sequence[Given], as_data: bool) -> None:
    if as_data:
        print(json.dumps({"by": "user", "answers": [asdict(given) for given in news]}, ensure_ascii=False, indent=1))
        return
    for given in news:
        said = f"option {given.option}" if given.kind == OPTION else SAID[given.kind]
        about = f' "{given.about}"' if given.about else ""
        print(f"THE USER on {given.id}: {said}{about}{f', because: {given.why}' if given.why else ''}")
        print("".join(f"  | {line}\n" for line in given.words.splitlines()), end="")
    print(
        "Now, for each: crowley.py take <number>."
        " With words, read them first: --understood says what you took them to mean."
    )


def published(folder: Path) -> bool:
    """Whether anybody can read what is written in `folder`. What cannot be found out counts as yes."""
    root = plans.repo_root_of(folder)
    remotes = plans.remote_urls(root) if root else {}
    for url in remotes.values():
        command = ["gh", "repo", "view", url, "--json", "visibility", "--jq", ".visibility"]
        try:
            asked = subprocess.run(
                command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, check=False
            )
        except (OSError, subprocess.TimeoutExpired):
            return True
        if asked.returncode or asked.stdout.strip() != "PRIVATE":
            return True
    return False


def cmd_take(args: argparse.Namespace) -> int:
    """Writes an answer into its record, in the checkout this session works in."""
    store = Store(project_of(args.path).home)
    given = store.untaken().get(args.id)
    if given is None:
        if done := store.taken(args.id):
            print(f"{args.id}: already taken, given {done.at}")
            return 0
        raise decisions.DecisionError(f"nobody has answered {args.id} yet")
    if args.ask_again and not args.still_open:
        raise decisions.DecisionError("--ask-again goes with --still-open: what is settled is not asked again")
    if args.id.startswith(SIGHT):
        return _take_sight(store, given, args)
    at = decisions.place(args)
    ledger = decisions.load(at.folder, at.root)
    if args.id not in ledger.by_id:
        raise decisions.DecisionError(f"{args.id} is not in this checkout: take it where it was asked, or merge first")
    record = ledger.by_id[args.id]
    if not any(answer.given == given.key for answer in record.answers):
        changed = _with_answer(ledger, record, given, args, keep_words=not given.words or not published(at.folder))
        if changed != record:
            decisions.save(changed)
            written = decisions.load(at.folder, at.root).by_id[args.id]
            if written != changed:
                raise decisions.DecisionError(f"{written.path} does not hold the answer; it still waits to be taken")
            in_store = decisions.store_at(args.path)
            how = f"plans.py commit {written.path} -m '<why>'" if in_store else "commit it with your work"
            print(f"written: {written.path}\n{how}")
    # Only now: until here the answer waits for whoever comes next.
    rests = args.still_open and not args.ask_again and not record.answers
    store.say(args.id, given.key, {"understood": _first_line(args.understood), "doing": RESTS if rests else ""})
    if rests:
        print(
            f"{args.id} is not asked again until its words, options, table or advice change."
            f" New only outside the record (a picture in the extras)? decisions.py set {args.id}"
            f" --put-off {plans.today()} asks it again"
        )
    store.finish(given)
    refresh_if_any(args.path)
    return 0


# What the person reads about it until the session says more.
RESTS = "You are not asked this again until the question has changed."


def _first_line(text: str | None) -> str:
    return (text or "").strip().split("\n")[0]


def _with_answer(
    ledger: decisions.Ledger, record: decisions.Record, given: Given, args: argparse.Namespace, *, keep_words: bool
) -> decisions.Record:
    """The record with the answer in it. Words may take an option back, so an agent reads them first."""
    words = decisions.spoken(given.words)
    front = {key: value for key, value in record.front.items() if key not in decisions.ANSWER_ENDS}
    if args.until and (given.kind != LATER or not decisions.DAY_RE.fullmatch(args.until)):
        raise decisions.DecisionError('--until takes the day, YYYY-MM-DD, until which a "not now" holds')
    if given.kind == LATER and args.until:
        return replace(record, front={**record.front, "put-off": args.until})
    if given.kind == LATER:
        why = f": {decisions.one_line(words)}" if words and keep_words else ""
        mark = decisions.until_it_changes(ledger, record)
        return replace(record, front={**record.front, "put-off": f"{mark}{why}"})
    added = given.kind in AFTER and bool(record.answers)
    reads_as_then = given.kind in AFTER or given.to == decisions.text_mark(record)
    if not args.understood and (words or given.kind != OPTION or not reads_as_then):
        _tell([given], as_data=False)
        moved = "" if reads_as_then else " The question reads differently now than when it was answered."
        raise decisions.DecisionError(
            f"read it, then give --understood, or --still-open when it settles nothing.{moved} Nothing is written yet"
        )
    said = f'The user, {_day(given.at)}: "{decisions.one_line(words)}"' if words and keep_words else ""
    if args.still_open:
        noted = " ".join(part for part in (said, args.understood.strip()) if part)
        still = {key: value for key, value in record.front.items() if key != "put-off"}
        if not args.ask_again and not record.answers:
            still["put-off"] = decisions.until_it_changes(ledger, record, or_looks=True)
        return replace(record, front=still, context=f"{record.context}\n\n{noted}".strip())
    if not keep_words:
        print("the user's words stay out of the record: this repo is public, or nobody could say that it is not")
    wishes = "\n".join(f"- [ ] {decisions.one_line(wish)}" for wish in args.point or ())
    effect = "\n\n".join(part for part in ((args.understood or "").strip(), wishes) if part)
    answer = decisions.Answer(
        _day(given.at),
        "user",
        # What is added to an answer leaves its option standing, unless the agent names another one.
        args.option or given.option or (record.answers[-1].option if added else ""),
        exact=not args.changed and (not added or bool(args.option)),
        words=words if keep_words else "",
        effect=effect,
        to=decisions.text_mark(record),
        given=given.key,
    )
    return replace(record, answers=(*record.answers, answer), front=front)


def _take_sight(store: Store, given: Given, args: argparse.Namespace) -> int:
    if given.kind == WRONG and not args.understood:
        _tell([given], as_data=False)
        raise decisions.DecisionError("read it, then give --understood: what is wrong, and what you do about it")
    store.say(args.id, given.key, {"understood": _first_line(args.understood)})
    store.finish(given)
    store.drop_sight(args.id)
    refresh_if_any(args.path)
    return 0


def cmd_say(args: argparse.Namespace) -> int:
    """What became of an answer. The person reads it, so it is held short."""
    store = Store(project_of(args.path).home)
    given = store.untaken().get(args.id) or store.taken(args.id)
    if given is None:
        raise decisions.DecisionError(f"nobody has answered {args.id} yet")
    texts = [(name, getattr(args, name) or "") for name in ("understood", "doing", "ask", "explain")]
    texts += [("choice", choice) for choice in args.choice or ()]
    faults = [
        f"--{name} has {count} words, at most {MOST_SAID[name]}"
        for name, text in texts
        if (count := words(text)) > MOST_SAID[name]
    ]
    if (args.choice or args.explain) and not args.ask:
        faults.append("--choice and --explain belong to a question: give --ask")
    if len(args.choice or ()) > MOST_CHOICES:
        faults.append(f"{len(args.choice)} choices, at most {MOST_CHOICES}")
    if bool(args.point) != bool(args.went_to or args.no):
        faults.append("--point goes with --went-to <plan or commit> or --no <why>")
    if faults:
        raise decisions.DecisionError("; ".join(faults))
    if args.point:
        _end_point(args)
    state = args.state or ("doing" if args.doing else None)
    changes: dict[str, Any] = {**dict(texts[:4]), "state": state, "choices": tuple(args.choice or ())}
    if args.show:
        changes["show"] = store.keep_file(f"{args.id}-shown", _file(args.show))
    if any(changes.values()):
        store.say(args.id, given.key, changes)
    refresh_if_any(args.path)
    return 0


def cmd_next(args: argparse.Namespace) -> int:
    """What is being prepared, for the moment when nothing is left to decide."""
    text = decisions.one_line(args.text)
    if (count := words(text)) > MOST_SAID["next"]:
        raise decisions.DecisionError(f"it has {count} words, at most {MOST_SAID['next']}")
    Store(project_of(args.path).home).set_next(text)
    return 0


def _end_point(args: argparse.Namespace) -> None:
    at = decisions.place(args)
    record = decisions.load(at.folder, at.root).get(args.id)
    if not record.answers:
        raise decisions.DecisionError(f"{args.id} has no answer in this checkout")
    *before, last = record.answers
    how = args.went_to or f"no, {args.no}"
    ended = replace(last, effect=with_point_ended(last.effect, args.point, decisions.one_line(how)))
    decisions.save(replace(record, answers=(*before, ended)))


def _file(name: str) -> Path:
    """A file that goes on the desk: it is there, and no picture on a light ground."""
    file = Path(name)
    if not file.is_file():
        raise decisions.DecisionError(f"no file {name}")
    if light := desk_ground.why_not(file):
        raise decisions.DecisionError(light)
    return file


def cmd_show(args: argparse.Namespace) -> int:
    """Puts a finished thing on the desk. It asks nothing and holds nothing up."""
    if words(args.title) > MOST["short"]:
        raise decisions.DecisionError(f"the title has {words(args.title)} words, at most {MOST['short']}")
    if words(args.note or "") > MOST_SAID["explain"]:
        raise decisions.DecisionError(f"the note has {words(args.note)} words, at most {MOST_SAID['explain']}")
    store = Store(project_of(args.path).home)
    files = [_file(name) for name in args.file]
    sight = store.add_sight(args.title, files, args.note or "", args.topic or "", args.who or "")
    refresh(args.path)
    print(f"{sight.id}: on the page; crowley.py wait {sight.id} tells you what they say")
    return 0


def cmd_keep(args: argparse.Namespace) -> int:
    """Keeps pictures for a question and prints what its record holds of them."""
    if '"' in args.made_by or not args.shows.strip():
        raise decisions.DecisionError("--shows needs words, and --made-by takes no double quotes")
    name = keep_picture(pictures_of(args.path), _file(args.file))
    shows = decisions.one_line(args.shows).translate(str.maketrans("[]|", "()/"))
    again = f' "{decisions.one_line(args.made_by)}"' if args.made_by else ""
    print(f"![{shows}]({name}{again})")
    return 0


def cmd_clean(args: argparse.Namespace) -> int:
    """The pictures of what was not chosen: listed, and deleted with --apply."""
    project = project_of(args.path)
    ledger = gather(decisions.place(argparse.Namespace(dir=None, path=project.repo)))
    folder = pictures_of(project.repo)
    going = [folder / name for name in sorted(not_chosen(ledger, plans.today())) if (folder / name).is_file()]
    size = sum(file.stat().st_size for file in going)
    for file in going:
        print(file)
        if args.apply:
            file.unlink()
    did = "deleted" if args.apply else "would go, with --apply"
    print(f"{len(going)} picture(s), {size / 1e6:.1f} MB: {did}")
    return 0


def _read(args: argparse.Namespace, at: decisions.Place) -> Desk:
    extras = read_extras(Path(args.extras), at.root or Path.cwd()) if args.extras else Extras()
    extras = replace(extras, kept=pictures_of(at.root) if at.root else None)
    return lay_out(decisions.load(at.folder, at.root), extras, plans.today())


def cmd_check(args: argparse.Namespace, at: decisions.Place) -> int:
    desk = _read(args, at)
    print(json.dumps(as_json(desk), ensure_ascii=False, indent=1) if args.json else "\n".join(_told(desk)))
    return 1 if desk.refused or desk.faults else 0


def as_json(desk: Desk) -> dict[str, object]:
    return {
        "subjects": [
            {
                "topic": subject.topic,
                "title": subject.title,
                "minutes": subject.minutes(),
                "questions": [{"id": q.id, "heap": q.heap} for q in subject.questions],
                "later": [q.id for q in subject.later],
            }
            for subject in desk.subjects
        ],
        "refused": [{"id": r.question.id, "why": r.why} for r in desk.refused],
        "faults": list(desk.faults),
        "notes": list(desk.notes),
    }


def _told(desk: Desk) -> Iterable[str]:
    for subject in desk.subjects:
        if subject.questions:
            yield f"{subject.title}: {len(subject.questions)}, about {subject.minutes()} min"
        for question in subject.questions:
            yield f"  {question.id:<5} {HEAP_TITLES[question.heap]}: {question.record.front['short']}"
    unwritten = [r.question.id for r in desk.refused if "short" not in r.question.record.front]
    for question, why in desk.refused:
        if question.id not in unwritten:
            yield f"{question.id:<5} NOT SHOWN: {'; '.join(why)}"
    if unwritten:
        yield f"NOT SHOWN, no short question yet (--json has every reason): {', '.join(unwritten)}"
    yield from (f"FAULT {fault}" for fault in desk.faults)
    yield from (f"NOTE {note}" for note in desk.notes)
    yield f"{len(desk.shown)} can be shown, {len(desk.refused)} cannot, {len(desk.later)} put off or waiting"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="crowley.py", description="Crowley: a project's open questions, to decide.")
    commands = parser.add_subparsers(dest="command", required=True)
    summary = "which open questions can be shown, and why others cannot"
    check = commands.add_parser("check", help=summary, description=summary, allow_abbrev=False)
    check.add_argument("--path", type=Path, default=Path.cwd(), help="the repo (default: here)")
    check.add_argument("--dir", help="the folder of records, instead of the routed one")
    check.add_argument(
        "--extras", metavar="FILE", help="the project's JSON file: pictures, tables, what goes with them"
    )
    check.add_argument("--json", action="store_true")
    check.set_defaults(func=lambda args: cmd_check(args, decisions.place(args)))

    summary = "what waits for the person, by subject"
    subjects = commands.add_parser("subjects", help=summary, description=summary, allow_abbrev=False)
    subjects.add_argument("--path", type=Path, default=Path.cwd(), help="the repo (default: here)")
    subjects.add_argument("--all", action="store_true", help="every project that has a desk on this computer")
    subjects.add_argument("--extras", metavar="FILE", help="the project's JSON file; remembered for the next time")
    subjects.add_argument("--json", action="store_true")
    subjects.set_defaults(func=cmd_subjects)
    _add_session_commands(commands)
    return parser


def _add_session_commands(commands: Any) -> None:
    def add(name: str, summary: str, run: Callable[[argparse.Namespace], int]) -> argparse.ArgumentParser:
        parser = cast(
            "argparse.ArgumentParser", commands.add_parser(name, help=summary, description=summary, allow_abbrev=False)
        )
        parser.add_argument("--path", type=Path, default=Path.cwd(), help="the checkout (default: here)")
        parser.set_defaults(func=run)
        return parser

    page = add("open", "open the page on which the person answers", cmd_open)
    page.add_argument("id", nargs="?", metavar="number", help="at this question")
    page.add_argument("--extras", metavar="FILE", help="the project's JSON file; remembered for the next time")
    page.add_argument("--no-browser", action="store_true", help="only start the listener and print the address")
    page.add_argument("--stop", action="store_true", help="end the listener instead")

    wait = add("wait", "wait for the person's answer; run it in the background", cmd_wait)
    wait.add_argument("ids", nargs="*", metavar="number", help="your questions (default: all that nobody waits for)")
    wait.add_argument("--who", help="the name of this session, which the person sees")
    wait.add_argument("--seconds", type=float, help="give up after so long, with exit code 4 (default: never)")
    wait.add_argument("--json", action="store_true")
    wait.add_argument("--every", type=float, default=0.5, help=argparse.SUPPRESS)
    wait.add_argument("--gather", type=float, default=1.5, help=argparse.SUPPRESS)

    take = add("take", "write an answer into its record, in this checkout", cmd_take)
    take.add_argument("id", metavar="number")
    take.add_argument("--understood", help="what the answer means for the work, in your words")
    take.add_argument("--option", help="the option their words come down to, where they chose none")
    take.add_argument("--changed", action="store_true", help="the words change that option (B, but smaller)")
    take.add_argument("--point", action="append", metavar="WISH", help="one thing they asked for beyond the choice")
    take.add_argument(
        "--still-open",
        action="store_true",
        help="it settles nothing: the question stays open, with this, and is not asked again until it has changed",
    )
    take.add_argument("--ask-again", action="store_true", help="with --still-open: ask it again at once, as it stands")
    take.add_argument("--until", metavar="DAY", help='with "not now": ask again on this day, the one they named')
    take.set_defaults(dir=None)

    say = add("say", "what the person reads about their answer", cmd_say)
    say.add_argument("id", metavar="number")
    say.add_argument("--understood")
    say.add_argument("--doing")
    say.add_argument("--state", choices=STATES)
    say.add_argument("--ask", help="a question back; it needs no number")
    say.add_argument("--explain", help="what they have to know to answer it")
    say.add_argument("--choice", action="append", help="an answer they can click; several times")
    say.add_argument("--show", metavar="FILE", help="a picture or page of the result")
    say.add_argument("--point", type=int, metavar="N", help="the N-th wish of the answer has come to an end:")
    say.add_argument("--went-to", metavar="REF", help="in this plan or commit")
    say.add_argument("--no", metavar="WHY", help="it is not done, and why")
    say.set_defaults(dir=None)

    coming = add("next", "what the person will be asked next, shown for a day where nothing waits", cmd_next)
    coming.add_argument("text", help='in a few words; "" takes it away')

    show = add("show", "put a finished thing on the desk to look at; nothing is asked", cmd_show)
    show.add_argument("title")
    show.add_argument("--file", action="append", required=True, help="a picture; several times")
    show.add_argument("--note", help="what to know about it")
    show.add_argument("--topic")
    show.add_argument("--who", help="the name of this session")

    keep = add("keep", "keep a picture of a question outside git, and print what its record says of it", cmd_keep)
    keep.add_argument("file")
    keep.add_argument("--shows", required=True, help="what it shows, enough to understand it without the picture")
    keep.add_argument("--made-by", default="", help="the command or the source that makes it again")

    clean = add("clean", "the kept pictures of what was not chosen, two weeks after the answer", cmd_clean)
    clean.add_argument("--apply", action="store_true", help="delete them (default: only list)")

    give = add("give", "for a page: keep an answer of the person's", cmd_give)
    give.add_argument("id", metavar="number")
    give.add_argument(
        "--from", dest="file", required=True, metavar="FILE", help="JSON: kind, option, words, why, to, front, about"
    )
    give.add_argument("--desk", metavar="NAME", help="the desk's folder name, instead of --path")
    give.add_argument("--draft", action="store_true", help="only keep what is typed so far")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = cast("Callable[[argparse.Namespace], int]", args.func)
    try:
        return run(args)
    except plans.NeedsDecision as exc:
        print(f"verdict: needs-decision\n{exc}", file=sys.stderr)
        return plans.NEEDS_DECISION
    except (plans.PlanError, StateError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    print("desk.py is called crowley.py now, and both work", file=sys.stderr)
    raise SystemExit(main())
