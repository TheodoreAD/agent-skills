"""What the fronts draw: a project's desk as `desk.json`, `screens.json` and `waiting.json`, and the pictures kept
for its questions. What may be asked is settled in `desk_questions.py`; the commands are in `desk.py`."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import os
import re
import struct
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import decisions
import desk_branch
import desk_done
import desk_ground
import desk_news
import desk_notes
import desk_reading
from desk_questions import (
    BLOCKS,
    KEPT,
    SINGLES,
    Desk,
    Extras,
    Picture,
    Question,
    Subject,
    card_mark,
    checkouts,
    day_of,
    days_since,
    gather,
    lay_out,
    own_pictures,
    page_mark,
    read_extras,
    refusals,
    round_key,
    with_theirs,
    words,
)
from desk_state import (
    LATER,
    LINK,
    MORE,
    NONE,
    OPTION,
    PIECE,
    WORDS,
    Given,
    Store,
    desks_home,
    in_a_worktree,
    read_json,
    write_json,
)

import plans

PICTURE_DAYS = 14  # after the answer, for those of what was not chosen
MOST_OF_THE_LAST, FEW_WORDS = 12, 3  # words of the person's last answer; too few to say anything
WAITING_SCHEMA = "desk-waiting/1"
READABLE = (".md", ".txt")  # what a source can be to be opened on the page
MOST_OF_A_PAGE = 500_000  # bytes
SCREENS_SCHEMA = "desk-screens/1"
TITLE_LETTERS = 24  # of a subject, for a list beside other things
FEWEST_ALIKE = 3  # questions of one subject that then have a screen together


# ---------------------------------------------------------------- what a sidebar reads


@dataclass(frozen=True)
class Project:
    """A project that has a desk. `private`: under a client's root, or one nobody has classified, so its
    very name must not stand beside others."""

    repo: Path
    home: Path
    private: bool
    title: str
    first: bool = False  # stands before all others
    notes_only: bool = False  # a listed place with notes, and no records: no rule says where they would go


OFFICE = "Head office"  # the desk of the plans store: what belongs to no project, or to several


def project_of(path: Path) -> Project:
    if store := decisions.store_at(path):
        return Project(store.path, _home_of(store.path), store.tier != plans.SHAREABLE, OFFICE, first=True)
    space = plans.Workspace(path)
    try:
        routing = space.require_routable()
    except plans.NeedsDecision:
        root = plans.repo_root_of(path)
        if root and (place := desk_notes.place_of(space, checkouts(root)[0])).listed:
            return Project(place.root, _home_of(place.root), False, place.name, notes_only=True)
        raise
    if routing.repo_root is None:
        raise decisions.DecisionError(f"{path} is in no repo")
    main = checkouts(routing.repo_root)[0]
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
    try:
        routing = plans.Workspace(path).require_routable()
    except plans.NeedsDecision:
        return pictures / project_of(path).repo.name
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
        if last is None or not (last.option and last.exact) or days_since(last.on, today) <= PICTURE_DAYS:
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
    for name, file in picture.views.items():
        if name not in picture.moving and _is_film(file):
            views[name]["moving"] = str(file)  # the page asks for its first frame as the still
    return {
        "alt": picture.alt,
        "caption": picture.caption,
        "heading": picture.heading,
        "crop": list(picture.crop),
        "views": views,
        **({"small": str(picture.small)} if picture.small else {}),
    }


def _is_film(file: Path) -> bool:
    try:
        return file.suffix.lower() == ".gif" and desk_ground.first_frame(file.read_bytes()) is not None
    except OSError:
        return False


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


def _page_behind(record: decisions.Record, ref: str) -> str:
    """The file that a source names, where the person can read it: a page in the checkout that holds the record,
    "" for anything else. Nothing hidden, and nothing outside, however it is written."""
    if record.path is None:
        return ""
    root = _root_of(record.path)
    file = root and _inside(root, ref)
    if not file or file.suffix.lower() not in READABLE or file.stat().st_size > MOST_OF_A_PAGE:
        return ""
    return str(file)


def _root_of(path: Path) -> Path | None:
    return next((folder for folder in path.resolve().parents if (folder / ".git").exists()), None)


def _inside(root: Path, ref: str, beside: Path | None = None) -> Path | None:
    """The file that `ref` names, when it is one of `root`'s that is not hidden, however it is written.
    `beside` is a folder that a relative name may also count from."""
    name = ref.split("#", maxsplit=1)[0].strip()
    if not name or "://" in name:
        return None
    for start in (root, beside) if beside else (root,):
        try:
            file = (start / name).resolve()
            parts = file.relative_to(root.resolve()).parts
        except (OSError, ValueError):
            continue
        if file.is_file() and not any(part.startswith(".") for part in parts):
            return file
    return None


# ---------------------------------------------------------------- the pieces of reading


PAGE_PICTURE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)")
MOST_PICTURES_OF_A_PAGE = 60


def reading_folders(repo: Path, *, to_read: bool = True) -> list[Path]:
    """Where this project's pieces are: in the checkout itself first, then in its worktrees, then the store.
    Before them, `to_read`, what only the default branch has: that is a copy, and nothing is written there."""
    if project_of(repo).notes_only:
        return []
    at = decisions.place(argparse.Namespace(dir=None, path=repo))
    own = desk_reading.folder_of(at)
    folders = [own]
    if decisions.store_at(repo):
        return folders
    if at.root and own.is_relative_to(at.root):
        folders += [other / own.relative_to(at.root) for other in checkouts(at.root)[1:]]
    apart = desk_reading.store_folder(repo)
    folders = [*folders, apart] if apart and apart != own else folders
    newer = desk_branch.newer(checkouts(at.root)[0]) if to_read and at.root and own.is_relative_to(at.root) else None
    return [newer / own.relative_to(at.root), *folders] if newer and at.root else folders


def _view(file: Path, alt: str) -> dict[str, object]:
    return {
        "alt": alt,
        "caption": "",
        "heading": "",
        "crop": [],
        "views": {"": {"file": str(file), **_size(file)}},
    }


def _piece_pictures(
    piece: desk_reading.Piece, root: Path, kept: Path, newer: Path | None
) -> dict[str, dict[str, object]]:
    found: dict[str, dict[str, object]] = {}
    for i, (alt, name) in enumerate(piece.pictures):
        if name.startswith(KEPT):
            file = kept / Path(name.removeprefix(KEPT)).name
        else:
            file = (newer and _inside(newer, name)) or _inside(root, name)
        if file and file.is_file():
            found[f"reading/{piece.number}/{i}"] = _view(file, alt)
    return found


def _long_page(piece: desk_reading.Piece, root: Path) -> tuple[dict[str, object], dict[str, dict[str, object]]]:
    """The page behind the short version, read where the repo has it, and the pictures that it shows."""
    ref = piece.front.get("page", "")
    file = _inside(root, ref) if ref else None
    if not file or file.suffix.lower() not in READABLE or file.stat().st_size > MOST_OF_A_PAGE:
        return {}, {}
    pictures, names = {}, {}
    for alt, name in PAGE_PICTURE_RE.findall(file.read_text(encoding="utf-8", errors="replace")):
        shown = _inside(root, name, file.parent)
        if shown and name not in names and len(names) < MOST_PICTURES_OF_A_PAGE:
            names[name] = f"reading/{piece.number}/page/{len(names)}"
            pictures[names[name]] = _view(shown, alt)
    return {"file": str(file), "ref": ref, "pictures": names}, pictures


def document_of(path: Path) -> str:
    """What the desk calls a document: its path in its repo, the same in every checkout."""
    root = _root_of(path)
    return path.resolve().relative_to(root).as_posix() if root else f"docs/{desk_reading.REPO_FOLDER}/{path.name}"


def reading(
    project: Project, ledger: decisions.Ledger
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, object]]]:
    """The pieces of this project ready to be drawn, by number, and their pictures."""
    notes = _notes(project)
    gone = {number for note in notes for number in note.replaces}
    pieces = [one for one in desk_reading.load(reading_folders(project.repo)) if one.number not in gone]
    at = _place(project)
    linked = desk_reading.links(pieces, ledger, [at.plans] if at.plans else [])
    kept = pictures_of(project.repo)
    newer = None if project.notes_only else desk_branch.newer(project.repo)
    drawn: dict[str, dict[str, Any]] = {}
    pictures: dict[str, dict[str, object]] = {}
    for piece in pieces:
        assert piece.path is not None
        # A piece in the store names files of the project, not of the store.
        root = _root_of(piece.path)
        if root is None or desk_reading.STORE_AREA in piece.path.parts:
            root = project.repo
        own = _piece_pictures(piece, root, kept, newer)
        page, shown = _long_page(piece, root)
        pictures |= own | shown
        records, plan_names = linked[piece.number]
        drawn[piece.number] = {
            "number": piece.number,
            "doc": document_of(piece.path),
            "title": piece.title,
            "note": piece.note,
            "pictures": list(own),
            "text": piece.text,
            "day": piece.front.get("day", ""),
            "labels": desk_reading.listed(piece.front.get("labels", "")),
            "asked_by": piece.front.get("asked-by", ""),
            "sure": piece.front.get("sure", ""),
            "shown": piece.front.get("shown", ""),
            "page": page,
            "file": str(piece.path),
            "decisions": [{"id": n, "title": ledger.by_id[n].title if n in ledger.by_id else ""} for n in records],
            "plans": plan_names,
            "faults": desk_reading.faults(piece),
            "mark": desk_reading.mark(piece),
            "links": desk_reading.links_of(piece),
            "in_file": [
                {"day": one.day, "said": one.what, "words": one.words, "understood": one.understood, "given": one.given}
                for one in piece.said
            ],
        }
    place = desk_notes.place_of(plans.Workspace(project.repo), project.repo) if notes else None
    for note in notes:
        assert place is not None
        names = {ref: f"reading/{note.slug}/{i}" for i, (_, ref, _) in enumerate(note.pictures)}
        pictures |= {names[ref]: _view(file, alt) for alt, ref, file in note.pictures}
        drawn[note.slug] = _note_json(place, note, names)
    return drawn, pictures


def _note_json(place: desk_notes.Place, note: desk_notes.Note, pictures: dict[str, str]) -> dict[str, Any]:
    """A note as a piece is drawn, with what only a note has."""
    return {
        "number": note.slug,
        "name": f"{place.name}/{note.slug}",
        "is_note": True,
        "doc": note.rel,
        "title": note.title,
        "note": note.short,
        "pictures": [],
        "shown_pictures": pictures,
        "text": note.rest,
        "day": note.day,
        "labels": [note.label] if note.label else [],
        "asked_by": "",
        "sure": "",
        "shown": "",
        "page": {},
        "file": str(note.path),
        "aliases": list(note.aliases),
        "decisions": [],
        "plans": [],
        "faults": [],
        "mark": note.mark,
        "read_in_file": note.read,
        "links": dict.fromkeys(note.links, "related"),
        "in_file": [],
    }


def _place(project: Project) -> decisions.Place:
    """Where the records of a project are; for a place with notes alone, where there are none."""
    if project.notes_only:
        return decisions.Place(project.repo / "docs" / "decisions", project.repo, None, "")
    return decisions.place(argparse.Namespace(dir=None, path=project.repo))


def _notes(project: Project) -> list[desk_notes.Note]:
    """The notes of the place that this project is. One whose short view has changed since it was read loses
    its `read:`, where its file may be written. Those that are there when a desk first looks count as read."""
    if decisions.store_at(project.repo):
        return []
    place = desk_notes.place_of(plans.Workspace(project.repo), project.repo)
    notes = desk_notes.load(place, _inside, desk_branch.newer(place.root))
    for i, note in enumerate(notes):
        stale = note.read and note.read != note.mark
        if stale and desk_notes.set_read(note.path, "", f"{place.name}/{note.slug}", published):
            notes[i] = replace(note, read="")
    Store(project.home).first_notes({note.rel: note.mark for note in notes})
    return notes


def draw_places(path: Path) -> None:
    """A desk for each listed place that has none yet, so that its notes stand on the page."""
    space = plans.Workspace(path)
    for place in desk_notes.listed_places(space):
        if (_home_of(place.root) / "desk.json").is_file():
            continue
        try:
            look(place.root)
        except (plans.PlanError, plans.NeedsDecision, OSError) as exc:
            logging.getLogger(__name__).warning("the notes of %s are not listed: %s", place.name, exc)


def _you_said(given: Given) -> str:
    return given.said if given.kind == LINK else given.you_said


def _prompts(piece: dict[str, Any], store: Store, number: str) -> list[dict[str, str]]:
    """What the person sent on a piece, each with how it stands: sent, taken up, done. From the piece's file and
    from the desk's own, so that one taken in a worktree that is not merged is still shown."""
    of = f"{PIECE}{number}"
    waiting = {one.key: one for one in store.all_given(of)}
    mine = {one.key: one for one in store.all_taken(of)} | waiting
    done = store.finished(piece["doc"])

    def state(key: str) -> str:
        if not key:
            return ""  # written by hand
        return "sent" if key in waiting else "done" if key <= done else "taken"

    found = []
    for one in piece["in_file"]:
        given = mine.pop(one["given"], None)
        words = one["words"] or (given.words if given else "")  # a public file holds none, this computer does
        said = {"said": _you_said(given)} if given else {}  # the file says it as an agent reads it
        found.append({**one, **said, "words": words, "state": state(one["given"])})
    for key, given in mine.items():
        said = {"day": day_of(given.at), "said": _you_said(given)}
        found.append({**said, "words": given.words, "understood": "", "given": key, "state": state(key)})
    return sorted(found, key=lambda one: one["given"])


