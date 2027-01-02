"""Notes to read: any Markdown file with a `## In short` section, shown in Reading beside the older pieces.

A note is what it is anywhere else: an editor, another tool or a site may read it too. That section is the
short view and the rest opens below it. Its name is `<place>/<file name>`. Where the notes are:

- every project's own `docs/`, and nothing else is needed for that;
- where the config names a list of places (`notes.places_file`, a TOML file of `[[root]] path = "..."`), each
  of those roots whose own settings file (`notes.root_file`, a name such as `notes.toml`) says
  `audience = "open"`: its `name`, and `[notes] include` and `exclude` as globs. A root under a projects root
  that is not the person's own is left out whatever it says.

"Read" is written into the note's frontmatter, `read: <day> <mark>`, where the mark is that of `## In short`,
and the file is committed alone. It is written only into a file that git tracks and that nobody has changed,
in a repo that nobody else can read; otherwise the desk's own folder holds it.
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import plans

OWN_DOCS = ("docs/**/*.md",)
SHORT_HEADING = "## In short"
NEVER = ("node_modules", "templates", "reading")  # `docs/reading/` holds the older pieces, which have their own
MOST_OF_A_NOTE = 500_000  # bytes
MOST_PICTURES = 30
WIKI_RE = re.compile(r"(!?)\[\[([^\[\]|#]*)(?:#[^\[\]|]*)?(?:\|([^\[\]]*))?\]\]")
MARKDOWN_LINK_RE = re.compile(r"(?<!!)\[[^\[\]]*\]\(([^)\s#]+\.md)(?:#[^)\s]*)?\)")
PICTURE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)")
PICTURE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")
ALIAS_OF_A_PIECE_RE = re.compile(r"reading[- ](\d+)", re.IGNORECASE)
READ_KEY = "read"


@dataclass(frozen=True)
class Place:
    """One root whose notes are read. `listed`: it is named in the person's list of places."""

    name: str
    root: Path
    include: tuple[str, ...] = OWN_DOCS
    exclude: tuple[str, ...] = ()
    listed: bool = False


@dataclass(frozen=True)
class Note:
    slug: str  # the file's name, fit for an address
    path: Path
    title: str
    short: str
    rest: str
    day: str = ""
    label: str = ""  # the folder it lies in, which says its subject
    aliases: tuple[str, ...] = ()
    read: str = ""  # the mark that its `read:` names
    links: tuple[str, ...] = ()  # the slugs it names
    pictures: tuple[tuple[str, str, Path], ...] = ()  # what each shows, as the text names it, and the file
    rel: str = ""  # its path in its place, also where it is read from the default branch

    @property
    def mark(self) -> str:
        return hashlib.sha256(self.short.encode("utf-8")).hexdigest()[:10]

    @property
    def replaces(self) -> list[str]:
        """The numbers of the older pieces that this note is now."""
        return [m[1] for alias in self.aliases if (m := ALIAS_OF_A_PIECE_RE.fullmatch(alias.strip()))]


# ---------------------------------------------------------------- where


