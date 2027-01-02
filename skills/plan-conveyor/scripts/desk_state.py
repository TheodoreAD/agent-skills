"""What passes between the person's pages and the sessions: files in one desk's state folder.

- `given/<when>-<number>.json`: an answer, from the moment it is given. Written once, never changed.
- `done/`: the same file, once its record is written and reads back. There is no mark in between that
  could be lost: an answer is either still in `given/`, where any session may take it, or in its record.
- `withdrawn/`: the same file, when the person took the answer back before any session had it.
- `waits/<process>.json`: which session waits for which questions; old after a few seconds of silence.
- `given/` also holds the wish to reopen a finished plan, `p-<mark>`.
- `drafts/<number>.json`: what is typed and not given yet, so that every front shows the same.
- `receipts/<number>.json`: what an agent says about an answer.
- `rests/<number>.json`: how the page's own record looked when its answer was taken.
- `sights/<id>.json`: a finished thing that was shown, to accept or rework, or only to read.
- `opened/<document>.json`: which text of a document the person has had open.
- `read/<document>.json`: which text of it they have marked as read. Only their press writes it.
- `finished/<document>.json`: up to which of their words on it a session has said it is done.
- `known/<document>.json`, `notes-since.json`: the notes that were there when the desk first looked.

A document is named by its path in its repo (`docs/reading/3.md`), so that any Markdown note can carry these
later. `opened/<number>.json` is how a piece's was named at first, and is still read.

Each file has one writer at a time and is replaced whole. Nothing here knows the ledger.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
from collections.abc import Generator, Iterable, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from urllib.parse import quote

import plans

OPTION, NONE, LATER, MORE, WORDS = "option", "none", "later", "more", "words"
FINE, WRONG = "fine", "wrong"  # of a thing to see
REPLY, CORRECTION = "reply", "correction"  # after an answer: to an agent's question, or to what it understood
LINK = "link"  # of a piece of reading: `option` holds the number of the piece to link it to
AFTER = (REPLY, CORRECTION)
# Where the person reads what they did. `Given.said` is for the agents.
YOU_SAID = {LATER: "later", WORDS: "in your own words", REPLY: "your reply", CORRECTION: "your correction"}
REOPEN = "reopen"  # of a finished plan: `about` holds its file's name
KINDS = (OPTION, NONE, LATER, MORE, WORDS, FINE, WRONG, LINK, REOPEN, *AFTER)
DONE_WITH = "done"
STATES = ("read", "doing", DONE_WITH)
SIGHT = "s-"  # how the id of a thing to see begins; a decision's is a number
PIECE = "r-"  # how the id of a piece of reading begins, before its number
ID_RE = re.compile(r"^(?:\d+[a-z]?|s-[0-9a-f]{6}|r-[\w.-]+|p-[0-9a-f]{8})$")
NEXT_LASTS = 24 * 3600.0  # seconds
SILENT = 15.0  # seconds after which a waiting session that gave no sign is not there any more


class StateError(Exception):
    """A file of the desk that cannot be written."""


def in_a_worktree(folder: Path) -> bool:
    """Whether `folder` lies in a linked worktree, which is removed when its work is done: code that runs from
    one must not become what the person's page runs."""
    marker = next((up / ".git" for up in (folder, *folder.parents) if (up / ".git").exists()), None)
    if marker is None or not marker.is_file():
        return False
    return "/worktrees/" in marker.read_text(encoding="utf-8", errors="replace").replace("\\", "/")


def desks_home() -> Path:
    """Holds one folder for each project that has a desk."""
    return plans.state_home() / "desk"


def write_json(path: Path, data: object, *, indent: int | None = 1) -> None:
    """Whole or not at all: a reader never sees half a file."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Random, not the time: Windows' clock stands still long enough for two writers to take one name, and the
    # second then finds its part already moved away.
    part = path.with_name(f"{path.name}.{secrets.token_hex(4)}.part")
    part.write_text(json.dumps(data, ensure_ascii=False, indent=indent) + "\n", encoding="utf-8", newline="\n")
    _move(part, path)


def _move(source: Path, target: Path) -> None:
    for _ in range(50):  # Windows refuses while somebody reads the one that is replaced
        try:
            source.replace(target)
        except PermissionError:
            time.sleep(0.02)
        else:
            return
    if source.suffix == ".part":
        source.unlink(missing_ok=True)
    raise StateError(f"{target} is held by another program")


def _remove(path: Path) -> None:
    """Gone, or left lying when somebody keeps it open for a second: nothing here is wrong for being old, and
    a session that has its answer must not fail over it."""
    for _ in range(50):
        try:
            path.unlink(missing_ok=True)
        except PermissionError:
            time.sleep(0.02)
        else:
            return


def read_json(path: Path) -> dict[str, Any]:
    """Its contents, or nothing when it is not there or no object."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return cast("dict[str, Any]", data) if isinstance(data, dict) else {}