def piece_states(drawn: dict[str, Any], store: Store) -> dict[str, dict[str, Any]]:
    """What changes about each piece while the page is open, by number: read or not, what was sent, the links."""
    pieces = drawn.get("reading", {})
    links = {number: dict(piece.get("links", {})) for number, piece in pieces.items()}
    pending: set[tuple[str, str]] = set()
    for number in pieces:
        of = f"{PIECE}{number}"
        for given in (*store.all_taken(of), *store.all_given(of)):
            # A link that they made on the page shows at once, before a session has written it into the file.
            if given.kind == LINK and given.option in pieces and given.option not in links[number]:
                links[number][given.option] = "related"
                pending.add((number, given.option))

    def one(number: str, how: str, *, waits: bool) -> dict[str, object]:
        return {"number": number, "title": pieces[number]["title"], "how": how, "pending": waits}

    found: dict[str, dict[str, Any]] = {}
    for number, piece in pieces.items():
        found[number] = {
            "read": _is_read(store, piece),
            "opened": store.opened(piece["doc"]) == piece["mark"],
            "opened_at": store.opened_at(piece["doc"]),
            "prompts": _prompts(piece, store, number),
            "links": [one(to, how, waits=(number, to) in pending) for to, how in links[number].items() if to in pieces],
            "back": [
                one(of, named[number], waits=(of, number) in pending) for of, named in links.items() if number in named
            ],
        }
    return found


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