def _toml(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def listed_places(space: plans.Workspace) -> list[Place]:
    """The open roots of the person's list, without any that lies under a root that is not their own."""
    config = space.config
    settings = _toml(plans.config_path()).get("notes", {})
    listing, own_file = str(settings.get("places_file", "")), str(settings.get("root_file", ""))
    if not listing or not own_file:
        return []
    found = []
    for entry in _toml(Path(listing).expanduser()).get("root", ()):
        root = Path(str(entry.get("path", ""))).expanduser()
        if not entry.get("path") or not root.is_dir():
            continue
        root = root.resolve()
        projects = config.projects_root.resolve()
        if root.is_relative_to(projects):
            first = next(iter(root.relative_to(projects).parts), "")
            if first not in config.public_root_names():
                continue
        said = _toml(root / own_file)
        if said.get("audience") != "open":
            continue
        notes = said.get("notes", {})
        include = tuple(str(one) for one in notes.get("include", ())) or OWN_DOCS
        exclude = tuple(str(one) for one in notes.get("exclude", ()))
        found.append(Place(str(said.get("name") or root.name), root, include, exclude, listed=True))
    return found


def place_of(space: plans.Workspace, root: Path) -> Place:
    """The place that `root` is: as listed, else its own `docs/`."""
    at = root.resolve()
    return next((one for one in listed_places(space) if one.root == at), Place(root.name, at))


# ---------------------------------------------------------------- what


def _files(place: Place) -> list[Path]:
    out = {path for pattern in place.exclude for path in place.root.glob(pattern)}
    found = {path for pattern in place.include for path in place.root.glob(pattern) if path.suffix == ".md"}
    kept = []
    for path in found - out:
        folders = path.relative_to(place.root).parts[:-1]
        if not any(part.startswith(".") or part in NEVER for part in folders) and path.is_file():
            kept.append(path)
    return sorted(kept, key=lambda path: path.relative_to(place.root).as_posix())


def slug_of(stem: str) -> str:
    slug = re.sub(r"[^\w.-]+", "-", stem).strip("-.") or "note"
    return f"note-{slug}" if slug.isdigit() else slug


def _split(text: str) -> tuple[str, str, str]:
    """The title, the section `## In short`, and all the rest; the section is "" where there is none."""
    lines = text.split("\n")
    if lines and lines[0] == "---" and "---" in lines[1:]:
        lines = lines[lines.index("---", 1) + 1 :]
    title, short, rest, inside, fenced = "", list[str](), list[str](), False, False
    for line in lines:
        fenced ^= line.startswith("```")
        if not fenced and line.startswith("# ") and not title:
            title = line[2:].strip()
            continue
        if not fenced and re.match(r"#{1,2} ", line):
            inside = line.rstrip() == SHORT_HEADING
            if inside:
                continue
        (short if inside else rest).append(line)
    return title, "\n".join(short).strip(), "\n".join(rest).strip()


def _aliases(text: str) -> tuple[str, ...]:
    """`aliases: [a, b]`, `aliases: a` or a list below the key."""
    lines = text.split("\n")
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return ()
    found, inside = list[str](), False
    for line in lines[1 : lines.index("---", 1)]:
        if value := re.match(r"aliases:\s*(.*)", line):
            found += value[1].strip().strip("[]").split(",")
            inside = True
        elif inside and (item := re.match(r"\s*- +(.*)", line)):
            found.append(item[1])
        else:
            inside = False
    return tuple(one.strip().strip("\"'") for one in found if one.strip())


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")


def load(place: Place, inside: Callable[[Path, str, Path], Path | None], newer: Path | None = None) -> list[Note]:
    """The notes of a place, by file. `inside(root, name, beside)` gives the file that a note names, where it
    is one that may be shown. Of two files with one name the first counts. `newer`: where the default branch's
    files lie that the place lacks, and they count."""
    files = {path.relative_to(place.root).as_posix(): path for path in _files(place)}
    if newer:
        files |= {path.relative_to(newer).as_posix(): path for path in _files(replace(place, root=newer))}
    found: dict[str, tuple[str, Path, str]] = {}
    for rel, path in sorted(files.items()):
        if path.stat().st_size > MOST_OF_A_NOTE:
            continue
        text = _text(path)
        if f"\n{SHORT_HEADING}" not in f"\n{text}":
            continue
        found.setdefault(slug_of(path.stem).casefold(), (rel, path, text))
    names = {key: slug_of(path.stem) for key, (_, path, _) in found.items()}
    by_path = {(place.root / rel).resolve(): slug_of(path.stem) for rel, path, _ in found.values()}
    for _, path, text in found.values():
        names |= {slug_of(alias).casefold(): slug_of(path.stem) for alias in _aliases(text)}
    return [note for one in found.values() if (note := _note(place, *one, names, by_path, inside, newer))]


def _note(
    place: Place,
    rel: str,
    path: Path,
    text: str,
    names: dict[str, str],
    by_path: dict[Path, str],
    inside: Callable[[Path, str, Path], Path | None],
    newer: Path | None,
) -> Note | None:
    title, short, rest = _split(text)
    if not short:
        return None
    slug = slug_of(path.stem)
    links: dict[str, None] = {}

    def wiki(match: re.Match[str]) -> str:
        embed, target, words = match[1], match[2].strip(), (match[3] or "").strip()
        if embed and target.casefold().endswith(PICTURE_SUFFIXES):
            return f"![{words}]({target.replace(' ', '%20')})"
        other = names.get(slug_of(Path(target).name.removesuffix(".md")).casefold()) if target else None
        if other and other != slug:
            links[other] = None
            return f"[[note:{other}|{words or target}]]"
        return words or target or match[0]

    here = (place.root / rel).parent
    for match in MARKDOWN_LINK_RE.finditer(f"{short}\n{rest}"):
        if "://" not in match[1] and (other := by_path.get((here / match[1]).resolve())) and other != slug:
            links[other] = None
    short_shown, rest_shown = WIKI_RE.sub(wiki, short), WIKI_RE.sub(wiki, rest)
    pictures: dict[str, tuple[str, str, Path]] = {}
    for alt, name in PICTURE_RE.findall(f"{short_shown}\n{rest_shown}"):
        shown = name.replace("%20", " ")
        file = inside(newer, shown, newer / Path(rel).parent) if newer else None
        file = file or inside(place.root, shown, here)
        if file and file.suffix.lower() in PICTURE_SUFFIXES and len(pictures) < MOST_PICTURES:
            pictures.setdefault(name, (alt, name, file))
    front = plans.parse_frontmatter(text)
    parent = Path(rel).parent.as_posix()
    return Note(
        slug,
        path,
        title or path.stem,
        short_shown,
        rest_shown,
        front.get("created", ""),
        "" if parent == "." else parent.rsplit("/", 1)[-1],
        _aliases(text),
        (front.get(READ_KEY, "").split() or [""])[-1],
        tuple(links),
        tuple(pictures.values()),
        rel,
    )


# ---------------------------------------------------------------- read, in the note itself


def with_read(text: str, value: str) -> str:
    """`text` with `read: <value>` in its frontmatter, or without that key for ""."""
    has_front = bool(re.match(r"---\n(?:.*\n)*?---\n", text))
    if not has_front:
        return f"---\n{READ_KEY}: {value}\n---\n\n{text}" if value else text
    new = plans.rewrite_frontmatter(text, {READ_KEY: value} if value else None, () if value else (READ_KEY,))
    return new.removeprefix("---\n---\n").lstrip("\n") if new.startswith("---\n---\n") else new


def set_read(path: Path, value: str, name: str, published: Callable[[Path], bool]) -> bool:
    """Writes it into the note and commits that file alone. False where that may not be done: git does not
    track it, somebody has changed it since, or anybody can read the repo. Then nothing is touched."""
    folder = path.parent
    clean = plans.git(["status", "--porcelain", "--", path.name], folder) == ""
    if not clean or plans.git(["ls-files", "--error-unmatch", "--", path.name], folder) is None:
        return False
    if published(folder):
        return False
    before = path.read_bytes()
    text = before.decode("utf-8-sig", errors="replace").replace("\r\n", "\n")
    after = with_read(text, value)
    if after == text:
        return True
    path.write_bytes((after.replace("\n", "\r\n") if b"\r\n" in before else after).encode("utf-8"))
    subject = f"crowley: {name} {'marked as read' if value else 'is unread'}"
    body = f"The `{READ_KEY}:` key of its frontmatter, as the person's press or a changed short view left it."
    if plans.git(["commit", "-q", "-m", subject, "-m", body, "--", path.name], folder, timeout=60) is None:
        path.write_bytes(before)
        return False
    return True