def _known(cls: type[Given] | type[Sight] | type[Receipt], data: dict[str, Any]) -> dict[str, Any]:
    """What `cls` has a place for. A newer version writes keys that a process of an older one does not know,
    and that process still runs."""
    names = {field.name for field in fields(cls)}
    return {name: value for name, value in data.items() if name in names}


@dataclass(frozen=True)
class Given:
    """One answer as the person gave it. `to` marks the text they saw, `front` where they gave it."""

    id: str
    kind: str
    option: str = ""
    words: str = ""
    why: str = ""  # with "none of these": what is wrong with them
    to: str = ""
    front: str = ""
    about: str = ""  # with a reply: the agent's question
    short: str = ""  # what was asked and what was chosen, in words: the question may be gone by the time it is read
    said: str = ""
    at: str = ""
    key: str = ""  # its file's name, and what its record calls it
    doc: str = ""  # on a piece: the path of the document; with a link, `about` holds the other one's
    card: str = ""  # of a question: the mark of all that its card said, and of its pictures
    shows: str = ""

    @property
    def marks(self) -> str:
        """On a shown thing with named parts: which of them they accept, and which not."""
        return self.about if self.id.startswith(SIGHT) and self.option else ""

    @property
    def all_words(self) -> str:
        """What they marked and what they typed: everything a reader has to see."""
        return "\n".join(part for part in (self.marks, self.words) if part)

    @property
    def you_said(self) -> str:
        return YOU_SAID.get(self.kind, self.said)


@dataclass(frozen=True)
class Receipt:
    """What an agent says about an answer."""

    state: str = "read"
    understood: str = ""
    doing: str = ""
    ask: str = ""
    explain: str = ""
    choices: tuple[str, ...] = ()
    show: str = ""  # a file of the desk's own
    of: str = ""  # the answer it is about
    at: str = ""
    by: str = ""  # the id of the session that said it last; "" where the harness gives none


@dataclass(frozen=True)
class Sight:
    id: str
    title: str
    note: str = ""
    topic: str = ""
    by: str = ""
    files: tuple[str, ...] = ()
    at: str = ""
    text: str = ""  # Markdown, such as the last reply of a session that was closed
    piece: str = ""  # the file in git that keeps it, once a session has read what was said on it
    parts: tuple[str, ...] = ()  # a name for each file, where each can be liked or not by itself
    stands: str = ""  # where the thing is: a key of `desk_words.STANDS`, "" where its sender did not say
    where: str = ""  # where it is in use, or what would put it there
    compared: tuple[int, ...] = ()  # the numbers of the files that are only there to compare with


# A part named "Before", or "..., before". Cards that were made before `--before` name their old version so, and
# this way the ones that are open lose the two buttons without being made again.
BEFORE_RE = re.compile(r"\bbefore\W*$", re.IGNORECASE)


