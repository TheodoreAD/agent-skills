"""What may be asked: a question of the ledger with what its project adds, the rules it has to keep, and the
subjects in which the questions stand. It changes no record; it only remembers how light a picture is. The
commands are in `desk.py`."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any, NamedTuple

import decisions
import desk_branch
import desk_ground
from desk_state import (
    desks_home,
    read_json,
    write_json,
)

import plans

EXTRAS_SCHEMA = "desk/1"
BLOCKS, EYE, YES = "blocks", "eye", "yes"
HEAPS = (BLOCKS, EYE, YES)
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
MOST_IN_A_ROUND = 5  # questions on one screen: with more, they are hard to answer all
# What an answer says that is no option: an option named so could not be told from it.
RESERVED = ("yes", "none of these", "not now", "show me more", "in my words")
# A picture in a record: what it shows, an id or a file, and how to make it again.
PICTURE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\"]+?)(?: \"([^\"]*)\")?\)")
KEPT = "pic:"  # one that is kept outside every repo: `![Stone oven](pic:3f9c21ab07de4410.png)`
PART_RE = re.compile(r"^### +(.+?) *$", re.MULTILINE)
FULL = 7  # open questions in one subject, above which `check` says so
OLD = 14  # days
NO_SUBJECT = "No subject"
UNORDERED = 10**6  # the place of a subject to which the project gives none
SINGLES, FEWEST_SINGLES = "singles", 3  # subjects of one question that then stand under one heading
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
    missing: dict[str, str] = field(default_factory=dict)  # why nobody knows what a question has beside it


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


def checkout_of(record: decisions.Record) -> Path | None:
    """The checkout that holds a record: a question may be asked in a worktree that is not merged yet."""
    if record.path is None:
        return None
    return next((folder for folder in record.path.resolve().parents if (folder / ".git").exists()), None)


def with_theirs(ledger: decisions.Ledger, extras: Extras, file: Path) -> Extras:
    """The project's file, and for a question that only a worktree has, what the same file says there. Its
    pictures get names of their own, since two checkouts may call different pictures the same."""
    main = ledger.root.resolve() if ledger.root else None
    if main is None or not file.resolve().is_relative_to(main):
        return extras
    known: dict[Path, Extras | None] = {}
    questions, pictures, missing = dict(extras.questions), dict(extras.pictures), dict(extras.missing)
    for record in ledger.records:
        home = checkout_of(record)
        if home is None or home == main or record.id in questions or ledger.state(record) != decisions.OPEN:
            continue
        there = home / file.resolve().relative_to(main)
        if there not in known:
            known[there] = _theirs(there, home)
        if (theirs := known[there]) is None:
            missing[record.id] = f"it is asked in a worktree, and what it shows cannot be read there: {there}"
        elif extra := theirs.questions.get(record.id):
            own = {name: f"{record.id}~{name}" for name in theirs.pictures}
            questions[record.id] = _renamed(extra, own)
            pictures |= {own[name]: picture for name, picture in theirs.pictures.items()}
    return replace(extras, questions=questions, pictures=pictures, missing=missing)


def _theirs(file: Path, home: Path) -> Extras | None:
    """None where it is missing or broken: that is no reason for the whole page to fail."""
    try:
        return read_extras(file, home)
    except decisions.DecisionError:
        return None


def _renamed(extra: Extra, names: Mapping[str, str]) -> Extra:
    def new(name: str) -> str:
        return names.get(name, name)

    return replace(
        extra,
        options={key: beside._replace(picture=new(beside.picture)) for key, beside in extra.options.items()},
        show=tuple(map(new, extra.show)),
        compare=tuple(pair._replace(now=new(pair.now), new=new(pair.new)) for pair in extra.compare),
        explains=tuple(part._replace(pictures=tuple(map(new, part.pictures))) for part in extra.explains),
    )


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


def round_key(name: str) -> str:
    """One round however its name is written: "Skills that others use" and "skills that others use"."""
    return re.sub(r"[^\w]+", "-", name.casefold()).strip("-")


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
        if (age := days_since(asked, today)) > OLD:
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
        if loose and days_since(record.answers[-1].on, today) > 0:
            yield f"{record.id} has {len(loose)} wish(es) that name no plan and no commit: {loose[0].text}"


def day_of(at: str) -> str:
    """The person's own day: shortly after midnight the one in UTC is still yesterday."""
    return datetime.fromisoformat(at).astimezone().date().isoformat()


def days_since(since: str, today: str) -> int:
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


