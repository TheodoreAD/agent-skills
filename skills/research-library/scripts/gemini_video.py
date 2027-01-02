# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""One question to the Gemini API about what is seen in a public YouTube video; `library.py` loads it.

Google fetches the video, not this machine. The key is a free-quota key (`references/gemini-video.md`),
and the rules here are for keeping it one:

- The key is read from the OS credential store at the moment of the call and goes into one request
  header. It is never printed, logged, stored, or passed as an argument or environment variable.
- Only free-tier models can be named, and no paid option (`service_tier`) is ever sent.
- Requests and seconds of video sent in the last 24 hours are counted across sessions, and a question
  that would pass the free tier's 8 hours is not sent.
- A rate-limit or payment answer stops every session. Nothing is retried.
- Only frames are asked for (`content_layers`): this answers what is on screen, and is not a second
  way to a video's words.

Request and response shapes: aistudio.google.com/docs/video-understanding and the Interactions API
reference, read 2027-01-02.
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import IO, Any

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
API_REVISION = "2026-05-20"
SERVICE, KEY_NAME = "gemini-api", "api-key"
STORE_COMMAND = f"keyring set {SERVICE} {KEY_NAME}"
KEYRING = "keyring>=25,<26"

# Listed with free input and output on aistudio.google.com/docs/pricing, 2027-01-02. The paid-only
# ones are absent on purpose. The first is the default: the cheapest of them.
MODELS = ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-helium", "gemini-4-hydrogen")
RESOLUTIONS = ("low", "medium", "high")
# Not yet compared on a real video (2027-01-02): the docs give 280 tokens a frame at high and 70 at
# low and medium, and pixel art is small detail.
DEFAULT_RESOLUTION = "high"

DAY = 24 * 3600.0
# "For the free tier, you can't upload more than 8 hours of YouTube video per day." The docs do not
# say when that day starts, so any 24 hours are counted: never more than any calendar day allows.
DAY_SECONDS = 8 * 3600.0
MINUTE_STOP = 3600.0  # after a per-minute limit: long enough that no loop of questions meets it again
TIMEOUT = 900.0  # the answer comes only when the whole clip has been processed
KEY_TIMEOUT = 120.0  # the first run downloads keyring; a locked store blocks forever without a limit
LOCK_POLL = 2.0

# Runs in a process of its own so that a locked credential store can be given up on. Its output is the
# key, read by this script alone.
_READ_KEY = f"""
import sys
import keyring
from keyring.errors import NoKeyringError
try:
    key = keyring.get_password({SERVICE!r}, {KEY_NAME!r})
except NoKeyringError:
    sys.exit(4)
if not key:
    sys.exit(3)
sys.stdout.write(key)
"""

NO_STORE = (
    "no usable credential store on this machine (none, or a locked one). On headless Linux or WSL one "
    "has to be installed and unlocked first: https://pypi.org/project/keyring/"
)
NO_KEY = (
    f"no Gemini API key is stored. The user creates one (references/gemini-video.md: a project with no "
    f"billing account) and stores it with:\n  {STORE_COMMAND}\n"
    f"(`uvx {STORE_COMMAND}` where keyring is not installed). It prompts for the value."
)


class GeminiError(Exception):
    """A question that got no answer."""


class NoKey(GeminiError):
    """No key can be read."""


class Stopped(GeminiError):
    """A limit or a payment answer: nothing more is sent until the stop ends."""


@dataclass(frozen=True)
class Clip:
    video: str
    start: float | None
    end: float | None
    seconds: float  # what the day's count is charged

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video}"


@dataclass(frozen=True)
class Answer:
    text: str
    status: str
    usage: dict[str, Any]
    service_tier: str


