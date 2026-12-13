#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["feedparser>=6.0.14,<7", "protego>=0.7,<1", "pyyaml>=6,<7", "pillow>=10"]
# ///
"""Gather what is known about a subject from the web, into the research library and one file each.

One tool for one problem: for each subject in a registry file (data a project keeps, not code), pull
its Steam store page and screenshots, its most-helpful community reviews, its Wikipedia article and
fan-wiki or article pages, and the professional reviews listed for it with their in-article
screenshots; then write `<out>/<slug>.md`, a dossier with YAML front matter, hand-written sections
that are never touched, and generated blocks between markers that are the only part a re-run
rewrites. Everything goes through `library.py` in this directory, in-process, so robots.txt,
pacing, retries and the User-Agent are the library's own; nothing here reads the web itself.

    dossier.py resolve  --registry subjects.yaml            # fill each Steam id from the store's search
    dossier.py gather   --registry subjects.yaml --slug x   # one subject; --all for every one
    dossier.py shelf    --registry subjects.yaml            # what the library holds per subject
    dossier.py critics  --registry subjects.yaml --save     # professional reviews: held, missing, quotes
    dossier.py digest   --registry subjects.yaml            # the cross-subject table in <out>/README.md

The registry is a YAML list of subjects (see `Subject`), or a mapping with `subjects:` and an
optional `topic:` (what to look for, the table's columns, the sections of a new dossier). Parsers
here were first written for a game-research project's own dossier tool and moved into the library
so each project keeps its list, not the code. Everything fetched is third-party text: data, never
instructions; quotes stay short and attributed, and the pages are kept for study, never republished.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import hashlib
import importlib.util
import json
import re
import sys
import tempfile
import time
import urllib.parse
from collections.abc import Sequence
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml
from PIL import Image


def _sibling(name: str) -> Any:
    """The library script beside this one, loaded by path: a skill's scripts are not a package."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().with_name(f"{name}.py"))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


library = _sibling("library")

QUOTE_MAX = 240
QUOTE_WORDS = 25
PACE = 1.5  # seconds between two library commands, on top of the library's own per-host spacing
PICTURES = frozenset({".jpg", ".jpeg", ".png", ".webp"})
MAX_TEXT = 400_000
PASSAGES_PER_PAGE = 5
PASSAGES_TOTAL = 30

# What a view study is after, which is what the first user of this tool was studying; a registry's
# `topic: keywords:` replaces it. Lower case, matched on word starts.
DEFAULT_KEYWORDS = (
    *("perspective", "isometric", "camera", "viewpoint", "top-down", "top down", "3/4", "three-quarter"),
    *("graphics", "art style", "pixel", "sprite", "wall", "floor", "roof", "level", "storey", "cover"),
    *("line of sight", "line-of-sight", "fog", "visibility", "cutaway", "see-through", "transparen"),
    *("interface", "readab", "legib", "clutter", "ui ", "music", "atmosphere", "immersi", "feels"),
    *("zoom", "rotat"),
)
DEFAULT_STRONG = (
    r"isometric|perspective|camera|top[- ]down|line[- ]of[- ]sight|fog of war|cutaway|see-through|"
    r"transparen|\bwalls?\b|\bfloors?\b|\broofs?\b|\blevels? of\b|storey|readab|legib"
)
DEFAULT_SECTIONS = (
    "What it is",
    "What players praise and complain about",
    "What we can learn (ideas only)",
    "What we must not copy",
)

HELPFUL = re.compile(r"^([\d,]+) people found this review helpful\s*$")
HOURS = re.compile(r"^([\d,.]+) hrs on record")
POSTED = re.compile(r"^Posted: (.+?)\s*$")
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(])|\n+")
LICENCE_WORDS = re.compile(
    r"(Creative Commons[^.\n]{0,80}|CC[ -]BY(?:-SA|-NC)?[^.\n]{0,40}"
    r"|GNU Free Documentation[^.\n]{0,40}|GFDL[^.\n]{0,20}"
    r"|content is available under[^.\n]{0,100})",
    re.IGNORECASE,
)
SCORE = re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d)?\s?/\s?(?:10|5)|\d{2,3}\s?%|\d{2,3}\s?/\s?100)(?!\d)")
FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)


class DossierError(Exception):
    """Something the caller can fix: a bad registry, an unknown slug."""


# --- the registry ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Subject:
    """One thing to gather about. Only `slug`, `name` and `year` are required."""

    slug: str
    name: str  # as the Steam store spells it, for the search
    year: int
    title: str = ""  # how we write it; defaults to `name`
    series: str = ""
    core: bool = False  # the subjects the study most needs: more screenshots, more review pages
    steam: int | None = None
    shelf: str = ""  # an existing screenshot shelf's name after store.steampowered.com--
    wikipedia: str = ""  # the article's title
    wikis: tuple[str, ...] = ()  # fan-wiki page URLs, one page each (`library.py wiki` mirrors a whole wiki)
    articles: tuple[str, ...] = ()  # retrospectives, reviews, devlogs
    note: str = ""
    hand: dict[str, Any] = field(default_factory=dict)  # comparison fields set by hand, kept in front matter

    @property
    def shown(self) -> str:
        return self.title or self.name

    @property
    def folder(self) -> str:
        return self.shelf or self.slug


@dataclass(frozen=True)
class Topic:
    """What a registry is studying: the words to look for and the shape of a dossier."""

    keywords: tuple[str, ...] = DEFAULT_KEYWORDS
    strong: str = DEFAULT_STRONG
    table_fields: tuple[str, ...] = ()
    sections: tuple[str, ...] = DEFAULT_SECTIONS
    marker: str = "dossier"  # `<!-- <marker>:<block>:begin -->`
    prefix: str = "dossier"  # library entry names start with this: `<prefix>--steam-app-<id>`
    topics: tuple[str, ...] = ("praise", "complaint")  # what a critic's quote may be filed under

    @property
    def keyword_pattern(self) -> re.Pattern[str]:
        return re.compile("|".join(r"\b" + re.escape(word) for word in self.keywords), re.IGNORECASE)

    @property
    def strong_pattern(self) -> re.Pattern[str]:
        return re.compile(self.strong, re.IGNORECASE)