def own_pictures(record: decisions.Record, root: Path | None, kept: Path | None) -> dict[str, Picture]:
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
    root = checkout_of(record) or root
    # One read from the default branch has its pictures there too.
    newer = desk_branch.newer(root) if record.path is None else None
    for base in (root, newer) if newer else (root,):
        files = {m[2]: (m[1], (base / m[2]).resolve()) for m in cells if not m[2].startswith(KEPT)}
        stored |= {
            name: Picture(alt, views={"": file})
            for name, (alt, file) in files.items()
            if file.is_file() and file.is_relative_to(base.resolve())
        }
    return stored


# Why one that came back without it is not shown.
NOTHING_NEW = 'they answered this before, and it does not say what is new: decisions.py set <number> --new "<one line>"'


def _over_a_round(shown: list[Question]) -> list[Refused]:
    """Those beyond the fifth of a round, by number: written by hand, or in two checkouts at once."""
    seen: Counter[str] = Counter()
    over: list[Refused] = []
    for question in sorted(shown, key=lambda q: decisions.sort_key(q.record)):
        if not (name := question.record.front.get("round", "")):
            continue
        seen[round_key(name)] += 1
        if seen[round_key(name)] > MOST_IN_A_ROUND:
            why = (
                f"the round {name!r} has more than {MOST_IN_A_ROUND}: decisions.py set {question.id} --round <another>"
            )
            over.append(Refused(question, [why]))
    return over


def lay_out(ledger: decisions.Ledger, extras: Extras, today: str, again: Collection[str] = ()) -> Desk:
    """`again`: the questions that the person has answered before, and that the answer did not settle."""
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
        elif record.id in extras.missing:
            refused.append(Refused(question, [extras.missing[record.id]]))
        elif record.id in again and not record.front.get("new"):
            refused.append(Refused(question, [NOTHING_NEW.replace("<number>", record.id)]))
        elif why := refusals(question, own_pictures(record, ledger.root, extras.kept) | extras.pictures):
            refused.append(Refused(question, why))
        else:
            shown.append(question)
    over = _over_a_round(shown)
    refused += over
    shown = [question for question in shown if question.id not in {one.question.id for one in over}]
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


def point_line(text: str, *, closed: bool = False) -> str:
    """One wish as a task-list item, wrapped as the formatter wraps one: six columns under it."""
    return decisions.wrapped(text, f"- [{'x' if closed else ' '}] ", " " * 6)


def with_point_ended(effect: str, number: int, how: str) -> str:
    """The effect with its `number`-th wish closed by a plan, a commit or a no with its reason."""
    pieces = _pieces(effect)
    places = [i for i, piece in enumerate(pieces) if POINT_RE.match(piece)]
    if not 1 <= number <= len(places):
        raise decisions.DecisionError(f"there are {len(places)} wishes, and no number {number}")
    for place, point in zip(places, points(effect), strict=True):
        this = place == places[number - 1]
        text = f"{point.text}: {how}" if this else point.text
        pieces[place] = point_line(text, closed=point.closed or this)
    return "\n".join(pieces)


# ---------------------------------------------------------------- every checkout of the project


ANSWERED = "answered, and the record that this page reads has not changed since"  # a `put-off` of the page's own


def page_mark(record: decisions.Record) -> str:
    """All that can change in a record so that its question is worth asking again."""
    advice = (record.recommended.ref, record.recommended.note, record.sure)
    said = (decisions.text_mark(record), decisions.looks(record), *advice, record.context, record.front.get("put-off"))
    said += (record.own_state, len(record.answers))  # one that was reopened
    if new := record.front.get("new"):  # appended only where there is one, so that marks kept before still hold
        said += (new,)
    return hashlib.sha256("\n".join(map(str, said)).encode("utf-8")).hexdigest()[:16]


def card_mark(record: decisions.Record) -> str:
    """What the card says to the person. A question that an answer did not settle is asked again as another one."""
    advice = (record.recommended.ref, record.recommended.note, record.sure)
    said = (decisions.text_mark(record), decisions.looks(record), *advice, record.context, record.otherwise)
    said += tuple(record.front.get(key, "") for key in ("will", "undo", "blocks"))
    return hashlib.sha256("\n".join(map(str, said)).encode("utf-8")).hexdigest()[:16]


