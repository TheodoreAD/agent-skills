"""`facts`, `videos`, `comments`, `frames` and `audio`: what is asked of YouTube once and kept.

yt-dlp and ffmpeg are a fake runner, the queue has no real sleep and its folders are under
`tmp_path`; nothing reaches the network.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "research-library" / "scripts" / "library.py"
spec = importlib.util.spec_from_file_location("library_youtube_research_script", SCRIPT)
assert spec is not None
assert spec.loader is not None
library = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = library
spec.loader.exec_module(library)
youtube = library.youtube_module()

VIDEO = "https://youtu.be/abc123"


@pytest.fixture(autouse=True)
def _own_queue(monkeypatch, tmp_path):
    places = {"state_dir": tmp_path / "state", "cache_dir": tmp_path / "cache"}
    quiet = {"sleep": lambda _: None, "say": lambda _: None}
    monkeypatch.setattr(library, "youtube_gate", lambda: youtube.Gate(error=library.YouTubeStopped, **places, **quiet))
    monkeypatch.setattr(library.subprocess, "run", lambda *a, **k: pytest.fail(f"shelled out: {a}"))


class Fake:
    """yt-dlp answering `views` for one video or a channel of one, and ffmpeg writing its file."""

    def __init__(self, views=100, err=""):
        self.views, self.err = views, err
        self.calls: list[list[str]] = []

    def info(self, **more):
        return {
            "id": "abc123",
            "title": "An isometric devlog",
            "channel": "Someone",
            "channel_id": "UC1",
            "upload_date": "20260301",
            "view_count": self.views,
            "like_count": 5,
            "description": "our page: https://example.itch.io/game.",
            "tags": ["godot"],
            "formats": [{"url": "expires"}],
        } | more

    def __call__(self, argv, cwd=None):
        self.calls.append(list(argv))
        done = lambda out="", code=0: library.Ran(tuple(argv), code, out, self.err)  # noqa: E731
        if "-frames:v" in argv:
            Path(argv[-1]).write_bytes(b"png")
            return done()
        if "libmp3lame" in argv:
            Path(argv[-1]).write_bytes(b"mp3")
            return done()
        if "--write-subs" in argv:
            work = Path(argv[argv.index("-o") + 1]).parent
            (work / "abc123.en.vtt").write_text(VTT, encoding="utf-8")
            (work / "abc123.info.json").write_text(json.dumps(self.info()), encoding="utf-8")
            return done()
        if "-f" in argv and argv[argv.index("-f") + 1] == "ba":
            folder = Path(argv[argv.index("-o") + 1]).parent
            (folder / "abc123.webm").write_bytes(b"sound")
            (folder / "abc123.info.json").write_text(json.dumps(self.info(duration=60)), encoding="utf-8")
            return done()
        if "-f" in argv:
            folder = Path(argv[argv.index("-o") + 1]).parent
            (folder / "abc123.mp4").write_bytes(b"video")
            (folder / "abc123.info.json").write_text(json.dumps(self.info()), encoding="utf-8")
            return done()
        if "--flat-playlist" in argv:
            if argv[-1].endswith("/shorts"):
                return library.Ran(tuple(argv), 1, "", "ERROR: [youtube:tab] This channel does not have a shorts tab")
            flat = {"id": "abc123", "title": "An isometric devlog", "view_count": self.views}
            return done(json.dumps({"channel": "Someone", "channel_id": "UC1", "entries": [flat]}))
        comments = [{"author": "@a", "text": "is this AI?", "like_count": 2, "author_thumbnail": "x"}]
        return done(json.dumps(self.info(comments=comments)))


VTT = """WEBVTT

00:00:05.000 --> 00:00:08.000
so we made

00:00:08.000 --> 00:00:11.000
so we made
the mumble speech

00:00:11.000 --> 00:00:14.000
from our own voices

