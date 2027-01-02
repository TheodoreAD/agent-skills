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
    crowley.py loose                          # what a session took and left without a word of how it went
    crowley.py next "Three colours for the oven"        # what is being prepared, where nothing waits
    crowley.py show "The new shelf" --file shelf.png --in-use "in the shop"   # to look at; or
    #     --not-in-use "what puts it there", or --to-read
    crowley.py stands s1a2b3c --to-read                   # where one stands that was shown without it
    crowley.py readings oven                              # the notes and pieces that hold the word
    crowley.py link 1 3                                   # reading 1 links to reading 3, in its file
    crowley.py keep oven.png --shows "..."     # a picture for a question, outside git
    crowley.py give 427 --from answer.json    # for a page: keeps an answer; it is safe when this returns

`subjects`, and every command that changes something, writes `desk.json`, `screens.json` and
`waiting.json` in the project's folder under `~/.local/state/plan-conveyor/desk/`. `screens.json` holds
each question ready to be drawn, so that a page or a sidebar only draws (`desk_screens.py`); what may be
asked stands in `desk_questions.py` alone. What a page gives and what sessions say lies beside them:
`desk_state.py`.

Exit codes: 0 done, 1 an error, or for `check` a question that cannot be shown, 3 a routing decision is
needed, 4 look again: nobody answered in the time given, or the question reads differently now.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import re
import sys
import time
import webbrowser
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any, cast

import decisions
import desk_branch
import desk_done
import desk_ground
import desk_news
import desk_reading
from desk_questions import (
    ANSWERED,
    BLOCKS,
    EYE,
    KEPT,
    MOST,
    YES,
    Desk,
    Extras,
    card_mark,
    day_of,
    gather,
    lay_out,
    on_the_page,
    page_mark,
    point_line,
    read_extras,
    with_point_ended,
    words,
)
from desk_screens import (
    draw_places,
    keep_picture,
    look,
    not_chosen,
    pictures_of,
    project_of,
    publish,
    published,
    reading_folders,
    refresh,
)
from desk_state import (
    AFTER,
    BEFORE_RE,
    CORRECTION,
    DONE_WITH,
    FINE,
    ID_RE,
    LATER,
    LINK,
    MORE,
    NONE,
    OPTION,
    PIECE,
    REOPEN,
    REPLY,
    SIGHT,
    STATES,
    WORDS,
    WRONG,
    Given,
    Sight,
    StateError,
    Store,
    decidable,
    desks_home,
    read_json,
    write_json,
)
from desk_words import CHOSE, STANDS

import plans

HEAP_TITLES = {BLOCKS: "work stands still", EYE: "for the eye", YES: "probably yes"}
LOOK_AGAIN = 4
# Words of an agent's receipt, which the person has to read too.
MOST_SAID = {"understood": 30, "doing": 25, "ask": 25, "explain": 90, "choice": 6, "next": 15, "where": 12}
MOST_CHOICES = 4


# ---------------------------------------------------------------- commands


def refresh_if_any(path: Path) -> None:
    """For `decisions.py`, after it changed a record: only where there is a desk, and never a reason to fail."""
    try:
        home = project_of(path).home
        if (home / "desk.json").is_file():
            refresh(path)
            _tell_what_is_not_shown(home)
    # A git that fails for a moment reads as "no repo here", which is a NeedsDecision and no PlanError.
    except (plans.PlanError, plans.NeedsDecision, StateError, OSError) as exc:
        print(f"the desk's list was not brought up to date: {exc}", file=sys.stderr)


def _tell_what_is_not_shown(home: Path) -> None:
    """An open question that breaks a rule is missing from the page without a sound, so whoever works on the
    records next hears of it, once. What was there before this was kept is known already."""
    refused = {number: "; ".join(why) for number, why in read_json(home / "screens.json").get("refused", {}).items()}
    kept = home / "refused.json"
    told = read_json(kept)
    if refused == told and kept.is_file():
        return
    for number, why in refused.items() if kept.is_file() else ():
        if told.get(number) != why:
            print(f"{number} is not on the page: {why}", file=sys.stderr)
    write_json(kept, refused)


def cmd_subjects(args: argparse.Namespace) -> int:
    with plans.remembered():  # an open page has this run every half minute, for each desk
        return _subjects(args)


def _subjects(args: argparse.Namespace) -> int:
    if args.all:
        draw_places(args.path)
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
        typed = {name: texts[name] for name in ("option", "words")}
        Store(home).draft(args.id, typed if given.words or given.option else None)
        return 0
    kept, changed = keep_answer(home, given, drawn)
    print(json.dumps({"changed": True, "to": changed} if changed else {"kept": kept}))
    return LOOK_AGAIN if changed else 0


