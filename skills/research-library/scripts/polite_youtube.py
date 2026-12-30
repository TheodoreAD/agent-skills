# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""The one queue every YouTube request from this machine goes through; `library.py` loads it by path.

Why it exists (2026-12-30): two sessions fetched from one address at once, one about 260 video
lookups unpaced and one about 40 transcripts 8 s apart, and YouTube answered 429. The limits are
constants, with no flag or variable to raise them: an agent in a hurry is who they are for.

- One request at a time, across processes: an OS file lock, freed by the system if a holder dies.
- `GAP` to `GAP + SPREAD` seconds from the end of one turn to the start of the next.
- `DAY_CAP` requests in any 24 hours. A search or a list costs one for each page of results, and
  one for each video it looks up.
- Captions are refused sooner than the rest, so they have caps of their own on top: `CAPTION_BATCH`,
  then nothing for `CAPTION_PAUSE`, and `CAPTION_DAY_CAP` in any 24 hours.
- A refusal (429, 403, a bot check) stops every session: `FIRST_BACKOFF`, and for `DAY` when refused
  again within a day.
- Every turn and every stop is a line in `log.jsonl`.
"""

from __future__ import annotations

import io
import json
import os
import random
import re
import sys
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

GAP = 60.0  # seconds at least between two turns: 8 s drew a 429 after about 25, 75 s did not
SPREAD = 30.0  # up to this much more, so the pace has no beat
DAY = 24 * 3600.0
DAY_CAP = 150
# 2026-12-30: 48 caption downloads 75-90 s apart passed, and the next, from a second session, drew a 429
# at 54 of 150 requests in 24 hours.
CAPTION_BATCH = 30
CAPTION_PAUSE = 2 * 3600.0
CAPTION_DAY_CAP = 60
FIRST_BACKOFF = 2 * 3600.0
LOCK_POLL = 2.0

HOSTS = ("youtube.com", "youtu.be", "youtube-nocookie.com", "ytimg.com", "googlevideo.com")

# What yt-dlp, youtube-transcript-api and YouTube itself say when they will not serve this address.
REFUSAL = re.compile(
    r"HTTP Error 429|429 Client Error|Too Many Requests|IpBlocked|RequestBlocked"
    r"|HTTP Error 403|403 Client Error"  # 2026-12-31: a sound download, after captions and comments passed
    r"|blocking requests from your IP|confirm you.re not a bot|rate.?limit|try again later",
    re.IGNORECASE,
)


def is_youtube(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == known or host.endswith("." + known) for known in HOSTS)


def refusal_line(err: str, *, prefixed: bool) -> str:
    """The line of a program's stderr that says YouTube refused it, or "". `prefixed` reads only
    yt-dlp's own `ERROR:`/`WARNING:` lines, so that a video's title cannot stop the queue."""
    for line in err.splitlines():
        if (not prefixed or line.startswith(("ERROR:", "WARNING:"))) and REFUSAL.search(line):
            return line.strip()[:300]
    return ""


def base_dirs() -> tuple[Path, Path]:
    """`(state, cache)`, the XDG places on every OS. Never moved by a relocated library: the queue
    is the machine's, so every session has to find the same one."""

    def xdg(variable: str, *default: str) -> Path:
        base = os.environ.get(variable)
        return (Path(base).expanduser() if base else Path.home().joinpath(*default)) / "research-library" / "youtube"

    return xdg("XDG_STATE_HOME", ".local", "state"), xdg("XDG_CACHE_HOME", ".cache")


def when(at: float) -> str:
    return datetime.fromtimestamp(at).astimezone().isoformat(sep=" ", timespec="minutes")


def captions_batch(asked: list[float], now: float) -> int:
    """How many caption downloads the present batch holds: a batch ends with `CAPTION_PAUSE` without one."""
    count, later = 0, now
    for at in sorted(asked, reverse=True):
        if later - at >= CAPTION_PAUSE:
            break
        count, later = count + 1, at
    return count


def _try_lock(handle: Any) -> bool:
    try:
        if sys.platform == "win32":
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _unlock(handle: Any) -> None:
    if sys.platform == "win32":
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class Turn:
    """One held place in the queue."""

    def __init__(self, gate: Gate, what: str) -> None:
        self.gate: Gate = gate
        self.what: str = what

    def refused(self, why: str) -> None:
        """Record that YouTube refused this turn, for every session, and raise."""
        state = self.gate.read()
        now = self.gate.clock()
        again = any(now - at < DAY for at in state["refusals"])
        state["refusals"] = [at for at in state["refusals"] if now - at < DAY] + [now]
        state["blocked_until"] = now + (DAY if again else FIRST_BACKOFF)
        state["why"] = why
        self.gate.write(state)
        self.gate.log(self.what, "refused", why=why)
        raise self.gate.error(self.gate.blocked_message(state))