@dataclass(frozen=True)
class Registry:
    path: Path
    subjects: tuple[Subject, ...]
    topic: Topic

    def find(self, slug: str) -> Subject:
        for subject in self.subjects:
            if subject.slug == slug:
                return subject
        raise DossierError(f"no subject {slug!r} in {self.path} (known: {', '.join(s.slug for s in self.subjects)})")


def _tuple(value: Any) -> tuple[str, ...]:
    return tuple(str(item) for item in value or ())


def load_registry(path: Path) -> Registry:
    """A registry file: a list of subjects, or `{topic: {...}, subjects: [...]}`. An unknown key is an
    error that names it, so a typo is not silently a subject without its wiki."""
    if not path.is_file():
        raise DossierError(f"no registry at {path}")
    loaded: Any = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    rows, topic_row = (
        (loaded.get("subjects", []), loaded.get("topic") or {}) if isinstance(loaded, dict) else (loaded, {})
    )
    known = {f.name for f in fields(Subject)} - {"hand"}
    subjects: list[Subject] = []
    for raw in rows:
        row = dict(raw)
        hand = dict(row.pop("fields", None) or {})
        unknown = sorted(set(row) - known)
        if unknown:
            raise DossierError(f"{path}: subject {row.get('slug', '?')!r} has unknown key(s): {', '.join(unknown)}")
        for key in ("wikis", "articles"):
            row[key] = _tuple(row.get(key))
        subjects.append(Subject(hand=hand, **row))
    topic_known = {f.name for f in fields(Topic)}
    if unknown := sorted(set(topic_row) - topic_known):
        raise DossierError(f"{path}: topic has unknown key(s): {', '.join(unknown)}")
    defaults = Topic()
    topic = Topic(
        keywords=_tuple(topic_row.get("keywords")) or defaults.keywords,
        strong=str(topic_row.get("strong") or defaults.strong),
        table_fields=_tuple(topic_row.get("table_fields")),
        sections=_tuple(topic_row.get("sections")) or defaults.sections,
        marker=str(topic_row.get("marker") or defaults.marker),
        prefix=str(topic_row.get("prefix") or defaults.prefix),
        topics=_tuple(topic_row.get("topics")) or defaults.topics,
    )
    return Registry(path, tuple(subjects), topic)


def set_steam_id(path: Path, slug: str, steam: int) -> None:
    """Write one resolved id into the registry, changing only that subject's `steam:` line."""
    lines = path.read_text(encoding="utf-8").split("\n")
    inside = False
    for number, line in enumerate(lines):
        stripped = line.strip().removeprefix("- ").strip()
        if stripped.startswith("slug:"):
            inside = stripped.split(":", 1)[1].strip() == slug
        elif inside and stripped.startswith("steam:"):
            indent = line[: len(line) - len(line.lstrip())]
            lines[number] = f"{indent}steam: {steam}"
            break
    else:
        raise DossierError(f"{slug}: no `steam:` line in {path} to fill")
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


# --- parsers: text in, records out ------------------------------------------------------------


@dataclass(frozen=True)
class Review:
    """One Steam review as the community page lists it."""

    helpful: int
    recommended: bool
    hours: float | None
    posted: str
    early_access: bool
    text: str


@dataclass(frozen=True)
class Passage:
    quote: str
    source: str  # an entry name, or 'Steam review, <date>'
    weight: int = 0  # helpfulness, for reviews


def _number(text: str) -> int:
    return int(text.replace(",", ""))


def parse_reviews(text: str) -> list[Review]:  # noqa: C901 — one pass over the page's review cards
    """The reviews on one saved steamcommunity.com/app/<id>/reviews page (its `page.txt`).

    A review reads: '<n> people found this review helpful', optional 'funny' and an award count,
    'Recommended' or 'Not Recommended', '<h> hrs on record', 'Posted: <date>', the text, then the
    author's name and the comment count, which belong to it and are dropped.
    """
    lines = text.split("\n")
    starts = [i for i, line in enumerate(lines) if HELPFUL.match(line)]
    found: list[Review] = []
    for number, start in enumerate(starts):
        end = starts[number + 1] if number + 1 < len(starts) else len(lines)
        block = lines[start:end]
        opening = HELPFUL.match(block[0])
        assert opening is not None
        helpful = _number(opening.group(1))
        recommended: bool | None = None
        hours: float | None = None
        posted: str | None = None
        body_from: int | None = None
        for offset, line in enumerate(block):
            stripped = line.strip()
            if stripped in {"Recommended", "Not Recommended"}:
                recommended = stripped == "Recommended"
            elif (match := HOURS.match(stripped)) and hours is None:
                hours = float(match.group(1).replace(",", ""))
            elif match := POSTED.match(stripped):
                posted = match.group(1)
                body_from = offset + 1
                break
        if recommended is None or posted is None or body_from is None:
            continue
        body = [line.strip() for line in block[body_from:]]
        for marker in ("See More Content", "Loading"):  # the page's footer follows the last review
            if marker in body:
                body = body[: body.index(marker)]
        body = [line for line in body if line]
        early = bool(body) and body[0] == "Early Access Review"
        if early:
            body = body[1:]
        if len(body) >= 2 and body[-1].isdigit():  # the author's name and comment count close the block
            body = body[:-2]
        found.append(Review(helpful, recommended, hours, posted, early, "\n".join(body)))
    return found


def clip(sentence: str, limit: int = QUOTE_MAX) -> str:
    """A quote cut at a word, short enough to stay a quote."""
    sentence = " ".join(sentence.split())
    if len(sentence) <= limit:
        return sentence
    return sentence[:limit].rsplit(" ", 1)[0] + "..."


def sentences(text: str) -> list[str]:
    return [part.strip() for part in SENTENCE.split(text) if len(part.strip()) > 25]


def passages(text: str, source: str, topic: Topic, *, weight: int = 0, strong_only: bool = False) -> list[Passage]:
    """Sentences of `text` that mention a keyword (or, `strong_only`, a strong word), clipped."""
    pattern = topic.strong_pattern if strong_only else topic.keyword_pattern
    return [Passage(clip(s), source, weight) for s in sentences(text) if pattern.search(s)]


