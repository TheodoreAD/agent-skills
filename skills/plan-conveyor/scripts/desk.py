#!/usr/bin/env python3
"""The desk: the open questions of one project by subject, fit to be decided with the least to read.

Loading a subject costs a person more than answering, so a subject's questions stand together, in an
order that builds up. A question is a record of the decision ledger (`decisions.py`), its `topic` is
the subject, and `<topic>.md` beside the records may say once what one needs to know about it. What
only the page needs comes from a JSON file that the project writes, `--extras`: pictures, tables and
what stands beside an option. The desk starts nothing of the project's.

    desk.py check                          # which open questions can be shown, and why others cannot
    desk.py check --extras build/desk.json
    desk.py subjects                       # what waits, by subject; --json for other programs
    desk.py subjects --all --json          # over every project that has a desk

`subjects` also writes `desk.json` and `waiting.json` in the project's folder under
`~/.local/state/plan-conveyor/desk/`, for a sidebar that cannot start a program every few seconds.

Exit codes: 0 every open question can be shown, 1 an error or one that cannot, 3 a routing decision
is needed.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import re
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, NamedTuple, cast

import decisions

import plans

EXTRAS_SCHEMA = "desk/1"
BLOCKS, EYE, YES = "blocks", "eye", "yes"
HEAPS = (BLOCKS, EYE, YES)
HEAP_TITLES = {BLOCKS: "work stands still", EYE: "for the eye", YES: "probably yes"}
# Words the person has to read, at most.
MOST = {
    "short": 15,
    "label": 6,
    "differs": 12,
    "say": 12,
    "why": 20,
    "otherwise": 15,
    "undo_why": 10,
    "blocks": 15,
    "will": 12,
}
FEWEST_OPTIONS, MOST_OPTIONS = 2, 4
# What an answer says that is no option: an option named so could not be told from it.
RESERVED = ("yes", "none of these", "not now", "show me more", "in my words")
PICTURE_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")  # a cell of a record that is a picture: an id, or a file
FULL = 7  # open questions in one subject, above which `check` says so
OLD = 14  # days
NO_SUBJECT = "No subject"
WAITING_SCHEMA = "desk-waiting/1"
TITLE_LETTERS = 24  # of a subject, for a list beside other things
# How long a question takes, until the page has measured it: reading speed, a look, making up one's mind.
WORDS_A_MINUTE, PICTURE_SECONDS, CHOICE_SECONDS = 200, 8, 15


# ---------------------------------------------------------------- what a project adds


@dataclass(frozen=True)
class Picture:
    """`views` is a file for each way to see it: one named "", or one for each screen size."""

    alt: str
    caption: str = ""
    views: dict[str, Path] = field(default_factory=dict)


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


NO_EXTRA = Extra()


@dataclass(frozen=True)
class Extras:
    title: str = ""
    questions: dict[str, Extra] = field(default_factory=dict)
    pictures: dict[str, Picture] = field(default_factory=dict)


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
        )
    except (AttributeError, KeyError, TypeError) as exc:
        raise decisions.DecisionError(f"{path} is not in the form {EXTRAS_SCHEMA}: {exc!r}") from exc


def _extra(data: dict[str, Any]) -> Extra:
    return Extra(
        look=bool(data.get("look")),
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
    )


def _texts(values: object) -> tuple[str, ...]:
    # A bare string would come apart into its letters.
    if not isinstance(values, list):
        raise TypeError(f"{values!r} is no list")
    return tuple(str(value) for value in values)


def _picture(data: dict[str, Any], root: Path) -> Picture:
    files = data["views"] if "views" in data else {"": data["file"]}
    views = {str(view): (root / file).resolve() for view, file in files.items()}
    for file in views.values():
        if not file.is_relative_to(root):
            raise decisions.DecisionError(f"{file} is outside {root}")
    return Picture(str(data.get("alt", "")), str(data.get("caption", "")), views)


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
        """What stands still until it is answered, in words where the record has them."""
        return [link.note or link.ref for link in self.record.links("blocks")]

    def undo(self) -> tuple[str, str]:
        how, _, why = self.record.front.get("undo", "").partition(": ")
        return how, why

    def _picture_rows(self) -> list[tuple[str, ...]]:
        """The record's own rows of pictures, a name for each option, "" where it has none."""
        rows = [[PICTURE_RE.fullmatch(cell) for cell in row.cells] for row in self.record.rows]
        return [tuple(m[2] if m else "" for m in row) for row in rows if any(row)]

    def _pictures_in_words(self) -> list[str]:
        """Those that stand in what is asked, `![A loaf](docs/loaf.png)`: the way for a question without options."""
        return [m[2] for text in (self.record.ask, self.record.context) for m in PICTURE_RE.finditer(text)]

    def beside_options(self) -> list[str]:
        """The picture that stands with each option: the project's choice, else the record's first row."""
        rows = self._picture_rows()
        first = dict(zip((o.key for o in self.record.options), rows[0] if rows else (), strict=False))
        return [self.beside(o).picture or first.get(o.key, "") for o in self.record.options]

    def picture_ids(self) -> list[str]:
        """Every picture named for it, in the record or in the project's file, each once."""
        named = [
            *self._pictures_in_words(),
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
        named = [*self._pictures_in_words(), *self.beside_options(), *self.extra.show, *compared]
        return list(dict.fromkeys(name for name in named if name))

    @property
    def only_look(self) -> bool:
        """ "Look at this and say what you see": nothing to choose, so nothing to advise or undo."""
        return not self.record.options and self.has_picture()

    def seconds(self) -> int:
        """About how long it takes: what is in sight is read and looked at, then decided."""
        record, (_, undo_why) = self.record, self.undo()
        texts = [record.front.get("short", ""), record.recommended.note, record.otherwise, undo_why, *self.holds_up()]
        texts += [f"{self.label(option)} {option.differs}" for option in record.options]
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
    chosen = () if question.only_look else (*_advice_faults(question), *_undo_faults(question))
    return [
        *_question_faults(question),
        *_option_faults(question),
        *chosen,
        *_stake_faults(question),
        *_picture_faults(question, pictures),
    ]


def _question_faults(question: Question) -> Iterator[str]:
    short = question.record.front.get("short", "")
    if not short:
        yield "no short question"
    yield from _too_long("the question", short, "short")
    if not question.record.options and not question.only_look:
        yield "no options, and no picture to look at"
    elif question.record.options and not FEWEST_OPTIONS <= len(question.record.options) <= MOST_OPTIONS:
        yield f"{len(question.record.options)} options, {FEWEST_OPTIONS} to {MOST_OPTIONS}"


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


def _picture_faults(question: Question, pictures: dict[str, Picture]) -> Iterator[str]:
    if question.extra.look and not question.has_picture():
        yield "about a look, with no picture"
    named = question.picture_ids()
    if missing := [name for name in named if name not in pictures]:
        yield f"no such picture, in the extras or as a file of the repo: {', '.join(missing)}"
    for name in (name for name in named if name in pictures):
        if not pictures[name].alt:
            yield f"picture {name!r} has no alt text"
        yield from (f"{file} is not there" for file in pictures[name].views.values() if not file.is_file())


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


def _page_of(folder: Path, topic: str) -> tuple[str, str]:
    """The subject's title and what is said once about it, from `<topic>.md` where there is one."""
    page = folder / f"{topic}.md"
    if not topic or not page.is_file():
        return topic.replace("-", " ").capitalize() or NO_SUBJECT, ""
    lines = page.read_text(encoding="utf-8").splitlines()
    if lines and lines[0] == "---" and "---" in lines[1:]:
        lines = lines[lines.index("---", 1) + 1 :]
    title = next((line[2:].strip() for line in lines if line.startswith("# ")), topic)
    return title, "\n".join(line for line in lines if not line.startswith("# ")).strip()


def _subjects(folder: Path, shown: Sequence[Question], later: Sequence[Question]) -> list[Subject]:
    def of(questions: Sequence[Question], topic: str) -> list[Question]:
        return [question for question in questions if question.record.front.get("topic", "") == topic]

    topics = dict.fromkeys(question.record.front.get("topic", "") for question in (*shown, *later))
    made = [
        Subject(topic, *_page_of(folder, topic), tuple(in_order(of(shown, topic))), tuple(of(later, topic)))
        for topic in topics
    ]
    return sorted(made, key=lambda s: (not s.blocking(), not s.topic, s.title.casefold()))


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
        for link in question.record.links("blocks"):
            if ended := _ended_plan(ledger.root, link.ref):
                yield f"{question.id} holds up {link.ref}, which is {ended}"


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


def _own_pictures(record: decisions.Record, root: Path | None) -> dict[str, Picture]:
    """Files that the record itself shows, `![A loaf](docs/loaf.png)`; none may lead out of the repo."""
    cells = [m for row in record.rows for cell in row.cells if (m := PICTURE_RE.fullmatch(cell))]
    cells += [m for text in (record.ask, record.context) for m in PICTURE_RE.finditer(text)]
    if root is None:
        return {}
    files = {m[2]: (m[1], (root / m[2]).resolve()) for m in cells}
    return {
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
        elif why := refusals(question, _own_pictures(record, ledger.root) | extras.pictures):
            refused.append(Refused(question, why))
        else:
            shown.append(question)
    unknown = (f"the extras name {n}, which has no record" for n in extras.questions if n not in ledger.by_id)
    still_open = [*shown, *(r.question for r in refused)]
    return Desk(
        tuple(_subjects(ledger.folder, shown, later)),
        tuple(refused),
        tuple(unknown),
        tuple(_notes(ledger, still_open, today)),
    )


# ---------------------------------------------------------------- every checkout of the project


def gather(at: decisions.Place) -> decisions.Ledger:
    """The ledger as the person should see it, whichever checkout asks.

    The main checkout's records hold. A question that was asked in another worktree and is not merged yet
    is added, and so is an answer given there. Every number taken is a git ref that all worktrees see, so
    only the numbers the main checkout lacks are looked for.
    """
    if at.root is None or not at.folder.is_relative_to(at.root):
        return decisions.load(at.folder, at.root)  # no git, or records in a store, which has one checkout
    rel = at.folder.relative_to(at.root)
    main, *others = _checkouts(at.root)
    ledger = decisions.load(main / rel, main)
    others = [checkout / rel for checkout in others if (checkout / rel).is_dir()]
    records = [_ended_elsewhere(ledger, record, others) for record in ledger.records]
    for number in sorted(_claimed(at.root) - set(ledger.by_id), key=int):
        paths = (folder / f"{number}.md" for folder in others)
        records += [_parsed(path) for path in paths if path.is_file()][:1]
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


def _ended_elsewhere(ledger: decisions.Ledger, record: decisions.Record, others: Sequence[Path]) -> decisions.Record:
    """An open record as another worktree ended it. One of the same size there is taken as the same."""
    if record.path is None or ledger.state(record) not in (decisions.OPEN, decisions.WAITING):
        return record
    size = record.path.stat().st_size
    for path in (folder / record.path.name for folder in others):
        if path.is_file() and path.stat().st_size != size:
            other = _parsed(path)
            if other.own_state in (decisions.DECIDED, decisions.WITHDRAWN):
                return other
    return record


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


def project_of(path: Path) -> Project:
    space = plans.Workspace(path)
    routing = space.require_routable()
    if routing.repo_root is None:
        raise decisions.DecisionError(f"{path} is in no repo")
    main = _checkouts(routing.repo_root)[0]
    # By its place, not its identity: two clones of one project have one identity and a ledger each.
    own = hashlib.sha256(str(main).encode("utf-8")).hexdigest()[:6]
    folder = f"{re.sub(r'[^A-Za-z0-9._-]+', '-', main.name)}-{own}"
    root = (routing.rel or "").split("/")[0]
    return Project(main, desks_home() / folder, root not in space.config.public_root_names())


def _shorter(title: str) -> str:
    if len(title) <= TITLE_LETTERS:
        return title
    kept = title[:TITLE_LETTERS].rsplit(" ", 1)[0]
    return f"{kept[: TITLE_LETTERS - 1].rstrip(' ,;:')}…"


def waiting(desk: Desk, project: Project, title: str) -> dict[str, object]:
    """What waits for the person, as `waiting.json` and `subjects --json` say it."""
    return {
        "schema": WAITING_SCHEMA,
        "written": datetime.now(UTC).isoformat(timespec="seconds"),
        "repo": str(project.repo),
        "title": title,
        "private": project.private,
        "subjects": [_subject_json(subject) for subject in desk.subjects],
        "not_shown": len(desk.refused),
    }


def _subject_json(subject: Subject) -> dict[str, object]:
    asked = (question.record.front.get("asked-by") for question in subject.questions)
    return {
        "topic": subject.topic,
        "title": _shorter(subject.title),
        "questions": len(subject.questions),
        "blocking": len(subject.blocking()),
        "holds_up": [held for question in subject.blocking() for held in question.holds_up()],
        "minutes": subject.minutes(),
        "put_off": len(subject.later),
        "sessions": list(dict.fromkeys(name for name in asked if name)),
    }


def _write(path: Path, data: dict[str, object]) -> None:
    """Whole or not at all: a reader never sees half a file."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{hashlib.sha256(str(time.time_ns()).encode()).hexdigest()[:8]}.part")
    part.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    for _ in range(50):  # Windows refuses while somebody reads the old one
        try:
            part.replace(path)
        except PermissionError:
            time.sleep(0.02)
        else:
            return
    part.unlink(missing_ok=True)
    raise decisions.DecisionError(f"{path} is held by another program")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return cast("dict[str, Any]", data) if isinstance(data, dict) else {}


def refresh(path: Path, extras: str | None = None) -> dict[str, object]:
    """Works out what waits in the project at `path` and writes both files."""
    project = project_of(path)
    at = decisions.place(argparse.Namespace(dir=None, path=project.repo))
    before = _read_json(project.home / "desk.json")
    # Remembered, so that whoever refreshes later counts the questions whose pictures it names.
    file = str(Path(extras).resolve()) if extras else before.get("extras")
    given = read_extras(Path(file), project.repo) if file and Path(file).is_file() else Extras()
    title = given.title or project.repo.name
    now = waiting(lay_out(gather(at), given, plans.today()), project, title)
    about = {"repo": str(project.repo), "title": title, "private": project.private, "port": before.get("port")}
    _write(
        project.home / "desk.json", {**about, "extras": file, "run": [sys.executable, str(Path(__file__).resolve())]}
    )
    _write(project.home / "waiting.json", now)
    return now


def refresh_if_any(path: Path) -> None:
    """For `decisions.py`, after it changed a record: only where there is a desk, and never a reason to fail."""
    try:
        if (project_of(path).home / "desk.json").is_file():
            refresh(path)
    except (plans.PlanError, OSError) as exc:
        print(f"the desk's list was not brought up to date: {exc}", file=sys.stderr)


# ---------------------------------------------------------------- commands


def cmd_subjects(args: argparse.Namespace) -> int:
    if args.all:
        found = [Path(str(_read_json(file).get("repo"))) for file in sorted(desks_home().glob("*/desk.json"))]
        listed = sorted(
            (refresh(repo) for repo in found if repo.is_dir()), key=lambda desk: str(desk["title"]).casefold()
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
            print(f"  {desk['not_shown']} open ones cannot be shown yet: desk.py check says why")
    return 0


def _read(args: argparse.Namespace, at: decisions.Place) -> Desk:
    extras = read_extras(Path(args.extras), at.root or Path.cwd()) if args.extras else Extras()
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
    parser = argparse.ArgumentParser(prog="desk.py", description="The desk: a project's open questions, to decide.")
    commands = parser.add_subparsers(dest="command", required=True)
    summary = "which open questions can be shown, and why others cannot"
    check = commands.add_parser("check", help=summary, description=summary)
    check.add_argument("--path", type=Path, default=Path.cwd(), help="the repo (default: here)")
    check.add_argument("--dir", help="the folder of records, instead of the routed one")
    check.add_argument(
        "--extras", metavar="FILE", help="the project's JSON file: pictures, tables, what goes with them"
    )
    check.add_argument("--json", action="store_true")
    check.set_defaults(func=lambda args: cmd_check(args, decisions.place(args)))

    summary = "what waits for the person, by subject"
    subjects = commands.add_parser("subjects", help=summary, description=summary)
    subjects.add_argument("--path", type=Path, default=Path.cwd(), help="the repo (default: here)")
    subjects.add_argument("--all", action="store_true", help="every project that has a desk on this computer")
    subjects.add_argument("--extras", metavar="FILE", help="the project's JSON file; remembered for the next time")
    subjects.add_argument("--json", action="store_true")
    subjects.set_defaults(func=cmd_subjects)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = cast("Callable[[argparse.Namespace], int]", args.func)
    try:
        return run(args)
    except plans.NeedsDecision as exc:
        print(f"verdict: needs-decision\n{exc}", file=sys.stderr)
        return plans.NEEDS_DECISION
    except plans.PlanError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
