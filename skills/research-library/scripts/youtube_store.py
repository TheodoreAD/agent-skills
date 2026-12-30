# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""What YouTube answered, kept in the library so that it is never asked again; `library.py` loads it.

One folder, `docs/youtube.com--videos/`, with a JSON file for each video, channel, search and comment
thread. Each file holds `readings`, one per time it was asked, **added beside the old ones and never
over them**, so that counts can be compared. `counts.tsv` is the same counts as one small table.

The user, 2026-12-30: "it's useful to keep all the metadata about the videos to see what other videos
also posted".
"""

from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path
from typing import Any

ENTRY = "youtube.com--videos"
COUNTS = "counts.tsv"
COUNT_HEADER = "read\tid\tchannel\tpublished\tviews\tlikes\tcomments\tfollowers\ttitle"

# The parts of yt-dlp's answer that describe its own download and not the video: large, and the
# addresses in them expire within hours. Everything else that came with the request is kept.
DROPPED = frozenset(
    {
        "formats",
        "requested_formats",
        "requested_downloads",
        "requested_subtitles",
        "automatic_captions",
        "subtitles",
        "thumbnails",
        "http_headers",
        "heatmap",
        "comments",
        "url",
        "manifest_url",
        "fragments",
        "downloader_options",
    }
)
_LINK = re.compile(r"https?://[^\s<>\")\]]+")


def trimmed(info: dict[str, Any]) -> dict[str, Any]:
    kept = {k: v for k, v in info.items() if k not in DROPPED and not k.startswith("_") and v is not None}
    if links := _LINK.findall(str(info.get("description") or "")):
        kept["links"] = list(dict.fromkeys(link.rstrip(".,") for link in links))
    if info.get("subtitles"):
        kept["written_captions"] = sorted(info["subtitles"])
    return kept


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._@-]+", "-", text).strip("-.")[:80] or "unnamed"


def path_of(entry: Path, kind: str, key: str) -> Path:
    return entry / kind / f"{slug(key)}.json"


def load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"readings": []}
    return json.loads(path.read_text(encoding="utf-8"))


def add_reading(entry: Path, kind: str, key: str, read: str, reading: dict[str, Any], **about: Any) -> Path:
    path = path_of(entry, kind, key)
    record = load(path) | about
    record["readings"] = [*record["readings"], {"read": read} | reading]
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    part.replace(path)
    return path


def latest(path: Path) -> dict[str, Any]:
    readings = load(path)["readings"]
    return readings[-1] if readings else {}


def _cell(value: Any) -> str:
    return "" if value is None else " ".join(str(value).split())


def add_counts(entry: Path, read: str, videos: list[dict[str, Any]]) -> None:
    path = entry / COUNTS
    names = ("id", "channel", "upload_date", "view_count", "like_count", "comment_count", "channel_follower_count")
    rows = [] if path.is_file() else [COUNT_HEADER]
    rows.extend(
        "\t".join(
            map(
                _cell,
                [
                    read,
                    *((video | {"channel": video.get("channel") or video.get("uploader")}).get(n) for n in names),
                    video.get("title"),
                ],
            )
        )
        for video in videos
    )
    entry.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(rows) + "\n")


def keep_video(entry: Path, read: str, info: dict[str, Any]) -> None:
    kept = trimmed(info)
    add_reading(entry, "videos", str(kept["id"]), read, kept)
    add_counts(entry, read, [kept])


def _rows(entry: Path) -> dict[str, list[dict[str, str]]]:
    path = entry / COUNTS
    if not path.is_file():
        return {}
    names = COUNT_HEADER.split("\t")
    rows: dict[str, list[dict[str, str]]] = {}
    for line in path.read_text(encoding="utf-8").splitlines()[1:]:
        cells = line.split("\t")
        if len(cells) == len(names):
            row: dict[str, str] = {str(name): cell for name, cell in zip(names, cells, strict=True)}
            rows.setdefault(row["id"], []).append(row)
    return rows


def query(entry: Path, *, channel: str = "", word: str = "", since: str = "") -> list[dict[str, Any]]:
    """Every video known, from its own readings and from channel and search lists, newest reading
    first. `channel` matches the name, id or handle; `word` the title, description or tags; `since`
    (YYYY-MM-DD) keeps videos published then or later, and drops those whose day is not known."""
    known: dict[str, dict[str, Any]] = {}
    lists = [*sorted((entry / "channels").glob("*.json")), *sorted((entry / "searches").glob("*.json"))]
    for path in lists:
        record = load(path)
        for reading in record["readings"]:
            for video in reading.get("videos", []):
                more = {"channel": record.get("channel") or video.get("channel"), "handle": record.get("handle")}
                known.setdefault(video["id"], {}).update({k: v for k, v in (video | more).items() if v})
    for path in sorted((entry / "videos").glob("*.json")):
        video = latest(path)
        known.setdefault(str(video.get("id")), {}).update(video)
    counts = _rows(entry)
    found: list[dict[str, Any]] = []
    for ident, video in known.items():
        names = " ".join(str(video.get(k) or "") for k in ("channel", "channel_id", "uploader_id", "handle"))
        text = " ".join([str(video.get("title", "")), str(video.get("description", "")), *video.get("tags", [])])
        day = str(video.get("upload_date") or "")
        if channel and channel.lower() not in names.lower():
            continue
        if word and word.lower() not in text.lower():
            continue
        if since and (not day or day < since.replace("-", "")):
            continue
        rows = [row for row in counts.get(ident, []) if row["views"]]
        first, last = (rows[0], rows[-1]) if rows else ({}, {})
        found.append(
            {
                "id": ident,
                "title": video.get("title", ""),
                "channel": video.get("channel") or video.get("uploader") or "",
                "published": day,
                "views": int(last["views"]) if last else video.get("view_count"),
                "read": last.get("read", ""),
                "gained": int(last["views"]) - int(first["views"]) if len(rows) > 1 else None,
                "since": first.get("read", "") if len(rows) > 1 else "",
            }
        )
    return sorted(found, key=lambda v: (v["published"], v["read"]), reverse=True)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    print(json.dumps(query(Path(sys.argv[1])), ensure_ascii=False, indent=1))