def keep_answer(home: Path, given: Given, drawn: dict[str, Any]) -> tuple[str, str]:
    """Checks an answer and keeps it: its key, or else the mark of the text as it reads now."""
    store = Store(home)
    if given.id.startswith(SIGHT) and given.kind not in AFTER:
        _check_sight(given, drawn)
    elif given.id.startswith(PIECE):
        _check_piece(given, drawn)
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
    titles |= {f"{PIECE}{number}": piece["title"] for number, piece in drawn.get("reading", {}).items()}
    if given.id.startswith(PIECE):
        pieces = drawn["reading"]
        given = replace(given, doc=pieces[given.id.removeprefix(PIECE)]["doc"])
        if given.kind == LINK:
            given = replace(given, about=pieces[given.option]["doc"])
    label = next((o["label"] for o in question.get("options", ()) if o["key"] == given.option), "")
    said = label if given.kind == OPTION else SAID[given.kind]
    # What may be accepted or reworked says which version stays, as its buttons do.
    decided = {one["id"] for one in drawn.get("sights", ()) if one.get("stands") != "to-read"}
    if given.id in decided:
        said = CHOSE.get(given.kind, said)
    if given.kind == LINK:
        said = f"{said} {given.option}"
    if given.id.startswith(SIGHT) and given.kind not in AFTER:
        sight = next(one for one in drawn["sights"] if one["id"] == given.id)
        parts = sight.get("parts", ())
        own = decidable(parts, sight.get("compared", ()))
        given = replace(given, about=_marked(given.option, parts, own))
        if own and given.option:
            said = _summed(given.option, parts, own, sight.get("stands", ""))
    card, shows = question.get("card", ""), question.get("shows", "")
    return replace(given, short=question.get("short") or titles.get(given.id, ""), said=said, card=card, shows=shows)


MARK_RE = re.compile(r"([1-9]\d*)([+-])")  # one mark of a part: its number, accepted or to be reworked
MARKS = (("+", "Accept"), ("-", "Rework"))


def _parts(drawn: dict[str, Any], number: str) -> Sequence[str]:
    return next((sight.get("parts", ()) for sight in drawn.get("sights", ()) if sight["id"] == number), ())


def _marks_of(option: str) -> dict[int, str]:
    return {int(m[1]): m[2] for one in option.split(",") if (m := MARK_RE.fullmatch(one))}


def _marked(option: str, parts: Sequence[str], own: set[int]) -> str:
    """The marks in words: a line for those accepted, one for those to rework and one for those left alone."""
    marks = _marks_of(option)
    lines = [(word, [parts[n - 1] for n, found in marks.items() if found == mark]) for mark, word in MARKS]
    lines.append(("Not marked", [parts[n - 1] for n in sorted(own - marks.keys())] if marks else []))
    return "\n".join(f"{word}: {', '.join(names)}" for word, names in lines if names)


def _summed(option: str, parts: Sequence[str], own: set[int], stands: str) -> str:
    """What was done to each piece, as the line on top of the page said it when it was sent."""
    marks = _marks_of(option)
    left = "stays" if stands in ("in-use", "not-yet") else "not marked"
    words = {"+": "accept", "-": "rework", "": left}
    return ", ".join(f"{parts[n - 1]} {words[marks.get(n, '')]}" for n in sorted(own | marks.keys()))


def _check_sight(given: Given, drawn: dict[str, Any]) -> None:
    if given.id not in {sight["id"] for sight in drawn.get("sights", ())}:
        raise decisions.DecisionError(f"there is nothing to see called {given.id}")
    count = len(_parts(drawn, given.id))
    for one in filter(None, given.option.split(",")):
        if not (found := MARK_RE.fullmatch(one)) or int(found[1]) > count:
            raise decisions.DecisionError(f"{given.id} has no part to mark as {one!r}")
    said = given.words.strip() or given.option
    if given.kind not in (FINE, WRONG, WORDS) or (given.kind != FINE and not said):
        raise decisions.DecisionError("a thing to see is fine, wrong with words that say what, or answered in words")


def _check_piece(given: Given, drawn: dict[str, Any]) -> None:
    if given.id.removeprefix(PIECE) not in drawn.get("reading", {}):
        raise decisions.DecisionError(f"there is no piece called {given.id}")
    if given.kind == LINK and drawn["reading"][given.id.removeprefix(PIECE)].get("is_note"):
        raise decisions.DecisionError("a note names what it links to: ask for the link in words")
    if given.kind == LINK:
        if given.option == given.id.removeprefix(PIECE) or given.option not in drawn.get("reading", {}):
            raise decisions.DecisionError(f"{given.id} cannot be linked to reading {given.option!r}")
    elif given.kind not in (WORDS, MORE, *AFTER) or (given.kind != MORE and not given.words.strip()):
        raise decisions.DecisionError("on a piece one says a word, asks to be told more, or links it")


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
    draw_places(args.path)
    desk_listen.ensure(only, at)
    address = f"http://127.0.0.1:{at}/{project.home.name}/{f'#q{args.id}' if args.id else ''}"
    print(address)
    if not args.no_browser:
        webbrowser.open(address)
    return 0


def _check_waited_for(numbers: Sequence[str], refused: Mapping[str, Sequence[str]], there: set[str]) -> None:
    for number in numbers:
        if number in refused:
            raise decisions.DecisionError(f"{number} cannot be shown to anybody: {'; '.join(refused[number])}")
        if number not in there:
            raise decisions.DecisionError(f"{number} is no open question here")


