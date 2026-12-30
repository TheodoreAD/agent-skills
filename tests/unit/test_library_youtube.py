"""The queue every YouTube request goes through, and the commands that use it.

Nothing here reaches YouTube: the clock and the sleep are fakes, yt-dlp is a fake runner, HTTP is a
fake opener, and the queue's folders are under `tmp_path`.
"""

import email.message
import importlib.util
import io
import json
import shutil
import sys
import urllib.error
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "research-library" / "scripts" / "library.py"
spec = importlib.util.spec_from_file_location("library_youtube_script", SCRIPT)
assert spec is not None
assert spec.loader is not None
library = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = library
spec.loader.exec_module(library)
youtube = library.youtube_module()

VIDEO = "https://www.youtube.com/watch?v=abc123"
VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nhello there\n"


class Clock:
    def __init__(self):
        self.now = 1_000_000.0
        self.slept: list[float] = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture(autouse=True)
def clock(monkeypatch, tmp_path):
    """Every gate the library makes: fake time, the shortest spread, folders under `tmp_path`."""
    fake = Clock()
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(library, "youtube_gate", lambda: gate_at(fake))
    monkeypatch.setattr(library.subprocess, "run", lambda *a, **k: pytest.fail(f"shelled out: {a}"))
    monkeypatch.setattr(library.urllib.request, "urlopen", lambda *a, **k: pytest.fail(f"asked the web: {a}"))
    return fake


def gate_at(clock, **more):
    quiet = {"spread": lambda low, _: low, "say": lambda _: None}
    return youtube.Gate(error=library.YouTubeStopped, clock=clock, sleep=clock.sleep, **quiet, **more)


class FakeYtdlp:
    """yt-dlp as the library runs it: writes the files its `-o` asks for, or fails with `err`."""

    def __init__(self, code=0, err="", captions=True, info=None):
        self.code, self.err, self.captions = code, err, captions
        self.info = {"title": "A talk", "view_count": 7} if info is None else info
        self.calls: list[list[str]] = []

    def __call__(self, argv, cwd=None):
        self.calls.append(list(argv))
        if "yt-dlp" not in argv:
            return library.Ran(tuple(argv), 1, "", "no second route here")
        if self.code == 0:
            folder = Path(argv[argv.index("-o") + 1]).parent
            (folder / "abc123.info.json").write_text(json.dumps(self.info), encoding="utf-8")
            if self.captions:
                (folder / "abc123.en.vtt").write_text(VTT, encoding="utf-8")
        return library.Ran(tuple(argv), self.code, "", self.err)


def run(tmp_path, runner, *args):
    root = tmp_path / "research"
    root.mkdir(exist_ok=True)
    return library.main(["transcript", *args, "--root", str(root)], runner=runner)


def lines(tmp_path):
    log = tmp_path / "state" / "research-library" / "youtube" / "log.jsonl"
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


# -- the queue -----------------------------------------------------------------------------------


def test_turns_are_spaced_by_the_gap_and_logged(clock, tmp_path):
    with gate_at(clock).turn("one"):
        pass
    with gate_at(clock).turn("two"):  # another session: another Gate, the same record
        pass
    assert clock.slept == [youtube.GAP]
    assert [(line["what"], line["outcome"]) for line in lines(tmp_path)] == [("one", "asked"), ("two", "asked")]


def test_a_second_session_waits_while_the_first_holds_the_queue(clock):
    held = gate_at(clock).turn("first")
    held.__enter__()

    def sleep(seconds):
        clock.sleep(seconds)
        if seconds == youtube.LOCK_POLL:
            held.__exit__(None, None, None)

    second = gate_at(clock)
    second.sleep = sleep
    with second.turn("second"):
        pass
    assert clock.slept == [youtube.LOCK_POLL, youtube.GAP - 0]


def test_the_day_has_a_cap_that_frees_itself(clock):
    gate = gate_at(clock)
    with gate.turn("many", cost=youtube.DAY_CAP):
        pass
    with pytest.raises(library.YouTubeStopped, match="day's YouTube cap"), gate.turn("one more"):
        pytest.fail("asked past the cap")
    clock.now += youtube.DAY
    with gate.turn("tomorrow"):
        pass


def captions(gate, count):
    for _ in range(count):
        with gate.turn("transcript", captions=True):
            pass


def test_captions_stop_after_a_batch_and_after_the_days_two(clock):
    gate = gate_at(clock)
    captions(gate, youtube.CAPTION_BATCH)
    with pytest.raises(library.YouTubeStopped, match="a batch of 30 is full"):
        captions(gate_at(clock), 1)  # another session, the same record
    with gate.turn("a search"):  # everything else goes on
        pass
    clock.now += youtube.CAPTION_PAUSE
    captions(gate, youtube.CAPTION_BATCH)
    clock.now += youtube.CAPTION_PAUSE
    with pytest.raises(library.YouTubeStopped, match="60 of 60 used"):
        captions(gate, 1)
    assert gate.status()["captions_today"] == youtube.CAPTION_DAY_CAP
    clock.now += youtube.DAY
    captions(gate, 1)


def test_a_transcript_counts_as_a_caption_download(tmp_path):
    assert run(tmp_path, FakeYtdlp(), VIDEO) == 0
    assert library.youtube_gate().status()["captions_today"] == 1


def test_a_refusal_stops_every_session_and_a_second_one_for_the_day(clock):
    def refused():
        with pytest.raises(library.YouTubeStopped, match="YOUTUBE REFUSED"), gate_at(clock).turn("x") as turn:
            turn.refused("HTTP Error 429")

    refused()
    with pytest.raises(library.YouTubeStopped), gate_at(clock).turn("another session"):
        pytest.fail("asked after a refusal")
    clock.now += youtube.FIRST_BACKOFF
    refused()
    clock.now += youtube.FIRST_BACKOFF
    with pytest.raises(library.YouTubeStopped), gate_at(clock).turn("still the same day"):
        pytest.fail("asked after a second refusal")
    clock.now += youtube.DAY
    with gate_at(clock).turn("next day"):
        pass


