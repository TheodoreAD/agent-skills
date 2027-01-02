"""`watch`: a question to the Gemini API about a video, on the free quota only.

The API, the key and yt-dlp are fakes; nothing reaches the network or the credential store.
"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "research-library" / "scripts" / "library.py"
spec = importlib.util.spec_from_file_location("library_watch_script", SCRIPT)
assert spec is not None
assert spec.loader is not None
library = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = library
spec.loader.exec_module(library)
youtube = library.youtube_module()
gemini = library.gemini_video()

VIDEO = "abc123def45"
KEY = "not-a-real-key"
NOW = 1_800_000_000.0


class Api:
    """Gemini: one status and body for every request."""

    def __init__(self, status=200, **reply):
        self.status = status
        ok = {
            "status": "completed",
            "steps": [{"type": "model_output", "content": [{"type": "text", "text": "Dithering."}]}],
        }
        self.reply = (ok if status == 200 else {}) | reply
        self.sent: list[tuple[str, dict[str, str], dict[str, object]]] = []

    def __call__(self, url, headers, body):
        self.sent.append((url, dict(headers), json.loads(body)))
        return self.status, json.dumps(self.reply).encode()


class Ytdlp:
    def __init__(self, **facts):
        self.facts = {"id": VIDEO, "title": "Devlog", "duration": 600, "availability": "public"} | facts
        self.calls = 0

    def __call__(self, argv, cwd=None):
        self.calls += 1
        return library.Ran(tuple(argv), 0, json.dumps(self.facts), "")


@pytest.fixture
def clock():
    return [NOW]


@pytest.fixture(autouse=True)
def _own_records(monkeypatch, tmp_path, clock):
    (tmp_path / "research").mkdir()
    quiet = {"sleep": lambda _: None, "say": lambda _: None}
    places = {"state_dir": tmp_path / "queue", "cache_dir": tmp_path / "cache"}
    monkeypatch.setattr(library, "youtube_gate", lambda: youtube.Gate(error=library.YouTubeStopped, **places, **quiet))
    monkeypatch.setattr(
        library, "gemini_quota", lambda: gemini.Quota(tmp_path / "gemini", clock=lambda: clock[0], **quiet)
    )
    monkeypatch.setattr(library.subprocess, "run", lambda *a, **k: pytest.fail(f"shelled out: {a}"))


def use(monkeypatch, api, key=lambda: KEY):
    real = gemini.ask
    monkeypatch.setattr(gemini, "ask", lambda *a, **k: real(*a, **k, send=api, key=key))
    return api


def watch(tmp_path, *args, runner=None, video=VIDEO, question="How is the water drawn?"):
    argv = ["watch", video, question, *args, "--root", str(tmp_path / "research")]
    return library.main(argv, runner=runner or Ytdlp())


def answers(tmp_path):
    return tmp_path / "research" / "docs" / "youtube.com--videos" / "answers" / f"{VIDEO}.json"


def test_asks_once_keeps_the_answer_and_reads_it_from_disk(monkeypatch, tmp_path, capsys):
    api, runner = use(monkeypatch, Api()), Ytdlp()
    assert watch(tmp_path, "--start", "1:00", "--end", "2:30", runner=runner) == 0
    assert watch(tmp_path, "--start", "60", "--end", "150", runner=runner) == 0
    assert len(api.sent) == 1
    assert runner.calls == 1
    assert "Dithering." in capsys.readouterr().out
    assert json.loads(answers(tmp_path).read_text(encoding="utf-8"))["readings"][0]["seconds"] == 90


def test_sends_the_video_address_and_the_question_and_nothing_else(monkeypatch, tmp_path):
    api = use(monkeypatch, Api())
    assert watch(tmp_path, "--start", "5", video=f"https://youtu.be/{VIDEO}?list=PLmine&t=3") == 0
    url, headers, body = api.sent[0]
    assert url == gemini.ENDPOINT
    assert headers["x-goog-api-key"] == KEY
    assert body == {
        "model": "gemini-3.5-flash-lite",
        "store": False,
        "input": [
            {
                "type": "video",
                "uri": f"https://www.youtube.com/watch?v={VIDEO}",
                "resolution": "high",
                "processing": {"type": "static", "content_layers": ["frames"], "start_offset": "5s"},
            },
            {"type": "text", "text": "How is the water drawn?"},
        ],
    }


def test_the_key_is_never_shown_or_kept(monkeypatch, tmp_path, capsys):
    use(monkeypatch, Api(400, error={"code": "invalid_request", "message": f"bad key {KEY}"}))
    assert watch(tmp_path) == 1
    printed = capsys.readouterr()
    assert KEY not in printed.out + printed.err
    assert all(KEY not in p.read_text(encoding="utf-8", errors="replace") for p in tmp_path.rglob("*.json*"))


def ran(code, out="", err=""):
    return lambda argv, **_: subprocess.CompletedProcess(argv, code, out, err)


def test_no_key_prints_the_command_that_stores_one(monkeypatch, tmp_path, capsys):
    api = use(monkeypatch, Api(), key=lambda: gemini.read_key(ran(3)))
    assert watch(tmp_path) == library.NO_KEY
    assert "keyring set gemini-api api-key" in capsys.readouterr().err
    assert api.sent == []


def test_the_key_is_read_from_the_store_and_never_an_argument():
    seen = []

    def run(argv, **kwargs):
        seen.extend(argv)
        return subprocess.CompletedProcess(argv, 0, f"{KEY}\n", "")

    assert gemini.read_key(run) == KEY
    assert KEY not in " ".join(seen)


def test_a_locked_or_missing_store_says_so():
    def hangs(argv, **_):
        raise subprocess.TimeoutExpired(argv, 1)

    for run in (ran(4), hangs):
        with pytest.raises(gemini.NoKey, match="credential store"):
            gemini.read_key(run)


@pytest.mark.parametrize(
    ("status", "error", "says", "later"),
    [
        (429, {"code": "rate_limit_exceeded"}, "RATE LIMIT (a rate limit)", 3601),
        (429, {"code": "quota_exceeded"}, "RATE LIMIT (the day's quota)", 86401),
    ],
)
def test_a_limit_stops_every_question_and_is_not_retried(
    monkeypatch, tmp_path, capsys, clock, status, error, says, later
):
    api = use(monkeypatch, Api(status, error=error))
    assert watch(tmp_path) == library.GEMINI_STOPPED
    assert says in capsys.readouterr().err
    assert watch(tmp_path, question="another") == library.GEMINI_STOPPED
    assert len(api.sent) == 1
    clock[0] += later
    assert watch(tmp_path) == library.GEMINI_STOPPED
    assert len(api.sent) == 2


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (402, {"code": "payment_required", "message": "Your Prepay credit balance is depleted."}),
        (429, {"status": "RESOURCE_EXHAUSTED", "message": "spend limit reached"}),
        (400, {"status": "FAILED_PRECONDITION", "message": "enable billing"}),
    ],
)
def test_a_payment_answer_stops_until_a_person_clears_it(monkeypatch, tmp_path, capsys, clock, status, error):
    api = use(monkeypatch, Api(status, error=error))
    assert watch(tmp_path) == library.GEMINI_STOPPED
    assert "billing" in capsys.readouterr().err.lower()
    clock[0] += 40 * 86400
    assert watch(tmp_path) == library.GEMINI_STOPPED
    assert len(api.sent) == 1


def test_a_paid_tier_answer_is_named_and_stops_the_next(monkeypatch, tmp_path, capsys):
    api = use(monkeypatch, Api(service_tier="priority"))
    assert watch(tmp_path) == 0
    assert "PAID TIER" in capsys.readouterr().err
    assert watch(tmp_path, question="another") == library.GEMINI_STOPPED
    assert len(api.sent) == 1


def test_stops_before_the_days_eight_hours(monkeypatch, tmp_path, capsys, clock):
    api = use(monkeypatch, Api())
    long = Ytdlp(duration=5 * 3600)
    assert watch(tmp_path, runner=long) == 0
    assert watch(tmp_path, question="another", runner=long) == library.GEMINI_STOPPED
    assert "5.00 of 8 hours" in capsys.readouterr().err
    assert watch(tmp_path, "--end", str(3 * 3600), question="another", runner=long) == 0
    assert len(api.sent) == 2
    clock[0] += 86401
    assert watch(tmp_path, question="a third", runner=long) == 0


def test_refuses_while_the_youtube_queue_is_stopped_but_answers_from_disk(monkeypatch, tmp_path):
    api = use(monkeypatch, Api())
    assert watch(tmp_path) == 0
    with pytest.raises(library.YouTubeStopped), library.youtube_gate().turn("x") as turn:
        turn.refused("HTTP Error 429")
    assert watch(tmp_path, question="another") == library.YOUTUBE_STOPPED
    assert watch(tmp_path) == 0
    assert len(api.sent) == 1


@pytest.mark.parametrize("facts", [{"availability": "unlisted"}, {"availability": "private"}, {"duration": None}])
def test_sends_only_a_public_video_of_known_length(monkeypatch, tmp_path, facts):
    api = use(monkeypatch, Api())
    assert watch(tmp_path, runner=Ytdlp(**facts)) == 1
    assert api.sent == []


def test_a_paid_model_cannot_be_named(tmp_path):
    with pytest.raises(SystemExit):
        watch(tmp_path, "--model", "gemini-4-neon")


def test_an_incomplete_answer_is_not_taken_as_the_answer(monkeypatch, tmp_path, capsys):
    api = use(monkeypatch, Api())
    api.reply["status"] = "incomplete"
    assert watch(tmp_path) == 0
    assert "INCOMPLETE" in capsys.readouterr().out
    assert watch(tmp_path) == 0
    assert len(api.sent) == 2