def _is_read(store: Store, piece: dict[str, Any]) -> bool:
    """By what the desk holds of the person's press; else, for a note, by the note or the first day."""
    if (marked := store.read_mark(piece["doc"])) or not piece.get("is_note"):
        return marked == piece["mark"]
    return piece["mark"] in (piece["read_in_file"], store.known(piece["doc"]))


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
        "round": record.front.get("round", ""),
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
        "new": record.front.get("new", ""),
        "card": card_mark(record),
        "may": [*([OPTION, NONE] if record.options else []), WORDS, LATER, MORE],
        "show": [*question.pictures_in_words(), *extra.show],
        "compare": [pair._asdict() for pair in extra.compare],
        "rows": [decisions.row_json(row) for row in record.rows],
        "figures": list(extra.figures),
        "tables": [table._asdict() for table in extra.tables],
        "switch": list(extra.switch),
        "evidence": [
            *(
                {"label": link.note or link.ref, "ref": link.ref, "file": _page_behind(record, link.ref)}
                for link in record.links("evidence")
            ),
            *({"label": label, "ref": ref, "file": _page_behind(record, ref)} for label, ref in extra.evidence),
        ],
        "related": [
            {"id": link.ref, "title": ledger.by_id[link.ref].title, "why": link.note}
            for link in record.links("related")
            if link.ref in ledger.by_id
        ],
        "asked_by": record.front.get("asked-by", ""),
        "asked": record.front.get("asked", ""),
        "seconds": question.seconds(),
    }