def cmd_wait(args: argparse.Namespace) -> int:
    """Until the person answers. Without numbers: anything that no other session waits for by number."""
    project, _, desk, _ = look(args.path)
    store = Store(project.home)
    began = f"{time.time_ns()}"
    reasons = {refused.question.id: refused.why for refused in desk.refused}
    on_desk = {question.id for question in (*desk.shown, *desk.later)} | {sight.id for sight in store.sights()}
    who = args.who or ""
    on_desk |= {f"{PIECE}{n}" for n in read_json(project.home / "screens.json").get("reading", {})}

    def waiting_news() -> list[Given]:
        found = _news(store, args.ids, who, project.repo)
        # On a piece or a shown thing every send counts, not only the newest.
        every = (PIECE, SIGHT)
        return [one for new in found for one in (store.all_given(new.id) if new.id.startswith(every) else [new])]

    _check_waited_for(args.ids, reasons, on_desk | set(store.untaken()))
    for question in desk.later:
        if question.id in args.ids and question.record.front.get("put-off") == ANSWERED:
            print(f"{question.id} is not asked now: {ANSWERED} ({question.record.path})", file=sys.stderr)
    until = time.monotonic() + args.seconds if args.seconds else math.inf
    updated = _watch_the_code()
    with store.waiting(args.ids, args.who or "") as sign:
        while time.monotonic() < until:
            if news := waiting_news():
                time.sleep(args.gather)  # what the person sends with it comes along
                _tell(waiting_news() or news, args.json)
                return 0
            if gone := [n for n in args.ids if (t := store.taken(n)) and t.key > began]:
                print(f"{', '.join(gone)}: answered, and another session has taken it: read the record")
                return 0
            if updated():
                print("Crowley was updated while this waited: start the same wait again", file=sys.stderr)
                return LOOK_AGAIN
            time.sleep(args.every)
            sign.touch()
    print("nobody answered in that time", file=sys.stderr)
    return LOOK_AGAIN


CODE_LOOK = 10.0  # seconds between two looks at whether the installed code is still the one that runs


def _code() -> str:
    """A mark of the code on the disk, "" while an update is replacing it."""
    import desk_listen  # noqa: PLC0415 - it imports this module, so not at the top

    try:
        return desk_listen.who("")
    except OSError:
        return ""


def _watch_the_code() -> Callable[[], bool]:
    """Says whether the installed code has changed since now; it looks every CODE_LOOK seconds."""
    code, looked = _code(), time.monotonic()

    def updated() -> bool:
        nonlocal looked
        if time.monotonic() - looked < CODE_LOOK:
            return False
        looked = time.monotonic()
        return _code() not in (code, "")

    return updated


# How long what is sent on a piece waits for the session that wrote it, while that one is at work and not waiting.
WRITERS_TIME = 600.0


def _news(store: Store, numbers: Sequence[str], who: str = "", repo: Path | None = None) -> list[Given]:
    """What this session is to hear: the numbers it names, else all that nobody names; what is sent on a piece
    goes to the session that wrote it, and to anybody once that one is gone."""
    untaken = store.untaken()
    if not untaken:
        return []
    claimed = store.waited_for()
    writers: dict[str, str] = {}
    if repo and any(number.startswith(PIECE) for number in untaken):
        pieces = desk_reading.load(reading_folders(repo))
        writers = {f"{PIECE}{one.number}": one.front.get("asked-by", "") for one in pieces}
    listening = {str(waiter.get("who")) for waiter in store.waiters()}
    jobs: dict[str, desk_news.Job] = {}

    def mine(number: str, given: Given) -> bool:
        if number in numbers:
            return True
        writer = writers.get(number, "")
        if writer and writer == who:
            return number not in claimed
        if numbers or number in claimed or writer in listening - {""}:
            return False
        if not writer:
            return True
        jobs.update(jobs or desk_news.jobs())
        at_work = writer in jobs and not jobs[writer].closed
        return not at_work or time.time() - desk_news.moment(given.at) > WRITERS_TIME

    return [given for number, given in untaken.items() if mine(number, given)]


SAID = {
    NONE: "none of these",
    LATER: "not now",
    MORE: "show me more",
    WORDS: "in their own words",
    LINK: "link to reading",
    REPLY: "answers your question",
    CORRECTION: "corrects what you understood",
    FINE: "looked at it: fine",
    WRONG: "looked at it: something is wrong",
    REOPEN: "wants this plan reopened",
}


def _tell(news: Sequence[Given], as_data: bool) -> None:
    if as_data:
        print(json.dumps({"by": "user", "answers": [asdict(given) for given in news]}, ensure_ascii=False, indent=1))
        return
    for given in news:
        said = f"option {given.option}" if given.kind == OPTION else SAID[given.kind]
        said += f" {given.option}" if given.kind == LINK else ""
        about = f' "{given.about}"' if given.about and given.kind != LINK and not given.marks else ""
        print(f"THE USER on {given.id}: {said}{about}{f', because: {given.why}' if given.why else ''}")
        print("".join(f"  | {line}\n" for line in given.all_words.splitlines()), end="")
    print(
        "Now, for each: crowley.py take <number>."
        " With words, read them first: --understood says what you took them to mean."
    )
    if any(given.id.startswith(PIECE) for given in news):
        print(
            "On a note or a piece (r-<name>): do what they asked, in a note that has a `## In short` where it is"
            " more to read. Then crowley.py take r-<name>, which keeps their words, and only after it"
            " crowley.py say r-<name> --state done, which ends it."
        )