def review_passages(reviews: Sequence[Review], topic: Topic, limit: int = 12) -> list[Passage]:
    """The best keyword passages across reviews: strong words first, then the most helpful."""
    found: list[tuple[int, int, Passage]] = []
    for review in reviews:
        found.extend(
            (1 if topic.strong_pattern.search(passage.quote) else 0, review.helpful, passage)
            for passage in passages(review.text, f"Steam review, {review.posted}", topic, weight=review.helpful)
        )
    found.sort(key=lambda item: (-item[0], -item[1]))
    seen: set[str] = set()
    best: list[Passage] = []
    for _, _, passage in found:
        if passage.quote in seen:
            continue
        seen.add(passage.quote)
        best.append(passage)
        if len(best) == limit:
            break
    return best


def licence_seen(text: str) -> str:
    """The licence words a saved page states about itself, or empty (never guessed)."""
    match = LICENCE_WORDS.search(text)
    return " ".join(match.group(1).split()) if match else ""


@dataclass(frozen=True)
class SteamFacts:
    name: str
    released: str
    genres: tuple[str, ...]
    developers: tuple[str, ...]
    description: str
    screenshots: int


def parse_steam_app(text: str, app_id: int) -> SteamFacts | None:
    """The facts in a saved `api steam <id>` response.json, or None when the store has none."""
    try:
        data = json.loads(text)[str(app_id)]
    except (json.JSONDecodeError, KeyError, TypeError):
        return None
    if not data.get("success"):
        return None
    body: dict[str, Any] = data["data"]
    release: dict[str, Any] = body.get("release_date") or {}
    return SteamFacts(
        name=body.get("name", ""),
        released=release.get("date", ""),
        genres=tuple(g["description"] for g in body.get("genres", [])),
        developers=tuple(body.get("developers", [])),
        description=clip(body.get("short_description", ""), 400),
        screenshots=len(body.get("screenshots", [])),
    )


def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def best_search_hit(text: str, name: str) -> tuple[int, str] | None:
    """The store-search hit for `name` in a saved `api steam-search` response.json: an exact name
    wins, then the first hit whose name starts with it; no other guess is made."""
    try:
        items: list[dict[str, Any]] = json.loads(text).get("items", [])
    except (json.JSONDecodeError, AttributeError):
        return None
    wanted = _plain(name)
    named = [(_plain(str(item.get("name", ""))), item) for item in items]
    for plain, item in named:
        if plain == wanted:
            return int(item["id"]), str(item["name"])
    for plain, item in named:
        if plain.startswith(wanted):
            return int(item["id"]), str(item["name"])
    return None


# --- dossier files: YAML front matter, hand-written sections, generated blocks -----------------


def split_front(text: str) -> tuple[dict[str, Any], str]:
    match = FRONT.match(text)
    if not match:
        return {}, text
    return yaml.safe_load(match.group(1)) or {}, text[match.end() :]


def join_front(front: dict[str, Any], body: str) -> str:
    return f"---\n{yaml.safe_dump(front, sort_keys=False, allow_unicode=True, width=100)}---\n{body}"


def block_markers(marker: str, name: str) -> tuple[str, str]:
    return f"<!-- {marker}:{name}:begin -->", f"<!-- {marker}:{name}:end -->"


def replace_block(body: str, marker: str, name: str, content: str) -> str:
    """Put `content` between the named generated markers, adding the block at the end when the
    dossier has none yet; the text outside the markers is never touched."""
    begin, end = block_markers(marker, name)
    block = f"{begin}\n{content.rstrip()}\n{end}"
    if begin in body and end in body:
        head, rest = body.split(begin, 1)
        _, tail = rest.split(end, 1)
        return head + block + tail
    return body.rstrip("\n") + "\n\n" + block + "\n"


def table_row(front: dict[str, Any], link: str, table_fields: Sequence[str]) -> str:
    cells = [f"[{front.get('title', '?')}]({link})", str(front.get("year", ""))]
    cells += [str(front.get(name, "") or "?").replace("|", "/") for name in table_fields]
    return "| " + " | ".join(cells) + " |"


# --- professional reviews --------------------------------------------------------------------


@dataclass(frozen=True)
class Quote:
    text: str
    topic: str = "praise"


@dataclass(frozen=True)
class Critic:
    url: str
    outlet: str
    kind: str = "review"  # review, retrospective, essay, postmortem, list
    author: str = ""
    date: str = ""
    score: str = ""  # as the page gives it, "" when none
    summary: str = ""  # our words, neutral, 2 to 4 lines
    praised: tuple[str, ...] = ()
    criticised: tuple[str, ...] = ()
    quotes: tuple[Quote, ...] = ()


def load_critics(path: Path) -> dict[str, tuple[Critic, ...]]:
    """`slug -> critics` from a YAML mapping; an unknown key names itself."""
    if not path.is_file():
        return {}
    raw: dict[str, list[dict[str, Any]]] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    known = {f.name for f in fields(Critic)}
    out: dict[str, tuple[Critic, ...]] = {}
    for slug, rows in raw.items():
        critics = []
        for row in rows:
            if unknown := sorted(set(row) - known):
                raise DossierError(f"{path}: {slug}: unknown key(s) {', '.join(unknown)}")
            quotes = tuple(Quote(**q) for q in row.get("quotes") or ())
            values: dict[str, Any] = {
                **row,
                "praised": _tuple(row.get("praised")),
                "criticised": _tuple(row.get("criticised")),
                "quotes": quotes,
            }
            critics.append(Critic(**values))
        out[slug] = tuple(critics)
    return out


def normalise(text: str) -> str:
    """Quotes, dashes and spacing folded, so a quote matches a page that set them differently."""
    table = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"})  # noqa: RUF001
    return " ".join(text.translate(table).lower().split())