def unlike(question: dict[str, Any]) -> str:
    """Why a question, as a page draws it, cannot be answered from one line beside others; "" where it can.
    A line has room for the question, the reason of its advice and a button for each option, and nothing to
    weigh: whatever needs more stays on a screen of its own."""
    options, advice = question["options"], question["advice"]
    tests = (
        ("no options", not options),
        ("hard to undo", question["undo"]["how"] == "hard"),
        ("no advice", not advice["option"]),
        ("a picture", any(option["picture"] for option in options)),
        ("a picture", any(question[name] for name in ("show", "compare", "figures", "explains", "switch"))),
        ("a table", bool(question["rows"] or question["tables"])),
        ("needs words", any(option["say"] for option in options)),
        ("it came back", bool(question.get("said_before"))),
    )
    return next((why for why, found in tests if found), "")


def _alike(subject: dict[str, Any], questions: dict[str, Any]) -> list[str]:
    """Which questions of a subject are of one kind. "One question each" and "No subject" are no subject."""
    if subject["topic"] in ("", SINGLES):
        return []
    fit = [n for n in subject["questions"] if not questions[n].get("round") and not unlike(questions[n])]
    return fit if len(fit) >= FEWEST_ALIKE else []


def _rounds(subjects: Sequence[Subject], questions: dict[str, Any]) -> list[dict[str, object]]:
    """The questions that are asked on one screen, whatever `unlike` says of them. One that holds work up is a
    question of its own, and so is one that came back with something new."""
    found: dict[str, list[decisions.Record]] = {}
    for question in (question for subject in subjects for question in subject.questions):
        drawn = questions[question.id]
        if (name := drawn["round"]) and not drawn["new"] and not drawn["holds_up"]:
            found.setdefault(round_key(name), []).append(question.record)
    ordered = {key: sorted(records, key=decisions.sort_key) for key, records in found.items() if len(records) > 1}
    return [  # named as its first question writes it
        {"key": f"round-{key}", "title": records[0].front["round"], "questions": [record.id for record in records]}
        for key, records in ordered.items()
    ]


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
    pieces, of_pieces = reading(project, ledger)
    later = [
        q for q in desk.later if not refusals(q, own_pictures(q.record, ledger.root, extras.kept) | extras.pictures)
    ]
    drawn = [*desk.shown, *later]
    own = [own_pictures(question.record, ledger.root, extras.kept) for question in drawn]
    known = {name: picture for found in (*own, extras.pictures) for name, picture in found.items()}
    named = dict.fromkeys(name for question in drawn for name in question.picture_ids())
    pictures = {name: _picture_json(known[name]) for name in named if name in known}
    questions = {}
    for question in drawn:
        media = [name for name in question.picture_ids() if name in pictures]
        shows = json.dumps([pictures[name] for name in media], sort_keys=True)
        # A page that is open has to learn of a new picture or sound, where no word of the question changed.
        mark = hashlib.sha256(shows.encode("utf-8")).hexdigest()[:10]
        questions[question.id] = {**_screen(question, ledger), "media": media, "shows": mark}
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
        "questions": questions,
        "rounds": _rounds(desk.subjects, questions),
        "pictures": pictures | of_pieces,
        "reading": pieces,
        "not_shown": len(desk.refused),
        "refused": {refused.question.id: list(refused.why) for refused in desk.refused},
        # Of what is decided: who had asked, and whether the record names what carried it out.
        "answered": {
            record.id: {"asked_by": record.front.get("asked-by", ""), "carried": bool(record.links("carried-out"))}
            for record in ledger.records
            if record.answers
        },
    }