def test_a_record_that_cannot_be_read_stops_the_queue(clock, tmp_path):
    state = tmp_path / "state" / "research-library" / "youtube"
    state.mkdir(parents=True)
    (state / "state.json").write_text("{half", encoding="utf-8")
    with pytest.raises(library.YouTubeStopped, match="cannot be read"), gate_at(clock).turn("x"):
        pytest.fail("asked without knowing whether it was refused")


def test_which_addresses_are_youtube():
    for url in (VIDEO, "https://youtu.be/abc", "https://m.youtube.com/x", "https://i.ytimg.com/vi/a/0.jpg"):
        assert youtube.is_youtube(url), url
    for url in ("https://notyoutube.com/", "https://example.org/?u=youtube.com"):
        assert not youtube.is_youtube(url), url


def test_a_title_cannot_stop_the_queue():
    assert not youtube.refusal_line("[info] Too Many Requests: the musical", prefixed=True)
    assert youtube.refusal_line("ERROR: [youtube] abc: Sign in to confirm you're not a bot", prefixed=True)


# -- transcript ----------------------------------------------------------------------------------


def test_a_transcript_asks_one_language_with_no_cookie_and_no_config(tmp_path):
    ytdlp = FakeYtdlp()
    assert run(tmp_path, ytdlp, "https://youtu.be/abc123") == 0
    (argv,) = ytdlp.calls
    assert argv[argv.index("--sub-langs") + 1] == "en"
    assert {"--ignore-config", "--no-cookies", "--no-cookies-from-browser"} <= set(argv)
    assert argv[-1] == VIDEO
    assert [line["outcome"] for line in lines(tmp_path)] == ["asked"]


def test_a_transcript_is_never_fetched_twice(tmp_path):
    assert run(tmp_path, FakeYtdlp(), VIDEO) == 0
    shutil.rmtree(tmp_path / "research" / "pages" / "youtube.com--abc123")
    again = FakeYtdlp()
    assert run(tmp_path, again, "https://youtu.be/abc123") == 0
    assert again.calls == []


def test_no_captions_is_an_answer_that_is_kept(tmp_path, capsys):
    first, again = FakeYtdlp(captions=False), FakeYtdlp()
    assert run(tmp_path, first, VIDEO) == 1
    assert run(tmp_path, again, VIDEO) == 1
    assert len(first.calls) == 1  # no second route for a video with none
    assert again.calls == []
    assert "not asked again" in capsys.readouterr().err


@pytest.mark.parametrize(
    "ytdlp",
    [
        FakeYtdlp(code=1, err="ERROR: Unable to download video subtitles for 'en': HTTP Error 429: Too Many Requests"),
        FakeYtdlp(captions=False, err="WARNING: Unable to download webpage: HTTP Error 429"),
    ],
    ids=["failed", "warned-and-exited-0"],
)
def test_a_refusal_is_loud_and_nothing_goes_round_it(tmp_path, capsys, ytdlp):
    assert run(tmp_path, ytdlp, VIDEO) == library.YOUTUBE_STOPPED
    assert len(ytdlp.calls) == 1  # no second route
    assert "YOUTUBE REFUSED" in capsys.readouterr().err
    other = FakeYtdlp()
    assert run(tmp_path, other, "https://youtu.be/zzz999") == library.YOUTUBE_STOPPED
    assert other.calls == []


@pytest.mark.parametrize(
    "args",
    [["https://www.youtube.com/@channel/videos"], [VIDEO, "--lang", "en.*"], [VIDEO, "--lang", "en,de"]],
    ids=["a-channel", "a-pattern", "two-languages"],
)
def test_a_transcript_refuses_what_would_ask_for_many(tmp_path, args):
    ytdlp = FakeYtdlp()
    assert run(tmp_path, ytdlp, *args) == 1
    assert ytdlp.calls == []


# -- every other fetch ---------------------------------------------------------------------------


class Opener:
    def __init__(self, status=200):
        self.status, self.asked = status, []

    def __call__(self, request, timeout=0):
        self.asked.append(request.full_url)
        if self.status != 200:
            raise urllib.error.HTTPError(request.full_url, self.status, "no", email.message.Message(), io.BytesIO())
        return io.BytesIO(b"body")


def test_a_youtube_fetch_waits_its_turn(clock):
    opener = Opener()
    fetch = library.LiveFetcher(opener=opener)
    fetch("https://i.ytimg.com/vi/a/0.jpg")
    fetch("https://i.ytimg.com/vi/b/0.jpg")
    assert clock.slept == [youtube.GAP]


def test_a_429_on_a_youtube_fetch_is_asked_once_and_stops_the_queue(clock):
    opener = Opener(429)
    fetch = library.LiveFetcher(attempts=6, opener=opener)
    for _ in range(2):
        with pytest.raises(library.YouTubeStopped):
            fetch(VIDEO)
    assert opener.asked == [VIDEO]


def test_a_youtube_page_is_never_opened_in_a_browser(tmp_path):
    def render(url):
        pytest.fail("a browser was opened on YouTube")

    args = library.build_parser().parse_args(["page", VIDEO, "--no-archive", "--root", str(tmp_path)])
    attempts: list[str] = []
    fetch = library.LiveFetcher(opener=Opener(403))
    with pytest.raises(library.YouTubeStopped, match="HTTP 403"):  # a refusal, like a 429
        library.page_copy(args, fetch.get, attempts, raw=False, render=render)