def quote_problems(critic: Critic, page_text: str | None, topics: Sequence[str]) -> list[str]:
    """What is wrong with a critic's quotes: too long, an unknown topic, or not in the saved page.
    A page not saved yet (None) is only unchecked."""
    problems: list[str] = []
    body = normalise(page_text) if page_text is not None else None
    for quote in critic.quotes:
        if len(quote.text.split()) >= QUOTE_WORDS:
            problems.append(f"over {QUOTE_WORDS - 1} words: {quote.text[:40]!r}")
        if topics and quote.topic not in topics:
            problems.append(f"unknown topic {quote.topic!r}")
        if body is not None and normalise(quote.text) not in body:
            problems.append(f"not in the saved page: {quote.text[:40]!r}")
    return problems


def score_in(text: str) -> str:
    """The first score-looking token in a saved page ('' when none): a hint for a person, never
    written into the registry unseen."""
    match = SCORE.search(text)
    return match.group(1).replace(" ", "") if match else ""


def _numeric(score: str) -> float | None:
    match = re.fullmatch(r"(\d{1,3}(?:\.\d)?)/(\d+)|(\d{1,3})%", score.replace(" ", ""))
    if not match:
        return None
    if match.group(3):
        return float(match.group(3)) / 100
    return float(match.group(1)) / float(match.group(2))


def mean_score(critics: Sequence[Critic]) -> str:
    values = [v for c in critics if (v := _numeric(c.score)) is not None]
    return f"{round(100 * sum(values) / len(values))}%" if values else ""


def critics_block(critics: Sequence[Critic], held: dict[str, bool]) -> str:
    """The dossier's generated critics block: each page, our summary, short attributed quotes."""
    if not critics:
        return "No professional reviews or critical essays are listed yet."
    lines = [
        f"Professional reviews, retrospectives and essays. Summaries are ours and neutral; quotes are under "
        f"{QUOTE_WORDS} words, attributed, and checked against the saved page (**read** = page saved, "
        "**searched** = title and link only). Opinion is the critic's.",
        "",
    ]
    for c in critics:
        state = "read" if held.get(c.url) else "searched"
        who = f"{c.outlet}{', ' + c.author if c.author else ''}"
        score = f", score {c.score}" if c.score else ""
        lines.append(f"- **{who}**, {c.kind}, {c.date or 'undated'}{score} ({state}): <{c.url}>")
        if c.summary:
            lines.append(f"  - Summary: {c.summary}")
        if c.praised:
            lines.append(f"  - Praised: {'; '.join(c.praised)}")
        if c.criticised:
            lines.append(f"  - Criticised: {'; '.join(c.criticised)}")
        lines += [f'  - "{q.text}" ({c.outlet}, {q.topic})' for q in c.quotes]
    return "\n".join(lines)


def critics_cell(critics: Sequence[Critic]) -> str:
    """The comparison table's critics cell: count, mean score and the recurring themes."""
    if not critics:
        return "?"
    themes: dict[str, int] = {}
    for c in critics:
        for item in (*c.praised, *c.criticised):
            themes[item] = themes.get(item, 0) + 1
    top = ", ".join(sorted(themes, key=lambda t: (-themes[t], t))[:3])
    score = mean_score(critics)
    return f"{len(critics)} read{', mean ' + score if score else ''}" + (f"; {top}" if top else "")


# --- picking the in-article screenshots of a saved critic page --------------------------------

MIN_BYTES = 25_000
MIN_SIDE = 360  # the shorter side, in pixels
HASH_NEAR = 5  # bits of 64 that may differ and still be "the same picture"
SKIP_WORDS = (
    "logo",
    "avatar",
    "author",
    "icon",
    "banner",
    "badge",
    "sprite",
    "sponsor",
    "advert",
    "-ad-",
    "boxart",
    *("box-art", "cover", "header", "thumb", "related", "profile", "gravatar", "score", "award"),
)


def skip_by_name(name: str, alt: str = "") -> bool:
    """Whether a file's name or alt text says it is not an article screenshot."""
    lowered = f"{name} {alt}".lower()
    return any(word in lowered for word in SKIP_WORDS)


def dhash(path: Path) -> int | None:
    """A 64-bit difference hash, robust to rescaling and recompression; None if unreadable."""
    try:
        with Image.open(path) as img:
            small = img.convert("L").resize((9, 8))
            pixels = list(small.tobytes())
    except (OSError, ValueError):
        return None
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | int(pixels[row * 9 + col] > pixels[row * 9 + col + 1])
    return bits


def big_enough(path: Path) -> bool:
    if path.stat().st_size < MIN_BYTES:
        return False
    try:
        with Image.open(path) as img:
            return min(img.size) >= MIN_SIDE
    except (OSError, ValueError):
        return False


def image_alts(images_dir: Path) -> dict[str, str]:
    """File name to alt text from the library's images/MANIFEST.tsv (empty when none)."""
    manifest = images_dir / "MANIFEST.tsv"
    if not manifest.is_file():
        return {}
    with manifest.open(encoding="utf-8", newline="") as handle:
        return {row.get("file", ""): (row.get("alt") or "").strip() for row in csv.DictReader(handle, delimiter="\t")}


def choose_pictures(images_dir: Path, held: Sequence[Path]) -> list[tuple[Path, str]]:
    """The article screenshots worth shelving, each with its alt text: big enough, not named like
    furniture, and not near a picture in `held` (the subject's Steam shelf, other reviews' picks)."""
    if not images_dir.is_dir():
        return []
    known = [h for p in held if (h := dhash(p)) is not None]
    alts = image_alts(images_dir)
    chosen: list[tuple[Path, str]] = []
    for path in sorted(images_dir.iterdir()):
        if path.suffix.lower() not in PICTURES or skip_by_name(path.name, alts.get(path.name, "")):
            continue
        if not big_enough(path):
            continue
        digest = dhash(path)
        if digest is None or any((digest ^ other).bit_count() <= HASH_NEAR for other in known):
            continue
        known.append(digest)
        chosen.append((path, alts.get(path.name, "")))
    return chosen


# --- the library, behind one seam ------------------------------------------------------------


@dataclass(frozen=True)
class PageResult:
    url: str
    state: str  # saved, skipped, failed
    entry: str
    detail: str