def _with_what_was_given(drawn: dict[str, Any], store: Store) -> dict[str, Any]:
    """The screens with the answers that no record has yet, the receipts and the things to see."""
    untaken = store.untaken()
    for number, question in drawn["questions"].items():
        given, receipt = untaken.get(number), store.receipt(number)
        question["given"] = asdict(given) if given else None
        # What was sent is shown as said, and never stands in the field again to be sent a second time.
        said = store.taken(number)
        before = store.all_taken(number) if said and not given else []
        question["said_before"] = [{**asdict(one), "said": one.you_said} for one in reversed(before)]
        question["receipt"] = asdict(receipt) if receipt else None
    # Here, where it is known whether a question came back.
    for subject in drawn["subjects"]:
        subject["together"] = _alike(subject, drawn["questions"])
    states = piece_states(drawn, store)
    for number, piece in drawn["reading"].items():
        of = f"{PIECE}{number}"
        given, receipt = untaken.get(of), store.receipt(of)
        piece["said"] = states[number]["prompts"]
        piece["given"] = asdict(given) if given else None
        piece["receipt"] = asdict(receipt) if receipt else None
        piece["unread"] = not states[number]["read"]
    # Those they have answered stay, with what they said, so that they can be opened; only the unseen wait.
    unseen = {sight.id for sight in store.unseen()}
    drawn["sights"] = [
        {
            **asdict(sight),
            "answered": sight.id not in unseen,
            "said": [
                {**asdict(one), "said": one.you_said, "words": one.all_words}
                for one in (*store.all_taken(sight.id), *store.all_given(sight.id))
            ],
        }
        for sight in store.sights()
    ]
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
        "to_see": sum(not sight["answered"] for sight in drawn["sights"]),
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