def read_key(run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run) -> str:
    argv = ["uv", "run", "--no-project", "--with", KEYRING, "python", "-c", _READ_KEY]
    try:
        ran = run(argv, capture_output=True, text=True, timeout=KEY_TIMEOUT, check=False)
    except FileNotFoundError as error:
        raise NoKey("the key is read through `uv`, and uv is not on PATH") from error
    except subprocess.TimeoutExpired as error:
        raise NoKey(NO_STORE) from error
    if ran.returncode == 0 and ran.stdout.strip():
        return ran.stdout.strip()
    if ran.returncode == 3:
        raise NoKey(NO_KEY)
    if ran.returncode == 4:
        raise NoKey(NO_STORE)
    # Its stderr, never its stdout.
    raise NoKey(f"the key could not be read: {(ran.stderr.strip().splitlines() or [str(ran.returncode)])[-1]}")


def body_of(clip: Clip, question: str, model: str, resolution: str) -> dict[str, Any]:
    processing: dict[str, Any] = {"type": "static", "content_layers": ["frames"]}
    if clip.start is not None:
        processing["start_offset"] = f"{clip.start:g}s"
    if clip.end is not None:
        processing["end_offset"] = f"{clip.end:g}s"
    video = {"type": "video", "uri": clip.url, "resolution": resolution, "processing": processing}
    # `store` is true by default, which keeps the exchange on Google's side for a day.
    return {"model": model, "store": False, "input": [video, {"type": "text", "text": question}]}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: urllib.request.Request, fp: IO[bytes], code: int, msg: str, headers: Any, newurl: str
    ) -> None:
        return None  # the key header must not follow anywhere


def post(url: str, headers: Mapping[str, str], body: bytes) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=body, headers=dict(headers), method="POST")
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise GeminiError(f"Gemini was not reached: {error}. Nothing is retried.") from error


def _said(raw: bytes) -> tuple[str, str]:
    """`(code, message)` of an error answer, whatever shape it has."""
    try:
        error = json.loads(raw)["error"]
        code = " ".join(str(error[k]) for k in ("status", "code") if error.get(k))
        return code, str(error.get("message") or "")
    except (ValueError, KeyError, TypeError, AttributeError):
        return "", raw.decode("utf-8", "replace")[:500]


def refusal(status: int, raw: bytes) -> tuple[str, float | None] | None:
    """`(what to say, seconds to stop for)` for a limit or a payment answer, else None. None for the
    seconds: stopped until a person removes the stop."""
    code, message = _said(raw)
    text = f"{code} {message}".lower()
    said = f"HTTP {status} {code}: {message}"
    if status == 402 or "payment_required" in text or (status == 429 and any(w in text for w in ("spend", "prepay"))):
        return (
            f"PAYMENT REQUIRED, and this key is meant to be free. {said}\n"
            "  Its project has billing linked, so calls can be charged. Tell the user now; the fix is a key "
            "from a project with no billing account.",
            None,
        )
    if status == 429:
        daily = "quota_exceeded" in text or "per day" in text or "perday" in text
        wait = DAY if daily else MINUTE_STOP
        which = "the day's quota" if daily else "a rate limit"
        return f"RATE LIMIT ({which}). {said}", wait
    if "billing" in text or "free_tier" in text:
        return (
            f"GOOGLE ASKS FOR BILLING OR VERIFICATION. {said}\n"
            "  Do not set up billing to get past this: tell the user.",
            None,
        )
    return None


def parse(raw: bytes) -> Answer:
    try:
        reply = json.loads(raw)
        parts = [
            part["text"]
            for step in reply["steps"]
            if step.get("type") == "model_output"
            for part in step.get("content") or []
            if part.get("type") == "text"
        ]
        status = str(reply["status"])
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise GeminiError(f"Gemini's answer has an unknown shape: {raw[:500]!r}") from error
    text = "\n".join(parts).strip()
    if not text or status not in ("completed", "incomplete"):
        raise GeminiError(f"no answer (status {status}): {json.dumps(reply.get('errors') or [])[:500]}")
    return Answer(text, status, reply.get("usage") or {}, str(reply.get("service_tier") or ""))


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


def _when(at: float) -> str:
    return datetime.fromtimestamp(at).astimezone().isoformat(sep=" ", timespec="minutes")