def cmd_take(args: argparse.Namespace) -> int:
    """Writes an answer into its record, in the checkout this session works in."""
    store = Store(project_of(args.path).home)
    given = store.untaken().get(args.id)
    if given is None:
        if done := store.taken(args.id):
            print(f"{args.id}: already taken, given {done.at}")
            return 0
        raise decisions.DecisionError(f"nobody has answered {args.id} yet")
    if args.new and not args.still_open:
        raise decisions.DecisionError("--new goes with --still-open: what is settled is not asked again")
    by_kind = ((SIGHT, _take_sight), (PIECE, _take_piece), (desk_done.ID, _take_reopen))
    if other := next((taken for prefix, taken in by_kind if args.id.startswith(prefix)), None):
        return other(store, given, args)
    at = decisions.place(args)
    ledger = decisions.load(at.folder, at.root)
    if args.id not in ledger.by_id:
        raise decisions.DecisionError(f"{args.id} is not in this checkout: take it where it was asked, or merge first")
    record = ledger.by_id[args.id]
    shown = on_the_page(at, args.id) or record
    here = shown.path is not None and record.path is not None and shown.path.samefile(record.path)
    given = _with_earlier_words(store, given)
    awaited, again = _unsettled(ledger, record, given, args)
    if not any(answer.given == given.key for answer in record.answers):
        keep_words = not given.words or not published(at.folder)
        _write(at, record, _with_answer(ledger, record, given, args, keep_words=keep_words), args.path)
    # Only now: until here the answer waits for whoever comes next.
    store.say(args.id, given.key, {"understood": _first_line(args.understood), "doing": RESTS if awaited else ""})
    if awaited:
        print(f"{args.id} is asked again once what it waits for is there, and then with --new: what has come")
    # Asked again at once is only what the page can see: in another checkout it waits for the merge.
    store.rest(given, "" if again and here else page_mark(shown), args.until or "")
    if again and not here:
        print(f"{args.id} comes back on the page when its changed record is in {shown.path}: merge it")
    store.finish(given)
    refresh_if_any(args.path)
    return 0


def _with_earlier_words(store: Store, given: Given) -> Given:
    """With what they wrote on it before this answer and no session has read: a "not now" with its reason,
    then a choice. Only the last answer goes into the record, and those words must not stay behind."""
    said = [one.words for one in store.all_given(given.id) if one.key < given.key and one.words]
    words = [*dict.fromkeys(one for one in said if one not in given.words), given.words]
    return replace(given, words="\n\n".join(filter(None, words)))


def _write(at: decisions.Place, record: decisions.Record, changed: decisions.Record, path: Path) -> None:
    if changed == record:
        return
    decisions.save(changed)
    written = decisions.load(at.folder, at.root).by_id[record.id]
    if written != changed:
        raise decisions.DecisionError(f"{written.path} does not hold the answer; it still waits to be taken")
    how = f"plans.py commit {written.path} -m '<why>'" if decisions.store_at(path) else "commit it with your work"
    print(f"written: {written.path}\n{how}")


# What the person reads about it until the session says more.
RESTS = "You are not asked this again until what it waits for is there."

NOT_MENDED = (
    "<number> is not settled, so it is asked again as another question, or not at all. Either change what its card"
    ' says (the advice, will, the words, options or context) and give --new "<one line: what is new>"; or first'
    ' say what it waits for, decisions.py set <number> --waiting-for "..." (or --put-off "..."); or end it,'
    ' decisions.py set <number> --withdrawn "<why>". Nothing is written yet'
)


def _unsettled(
    ledger: decisions.Ledger, record: decisions.Record, given: Given, args: argparse.Namespace
) -> tuple[bool, bool]:
    """Of an answer that settles nothing: whether its question waits for something, or is asked again. One that
    is neither mended nor any of these stays with whoever takes it."""
    if not args.still_open or given.kind == LATER or record.answers:
        return False, False
    awaited = _awaited(ledger, record)
    again = not awaited and record.own_state != decisions.WITHDRAWN
    if again and not (args.new and _mended(record, given, args.path)):
        _tell([given], as_data=False)
        raise decisions.DecisionError(NOT_MENDED.replace("<number>", record.id))
    return awaited, again


def _awaited(ledger: decisions.Ledger, record: decisions.Record) -> bool:
    """Whether the record says what has to happen, or which day has to come, before it is asked."""
    if record.front.get("waiting-for"):
        return True
    until = record.front.get("put-off", "")
    return not until.startswith(decisions.UNCHANGED) and decisions.is_put_off(ledger, record, plans.today())