def decidable(parts: Sequence[str], compared: Sequence[int] = ()) -> set[int]:
    """The numbers of the parts that get an Accept and a Rework of their own. None that is only there to compare
    with, and none where one is left: there is nothing to tell apart, and the card's own two buttons decide on it."""
    found = {n for n, name in enumerate(parts, 1) if n not in compared and not BEFORE_RE.search(name)}
    return found if len(found) > 1 else set()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, home: Path) -> None:
        self.home = home

    # ---- answers

    def give(self, given: Given) -> Given:
        """Keeps an answer. When this returns, nothing can lose it any more."""
        if not ID_RE.match(given.id) or given.kind not in KINDS:
            raise StateError(f"no such answer: {given.id} {given.kind}")
        waits = self.untaken().get(given.id)
        # On a piece each send stays one of its own: there is no one answer that they would be more words of.
        if given.kind in AFTER and waits and not given.id.startswith(PIECE):
            # Nobody has read the answer yet, so these are more words of it, and must not take its place.
            given = replace(waits, words="\n\n".join(part for part in (waits.words, given.words) if part))
        # The time leads, so names sort by it; two in one tick of the clock stay apart by the second try.
        key = f"{time.time_ns()}-{given.id}"
        while (self.home / "given" / f"{key}.json").exists():
            key = f"{time.time_ns()}-{given.id}"
        kept = replace(given, key=key, at=_now())
        write_json(self.home / "given" / f"{key}.json", asdict(kept))
        self.draft(given.id, None)
        return kept

    def _in(self, folder: str, number: str = "") -> list[Given]:
        paths = sorted((self.home / folder).glob(f"*-{number}.json" if number else "*.json"))
        found = [Given(**_known(Given, data)) for path in paths if (data := read_json(path))]
        # A note's name may end like another's, and the pattern alone would take both.
        return [given for given in found if not number or given.id == number]

    def since(self, day: float) -> list[Given]:
        """Every answer given after that moment, the oldest first, whether a record has it or not."""
        after = f"{int(day * 1e9)}"
        names = sorted({path.name for folder in ("done", "given") for path in (self.home / folder).glob("*.json")})
        found = [name for name in names if name.split("-")[0] >= after]
        read = (read_json(self.home / "given" / name) or read_json(self.home / "done" / name) for name in found)
        return [Given(**_known(Given, data)) for data in read if data]

    def all_given(self, number: str) -> list[Given]:
        """Every answer to it that no session has taken, the oldest first."""
        return self._in("given", number)

    def untaken(self) -> dict[str, Given]:
        """The newest answer to each question whose record does not have it yet."""
        return {given.id: given for given in self._in("given")}

    def taken(self, number: str) -> Given | None:
        return next(reversed(self._in("done", number)), None)

    def all_taken(self, number: str) -> list[Given]:
        """Every answer to it that a session has read, the oldest first."""
        return self._in("done", number)

    def rest(self, given: Given, mark: str, until: str = "") -> None:
        """What the page's own record looked like when this answer was taken. Until it looks different, or until
        that day, the question is not asked again, whichever checkout the answer was written in."""
        write_json(self.home / "rests" / f"{given.id}.json", {"key": given.key, "mark": mark, "until": until})

    def rests(self, given: Given) -> dict[str, str]:
        """Empty for an answer that was taken before this was kept."""
        kept = read_json(self.home / "rests" / f"{given.id}.json")
        return kept if kept.get("key") == given.key else {}

    def finish(self, given: Given) -> None:
        """Its record is written: it leaves, with what the person had said before on the same question."""
        (self.home / "done").mkdir(mode=0o700, parents=True, exist_ok=True)
        for older in self._in("given", given.id):
            if older.key <= given.key:
                name = f"{older.key}.json"
                _move(self.home / "given" / name, self.home / "done" / name)

    def withdraw(self, number: str) -> bool:
        """The person takes an answer back that nobody has taken yet. False when it is too late for that."""
        waits = self._in("given", number)
        if number.startswith((PIECE, SIGHT)):
            waits = waits[-1:]  # what they sent before stays sent
        if waits:
            (self.home / "withdrawn").mkdir(mode=0o700, parents=True, exist_ok=True)
        for given in waits:
            _move(self.home / "given" / f"{given.key}.json", self.home / "withdrawn" / f"{given.key}.json")
        return bool(waits)

    # ---- what has been read

    def _about(self, folder: str, doc: str) -> Path:
        return self.home / folder / f"{quote(doc, safe='')}.json"

    def _opened(self, doc: str) -> dict[str, Any]:
        return read_json(self._about("opened", doc)) or read_json(self.home / "opened" / f"{Path(doc).stem}.json")

    def open_document(self, doc: str, mark: str) -> None:
        write_json(self._about("opened", doc), {"doc": doc, "mark": mark, "at": _now()})

    def opened(self, doc: str) -> str:
        """The mark of the text that they have had open, "" for never."""
        return str(self._opened(doc).get("mark", ""))

    def opened_at(self, doc: str) -> str:
        return str(self._opened(doc).get("at", ""))

    def mark_read(self, doc: str, mark: str) -> None:
        """The person's own press; "" takes it back."""
        if mark:
            write_json(self._about("read", doc), {"doc": doc, "mark": mark, "at": _now()})
        else:
            _remove(self._about("read", doc))

    def read_mark(self, doc: str) -> str:
        return str(read_json(self._about("read", doc)).get("mark", ""))

    def first_notes(self, marks: dict[str, str]) -> None:
        """What is there the first time that a desk looks counts as read, or the list starts with dozens."""
        since = self.home / "notes-since.json"
        if since.is_file():
            return
        for doc, mark in marks.items():
            write_json(self._about("known", doc), {"doc": doc, "mark": mark})
        write_json(since, {"at": _now()})

    def known(self, doc: str) -> str:
        return str(read_json(self._about("known", doc)).get("mark", ""))

    def forget_known(self, doc: str) -> None:
        _remove(self._about("known", doc))

    def finish_prompts(self, doc: str, key: str) -> None:
        """What they sent on a document up to `key` is done."""
        if key > self.finished(doc):
            write_json(self._about("finished", doc), {"doc": doc, "key": key, "at": _now()})

    def finished(self, doc: str) -> str:
        return str(read_json(self._about("finished", doc)).get("key", ""))

    # ---- what is typed and not given

    def draft(self, number: str, data: dict[str, str] | None) -> None:
        path = self.home / "drafts" / f"{number}.json"
        if data is None:
            _remove(path)
        else:
            write_json(path, data)

    def read_draft(self, number: str) -> dict[str, Any]:
        return read_json(self.home / "drafts" / f"{number}.json")

    # ---- who waits

    @contextmanager
    def waiting(self, numbers: Sequence[str], who: str) -> Generator[Path, None, None]:
        """Says that this process waits for `numbers`, or with none for all that nobody else waits for."""
        path = self.home / "waits" / f"{os.getpid()}.json"
        write_json(path, {"numbers": list(numbers), "who": who, "since": _now()})
        try:
            yield path
        finally:
            _remove(path)

    def waiters(self) -> list[dict[str, Any]]:
        """Everybody who waits now; a file whose process is gone is only old."""
        out: list[dict[str, Any]] = []
        for path in (self.home / "waits").glob("*.json"):
            try:
                fresh = time.time() - path.stat().st_mtime < SILENT
            except OSError:  # it ended this moment
                continue
            if fresh and (data := read_json(path)):
                out.append({**data, "process": path.stem})
        return out

    def waited_for(self) -> set[str]:
        """The questions that some session waits for by number."""
        return {str(number) for waiter in self.waiters() for number in waiter.get("numbers", ())}

    # ---- receipts

    def receipt(self, number: str) -> Receipt | None:
        data = read_json(self.home / "receipts" / f"{number}.json")
        if not data:
            return None
        data["choices"] = tuple(data.get("choices", ()))
        return Receipt(**_known(Receipt, data))

    def say(self, number: str, of: str, changes: dict[str, Any]) -> Receipt:
        """Adds to what is said about an answer. A new answer begins a new receipt, and a question back
        stands until another one or a new state ends it."""
        old = self.receipt(number)
        said: dict[str, Any] = asdict(old) if old and old.of == of else asdict(Receipt(of=of))
        if changes.get("ask") or changes.get("state"):
            said |= {"ask": "", "explain": "", "choices": ()}
        said |= {name: value for name, value in changes.items() if value}
        said |= {"choices": tuple(said["choices"]), "at": _now(), "by": os.environ.get("CLAUDE_CODE_SESSION_ID", "")}
        made = Receipt(**said)
        write_json(self.home / "receipts" / f"{number}.json", asdict(made))
        return made

    def set_next(self, text: str) -> None:
        """What the person will be asked next; empty when nothing more is said about it."""
        write_json(self.home / "next.json", {"text": text, "at": time.time()})

    def next_note(self) -> str:
        """It is a promise for soon: one that nobody renewed is not shown any more."""
        kept = read_json(self.home / "next.json")
        return str(kept["text"]) if kept and time.time() - kept["at"] < NEXT_LASTS else ""

    # ---- things to see

    def keep_file(self, name: str, file: Path) -> str:
        """A copy of `file` in the desk's own folder, since a worktree may be gone by the time it is looked at."""
        target = self.home / "files" / f"{name}{file.suffix.lower()}"
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        target.write_bytes(file.read_bytes())
        return str(target)

    def add_sight(
        self,
        title: str,
        files: Iterable[Path],
        note: str = "",
        topic: str = "",
        by: str = "",
        text: str = "",
        parts: Sequence[str] = (),
        stands: str = "",
        where: str = "",
        compared: Sequence[int] = (),
    ) -> Sight:
        number = SIGHT + hashlib.sha256(f"{time.time_ns()}{title}".encode()).hexdigest()[:6]
        kept = tuple(self.keep_file(f"{number}-{i}", file) for i, file in enumerate(files, 1))
        sight = Sight(
            number, title, note, topic, by, kept, _now(), text, "", tuple(parts), stands, where, tuple(compared)
        )
        self.keep_sight(sight)
        return sight

    def keep_sight(self, sight: Sight) -> None:
        data = asdict(sight)
        for name in ("parts", "compared"):  # a listener of an older version knows no such key
            if not data[name]:
                del data[name]
        write_json(self.home / "sights" / f"{sight.id}.json", data)

    def sights(self) -> list[Sight]:
        made: list[Sight] = []
        for path in (self.home / "sights").glob("*.json"):
            if data := read_json(path):
                data["files"] = tuple(data["files"])
                data["parts"] = tuple(data.get("parts", ()))
                data["compared"] = tuple(data.get("compared", ()))
                made.append(Sight(**_known(Sight, data)))
        return sorted(made, key=lambda sight: (sight.at, sight.id))

    def unshow(self, number: str) -> bool:
        """Off the desk. Its file is moved aside, and what was said or typed on it stays where it is."""
        source = self.home / "sights" / f"{number}.json"
        if not source.is_file():
            return False
        (self.home / "unshown").mkdir(mode=0o700, parents=True, exist_ok=True)
        _move(source, self.home / "unshown" / source.name)
        return True

    def unseen(self) -> list[Sight]:
        """Those that the person has said nothing on: what they have answered waits for nobody."""
        untaken = self.untaken()
        return [sight for sight in self.sights() if sight.id not in untaken and not self.taken(sight.id)]