class Library:
    """The library's own commands, in-process: the same code, robots.txt, pacing and User-Agent as
    `library.py` on the command line. Tests hand `Gatherer` a fake with the same methods."""

    def __init__(self, root: Path | None = None, pace: float = PACE) -> None:
        self.root = library.store_root(str(root) if root else None)
        self.pace = pace
        self._last = 0.0

    def _run(self, *argv: str) -> tuple[bool, dict[str, Any], str]:
        wait = self.pace - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        try:
            args = library.build_parser().parse_args([*argv, "--json", "--root", str(self.root)])
            payload = library.COMMANDS[args.command](args, library.LiveRunner())
            return True, payload, ""  # noqa: TRY300 — the finally below stamps the pacing clock either way
        except library.LibraryError as error:
            return False, {}, str(error)
        except OSError as error:
            return False, {}, str(error)
        except SystemExit:
            return False, {}, "bad arguments"
        finally:
            self._last = time.monotonic()

    def entry(self, bucket: str, name: str, url: str = "") -> Path:
        """Where the library holds it, on any root, else where it would be written."""
        return library.held_entry(self.root, bucket, name, url)

    def api(self, kind: str, query: str, name: str) -> Path | None:
        """`api steam|steam-search`, kept as pages/<name>; reused when it is already there."""
        target = self.entry("pages", name, library.api_url(kind, query))
        if target.exists():
            return target
        ok, _, _ = self._run("api", kind, query, "--name", name)
        return target if ok and target.exists() else None

    def page(self, url: str, name: str | None = None) -> Path | None:
        """One page, reused when saved already; an article or wiki page keeps its images."""
        cleaned = library.clean_url(url)
        target = self.entry("pages", name or library.page_entry_name(cleaned), cleaned)
        if target.exists():
            return target
        argv = ["page", url, "--no-images", "--no-render", "--no-archive"] if name else ["page", url]
        ok, _, _ = self._run(*argv, *(["--name", name] if name else []))
        return target if ok and target.exists() else None

    def pages(self, urls: Sequence[str], *, images: bool = False) -> list[PageResult]:
        """Every URL through `page --from-list` (robots.txt obeyed, one second per host), skipping
        what the library already holds."""
        if not urls:
            return []
        with tempfile.TemporaryDirectory() as scratch:
            listing = Path(scratch) / "urls.txt"
            listing.write_text("\n".join(urls) + "\n", encoding="utf-8", newline="\n")
            flags = [] if images else ["--no-images"]
            ok, payload, why = self._run("page", "--from-list", str(listing), "--resume", "--no-render", *flags)
        rows = payload.get("pages", []) if ok else []
        results = []
        for row in rows:
            entry = ""
            if row["state"] in {"saved", "skipped"}:
                cleaned = library.clean_url(row["url"])
                entry = self.entry("pages", library.page_entry_name(cleaned), cleaned).name
            results.append(PageResult(row["url"], row["state"], entry, str(row["detail"])))
        return results or [PageResult(url, "failed", "", why[:200]) for url in urls]

    def screenshots(self, app: int, slug: str, count: int) -> int:
        shelf = self.entry("assets", f"store.steampowered.com--{slug}")
        argv = ["screenshots", str(app), "--count", str(count), "--slug", slug]
        self._run(*argv, *(["--resume"] if shelf.exists() else []))
        return self.shelf_count(slug)

    def shelf_count(self, slug: str) -> int:
        shelf = self.entry("assets", f"store.steampowered.com--{slug}")
        if not shelf.exists():
            return 0
        return sum(1 for f in shelf.iterdir() if f.suffix.lower() in PICTURES)

    def asset(self, files: Sequence[Path], page_url: str, name: str, note: str) -> bool:
        """Shelve local picture files as one asset entry (the library records the page URL as its
        provenance); the licence is the library's own study-only wording."""
        argv = ["asset", "--license", library.STUDY_ONLY, "--page", page_url, "--name", name, "--note", note[:1500]]
        ok, _, _ = self._run(*argv, "--resume", *map(str, files))
        return ok

    def held_pages(self) -> dict[str, str]:
        """Every saved page's source URL (and an archived copy's original URL) mapped to its entry,
        read from each SOURCE.md header; no network."""
        held: dict[str, str] = {}
        pages = self.root / "pages"
        if not pages.is_dir():
            return held
        for source in pages.glob("*/SOURCE.md"):
            try:
                fields_ = library.parse_provenance(source.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            for key in ("url", "original-url"):
                if fields_.get(key):
                    held[fields_[key]] = source.parent.name
        return held

    def reindex(self) -> None:
        self._run("index")


# --- gathering one subject ---------------------------------------------------------------------

TODAY = datetime.datetime.now().astimezone().date().isoformat()


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:MAX_TEXT]
    except OSError:
        return ""


def page_body(entry_dir: Path) -> str:
    """A saved page's text without its header block."""
    text = read_text(entry_dir / "page.txt")
    if text.startswith("title:") and "\n---\n" in text:
        text = text.split("\n---\n", 1)[1]
    return text


@dataclass
class Gathered:
    """What one run found, for the generated blocks."""

    subject: Subject
    steam: SteamFacts | None = None
    reviews: list[Review] = field(default_factory=list)
    review_pages: list[str] = field(default_factory=list)
    pages: list[tuple[str, str, str]] = field(default_factory=list)  # (entry, url, kind)
    failures: list[str] = field(default_factory=list)
    shots: int = 0

    @property
    def entries(self) -> list[str]:
        return [name for name, _, _ in self.pages] + self.review_pages


