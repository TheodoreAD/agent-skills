"""`facts`, `videos`, `comments` and `frames`: what is asked of YouTube once and kept.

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


@pytest.mark.parametrize("command", [["facts", VIDEO], ["comments", VIDEO], ["frames", VIDEO, "--at", "1"]])
def test_a_refusal_stops_these_too(tmp_path, command):
    refused = Fake(err="WARNING: [youtube] HTTP Error 429: Too Many Requests")
    assert cli(tmp_path, refused, *command) == library.YOUTUBE_STOPPED
    other = Fake()
    assert cli(tmp_path, other, "facts", "https://www.youtube.com/@x") == library.YOUTUBE_STOPPED
    assert other.calls == []