class Gate:
    def __init__(
        self,
        *,
        error: type[Exception] = RuntimeError,
        state_dir: Path | None = None,
        cache_dir: Path | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        spread: Callable[[float, float], float] = random.uniform,
        say: Callable[[str], None] | None = None,
    ) -> None:
        state, cache = base_dirs()
        self.error: type[Exception] = error
        self.state_dir: Path = state_dir or state
        self.cache_dir: Path = cache_dir or cache
        self.clock: Callable[[], float] = clock
        self.sleep: Callable[[float], None] = sleep
        self.spread: Callable[[float, float], float] = spread
        self.say: Callable[[str], None] = say or (lambda line: print(line, file=sys.stderr, flush=True))

    # -- the record ------------------------------------------------------------------------------

    def read(self) -> dict[str, Any]:
        path = self.state_dir / "state.json"
        state: dict[str, Any] = {"next_at": 0.0, "spent": [], "refusals": [], "blocked_until": 0.0, "why": ""}
        state["captions"] = []  # when each caption download of the last day was asked
        if not path.exists():
            return state
        try:
            return state | json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError) as error:
            # Read as empty, it would forget a refusal and a day's count.
            raise self.error(
                f"the YouTube queue's record cannot be read, so nothing is asked: {path} ({error})"
            ) from error

    def write(self, state: dict[str, Any]) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        part = self.state_dir / f"state.json.{os.getpid()}"
        part.write_text(json.dumps(state), encoding="utf-8", newline="\n")
        part.replace(self.state_dir / "state.json")

    def log(self, what: str, outcome: str, **more: Any) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        line = {"at": when(self.clock()), "what": what, "outcome": outcome} | more
        with (self.state_dir / "log.jsonl").open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")

    def status(self) -> dict[str, Any]:
        state, now = self.read(), self.clock()
        used = sum(cost for at, cost in state["spent"] if now - at < DAY)
        blocked = state["blocked_until"] if state["blocked_until"] > now else 0.0
        return {
            "used_today": used,
            "day_cap": DAY_CAP,
            "captions_today": sum(now - at < DAY for at in state["captions"]),
            "captions_day_cap": CAPTION_DAY_CAP,
            "stopped_until": when(blocked) if blocked else "",
            "why": state["why"] if blocked else "",
            "log": str(self.state_dir / "log.jsonl"),
        }

    def blocked_message(self, state: dict[str, Any]) -> str:
        return (
            f"YOUTUBE REFUSED THIS MACHINE. No session here asks it anything before "
            f"{when(state['blocked_until'])}. It said: {state['why']}\n  Do not fetch it another way "
            "(yt-dlp, a browser, a proxy, cookies): tell the user, and go on with what does not need YouTube."
        )

    def _check_captions(self, state: dict[str, Any], what: str) -> None:
        now = self.clock()
        asked = sorted(at for at in state["captions"] if now - at < DAY)
        if len(asked) >= CAPTION_DAY_CAP:
            why = f"{len(asked)} of {CAPTION_DAY_CAP} used in 24 hours", asked[-CAPTION_DAY_CAP] + DAY
        elif captions_batch(asked, now) >= CAPTION_BATCH:
            why = f"a batch of {CAPTION_BATCH} is full", asked[-1] + CAPTION_PAUSE
        else:
            return
        self.log(what, "capped")
        raise self.error(
            f"the YouTube captions cap: {why[0]}; the next can be asked from {when(why[1])}. "
            "Facts, lists and searches are not stopped."
        )

    def _check(self, state: dict[str, Any], what: str, cost: int, *, captions: bool = False) -> None:
        now = self.clock()
        if state["blocked_until"] > now:
            self.log(what, "stopped")
            raise self.error(self.blocked_message(state))
        spent = [(at, n) for at, n in state["spent"] if now - at < DAY]
        used = sum(n for _, n in spent)
        if used + cost > DAY_CAP:
            self.log(what, "capped")
            freed = f"; the oldest leave the count from {when(spent[0][0] + DAY)}" if spent else ""
            raise self.error(
                f"the day's YouTube cap: {used} of {DAY_CAP} requests used in 24 hours, this needs {cost}{freed}"
            )
        if captions:
            self._check_captions(state, what)

    # -- the queue -------------------------------------------------------------------------------

    @contextmanager
    def turn(self, what: str, cost: int = 1, *, captions: bool = False) -> Generator[Turn]:
        """Wait for this process's place, then hold it while the caller makes its request. `captions`:
        it downloads a video's captions, which have caps of their own."""
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with (self.state_dir / "queue.lock").open("a+b") as handle:
            # A stop is said at once, not after a wait in line.
            self._check(self.read(), what, cost, captions=captions)
            told = False
            while not _try_lock(handle):
                if not told:
                    self.say("youtube queue: another session holds it; waiting")
                    told = True
                self.sleep(LOCK_POLL)
            try:
                state = self.read()
                self._check(state, what, cost, captions=captions)
                wait = min(state["next_at"] - self.clock(), (GAP + SPREAD) * 2)
                if wait > 0:
                    self.say(f"youtube queue: {wait:.0f} s until the next request ({what})")
                    self.sleep(wait)
                state = self.read()
                now = self.clock()
                state["spent"] = [[at, n] for at, n in state["spent"] if now - at < DAY] + [[now, cost]]
                state["captions"] = [at for at in state["captions"] if now - at < DAY] + ([now] if captions else [])
                self.write(state)  # counted before it is made: a killed process has still asked
                try:
                    yield Turn(self, what)
                except BaseException as error:
                    if not isinstance(error, self.error):  # a refusal has its own line already
                        self.log(what, "failed", cost=cost)
                    raise
                else:
                    self.log(what, "asked", cost=cost)
                finally:
                    state = self.read()
                    state["next_at"] = self.clock() + self.spread(GAP, GAP + SPREAD) * max(1, min(cost, 2))
                    self.write(state)
            finally:
                _unlock(handle)

    # -- the cache -------------------------------------------------------------------------------

    def _cache_path(self, key: str) -> Path:
        return self.cache_dir / (re.sub(r"[^A-Za-z0-9._-]+", "-", key) + ".json")

    def cached(self, key: str, max_age: float | None = None) -> Any:
        """What was stored under `key`, or None: also when it is older than `max_age` seconds."""
        try:
            record = json.loads(self._cache_path(key).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if max_age is not None and self.clock() - record["at"] > max_age:
            return None
        return record["value"]

    def store(self, key: str, value: Any) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        record = json.dumps({"at": self.clock(), "value": value}, ensure_ascii=False)
        self._cache_path(key).write_text(record, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    print(json.dumps(Gate().status(), indent=1))