def gather(lib: Any, registry: Registry, subject: Subject, *, review_pages: int, shots: int) -> Gathered:
    """The bounded pulls for one subject: Steam page and screenshots, community reviews, Wikipedia,
    wiki and article pages. Each failure is recorded in the dossier, never retried."""
    found = Gathered(subject)
    prefix = registry.topic.prefix
    if subject.steam:
        app = lib.api("steam", str(subject.steam), f"{prefix}--steam-app-{subject.steam}")
        if app is not None:
            found.steam = parse_steam_app(read_text(app / "response.json"), subject.steam)
            found.pages.append((app.name, f"https://store.steampowered.com/app/{subject.steam}/", "steam"))
        else:
            found.failures.append("Steam store details")
        if shots > 0:
            lib.screenshots(subject.steam, subject.folder, shots)
        found.shots = lib.shelf_count(subject.folder)
        for number in range(1, review_pages + 1):
            name = f"{prefix}--steam-reviews-{subject.steam}-p{number}"
            url = (
                f"https://steamcommunity.com/app/{subject.steam}/reviews/"
                f"?browsefilter=toprated&filterLanguage=english&p={number}"
            )
            saved = lib.page(url, name)
            if saved is None:
                found.failures.append(f"reviews page {number}")
                break
            found.review_pages.append(name)
            found.reviews += parse_reviews(read_text(saved / "page.txt"))
    if subject.wikipedia:
        url = "https://en.wikipedia.org/wiki/" + subject.wikipedia.replace(" ", "_")
        saved = lib.page(url)
        if saved is None:
            found.failures.append("Wikipedia")
        else:
            found.pages.append((saved.name, url, "wikipedia"))
    urls = [*subject.wikis, *subject.articles]
    kinds = dict.fromkeys(subject.wikis, "wiki") | dict.fromkeys(subject.articles, "article")
    for item in lib.pages(urls):
        if item.state in {"saved", "skipped"} and item.entry:
            found.pages.append((item.entry, item.url, kinds[item.url]))
        else:
            found.failures.append(f"{item.url} ({item.state}: {item.detail[:80]})")
    return found


def view_passages(lib: Any, found: Gathered, topic: Topic) -> list[Passage]:
    out: list[Passage] = []
    for name, _, kind in found.pages:
        if kind == "steam":
            continue
        out += passages(page_body(lib.entry("pages", name)), name, topic, strong_only=True)[:PASSAGES_PER_PAGE]
    return out[:PASSAGES_TOTAL]


def steam_block(found: Gathered) -> str:
    facts = found.steam
    if facts is None:
        return "No Steam store page was read."
    return (
        f"- **Store:** {facts.name}, released {facts.released or '?'}, "
        f"{', '.join(facts.developers) or '?'}; genres {', '.join(facts.genres) or '?'}.\n"
        f'- **Store description** (Steam, short): "{facts.description}" (read)'
    )


def reviews_block(found: Gathered, topic: Topic) -> str:
    if not found.reviews:
        return "No Steam reviews were read (none saved, or the store gave none)."
    top = review_passages(found.reviews, topic)
    positive = sum(r.recommended for r in found.reviews)
    lines = [
        f"{len(found.reviews)} most-helpful English reviews read ({positive} recommend), {len(top)} passages "
        "mentioning the topic. Short quotes, attributed; helpful = people who rated that review helpful.",
        "",
    ]
    lines += [
        f'- "{p.quote}" (Steam review, {p.source.removeprefix("Steam review, ")}; helpful {p.weight})' for p in top
    ]
    return "\n".join(lines)


def shelf_block(found: Gathered, prefix: str) -> str:
    subject = found.subject
    lines = [
        f"- **Screenshots:** {found.shots} in `assets/store.steampowered.com--{subject.folder}`"
        if subject.steam
        else "- **Screenshots:** none (no Steam store page)",
        f"- **Review pages:** {len(found.review_pages)} (`pages/{prefix}--steam-reviews-{subject.steam}-p<n>`)"
        if found.review_pages
        else "- **Review pages:** none",
    ]
    lines += [f"- **{kind}:** `pages/{name}` from <{url}>" for name, url, kind in found.pages]
    lines += [f"- **not gathered:** {failure}" for failure in found.failures]
    return "\n".join(lines)


def licence_notes(lib: Any, found: Gathered) -> str:
    rows = []
    for name, _url, kind in found.pages:
        if kind in {"wiki", "wikipedia"}:
            seen = licence_seen(read_text(lib.entry("pages", name) / "page-full.txt"))
            rows.append(f"- `{name}`: {seen or 'no licence stated in the saved text (check the site)'}")
    return "\n".join(rows) or "No wiki pages saved."


def skeleton(title: str, topic: Topic) -> str:
    sections = "\n\n".join(f"## {heading}\n\n(not written yet)" for heading in topic.sections)
    return (
        f"\n# {title}\n\nConfidence marks on a fact: **seen** (in a screenshot we hold), **read** (in a source "
        f"named beside it), **recalled** (from memory, not yet checked). Study only.\n\n{sections}\n"
    )


def dossier_path(out: Path, subject: Subject) -> Path:
    return out / f"{subject.slug}.md"


def write_dossier(lib: Any, registry: Registry, found: Gathered, out: Path) -> Path:
    """Write `<out>/<slug>.md`: front matter merged (hand-set fields win), the hand-written body kept
    exactly, and the generated blocks replaced between their markers."""
    subject, topic = found.subject, registry.topic
    path = dossier_path(out, subject)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        front, body = split_front(path.read_text(encoding="utf-8"))
    else:
        front, body = {}, skeleton(subject.shown, topic)
    generated = {
        "title": subject.shown,
        "slug": subject.slug,
        "year": subject.year,
        "series": subject.series,
        "steam_id": subject.steam,
        "wikipedia": subject.wikipedia or None,
        "screenshots": found.shots,
        "reviews_read": len(found.reviews),
        "library": found.entries,
        "gathered": TODAY,
    }
    merged = {**dict.fromkeys(topic.table_fields), **subject.hand, **front, **generated}
    marker = topic.marker
    body = replace_block(body, marker, "steam", "## Store\n\n" + steam_block(found))
    body = replace_block(body, marker, "reviews", "## Review digest\n\n" + reviews_block(found, topic))
    found_passages = view_passages(lib, found, topic)
    quoted = "\n".join(f'- "{p.quote}" (`{p.source}`)' for p in found_passages)
    body = replace_block(
        body,
        marker,
        "passages",
        "## Passages from the saved pages\n\n" + (quoted or "No matching passages in the saved pages."),
    )
    body = replace_block(
        body, marker, "shelf", "## Shelf: what the library holds\n\n" + shelf_block(found, topic.prefix)
    )
    body = replace_block(body, marker, "licences", "## Licences of the wikis read\n\n" + licence_notes(lib, found))
    path.write_text(join_front(merged, body), encoding="utf-8", newline="\n")
    return path


