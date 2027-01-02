#!/usr/bin/env python3
"""The listener behind the desk's pages: this computer only, and it ends by itself.

`crowley.py open` starts it when somebody wants to decide. It draws the pages from each desk's
`screens.json`, keeps what is answered through `desk.keep_answer`, and says what became of it. A project
under a client's root gets a listener of its own on a port of its own, and is on no list.

    desk_listen.py [--only <desk folder>] [--port N]

It gives out its pages, its script and style, and pictures that `screens.json`, a receipt or a thing to
see names. Nothing else: no address leads to a path.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import http.client
import http.server
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict
from http import HTTPStatus
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, unquote, urlsplit

import decisions
import desk
import desk_ground
import desk_news
import desk_notes
import desk_page
import desk_screens
from desk_state import (
    AFTER,
    DONE_WITH,
    ID_RE,
    LATER,
    PIECE,
    REOPEN,
    Given,
    Receipt,
    StateError,
    Store,
    desks_home,
    in_a_worktree,
    read_json,
    write_json,
)

import plans

HERE = Path(__file__).resolve().parent
PORT = 8790
PORTS_OF_ITS_OWN = 8800  # and the 900 after it, for a project that stands alone
PORTS_OF_A_WORKTREE = 9700  # and the 900 after it, for code that runs from a linked worktree
MOST = 1_000_000  # bytes in one request; real ones are a few thousand
IDLE = 4 * 3600.0  # seconds without a page or a waiting session, after which it ends
FRESH = 30.0  # seconds between two looks at the records while a page is open
DAY = 24 * 3600.0
ARCHIVE = 30 * DAY  # how long what is done can be looked up on the page
# Of `subprocess`, which has them on Windows alone.
NEW_GROUP, NO_WINDOW, OUT_OF_JOB = 0x00000200, 0x08000000, 0x01000000
POLICY = (
    "default-src 'none'; img-src 'self'; media-src 'self'; font-src 'self'; script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
PICTURES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}
NO_MORE: Mapping[str, str] = {}
NO_JOBS: Mapping[str, desk_news.Job] = {}
LOOK_AT_SELF = 3.0  # seconds between two looks at its own files
LOOSE = "loose"  # taken by a session that has ended without a word of how it went
OWN_FILES = {
    "/desk_logic.js": "text/javascript",
    "/desk.js": "text/javascript",
    "/desk.css": "text/css",
    "/fonts/atkinson-hyperlegible-next.ttf": "font/ttf",
    "/fonts/geist.ttf": "font/ttf",
}


def port_for(only: str) -> int:
    """`PLAN_CONVEYOR_DESK_PORT` moves a trial or a test off the person's own listener. Code in a worktree is a
    trial by itself: it gets a port of its own, and the shared page goes on with the code it had."""
    if given := os.environ.get("PLAN_CONVEYOR_DESK_PORT"):
        return int(given)
    if in_a_worktree(HERE):
        return PORTS_OF_A_WORKTREE + int(hashlib.sha256(f"{HERE}|{only}".encode()).hexdigest()[:6], 16) % 900
    return PORTS_OF_ITS_OWN + int(only.rsplit("-", 1)[1], 16) % 900 if only else PORT


def who(only: str) -> str:
    """This code for these desks: a listener of older code is replaced."""
    code = hashlib.sha256()
    for name in (
        "desk_listen.py",
        "desk_branch.py",
        "desk_done.py",
        "desk_page.py",
        "desk_news.py",
        "desk_reading.py",
        "desk_notes.py",
        "desk_words.py",
        "desk_voice.py",
        "desk_state.py",
        "desk_ground.py",
        "desk_questions.py",
        "desk_screens.py",
        "desk.py",
        "decisions.py",
        "plans.py",
        "desk.js",
        "desk_logic.js",
        "desk.css",
    ):
        code.update((HERE / name).read_bytes())
    code.update(f"{only}|{desks_home()}".encode())
    return code.hexdigest()[:12]


def _stop_file(at: int) -> Path:
    return desks_home() / f"stop-{at}"


# ---------------------------------------------------------------- what became of the answers


def _standing(state: str, receipt: Receipt, record: dict[str, Any], jobs: Mapping[str, desk_news.Job]) -> str:
    """What is said of an answer that a session took, against what the records know. A session that has ended
    says nothing any more; what it leaves is loose, and never called done by a guess. Whoever spoke of the answer
    last has it, and the one that asked where nobody can say who that was."""
    if state not in ("read", "doing"):
        return state
    if record.get("carried"):
        return DONE_WITH
    has_it = jobs.get(receipt.by or str(record.get("asked_by")))
    return LOOSE if has_it and has_it.closed > desk_news.moment(receipt.at) else state


def after(
    store: Store, now: float, records: Mapping[str, Any] = NO_MORE, jobs: Mapping[str, desk_news.Job] = NO_JOBS
) -> list[dict[str, object]]:
    """One entry for each question answered: still on its way, or done not too long ago. `records` is what
    `screens.json` says of the answered ones, `jobs` how the sessions stand."""
    untaken = store.untaken()
    said: dict[str, list[Given]] = {}
    for given in store.since(now - ARCHIVE):
        said.setdefault(given.id, []).append(given)
    out: list[dict[str, object]] = []
    for number, answers in said.items():
        last, receipt = answers[-1], store.receipt(number)
        if last.kind == LATER:
            continue
        heard = receipt is not None and receipt.of == last.key and number not in untaken
        state = receipt.state if receipt and heard else "sent"
        if receipt and heard:
            state = "question" if receipt.ask else _standing(state, receipt, records.get(number, {}), jobs)
        words = [given.all_words for given in answers if given.all_words]
        out.append(
            {
                "id": number,
                "short": next((given.short for given in reversed(answers) if given.short), ""),
                "chose": next((given.you_said for given in reversed(answers) if given.kind not in AFTER), ""),
                "words": "\n\n".join(words),
                "state": state,
                "heard": heard,
                "reply": {**asdict(receipt), "show": bool(receipt.show)} if receipt else None,
            }
        )
    return out


def _stopped(drawn: Mapping[str, Any], store: Store, jobs: Mapping[str, desk_news.Job]) -> list[str]:
    """The questions that hold work in hand up: their sender says what, and the session that asked has not
    ended, or another one waits for the answer now."""
    waited = store.waited_for()
    return [
        number
        for number, question in drawn.get("questions", {}).items()
        if question.get("holds_up")
        and (number in waited or not ((job := jobs.get(question["asked_by"])) and job.closed))
    ]


def _finished(drawn: Mapping[str, Any], store: Store) -> list[dict[str, str]]:
    """The finished plans of a desk, each with what the person has asked of it: "sent", "done" or ""."""
    untaken = store.untaken()
    return [
        {**line, "asked": "sent" if line["id"] in untaken else "done" if store.taken(line["id"]) else ""}
        for line in drawn.get("finished", ())
    ]


def _accepted_file() -> Path:
    return desks_home() / "accepted.json"


def _to_accept(lines: list[dict[str, Any]]) -> dict[str, Any] | None:
    """One card for all of them, however many. `new`: how many they have not accepted."""
    if not lines:
        return None
    accepted = set(read_json(_accepted_file()).get("ids", ()))
    lines = sorted(lines, key=lambda line: str(line["day"]), reverse=True)
    lines = [{**line, "new": line["id"] not in accepted and not line["asked"]} for line in lines]
    return {"lines": lines, "new": sum(line["new"] for line in lines)}


def _accept(ids: list[object]) -> None:
    """Those that the person saw; one that arrived meanwhile is not among them."""
    kept = read_json(_accepted_file()).get("ids", [])
    write_json(_accepted_file(), {"ids": list(dict.fromkeys((*kept, *(str(one) for one in ids))))[-2000:]})


def _drafts(home: Path) -> dict[str, dict[str, Any]]:
    found = {path.stem: read_json(path) for path in (home / "drafts").glob("*.json")}
    return {number: draft for number, draft in found.items() if draft}


class Listener(http.server.ThreadingHTTPServer):
    # On Windows this would let a second listener take the same port without an error. Elsewhere it only means that
    # a port can be taken again at once, which the one that starts in the place of an older one needs.
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True
    request_queue_size = 128  # a question with many pictures asks for all of them at once; 5 turned some away

    def __init__(self, only: str = "", at: int = PORT, idle: float = IDLE) -> None:
        self.only, self.idle = only, idle
        self.of_a_worktree = in_a_worktree(HERE)  # asked now: once it is removed nothing says what it was
        self.who = self.on_disk = who(only)
        self.self_looked = time.time()
        self.outdated = False  # it ended for newer code, which `main` starts in its place
        self.asked = time.time()
        self.looked: dict[str, float] = {}
        self.waited: dict[str, float] = {}  # when a session last waited, by desk
        self.looking: list[threading.Thread] = []
        self.writing = threading.Lock()
        self.reading = threading.Lock()
        self.known_jobs: tuple[float, dict[str, desk_news.Job]] = (0.0, {})
        self.news: tuple[float, dict[str, Any]] = (0.0, {})  # when it was read, and what there is to tell
        super().__init__(("127.0.0.1", at), Handler)

    @property
    def address(self) -> str:
        return f"127.0.0.1:{self.server_address[1]}"

    def desks(self) -> dict[str, Path]:
        """The desks this one serves, by folder. A project of a client's is served alone or not at all."""
        found = {file.parent.name: file.parent for file in desks_home().glob("*/desk.json")}
        if self.only:
            return {self.only: found[self.only]} if self.only in found else {}
        return {name: home for name, home in found.items() if read_json(home / "desk.json").get("private") is False}

    def look_again(self, name: str, home: Path) -> None:
        """Reads the records anew, beside the page, when that was not done just now."""
        with self.writing:
            if time.time() - self.looked.get(name, 0.0) < FRESH:
                return
            self.looked[name] = time.time()
        repo = Path(str(read_json(home / "desk.json").get("repo")))

        def look() -> None:
            # In a process of its own, and one desk after the other: reading some hundred records in here
            # made every answer wait for seconds. One that fails is read again at the next look.
            command = [sys.executable, str(HERE / "crowley.py"), "subjects", "--path", str(repo)]
            quiet: dict[str, Any] = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL}
            quiet |= {"stderr": subprocess.DEVNULL, "creationflags": NO_WINDOW if sys.platform == "win32" else 0}
            with self.reading, contextlib.suppress(OSError, subprocess.TimeoutExpired):
                subprocess.run(command, cwd=desks_home(), timeout=120, check=False, **quiet)

        thread = threading.Thread(target=look, daemon=True)
        thread.start()
        self.looking = [*(one for one in self.looking if one.is_alive()), thread]

    def over(self, now: float) -> bool:
        if self.of_a_worktree and not (HERE / "desk_listen.py").is_file():
            return True  # the worktree was removed, and no session's wait keeps a page without its files
        waits = any(Store(home).waiters() for home in self.desks().values())
        return now - self.asked > self.idle and not waits

    def replaced(self, now: float) -> bool:
        """Whether its own files are newer than what runs here. An update writes them one by one, so two looks
        have to find the same, and what they find has to start, or the page would be gone."""
        if now - self.self_looked < LOOK_AT_SELF:
            return False
        self.self_looked = now
        try:
            there = who(self.only)
        except OSError:  # in the middle of an update
            return False
        settled, self.on_disk = there == self.on_disk, there
        self.outdated = settled and there != self.who and _starts()
        return self.outdated

    def run(self, every: float = 0.5) -> None:
        stop = _stop_file(self.server_address[1])
        stop.unlink(missing_ok=True)

        ended = threading.Event()

        def watch() -> None:
            while not (ended.is_set() or stop.exists() or self.over(time.time()) or self.replaced(time.time())):
                ended.wait(every)
            stop.unlink(missing_ok=True)
            self.shutdown()

        with self:
            watching = threading.Thread(target=watch, daemon=True)
            watching.start()
            self.serve_forever(poll_interval=min(every, 0.2))
            ended.set()
            watching.join()
        for thread in self.looking:  # each writes the desk's files, and is not cut off in the middle
            thread.join(30)

    def jobs(self) -> dict[str, desk_news.Job]:
        """How the sessions stand, read anew now and then only: there are many records of them."""
        read, known = self.known_jobs
        if time.time() - read >= FRESH:
            known = desk_news.jobs()
            self.known_jobs = time.time(), known
        return known

    def status(self, name: str, home: Path) -> dict[str, object]:
        drawn, store = read_json(home / "screens.json"), Store(home)
        waiters = [str(waiter.get("who") or "a session") for waiter in store.waiters()]
        untaken = store.untaken()
        now = time.time()
        if waiters or name not in self.waited:
            self.waited[name] = now
        self.look_again(name, home)
        return {
            "who": self.who,
            "questions": {number: q["to"] for number, q in drawn.get("questions", {}).items()},
            "shows": {number: q.get("shows", "") for number, q in drawn.get("questions", {}).items()},
            "later": [n for subject in drawn.get("subjects", ()) for n in subject["later"]],
            "given": {
                n: {"kind": given.kind, "option": given.option, "said": given.you_said, "words": given.words}
                for n, given in untaken.items()
            },
            "sights": [sight.id for sight in store.unseen()],
            "reading": {f"{PIECE}{n}": piece["mark"] for n, piece in drawn.get("reading", {}).items()},
            "pieces": {f"{PIECE}{n}": state for n, state in desk_screens.piece_states(drawn, store).items()},
            "waiting": waiters,
            "stopped": _stopped(drawn, store, self.jobs()),
            "away": round(now - self.waited[name]),
            "after": after(store, now, drawn.get("answered", {}), self.jobs()),
            "next": store.next_note(),
            "finished": _finished(drawn, store),
        }

    def all_of_them(self) -> dict[str, object]:
        """The status of every desk in one, with each item called as the page calls it."""
        out: dict[str, Any] = {
            "who": self.who,
            "questions": {},
            "shows": {},
            "given": {},
            "later": [],
            "sights": [],
            "stopped": [],
            "reading": {},
            "pieces": {},
            "after": [],
        }
        out |= {"waiting": {}, "away": {}, "next": []}
        ended: list[dict[str, Any]] = []
        for name, home in self.desks().items():
            one = cast("dict[str, Any]", self.status(name, home))
            for key in ("questions", "shows", "given", "reading", "pieces"):
                out[key] |= {f"{name}/{number}": found for number, found in one[key].items()}
            for key in ("later", "sights", "stopped"):
                out[key] += [f"{name}/{number}" for number in one[key]]
            out["after"] += [{**entry, "id": f"{name}/{entry['id']}"} for entry in one["after"]]
            out["waiting"][name], out["away"][name] = one["waiting"], one["away"]
            out["next"] += [one["next"]] if one["next"] else []
            repo = str(read_json(home / "waiting.json").get("title") or name)
            ended += [{**line, "id": f"{name}/{line['id']}", "repo": repo} for line in one["finished"]]
        out["finished"] = _to_accept(ended)
        out["news"] = self.since_they_left(cast("list[dict[str, Any]]", out["after"]))
        return out

    def _store(self) -> Path | None:
        """The plans store, where it has a desk: what was asked for is written down there."""
        drawn = (read_json(home / "waiting.json") for home in self.desks().values())
        return next((Path(str(one["repo"])) for one in drawn if one.get("first")), None)

    def since_they_left(self, after: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Read anew now and then only: it goes through the records of every session."""
        read, news = self.news
        now = time.time()
        if now - read >= FRESH:
            stores = [Store(home) for home in self.desks().values()]
            last_word = max((given.key for store in stores for given in store.since(now - ARCHIVE)), default="0-")
            news = desk_news.tell(int(last_word.split("-")[0]) / 1e9, self._store(), after, now)
            self.news = now, news
        return news or None

    def seen(self) -> None:
        desk_news.seen()
        self.news = 0.0, {}

    def page(self, here: str) -> str:
        drawn = {name: read_json(home / "screens.json") for name, home in self.desks().items()}
        ready = [{**one, "desk": n} for n, one in drawn.items() if one.get("schema") == desk_screens.SCREENS_SCHEMA]
        asked = desk_news.requests(self._store())
        for question in (q for one in ready for q in cast("dict[str, Any]", one["questions"]).values()):
            question["request"] = desk_news.request_of(asked, question["asked_by"])
        return desk_page.page(ready, here, self.all_of_them())


class Handler(http.server.BaseHTTPRequestHandler):
    @property
    def ours(self) -> Listener:
        return cast("Listener", self.server)

    def _ours(self) -> bool:
        """Another website open in the same browser can send requests here too. It cannot fake the address
        it came from, nor the name it called us by."""
        if self.headers.get("Host") != self.ours.address:
            return False
        return self.command != "POST" or (
            self.headers.get("Origin") == f"http://{self.ours.address}"
            and self.headers.get_content_type() == "application/json"
        )

    def _send(
        self, status: HTTPStatus, body: bytes = b"", kind: str = "application/json", more: Mapping[str, str] = NO_MORE
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8" if kind.startswith("text/") else kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", POLICY)
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in more.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def _where(self) -> tuple[str, Path | None, str, dict[str, str]]:
        """The desk's name, its folder, what is asked of it, and the parameters."""
        parts = urlsplit(self.path)
        name, _, what = unquote(parts.path).removeprefix("/").partition("/")
        asked = {key: values[0] for key, values in parse_qs(parts.query, keep_blank_values=True).items()}
        return name, self.ours.desks().get(name), what, asked

    def do_GET(self) -> None:
        if not self._ours():
            self._send(HTTPStatus.FORBIDDEN)
            return
        path = urlsplit(self.path).path
        if path == "/who":  # does not count as somebody being there
            self._json(self.ours.who)
            return
        self.ours.asked = time.time()
        if path == "/favicon.ico":  # a browser asks for it by itself
            self._send(HTTPStatus.NO_CONTENT)
        elif path in OWN_FILES:
            self._send(HTTPStatus.OK, (HERE / path[1:]).read_bytes(), OWN_FILES[path])
        elif path == "/":
            self._send(HTTPStatus.OK, self.ours.page("").encode("utf-8"), "text/html")
        elif path == "/status":
            self._json(self.ours.all_of_them())
        elif path == "/drafts":
            homes = self.ours.desks().items()
            self._json({f"{name}/{n}": draft for name, home in homes for n, draft in _drafts(home).items()})
        else:
            self._desk()

    def _desk(self) -> None:
        name, home, what, asked = self._where()
        if home is None:
            self._send(HTTPStatus.NOT_FOUND)
            return
        if what == "status":
            self._json(self.ours.status(name, home))
        elif what == "drafts":
            self._json(_drafts(home))
        elif what == "source":
            self._source(home, asked)
        elif what in ("picture", "sight", "result"):
            self._picture(home, what, asked)
        elif not what and self.path.split("?")[0].endswith("/"):
            drawn = read_json(home / "screens.json")
            if drawn.get("schema") != desk_screens.SCREENS_SCHEMA:
                self._send(HTTPStatus.SERVICE_UNAVAILABLE, b"not drawn yet: crowley.py subjects", "text/plain")
                return
            self._send(HTTPStatus.OK, self.ours.page(name).encode("utf-8"), "text/html")
            self.ours.look_again(name, home)
        else:
            self._send(HTTPStatus.NOT_FOUND)

    def _source(self, home: Path, asked: dict[str, str]) -> None:
        """A page that a question names as what stands behind it, looked up by its place in the list, or the
        long page of a piece of reading, with the pictures that it shows."""
        drawn, number = read_json(home / "screens.json"), asked.get("id", "")
        pictures: dict[str, str] = {}
        if number.startswith(PIECE):
            page = drawn.get("reading", {}).get(number.removeprefix(PIECE), {}).get("page", {})
            path = Path(page.get("file", ""))
            drawn["desk"] = home.name
            pictures = {ref: desk_page.address(drawn, name, "") for ref, name in page.get("pictures", {}).items()}
        else:
            found = drawn.get("questions", {}).get(number, {}).get("evidence", [])
            which = int(asked["n"]) if asked.get("n", "").isdigit() else len(found)
            path = Path(found[which].get("file", "")) if which < len(found) else Path()
        if not path.is_file():
            self._send(HTTPStatus.NOT_FOUND)
            return
        page = desk_page.document(path.read_text(encoding="utf-8", errors="replace"), pictures)
        self._send(HTTPStatus.OK, desk_page.alone(path.name, page).encode("utf-8"), "text/html")

    def _picture(self, home: Path, what: str, asked: dict[str, str]) -> None:
        """A file that the desk itself names. What was asked for is only ever looked up."""
        store, number = Store(home), asked.get("id", "")
        file = ""
        if what == "picture":
            found = read_json(home / "screens.json").get("pictures", {}).get(asked.get("name", ""), {})
            view = found.get("views", {}).get(asked.get("view", ""), {})
            kind = asked.get("kind", "")
            file = found.get("small", "") if kind == "small" else view.get("moving" if kind == "moving" else "file", "")
        elif what == "sight" and asked.get("n", "").isdigit():
            files = next((sight.files for sight in store.sights() if sight.id == number), ())
            file = dict(enumerate(files)).get(int(asked["n"]), "")
        elif what == "result" and ID_RE.match(number):
            receipt = store.receipt(number)
            file = receipt.show if receipt else ""
        path = Path(file)
        if not file or not path.is_file():
            self._send(HTTPStatus.NOT_FOUND)
            return
        content, suffix = path.read_bytes(), path.suffix.lower()
        if asked.get("kind") == "still":
            content = desk_ground.first_frame(content) or content
        if suffix in desk_page.SOUNDS:
            self._sound(content, desk_page.SOUNDS[suffix])
        else:
            self._send(HTTPStatus.OK, content, PICTURES.get(suffix, "text/plain"))

    def _sound(self, content: bytes, kind: str) -> None:
        """Whole, or the part asked for: without parts a browser cannot jump within a sound."""
        part = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        first = int(part[1]) if part else 0
        last = min(int(part[2]) if part and part[2] else len(content) - 1, len(content) - 1)
        if not part or first > last:
            self._send(HTTPStatus.OK, content, kind, {"Accept-Ranges": "bytes"})
            return
        about = {"Accept-Ranges": "bytes", "Content-Range": f"bytes {first}-{last}/{len(content)}"}
        self._send(HTTPStatus.PARTIAL_CONTENT, content[first : last + 1], kind, about)

    def do_POST(self) -> None:
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 < size <= MOST:
            self._send(HTTPStatus.REQUEST_ENTITY_TOO_LARGE if size else HTTPStatus.BAD_REQUEST)
            return
        body = self.rfile.read(size)  # before any answer: Windows cuts a connection left unread
        if not self._ours():
            self._send(HTTPStatus.FORBIDDEN)
            return
        self.ours.asked = time.time()
        if self.path == "/seen":
            self.ours.seen()
            self._send(HTTPStatus.NO_CONTENT)
            return
        if self.path == "/accept":
            self._accept(body)
            return
        _, home, what, _ = self._where()
        try:
            sent = json.loads(body)
        except ValueError:
            sent = None
        if home is None or not isinstance(sent, dict):
            self._send(HTTPStatus.NOT_FOUND if home is None else HTTPStatus.BAD_REQUEST)
            return
        try:
            self._keep(home, what, cast("dict[str, Any]", sent))
        except (plans.PlanError, StateError) as exc:
            self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except OSError as exc:  # a connection closed without an answer tells the page nothing
            self._json({"error": f"the desk could not write it: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _accept(self, body: bytes) -> None:
        try:
            ids = json.loads(body)["ids"]
        except (ValueError, KeyError, TypeError):
            ids = None
        if not isinstance(ids, list):
            self._send(HTTPStatus.BAD_REQUEST)
            return
        with self.ours.writing:
            _accept(cast("list[object]", ids))
        self._send(HTTPStatus.NO_CONTENT)

    def _keep(self, home: Path, what: str, sent: dict[str, Any]) -> None:
        if what in ("read", "mark"):  # "read" says that a piece is open; only "mark" is the person's "read"
            self._piece(home, str(sent.get("id", "")), sent.get("read") if what == "mark" else None)
            return
        if what == "reopen":
            self._reopen(home, str(sent.get("id", "")))
            return
        if what not in ("give", "draft", "withdraw"):
            self._send(HTTPStatus.NOT_FOUND)
            return
        number, drawn = str(sent.get("id", "")), read_json(home / "screens.json")
        texts = {name: str(sent.get(name) or "") for name in ("kind", "option", "words", "why", "to", "about")}
        if what != "give" and not ID_RE.match(number):
            raise decisions.DecisionError(f"no question {number!r}")
        if what == "withdraw":
            with self.ours.writing:
                if not Store(home).withdraw(number):
                    raise decisions.DecisionError(f"{number} has been read already: say there what you meant")
                desk_screens.publish(home, drawn)
            self._send(HTTPStatus.NO_CONTENT)
            return
        if what == "draft":
            typed = {n: texts[n] for n in ("option", "words")}
            Store(home).draft(number, typed if texts["words"] or texts["option"] else None)
            self._send(HTTPStatus.NO_CONTENT)
            return
        with self.ours.writing:
            kept, changed = desk.keep_answer(home, Given(number, front="page", **texts), drawn)
        self._json({"to": changed} if changed else {"kept": kept}, HTTPStatus.CONFLICT if changed else HTTPStatus.OK)

    def _reopen(self, home: Path, number: str) -> None:
        """Keeps the wish; a session carries it out, as it does an answer. The page writes into no repo."""
        drawn = read_json(home / "screens.json")
        line = next((one for one in drawn.get("finished", ()) if one["id"] == number), None)
        if line is None:
            self._send(HTTPStatus.NOT_FOUND)
            return
        with self.ours.writing:
            store = Store(home)
            if number not in store.untaken():
                wish = Given(number, REOPEN, about=line["name"], short=line["title"], said="reopen", front="page")
                store.give(wish)
            desk_screens.publish(home, drawn)
        self._send(HTTPStatus.NO_CONTENT)

    def _piece(self, home: Path, number: str, read: object) -> None:
        """The person has a piece open, or, with `read`, marks it as read or unread. Until its text changes."""
        drawn = read_json(home / "screens.json")
        piece = drawn.get("reading", {}).get(number.removeprefix(PIECE))
        if not number.startswith(PIECE) or piece is None:
            self._send(HTTPStatus.NOT_FOUND)
            return
        with self.ours.writing:
            if read is None:
                Store(home).open_document(piece["doc"], piece["mark"])
            elif piece.get("is_note"):
                _mark_note(Store(home), piece, read=bool(read))
            else:
                Store(home).mark_read(piece["doc"], piece["mark"] if read else "")
            desk_screens.publish(home, drawn)
        self._send(HTTPStatus.NO_CONTENT)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - so named where it comes from
        """Nothing: there is nobody to read it."""


def _mark_note(store: Store, piece: dict[str, Any], *, read: bool) -> None:
    """Into the note's own frontmatter where that may be written, else into the desk's folder."""
    value = f"{plans.today()} {piece['mark']}" if read else ""
    if desk_notes.set_read(Path(piece["file"]), value, piece["name"], desk_screens.published):
        store.mark_read(piece["doc"], "")  # the note says it now
        if not read:
            store.forget_known(piece["doc"])
        piece["read_in_file"] = piece["mark"] if read else ""
    else:
        store.mark_read(piece["doc"], piece["mark"] if read else "-")


# ---------------------------------------------------------------- starting and ending it


def ask_who(at: int) -> str | None:
    """Who holds the port: what `who()` said, "" for something else, None for nobody."""
    connection = http.client.HTTPConnection("127.0.0.1", at, timeout=2)
    try:
        connection.request("GET", "/who", headers={"Host": f"127.0.0.1:{at}"})
        answer = connection.getresponse()
        said = json.loads(answer.read())
    except (ConnectionError, TimeoutError):
        return None
    except (OSError, ValueError, http.client.HTTPException):
        return ""
    else:
        return said if answer.status == HTTPStatus.OK and isinstance(said, str) else ""
    finally:
        connection.close()


def _until(true: Callable[[], bool], or_else: str) -> None:
    for _ in range(100):
        if true():
            return
        time.sleep(0.1)
    raise decisions.DecisionError(or_else)


def stop(at: int) -> bool:
    """Ends our listener on that port; False when there is none."""
    if not ask_who(at):
        return False
    _stop_file(at).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _stop_file(at).touch()
    _until(lambda: ask_who(at) is None, f"the listener on port {at} did not end")
    return True


def ensure(only: str, at: int) -> None:
    """A listener of this code on `at`: left as it is, put in the place of an older one, or started."""
    wanted, holder = who(only), ask_who(at)
    if holder == wanted:
        return
    if holder == "":
        raise decisions.DecisionError(f"port {at} is held by another program: set PLAN_CONVEYOR_DESK_PORT")
    if holder is not None:
        stop(at)
    _start(only, at)
    _until(lambda: ask_who(at) == wanted, f"no listener came up on port {at}")


def _starts() -> bool:
    """Whether the code on the disk can be loaded at all."""
    command = [sys.executable, str(HERE / "desk_listen.py"), "--help"]
    flags = NO_WINDOW if sys.platform == "win32" else 0
    try:
        tried = subprocess.run(command, cwd=HERE, capture_output=True, timeout=60, check=False, creationflags=flags)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return tried.returncode == 0


def _start(only: str, at: int) -> None:
    """So that it outlives the command that started it."""
    command = [sys.executable, str(HERE / "desk_listen.py"), "--port", str(at), *(["--only", only] if only else [])]
    # Not in its own folder: Windows removes no folder that a process stands in, a worktree's included.
    desks_home().mkdir(mode=0o700, parents=True, exist_ok=True)
    quiet: dict[str, Any] = {"cwd": desks_home(), "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL}
    quiet["stderr"] = subprocess.DEVNULL
    if sys.platform != "win32":
        _let_go(subprocess.Popen(command, start_new_session=True, **quiet))
        return
    flags = NEW_GROUP | NO_WINDOW
    try:  # out of the caller's job, where its owner allows that
        _let_go(subprocess.Popen(command, creationflags=flags | OUT_OF_JOB, **quiet))
    except PermissionError:
        _let_go(subprocess.Popen(command, creationflags=flags, **quiet))


def _let_go(process: subprocess.Popen[bytes]) -> None:
    """It is meant to go on without us, so Python shall not warn that nobody waited for it."""
    process.returncode = 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="desk_listen.py", description="The listener behind the desk's pages.")
    parser.add_argument("--only", default="", metavar="DESK", help="serve this desk alone (its folder's name)")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    at = args.port or port_for(args.only)
    listener = Listener(args.only, at)
    listener.run()
    if listener.outdated:
        _start(args.only, at)
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