def _mended(record: decisions.Record, given: Given, path: Path) -> bool:
    """Whether the card is another one than they answered: the record here, or the pictures the page shows."""
    if not given.card or card_mark(record) != given.card:  # an answer from before this was kept says nothing
        return True
    look(path)
    drawn = read_json(project_of(path).home / "screens.json").get("questions", {})
    return drawn.get(record.id, {}).get("shows", given.shows) != given.shows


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
    # Own words may settle it where no option fits; a request for more, or a bare "wrong", never does.
    settles = given.kind != MORE and (given.kind != NONE or bool(words))
    if not settles and not args.still_open and not args.option:
        wants = "more to go on" if given.kind == MORE else f"none of the options ({given.why})"
        raise decisions.DecisionError(
            f"they want {wants}, which settles nothing: mend the question and give --still-open --new."
            " Nothing is written yet"
        )
    said = f'The user, {day_of(given.at)}: "{decisions.one_line(words)}"' if words and keep_words else ""
    if args.still_open:
        # --understood stays out: the context is read on the card, and what a session took them to mean
        # is kept with the desk's receipt.
        still = {key: value for key, value in record.front.items() if key != "new"}
        if still.get("put-off", "").startswith(decisions.UNCHANGED):
            del still["put-off"]
        if args.new:
            still["new"] = decisions.one_line(args.new)
        return replace(record, front=still, context=f"{record.context}\n\n{said}".strip())
    if not keep_words:
        print("the user's words stay out of the record: this repo is public, or nobody could say that it is not")
    wishes = "\n".join(point_line(decisions.one_line(wish)) for wish in args.point or ())
    effect = "\n\n".join(part for part in ((args.understood or "").strip(), wishes) if part)
    answer = decisions.Answer(
        day_of(given.at),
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
    """The thing stays on the desk, and it goes into git as a piece of reading, with all that was said."""
    waiting = [one for one in store.all_given(given.id) if one.key <= given.key]
    if any(one.kind == WRONG or one.all_words for one in waiting) and not args.understood:
        _tell(waiting, as_data=False)
        raise decisions.DecisionError("read it, then give --understood: what they say, and what you do about it")
    sight = next((one for one in store.sights() if one.id == args.id), None)
    if sight is None:
        raise decisions.DecisionError(f"there is nothing to see called {args.id}")
    store.keep_sight(replace(sight, piece=str(_keep_piece(store, sight, given, args))))
    store.say(args.id, given.key, {"understood": _first_line(args.understood)})
    store.finish(given)
    refresh_if_any(args.path)
    return 0


def _take_reopen(store: Store, given: Given, args: argparse.Namespace) -> int:
    """The plan is open again in the checkout this session works in."""
    folder = decisions.place(args).plans
    if folder is None:
        raise decisions.DecisionError(f"there are no plans here: take {args.id} where the plan is kept")
    file, status = desk_done.reopen(folder, given.about, plans.today())
    how = f"plans.py commit {file} -m '<why>'" if _in_store(file.parent) else "commit it with your work"
    print(f"reopened as {status}: {file}\n{how}")
    store.say(args.id, given.key, {"state": DONE_WITH, "doing": f"Reopened, as {status}."})
    store.finish(given)
    refresh_if_any(args.path)
    return 0


def _take_piece(store: Store, given: Given, args: argparse.Namespace) -> int:
    """What they say on a piece goes into its file, and the piece stays."""
    waiting = [one for one in store.all_given(given.id) if one.key <= given.key]
    if any(one.words for one in waiting) and not args.understood:
        _tell(waiting, as_data=False)
        raise decisions.DecisionError("read it, then give --understood: what it means for the work")
    number = args.id.removeprefix(PIECE)
    note = read_json(store.home / "screens.json").get("reading", {}).get(number, {})
    if note.get("is_note"):
        # Their words are for the session: a note is not written to by a press.
        _tell(waiting, as_data=False)
        print(f"note {note['name']}: {note['file']}")
        if Path(note["file"]).is_relative_to(desk_branch.cache_home()):
            print(
                f"that is a copy from the default branch: bring the checkout up to date, then edit {note['doc']} there"
            )
        store.say(args.id, given.key, {"understood": _first_line(args.understood)})
        store.finish(given)
        refresh_if_any(args.path)
        return 0
    file = _piece_file(args, number)
    private = _in_store(file.parent) or not published(file.parent)
    said = _said_on(store, given, args, words_stay=private)
    piece = desk_reading.add_said(desk_reading.read(file), said)
    for one in waiting:
        if one.kind == LINK:
            piece = _with_link(args, piece, one.option)
    desk_reading.save(piece)
    _tell(waiting, as_data=False)
    print(f"reading {number} written: {file}\n{_how_to_commit(file)}")
    if not private:
        print("the user's words stay out of the piece: this repo is public, or nobody could say that it is not")
    store.say(args.id, given.key, {"understood": _first_line(args.understood)})
    store.finish(given)
    refresh_if_any(args.path)
    return 0


def _piece_file(args: argparse.Namespace, number: str) -> Path:
    """The file of this checkout where it has one, so that what is added is committed with its work."""
    own = desk_reading.folder_of(decisions.place(args))
    folders = [own, *reading_folders(project_of(args.path).repo, to_read=False)]
    file = next((f / f"{number}.md" for f in folders if (f / f"{number}.md").is_file()), None)
    if file is None:
        raise decisions.DecisionError(f"there is no reading {number} here: take it where it was written, or merge")
    return file


def _with_link(
    args: argparse.Namespace, piece: desk_reading.Piece, to: str, *, answers: bool = False
) -> desk_reading.Piece:
    """The title goes beside the number only where the other piece lies in the same folder: what is kept apart in
    the store, out of a public repo, must not be named there."""
    target = _piece_file(args, to)
    assert piece.path is not None
    title = desk_reading.read(target).title if target.parent.name == piece.path.parent.name else ""
    return desk_reading.add_link(piece, to, title, answers=answers)


def cmd_link(args: argparse.Namespace) -> int:
    """One piece links to others; the other end shows it by itself."""
    file = _piece_file(args, args.number)
    piece = desk_reading.read(file)
    for to in args.to:
        piece = _with_link(args, piece, to)
    desk_reading.save(piece)
    refresh_if_any(args.path)
    print(f"reading {args.number} written: {file}\n{_how_to_commit(file)}")
    return 0


def _how_to_commit(file: Path) -> str:
    return f"plans.py commit {file} -m '<why>'" if _in_store(file.parent) else "commit it with your work"


def _where_pieces_go(args: argparse.Namespace, at: decisions.Place, *, secret: bool) -> tuple[Path, bool]:
    """The folder for a new piece, and whether it may hold what is not for everybody."""
    folder = desk_reading.folder_of(at)
    if decisions.store_at(args.path) or not published(at.folder):
        return folder, True
    apart = desk_reading.store_folder(args.path) if secret else None
    return (apart, True) if apart else (folder, False)


def _keep_piece(store: Store, sight: Sight, given: Given, args: argparse.Namespace) -> Path:
    """Writes what was shown and what was said on it where it lasts, and gives the file."""
    at = decisions.place(args)
    project = project_of(args.path)
    folder, private = _where_pieces_go(args, at, secret=True)
    said = _said_on(store, given, args, words_stay=private)
    before = Path(sight.piece)
    if sight.piece and before.parent == folder and before.is_file():
        piece = desk_reading.add_said(desk_reading.read(before), said)
    else:
        number = desk_reading.next_number(folder, [desk_reading.folder_of(at)])
        front = {
            "day": day_of(sight.at),
            "labels": ", ".join(filter(None, [sight.topic])),
            "asked-by": sight.by,
            "shown": sight.id,
        }
        pictures = [
            (_picture_name(sight, i), keep_picture(pictures_of(project.repo), Path(file)))
            for i, file in enumerate(sight.files, 1)
            if Path(file).is_file()
        ]
        piece = desk_reading.Piece(
            number,
            decisions.one_line(sight.title),
            folder / f"{number}.md",
            front,
            sight.note.strip() if private else "",
            tuple(pictures),
            tuple(said),
            sight.text if private else "",
        )
    desk_reading.save(piece)
    print(f"reading {piece.number} written: {piece.path}\n{_how_to_commit(folder / f'{piece.number}.md')}")
    if not private:
        print("this repo is published and there is no plans store: the text and the person's words are not in it")
    return folder / f"{piece.number}.md"


def _picture_name(sight: Sight, number: int) -> str:
    """What a record calls one file of a shown thing: its part's name, and that an old version is one."""
    name = sight.parts[number - 1] if sight.parts else sight.title
    if number in sight.compared and not BEFORE_RE.search(name):
        name = f"{name}, before"
    return desk_reading.picture_name(decisions.one_line(name))


def _in_store(folder: Path) -> bool:
    return desk_reading.STORE_AREA in folder.parts or plans.UNSCOPED_DIR in folder.parts


def _said_on(store: Store, given: Given, args: argparse.Namespace, *, words_stay: bool) -> list[desk_reading.Said]:
    """Every word they have given on it that no file has, not only the last: a second press must not lose the first."""
    waiting = [one for one in store.all_given(given.id) if one.key <= given.key]
    return [
        desk_reading.Said(
            day_of(one.at),
            SAID[one.kind],
            decisions.spoken(one.all_words) if words_stay else "",
            (args.understood or "").strip() if one.key == given.key else "",
            one.key,
        )
        for one in waiting
    ]


def _spoken_of(store: Store, number: str) -> Given | None:
    """The answer that a session speaks of. On a piece the one it has read: what they sent since still waits."""
    waits, read = store.untaken().get(number), store.taken(number)
    return read or waits if number.startswith(PIECE) else waits or read


def _faults_in_saying(store: Store, args: argparse.Namespace, texts: Sequence[tuple[str, str]]) -> list[str]:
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
    # Done ends only what was taken: words that still wait would be handed over by the next `wait`, again.
    if args.state == "done" and not store.taken(args.id):
        faults.append(f"nobody has taken their words on {args.id}: crowley.py take {args.id} first, then say done")
    return faults


def cmd_say(args: argparse.Namespace) -> int:
    """What became of an answer. The person reads it, so it is held short."""
    store = Store(project_of(args.path).home)
    given = _spoken_of(store, args.id)
    if given is None:
        raise decisions.DecisionError(f"nobody has answered {args.id} yet")
    texts = [(name, getattr(args, name) or "") for name in ("understood", "doing", "ask", "explain")]
    texts += [("choice", choice) for choice in args.choice or ()]
    if faults := _faults_in_saying(store, args, texts):
        raise decisions.DecisionError("; ".join(faults))
    if args.point:
        _end_point(args)
    state = args.state or ("doing" if args.doing else None)
    changes: dict[str, Any] = {**dict(texts[:4]), "state": state, "choices": tuple(args.choice or ())}
    if args.show:
        changes["show"] = store.keep_file(f"{args.id}-shown", _file(args.show))
    if any(changes.values()):
        store.say(args.id, given.key, changes)
    if state == "done":
        _finish(store, args.id)
    refresh_if_any(args.path)
    return 0


def _finish(store: Store, number: str) -> None:
    """On a piece, what a session has read of their words is done."""
    if number.startswith(PIECE) and (taken := store.taken(number)):
        store.finish_prompts(taken.doc, taken.key)


def cmd_loose(args: argparse.Namespace) -> int:
    """For whoever drives the work: what a session took and left without a word of how it went."""
    import desk_listen  # noqa: PLC0415 - it imports this module, so not at the top

    homes = [file.parent for file in sorted(desks_home().glob("*/desk.json"))] if args.all else [_own_home(args.path)]
    known, found = desk_news.jobs(), []
    for home in homes:
        drawn = read_json(home / "screens.json")
        records = drawn.get("answered", {})
        for entry in desk_listen.after(Store(home), time.time(), records, known):
            if entry["state"] == desk_listen.LOOSE:
                receipt = Store(home).receipt(str(entry["id"]))
                asker = records.get(entry["id"], {}).get("asked_by", "")
                had = known.get(receipt.by) if receipt else None
                one = {"repo": drawn["repo"], "id": entry["id"], "short": entry["short"], "asked_by": asker}
                found.append({**one, "taken_by": had.name if had else ""})
    if args.json:
        print(json.dumps(found, ensure_ascii=False, indent=1))
        return 0
    for one in found:
        print(f"{one['id']:<5} {one['short']}  ({one['taken_by'] or one['asked_by']}, {one['repo']})")
    if found:
        print("Look at the work, then: crowley.py say <number> --state done, or --doing what is still to come.")
    else:
        print("nothing is loose")
    return 0


def _own_home(path: Path) -> Path:
    refresh(path)
    return project_of(path).home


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
    if not (args.file or args.text):
        raise decisions.DecisionError("nothing to look at: --file for a picture, --text for a Markdown file")
    try:
        text = args.text.read_text(encoding="utf-8").strip() if args.text else ""
    except (OSError, UnicodeDecodeError) as error:
        raise decisions.DecisionError(f"{args.text} cannot be read: {error}") from error
    if args.text and not text:
        raise decisions.DecisionError(f"{args.text} is empty")
    if args.to_read and args.part:
        raise decisions.DecisionError(
            "what they are to like or not is no reading: give --in-use or --not-in-use, or ask a question"
        )
    parts = [decisions.one_line(name) for name, _ in args.part or ()]
    if parts and (len(parts) != len(args.file) or not all(parts)):
        raise decisions.DecisionError("--part and --before name each --file, in the same order, or are left out")
    compared = [number for number, (_, before) in enumerate(args.part or (), 1) if before]
    stands, where = _standing(args)
    store = Store(project_of(args.path).home)
    files = [_file(name) for name in args.file]
    sight = store.add_sight(
        args.title, files, args.note or "", args.topic or "", args.who or "", text, parts, stands, where, compared
    )
    refresh(args.path)
    print(f"{sight.id}: on the page; crowley.py wait {sight.id} tells you what they say")
    return 0


ASK_INSTEAD = (
    "Where it waits for their yes before it is used, that is a question and no shown thing:"
    ' decisions.py new ... --choice "..."'
)
# Words that make "what would put it there" the person's own leave.
LEAVE_RE = re.compile(r"\b(yes|ok|okay|approv\w*|your (word|go-ahead|say))\b", re.IGNORECASE)


def _standing(args: argparse.Namespace) -> tuple[str, str]:
    """Where the thing is, from the one of the three flags that was given: its state, and the words with it."""
    given = [
        (state, value)
        for state, value in (("in-use", args.in_use), ("not-yet", args.not_in_use), ("to-read", args.to_read or None))
        if value is not None
    ]
    if len(given) != 1:
        raise decisions.DecisionError(
            "say where it stands, with one of: --in-use WHERE (in the game, the repo, the setup),"
            f' --not-in-use "what puts it there", --to-read. {ASK_INSTEAD}'
        )
    state, value = given[0]
    if state == "to-read":
        return state, ""
    where = decisions.one_line(value)
    if not where or words(where) > MOST_SAID["where"]:
        flag = "--in-use" if state == "in-use" else "--not-in-use"
        raise decisions.DecisionError(f"{flag} takes from 1 to {MOST_SAID['where']} words")
    if state == "not-yet" and LEAVE_RE.search(where):
        raise decisions.DecisionError(ASK_INSTEAD)
    return state, where


def cmd_stands(args: argparse.Namespace) -> int:
    """Sets where a thing stands that is on the desk already. Nothing else of it changes, read or unread."""
    home = _home(args)
    store = Store(home)
    sight = next((one for one in store.sights() if one.id == args.id), None)
    if sight is None:
        raise decisions.DecisionError(f"there is nothing shown called {args.id}")
    stands, where = _standing(args)
    store.keep_sight(replace(sight, stands=stands, where=where))
    drawn = read_json(home / "screens.json")
    if "sights" in drawn:
        for one in drawn["sights"]:
            if one["id"] == args.id:
                one.update(stands=stands, where=where)
        publish(home, drawn)
    print(f"{args.id}: {STANDS[stands].state.format(where=where.rstrip('. '))}")
    return 0


def cmd_unshow(args: argparse.Namespace) -> int:
    """Takes a shown thing off the page, for one that is asked another way now or no longer true."""
    home = _home(args)
    store = Store(home)
    if not (args.id.startswith(SIGHT) and ID_RE.match(args.id)):
        raise decisions.DecisionError(f"{args.id} is no shown thing: its number begins with {SIGHT}")
    if store.all_given(args.id):
        raise decisions.DecisionError(f"they have said something on {args.id}: crowley.py take {args.id} first")
    typed = store.read_draft(args.id).get("words")
    if not store.unshow(args.id):
        raise decisions.DecisionError(f"there is nothing shown called {args.id}")
    drawn = read_json(home / "screens.json")
    if "sights" in drawn:
        drawn["sights"] = [sight for sight in drawn["sights"] if sight["id"] != args.id]
        publish(home, drawn)
    print(f"{args.id}: off the page")
    if typed:
        print(f"they had typed something and not sent it, kept in {home / 'drafts' / f'{args.id}.json'}")
    return 0


def cmd_reading(args: argparse.Namespace) -> int:
    """No study is written as a piece any more: a note is what is read."""
    raise decisions.DecisionError(
        "write a note: a Markdown file with a `## In short` section in the project's docs/, or in a listed place."
        " Crowley lists it under Reading by itself (references/questions-on-screen.md)"
    )


def cmd_readings(args: argparse.Namespace) -> int:
    """The notes and pieces of this project, or those that hold every word given."""
    wanted = [word.casefold() for word in args.words]
    project = project_of(args.path)
    look(project.repo)
    for number, piece in read_json(project.home / "screens.json").get("reading", {}).items():
        name = piece["name"] if piece.get("is_note") else f"reading {number}"
        said = [name, *piece.get("aliases", ()), piece["title"], piece["note"], piece["text"], *piece["labels"]]
        said += [piece["day"], piece["asked_by"], *(one["words"] for one in piece["in_file"])]
        text = " ".join(said).casefold()
        if all(word in text for word in wanted):
            print(f"{name:<12} {piece['day']:<11} {piece['title']}  ({piece['file']})")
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
    pieces = desk_reading.load(reading_folders(project.repo))
    read = {name.removeprefix(KEPT) for piece in pieces for _, name in piece.pictures}
    going = [folder / name for name in sorted(not_chosen(ledger, plans.today()) - read) if (folder / name).is_file()]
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
    long = [
        f"reading {piece.number}: {why}"
        for piece in desk_reading.load([desk_reading.folder_of(at)])
        for why in desk_reading.faults(piece)
    ]
    desk = replace(desk, faults=(*desk.faults, *long))
    print(json.dumps(as_json(desk), ensure_ascii=False, indent=1) if args.json else "\n".join(_told(desk)))
    # A record mended by hand is on the page as soon as it was looked over; a failure to do that is said.
    refresh_if_any(args.path)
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


def _add_stands(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--in-use", metavar="WHERE", help='it is in use already, e.g. "in the game"')
    parser.add_argument(
        "--not-in-use", metavar="WHAT", help='made, not in use yet: what puts it there, e.g. "the next release"'
    )
    parser.add_argument("--to-read", action="store_true", help="only to read, nothing to judge: it goes to Reading")


def _add_session_commands(commands: Any) -> None:
    def add(name: str, summary: str, run: Callable[[argparse.Namespace], int]) -> argparse.ArgumentParser:
        parser = cast(
            "argparse.ArgumentParser", commands.add_parser(name, help=summary, description=summary, allow_abbrev=False)
        )
        parser.add_argument("--path", type=Path, default=Path.cwd(), help="the checkout (default: here)")
        parser.set_defaults(func=run)
        return parser

    page = add("open", "open the page on which the person answers", cmd_open)
    page.epilog = (
        "To check the page yourself, use a headless browser, or put ?look before the # in any other: "
        "a piece that you open is then not counted as started by the person."
    )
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
        help="it settles nothing: the question stays open; mend its card and give --new, or say what it waits for",
    )
    take.add_argument(
        "--new", metavar="LINE", help="with --still-open: what is new, shown on top when it is asked again"
    )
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

    loose = add("loose", "answers whose session has ended without saying how it went", cmd_loose)
    loose.add_argument("--all", action="store_true", help="of every project that has a desk on this computer")
    loose.add_argument("--json", action="store_true")

    coming = add("next", "what the person will be asked next, shown for a day where nothing waits", cmd_next)
    coming.add_argument("text", help='in a few words; "" takes it away')

    show = add("show", "put a finished thing on the desk, to look at when the person likes", cmd_show)
    show.description = (
        "For what needs no answer. Say where it stands: --in-use, --not-in-use or --to-read; the card says it, and"
        " what silence and each button do. Under it the person has a text box and two buttons: Accept and Rework, or"
        " on --to-read Fine and Wrong. Accept and Fine reach you as fine, Rework and Wrong as wrong. Where you want"
        " to know which one, or want to be told anything, ask a question with its choices instead"
        " (decisions.py new ... --choice). Several different things get an Accept and a Rework each from --part, and"
        " one Send; an old version that is there to compare with is named by --before, and gets neither."
        f" {ASK_INSTEAD}"
    )
    _add_stands(show)
    show.add_argument("title")
    show.add_argument("--file", action="append", default=[], help="a picture; several times")
    show.add_argument("--text", type=Path, metavar="FILE", help="a Markdown file to read there, beside or without one")
    show.add_argument("--note", help="what to know about it")
    part = (
        "a name for one --file, in their order; each gets an Accept and a Rework of its own, where two or more"
        " have them. --part and --before name all the files or none"
    )
    show.add_argument("--part", action="append", type=lambda name: (name, False), metavar="NAME", help=part)
    before = (
        "as --part, for a file that is only there to compare with, such as the old version: no Accept and no Rework"
    )
    show.add_argument(
        "--before", action="append", dest="part", type=lambda name: (name, True), metavar="NAME", help=before
    )
    show.add_argument("--topic")
    show.add_argument("--who", help="the name of this session")

    stands = add("stands", "say where a shown thing stands, for one that is on the desk already", cmd_stands)
    stands.add_argument("id", metavar="number")
    stands.add_argument("--desk", metavar="NAME", help="the desk's folder name, instead of --path")
    _add_stands(stands)

    unshow = add("unshow", "take a shown thing off the page; what was said on it is kept", cmd_unshow)
    unshow.add_argument("id", metavar="number")
    unshow.add_argument("--desk", metavar="NAME", help="the desk's folder name, instead of --path")

    old = add("reading", "gone: write a note with a `## In short` section", cmd_reading)
    old.add_argument("anything", nargs=argparse.REMAINDER, help=argparse.SUPPRESS)

    link = add("link", "link a piece to others, in its file", cmd_link)
    link.add_argument("number")
    link.add_argument("to", nargs="+", metavar="other")
    link.set_defaults(dir=None)

    pieces = add("readings", "the notes and pieces of this project, or those that hold the words", cmd_readings)
    pieces.add_argument("words", nargs="*", metavar="word")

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
