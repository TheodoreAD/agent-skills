"""`library.py wiki --images`, `wiki-info` and the file filters, against a fake MediaWiki API.

No network: the API is a callable handed to `cmd_wiki` as its fetcher, and the files are a dict of
bytes handed to it as the byte fetcher. The real-wiki runs are recorded in the plan, not here.
"""

# pyright: reportAny=false, reportExplicitAny=false
# pyrefly: ignore-errors[explicit-any]

import argparse
import hashlib
import importlib.util
import json
import sys
import urllib.error
import urllib.parse
from email.message import Message
from pathlib import Path
from typing import Any, final

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "skills" / "research-library" / "scripts" / "library.py"


def _load():
    spec = importlib.util.spec_from_file_location("library_script_wiki_files", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


library = _load()


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError(f"a test reached the network: {args!r}")

    monkeypatch.setattr(library.urllib.request, "urlopen", refuse)
    monkeypatch.setattr(library.subprocess, "run", refuse)


def make_store(tmp_path: Path) -> Path:
    for bucket in library.BUCKETS:
        (tmp_path / bucket).mkdir(parents=True)
    return tmp_path


def png(seed: int, size: int = 120) -> bytes:
    return b"\x89PNG\r\n" + bytes([seed]) * size


def image(
    name: str, data: bytes, *, width: int = 32, height: int = 32, mime: str = "image/png", **extra
) -> dict[str, Any]:
    return {
        "title": f"File:{name}",
        "url": f"https://img.example.org/{name}",
        "size": len(data),
        "width": width,
        "height": height,
        "mime": mime,
        "sha1": hashlib.sha1(data).hexdigest(),
        "timestamp": "2026-12-01T00:00:00Z",
        "descriptionurl": f"https://wiki.example.org/wiki/File:{name}",
        **extra,
    }


SPRITE, TILES, SHOT = png(1), png(2, 300), png(3, 900)
FILES = {
    "Hero sprite.png": (SPRITE, {}),
    "Tileset forest.png": (TILES, {"width": 256, "height": 128}),
    "Site logo.png": (png(4), {"width": 200, "height": 60}),
    "Tiny.png": (png(5, 20), {"width": 8, "height": 8}),
    "Hero sprite copy.png": (SPRITE, {}),
    "Theme.ogg": (b"OggS" + b"\0" * 50, {"mime": "audio/ogg"}),
    "Screenshot 01.png": (SHOT, {"width": 640, "height": 480}),
}


@final
class FakeWiki:
    """A MediaWiki API with a few files, `batch` listed per request, and licences on some file pages."""

    def __init__(self, files=None, batch: int = 3, rate_limit_after: int | None = None):
        self.files = dict(FILES if files is None else files)
        self.batch = batch
        self.calls: list[dict[str, str]] = []
        self.downloads: list[str] = []
        self.rate_limit_after = rate_limit_after
        self.bytes_for = {f"https://img.example.org/{n}": d for n, (d, _) in self.files.items()}
        self.corrupt: set[str] = set()

    def records(self) -> list[dict[str, Any]]:
        # pyrefly: ignore[bad-argument-type]
        return [image(n, d, **extra) for n, (d, extra) in self.files.items()]  # pyright: ignore[reportArgumentType]

    def __call__(self, url: str):
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        self.calls.append(query)
        body: dict[str, Any] = {}
        if "meta" in query:
            body = {
                "query": {
                    "general": {"sitename": "Fake Wiki", "generator": "MediaWiki 1.43", "articlepath": "/wiki/$1"},
                    "statistics": {"articles": 2, "pages": 9, "images": len(self.files), "edits": 40},
                    "rightsinfo": {
                        "text": "Creative Commons Attribution-ShareAlike 3.0",
                        "url": "https://cc.example/3.0",
                    },
                }
            }
        elif query.get("list") == "allimages":
            start = int(query.get("aicontinue", "0"))
            chunk = self.records()[start : start + self.batch]
            body = {
                "query": {
                    "allimages": [
                        {k: v for k, v in r.items() if k != "extmetadata"} | {"descriptionurl": r["descriptionurl"]}
                        for r in chunk
                    ]
                }
            }
            if start + self.batch < len(self.files):
                body["continue"] = {"aicontinue": str(start + self.batch), "continue": "-||"}
        elif query.get("generator") == "categorymembers" and query.get("gcmnamespace") == "6":
            wanted = [r for r in self.records() if "sprite" in r["title"].lower()]
            pages = [
                {
                    "title": r["title"],
                    "imageinfo": [
                        {
                            "url": r["url"],
                            "size": r["size"],
                            "width": r["width"],
                            "height": r["height"],
                            "mime": r["mime"],
                            "sha1": r["sha1"],
                            "timestamp": r["timestamp"],
                            "descriptionurl": r["descriptionurl"],
                            "extmetadata": {"LicenseShortName": {"value": "CC0"}},
                        }
                    ],
                }
                for r in wanted
            ]
            body = {"query": {"pages": pages}}
        elif "titles" in query and query.get("prop") == "imageinfo|revisions":
            pages = []
            for title in query["titles"].split("|"):
                text = (
                    "== Licensing ==\nCC BY 4.0 by the artist"
                    if "Tileset" in title
                    else "{{Fairuse}}"
                    if "Screenshot" in title
                    else ""
                )
                ext = (
                    {"LicenseShortName": {"value": "<b>PD</b>"}, "Artist": {"value": "<a>Ada</a>"}}
                    if "Hero sprite.png" in title
                    else {}
                )
                pages.append(
                    {
                        "title": title,
                        "imageinfo": [{"extmetadata": ext}],
                        "revisions": [{"slots": {"main": {"content": text}}}],
                    }
                )
            body = {"query": {"pages": pages}}
        elif query.get("generator") == "allpages":
            pages = [
                {
                    "pageid": 1,
                    "title": "Main Page",
                    "revisions": [
                        {"revid": 7, "timestamp": "2026-12-01T00:00:00Z", "slots": {"main": {"content": "hello"}}}
                    ],
                }
            ]
            body = {"query": {"pages": pages}}
        return library.Fetched(url, 200, json.dumps(body).encode(), "application/json")

    def get_bytes(self, url: str) -> bytes:
        self.downloads.append(url)
        if self.rate_limit_after is not None and len(self.downloads) > self.rate_limit_after:
            raise urllib.error.HTTPError(url, 429, "slow down", Message(), None)
        data = self.bytes_for[url]
        return data + b"x" if url in self.corrupt else data


def args(store: Path, **extra) -> argparse.Namespace:
    base = {
        "root": str(store),
        "url": "https://wiki.example.org/",
        "name": None,
        "note": None,
        "limit": None,
        "max": 20_000,
        "namespace": 0,
        "resume": False,
        "dry_run": False,
        "json": True,
        "images": True,
        "no_pages": True,
        "select": "all",
    }
    return argparse.Namespace(**{**base, **extra})


def run(store: Path, wiki: FakeWiki, **extra) -> dict[str, Any]:
    return library.cmd_wiki(args(store, **extra), None, fetch=wiki, fetch_bytes=wiki.get_bytes)


def rows(entry: Path) -> list[dict[str, str]]:
    lines = (entry / "FILES.tsv").read_text(encoding="utf-8").splitlines()
    header = lines[0].split("\t")
    return [dict(zip(header, line.split("\t"), strict=True)) for line in lines[1:]]


def test_images_are_stored_with_a_row_each_and_the_licence_the_wiki_gives(tmp_path):
    store = make_store(tmp_path)
    wiki = FakeWiki()
    payload = run(store, wiki, mime=["image/"])
    entry = store / "docs" / "wiki.example.org--wiki"
    by_title = {r["title"]: r for r in rows(entry)}
    assert payload["finished"] is True
    assert (entry / "files" / "Hero_sprite.png").read_bytes() == SPRITE
    # the duplicate is not stored twice, the ogg is out by mime under the default, kept under image/ only
    assert "File:Hero sprite copy.png" not in by_title
    assert payload["files"]["duplicates"] == 1
    hero = by_title["File:Hero sprite.png"]
    assert (hero["licence"], hero["use"], hero["artist"]) == ("PD", "free-licence-check-file-page", "Ada")
    assert by_title["File:Tileset forest.png"]["licence"].startswith("file page says: CC BY 4.0")
    assert by_title["File:Tileset forest.png"]["use"] == "study-only"
    assert by_title["File:Screenshot 01.png"]["licence"] == "file page template: Fairuse"
    assert by_title["File:Site logo.png"]["licence"] == "unknown"
    assert hero["sha1"] == hashlib.sha1(SPRITE).hexdigest()
    assert hero["description_url"].endswith("File:Hero sprite.png")


def test_the_entry_records_the_wikis_licence_and_says_study_only(tmp_path):
    store = make_store(tmp_path)
    run(store, FakeWiki())
    entry = store / "docs" / "wiki.example.org--wiki"
    source = (entry / "SOURCE.md").read_text(encoding="utf-8")
    assert "license: Creative Commons Attribution-ShareAlike 3.0" in source
    assert "study only, not for shipping" in source
    assert "files: 5" in source
    site = json.loads((entry / "WIKI.json").read_text(encoding="utf-8"))
    assert site["licence_url"] == "https://cc.example/3.0"
    assert site["files"] == 7


def test_the_default_mime_filter_leaves_audio_out(tmp_path):
    store = make_store(tmp_path)
    payload = run(store, FakeWiki())
    assert payload["files"]["refused"] == {"mime": 1}
    assert not (store / "docs" / "wiki.example.org--wiki" / "files" / "Theme.ogg").exists()


def test_select_art_leaves_out_furniture_and_tiny_files(tmp_path):
    store = make_store(tmp_path)
    payload = run(store, FakeWiki(), select="art")
    stored = {r["title"] for r in rows(store / "docs" / "wiki.example.org--wiki")}
    assert stored == {"File:Hero sprite.png", "File:Tileset forest.png", "File:Screenshot 01.png"}
    assert payload["files"]["refused"] == {"furniture": 1, "too-small-side": 1, "mime": 1}


@pytest.mark.parametrize(
    ("rule", "image_record", "why"),
    [
        ({"min_side": 16}, {"width": 8, "height": 40}, "too-small-side"),
        ({"min_bytes": 500}, {"size": 100}, "too-small-bytes"),
        ({"max_bytes": 50}, {"size": 100}, "too-big"),
        ({}, {"mime": "image/svg+xml"}, "mime"),
        ({"art": True}, {"title": "File:Wiki.png"}, "furniture"),
        ({"art": True}, {"title": "File:Zzz.png", "width": 20, "height": 20}, "not-art"),
        ({"art": True}, {"title": "File:Zzz.png", "width": 200, "height": 200}, ""),
        ({"art": True}, {"title": "File:Orc sprite.png", "width": 20, "height": 20}, ""),
    ],
)
def test_file_rules_name_their_refusal(rule, image_record, why):
    base = {"title": "File:A.png", "mime": "image/png", "size": 100, "width": 32, "height": 32}
    assert library.WikiFileRules(**rule).refusal(base | image_record) == why


def test_a_stopped_run_resumes_and_a_finished_one_downloads_nothing(tmp_path):
    store = make_store(tmp_path)
    first = run(store, FakeWiki(), max_images=2)
    entry = store / "docs" / "wiki.example.org--wiki"
    assert first["files"]["stored"] == 2
    assert first["files"]["stopped"] == "--max-images 2 reached"
    assert first["finished"] is False
    assert (entry / ".wiki-files-continue.json").is_file()
    wiki = FakeWiki()
    second = run(store, wiki, resume=True)
    assert second["finished"] is True
    assert not (entry / ".wiki-files-continue.json").exists()
    assert len(rows(entry)) == 5
    again = FakeWiki()
    third = run(store, again, resume=True)
    assert third["files"]["stored"] == 0
    assert again.downloads == []
    assert third["files"]["kept"] >= 5


def test_a_download_that_does_not_match_the_wikis_sha1_is_not_kept(tmp_path):
    store = make_store(tmp_path)
    wiki = FakeWiki()
    wiki.corrupt.add("https://img.example.org/Hero sprite.png")
    payload = run(store, wiki)
    assert any("sha1" in line for line in payload["files"]["failed"])
    assert "File:Hero sprite.png" not in {r["title"] for r in rows(store / "docs" / "wiki.example.org--wiki")}


def test_a_429_stops_the_run_and_keeps_where_it_was(tmp_path):
    store = make_store(tmp_path)
    wiki = FakeWiki(rate_limit_after=1)
    payload = run(store, wiki)
    assert payload["files"]["stored"] == 1
    assert "429" in payload["files"]["stopped"]
    assert payload["finished"] is False
    assert (store / "docs" / "wiki.example.org--wiki" / ".wiki-files-continue.json").is_file()
    assert len(wiki.downloads) == 2, "one stored, one refused, and it stopped asking"


def test_max_bytes_stops_before_the_cap_is_passed(tmp_path):
    store = make_store(tmp_path)
    payload = run(store, FakeWiki(), max_bytes=0.0002)  # about 210 bytes: the first file only
    assert payload["files"]["stored"] == 1
    assert "--max-bytes" in payload["files"]["stopped"]


def test_a_category_lists_only_its_files_and_takes_licences_from_the_same_answer(tmp_path):
    store = make_store(tmp_path)
    payload = run(store, FakeWiki(), category=["Sprites"])
    got = rows(store / "docs" / "wiki.example.org--wiki")
    assert [r["title"] for r in got] == ["File:Hero sprite.png"]
    assert got[0]["licence"] == "CC0"
    assert payload["files"]["duplicates"] == 1


def test_dry_run_counts_and_estimates_and_writes_nothing(tmp_path, capsys):
    store = make_store(tmp_path)
    args_ = args(store, dry_run=True, json=False, no_pages=False, select="art")
    payload = library.cmd_wiki(args_, None, fetch=FakeWiki(), fetch_bytes=lambda url: b"")
    plan = payload["plan"]
    assert plan["files_matching"] == 3
    assert plan["files_matching_bytes"] == len(SPRITE) + len(TILES) + len(SHOT)
    assert plan["files_duplicates"] == 1
    assert plan["pages_estimated_bytes"] == len("hello") * 2
    assert not (store / "docs" / "wiki.example.org--wiki").exists()
    assert "would mirror Fake Wiki" in capsys.readouterr().out


def test_dry_run_with_max_images_stops_counting_there(tmp_path):
    store = make_store(tmp_path)
    payload = library.cmd_wiki(args(store, dry_run=True, max_images=1), None, fetch=FakeWiki(), fetch_bytes=bytes)
    assert payload["plan"]["files_matching"] == 1
    assert payload["plan"]["scan_complete"] is False


def test_since_lists_files_by_timestamp_from_that_moment(tmp_path):
    store = make_store(tmp_path)
    wiki = FakeWiki()
    run(store, wiki, since="2026-11-01T00:00:00Z")
    listing = next(c for c in wiki.calls if c.get("list") == "allimages")
    assert (listing["aisort"], listing["aidir"], listing["aistart"]) == ("timestamp", "newer", "2026-11-01T00:00:00Z")


def test_pages_are_left_alone_when_their_revision_is_held(tmp_path):
    store = make_store(tmp_path)
    first = run(store, FakeWiki(), no_pages=False, images=False)
    assert first["written"] == 1
    entry = store / "docs" / "wiki.example.org--wiki"
    assert "wiki/Main_Page" in (entry / "TITLES.tsv").read_text(encoding="utf-8")
    second = run(store, FakeWiki(), no_pages=False, images=False, resume=True)
    assert second["written"] == 0
    assert second["total"] == 1


def test_asking_for_nothing_is_an_error(tmp_path):
    with pytest.raises(library.LibraryError, match="asks for nothing"):
        run(make_store(tmp_path), FakeWiki(), images=False)


def test_wiki_info_reports_size_and_licence_and_writes_nothing(tmp_path, capsys):
    ns = argparse.Namespace(url="https://wiki.example.org/", categories=None, json=False)
    site = library.cmd_wiki_info(ns, None, fetch=FakeWiki())
    out = capsys.readouterr().out
    assert (site["articles"], site["files"]) == (2, 7)
    assert "Creative Commons Attribution-ShareAlike 3.0" in out
    assert "docs/wiki.example.org--wiki" in out


@pytest.mark.parametrize(
    ("ext", "text", "licence", "artist"),
    [
        (
            {"LicenseShortName": {"value": "CC BY-SA 4.0"}, "Artist": {"value": "<a href='x'>Bo</a>"}},
            "",
            "CC BY-SA 4.0",
            "Bo",
        ),
        ({"UsageTerms": {"value": "Public domain"}}, "", "Public domain", ""),
        ({}, "{{Non-free game screenshot|x=1}}", "file page template: Non-free game screenshot", ""),
        (
            {},
            "== Copyright ==\nAll rights reserved by the studio.\n",
            "file page says: All rights reserved by the studio.",
            "",
        ),
        ({}, "just a description", "unknown", ""),
        (None, "", "unknown", ""),
    ],
)
def test_a_files_licence_is_read_never_guessed(ext, text, licence, artist):
    assert library.wiki_file_licence(ext, text) == (licence, artist)