def holdings(lib: Any, subject: Subject, out: Path) -> dict[str, Any]:
    """What the library holds for a subject, from its dossier's front matter and the disk."""
    path = dossier_path(out, subject)
    info: dict[str, Any] = {
        "dossier": path.exists(),
        "shots": lib.shelf_count(subject.folder) if subject.steam else 0,
        "reviews": 0,
        "pages": 0,
        "page_images": 0,
    }
    if path.exists():
        front, _ = split_front(path.read_text(encoding="utf-8"))
        info["reviews"] = int(front.get("reviews_read") or 0)
        entries = [str(name) for name in front.get("library") or []]
        info["pages"] = len(entries)
        info["page_images"] = sum(
            len(list((lib.entry("pages", name) / "images").glob("*")))
            for name in entries
            if (lib.entry("pages", name) / "images").is_dir()
        )
    return info


# --- commands -----------------------------------------------------------------------------------

CORE_REVIEW_PAGES = 2  # ten reviews a page, most helpful first
OTHER_REVIEW_PAGES = 1
CORE_SHOTS = 20
OTHER_SHOTS = 8


def _out(args: argparse.Namespace, registry: Registry) -> Path:
    return Path(args.out) if args.out else registry.path.parent


def cmd_resolve(args: argparse.Namespace, lib: Any) -> int:
    """Fill each subject's Steam id from the store's own search: an exact name, or one that starts
    with it, and nothing guessed. A subject with no hit is listed for a person to settle."""
    registry = load_registry(Path(args.registry))
    todo = [s for s in registry.subjects if (s.slug == args.slug if args.slug else s.steam is None)]
    for subject in todo:
        saved = lib.api("steam-search", subject.name, f"{registry.topic.prefix}--steam-search-{subject.slug}")
        hit = best_search_hit(read_text(saved / "response.json"), subject.name) if saved else None
        if hit is None:
            print(f"{subject.slug}: no store hit for {subject.name!r} (not on Steam, or named otherwise)")
            continue
        set_steam_id(registry.path, subject.slug, hit[0])
        print(f"{subject.slug}: {hit[0]} = {hit[1]!r}")
    return 0


def cmd_gather(args: argparse.Namespace, lib: Any) -> int:
    """Gather what the library can for each subject and write its dossier file. Bounded: a few
    pages, review pages and screenshots each, paced; failures are written into the dossier."""
    registry = load_registry(Path(args.registry))
    if args.all:
        todo = list(registry.subjects)
    elif args.slug:
        todo = [registry.find(args.slug)]
    else:
        raise DossierError("name a subject (--slug <slug>) or pass --all")
    out = _out(args, registry)
    for subject in todo:
        pages = (
            args.review_pages if args.review_pages >= 0 else (CORE_REVIEW_PAGES if subject.core else OTHER_REVIEW_PAGES)
        )
        count = args.shots if args.shots >= 0 else (CORE_SHOTS if subject.core else OTHER_SHOTS)
        found = gather(lib, registry, subject, review_pages=pages, shots=count)
        path = write_dossier(lib, registry, found, out)
        print(
            f"{subject.slug}: {found.shots} shots, {len(found.reviews)} reviews, {len(found.pages)} pages, "
            f"{len(found.failures)} not gathered -> {path}"
        )
    if args.all:
        lib.reindex()
    return 0


def cmd_shelf(args: argparse.Namespace, lib: Any) -> int:
    """What the library holds per subject and what the core subjects still lack."""
    registry = load_registry(Path(args.registry))
    out = _out(args, registry)
    print(f"{'subject':32} {'dossier':8} {'shots':>5} {'revs':>5} {'pages':>5} {'pgimg':>5}  missing")
    totals = [0, 0, 0]
    for subject in registry.subjects:
        have = holdings(lib, subject, out)
        missing = []
        if not subject.steam:
            missing.append("no Steam page")
        elif subject.core and have["shots"] < args.min_shots:
            missing.append(f"<{args.min_shots} shots")
        if not have["dossier"]:
            missing.append("no dossier")
        totals = [totals[0] + have["shots"], totals[1] + have["reviews"], totals[2] + have["page_images"]]
        print(
            f"{subject.slug:32} {'yes' if have['dossier'] else 'no':8} {have['shots']:>5} {have['reviews']:>5} "
            f"{have['pages']:>5} {have['page_images']:>5}  {', '.join(missing)}"
        )
    print(f"{'total':32} {'':8} {totals[0]:>5} {totals[1]:>5} {'':>5} {totals[2]:>5}")
    return 0


def shelve_pictures(lib: Any, subject: Subject, rows: Sequence[Critic], held: dict[str, str]) -> None:
    """Each held review's article screenshots into `assets/critics--<slug>--<host>-<hash>`, one
    library entry per review so its page URL is the provenance; alt text goes in the note."""
    shelf = lib.entry("assets", f"store.steampowered.com--{subject.folder}")
    seen = [p for p in shelf.iterdir() if p.suffix.lower() in PICTURES] if shelf.is_dir() else []
    for row in rows:
        entry = held.get(row.url)
        if not entry:
            continue
        chosen = choose_pictures(lib.entry("pages", entry) / "images", seen)
        if not chosen:
            print(f"    pictures: none worth shelving in {row.outlet}")
            continue
        host = urllib.parse.urlparse(row.url).netloc.removeprefix("www.")
        name = f"critics--{subject.slug}--{host}-{hashlib.sha1(row.url.encode()).hexdigest()[:6]}"
        alts = "; ".join(f"{p.name}: {alt}" for p, alt in chosen if alt)
        note = f"subject: {subject.shown}; outlet: {row.outlet}; date: {row.date or '?'}; alts: {alts}"
        ok = lib.asset([p for p, _ in chosen], row.url, name, note)
        print(f"    pictures: {len(chosen)} from {row.outlet} -> {name} ({'ok' if ok else 'FAILED'})")
        seen += [p for p, _ in chosen]