00:00:40.000 --> 00:00:43.000
mumble<00:00:40.500><c> speech</c> again
"""


def cli(tmp_path, runner, *args):
    (tmp_path / "research").mkdir(exist_ok=True)
    return library.main([*args, "--root", str(tmp_path / "research")], runner=runner)


def entry(tmp_path):
    return tmp_path / "research" / "docs" / "youtube.com--videos"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_facts_keep_everything_that_came_but_the_download_addresses(tmp_path):
    assert cli(tmp_path, Fake(), "facts", VIDEO) == 0
    (reading,) = read(entry(tmp_path) / "videos" / "abc123.json")["readings"]
    assert reading["links"] == ["https://example.itch.io/game"]
    assert reading["tags"] == ["godot"]
    assert reading["read"]
    assert "formats" not in reading


def test_facts_are_read_from_disk_until_refresh_adds_a_reading(tmp_path, capsys):
    assert cli(tmp_path, Fake(), "facts", VIDEO) == 0
    again = Fake(views=900)
    assert cli(tmp_path, again, "facts", VIDEO) == 0
    assert again.calls == []
    assert cli(tmp_path, again, "facts", VIDEO, "--refresh") == 0
    readings = read(entry(tmp_path) / "videos" / "abc123.json")["readings"]
    assert [r["view_count"] for r in readings] == [100, 900]
    assert len((entry(tmp_path) / "counts.tsv").read_text(encoding="utf-8").splitlines()) == 3
    capsys.readouterr()
    assert cli(tmp_path, Fake(), "videos", "--channel", "some", "--grep", "isometric", "--json") == 0
    (video,) = json.loads(capsys.readouterr().out)["videos"]
    assert (video["views"], video["gained"]) == (900, 800)


def test_a_channel_is_listed_once_and_flat(tmp_path, capsys):
    first = Fake()
    assert cli(tmp_path, first, "facts", "https://www.youtube.com/@someone") == 0
    assert [call[-1].rsplit("/", 1)[1] for call in first.calls] == ["videos", "shorts"]
    again = Fake()
    assert cli(tmp_path, again, "facts", "https://www.youtube.com/@someone/videos") == 0
    assert again.calls == []
    capsys.readouterr()
    assert cli(tmp_path, again, "videos", "--channel", "someone", "--json") == 0
    assert [v["id"] for v in json.loads(capsys.readouterr().out)["videos"]] == ["abc123"]


def test_a_search_is_flat_and_counted_by_the_page(tmp_path):
    fake = Fake()
    assert cli(tmp_path, fake, "facts", "--search", "Iso Devlog", "--count", "45") == 0
    (argv,) = fake.calls
    assert argv[-1] == "ytsearch45:Iso Devlog"
    assert "--flat-playlist" in argv
    state = read(tmp_path / "state" / "state.json")
    assert [cost for _, cost in state["spent"]] == [3]


def test_comments_are_kept_with_the_video(tmp_path):
    fake = Fake()
    assert cli(tmp_path, fake, "comments", VIDEO, "--max", "40") == 0
    assert "youtube:max_comments=40,all,0,0;comment_sort=top" in fake.calls[0]
    (reading,) = read(entry(tmp_path) / "comments" / "abc123.json")["readings"]
    assert reading["comments"] == [{"author": "@a", "text": "is this AI?", "like_count": 2}]
    assert (entry(tmp_path) / "videos" / "abc123.json").is_file()
    again = Fake()
    assert cli(tmp_path, again, "comments", VIDEO) == 0
    assert again.calls == []


def test_frames_download_once_and_record_their_source(tmp_path, monkeypatch):
    monkeypatch.setattr(library.shutil, "which", lambda _: "ffmpeg")
    fake = Fake()
    assert cli(tmp_path, fake, "frames", VIDEO, "--at", "0:05,42.5") == 0
    target = tmp_path / "research" / "assets" / "youtube.com--abc123"
    assert sorted(p.name for p in target.glob("*.png")) == ["t00005.00s.png", "t00042.50s.png"]
    assert "watch?v=abc123 at 5.0 s" in (target / "MANIFEST.tsv").read_text(encoding="utf-8")
    assert "study only" in (target / "SOURCE.md").read_text(encoding="utf-8")
    again = Fake()
    assert cli(tmp_path, again, "frames", VIDEO, "--at", "7") == 0
    assert not any("-f" in call for call in again.calls)  # the video was kept
    assert library.check_entry(again, tmp_path / "research", target)["findings"] == []


def sound(tmp_path):
    return tmp_path / "research" / "assets" / "youtube.com--abc123"


@pytest.fixture
def _ffmpeg(monkeypatch):
    monkeypatch.setattr(library.shutil, "which", lambda _: "ffmpeg")


def cuts(fake):
    return [(c[c.index("-ss") + 1], c[c.index("-t") + 1]) for c in fake.calls if "libmp3lame" in c]


@pytest.mark.usefixtures("_ffmpeg")
def test_audio_is_kept_as_served_and_asked_once(tmp_path, capsys):
    fake = Fake()
    assert cli(tmp_path, fake, "audio", VIDEO) == 0
    (argv,) = fake.calls  # no re-encoding step
    assert argv[argv.index("--fixup") + 1] == "never"
    assert "-x" not in argv
    target = sound(tmp_path)
    assert (target / "audio.webm").read_bytes() == b"sound"
    assert "never in a repo" in (target / "SOURCE.md").read_text(encoding="utf-8")
    assert "the audio stream as served" in (target / "MANIFEST.tsv").read_text(encoding="utf-8")
    assert "5 bytes, 1 request" in capsys.readouterr().out
    state = read(tmp_path / "state" / "state.json")
    assert [cost for _, cost in state["spent"]] == [1]
    again = Fake()
    assert cli(tmp_path, again, "audio", VIDEO) == 0
    assert again.calls == []
    assert library.check_entry(again, tmp_path / "research", target)["findings"] == []


@pytest.mark.usefixtures("_ffmpeg")
def test_audio_cuts_spans_and_a_single_time_as_mp3(tmp_path):
    fake = Fake()
    assert cli(tmp_path, fake, "audio", VIDEO, "--at", "0:05-0:12,0:59") == 0
    assert cuts(fake) == [("5.0", "7.00"), ("57.0", "3.00")]  # the second is cut off at the video's end
    assert sorted(p.name for p in sound(tmp_path).glob("*.mp3")) == [
        "a00005.00-00012.00s.mp3",
        "a00057.00-00060.00s.mp3",
    ]


@pytest.mark.usefixtures("_ffmpeg")
def test_audio_finds_a_phrase_in_the_captions_and_plays_it(tmp_path, monkeypatch, capsys):
    played = []
    monkeypatch.setattr(library, "_play", lambda _runner, path: played.append(path.name))
    fake = Fake()
    assert cli(tmp_path, fake, "audio", VIDEO, "--find", "Mumble, speech!", "--play") == 0
    assert cuts(fake) == [("7.0", "5.00")]
    assert played == ["a00007.00-00012.00s.mp3"]
    assert "also said at: 0:39.0" in capsys.readouterr().out
    again = Fake()
    assert cli(tmp_path, again, "audio", VIDEO, "--find", "made the mumble") == 0  # across two lines
    assert [c for c in again.calls if "libmp3lame" not in c] == []


def test_a_phrase_nobody_says_downloads_no_sound(tmp_path):
    fake = Fake()
    assert cli(tmp_path, fake, "audio", VIDEO, "--find", "granular synthesis") == 1
    assert not any("ba" in call for call in fake.calls)


@pytest.mark.usefixtures("_ffmpeg")
@pytest.mark.parametrize("at", ["0:12-0:05", "nonsense", "", "2:00"])
def test_audio_refuses_a_span_that_cannot_be_cut(tmp_path, at):
    assert cli(tmp_path, Fake(), "audio", VIDEO, "--at", at) == 1
    assert list(sound(tmp_path).glob("*.mp3")) == []


@pytest.mark.usefixtures("_ffmpeg")
def test_frames_and_audio_share_one_record(tmp_path):
    assert cli(tmp_path, Fake(), "audio", VIDEO) == 0
    assert cli(tmp_path, Fake(), "frames", VIDEO, "--at", "1") == 0
    manifest = (sound(tmp_path) / "MANIFEST.tsv").read_text(encoding="utf-8")
    assert "the audio stream as served" in manifest
    assert "t00001.00s.png" in manifest
    assert "frames and sound" in (sound(tmp_path) / "SOURCE.md").read_text(encoding="utf-8")


@pytest.mark.usefixtures("_ffmpeg")
@pytest.mark.parametrize("command", [["audio", VIDEO], ["frames", VIDEO, "--at", "1"]])
def test_only_a_download_brings_the_challenge_solver_and_runtime(tmp_path, command):
    fake = Fake()
    assert cli(tmp_path, fake, *command) == 0
    assert fake.calls[0][:4] == ["uvx", "--from", "yt-dlp[default,deno]", "yt-dlp"]
    facts = Fake()
    assert cli(tmp_path, facts, "facts", VIDEO, "--refresh") == 0
    assert facts.calls[0][:2] == ["uvx", "yt-dlp"]


def test_a_403_on_a_download_closes_the_queue_and_keeps_what_was_said(tmp_path):
    said = "WARNING: something before\nERROR: unable to download video data: HTTP Error 403: Forbidden"
    assert cli(tmp_path, Fake(err=said), "audio", VIDEO) == library.YOUTUBE_STOPPED
    assert (tmp_path / "state" / "last-download-error.txt").read_text(encoding="utf-8") == said
    other = Fake()
    assert cli(tmp_path, other, "comments", VIDEO) == library.YOUTUBE_STOPPED
    assert other.calls == []
    assert not sound(tmp_path).exists()


@pytest.mark.parametrize(
    "command", [["facts", VIDEO], ["comments", VIDEO], ["frames", VIDEO, "--at", "1"], ["audio", VIDEO]]
)
def test_a_refusal_stops_these_too(tmp_path, command):
    refused = Fake(err="WARNING: [youtube] HTTP Error 429: Too Many Requests")
    assert cli(tmp_path, refused, *command) == library.YOUTUBE_STOPPED
    other = Fake()
    assert cli(tmp_path, other, "facts", "https://www.youtube.com/@x") == library.YOUTUBE_STOPPED
    assert other.calls == []