def _rests(store: Store) -> Callable[[decisions.Record], bool]:
    """Whether the answer to a question was taken, somewhere, and its record on this page is still the one that
    was answered. Without this the old question came back while the mended one waited in a worktree."""

    changed: dict[Path, str] = {}  # what git says of a folder, asked once and not for each record

    def rests(record: decisions.Record) -> bool:
        given = store.taken(record.id)
        if given is None:
            return False
        kept = store.rests(given)
        if kept.get("until") and kept["until"] <= plans.today():
            return False
        if kept and kept["mark"] in ("", page_mark(record)):
            return bool(kept["mark"])
        if record.path is None:  # read from the default branch: there is no file whose age could tell more
            return False
        # Another branch may hold an older record than the one that was answered, and that is no news either.
        folder = record.path.parent
        if folder not in changed:
            changed[folder] = plans.git(["status", "--porcelain", "--", "."], folder) or ""
        then, dirty = desk_news.moment(given.at), f"/{record.path.name}" in changed[folder]
        return given.kind != LATER and _as_old_as_that(record.path, then, dirty=dirty)

    return rests


def _as_old_as_that(file: Path, then: float, *, dirty: bool) -> bool:
    """Whether a record was last written before that moment. By its commit, since a checkout of another branch
    gives every file that differs a new time; by the file's own time where it is changed and not committed."""
    written = "" if dirty else plans.git(["log", "-1", "--format=%at", "--", file.name], file.parent)
    return (float(written) if written else file.stat().st_mtime) < then


def _asked_before(ledger: decisions.Ledger, store: Store) -> set[str]:
    """The open questions that an answer did not settle. A "not now" asks for nothing new."""
    untaken = store.untaken()
    open_ones = (record.id for record in ledger.records if not record.answers and record.id not in untaken)
    return {number for number in open_ones if (given := store.taken(number)) and given.kind != LATER}


def _command(before: object, own: Path) -> object:
    """How other programs run Crowley for this desk. Code in a worktree leaves what is written there, as long
    as that still runs: its own path is gone once the worktree is removed."""
    if in_a_worktree(own.parent) and isinstance(before, list) and len(before) == 2 and Path(str(before[1])).is_file():
        return before
    return [sys.executable, str(own)]


def look(path: Path, extras: str | None = None) -> tuple[Project, decisions.Ledger, Desk, dict[str, object]]:
    """Reads the project at `path` anew and writes its three files."""
    project = project_of(path)
    at = _place(project)
    before = read_json(project.home / "desk.json")
    # Remembered, so that whoever refreshes later counts the questions whose pictures it names.
    file = str(Path(extras).resolve()) if extras else before.get("extras")
    given = read_extras(Path(file), project.repo) if file and Path(file).is_file() else Extras()
    given = replace(given, kept=pictures_of(project.repo))
    title = given.title or project.title
    ledger = gather(at, _rests(Store(project.home)))
    if behind := [record.id for record in ledger.records if record.path is None]:
        logging.getLogger(__name__).warning(
            "%s: the main checkout is behind: %s %s read from origin/main or the local default branch",
            title,
            ", ".join(behind),
            "is" if len(behind) == 1 else "are",
        )
    given = with_theirs(ledger, given, Path(file)) if file else given
    desk = lay_out(ledger, given, plans.today(), _asked_before(ledger, Store(project.home)))
    about = {"repo": str(project.repo), "title": title, "private": project.private, "port": before.get("port")}
    run = _command(before.get("run"), Path(__file__).resolve().with_name("crowley.py"))
    write_json(project.home / "desk.json", {**about, "extras": file, "run": run})
    drawn = screens(desk, ledger, given, project, title)
    drawn["finished"] = [] if project.notes_only else desk_done.finished(at.plans, plans.today()) if at.plans else []
    return project, ledger, desk, publish(project.home, drawn)


def refresh(path: Path, extras: str | None = None) -> dict[str, object]:
    """Brings the desk of the project at `path` up to date, and gives what waits there."""
    return look(path, extras)[3]