def on_the_page(at: decisions.Place, number: str) -> decisions.Record | None:
    """The record that the page reads: the main checkout's, or that of the first worktree that has it."""
    folders = [at.folder]
    if at.root is not None and at.folder.is_relative_to(at.root):
        folders = [checkout / at.folder.relative_to(at.root) for checkout in checkouts(at.root)]
    paths = (folder / f"{number}.md" for folder in folders)
    return next((_parsed(path) for path in paths if path.is_file()), None)


def _never(_record: decisions.Record) -> bool:
    return False


def gather(at: decisions.Place, rests: Callable[[decisions.Record], bool] = _never) -> decisions.Ledger:
    """The ledger as the person should see it, whichever checkout asks.

    The main checkout's records hold. A question that was asked in another worktree and is not merged yet
    is added, and so is an answer taken there, "not now" included. Every number taken is a git ref that all
    worktrees see, so only the numbers the main checkout lacks are looked for. One that no checkout holds is
    read from the default branch, which a main checkout that is behind lacks: such a record has no `path`.

    `rests` says of a record as it stands here whether its question was answered and has not changed since.
    """
    if at.root is None or not at.folder.is_relative_to(at.root):
        return decisions.load(at.folder, at.root)  # no git, or records in a store, which has one checkout
    rel = at.folder.relative_to(at.root)
    main, *others = checkouts(at.root)
    ledger = decisions.load(main / rel, main)
    others = [checkout / rel for checkout in others if (checkout / rel).is_dir()]
    found = list(ledger.records)
    for number in sorted(_claimed(at.root) - set(ledger.by_id), key=int):
        paths = (folder / f"{number}.md" for folder in others)
        found += [_parsed(path) for path in paths if path.is_file()][:1]
    if lacking := _claimed(at.root) - {record.id for record in found}:
        found += _on_the_default_branch(main, rel, lacking)
    # All of them, since a question may rest on one that the main checkout does not have either. Several
    # worktrees may have a record, and only one of them the answer.
    whole = decisions.Ledger(tuple(found), ledger.folder, main)
    records = [_as_taken_elsewhere(whole, record, others, rests) for record in found]
    return decisions.Ledger(tuple(sorted(records, key=decisions.sort_key)), ledger.folder, main)


def checkouts(root: Path) -> list[Path]:
    """Every worktree of the repo, the main one first."""
    listed = plans.git(["worktree", "list", "--porcelain"], root) or ""
    found = [Path(line.removeprefix("worktree ")) for line in listed.splitlines() if line.startswith("worktree ")]
    return found or [root]


def _claimed(root: Path) -> set[str]:
    listed = plans.git(["for-each-ref", "--format=%(refname)", "refs/decisions/id/"], root) or ""
    return {name.rsplit("/", 1)[1] for name in listed.split()}


def _parsed(path: Path) -> decisions.Record:
    return decisions.parse(path.read_text(encoding="utf-8"), path.stem, path)


def _on_the_default_branch(main: Path, rel: Path, numbers: set[str]) -> list[decisions.Record]:
    """Those of `numbers` that the default branch has and the main checkout lacks: asked in a worktree that
    was pushed and removed, and nobody has brought the main checkout up to date since. The remote's branch
    and the local one are looked at, each only while it is ahead of the checkout: what the checkout has
    already had and no longer has was dropped there on purpose."""
    found: dict[str, decisions.Record] = {}
    for ref in desk_branch.ahead_refs(main):
        listed = plans.git(["ls-tree", "--name-only", ref, "--", f"{rel.as_posix()}/"], main) or ""
        there = {Path(line).name for line in listed.splitlines()}
        for number in sorted(numbers - set(found), key=int):
            if f"{number}.md" not in there:
                continue
            if (text := plans.git(["show", f"{ref}:{rel.as_posix()}/{number}.md"], main)) is not None:
                found[number] = decisions.parse(f"{text.rstrip()}\n", number, None)
    return list(found.values())


def _as_taken_elsewhere(
    ledger: decisions.Ledger,
    record: decisions.Record,
    others: Sequence[Path],
    rests: Callable[[decisions.Record], bool],
) -> decisions.Record:
    """An open record as another worktree ended it, or put off as it is there while the question here is still
    the one that was put off. What the main checkout says about putting it off holds. One of the same size
    there is taken as the same."""
    if ledger.state(record) not in (decisions.OPEN, decisions.WAITING):
        return record
    if record.path is None:  # from the default branch: no checkout has another one of it
        return replace(record, front={**record.front, "put-off": ANSWERED}) if rests(record) else record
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
    if put_off is record and rests(record):
        return replace(record, front={**record.front, "put-off": ANSWERED})
    return put_off