class Quota:
    """The day's seconds and any stop, one record for every session on this machine."""

    def __init__(
        self,
        state_dir: Path,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        say: Callable[[str], None] | None = None,
    ) -> None:
        self.path: Path = state_dir / "state.json"
        self.clock: Callable[[], float] = clock
        self.sleep: Callable[[float], None] = sleep
        self.say: Callable[[str], None] = say or (lambda line: print(line, file=sys.stderr, flush=True))

    def read(self) -> dict[str, Any]:
        state: dict[str, Any] = {"sent": [], "blocked_until": 0.0, "paid": False, "why": ""}
        if not self.path.exists():
            return state
        try:
            return state | json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError) as error:
            raise Stopped(
                f"the record of what was sent cannot be read, so nothing is sent: {self.path} ({error})"
            ) from error

    def _write(self, state: dict[str, Any]) -> None:
        part = self.path.with_suffix(".part")
        part.write_text(json.dumps(state), encoding="utf-8", newline="\n")
        part.replace(self.path)

    def today(self) -> tuple[int, float]:
        """`(requests, seconds of video)` sent in the last 24 hours."""
        now = self.clock()
        sent = [seconds for at, seconds in self.read()["sent"] if now - at < DAY]
        return len(sent), sum(sent)

    def check(self, seconds: float) -> None:
        state = self.read()
        if state["paid"]:
            raise Stopped(
                f"STOPPED since a payment or billing answer: {state['why']}\n  Nothing is sent until the user has "
                f"checked the key's project has no billing account and has deleted {self.path}"
            )
        if state["blocked_until"] > self.clock():
            raise Stopped(f"STOPPED until {_when(state['blocked_until'])}: {state['why']}")
        used = self.today()[1]
        if used + seconds > DAY_SECONDS:
            raise Stopped(
                f"the free tier's day of video: {used / 3600:.2f} of {DAY_SECONDS / 3600:.0f} hours sent in the last "
                f"24, and this is {seconds / 3600:.2f} more. Not sent."
            )

    @contextmanager
    def turn(self, seconds: float) -> Generator[None]:
        """One question at a time across sessions, its seconds counted before it is sent."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with (self.path.parent / "queue.lock").open("a+b") as handle:
            self.check(seconds)
            told = False
            while not _try_lock(handle):
                if not told:
                    self.say("gemini: another session is asking; waiting")
                    told = True
                self.sleep(LOCK_POLL)
            try:
                self.check(seconds)
                state = self.read()
                now = self.clock()
                state["sent"] = [[at, n] for at, n in state["sent"] if now - at < DAY] + [[now, seconds]]
                self._write(state)
                yield
            finally:
                _unlock(handle)

    def stop(self, why: str, seconds: float | None) -> None:
        """Called inside `turn`."""
        state = self.read()
        state["why"] = why
        if seconds is None:
            state["paid"] = True
        else:
            state["blocked_until"] = self.clock() + seconds
        self._write(state)


def ask(
    clip: Clip,
    question: str,
    *,
    model: str,
    resolution: str,
    quota: Quota,
    key: Callable[[], str] = read_key,
    send: Callable[[str, Mapping[str, str], bytes], tuple[int, bytes]] = post,
) -> Answer:
    quota.check(clip.seconds)  # a stop is said before the key is read
    secret = key()
    body = json.dumps(body_of(clip, question, model, resolution)).encode()
    headers = {"Content-Type": "application/json", "x-goog-api-key": secret, "Api-Revision": API_REVISION}
    with quota.turn(clip.seconds):
        status, raw = send(ENDPOINT, headers, body)
        raw = raw.replace(secret.encode(), b"<key>")
        if status != 200:
            if found := refusal(status, raw):
                why, seconds = found
                quota.stop(why, seconds)
                raise Stopped(f"{why}\n  Not retried.")
            code, message = _said(raw)
            raise GeminiError(f"HTTP {status} {code}: {message}\n  Not retried.")
        answer = parse(raw)
        # The answer does not say whether it was billed. These two tiers exist only as paid ones.
        if answer.service_tier in ("flex", "priority"):
            quota.stop(f"an answer came back on the paid tier {answer.service_tier!r}", None)
    return answer


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    print(__doc__)