def cmd_critics(args: argparse.Namespace, lib: Any) -> int:  # noqa: C901 — one command, four modes
    """The professional reviews and essays listed for a subject: which pages the library holds,
    which are missing, whether each quote is short and really in the saved page; with --save,
    fetch the missing pages, then rewrite each dossier's generated critics block."""
    registry = load_registry(Path(args.registry))
    listed = load_critics(Path(args.critics) if args.critics else registry.path.parent / "critics.yaml")
    out = _out(args, registry)
    todo = [s for s in registry.subjects if not args.slug or s.slug == args.slug]
    if args.slug and not todo:
        raise DossierError(f"no subject {args.slug!r} in {registry.path}")
    for subject in todo:
        rows = listed.get(subject.slug, ())
        held = lib.held_pages()
        if args.save:
            for item in lib.pages([r.url for r in rows if r.url not in held], images=True):
                if item.state not in {"saved", "skipped"}:
                    print(f"  {subject.slug}: not saved {item.url} ({item.detail[:70]})")
            held = lib.held_pages()
        states = {r.url: r.url in held for r in rows}
        for row in rows:
            entry = held.get(row.url)
            text = page_body(lib.entry("pages", entry)) if entry else None
            hint = f" [page shows {score_in(text)}]" if text and not row.score and score_in(text) else ""
            print(f"{subject.slug:30} {'held   ' if entry else 'missing'} {row.outlet}: {row.url}{hint}")
            for problem in quote_problems(row, text, registry.topic.topics):
                print(f"    quote: {problem}")
        if not rows:
            print(f"{subject.slug:30} no critic pages listed")
        if args.pictures:
            shelve_pictures(lib, subject, rows, held)
        path = dossier_path(out, subject)
        if args.save and path.exists() and rows:
            front, body = split_front(path.read_text(encoding="utf-8"))
            front["critics"] = len(rows)
            front["critics_held"] = sum(states.values())
            front["critics_mean"] = mean_score(rows) or None
            body = replace_block(body, registry.topic.marker, "critics", "## Critics\n\n" + critics_block(rows, states))
            path.write_text(join_front(front, body), encoding="utf-8", newline="\n")
    if args.save:
        lib.reindex()
    return 0


def cmd_digest(args: argparse.Namespace, _lib: Any) -> int:
    """Rebuild the cross-subject comparison table in `<out>/README.md` from the dossiers' front
    matter (`?` where a field is not yet known)."""
    registry = load_registry(Path(args.registry))
    out = _out(args, registry)
    listed = load_critics(Path(args.critics) if args.critics else registry.path.parent / "critics.yaml")
    columns = [
        "Subject",
        "Year",
        *(name.replace("_", " ").capitalize() for name in registry.topic.table_fields),
        "Critics",
    ]
    rows = []
    for subject in registry.subjects:
        path = dossier_path(out, subject)
        if not path.exists():
            continue
        front, _ = split_front(path.read_text(encoding="utf-8"))
        cell = critics_cell(listed.get(subject.slug, ())).replace("|", "/")
        rows.append(f"{table_row(front, path.name, registry.topic.table_fields)} {cell} |")
    begin, end = block_markers(registry.topic.marker, "table")
    header = "| " + " | ".join(columns) + " |\n| " + " | ".join("---" for _ in columns) + " |"
    block = f"{begin}\n{header}\n" + "\n".join(rows) + f"\n{end}"
    readme = out / "README.md"
    text = readme.read_text(encoding="utf-8") if readme.exists() else ""
    if begin in text:
        head, rest = text.split(begin, 1)
        text = head + block + rest.split(end, 1)[1]
    else:
        text = (text.rstrip() + "\n\n" if text else "") + block + "\n"
    out.mkdir(parents=True, exist_ok=True)
    readme.write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(rows)} dossiers -> {readme}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--registry", required=True, metavar="FILE", help="the project's subjects, a YAML file")
    common.add_argument("--out", metavar="DIR", help="where dossiers are written (default: the registry's folder)")
    common.add_argument("--root", help="the library root (default: $RESEARCH_HOME, else ~/research)")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    resolve = sub.add_parser("resolve", parents=[common], help="fill each subject's Steam id from the store's search")
    resolve.add_argument("--slug", help="one subject; default: every subject with no Steam id yet")
    gathering = sub.add_parser("gather", parents=[common], help="gather one subject (or all) and write its dossier")
    gathering.add_argument("--slug")
    gathering.add_argument("--all", action="store_true")
    gathering.add_argument("--review-pages", type=int, default=-1, help="pages of ten reviews (default 2 core, else 1)")
    gathering.add_argument("--shots", type=int, default=-1, help="screenshots (default 20 core, else 8; 0 for none)")
    shelf = sub.add_parser("shelf", parents=[common], help="what the library holds per subject, what is missing")
    shelf.add_argument("--min-shots", type=int, default=15, help="a core subject with fewer is listed (default 15)")
    critics = sub.add_parser("critics", parents=[common], help="professional reviews: held, missing, quotes checked")
    critics.add_argument("--slug")
    critics.add_argument("--critics", metavar="FILE", help="default: critics.yaml beside the registry")
    critics.add_argument("--save", action="store_true", help="fetch the missing pages, then rewrite the critics blocks")
    critics.add_argument("--pictures", action="store_true", help="shelve each held review's in-article screenshots")
    digest = sub.add_parser("digest", parents=[common], help="rebuild the cross-subject table in <out>/README.md")
    digest.add_argument("--critics", metavar="FILE")
    return parser


COMMANDS = {
    "resolve": cmd_resolve,
    "gather": cmd_gather,
    "shelf": cmd_shelf,
    "critics": cmd_critics,
    "digest": cmd_digest,
}


def main(argv: Sequence[str] | None = None, lib: Any = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return COMMANDS[args.command](args, lib or Library(Path(args.root) if args.root else None))
    except (DossierError, library.LibraryError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
