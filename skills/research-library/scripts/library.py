#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["feedparser>=6.0.14,<7", "protego>=0.7,<1"]
# ///
"""The research library's own conventions, as code: entry names, provenance files, and a check.

Adding an entry used to be a paragraph of prose an agent re-derived every time — turn a URL into
`<host>--<owner>--<repo>` by a naming rule with a documented trap in it, clone into that directory,
then hand-write a `SOURCE.md` in a fixed shape. That is a deterministic transformation, and the
failure it produces is silent: an entry that does not match the store's own convention looks
completely normal, and the store is not version-controlled, so nothing else on the machine can see
it.

    library.py name https://github.com/encode/httpx        # github.com--encode--httpx
    library.py name --from-clone $RESEARCH_HOME/repos/github.com--encode--httpx
    library.py add https://github.com/encode/httpx         # clone + SOURCE.md, canonical name
    library.py add https://github.com/encode/httpx --all-files   # keep the bytes a grep skips
    library.py add https://github.com/encode/httpx --dry-run
    library.py provenance docs/uv.pdf --url <url> --kind site-mirror --ref 2026-09-02
    library.py check --strict                              # every entry against the convention
    library.py size --min 250 --ungreppable                # what the library costs, biggest first
    library.py update                                      # refresh, each entry at its own depth
    library.py update --pages --stale 30                   # pages due, asked with If-None-Match
    library.py deepen <entry> --depth 500                  # more history, recorded as deliberate
    library.py reshallow <entry>                           # back to a depth-1 footprint, disk included
    library.py unpack <archive> --name <n> --url <u> --ref <version>   # a release archive, text-only
    library.py svn https://svn.example.org/repo/trunk/     # a Subversion tree over HTTP, text-only
    library.py page https://example.org/blog/a-post        # one web page: page.html, page.txt, SOURCE.md
    library.py cite-check notes.md                         # each cited URL: library, live, archived, invented
    library.py asset <file url>... --page <url> --license CC0   # art and tilesets, every byte kept
    library.py asset <downloaded file>... --page <url> --license CC0   # after browser_download.py

The four commands above `check` are the clone's whole lifecycle, and they are code rather than prose
for a measured reason: returning a deepened clone to its original footprint takes five git commands
in order, one of which (`git tag -d`) appears in no published guide and without which the other four
reclaim nothing while reporting success. See `reshallow` for the numbers.

`add` clones **text-only** by default — see `UNGREPPABLE_EXTENSIONS`. `--all-files` opts one clone
out, and `RESEARCH_TEXT_ONLY=0` opts a whole machine out.

Run it through uv (`uv run library.py …`), which reads the dependencies the block at the top pins;
a command that needs none also runs under a bare `python3`. `add`, `provenance`, `update`, `deepen`,
`reshallow`, `unpack`, `svn`, `page` and `asset` write, and only inside `$RESEARCH_HOME`; `name`,
`check` and `size` are read-only. `svn`, `page` and `asset` make HTTP requests themselves, to the
URLs they are given.
Every subcommand takes `--json`.

Exit codes: 0 ok, 1 error (or a finding under `check --strict`), 2 argparse usage, 3 needs-decision
— `add --all-files` found a repo the host reports as large, so the user chooses rather than the script.
"""

from __future__ import annotations

import sys

# Before any import below: `datetime.UTC` is 3.11+, and on 3.10 the failure would otherwise be an
# ImportError naming a stdlib module, with nothing pointing at the interpreter.
if sys.version_info[:2] < (3, 11):  # noqa: UP036 — runs exactly where requires-python is not enforced
    sys.exit(f"library.py needs Python 3.11 or newer; this is {sys.version.split()[0]} ({sys.executable})")

import argparse
import concurrent.futures
import contextlib
import email.utils
import fnmatch
import functools
import gzip
import hashlib
import http.client
import importlib
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import tarfile
import tempfile
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from html import escape as html_escape
from html import unescape as html_unescape
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import Any, Protocol, TypeVar
from xml.etree import ElementTree

if sys.platform == "win32":
    import ctypes

NEEDS_DECISION = 3
ROBOTS_CLOSED = 4  # one named page its site closes to robots: not fetched, not a failure
YOUTUBE_STOPPED = 5  # YouTube refused this machine, or the day's cap is used: ask it nothing more
NO_KEY = 6  # `watch`: no Gemini key can be read
GEMINI_STOPPED = 7  # `watch`: a Gemini limit or payment answer, or the free day of video is used

MB = 1024 * 1024

# Above this, an entry is worth a decision rather than a default — before it is cloned, and when a
# report is asked for. Measured 2026-09-07 over a real 71-entry, 4.8 GB library: three entries sit
# above 250 MB and hold 43% of the whole store, while a 100 MB line names fourteen and reads as a
# list of ordinary repos. A default, not a rule: `--min` moves it and `--min 0` prints everything.
PROBLEMATIC_MB = 250

BUCKETS = ("repos", "pages", "docs", "assets")
PROVENANCE = "SOURCE.md"
# The fields the store's own README requires. `note` is optional by that same README, and asking for
# it would make every conformant entry a finding. `depth` is optional for the same reason and carries
# *intent*: an entry whose history was deepened on purpose says so here, so `update` refreshes it
# without truncating it back. Absent means "nobody has said", which `update` treats as a question
# rather than as permission — see `refresh_plan`.
REQUIRED_FIELDS = ("url", "kind", "ref", "fetched")
# Local `git` subprocesses in parallel during `check`: enough to hide process start-up on Windows,
# few enough not to swamp a laptop's disk. 8 took 48 s to under 10 s on 687 entries (2026-12-10).
CHECK_WORKERS = 8
DUMB_HTTP = "dumb http transport does not support shallow"
# Forges where a repository is always exactly owner/repo, so anything after is a view of it.
OWNER_REPO_HOSTS = frozenset({"github.com", "codeberg.org", "bitbucket.org", "gitea.com", "git.sr.ht"})
DEPTH_FIELD = "depth"
FULL_DEPTH = "full"
TEXT_ONLY_FIELD = "text-only"
TEXT_ONLY_ENV = "RESEARCH_TEXT_ONLY"
# `source-snapshot`: a project's source taken at one version from something other than git — an
# unpacked release archive, a Subversion tree fetched over HTTP. Added 2026-11-26 for exactly those
# two, which had been recorded as `site-mirror` and are not one.
SNAPSHOT_KIND = "source-snapshot"
# `asset-pack`: files kept *for* their bytes — tilesets, sprite sheets, palettes, sample art — under
# `assets/`. Added 2026-11-27, when art research needed the sheets themselves and the only routes were
# a hand-written `docs/` folder or a text-only clone that drops exactly the files wanted. An asset is
# only usable if you can tell what you may do with it, so this kind must record a `license`.
ASSET_KIND = "asset-pack"
KINDS = ("repo-clone", "llms-txt-mirror", "site-mirror", SNAPSHOT_KIND, ASSET_KIND)
LICENSE_FIELD = "license"
DOWNLOADS_FIELD = "downloads"

# What a text-only clone leaves on the server. The constraint on this list is not "big" and not
# "not source" — it is that **ripgrep and grep already skip every format named here**, because both
# treat a file with a NUL byte in its first block as binary and refuse to search it. So excluding
# these cannot cost a search a single hit, which is the whole reason this is safe where excluding a
# *directory* is not: that one makes a grep silently blind, this one removes bytes the grep was
# never going to read.
#
# Measured 2026-09-08 over a real library's 80 repo entries, working trees only: 13,381 files and
# 1,286 MB are ungreppable by that rule, out of 184,279 files and 3,274 MB — 39% of the bytes, and
# PNG alone is 563 MB of it across 6,590 files. The categories below cover 97% of that weight; the
# tail is per-repo oddities (`.binobj`, `.tgv`, `.res`) not worth naming.
#
# Patterns are matched case-sensitively by git, so `IMG.PNG` survives. Deliberate: 4 files and
# 0.3 MB of the whole library carry an uppercase extension — 0.02% of the excluded weight, against
# doubling the list.
UNGREPPABLE_EXTENSIONS = (
    # images: 563 MB PNG, 181 MB GIF, 60 MB JPG, 11 MB WebP
    *("png", "jpg", "jpeg", "gif", "bmp", "tiff", "tif", "ico", "icns", "webp", "avif"),
    *("heic", "heif", "psd", "xcf", "tga", "svgz"),
    # video and audio: 181 MB MP4, 25 MB MOV
    *("mp4", "mov", "avi", "mkv", "webm", "wmv", "flv", "m4v", "mpg", "mpeg"),
    *("mp3", "wav", "ogg", "oga", "flac", "m4a", "aac", "opus", "wma", "mid", "midi"),
    # fonts: 21 MB
    *("ttf", "otf", "woff", "woff2", "eot"),
    # archives and packages: 47 MB of `.tgz` fixtures in one repo alone
    *("zip", "tar", "gz", "tgz", "bz2", "xz", "zst", "7z", "rar", "lz4"),
    *("whl", "egg", "jar", "war", "apk", "aab", "ipa", "deb", "rpm", "dmg", "iso", "msi"),
    *("crx", "xpi", "nupkg", "tgs"),
    # compiled objects and native binaries: 78 MB of `.so`, 26 MB of `.dex`
    *("so", "dylib", "dll", "exe", "o", "a", "lib", "dex", "class", "pyc", "pyo", "pyd"),
    *("wasm", "node", "bin", "elf"),
    # model weights, databases, opaque blobs
    *("onnx", "safetensors", "pt", "pth", "ckpt", "npy", "npz", "h5", "hdf5"),
    *("pkl", "pickle", "parquet", "feather", "sqlite", "sqlite3"),
    # game and graphics assets, the formats an audit found leaking into text-only clones of engine
    # repos on 2026-11-25 (NUL-byte test, PDFs and ebooks excluded): bevy 34.1 MB of `.ktx2`,
    # panda3d 10.6 MB of `.ogv` and `.egg.pz`, ursina 8.9 MB of `.blend`/`.blend1`, Defold 11.8 MB
    # with `.mobileprovision`, PixiJS `.dds`/`.ktx`, pygame-ce `.pcx`/`.wv`/`.lbm`, Fyrox `.rgs`.
    # REXPaint `.xp` is binary too and deliberately absent: a few KB each, and the repos' own code
    # loads them (the user, 2026-11-27: "let's keep .xp files in general").
    *("ktx", "ktx2", "dds", "dxt1", "blend", "blend1", "glb", "ogv", "pz"),
    *("pcx", "lbm", "wv", "xwd", "rgs", "mobileprovision"),
    # Old games' own video and audio, added 2026-12-09 with `--images`, which keeps a game's art and
    # must still leave these out: Smacker, Bink and FLIC video, Creative Voice and tracker music.
    *("smk", "bik", "bk2", "fli", "flc", "voc", "mod", "xm", "s3m", "it"),
)

# What `--images` lets back into a text-only clone. The user, 2026-12-09: "it might be useful to keep
# the sprites or image assets, but not videos or audio". Every one of these is binary, so a grep
# still skips them; they are kept to be opened, not searched. `xpm`, `pal` and `iff` are not in the
# exclusion at all (XPM is text, and the other two too rare to have been measured), so they are named
# here only to say they are images.
IMAGE_EXTENSIONS = frozenset(
    {
        *("png", "bmp", "gif", "pcx", "tga", "jpg", "jpeg", "ico", "icns", "xpm", "pal", "lbm", "iff"),
        *("webp", "avif", "tif", "tiff", "psd", "xcf", "dds", "ktx", "ktx2", "svgz", "heic", "heif", "xwd"),
    }
)
IMAGES_FIELD = "images"

# Binary to a grep and **kept anyway**, because the line that matters is document-versus-demo-asset
# rather than greppable-versus-not: an agent reads a PDF natively, so excluding one would lose
# material this library exists to hold. Measured 2026-09-08: 9 PDFs sit inside repo clones, 6.6 MB,
# **0.5% of the excluded weight** — including a 4.6 MB `flameshot-documentation.pdf`. Half a percent
# of the saving buys away the only case where this exclusion could remove something a reader wanted.
# The ebook formats appear in no clone today and cost nothing to keep; the office formats are zip
# containers that are sometimes the material.
#
# Eight of those nine are ungreppable; one carries no NUL in its first block, so ripgrep searches it
# like text. That is the NUL rule being a property of a file rather than of a format, and it is why
# the keep-list is stated as a judgement rather than derived from a scan.
#
# `.svg` needs no entry here and is the tell that this is a judgement about purpose: it is *text*,
# so the NUL rule keeps it regardless, while being a demo asset by intent.
DOCUMENT_EXTENSIONS = (
    *("pdf", "epub", "mobi", "azw3", "djvu", "chm"),
    *("docx", "xlsx", "pptx", "odt", "ods", "odp"),
)
# The branch a single-branch refspec tracks. `git clone --depth 1` implies `--single-branch`, so
# `+refs/heads/main:refs/remotes/origin/main` is what a *correct* entry looks like here — not a trap.
#
# Measured 2026-09-02 on the real library: a rule that flagged every non-wildcard refspec reported 49
# of 52 entries, including every one cloned exactly as the skill instructs. The documented trap is
# narrower — a clone made with an explicit `--branch <tag>`, which leaves HEAD detached and a refspec
# naming something that is not a moving branch, so `git fetch origin` re-fetches the same pinned ref
# forever and a refresh reports "up to date" on an entry years stale.
SINGLE_BRANCH_REFSPEC = re.compile(r"^\+?refs/heads/(?P<branch>[^:*]+):refs/remotes/origin/(?P=branch)$")
WILDCARD_REFSPEC = re.compile(r"^\+?refs/heads/\*:refs/remotes/origin/\*$")

# scp-style `git@host:owner/repo.git`. The host must carry a dot and the path must not start with
# a slash, or `ftp://host/owner/repo` parses as host `ftp` with a path of `//host/owner/repo` and
# yields a plausible, wrong entry name instead of an error.
SCP_URL = re.compile(r"^(?:(?P<user>[\w.-]+)@)?(?P<host>[\w-]+(?:\.[\w-]+)+):(?P<path>[\w.~-][\w./~-]*)$")
SCHEME_URL = re.compile(r"^(?:git\+)?(?P<scheme>https?|ssh|git)://(?:[\w.-]+(?::[^@]*)?@)?(?P<rest>.+)$", re.IGNORECASE)


class LibraryError(Exception):
    """Anything the caller can fix by passing a different argument."""


@dataclass(frozen=True)
class Ran:
    argv: tuple[str, ...]
    code: int
    out: str
    err: str

    @property
    def ok(self) -> bool:
        return self.code == 0


class Runner(Protocol):
    """Every git call, behind one seam, so the naming and checking logic is testable with none."""

    def __call__(self, argv: Sequence[str], cwd: Path | None = None) -> Ran: ...


class LiveRunner:
    def __init__(self, timeout: float = 300.0) -> None:
        self.timeout: float = timeout

    def __call__(self, argv: Sequence[str], cwd: Path | None = None) -> Ran:
        args = [str(a) for a in argv]
        try:
            proc = subprocess.run(
                args,
                cwd=str(cwd) if cwd else None,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=self.timeout,
            )
        except FileNotFoundError:
            return Ran(tuple(args), 127, "", f"{args[0]}: not found")
        except subprocess.TimeoutExpired:
            return Ran(tuple(args), 124, "", f"timed out after {self.timeout:.0f}s")
        return Ran(tuple(args), proc.returncode, proc.stdout, proc.stderr)


# --------------------------------------------------------------------------------------------
# the store


def store_root(explicit: str | None = None) -> Path:
    """`$RESEARCH_HOME`, or the documented default — and never a guess beyond those two.

    The skill's own rule: if the library does not exist, say so and offer to create it rather than
    silently falling back to fetching from the web. So a missing store is an error here, not a
    directory this script creates on the way past.
    """
    raw = explicit or os.environ.get("RESEARCH_HOME") or str(Path.home() / "research")
    root = Path(raw).expanduser()
    if not root.is_dir():
        raise LibraryError(
            f"no research library at {root} — `library.py init` creates it there (ask the user first), "
            "or set RESEARCH_HOME to one that exists"
        )
    return root


def library_path(explicit: str | None = None) -> Path:
    """Where the library is or would be, without requiring it to exist."""
    return Path(explicit or os.environ.get("RESEARCH_HOME") or str(Path.home() / "research")).expanduser()


def cmd_init(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """Create the library and its four buckets, then an empty index. Idempotent: an existing library
    is reported and left as it is, its missing buckets added.

    Added 2026-12-10 so the skill works on a machine with no setup at all. Before it, a first use
    met "create it deliberately" and nothing that did, so an agent either stopped or improvised a
    layout the rest of the script would not recognise.
    """
    root = library_path(args.root)
    existed = root.is_dir()
    missing = [bucket for bucket in BUCKETS if not (root / bucket).is_dir()]
    payload: dict[str, Any] = {"root": str(root), "existed": existed, "created": missing}
    if args.dry_run:
        if not args.json:
            print(f"would create {root}" if not existed else f"{root} exists", end="")
            print(f"; buckets to add: {', '.join(missing)}" if missing else "")
        return payload
    for bucket in missing:
        (root / bucket).mkdir(parents=True, exist_ok=True)
    quiet = argparse.Namespace(root=str(root), kind=None, grep=None, json=True)
    cmd_index(quiet, runner)
    default = root == Path.home() / "research"
    payload["needs_env"] = not default and os.environ.get("RESEARCH_HOME") != str(root)
    if not args.json:
        print(f"{'library ready' if existed else 'created the research library'} at {root}")
        if missing and existed:
            print(f"  added the missing buckets: {', '.join(missing)}")
        if payload["needs_env"]:
            print(f"  not the default location: export RESEARCH_HOME={root} in your shell profile")
    return payload


# --------------------------------------------------------------------------------------------
# naming


def entry_name(url: str) -> str:
    """`<host>--<owner>--<repo>`, for every host, with no special case for the popular one."""
    host, segments = url_parts(url)
    return "--".join([host, *segments])


def url_parts(url: str) -> tuple[str, list[str]]:
    """The host and the path segments naming a repository, which `entry_name` joins with `--`.

    Handles the three spellings a remote actually arrives in — `https://host/owner/repo(.git)`,
    the scp-style `git@host:owner/repo.git`, and `ssh://git@host/owner/repo` — plus a `git+` prefix,
    because that is how a dependency URL is written and it is the form most likely to be pasted.

    A nested group (GitLab subgroups) keeps every segment: `gitlab.com/group/sub/proj` becomes
    `gitlab.com--group--sub--proj`. Dropping the middle segments would collide two projects whose
    names match under different subgroups, and a silent collision in a store nothing version-controls
    is the worst failure this convention has.

    Case is preserved below the host, because the store already holds `gitlab.gnome.org--GNOME--…`
    and a rename would orphan every `AGENTS.md` pointing at it. The host itself is lowercased, since
    DNS is case-insensitive and two spellings of one host are the same host.
    """
    # A browser's copy of a repo URL carries ?tab=… or #readme, which name a view, not a repository.
    raw = re.split(r"[?#]", url.strip(), maxsplit=1)[0].rstrip("/")
    if not raw:
        raise LibraryError("empty URL")

    scheme = SCHEME_URL.match(raw)
    if scheme:
        rest = scheme.group("rest")
        host, _, path = rest.partition("/")
    else:
        scp = SCP_URL.match(raw)
        if not scp:
            raise LibraryError(f"cannot read a host and path out of {url!r}")
        host, path = scp.group("host"), scp.group("path")

    host = host.split("@")[-1].split(":")[0].lower()
    host = host.removeprefix("www.")
    path = path.strip("/")
    path = path.removesuffix(".git")
    segments = [s for s in path.split("/") if s and s != "~"]
    # A browser's copy of a file or folder carries the view after the repository: GitHub's
    # `/tree/main/crates`, GitLab's `/-/blob/main/x`. Named as given, `name` returned
    # `github.com--astral-sh--ruff--tree--main--crates` (measured 2026-12-10). On a host that is
    # always owner/repo, the first two segments are the repository; on any host, GitLab's `-`
    # separator ends it, and nothing before it is cut, so a subgroup still keeps every segment.
    if "-" in segments:
        segments = segments[: segments.index("-")]
    if host in OWNER_REPO_HOSTS:
        segments = segments[:2]
    if not host or not segments:
        raise LibraryError(f"cannot read a host and path out of {url!r}")
    return host, segments


# --------------------------------------------------------------------------------------------
# a package name as the source: `add pypi:httpx`, `add npm:zod@3.22.0`
#
# opensrc (vercel-labs) resolves a package through its registry and clones its source at the
# version's tag; research-library already resolves a package's repository for `package_health.py`,
# so `add` reuses that resolution rather than a second copy of it. Without a version the entry is an
# ordinary clone that tracks the default branch. With one it is a separate entry per version,
# `<name>@<version>`, cloned at that version's tag and **pinned on purpose**: `update` skips it and
# `check` does not report its detached HEAD, because `version:` in its provenance says it was meant.
# Decided by the user 2026-12-10 ("pinned versions too"), knowing the pinned-tag refresh trap in
# references/rationale.md is exactly what such an entry is — which is why the record says so.

PACKAGE_SPEC = re.compile(r"^(?P<eco>pypi|npm|crates):(?P<name>(?:@[^/@\s]+/)?[^@\s]+?)(?:@(?P<version>[^@\s]+))?$")
VERSION_FIELD = "version"
PACKAGE_FIELD = "package"


@dataclass(frozen=True)
class AddSource:
    """What a package spec adds to an ordinary `add`; all empty for a URL."""

    suffix: str = ""
    clone_args: tuple[str, ...] = ()
    fields: str = ""


@functools.cache
def health_module() -> Any:
    """`package_health.py`, the sibling that owns every registry call, loaded by path."""
    path = Path(__file__).with_name("package_health.py")
    spec = importlib.util.spec_from_file_location("research_library_health", path)
    if spec is None or spec.loader is None:  # pragma: no cover — the file ships beside this one
        raise LibraryError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class YouTubeStopped(LibraryError):
    """The machine's YouTube queue asks nothing more: YouTube refused, or the day's cap is used."""


class NoGeminiKey(LibraryError):
    """`watch` has no key it can read."""


class GeminiStopped(LibraryError):
    """`watch` sends nothing more: a Gemini limit or payment answer, or the free day of video is used."""


@functools.cache
def youtube_module() -> Any:
    """`polite_youtube.py`, the sibling every YouTube request goes through, loaded by path."""
    path = Path(__file__).with_name("polite_youtube.py")
    spec = importlib.util.spec_from_file_location("research_library_youtube", path)
    if spec is None or spec.loader is None:  # pragma: no cover — the file ships beside this one
        raise LibraryError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@functools.cache
def youtube_store() -> Any:
    """`youtube_store.py`, the sibling that keeps what YouTube answered, loaded by path."""
    path = Path(__file__).with_name("youtube_store.py")
    spec = importlib.util.spec_from_file_location("research_library_youtube_store", path)
    if spec is None or spec.loader is None:  # pragma: no cover — the file ships beside this one
        raise LibraryError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def youtube_gate() -> Any:
    return youtube_module().Gate(error=YouTubeStopped)


@functools.cache
def gemini_video() -> Any:
    """`gemini_video.py`, the sibling that asks the Gemini API about a video, loaded by path."""
    path = Path(__file__).with_name("gemini_video.py")
    spec = importlib.util.spec_from_file_location("research_library_gemini_video", path)
    if spec is None or spec.loader is None:  # pragma: no cover — the file ships beside this one
        raise LibraryError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def gemini_quota() -> Any:
    """The day's seconds of video, in the machine's place: a relocated library has the same one."""
    return gemini_video().Quota(youtube_module().base_dirs()[0].with_name("gemini"))


def package_repository(eco: str, name: str, transport: Any = None) -> str:
    """The GitHub repository a registry names for a package, as a clonable URL."""
    health = health_module()
    transport = transport or health.LiveTransport()
    try:
        meta = getattr(transport, eco)(name)
    except health.HealthError as error:
        raise LibraryError(f"{eco}:{name}: {error}") from error
    readers = {
        "pypi": lambda: health.pypi_repo(meta.get("info") or {}),
        "npm": lambda: health.npm_repo(meta),
        "crates": lambda: health.crates_repo(meta.get("crate") or {}),
    }
    choice = readers[eco]()
    if not choice.repo:
        raise LibraryError(f"{eco}:{name}: {choice.origin} — pass the repository's URL to `add` instead")
    return f"https://github.com/{choice.repo}"


def version_tag(runner: Runner, url: str, name: str, version: str) -> str:
    """The tag a project cut for `version`, by the spellings projects actually use."""
    ran = runner(["git", "ls-remote", "--tags", "--refs", url])
    if not ran.ok:
        raise LibraryError(f"could not list the tags of {url}: {ran.err.strip() or ran.code}")
    tags = {line.split("refs/tags/", 1)[1].strip() for line in ran.out.splitlines() if "refs/tags/" in line}
    short = name.rsplit("/", 1)[-1]
    spellings = (f"v{version}", version, f"{name}@{version}", f"{short}@{version}", f"{short}-v{version}")
    spellings += (f"{short}-{version}", f"{short}/v{version}", f"release-{version}")
    if found := next((tag for tag in spellings if tag in tags), None):
        return found
    near = sorted(tag for tag in tags if version in tag)[:5]
    raise LibraryError(
        f"no tag of {url} names {version} (tried {', '.join(spellings[:3])}, …); "
        f"tags containing it: {', '.join(near) or 'none'}"
    )


def add_source(args: argparse.Namespace, runner: Runner, transport: Any = None) -> AddSource:
    """Turn a package spec in `args.url` into its repository URL, and say what pinning adds."""
    spec = PACKAGE_SPEC.match(args.url.strip())
    if not spec:
        return AddSource()
    eco, name, version = spec["eco"], spec["name"], spec["version"]
    args.url = package_repository(eco, name, transport)
    fields = f"{PACKAGE_FIELD}: {eco}:{name}\n"
    if not version:
        return AddSource(fields=fields)
    tag = f"<the tag naming {version}>" if args.dry_run else version_tag(runner, args.url, name, version)
    return AddSource(f"@{version}", ("--branch", tag), fields + f"{VERSION_FIELD}: {version}\n")


def recorded_version(entry: Path) -> str:
    """The version a package entry is pinned to, or "" for an entry that tracks its branch."""
    path = provenance_path(entry)
    if not path.is_file():
        return ""
    return parse_provenance(path.read_text(encoding="utf-8", errors="replace")).get(VERSION_FIELD, "").strip()


def repository_url(url: str) -> str:
    """The clonable URL of the repository a web URL views, or the URL unchanged.

    Only an http(s) URL whose path names more than the repository is rewritten: `git clone` of
    `https://github.com/o/r/tree/main` fails with "not found", while ssh and scp spellings never
    carry a view.
    """
    scheme = SCHEME_URL.match(url.strip())
    if not scheme or not url.strip().lower().startswith(("http://", "https://")):
        return url
    host, segments = url_parts(url)
    given = re.split(r"[?#]", scheme.group("rest"), maxsplit=1)[0].partition("/")[2].strip("/").removesuffix(".git")
    if given == "/".join(segments) and not re.search(r"[?#]", url):
        return url
    return f"https://{host}/{'/'.join(segments)}"


def clone_origin(runner: Runner, path: Path) -> str | None:
    ran = runner(["git", "-C", str(path), "remote", "get-url", "origin"])
    return ran.out.strip() if ran.ok and ran.out.strip() else None


def canonical_name(runner: Runner, path: Path) -> str | None:
    """The name an existing clone *should* have, read from its own `origin` rather than from the URL
    somebody typed. Self-hosted instances look like the popular host and are not it, and a redirect
    can move a repo to a new owner without the URL you cloned from ever saying so."""
    origin = clone_origin(runner, path)
    return entry_name(origin) if origin else None


# --------------------------------------------------------------------------------------------
# provenance files


def provenance_path(entry: Path) -> Path:
    """`SOURCE.md` inside a directory entry, `<file>.source.md` beside a flat one."""
    return entry / PROVENANCE if entry.is_dir() else entry.with_name(entry.name + ".source.md")


def render_provenance(
    url: str,
    kind: str,
    ref: str,
    fetched: str,
    note: str = "",
    depth: str = "",
    text_only: bool = False,
    licence: str = "",
    images: bool = False,
    downloads: Sequence[str] = (),
    extra: Sequence[tuple[str, str]] = (),
) -> str:
    lines = [f"url: {url}", f"kind: {kind}", f"ref: {ref}", f"fetched: {fetched}"]
    lines.extend(f"{key}: {value}" for key, value in extra if value)
    if licence:
        lines.append(f"{LICENSE_FIELD}: {licence}")
    if downloads:
        lines.append(f"{DOWNLOADS_FIELD}: {' '.join(downloads)}")
    if depth:
        lines.append(f"{DEPTH_FIELD}: {depth}")
    if text_only:
        # Recorded rather than inferred from a file listing: an entry whose checkout is a subset of
        # its own HEAD has to say so, or the next reader assumes a grep over it saw everything.
        lines.append(f"{TEXT_ONLY_FIELD}: yes")
        if images:
            lines.append(f"{IMAGES_FIELD}: yes")
    if note:
        lines.append(f"note: {note}")
    return "\n".join(lines) + "\n"


def set_provenance_field(entry: Path, key: str, value: str) -> None:
    """Rewrite one field in an entry's provenance, leaving every other line where it was.

    A line edit rather than parse-and-re-render: the file is hand-editable by design and its `note`
    can be prose the author wrote, so round-tripping it through the renderer would quietly reflow or
    drop anything the parser does not model.
    """
    path = provenance_path(entry)
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []
    replacement = f"{key}: {value}"
    for index, line in enumerate(lines):
        name, sep, _ = line.partition(":")
        if sep and name.strip().lower() == key:
            lines[index] = replacement
            break
    else:
        lines.append(replacement)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def recorded_depth(entry: Path) -> str:
    """What the entry says its history is *meant* to be, or "" when nobody has said."""
    path = provenance_path(entry)
    if not path.is_file():
        return ""
    return parse_provenance(path.read_text(encoding="utf-8", errors="replace")).get(DEPTH_FIELD, "")


def parse_provenance(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() and not key.startswith(" "):
            fields[key.strip().lower()] = value.strip()
    return fields


def today() -> str:
    return datetime.now(UTC).date().isoformat()


# --------------------------------------------------------------------------------------------
# text-only clones


def sparse_patterns() -> list[str]:
    """`/*` then one negation per ungreppable extension, for `sparse-checkout set --no-cone`.

    **Non-cone**, because cone mode matches directories and the criterion here is file type — the
    two are not interchangeable and cone mode cannot express this at all. Git's own documentation
    calls non-cone mode deprecated and recommends cone mode; read 2026-09-08 in
    `Documentation/git-sparse-checkout.adoc`, and `Documentation/BreakingChanges.adoc` does not
    mention sparse-checkout at all, so nothing is scheduled for removal. If it ever is, the fallback
    is the same mechanism one layer down — write `.git/info/sparse-checkout` and set
    `core.sparseCheckout` directly, which is plumbing rather than the deprecated porcelain.
    """
    return ["/*", *(f"!*.{extension}" for extension in UNGREPPABLE_EXTENSIONS)]


def image_patterns() -> list[str]:
    """The text-only set with the image formats let back in: `--images`, for an old game whose
    sprites and palettes are what you came for, while its video and audio stay on the server."""
    return ["/*", *(f"!*.{extension}" for extension in UNGREPPABLE_EXTENSIONS if extension not in IMAGE_EXTENSIONS)]


def checkout_patterns(images: bool) -> list[str]:
    return image_patterns() if images else sparse_patterns()


def text_only_default() -> bool:
    """On, unless `$RESEARCH_TEXT_ONLY` turns it off for the whole machine.

    Default-on because the library's stated purpose is text search and the excluded bytes are
    useless for it by construction — 41% of the working-tree weight, measured. The env var is the
    way a machine that wants the old behaviour states it once rather than remembering a flag; the
    flags below still win over it, per call.
    """
    return os.environ.get(TEXT_ONLY_ENV, "").strip().lower() not in ("0", "false", "no", "off")


# What a clone's working tree keeps, narrowest first: the flags of `add` and `mode`, and the
# values of a lens's `checkout`.
CHECKOUT_MODES = ("text-only", "images", "all-files")


def flag_checkout(args: argparse.Namespace) -> str:
    """The mode a flag asks for, or ""."""
    if args.all_files:
        return "all-files"
    if getattr(args, "images", False):
        return "images"
    return "text-only" if args.text_only else ""


def checkout_mode(args: argparse.Namespace) -> tuple[str, Path | None]:
    """The mode `add` clones in, and the lens file that chose it: the flag, else what the project
    here asks (`checkout` in its lens), else the machine's default. The lens beats
    `$RESEARCH_TEXT_ONLY`: it is the nearer statement, made for this project's study."""
    if asked := flag_checkout(args):
        return asked, None
    asked, lens = project_checkout()
    if asked:
        return asked, lens
    return ("text-only" if text_only_default() else "all-files"), None


def _asked_by(mode: str, lens: Path | None, *, quiet: bool) -> dict[str, str]:
    """Say which lens chose the mode, when one did, and record it in the command's payload."""
    if not lens:
        return {}
    if not quiet:
        print(f"checkout: {mode}, as {lens} asks")
    return {"checkout_from": str(lens)}


def recorded_checkout(entry: Path) -> str:
    """The mode an entry's provenance says its working tree is in."""
    if not recorded_text_only(entry):
        return "all-files"
    return "images" if recorded_images(entry) else "text-only"


def recorded_images(entry: Path) -> bool:
    path = provenance_path(entry)
    if not path.is_file():
        return False
    value = parse_provenance(path.read_text(encoding="utf-8", errors="replace")).get(IMAGES_FIELD, "")
    return value.strip().lower() in ("yes", "true", "1")


def checkout_keeps_images(entry: Path) -> bool | None:
    """What the clone's own sparse list says: None when it has none to read."""
    listing = entry / ".git" / "info" / "sparse-checkout"
    if not listing.is_file():
        return None
    return "!*.png" not in listing.read_text(encoding="utf-8", errors="replace").split()


def is_sparse(runner: Runner, entry: Path) -> bool:
    """Whether this clone's working tree is a subset of its own HEAD, whatever put it that way."""
    ran = runner(["git", "-C", str(entry), "config", "--get", "core.sparseCheckout"])
    return ran.ok and ran.out.strip().lower() == "true"


def recorded_text_only(entry: Path) -> bool:
    path = provenance_path(entry)
    if not path.is_file():
        return False
    value = parse_provenance(path.read_text(encoding="utf-8", errors="replace")).get(TEXT_ONLY_FIELD, "")
    return value.strip().lower() in ("yes", "true", "1")


def is_ungreppable(path: Path) -> bool:
    """Ripgrep's own rule, and the reason the extension list above is safe: a NUL byte in the first
    block means every text search on this machine skips the file."""
    try:
        with path.open("rb") as handle:
            return b"\0" in handle.read(8192)
    except OSError:
        return False


def ungreppable_bytes(entry: Path) -> int:
    """What a text search cannot read in this entry, by content rather than by extension.

    Deliberately not derived from `UNGREPPABLE_EXTENSIONS`: patterns are what the *exclusion* can
    express, and content is what is actually there, so measuring by content is the only way the
    report can contradict the patterns. It is how the extensionless residue stays visible — 620
    files and 16 MB library-wide, 1.25% of the ungreppable weight, which no extension pattern can
    reach and which is small enough to be the answer rather than a second filter.

    `.git` is skipped: its packs are binary by nature and nobody greps them. Cost measured
    2026-09-08 on a 79-entry, 3 GB library: 184,279 files in 2.9s warm, which is why it is a flag on
    `size` rather than a column that is always paid for.
    """
    total = 0
    stack = [entry]
    while stack:
        try:
            with os.scandir(stack.pop()) as items:
                for item in items:
                    if item.is_symlink():
                        continue
                    if item.is_dir(follow_symlinks=False):
                        if item.name != ".git":
                            stack.append(Path(item.path))
                    elif is_ungreppable(Path(item.path)):
                        total += item.stat(follow_symlinks=False).st_size
        except OSError:
            continue
    return total


# --------------------------------------------------------------------------------------------
# add


def reported_size_mb(runner: Runner, url: str) -> int | None:
    """What the host says the repository weighs, in MB, or None when nothing can say.

    GitHub's API only, through `gh`, which this skill already depends on for package health. It
    reports the **packed** repository, so it is a trigger and never a number: measured 2026-09-07
    against five real entries at depth 1, on-disk cost ran from 0.23x the reported size (`cpython`,
    851 MB reported, 192 MB on disk) to 1.32x (`Roo-Code`, 359 reported, 473 on disk). A 5.7x spread,
    and not even an upper bound — so the warning below says a repo is large and refuses to predict by
    how much. Quoting a figure would have been wrong by 4x in the reassuring direction on `cpython`.
    """
    # From the URL's own segments, not the joined name: a repo may itself be named `a--b`, which the
    # name cannot tell from a deeper path, so such a repo was never asked about (audit, 2026-12-10).
    host, segments = url_parts(url)
    if host != "github.com" or len(segments) != 2:
        return None
    owner, repo = segments
    ran = runner(["gh", "api", f"repos/{owner}/{repo}", "--jq", ".size"])
    return round(int(ran.out.strip()) / 1024) if ran.ok and ran.out.strip().isdigit() else None


def cmd_add(args: argparse.Namespace, runner: Runner, transport: Any = None) -> dict[str, Any]:
    root = store_root(args.root)
    source = add_source(args, runner, transport)  # `pypi:httpx` becomes its repository's URL
    name = entry_name(args.url) + source.suffix
    target = held_entry(root, "repos", name)
    root = target.parent.parent
    depth = [] if args.full else ["--depth", str(args.depth)]
    mode, lens = checkout_mode(args)
    text_only = mode != "all-files"
    # `--filter=blob:none` and `--sparse` are useless apart and transformative together, which is
    # the measurement that produced this shape. The filter alone defers nothing at depth 1, because
    # the checkout materialises every blob at HEAD anyway; give the clone a sparse set and the
    # excluded blobs are never wanted, so they are never fetched. Probed 2026-09-07 on a 97%-binary
    # repo, same commit three ways: `--depth 1` was 144 MB total; adding the sparse patterns took
    # the working tree from 72,960 KB to 2,348 KB while `.git` stayed at 71,204 KB; adding the
    # filter took `.git` to **644 KB**. 48x, and `grep -rIl` returned the identical 185 files in all
    # three.
    lever = ["--filter=blob:none", "--sparse"] if text_only else []
    # Git for Windows refuses a path over 260 characters unless `core.longpaths` is on, and deep
    # snapshot-test trees pass that easily from a store under a home directory. Measured 2026-11-26
    # on `astral-sh/ruff`: the text-only `sparse-checkout set` exited 254 on
    # `crates/ruff_linter/src/rules/airflow/snapshots/...` without it and 0 with it, so the entry
    # fell back to every file. `clone -c` writes it into the new clone's own config before anything
    # is checked out, so the sparse step and every later `update` inherit it; git elsewhere ignores
    # the key.
    args.url = repository_url(args.url)  # a browser's copy of a folder or file clones the repo it views
    clone = ["git", "clone", "-c", "core.longpaths=true", *depth, *lever, *source.clone_args, args.url, str(target)]
    payload: dict[str, Any] = {"url": args.url, "name": name, "path": str(target), "clone": clone, "checkout": mode}
    payload |= _asked_by(mode, lens, quiet=args.json)

    if target.exists():
        return _already_here(runner, root, target, name, payload, args)

    if args.dry_run:
        # Before the size probe, deliberately: a dry run runs nothing at all, which is a contract
        # this file's tests assert rather than assume.
        return payload | _dry_run(args, target, clone, text_only=text_only, images=mode == "images")

    # Only a checkout of every file is gated. GitHub's figure is the packed whole history, binaries
    # included, which a text-only depth-1 clone fetches almost none of. Measured 2026-11-29 on
    # `CleverRaven/Cataclysm-DDA`: 12,256 MB reported, 143 MB on disk text-only (1.2%), and the gate
    # had made a subagent skip it. The user: "don't be afraid to clone larger things, since the
    # research library excludes large assets". A text-only clone reports its real size afterwards
    # instead, so a surprise is seen rather than prevented.
    reported = None if args.yes or text_only else reported_size_mb(runner, args.url)
    payload["reported_mb"] = reported
    if reported is not None and reported >= args.min:
        # Exit 3 rather than prompting: this runs inside an agent's Bash call, where an interactive
        # prompt hangs with nothing to type into. The decision goes back to the user with the number
        # that prompted it, which is the shape `plan-conveyor` uses for a repo no rule routes.
        print(
            f"{name}: the host reports {reported} MB packed, at or above the {args.min} MB line.\n"
            "On-disk cost has run between 0.2x and 1.3x of that figure across this library, so this\n"
            "may be large and the number is not a prediction. Clone it with --yes, or narrow the source.",
            file=sys.stderr,
        )
        payload["needs_decision"] = True
        return payload

    dumb = _clone(runner, target, clone, depth, payload)

    moved = rename_to_canonical(runner, root, target, name, suffix=source.suffix)
    if moved != target:
        target = moved
        payload |= {"renamed_from": name, "name": target.name, "path": str(target)}

    images = text_only and mode == "images"
    failure = apply_text_only(runner, target, images=images) if text_only else ""
    text_only = text_only and not failure
    images = images and text_only

    origin = clone_origin(runner, target) or args.url
    ref = args.ref or head_ref(runner, target)
    # Recorded at clone time when it is anything but the default, so `update` never has to guess
    # whether a deep entry was meant — the guess it would otherwise make is the one that truncates.
    kept = FULL_DEPTH if args.full or dumb else (str(args.depth) if args.depth != 1 else "")
    body = render_provenance(
        origin,
        args.kind,
        ref,
        today(),
        args.note or ("the host serves dumb HTTP, which cannot clone shallow" if dumb else ""),
        depth=kept,
        text_only=text_only,
        licence=args.license or "",
        images=images,
    )
    body += source.fields
    (target / PROVENANCE).write_text(body, encoding="utf-8", newline="\n")
    on_disk = tree_size(target)
    payload |= {"provenance": body, "ref": ref, "origin": origin, "text_only": text_only, "on_disk_mb": mb(on_disk)}

    # After the provenance file, deliberately. The entry on disk is a complete clone with a correct
    # provenance file by this point, so the failure is loud without also leaving behind the store's
    # characteristic silent shape: a directory that looks like a conformant entry and is not one.
    if failure:
        raise LibraryError(failure)

    if not args.json:
        shown = f"{on_disk / MB:.1f}" if on_disk < 10 * MB else str(mb(on_disk))
        mode = ", text and images" if images else (", text-only" if text_only else "")
        print(f"added {target}  ({shown} MB on disk{mode})")
        if payload.get("renamed_from"):
            print(f"  renamed from {payload['renamed_from']} — the remote resolves to a different name")
        print(f"  {target / PROVENANCE}:")
        for line in body.splitlines():
            print(f"    {line}")
    return payload


def _already_here(
    runner: Runner, root: Path, target: Path, name: str, payload: dict[str, Any], args: argparse.Namespace
) -> dict[str, Any]:
    """The same repo already here is the answer, not an error — and with `--update`, a refresh.

    Agents add a list of repos in a loop, and three such loops broke on one entry an earlier session
    had added (transcripts, 2026-11-25..12-10). Anything else at the path — a half-made clone,
    another origin — still refuses, because adding over it would hide what is wrong. `--update` is
    ghq's `get -u`: one call brings a list of URLs current, whether each is new or not.
    """
    origin = clone_origin(runner, target) if (target / ".git").exists() else None
    if not origin or entry_name(origin) != name.partition("@")[0]:  # a pinned entry is `<name>@<version>`
        raise LibraryError(f"{target} already exists — refresh it instead of re-adding it")
    payload |= {"exists": True, "ref": head_ref(runner, target)}
    # A project that asks for more than an earlier session kept gets it: widened in place, never
    # narrowed, so another project's images are not taken away by this one's `add`.
    wanted = payload.get("checkout", "")
    if payload.get("checkout_from") and CHECKOUT_MODES.index(wanted) > CHECKOUT_MODES.index(recorded_checkout(target)):
        payload["widened"] = set_checkout(runner, target, wanted, dry_run=args.dry_run, quiet=args.json)
    if args.update:
        payload["updated"] = update_one(runner, root, target, dry_run=args.dry_run)
        if not args.json:
            _print_update(payload["updated"])
    elif not args.json:
        print(f"already in the library: {target} ({payload['ref']}) — `add --update` or `update {name}` refreshes it")
    return payload


def _clone(runner: Runner, target: Path, clone: list[str], depth: list[str], payload: dict[str, Any]) -> bool:
    """Run the clone; True when the host forced a full one.

    A host serving git over "dumb" HTTP (a plain web server, no git backend) can only hand over the
    whole history: `fatal: dumb http transport does not support shallow capabilities`, seen 2026-11
    on git.joeyh.name. One full clone is the only way in, and the entry records it as `depth: full`
    so `update` never asks that host for a shallow fetch either.
    """
    ran = runner(clone)
    dumb = not ran.ok and DUMB_HTTP in ran.err
    if dumb:
        _ = clone_failure(target, ran)  # clears anything the refused attempt left
        clone = [part for part in clone if part not in (*depth, "--filter=blob:none")]
        payload |= {"clone": clone, "dumb_http": True}
        ran = runner(clone)
    if not ran.ok:
        raise LibraryError(clone_failure(target, ran))
    return dumb


def clone_failure(target: Path, ran: Ran) -> str:
    """Why the clone failed, with what it left behind removed.

    `git clone` deletes its directory when the fetch fails but keeps it when only the checkout does
    ("Clone succeeded, but checkout failed", exit 128), and what it keeps is a `.git` with nothing
    checked out and no provenance file: an entry `check` then reports, and one a grep searches as
    though it were empty. `add` refused an existing target before cloning, so whatever is there now
    is this clone's own and nobody else's work.
    """
    reason = ran.err.strip() or ran.out.strip() or str(ran.code)
    message = f"clone failed ({ran.code}): {reason}"
    if target.exists():
        # `onexc` is 3.12+ and `onerror` is deprecated from 3.12; the handler fits both shapes.
        if sys.version_info >= (3, 12):
            shutil.rmtree(target, onexc=_clear_read_only)
        else:
            shutil.rmtree(target, onerror=_clear_read_only)
        message += f"\nremoved the partial clone at {target}"
    if "invalid path" in reason:
        # Measured 2026-11-26 on `g-plane/pretty_yaml`, whose YAML-spec fixtures carry `"` in their
        # names: Git for Windows rejects the whole tree at index time, so excluding the paths with a
        # sparse pattern before checkout fails the same way. The one setting that gets past it,
        # `core.protectNTFS=false`, is a security protection and is not a library's to turn off.
        message += (
            '\nthe tree has a path this filesystem cannot hold (on Windows: " : < > | ? *), and no '
            "sparse pattern avoids it — clone it on Linux or WSL, or take a release archive instead"
        )
    return message


def _clear_read_only(function: Any, path: str, _excinfo: Any) -> None:
    """Git marks pack files read-only, which stops `rmtree` on Windows; clear the bit and retry."""
    Path(path).chmod(stat.S_IWRITE)
    function(path)


def _dry_run(
    args: argparse.Namespace, target: Path, clone: list[str], *, text_only: bool, images: bool = False
) -> dict[str, Any]:
    """Both commands and the file they would write, with nothing run and nothing on disk."""
    sparse = ["git", "-C", str(target), "sparse-checkout", "set", "--no-cone", *checkout_patterns(images)]
    provenance = render_provenance(args.url, "repo-clone", "<ref>", today(), text_only=text_only, images=images)
    payload: dict[str, Any] = {"dry_run": True, "provenance": provenance, "text_only": text_only}
    if text_only:
        payload["sparse"] = sparse
    if not args.json:
        print(" ".join(clone))
        if text_only:
            print(" ".join(sparse))
        print(f"\n# {target / PROVENANCE}\n{provenance}")
    return payload


def rename_to_canonical(runner: Runner, root: Path, target: Path, name: str, suffix: str = "") -> Path:
    """Where this entry belongs once its own remote has been asked, which may not be where it landed.

    The name is re-derived from the clone's `origin` rather than from the URL that was passed: a
    redirect (a repo renamed or transferred) resolves silently, and the entry would otherwise carry
    a name nothing else on the machine agrees with. A pinned package entry keeps its `@<version>`.
    """
    canonical = canonical_name(runner, target)
    real = canonical + suffix if canonical else name
    if real == name:
        return target
    destination = root / "repos" / real
    destination.parent.mkdir(parents=True, exist_ok=True)
    target.rename(destination)
    return destination


def apply_text_only(runner: Runner, target: Path, images: bool = False) -> str:
    """Narrow the checkout to what a grep can read, or say why the entry is not text-only after all.

    The repair matters more than the exclusion does. A clone made with `--sparse` starts with only
    its root files checked out, so a failed `sparse-checkout set` leaves an entry that is present,
    is a real git clone, passes every `check` this file makes — and holds almost none of the repo.
    `sparse-checkout disable` restores the full checkout, refetching from the promisor pack what the
    filter deferred, which is exactly the `--all-files` outcome.
    """
    ran = runner(["git", "-C", str(target), "sparse-checkout", "set", "--no-cone", *checkout_patterns(images)])
    if ran.ok:
        return ""
    reason = ran.err.strip() or ran.out.strip() or str(ran.code)
    undo = runner(["git", "-C", str(target), "sparse-checkout", "disable"])
    repaired = (
        "the checkout was restored to every file, so the entry is complete and is not text-only"
        if undo.ok
        else "AND restoring the full checkout also failed — this entry holds only its root files, re-add it"
    )
    return f"sparse-checkout failed ({reason}); {repaired}"


def drop_provenance_field(entry: Path, key: str) -> None:
    path = provenance_path(entry)
    if not path.is_file():
        return
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    kept = [line for line in lines if line.partition(":")[0].strip().lower() != key]
    path.write_text("\n".join(kept) + "\n", encoding="utf-8", newline="\n")


def set_checkout(runner: Runner, entry: Path, mode: str, *, dry_run: bool, quiet: bool) -> dict[str, Any]:
    """Put an existing clone's working tree in `mode` and record it.

    Narrowing needs nothing from the network; widening a clone made with `--filter=blob:none`
    fetches the newly wanted blobs from the remote on the way, which is what a re-add would fetch,
    without the re-add's rename and provenance churn."""
    if mode == "all-files":
        command = ["git", "-C", str(entry), "sparse-checkout", "disable"]
    else:
        command = ["git", "-C", str(entry), "sparse-checkout", "set", "--no-cone", *checkout_patterns(mode == "images")]
    payload: dict[str, Any] = {"entry": entry.name, "mode": mode, "command": command}
    if dry_run:
        if not quiet:
            print(" ".join(command[:6]) + (" <patterns>" if len(command) > 6 else ""))
        return payload | {"dry_run": True}
    ran = runner(command)
    if not ran.ok:
        raise LibraryError(f"{entry.name}: {' '.join(command[3:5])} failed: {ran.err.strip() or ran.code}")
    if mode == "all-files":
        drop_provenance_field(entry, TEXT_ONLY_FIELD)
        drop_provenance_field(entry, IMAGES_FIELD)
    else:
        set_provenance_field(entry, TEXT_ONLY_FIELD, "yes")
        if mode == "images":
            set_provenance_field(entry, IMAGES_FIELD, "yes")
        else:
            drop_provenance_field(entry, IMAGES_FIELD)
    on_disk = tree_size(entry)
    payload["on_disk_mb"] = mb(on_disk)
    if not quiet:
        print(f"{entry.name}: now {mode} ({mb(on_disk)} MB on disk), recorded in {PROVENANCE}")
    return payload


def cmd_mode(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """Switch an existing clone between text-only, text and images, and every file, in place:
    the mode a flag names, else the one the project here asks for."""
    root = store_root(args.root)
    entry = repo_entry(root, args.entry)
    mode, lens = flag_checkout(args), None
    if not mode:
        mode, lens = project_checkout()
    if not mode:
        raise LibraryError(f"say --text-only, --images or --all-files, or set `checkout` in a lens under {LENS_DIR}/")
    _ = _asked_by(mode, lens, quiet=args.json)
    return set_checkout(runner, entry, mode, dry_run=args.dry_run, quiet=args.json)


def head_ref(runner: Runner, path: Path) -> str:
    """`<branch>@<sha>` for a clone — the `ref` field's documented content for a repo entry."""
    branch = runner(["git", "-C", str(path), "rev-parse", "--abbrev-ref", "HEAD"]).out.strip()
    sha = runner(["git", "-C", str(path), "rev-parse", "--short", "HEAD"]).out.strip()
    if branch == "HEAD":  # detached at a tag (a pinned package entry): name the tag, not "HEAD"
        tag = runner(["git", "-C", str(path), "describe", "--tags", "--exact-match", "HEAD"])
        branch = tag.out.strip() if tag.ok and tag.out.strip() else branch
    return f"{branch}@{sha}" if branch and sha else (branch or sha or "unknown")


def cmd_provenance(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """The metadata file for an entry that is not a git clone — a mirrored page, a downloaded PDF.

    Deliberately not a fetcher: mirroring a docs site is a judgement about what to fetch and how
    deep, and nothing about it is deterministic. Writing its provenance file *is* deterministic, and
    it is the half that gets skipped.
    """
    root = store_root(args.root)
    entry = Path(args.entry)
    if not entry.is_absolute():
        entry = root / entry
    entry = inside_library(root, entry)
    if not entry.exists():
        raise LibraryError(f"{entry} does not exist — add the entry first, then record where it came from")
    if args.kind not in KINDS:
        raise LibraryError(f"kind must be one of {', '.join(KINDS)}")

    path = provenance_path(entry)
    if args.kind == ASSET_KIND and not args.license:
        raise LibraryError(f"an {ASSET_KIND} records its licence: pass --license")
    body = render_provenance(
        args.url, args.kind, args.ref or today(), today(), args.note or "", licence=args.license or ""
    )
    if not args.dry_run:
        path.write_text(body, encoding="utf-8", newline="\n")
    if not args.json:
        print(f"{'would write' if args.dry_run else 'wrote'} {path}")
        for line in body.splitlines():
            print(f"    {line}")
    return {"path": str(path), "provenance": body, "dry_run": bool(args.dry_run)}


# --------------------------------------------------------------------------------------------
# size, and the clone lifecycle
#
# Every sequence below was measured on 2026-09-07 rather than reasoned about, and two of the
# measurements contradict what the obvious version of this code would have done. They are recorded
# at the function that depends on them.


def tree_size(path: Path) -> int:
    """Bytes under a directory, following no symlink.

    `du` is deliberately not shelled out to: it is absent on Windows and the runner seam in this file
    is for git. The difference is that this counts apparent size rather than allocated blocks, so it
    reads a little under `du` on a filesystem with large blocks — consistent across entries, which is
    all a ranking needs.
    """
    total = 0
    stack = [path]
    while stack:
        try:
            with os.scandir(stack.pop()) as items:
                for item in items:
                    if item.is_symlink():
                        continue
                    if item.is_dir(follow_symlinks=False):
                        stack.append(Path(item.path))
                    else:
                        total += item.stat(follow_symlinks=False).st_size
        except OSError:
            continue
    return total


def commit_count(runner: Runner, entry: Path) -> int | None:
    """How many commits this clone actually holds. None when it is not a readable git repo."""
    ran = runner(["git", "-C", str(entry), "rev-list", "--count", "HEAD"])
    return int(ran.out.strip()) if ran.ok and ran.out.strip().isdigit() else None


@dataclass(frozen=True)
class EntrySize:
    """One entry's cost, split the way the remedies split.

    `git` and `worktree` are separate because they have different fixes and the ratio says which one
    applies: a big `.git` at one commit is large blobs (nothing to do but not clone it), while a big
    working tree at one commit is vendored directories (a sparse checkout, decided per entry).
    Measured on the worst entry in a real library: 940 MB total at ONE commit, of which 675 MB was a
    single vendored `deps/` directory. Depth was not the problem and re-shallowing would not have
    moved it.
    """

    entry: str
    total: int
    git: int
    commits: int | None
    depth: str
    # None when nobody asked, which is not the same as zero and must not print as it.
    ungreppable: int | None = None

    @property
    def worktree(self) -> int:
        return max(self.total - self.git, 0)

    @property
    def deepened(self) -> bool:
        return self.commits is not None and self.commits > 1


def entry_size(runner: Runner, root: Path, entry: Path, ungreppable: bool = False) -> EntrySize:
    git_dir = entry / ".git"
    return EntrySize(
        entry=entry.relative_to(root).as_posix(),
        total=tree_size(entry) if entry.is_dir() else entry.stat().st_size,
        git=tree_size(git_dir) if git_dir.is_dir() else 0,
        commits=commit_count(runner, entry) if git_dir.exists() else None,
        depth=recorded_depth(entry),
        ungreppable=(ungreppable_bytes(entry) if entry.is_dir() else 0) if ungreppable else None,
    )


def mb(value: int) -> int:
    return round(value / MB)


def cmd_size(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """What the library costs, biggest first, with a minimum worth reporting on.

    `--ungreppable` adds the column that makes retrofitting an existing entry concrete rather than
    rhetorical: how much of this entry no text search can read, so `add --text-only` on a re-clone
    has a number attached to it rather than a principle.
    """
    root = store_root(args.root)
    rows = sorted(
        (entry_size(runner, root, e, ungreppable=args.ungreppable) for e in iter_entries(root)), key=lambda r: -r.total
    )
    floor = args.min * MB
    over = [row for row in rows if row.total >= floor]
    total = sum(row.total for row in rows)
    dark = sum(row.ungreppable or 0 for row in rows)
    payload: dict[str, Any] = {
        "root": str(root),
        "entries": len(rows),
        "total_mb": mb(total),
        "min_mb": args.min,
        "over_min": [
            {
                "entry": row.entry,
                "total_mb": mb(row.total),
                "git_mb": mb(row.git),
                "worktree_mb": mb(row.worktree),
                "commits": row.commits,
                "depth": row.depth,
                **({"ungreppable_mb": mb(row.ungreppable)} if row.ungreppable is not None else {}),
            }
            for row in over
        ],
        "over_min_mb": mb(sum(row.total for row in over)),
    }
    # Against the working trees, never against the store total: `.git` is ungreppable in its
    # entirety and is deliberately outside the numerator, so dividing by a total that includes it
    # would report a number the reader has no use for and would read as smaller than it is.
    trees = sum(row.worktree for row in rows)
    if args.ungreppable:
        payload |= {"ungreppable_mb": mb(dark), "worktree_mb": mb(trees)}
    if args.json:
        return payload
    print(f"{root}: {len(rows)} entries, {mb(total)} MB")
    if args.ungreppable:
        share = round(100 * dark / trees) if trees else 0
        print(
            f"  {mb(dark)} MB of {mb(trees)} MB of working tree ({share}%) is ungreppable — "
            "no text search on this machine reads it"
        )
    if not over:
        print(f"  nothing at or above {args.min} MB")
        return payload
    held = sum(row.total for row in over)
    share = round(100 * held / total) if total else 0
    print(f"  {len(over)} at or above {args.min} MB, holding {mb(held)} MB ({share}% of the store)")
    width = max(len(row.entry) for row in over)
    for row in over:
        note = f"  {row.commits} commits" if row.deepened else ""
        note += f"  depth: {row.depth}" if row.depth else ""
        dark_note = f", ungreppable {mb(row.ungreppable)}" if row.ungreppable is not None else ""
        print(
            f"  {row.entry.ljust(width)}  {mb(row.total):>5} MB  "
            f"(.git {mb(row.git)}, tree {mb(row.worktree)}{dark_note}){note}"
        )
    return payload


def repo_entry(root: Path, name: str) -> Path:
    """One entry under `repos/`, named or given as a path, checked to be a clone."""
    entry = Path(name).expanduser()
    if not entry.is_absolute():
        entry = root / "repos" / entry.name if entry.parent.name in ("", ".") else root / entry
    if not (entry / ".git").exists():
        raise LibraryError(f"{entry} is not a git clone")
    return entry


def head_branch(runner: Runner, entry: Path) -> str:
    ran = runner(["git", "-C", str(entry), "symbolic-ref", "-q", "--short", "HEAD"])
    return ran.out.strip() if ran.ok else ""


def reshallow(runner: Runner, entry: Path) -> list[list[str]]:
    """Return a clone to a depth-1 footprint, and actually reclaim the disk.

    **The tag deletion is the step that makes the other four worth running**, and it appears in no
    reference material. Measured 2026-09-07 on `encode/httpx`, `.git` in KB: a fresh `--depth 1`
    clone is 2,492; deepened by 400 commits and then re-shallowed with `fetch --depth 1` and
    `reset --hard` it reports one commit again while the disk does not move at all; adding
    `reflog expire`, `gc --prune=now`, `repack -a -d`, `prune` and `gc --aggressive` gets it to
    4,852 and no further. Deepening brings the repo's tags, each pinning a commit deep in history,
    so every object below stays reachable and no `gc` will ever drop it. Delete the tags and the
    same clone lands at 2,472 — below where it started.

    Run verbatim, the widely-published sequence leaves a clone permanently 95% larger than a fresh
    one and reports success, which is exactly the kind of silent, five-steps-in-order failure that
    belongs in code rather than in a paragraph somebody follows from memory.
    """
    branch = head_branch(runner, entry)
    tags = runner(["git", "-C", str(entry), "tag"]).out.split()
    steps: list[list[str]] = [
        ["git", "-C", str(entry), "fetch", "--depth", "1", "origin", *([branch] if branch else [])],
        ["git", "-C", str(entry), "reset", "--hard", "FETCH_HEAD"],
    ]
    if tags:
        steps.append(["git", "-C", str(entry), "tag", "-d", *tags])
    steps += [
        ["git", "-C", str(entry), "reflog", "expire", "--expire=now", "--all"],
        ["git", "-C", str(entry), "gc", "--prune=now", "-q"],
    ]
    return steps


def refresh_plan(runner: Runner, entry: Path) -> tuple[list[list[str]] | None, str]:
    """How to refresh one entry, or why it is being left alone.

    Three cases, and the third is the one that needs saying. A clone at one commit with no recorded
    intent is the ordinary entry: re-shallow it. A clone whose provenance records a `depth` was
    deepened deliberately: fetch without a depth flag, which keeps the graft point where it is and
    still moves the tip. **A clone deeper than one commit with nothing recorded is skipped**, because
    nothing distinguishes a deliberate deepening from an accident and truncating is the answer that
    cannot be undone by reading. Confirmed 2026-09-07 in a real library: exactly one of 71 entries
    was deep, it was deepened on purpose to read a dependency's constraint history, and the loop that
    refreshes every entry with `fetch --depth 1` would have destroyed that silently.
    """
    if pinned := recorded_version(entry):
        return (
            None,
            f"pinned to version {pinned} on purpose — a newer version is a new entry (`add <package>@<version>`)",
        )
    depth = recorded_depth(entry)
    commits = commit_count(runner, entry)
    if depth and depth != "1":
        # Any value but `1` counts as deliberate, including prose. The real library's one deep entry
        # records a whole sentence here — "deepened to ~436 commits …, not the usual --depth 1" —
        # because the store's convention asks for the divergence *and why*, and a field that only
        # accepted an integer would have read that as unrecorded and truncated it.
        return (
            [
                ["git", "-C", str(entry), "fetch", "origin"],
                ["git", "-C", str(entry), "reset", "--hard", "FETCH_HEAD"],
            ],
            f"depth recorded ({depth[:60]}{'…' if len(depth) > 60 else ''}) — refreshed, not re-shallowed",
        )
    if commits is not None and commits > 1 and not depth:
        return None, (
            f"{commits} commits but no depth recorded — skipped rather than truncated. "
            f"Record it (`deepen --record {depth or commits}`) or flatten it (`reshallow`)"
        )
    return reshallow(runner, entry), "re-shallowed to depth 1"


def repo_entries(root: Path) -> list[Path]:
    return [e for e in iter_entries(root) if e.parent.name == "repos" and (e / ".git").exists()]


def cmd_update(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """Refresh clones to their remote's latest, preserving whatever depth each one is meant to have;
    with `--pages`, ask each page entry again instead."""
    if args.pages:
        return cmd_update_pages(args, runner)
    root = store_root(args.root)
    chosen = [repo_entry(root, name) for name in args.entry] if args.entry else repo_entries(root)
    # Fetches are network-bound and independent per clone, so several run at once; each result is
    # printed as soon as it and every one before it are done, so a long run is never silent.
    results: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for record in pool.map(lambda entry: update_one(runner, root, entry, dry_run=args.dry_run), chosen):
            results.append(record)
            if not args.json:
                _print_update(record)

    payload = {"root": str(root), "updated": results}
    if args.json:
        return payload
    skipped = sum(1 for r in results if r.get("skipped"))
    failed = sum(1 for r in results if r.get("error"))
    print(f"{len(results)} entr(ies), {skipped} skipped, {failed} failed")
    return payload


def update_one(runner: Runner, root: Path, entry: Path, *, dry_run: bool) -> dict[str, Any]:
    """One entry refreshed at whatever depth it is meant to have, with what it cost."""
    # Not measured under --dry-run: walking every entry costs a full pass over the store, and a run
    # that changes nothing has no delta to report anyway.
    before = 0 if dry_run else tree_size(entry)
    steps, why = refresh_plan(runner, entry)
    record: dict[str, Any] = {"entry": entry.relative_to(root).as_posix(), "action": why}
    if steps is None:
        record["skipped"] = True
        return record
    if dry_run:
        record["steps"] = [" ".join(step) for step in steps]
        return record
    for step in steps:
        ran = runner(step)
        if not ran.ok:
            record["error"] = f"{' '.join(step[3:])}: {ran.err.strip() or ran.code}"
            return record
    after = tree_size(entry)
    record |= {
        "mb_before": mb(before),
        "mb_after": mb(after),
        "mb_delta": mb(after - before),
        "ref": head_ref(runner, entry),
    }
    return record


def _print_update(record: dict[str, Any]) -> None:
    if record.get("skipped"):
        print(f"  SKIPPED {record['entry']}: {record['action']}")
    elif record.get("error"):
        print(f"  FAILED  {record['entry']}: {record['error']}")
    elif "steps" in record:
        print(f"  would   {record['entry']}: {record['action']}")
        for step in record["steps"]:
            print(f"            {step}")
    else:
        delta = record["mb_delta"]
        sign = f"{delta:+d} MB" if delta else "no change"
        print(f"  ok      {record['entry']}: {record['action']}, {record['mb_after']} MB ({sign})")


def cmd_deepen(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """Fetch more history for one entry, and record that it was meant.

    The recording is the point: without it the next `update` cannot tell this from an accident, and
    the safe reading of an accident is to leave it alone forever.
    """
    root = store_root(args.root)
    entry = repo_entry(root, args.entry)
    before = tree_size(entry)
    depth = FULL_DEPTH if args.full else str(args.depth)
    step = (
        ["git", "-C", str(entry), "fetch", "--unshallow"]
        if args.full
        else ["git", "-C", str(entry), "fetch", f"--deepen={args.depth}"]
    )
    payload: dict[str, Any] = {"entry": entry.relative_to(root).as_posix(), "depth": depth, "step": " ".join(step)}
    if args.dry_run:
        payload["dry_run"] = True
        if not args.json:
            print(payload["step"])
        return payload

    ran = runner(step)
    if not ran.ok:
        raise LibraryError(f"deepen failed ({ran.code}): {ran.err.strip() or ran.out.strip()}")
    set_provenance_field(entry, DEPTH_FIELD, depth)
    after = tree_size(entry)
    payload |= {
        "commits": commit_count(runner, entry),
        "mb_before": mb(before),
        "mb_after": mb(after),
        "mb_delta": mb(after - before),
    }
    if not args.json:
        print(f"{payload['entry']}: {payload['commits']} commits, {payload['mb_after']} MB (+{payload['mb_delta']})")
        print(f"  recorded {DEPTH_FIELD}: {depth} — `update` will now refresh it without re-shallowing")
    return payload


def cmd_reshallow(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """Return one entry to a depth-1 footprint, disk included. See `reshallow` for the measurements."""
    root = store_root(args.root)
    entry = repo_entry(root, args.entry)
    if not head_branch(runner, entry) and not args.force:
        raise LibraryError(
            f"{entry.name} has a detached HEAD — it was cloned at a tag or a commit, so its tags may be "
            "the thing being read and this deletes them. Pass --force if the history is genuinely disposable"
        )
    before = tree_size(entry)
    steps = reshallow(runner, entry)
    payload: dict[str, Any] = {"entry": entry.relative_to(root).as_posix(), "steps": [" ".join(s) for s in steps]}
    if args.dry_run:
        payload["dry_run"] = True
        if not args.json:
            for step in payload["steps"]:
                print(" ".join(step) if isinstance(step, list) else step)
        return payload

    for step in steps:
        ran = runner(step)
        if not ran.ok:
            raise LibraryError(f"{' '.join(step[3:])} failed ({ran.code}): {ran.err.strip() or ran.out.strip()}")
    set_provenance_field(entry, DEPTH_FIELD, "1")
    after = tree_size(entry)
    payload |= {"commits": commit_count(runner, entry), "mb_before": mb(before), "mb_after": mb(after)}
    if not args.json:
        print(f"{payload['entry']}: {payload['commits']} commit(s), {mb(before)} MB -> {mb(after)} MB")
    return payload


# --------------------------------------------------------------------------------------------
# check


def iter_entries(root: Path) -> list[Path]:
    """One level below each bucket. The buckets themselves are not entries, and a `README.md` at the
    store's own root is not one either."""
    entries: list[Path] = []
    for bucket in BUCKETS:
        directory = root / bucket
        if not directory.is_dir():
            continue
        entries.extend(
            sorted(p for p in directory.iterdir() if not p.name.startswith(".") and not p.name.endswith(".source.md"))
        )
    return entries


def check_entry(runner: Runner, root: Path, entry: Path, remote: bool = False) -> dict[str, Any]:
    """Every way an entry can silently stop matching the store's own convention."""
    findings: list[str] = []
    record: dict[str, Any] = {"entry": entry.relative_to(root).as_posix(), "findings": findings}

    provenance = provenance_path(entry)
    if not provenance.is_file():
        findings.append(f"no provenance file ({provenance.name})")
    else:
        fields = parse_provenance(provenance.read_text(encoding="utf-8", errors="replace"))
        missing = [f for f in REQUIRED_FIELDS if not fields.get(f)]
        if missing:
            findings.append(f"provenance missing: {', '.join(missing)}")
        if fields.get("kind") and fields["kind"] not in KINDS:
            findings.append(f"provenance kind {fields['kind']!r} is not one of {', '.join(KINDS)}")
        if fields.get("kind") == ASSET_KIND and not fields.get(LICENSE_FIELD):
            findings.append(
                f"an {ASSET_KIND} with no {LICENSE_FIELD} — nobody can tell what the files may be used for; "
                "record it, or `license: unknown` if the page states none"
            )
        if fields.get("kind") == ASSET_KIND and entry.is_dir():
            findings.extend(_manifest_findings(entry))

    if entry.parent.name != "repos":
        return record
    if not (entry / ".git").exists():
        findings.append("under repos/ but not a git clone — a clone that failed partway looks exactly like this")
        return record

    # One read of origin: `canonical_name` would read it a second time.
    record["origin"] = origin = clone_origin(runner, entry)
    pinned = recorded_version(entry)
    real = entry_name(origin) + (f"@{pinned}" if pinned else "") if origin else None
    if real and real != entry.name:
        findings.append(f"name does not match its own origin: is {entry.name}, should be {real}")

    findings.extend(_sparse_findings(runner, entry))
    if not pinned:  # a package entry at a version's tag is detached on purpose, and says so
        findings.extend(_refresh_findings(runner, entry, remote=remote))
    return record


def _manifest_findings(entry: Path) -> list[str]:
    """Whether the manifest still describes the entry, by path and size. Hashes are not recomputed
    here: `check` stays fast, and `library.py manifest <entry> --verify` is the deep comparison."""
    if not (entry / MANIFEST).is_file():
        return [f"no {MANIFEST} — the files' origins are not recorded; `library.py manifest {entry.name}` writes one"]
    listed: dict[str, int] = {}
    for line in (entry / MANIFEST).read_text(encoding="utf-8").splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) == 4 and parts[1].isdigit():
            listed[parts[0]] = int(parts[1])
    present = {p.relative_to(entry).as_posix(): p.stat().st_size for p in _content_files(entry)}
    findings: list[str] = []
    if unlisted := sorted(set(present) - set(listed)):
        findings.append(f"{len(unlisted)} file(s) not in {MANIFEST}, e.g. {unlisted[0]}")
    if gone := sorted(set(listed) - set(present)):
        findings.append(f"{len(gone)} file(s) in {MANIFEST} are missing, e.g. {gone[0]}")
    if changed := sorted(p for p in set(listed) & set(present) if listed[p] != present[p]):
        findings.append(f"{len(changed)} file(s) changed size since {MANIFEST} was written, e.g. {changed[0]}")
    if unrecorded := sum(
        1 for line in (entry / MANIFEST).read_text(encoding="utf-8").splitlines() if UNRECORDED in line
    ):
        findings.append(f"{unrecorded} file(s) have no recorded origin (stored before origins were tracked)")
    return findings


def _sparse_findings(runner: Runner, entry: Path) -> list[str]:
    """Whether what the entry says about its checkout matches what the checkout is.

    Both directions are findings and the second is the one that matters. An entry whose working tree
    is a subset of its own HEAD and whose provenance does not say so reads, to every later session,
    as a whole repo — so a grep that finds nothing is taken as an answer rather than as a question
    about what was checked out. That holds whatever narrowed it: this script's type exclusion, or a
    hand-run path-based `sparse-checkout` somebody applied to save disk. The entry has to say.
    """
    sparse, recorded = is_sparse(runner, entry), recorded_text_only(entry)
    keeps = checkout_keeps_images(entry) if sparse else None
    if keeps is not None and recorded and keeps != recorded_images(entry):
        said = "records images" if recorded_images(entry) else "records text-only without images"
        did = "keeps images" if keeps else "excludes images"
        return [f"{said} but the sparse list {did} — `library.py mode {entry.name} ...` sets both together"]
    if recorded and not sparse:
        return [
            f"records {TEXT_ONLY_FIELD} but core.sparseCheckout is not true — the checkout holds "
            "everything, so the entry costs full disk while claiming not to"
        ]
    if sparse and not recorded:
        return [
            "the checkout is sparse but nothing records it — a grep here does not see the whole "
            f"tree, and the entry does not say so. Record it ({TEXT_ONLY_FIELD}: yes, plus a note "
            "naming what was excluded if it was not the standard type set)"
        ]
    return []


def _refresh_findings(runner: Runner, entry: Path, remote: bool) -> list[str]:
    """Whether a `git fetch origin` in this clone can ever bring anything new.

    Two answers are free, and the third needs the network and is opt-in:

    - **HEAD detached** — the clone was made at a tag or a commit, so nothing about it moves. This is
      the documented trap's real signature.
    - **the refspec names a branch that is not the one HEAD is on** — a refresh updates a
      remote-tracking ref the working tree never follows.
    - **the tracked branch is not the remote's default**, which only `git ls-remote --symref origin
      HEAD` can say. Off by default because `check` is otherwise local, offline and instant.
    """
    findings: list[str] = []
    refspecs = runner(["git", "-C", str(entry), "config", "--get-all", "remote.origin.fetch"]).out.split()
    head = runner(["git", "-C", str(entry), "symbolic-ref", "-q", "HEAD"])
    branch = head.out.strip().removeprefix("refs/heads/") if head.ok else ""

    if not branch:
        findings.append("HEAD is detached — cloned at a tag or a commit, so no refresh will ever move it")
    tracked = [m.group("branch") for r in refspecs if (m := SINGLE_BRANCH_REFSPEC.match(r))]
    if branch and tracked and branch not in tracked:
        findings.append(f"fetch refspec tracks {', '.join(tracked)} but HEAD is on {branch}")

    if remote and (tracked or branch):
        symref = runner(["git", "-C", str(entry), "ls-remote", "--symref", "origin", "HEAD"])
        match = re.search(r"ref:\s+refs/heads/(\S+)\s+HEAD", symref.out) if symref.ok else None
        default = match.group(1) if match else ""
        if default and default not in (tracked or [branch]):
            findings.append(f"tracks {', '.join(tracked or [branch])} but the remote's default branch is {default}")
        elif not symref.ok:
            findings.append(f"could not read the remote's default branch: {symref.err.strip() or symref.code}")
    if refspecs and not tracked and not any(WILDCARD_REFSPEC.match(r) for r in refspecs):
        findings.append(f"unusual fetch refspec ({' '.join(refspecs)}) — read it before trusting a refresh")
    return findings


def cmd_check(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    root = store_root(args.root)
    # Threads, because the time is subprocesses: about five `git` calls per clone at ~28 ms each on
    # Windows made `check` take 48 s over 687 entries, 46 s of it waiting on git (profiled
    # 2026-12-10). `map` keeps the entries in order.
    with concurrent.futures.ThreadPoolExecutor(max_workers=CHECK_WORKERS) as pool:
        records = list(pool.map(lambda entry: check_entry(runner, root, entry, remote=args.remote), iter_entries(root)))
    same = duplicates(root)
    for record in records:
        record["findings"].extend(same.get(record["entry"], []))
    flagged = [r for r in records if r["findings"]]
    stale = index_staleness(root)
    crlf = len(crlf_files(root))
    due = due_pages(root, args.stale) if getattr(args, "stale", None) is not None else []
    payload = {
        "root": str(root),
        "entries": len(records),
        "flagged": len(flagged) + bool(stale) + bool(crlf),
        "records": records,
        "index": stale,
        "crlf": crlf,
        "due": due,
    }
    if args.json:
        return payload
    print(f"{root}: {len(records)} entries, {len(flagged)} with findings")
    if stale:
        print(f"\n  {INDEX_MD}: {stale}")
    if crlf:
        print(
            f"\n  line endings: {crlf} file(s) written with CRLF by an older version — `library.py fix` converts them"
        )
    if args.stale is not None:
        print(f"\n  {len(due)} page(s) due a refresh (`update --pages --stale {args.stale}` asks them again)")
        for row in due:
            print(f"    - {row['entry']}: last looked at {row['age']} day(s) ago, cadence {row['cadence']}")
    for record in flagged:
        print(f"\n  {record['entry']}")
        for finding in record["findings"]:
            print(f"    - {finding}")
    if not flagged:
        print("  every entry carries its provenance, matches its own remote, and tracks a branch or a pinned version")
    return payload


# --------------------------------------------------------------------------------------------
# index: one line per entry, so an agent reads one file before it searches the web
#
# A store of a hundred entries is opened by listing four directories and guessing from names. The
# index is the catalogue an agent reads first: what each entry is, where it came from, when, under
# what licence, in one short line. `INDEX.md` for reading, `catalog.jsonl` for a script.

INDEX_MD = "INDEX.md"
CATALOG = "catalog.jsonl"
SUMMARY_FIELD = "summary"
_BUCKET_ALIASES = {"repo": "repos", "page": "pages", "doc": "docs", "asset": "assets"}


def entry_summary(entry: Path, fields: dict[str, str]) -> str:
    """`summary:` from SOURCE.md when someone wrote one; else the `title:` page.txt opens with, its
    first heading, or the first heading or line of a README."""
    if fields.get(SUMMARY_FIELD):
        return fields[SUMMARY_FIELD]
    if fields.get("query"):  # an `api` entry: the question is the description
        return f"{fields.get('source', 'API').split(' (')[0]} answer for {fields['query']!r}"
    candidates = [entry / PAGE_TEXT, *sorted(entry.glob("README*")), *sorted(entry.glob("readme*"))]
    for path in candidates:
        if path.is_file() and (found := _first_title(path)):
            return found
    return ""


def _first_title(path: Path) -> str:
    try:
        lines = [line.strip() for line in path.read_text(encoding="utf-8", errors="replace")[:4000].splitlines()]
    except OSError:
        return ""
    for line in lines:
        if line.startswith("title:"):
            return line.removeprefix("title:").strip()
        if line.startswith("#"):
            return line.lstrip("#").strip()
    return next((line[:160] for line in lines if line and not line.startswith(("<", "[", "{", "!", "---", "="))), "")


def catalog(root: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for entry in iter_entries(root):
        path = provenance_path(entry)
        fields = parse_provenance(path.read_text(encoding="utf-8", errors="replace")) if path.is_file() else {}
        rows.append(
            {
                "name": entry.name,
                "bucket": entry.parent.name,
                "kind": fields.get("kind", ""),
                "url": fields.get("original-url") or fields.get("url", ""),
                "fetched": fields.get("fetched", ""),
                "license": fields.get(LICENSE_FIELD, ""),
                "package": fields.get(PACKAGE_FIELD, ""),
                "health": _index_health(fields),
                "summary": " ".join(entry_summary(entry, fields).split())[:200] if entry.is_dir() else "",
            }
        )
    return rows


def _index_health(fields: dict[str, str]) -> str:
    """What `health` recorded, as few words as tell a reader whether to look: the vulnerable case
    loudly, the clean one only as the version it was judged at."""
    vulns = fields.get("vulnerabilities", "")
    if not vulns:
        return ""
    if vulns.startswith("none known"):
        return f"no known vulnerability at {fields.get('health-version', '?')}, {fields.get(HEALTH_CHECKED, '')}"
    return f"VULNERABLE: {vulns.split(':', 1)[0]}, {fields.get(HEALTH_CHECKED, '')}"


def index_line(row: dict[str, str]) -> str:
    licence = row["license"] and f"licence {row['license']}"
    facts = ", ".join(v for v in (row["kind"], row["fetched"], licence, row.get("package"), row.get("health")) if v)
    summary = f" — {row['summary']}" if row["summary"] else ""
    return f"- `{row['bucket']}/{row['name']}`{summary} ({facts}) <{row['url']}>"


# Text the library writes itself, and so may rewrite. What it keeps as it came — page.html, a wiki's
# raw page.wiki, a transcript's .vtt, a clone's content, an asset's files — is never in this set.
WRITTEN_TEXT = ("SOURCE.md", "MANIFEST.tsv", "page.txt", "page-full.txt", "page.md")


def crlf_files(root: Path) -> list[Path]:
    """The library's own text files that carry CRLF line endings.

    Every write has passed `newline="\\n"` since 2026-12-10; before that, a store built on Windows
    got CRLF, and the one on this machine held 798 of 799 such files. Beyond consistency, it broke
    `check`'s duplicate test, which compares `page.txt` bytes: an old CRLF page never matched a new
    LF copy of the same text.
    """
    candidates = [root / INDEX_MD, root / CATALOG]
    for entry in iter_entries(root):
        candidates.append(provenance_path(entry))
        if entry.is_dir() and entry.parent.name != "repos":
            candidates.extend(entry / name for name in WRITTEN_TEXT if name != PROVENANCE)
    return [path for path in candidates if path.is_file() and b"\r\n" in path.read_bytes()]


def cmd_fix(args: argparse.Namespace, _runner: Runner) -> dict[str, Any]:
    """Bring what an older version wrote up to the current standard: LF line endings, for now.

    A dry run unless `--apply`. `--root <a copy>` rehearses it on a copy first.
    """
    root = store_root(args.root)
    found = crlf_files(root)
    rows = [path.relative_to(root).as_posix() for path in found]
    if args.apply:
        for path in found:
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    payload = {"root": str(root), "crlf": rows, "applied": bool(args.apply and found)}
    if not args.json:
        verb = "converted" if args.apply else "would convert"
        print(f"{root}: {len(rows)} file(s) the library wrote with CRLF line endings; {verb} to LF")
        for row in rows[:10]:
            print(f"  {row}")
        if len(rows) > 10:
            print(f"  … and {len(rows) - 10} more (`library.py fix --json` lists every one)")
        if rows and not args.apply:
            print("run `library.py fix --apply` to convert them; nothing else in an entry is touched")
    return payload


# --------------------------------------------------------------------------------------------
# health: a dated snapshot of each repo entry's package, written into its SOURCE.md
#
# Added 2026-12-10. A clone says what the code is; it said nothing about how widely the package is
# used, whether the version held here has a known vulnerability, or what OpenSSF Scorecard makes of
# the project — the facts `package_health.py` now reads from deps.dev and OSV. `health` asks once
# per entry and records the answer with its date, so `index --grep` and a reader find it offline. A
# pinned entry (`version:`) is judged at its version, which is the case where a vulnerability
# matters most: the code held here is the old code.

HEALTH_CHECKED = "health-checked"
HEALTH_FIELDS = (
    HEALTH_CHECKED,
    "health-version",
    "dependents",
    "downloads-month",
    "vulnerabilities",
    "scorecard",
    "spdx",
)
PACKAGE_FROM = "package-from"
HEALTH_STALE_DAYS = 30
_DEPS_DEV_SOURCES = {"pypi": "pypi", "npm": "npm", "cargo": "crates"}


def _normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.rsplit("/", 1)[-1].lower())


def infer_package(publishes: Sequence[tuple[str, str, int]], repo: str) -> str:
    """The package deps.dev links to this repo **and** named like it, as `source:name`, else "".

    Name and link both, because either alone was wrong on the real library (2026-12-10, 111 entries
    inferred): any package may name any repo as its source, so a fork's `@gotza02/sequential-thinking`
    came back for modelcontextprotocol/servers and `nf-sauce-code-pro` for nerd-fonts; and the
    per-repo list is incomplete, so astral-sh/ruff offered only an npm wasm bundle, never `pypi:ruff`.
    """
    short = _normal(repo)
    for system, name, _ in publishes:
        if system in _DEPS_DEV_SOURCES and _normal(name) in _name_variants(short):
            return f"{_DEPS_DEV_SOURCES[system]}:{name}"
    return ""


def _name_variants(short: str) -> list[str]:
    """How a repo's name becomes its package's: as is, or without a language prefix or suffix
    (`python-tcod` publishes `tcod`, `unfake.py` publishes `unfake`)."""
    stripped = [short.removeprefix(p) for p in ("python-", "py-", "node-") if short.startswith(p)]
    stripped += [short.removesuffix(s) for s in ("-py", "-js", "-rs") if short.endswith(s)]
    return list(dict.fromkeys([short, *stripped]))


def verified_package(health: Any, transport: Any, repo: str) -> str:
    """Ask each registry deps.dev reads for a package named like the repo, and keep the first whose
    newest stable version names this repo as its source. Catches what the per-repo list misses."""
    want = f"github.com/{repo}".lower()
    for system, source in _DEPS_DEV_SOURCES.items():
        for name in _name_variants(_normal(repo)):
            base = f"v3/systems/{system}/packages/{urllib.parse.quote(name, safe='')}"
            listing = health._ask(transport, "", health.DEPS_DEV.format(path=base), [])
            version = health.newest_stable(listing, source) if listing else None
            if not version:
                continue
            at = f"{base}/versions/{urllib.parse.quote(version, safe='')}"
            detail = health._ask(transport, "", health.DEPS_DEV.format(path=at), []) or {}
            linked = {
                str(p.get("projectKey", {}).get("id", "")).lower()
                for p in detail.get("relatedProjects") or []
                if p.get("relationType") == "SOURCE_REPO"
            }
            if want in linked:
                return f"{source}:{name}"
    return ""


def health_fields(eco: Any) -> dict[str, str]:
    """An `Ecosystem` as one-line provenance fields; a fact deps.dev or OSV did not answer is left
    out rather than written as nothing, so an outage never reads as "none known"."""
    fields = {HEALTH_CHECKED: today(), "health-version": eco.version or ""}
    if eco.dependents_total is not None:
        fields["dependents"] = (
            f"{eco.dependents_direct or 0} direct, {eco.dependents_total} in all at {eco.dependents_at}"
        )
    if eco.downloads_month is not None:
        fields["downloads-month"] = str(eco.downloads_month)
    if eco.vulnerabilities is not None:
        found = eco.vulnerabilities
        listed = ", ".join(f"{v.id} ({v.severity or '?'})" for v in found[:6]) + (" …" if len(found) > 6 else "")
        fields["vulnerabilities"] = (
            f"{len(found)} at {eco.version}: {listed}" if found else f"none known at {eco.version}"
        )
    if eco.project and eco.project.scorecard:
        fields["scorecard"] = f"{eco.project.scorecard.score} on {eco.project.scorecard.date}"
    if eco.licenses:
        fields["spdx"] = ", ".join(eco.licenses)
    return fields


def _health_due(fields: dict[str, str], stale_days: int) -> bool:
    checked = fields.get(HEALTH_CHECKED, "")
    try:
        return (date.fromisoformat(today()) - date.fromisoformat(checked)).days >= stale_days
    except ValueError:
        return True


def entry_health(entry: Path, fields: dict[str, str], health: Any, transport: Any) -> dict[str, Any]:
    """One entry's snapshot, or why it has none. Writes nothing; `cmd_health` does."""
    repo = health.repo_from_url(fields.get("url", ""))
    # A package `health` inferred last time is inferred again: only one a person or `add` recorded
    # is taken as given, so a better inference replaces a worse one rather than being locked in.
    given = not fields.get(PACKAGE_FROM)
    package, inferred = (fields.get(PACKAGE_FIELD, "").strip() if given else ""), False
    if not package:
        if not repo:
            return {"skipped": "not a GitHub repository, and no `package:` field names its package"}
        facts = health.project_facts(transport, repo, [], now=datetime.now(UTC))
        package = infer_package(facts.publishes, repo) or verified_package(health, transport, repo)
        inferred = True
        if not package:
            claims = [f"{_DEPS_DEV_SOURCES[s]}:{n}" for s, n, _ in facts.publishes if s in _DEPS_DEV_SOURCES][:4]
            why = f"; packages claiming it, none named like it: {', '.join(claims)}" if claims else ""
            return {
                "skipped": f"no PyPI, npm or crates.io package named like it names it as its source{why}"
                " — record `package: <registry>:<name>` by hand if one is",
                "forget": not given,
            }
    source, _, name = package.partition(":")
    if source not in health.ECOSYSTEMS:
        return {"skipped": f"`package: {package}` names a registry health does not read"}
    eco = health.ecosystem(transport, source, name, recorded_version(entry) or None, repo)
    found = {PACKAGE_FIELD: package, PACKAGE_FROM: "deps.dev"} if inferred else {}
    return {"package": package, "fields": found | health_fields(eco), "missing": list(eco.missing)}


def cmd_health(args: argparse.Namespace, _runner: Runner, transport: Any = None) -> dict[str, Any]:
    """Ask deps.dev and OSV about each repo entry's package and record the answer in its SOURCE.md."""
    root = store_root(args.root)
    health = health_module()
    transport = transport or health.LiveTransport()
    named = set(args.entries)
    entries = [e for e in iter_entries(root) if e.parent.name == "repos" and (not named or e.name in named)]
    if missing := named - {e.name for e in entries}:
        raise LibraryError(f"no repo entry named {', '.join(sorted(missing))} under {root / 'repos'}")
    rows: list[dict[str, Any]] = []
    for entry in entries:
        fields = parse_provenance(provenance_path(entry).read_text(encoding="utf-8", errors="replace"))
        row: dict[str, Any] = {"entry": entry.name}
        if not named and not args.force and not _health_due(fields, args.stale_days):
            rows.append(row | {"skipped": f"checked {fields.get(HEALTH_CHECKED)}, within {args.stale_days} days"})
            continue
        if args.limit and sum("fields" in r for r in rows) >= args.limit:
            break
        if args.dry_run:
            rows.append(row | {"would": f"ask about {fields.get(PACKAGE_FIELD) or fields.get('url', '?')}"})
            continue
        row |= entry_health(entry, fields, health, transport)
        _record_health(entry, fields, row)
        rows.append(row)
    payload = {"root": str(root), "entries": rows}
    if not args.json:
        _print_health(rows, args.dry_run)
    return payload


def _record_health(entry: Path, before: dict[str, str], row: dict[str, Any]) -> None:
    """Write one entry's answer. A field the services did not answer this time is dropped, and an
    earlier run's inference that no longer stands takes its package and its answers with it."""
    if row.pop("forget", False):
        for key in (PACKAGE_FIELD, PACKAGE_FROM, *HEALTH_FIELDS):
            drop_provenance_field(entry, key)
    if "fields" not in row:
        return
    for key, value in row["fields"].items():
        set_provenance_field(entry, key, value)
    for key in HEALTH_FIELDS:
        if key in before and key not in row["fields"]:
            drop_provenance_field(entry, key)


def _print_health(rows: list[dict[str, Any]], dry_run: bool) -> None:
    done = [row for row in rows if "fields" in row]
    for row in rows:
        if "fields" in row:
            facts = row["fields"]
            vulns = facts.get("vulnerabilities", "vulnerabilities not answered")
            print(f"{row['entry']}: {row['package']} {facts.get('health-version', '?')} — {vulns}")
            for gap in row["missing"]:
                print(f"    not answered: {gap}")
        elif "would" in row:
            print(f"{row['entry']}: would {row['would']}")
        elif not row.get("skipped", "").startswith("checked "):
            print(f"{row['entry']}: skipped — {row['skipped']}")
    fresh = sum(row.get("skipped", "").startswith("checked ") for row in rows)
    verb = "would record" if dry_run else "recorded"
    print(f"{verb} health for {len(done)} entr{'y' if len(done) == 1 else 'ies'}; {fresh} checked recently, left alone")


def index_staleness(root: Path) -> str:
    """Why `INDEX.md` no longer describes the store, or "" when it does."""
    index = root / INDEX_MD
    if not index.is_file():
        return ""  # a store nobody indexed is not a stale one; the index is opt-in
    names = {line.split("`")[1] for line in index.read_text(encoding="utf-8").splitlines() if line.startswith("- `")}
    present = {f"{e.parent.name}/{e.name}" for e in iter_entries(root)}
    if names != present:
        added, gone = len(present - names), len(names - present)
        unlisted = f"{added} entr{'y' if added == 1 else 'ies'} not listed"
        return f"stale: {unlisted}, {gone} listed but gone — rerun `library.py index`"
    return ""


def cmd_index(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """Write `INDEX.md` and `catalog.jsonl` at the store's root; with a filter, print the matching
    lines instead and write nothing."""
    root = store_root(args.root)
    rows = catalog(root)
    filtered = bool(args.kind or args.grep)
    if args.kind:
        bucket = _BUCKET_ALIASES.get(args.kind, args.kind)
        rows = [r for r in rows if r["bucket"] == bucket or r["kind"] == args.kind]
    if args.grep:
        needle = args.grep.lower()
        rows = [r for r in rows if needle in " ".join(r.values()).lower()]
    payload: dict[str, Any] = {"root": str(root), "entries": len(rows), "rows": rows}
    if filtered:
        if not args.json:
            for row in rows:
                print(index_line(row))
        return payload
    sections = [f"# Research library index\n\nGenerated by `library.py index` on {today()}; {len(rows)} entries.\n"]
    for bucket in BUCKETS:
        lines = [index_line(r) for r in rows if r["bucket"] == bucket]
        if lines:
            sections.append(f"## {bucket}\n\n" + "\n".join(lines) + "\n")
    (root / INDEX_MD).write_text("\n".join(sections), encoding="utf-8", newline="\n")
    (root / CATALOG).write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n"
    )
    payload["written"] = [str(root / INDEX_MD), str(root / CATALOG)]
    if not args.json:
        print(f"indexed {len(rows)} entries into {root / INDEX_MD} and {root / CATALOG}")
    return payload


# --------------------------------------------------------------------------------------------
# map: what is in one entry, and what reading it costs, before reading any of it

MAP_LANDMARKS = {
    "readme": re.compile(r"^readme(\.\w+)?$", re.IGNORECASE),
    "licence": re.compile(r"^(licen[cs]e|copying|unlicense)(\.\w+)?$", re.IGNORECASE),
    "docs": re.compile(r"^(docs?|documentation|manual)$", re.IGNORECASE),
    "tests": re.compile(r"^(tests?|spec|specs|__tests__)$", re.IGNORECASE),
}
CHARS_PER_TOKEN = 4  # the usual rough rule for English and code; a map is for choosing, not billing


def entry_by_name(root: Path, name: str) -> Path:
    """An entry given as a path, `<bucket>/<name>`, or a bare name found in any bucket."""
    given = Path(name).expanduser()
    if given.is_absolute() or (root / given).parent.name in BUCKETS:
        entry = given if given.is_absolute() else root / given
        if entry.is_dir():
            return entry
    found = [root / bucket / name for bucket in BUCKETS if (root / bucket / name).is_dir()]
    if len(found) != 1:
        raise LibraryError(f"{name}: {'no such entry' if not found else 'in several buckets; name the bucket'}")
    return found[0]


def map_tree(entry: Path, depth: int) -> list[dict[str, Any]]:
    """Each directory down to `depth` below `entry`, with its files, text tokens and unreadable
    (binary) bytes counted over everything beneath it; `.git` skipped."""
    rows: dict[Path, dict[str, Any]] = {}
    for path in sorted(entry.rglob("*")):
        relative = path.relative_to(entry)
        if ".git" in relative.parts or not path.is_file():
            continue
        parts = relative.parts[:-1][:depth]
        size = path.stat().st_size
        binary = is_ungreppable(path)
        for level in range(len(parts) + 1):
            key = Path(*parts[:level]) if level else Path()
            row = rows.setdefault(key, {"path": key.as_posix() if level else ".", "files": 0, "tokens": 0, "binary": 0})
            row["files"] += 1
            if binary:
                row["binary"] += size
            else:
                row["tokens"] += size // CHARS_PER_TOKEN
    return [rows[key] for key in sorted(rows, key=lambda p: p.parts)]


def map_landmarks(entry: Path) -> dict[str, list[str]]:
    """Where an entry keeps its README, licence, docs and tests, at most two levels down."""
    found: dict[str, list[str]] = {kind: [] for kind in MAP_LANDMARKS}
    for path in sorted(entry.glob("*")) + sorted(entry.glob("*/*")):
        if ".git" in path.parts:
            continue
        for kind, pattern in MAP_LANDMARKS.items():
            if pattern.match(path.name) and (kind in ("docs", "tests")) == path.is_dir():
                found[kind].append(path.relative_to(entry).as_posix())
    return found


def cmd_map(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """`map <entry>`: a tree of the entry with file counts and approximate tokens, and where its
    README, licence, docs and tests are, so a reader picks files before opening any."""
    root = store_root(args.root)
    entry = entry_by_name(root, args.entry)
    rows = map_tree(entry, args.depth)
    landmarks = map_landmarks(entry)
    payload: dict[str, Any] = {"entry": str(entry), "tree": rows, "landmarks": landmarks}
    if not args.json:
        print(f"{entry.relative_to(root).as_posix()}  (~tokens = characters / {CHARS_PER_TOKEN})")
        for row in rows:
            indent = "  " * (0 if row["path"] == "." else row["path"].count("/") + 1)
            size = row["binary"]
            amount = f"{mb(size)} MB" if size >= 1024 * 1024 else f"{max(1, size // 1024)} KB"
            binary = f", {amount} binary" if size else ""
            print(f"{indent}{row['path']}/  {row['files']} files, ~{row['tokens']:,} tokens{binary}")
        for kind, paths in landmarks.items():
            print(f"{kind}: {', '.join(paths) if paths else '—'}")
    return payload


def cmd_name(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    if args.from_clone:
        path = Path(args.from_clone).expanduser()
        name = canonical_name(runner, path)
        if name is None:
            raise LibraryError(f"{path} has no origin remote to read a name from")
        payload = {"name": name, "origin": clone_origin(runner, path), "path": str(path)}
    else:
        if not args.url:
            raise LibraryError("pass a URL, or --from-clone <path>")
        payload = {"name": entry_name(args.url), "url": args.url}
    if not args.json:
        print(payload["name"])
    return payload


# --------------------------------------------------------------------------------------------
# sources with no git: a release archive, a Subversion tree
#
# Both land under `docs/`, never `repos/`: `check` reads a `.git`-less entry under `repos/` as a clone
# that failed partway, which is the right reading there. Both keep what `add` keeps — a file whose
# first block has no NUL byte, and documents — because the reason is the same: a search reads nothing
# else. And both write the provenance file themselves, as `source-snapshot`, since that is the half
# that gets skipped.

SNIFF_BYTES = 8192
# A release archive may pack its real source in archives of its own: Tales of Maj'Eyal 1.7.6 ships
# its Lua as `.team` zips inside the tarball, so unpacking one layer kept almost none of it (measured
# 2026-11-26: 477 MB downloaded, 2,975 files and 44 MB kept, 2,338 of them Lua, only by opening the
# inner layer). Three levels is past anything seen; the limit exists so a crafted archive cannot
# recurse without end.
NESTED_LIMIT = 3
NESTED_SUFFIX = ".d"
# Honest about being an automated client and about nothing else: no person's login, no URL that
# names one, since this header goes to every site the library fetches from. Until 2026-12-09 it
# carried the skill author's GitHub URL. The comment says whether a person named this URL or the
# tool found it (a crawl, a refresh, a list of citations), the distinction the MCP reference fetch
# server draws with the same two words, so a site can treat the two differently.
USER_AGENT = "research-library/1 (User-Specified; local research tool)"
AUTONOMOUS_AGENT = "research-library/1 (Autonomous; local research tool)"
ROBOTS_AGENT = "research-library"  # the product token a robots.txt group names
SVN_REVISION = re.compile(r"Revision (\d+):")
# mod_dav_svn's plain index is `<li><a href="name/">`; with `SVNIndexXSLT` set it serves XML instead,
# `<dir name=".." href=".."/>` and `<file .../>`. Both shapes, so a host's styling choice does not
# make a tree look empty.
SVN_HREF = re.compile(r'<li><a href="([^"]+)">|<(?:dir|file)\b[^>]*\bhref="([^"]+)"')


def keeps(name: str, data: bytes) -> bool:
    """`add`'s rule for one file: text to a grep, or a document an agent reads anyway."""
    suffix = PurePosixPath(name).suffix.lower().lstrip(".")
    return suffix in DOCUMENT_EXTENSIONS or b"\0" not in data[:SNIFF_BYTES]


def skipped_by_name(name: str) -> bool:
    """Not worth fetching at all: the extension alone says no search would read it."""
    return PurePosixPath(name).suffix.lower().lstrip(".") in UNGREPPABLE_EXTENSIONS


def safe_relative(name: str) -> PurePosixPath | None:
    """The member's path inside the entry, or None for one that would land outside it."""
    path = PurePosixPath(name.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or not path.parts or ":" in path.parts[0]:
        return None
    return path


def entry_dir_name(name: str, flag: str = "--name") -> str:
    """`name` as one directory name inside the library, or an error naming the flag.

    Archive members were always held inside their entry by `safe_relative`, but the entry name
    itself was not: `unpack --name ../../../x` wrote outside the library (audit, 2026-12-10).
    """
    path = safe_relative(name)
    if path is None or len(path.parts) != 1 or path.parts[0] in (".", ""):
        raise LibraryError(f"{flag} {name!r} must be one directory name, with no separator and no '..'")
    return path.parts[0]


def inside_library(root: Path, path: Path) -> Path:
    """`path`, resolved, when it lies inside the library at `root`; an error otherwise."""
    resolved = path.resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise LibraryError(f"{path} is outside the library at {root} — this command writes only inside it")
    return resolved


def _archive_kind(data: bytes) -> str:
    if zipfile.is_zipfile(io.BytesIO(data)):
        return "zip"
    try:
        with tarfile.open(fileobj=io.BytesIO(data)):
            return "tar"
    except (tarfile.TarError, OSError, EOFError):
        return ""


def archive_members(source: Path | bytes) -> Iterator[tuple[str, bytes]]:
    """Every file in a zip or a tar (any compression), as (name, bytes), directories left out."""
    data = source if isinstance(source, bytes) else None
    kind = _archive_kind(data) if data is not None else ("zip" if zipfile.is_zipfile(source) else "tar")
    if kind == "zip":
        with zipfile.ZipFile(io.BytesIO(source) if isinstance(source, bytes) else source) as archive:
            for info in archive.infolist():
                if not info.is_dir():
                    yield info.filename, archive.read(info)
        return
    if kind != "tar":
        raise LibraryError("not a zip or tar archive")
    name = None if data is not None else source
    with tarfile.open(name=name, fileobj=io.BytesIO(data) if data is not None else None) as archive:
        for member in archive:
            if not member.isfile():
                continue
            handle = archive.extractfile(member)
            if handle is not None:
                yield member.name, handle.read()


@dataclass
class Tally:
    """What an unpack or a mirror kept, and everything it did not, so the report can say both."""

    kept: int = 0
    kept_bytes: int = 0
    skipped: int = 0
    skipped_bytes: int = 0
    archives: int = 0
    failed: list[str] | None = None

    def fail(self, line: str) -> None:
        if self.failed is None:
            self.failed = []
        self.failed.append(line)

    def as_dict(self) -> dict[str, Any]:
        return {
            "kept": self.kept,
            "kept_mb": round(self.kept_bytes / MB, 1),
            "skipped": self.skipped,
            "skipped_mb": round(self.skipped_bytes / MB, 1),
            "archives_opened": self.archives,
            "failed": list(self.failed or []),
        }


def write_member(target: Path, relative: PurePosixPath, data: bytes, tally: Tally) -> None:
    """Write one kept file, through a `.part` name so an interrupted run never leaves a truncated
    file that a resumed one would take for finished."""
    destination = target.joinpath(*relative.parts)
    partial = destination.with_name(destination.name + ".part")
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial.write_bytes(data)
        partial.replace(destination)
    except OSError as error:
        # A name this filesystem cannot hold (`"` on Windows) fails here, one file at a time,
        # rather than taking the whole snapshot with it the way it takes a git checkout.
        tally.fail(f"{relative.as_posix()}: {error}")
        return
    tally.kept += 1
    tally.kept_bytes += len(data)


def unpack_into(
    source: Path | bytes,
    target: Path,
    prefix: str,
    skips: Sequence[str],
    tally: Tally,
    level: int = 0,
    keep_all: bool = False,
) -> None:
    """`keep_all` is the asset rule: every member as it is, nested archives included unopened —
    in an asset pack an inner zip is itself a deliverable, not a wrapper hiding source."""
    if keep_all:
        for name, data in archive_members(source):
            relative = safe_relative(prefix + name)
            if relative is None:
                tally.fail(f"{prefix + name}: refused, it would land outside the entry")
                continue
            write_member(target, relative, data, tally)
        return
    for name, data in archive_members(source):
        path = prefix + name
        relative = safe_relative(path)
        if relative is None:
            tally.fail(f"{path}: refused, it would land outside the entry")
            continue
        if any(skip in relative.as_posix() for skip in skips):
            tally.skipped += 1
            tally.skipped_bytes += len(data)
            continue
        suffix = relative.suffix.lower().lstrip(".")
        if level < NESTED_LIMIT and suffix not in DOCUMENT_EXTENSIONS and _archive_kind(data):
            tally.archives += 1
            unpack_into(data, target, relative.as_posix() + NESTED_SUFFIX + "/", skips, tally, level + 1)
            continue
        if not keeps(path, data):
            tally.skipped += 1
            tally.skipped_bytes += len(data)
            continue
        write_member(target, relative, data, tally)


def hoist_single_directory(target: Path) -> None:
    """A release archive usually wraps everything in `<project>-<version>/`; the entry's own name
    already says that, so its contents move up one level, the way `tar --strip-components=1` would."""
    children = [child for child in target.iterdir() if child.name != PROVENANCE]
    if len(children) != 1 or not children[0].is_dir():
        return
    wrapper = children[0]
    inner = list(wrapper.iterdir())
    if any(child.name == wrapper.name for child in inner):
        return  # `pkg-1.0/pkg-1.0/` would collide with itself on the way up
    for child in inner:
        child.rename(target / child.name)
    wrapper.rmdir()


def cmd_unpack(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """Unpack a downloaded release archive into `docs/<name>/`, text-only, and record it."""
    root = store_root(args.root)
    archive = Path(args.archive)
    if not archive.is_file():
        raise LibraryError(f"{archive} is not a file — download the archive first, then unpack it")
    target = held_entry(root, "docs", entry_dir_name(args.name))
    if target.exists():
        raise LibraryError(f"{target} already exists — remove it to unpack again")
    payload: dict[str, Any] = {"archive": str(archive), "path": str(target)}
    provenance = render_provenance(args.url, SNAPSHOT_KIND, args.ref, today(), args.note or "", text_only=True)
    if args.dry_run:
        tally = Tally()
        for name, data in archive_members(archive):
            if keeps(name, data):
                tally.kept += 1
                tally.kept_bytes += len(data)
            else:
                tally.skipped += 1
                tally.skipped_bytes += len(data)
        payload |= {"dry_run": True, "provenance": provenance, "outer_layer": tally.as_dict()}
        if not args.json:
            print(f"would unpack {archive} into {target}")
            print(
                f"  outer layer alone: {tally.kept} files kept, {tally.skipped} skipped;"
                " nested archives open on a real run"
            )
            print(f"\n# {target / PROVENANCE}\n{provenance}")
        return payload

    tally = Tally()
    target.mkdir(parents=True)
    try:
        unpack_into(archive, target, "", args.skip or [], tally)
    # EOFError and OSError (gzip.BadGzipFile) are what a truncated .tar.gz raises; uncaught, they
    # left a half-unpacked entry with no SOURCE.md (audit, 2026-12-10).
    except (LibraryError, tarfile.TarError, zipfile.BadZipFile, EOFError, OSError) as error:
        shutil.rmtree(target, ignore_errors=True)
        raise LibraryError(f"{archive}: {error}") from error
    hoist_single_directory(target)
    (target / PROVENANCE).write_text(provenance, encoding="utf-8", newline="\n")
    payload |= {"provenance": provenance, **tally.as_dict()}
    if not args.json:
        _print_tally(f"unpacked {archive} into {target}", tally)
    return payload


class Fetcher(Protocol):
    """Every HTTP read the Subversion mirror makes, behind one seam, so its walk is testable offline."""

    def __call__(self, url: str) -> bytes: ...


# --------------------------------------------------------------------------------------------
# politeness: robots.txt, a pause per host, and a server's own Retry-After
#
# Every fetch asks robots.txt first. One named page it disallows is not fetched: the run exits
# `ROBOTS_CLOSED` and says to look for another source, and `--despite-robots` with what was tried
# reads it (decided by the user 2026-12-25; until then it was fetched with a note). Anything fetching
# many URLs on its own — a crawl, a refresh, a list — skips what is disallowed, with no override,
# waits between requests to one host, and backs off when told to. robots.txt is read once per host
# per run, under RFC 9309's rules: a 4xx means there are none, a 5xx or no answer means "disallow
# everything" for a batch. One named page is still asked for then: the site has closed nothing, and
# the request says what is wrong with it.

MIN_DELAY = 1.0  # seconds between two requests to one host, unless its robots.txt asks for more
MAX_RETRY_WAIT = 120.0  # a Retry-After past this is a "come back later", not a pause to sit through


# APIs their own sites document for programs. robots.txt speaks to crawlers of pages; these have
# terms and limits of their own, which the tool keeps to (decided 2026-12-25). Named one by one, by
# host and path: anything not listed stays under robots.txt. `wiki` and `wiki-info`, which mirror a
# whole site, do not use the list.
DOCUMENTED_APIS: dict[str, tuple[str, float]] = {
    # host/path: (where it is documented, the seconds between requests its terms ask for)
    "export.arxiv.org/api/query": ("https://info.arxiv.org/help/api/tou.html", 3.0),
    "en.wikipedia.org/w/api.php": ("https://www.mediawiki.org/wiki/API:Etiquette", MIN_DELAY),
    "www.pcgamingwiki.com/w/api.php": ("https://www.pcgamingwiki.com/wiki/PCGamingWiki:API", MIN_DELAY),
}


def documented_api(url: str) -> tuple[str, float] | None:
    parts = urllib.parse.urlsplit(url)
    return DOCUMENTED_APIS.get(parts.netloc.lower() + parts.path)


ROBOTS_ADVICE = (
    "  The site's robots.txt closes this page to automated clients, so it was not fetched.\n"
    "  Look for another source first: other searches, the publisher's own copy, an archive\n"
    "  (`page --archive` reads the Wayback Machine's), a preprint. If none serves and reading on\n"
    "  could get the user's address blocked, or the site's terms forbid it, ask the user and\n"
    "  wait. A page the user named is read. Then rerun page, api, asset, discover or\n"
    '  update --pages <entry> with --despite-robots "<what else was tried>"'
)


class RobotsDisallowed(OSError):
    """robots.txt asks automated clients not to fetch this URL, and this run obeys it."""


class RobotsClosed(RobotsDisallowed):
    """The one page a command named is closed to robots, and nothing said to read it all the same."""

    def __init__(self, url: str) -> None:
        super().__init__(f"{url}: closed to robots")
        self.url: str = url


class Politeness:
    """What a run owes the sites it reads. `enforce` for a batch or crawl; off, for the single URL a
    command names, a disallowed URL raises `RobotsClosed` unless `tried` says why to read it."""

    def __init__(
        self,
        *,
        enforce: bool,
        delay: float = MIN_DELAY,
        retries: int = 2,
        sleep: Any = None,
        clock: Any = None,
        robots: Any = None,
        warn: Any = None,
        tried: str = "",
        documented: bool = True,
    ) -> None:
        self.enforce: bool = enforce
        self.documented: bool = documented  # whether `DOCUMENTED_APIS` are open to this run
        self.tried: str = tried  # what else was tried, the caller's words: `--despite-robots`
        self.overridden: bool = False  # whether `tried` was needed, so the entry records it
        self.delay: float = delay
        self.retries: int = retries
        self.sleep: Any = sleep or time.sleep
        self.clock: Any = clock or time.monotonic
        self.robots_txt: Any = robots  # url -> (status, text); LiveFetcher fills it in when None
        self.warn: Any = warn or (lambda line: print(line, file=sys.stderr))
        self._rules: dict[str, Any] = {}
        self._next: dict[str, float] = {}
        self._warned: set[str] = set()
        self._lock: threading.Lock = threading.Lock()

    def rules(self, url: str) -> Any:
        """The host's parsed robots.txt, or "allow" / "disallow: <why>" when there is none to parse.

        Parsed by protego, never `urllib.robotparser`. Measured 2026-12-10 over the robots.txt of the
        101 hosts the library holds pages from: the stdlib parser ignores `*` and `$` (51 of the 101
        use them; fallout.wiki's `Disallow: /*?action=` let four `?action=raw` pages through), keeps
        only the first of two `User-agent: *` groups where RFC 9309 merges them (irontowerstudio.com's
        `Disallow` lines all ignored), and reads `Disallow: /TR/?` as all of `/TR/` (every W3C spec
        refused). 2,512 probes disagreed in all; in each of those three, protego follows the RFC."""
        parts = urllib.parse.urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}".lower()
        with self._lock:
            if origin in self._rules:
                return self._rules[origin]
        status, text = self.robots_txt(origin + "/robots.txt") if self.robots_txt else (404, "")
        rules: Any
        if 200 <= status < 300:
            rules = third_party("protego").Protego.parse(text)
        elif 400 <= status < 500:
            rules = "allow"
        else:
            rules = f"disallow: robots.txt {'answered ' + str(status) if status else 'could not be read'}"
        with self._lock:
            return self._rules.setdefault(origin, rules)

    def refusal(self, url: str) -> str:
        """Why robots.txt refuses this URL, or "" when it allows it."""
        if urllib.parse.urlsplit(url).path == "/robots.txt" or (self.documented and documented_api(url)):
            return ""
        rules = self.rules(url)
        if isinstance(rules, str):
            return rules.removeprefix("disallow: ") if rules.startswith("disallow") else ""
        return "" if rules.can_fetch(url, ROBOTS_AGENT) else "robots.txt disallows it for automated clients"

    def admit(self, url: str) -> None:
        """Raise when refused: `RobotsDisallowed` for a batch, `RobotsClosed` for a named URL without
        `tried`. With `tried`, say once per host that it is read all the same."""
        why = self.refusal(url)
        if not why:
            return
        if self.enforce:
            raise RobotsDisallowed(f"{why}; skipped ({url})")
        if "disallows" not in why:
            return  # robots.txt could not be read, so the site has closed nothing
        if not self.tried:
            raise RobotsClosed(url)
        self.overridden = True
        host = urllib.parse.urlsplit(url).netloc.lower()
        if host not in self._warned:
            self._warned.add(host)
            self.warn(f"  note: {host}'s {why}; fetched all the same, --despite-robots")

    def wait(self, url: str) -> None:
        """Space requests to one host by `delay`, or by its robots.txt Crawl-delay when longer."""
        host = urllib.parse.urlsplit(url).netloc.lower()
        rules = self.rules(url)
        crawl = rules.crawl_delay(ROBOTS_AGENT) if not isinstance(rules, str) else None
        api = documented_api(url)
        delay = max(self.delay, float(crawl or 0), api[1] if api else 0.0)
        with self._lock:
            now = self.clock()
            start = max(now, self._next.get(host, now))
            self._next[host] = start + delay
        if start > now:
            self.sleep(start - now)

    def retry_after(self, status: int, header: str, attempt: int) -> float | None:
        """Seconds to wait before asking again after a 429 or 503, or None to give up: no retries
        left, a 503 that named no wait, or a wait too long to sit through."""
        if status not in (429, 503) or attempt > self.retries:
            return None
        seconds: float | None = None
        if header.strip().isdigit():
            seconds = float(header.strip())
        elif header.strip():
            try:
                when = email.utils.parsedate_to_datetime(header.strip())
                seconds = (when - datetime.now(UTC)).total_seconds()
            except (TypeError, ValueError):
                seconds = None
        if seconds is None:
            seconds = 5.0 * 2**attempt if status == 429 else None
        if seconds is None or seconds > MAX_RETRY_WAIT:
            return None
        return max(0.0, seconds)


class PoliteRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is a new URL, so robots.txt is asked about it before it is followed."""

    def __init__(self, policy: Politeness) -> None:
        super().__init__()
        self.policy: Politeness = policy

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        self.policy.admit(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def polite_fetcher(
    *,
    batch: bool,
    autonomous: bool = False,
    attempts: int = 3,
    pause: float = 2.0,
    tried: str = "",
    documented: bool = True,
) -> LiveFetcher:
    """The fetcher a command uses: for one named URL a closed page raises `RobotsClosed` unless
    `tried`, for a batch or a crawl it is skipped, and the User-Agent says which kind of fetch it is."""
    return LiveFetcher(
        attempts=attempts,
        pause=pause,
        policy=Politeness(enforce=batch, tried=tried, documented=documented),
        user_agent=AUTONOMOUS_AGENT if autonomous else USER_AGENT,
    )


class TooSlow(TimeoutError):
    """A fetch that was given up on because of the time it took in all."""


FETCH_LIMIT = 120.0  # seconds for one request, whatever arrives
SLOWEST = 10_000  # bytes a second: each that arrives buys time, so a large download is not cut off
RENDER_LIMIT = 300.0  # seconds for one page in a browser
_T = TypeVar("_T")


def within_time(work: Callable[[list[int]], _T], what: str, limit: float) -> _T:
    """`work`'s result, or `TooSlow`. A socket timeout bounds one read only, and a server that sends a
    byte now and then held `page --from-list` for good (2026-12-26). `work` adds the bytes it has got to
    the list it is handed. A thread given up on is left to end with the process."""
    received = [0]
    outcome: list[tuple[bool, Any]] = []

    def run() -> None:
        try:
            outcome.append((True, work(received)))
        except BaseException as error:  # handed to the caller's thread
            outcome.append((False, error))

    worker = threading.Thread(target=run, daemon=True)
    started = time.monotonic()
    worker.start()
    while worker.is_alive():
        left = started + limit + received[0] / SLOWEST - time.monotonic()
        if left <= 0:
            raise TooSlow(f"{what}: given up after {time.monotonic() - started:.0f}s")
        worker.join(min(left, 1.0))
    done, value = outcome[0]
    if done:
        return value
    raise value


def read_counted(response: Any, received: list[int]) -> bytes:
    """A response's whole body, piece by piece where it can be, so that `within_time` sees it arrive."""
    piece = getattr(response, "read1", None)
    if piece is None:
        return response.read()
    pieces: list[bytes] = []
    while chunk := piece(65536):
        pieces.append(chunk)
        received[0] += len(chunk)
    # `read1` ends quietly where `read` would say that the body was cut short.
    if missing := getattr(response, "length", None):
        raise http.client.IncompleteRead(b"".join(pieces), missing)
    return b"".join(pieces)


def wire_url(url: str) -> str:
    """The URL as it can be sent: a space or a non-ASCII letter in an image's address ended a whole run
    with `InvalidURL` (2026-12-26). What is percent-encoded already stays as it is."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return url
    safe = "/%:@!$&'()*+,;=-._~[]"
    path = urllib.parse.quote(parts.path, safe=safe)
    query = urllib.parse.quote(parts.query, safe=safe + "?")
    return urllib.parse.urlunsplit(parts._replace(path=path, query=query))


class LiveFetcher:
    """urllib with retries. SourceForge's Subversion view took about 7 s a file and dropped the
    connection (`WinError 10060`) partway through a 289-file tree on 2026-11-26; six tries with a
    growing pause got every file. With a `Politeness`, every request is admitted by robots.txt,
    spaced per host, and a 429 or 503 waits for the server's Retry-After."""

    def __init__(
        self,
        attempts: int = 6,
        pause: float = 5.0,
        sleep: Any = None,
        opener: Any = None,
        policy: Politeness | None = None,
        user_agent: str = USER_AGENT,
    ) -> None:
        self.attempts: int = attempts
        self.pause: float = pause
        self.sleep: Any = sleep or time.sleep
        self.policy: Politeness | None = policy
        self.user_agent: str = user_agent
        # robots.txt is read through an opener that does not ask robots.txt about its own redirects:
        # dwarffortresswiki.org answers /robots.txt with a 301, `PoliteRedirect` then asked the same
        # host's rules, which fetched /robots.txt again — a RecursionError (seen 2026-12-12).
        self._robots_opener: Any = opener
        if opener is None and policy is not None:
            opener = urllib.request.build_opener(PoliteRedirect(policy)).open
        self.opener: Any = opener or urllib.request.urlopen
        self._robots_opener = self._robots_opener or (urllib.request.build_opener().open if policy else self.opener)
        if policy is not None and policy.robots_txt is None:
            policy.robots_txt = self.robots_txt

    def robots_txt(self, url: str) -> tuple[int, str]:
        """A host's robots.txt as `(status, text)`; status 0 when nothing answered."""
        request = urllib.request.Request(wire_url(url), headers={"User-Agent": self.user_agent})

        def ask(received: list[int]) -> tuple[int, str]:
            with self._robots_opener(request, timeout=30) as response:
                body = read_counted(response, received)
                return int(getattr(response, "status", 200) or 200), decode_text(decode_body(body))

        try:
            return within_time(ask, url, FETCH_LIMIT)
        except urllib.error.HTTPError as error:
            error.close()
            return error.code, ""
        except (OSError, http.client.HTTPException):
            return 0, ""

    def __call__(self, url: str) -> bytes:
        """The body exactly as sent. A file is kept for its bytes here, and a server that labels a
        `.tar.gz` with `Content-Encoding: gzip` would otherwise have it stored as a bare tar."""
        body, _ = self._open(url)
        return body

    def get(self, url: str, headers: dict[str, str] | None = None) -> Fetched:
        """A page: the transfer encoding undone, and the final URL and content type that say where
        it came from and how to read its text. An HTTP error status still raises `HTTPError`, which
        `fetch_page` turns into an answer. It asks for Markdown first: a docs host that can serve
        its own Markdown (several do, by content negotiation) beats any extraction of its HTML.
        `headers` adds request headers, as a conditional refresh's `If-None-Match` does."""
        body, response = self._open(url, accept=PAGE_ACCEPT, extra=headers)
        answer = getattr(response, "headers", None)
        return Fetched(
            str(response.geturl()) if hasattr(response, "geturl") else url,
            int(getattr(response, "status", 200) or 200),
            decode_body(body, answer.get("Content-Encoding", "") if answer else ""),
            answer.get("Content-Type", "") if answer else "",
            header_pairs(answer),
        )

    def _ask(self, request: urllib.request.Request, url: str, received: list[int]) -> tuple[bytes, Any]:
        try:
            with self.opener(request, timeout=60) as response:
                return read_counted(response, received), response
        except http.client.InvalidURL as error:
            raise LibraryError(f"{url}: not an address that can be asked for ({error})") from error
        except http.client.HTTPException as error:  # a cut or garbled answer: as a dropped connection
            raise OSError(f"{type(error).__name__}: {error}") from error

    def _open(self, url: str, accept: str = "", extra: dict[str, str] | None = None) -> tuple[bytes, Any]:
        headers = {"User-Agent": self.user_agent} | ({"Accept": accept} if accept else {}) | (extra or {})
        request = urllib.request.Request(wire_url(url), headers=headers)

        if youtube_module().is_youtube(url):
            return self._open_youtube(request, url)
        if self.policy is not None:
            self.policy.admit(url)
        for attempt in range(1, self.attempts + 1):
            if self.policy is not None:
                self.policy.wait(url)
            try:
                return within_time(functools.partial(self._ask, request, url), url, FETCH_LIMIT)
            except urllib.error.HTTPError as error:
                # A 404 or a 403 is an answer; asking again changes nothing. A 429 or a 503 that
                # says when to come back is a pause, taken only by a polite run.
                header = error.headers.get("Retry-After", "") if error.headers else ""
                wait = self.policy.retry_after(error.code, header, attempt) if self.policy else None
                if wait is None or attempt == self.attempts:
                    raise
                error.close()
                self.sleep(wait)
            except RobotsDisallowed:
                raise  # a redirect robots.txt refuses: an answer too
            except OSError as error:
                # Past its whole time it is asked once more only, since each try costs all of it.
                if attempt == self.attempts or (isinstance(error, TooSlow) and attempt > 1):
                    raise
                self.sleep(self.pause * attempt)
        raise AssertionError("unreachable")  # pragma: no cover

    def _open_youtube(self, request: urllib.request.Request, url: str) -> tuple[bytes, Any]:
        """One try in the machine's queue: no retry and no other pace of its own, and a 429 or 403 stops
        every session. robots.txt is asked inside the turn, so a stop asks nothing at all."""
        with youtube_gate().turn(f"GET {url}") as turn:
            if self.policy is not None:
                self.policy.admit(url)
            try:
                return within_time(functools.partial(self._ask, request, url), url, FETCH_LIMIT)
            except urllib.error.HTTPError as error:
                if error.code in (403, 429):
                    error.close()  # it goes no further than here
                    turn.refused(f"HTTP {error.code} for {url}")
                raise


def tried_instead(args: argparse.Namespace) -> str:
    """`--despite-robots` as one line, "" without the flag. An empty one is refused: the flag is for
    after looking elsewhere, and says where."""
    given = getattr(args, "despite_robots", None)
    if given is None:
        return ""
    tried = " ".join(given.split())
    if not tried:
        raise LibraryError("--despite-robots needs words: what else was tried before reading a closed page")
    return tried


def fetch_policy(fetch: Any) -> Politeness | None:
    """The `Politeness` behind a fetcher or its `get`; None for a stand-in that has none."""
    owner = getattr(fetch, "__self__", fetch)
    return owner.policy if isinstance(owner, LiveFetcher) else None


def admit_first(fetch: Any, url: str) -> None:
    """Ask robots.txt about the page itself before any route is tried, so that a closed one is
    refused with nothing but robots.txt asked for: not the site's API, a browser or the archive."""
    if policy := fetch_policy(fetch):
        policy.admit(url)


def despite_record(fetch: Any) -> tuple[str, str]:
    """The provenance field for a page read although closed, or an empty pair."""
    policy = fetch_policy(fetch)
    return (ROBOTS_FIELD, policy.tried) if policy and policy.overridden else ("", "")


@dataclass(frozen=True)
class Fetched:
    """One HTTP answer as `page` reads it: where it ended up, its status, the body with any transfer
    encoding undone, and the content type that names its charset."""

    url: str
    status: int
    body: bytes
    content_type: str = ""
    headers: tuple[tuple[str, str], ...] = ()

    @property
    def text(self) -> str:
        return decode_text(self.body, self.content_type)

    def header(self, name: str) -> str:
        """A response header by name, any case, or ""."""
        wanted = name.lower()
        return next((value for key, value in self.headers if key.lower() == wanted), "")


def header_pairs(headers: Any) -> tuple[tuple[str, str], ...]:
    """A response's headers as plain pairs, from an `http.client` message or a dict alike."""
    if headers is None:
        return ()
    items = headers.items() if hasattr(headers, "items") else ()
    return tuple((str(key), str(value)) for key, value in items)


GZIP_MAGIC = b"\x1f\x8b"
# Markdown first, HTML next, anything after: a server without Markdown answers as it always did.
PAGE_ACCEPT = "text/markdown, text/html;q=0.9, application/xhtml+xml;q=0.9, */*;q=0.8"


def decode_body(body: bytes, content_encoding: str = "") -> bytes:
    """Undo a transfer encoding, declared or not. The Wayback Machine's `id_` snapshots arrive
    gzipped with no `Accept-Encoding` sent and, at least on 2026-12-09, no header saying so — the
    page then decoded as UTF-8 was binary noise. Brotli is never undone: nothing here asks for it."""
    encoding = content_encoding.strip().lower()
    try:
        if encoding in {"gzip", "x-gzip"} or body.startswith(GZIP_MAGIC):
            return gzip.decompress(body)
        if encoding == "deflate":
            try:
                return zlib.decompress(body)
            except zlib.error:
                return zlib.decompress(body, -zlib.MAX_WBITS)  # raw deflate, as some servers send it
    except (OSError, EOFError, zlib.error):
        return body  # labelled compressed and not: keep what arrived rather than nothing
    return body


_META_CHARSET = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?\s*([A-Za-z0-9_.:-]+)""", re.IGNORECASE)


def decode_text(body: bytes, content_type: str = "") -> str:
    """The charset the response names, else the page's own `<meta charset>`, else UTF-8 — the order
    a browser uses. An unknown or wrong name falls through to the next rather than failing."""
    candidates: list[str] = []
    if body.startswith(b"\xef\xbb\xbf"):
        candidates.append("utf-8-sig")
    elif body.startswith((b"\xff\xfe", b"\xfe\xff")):
        candidates.append("utf-16")  # the codec reads the BOM for byte order; browsers trust it first too
    declared = re.search(r"charset\s*=\s*[\"']?([A-Za-z0-9_.:-]+)", content_type or "", re.IGNORECASE)
    if declared:
        candidates.append(declared.group(1))
    if meta := _META_CHARSET.search(body[:4096]):
        candidates.append(meta.group(1).decode("ascii", "replace"))
    for name in [*candidates, "utf-8"]:
        try:
            return body.decode(name)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", errors="replace")


def svn_revision(listing: str) -> str:
    found = SVN_REVISION.search(listing)
    if not found:
        raise LibraryError("no 'Revision N:' in the index — this does not look like a Subversion HTTP view")
    return found.group(1)


def svn_links(listing: str) -> list[str]:
    links: list[str] = []
    for plain, xml in SVN_HREF.findall(listing):
        href = plain or xml
        # Relative links only: `../` is the parent, and anything with a scheme or a leading slash
        # points off this tree.
        if href in ("../", "..") or href.startswith("/") or "://" in href or href.startswith("?"):
            continue
        links.append(href)
    return links


def svn_entry_name(url: str, revision: str) -> str:
    parts = urllib.parse.urlsplit(url)
    segments = [urllib.parse.unquote(s) for s in parts.path.split("/") if s]
    if not parts.hostname or not segments:
        raise LibraryError(f"cannot name an entry from {url!r} — pass --name")
    return "--".join([parts.hostname, *segments]) + f"-r{revision}"


def svn_mirror(url: str, target: Path, fetch: Fetcher, tally: Tally) -> tuple[str, str]:
    """Walk the tree under `url`, keep what a search reads, and return the first and last revision
    the index reported — different when someone committed while the walk ran."""
    base = url if url.endswith("/") else url + "/"
    first = fetch(base).decode("utf-8", errors="replace")
    start = svn_revision(first)
    pending: list[tuple[str, str]] = [("", first)]
    while pending:
        relative_dir, listing = pending.pop()
        for href in svn_links(listing):
            path = relative_dir + href
            if href.endswith("/"):
                try:
                    pending.append((path, fetch(base + path).decode("utf-8", errors="replace")))
                except OSError as error:
                    tally.fail(f"{path}: {error}")
                continue
            _svn_file(base, path, target, fetch, tally)
    try:
        end = svn_revision(fetch(base).decode("utf-8", errors="replace"))
    except OSError:
        end = start  # the files are already on disk; an unanswered last question should not lose them
    return start, end


def _svn_file(base: str, path: str, target: Path, fetch: Fetcher, tally: Tally) -> None:
    relative = safe_relative(urllib.parse.unquote(path))
    if relative is None:
        tally.fail(f"{path}: refused, it would land outside the entry")
        return
    if skipped_by_name(relative.name):
        tally.skipped += 1
        return
    if target.joinpath(*relative.parts).is_file():
        tally.kept += 1  # fetched by an earlier, interrupted run
        return
    try:
        data = fetch(base + path)
    except OSError as error:
        tally.fail(f"{path}: {error}")
        return
    if not keeps(relative.name, data):
        tally.skipped += 1
        tally.skipped_bytes += len(data)
        return
    write_member(target, relative, data, tally)


def _refuse_a_resume_across_revisions(root: Path, url: str, revision: str) -> None:
    """`--resume` after the tree moved: the revision in the name moved with it, and a resume started
    a second entry beside the unfinished one (audit, 2026-12-10).

    A per-file failure writes SOURCE.md before raising, so "unfinished" cannot be read off the entry;
    that --resume was asked for and only an older revision's entry exists is what says it. Finishing it
    would mix two revisions, so name it instead of guessing.
    """
    stem = svn_entry_name(url, revision).removesuffix(f"-r{revision}")
    stranded = sorted(p.name for p in (root / "docs").glob(f"{stem}-r*") if p.is_dir())
    if stranded:
        raise LibraryError(
            f"{url} is now at r{revision}, and the interrupted run left {', '.join(stranded)} unfinished. "
            "A resume cannot finish it without mixing revisions: remove it and run again without --resume."
        )


def cmd_svn(args: argparse.Namespace, runner: Runner, fetch: Fetcher | None = None) -> dict[str, Any]:
    """Mirror one path of a Subversion repository over its HTTP view, text-only, with no svn client."""
    root = store_root(args.root)
    # A crawl: every directory and file it reads is one the walk found, not one a person named.
    fetch = fetch or polite_fetcher(batch=True, autonomous=True, attempts=6, pause=5.0)
    base = args.url if args.url.endswith("/") else args.url + "/"
    try:
        revision = svn_revision(fetch(base).decode("utf-8", "replace"))
    except OSError as error:
        raise LibraryError(f"{args.url}: {error}") from error
    name = entry_dir_name(args.name) if args.name else svn_entry_name(args.url, revision)
    target = held_entry(root, "docs", name)
    root = target.parent.parent
    if target.exists() and not args.resume:
        raise LibraryError(f"{target} already exists — pass --resume to fetch only what it is missing")
    if args.resume and not target.exists() and not args.name:
        _refuse_a_resume_across_revisions(root, args.url, revision)
    payload: dict[str, Any] = {"url": args.url, "name": name, "path": str(target), "revision": revision}
    if args.dry_run:
        payload["dry_run"] = True
        if not args.json:
            print(f"would mirror {args.url} at r{revision} into {target}")
        return payload

    target.mkdir(parents=True, exist_ok=True)
    tally = Tally()
    try:
        start, end = svn_mirror(args.url, target, fetch, tally)
    except OSError as error:
        raise LibraryError(f"{args.url}: {error} — rerun with --resume to continue") from error
    note = args.note or ""
    if start != end:
        moved = f"the tree moved from r{start} to r{end} during the walk, so files may mix the two"
        note = f"{note}; {moved}" if note else moved
    provenance = render_provenance(args.url, SNAPSHOT_KIND, f"r{start}", today(), note, text_only=True)
    (target / PROVENANCE).write_text(provenance, encoding="utf-8", newline="\n")
    payload |= {"provenance": provenance, "revision": start, **tally.as_dict()}
    if not args.json:
        _print_tally(f"mirrored {args.url} at r{start} into {target}", tally)
    if tally.failed:
        # After the provenance file, as in `add`: the entry is real and says where it came from, and
        # the failure is loud. `--resume` fetches only the missing files.
        raise LibraryError(f"{len(tally.failed)} file(s) failed — rerun the same command with --resume")
    return payload


# --------------------------------------------------------------------------------------------
# wiki: every article of a MediaWiki site, and optionally its files, through its own API
#
# Asked for 2026-12-10: "wiki articles (or entire wikis if possible)". One `page` per article would
# be one request each and one entry each; the API hands out 50 articles' wikitext per request with
# a continue token, so a few thousand articles is a few dozen requests into one entry. A crawl, so
# robots.txt is obeyed as in any batch, `maxlag` is sent so a busy wiki can ask us to wait, and the
# continue token is saved after every batch so a stopped run resumes where it stopped. A wiki
# larger than the cap is refused with its dumps named instead, which is what its operators publish
# whole copies for.
#
# Extended 2026-12-12 with `--images`: "downloading an entire wiki, which for a lot of pixel games
# has a lot of the assets". The files are listed through `list=allimages` (500 to a request, with
# url, size, mime and sha1), filtered before anything is downloaded, fetched one at a time through
# the polite fetcher, checked against the sha1 the wiki states, and recorded one row each in
# FILES.tsv with the licence the wiki's own metadata gives or `unknown`. `wiki-info` and `--dry-run`
# count and estimate bytes first, because a pixel-game wiki can hold tens of gigabytes of files.

WIKI_MAX_ARTICLES = 20_000
WIKI_BATCH = 50
WIKI_STATE = ".wiki-continue.json"
WIKI_FILES_STATE = ".wiki-files-continue.json"
WIKI_TITLES = "TITLES.tsv"
WIKI_TITLES_HEADER = "file\ttitle\tpageid\trevid\ttimestamp\turl"
WIKI_PAGES = "pages"
WIKI_FILES = "files"
WIKI_FILES_TSV = "FILES.tsv"
WIKI_FILES_HEADER = (
    "file\ttitle\turl\tbytes\tsha1\tmime\twidth\theight\ttimestamp\tlicence\tuse\tartist\tdescription_url\tfetched"
)
WIKI_SITE = "WIKI.json"
WIKI_IMAGE_LIST = 500  # `list=allimages` allows 500 for an ordinary client
WIKI_SCAN_IMAGES = 20_000  # what a dry run lists at most: 40 requests
WIKI_DEFAULT_MIMES = ("image/png", "image/gif", "image/jpeg", "image/webp")
WIKI_MAX_FILE_MB = 20
WIKI_FAILURE_RUN = 5  # this many downloads failing one after another stops the run
WIKI_STUDY_NOTE = (
    "study only, not for shipping unless a file's own licence in FILES.tsv says otherwise; "
    "the wiki's rights text is in the license field"
)
_WIKI_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# Names that say a file is furniture, not art. `icon` is deliberately absent: in a pixel game an
# "icon" is often a 16x16 sprite, and the size rule is what separates the two.
_WIKI_ART_SKIP = re.compile(
    r"logo|wordmark|favicon|flag[_ -]|avatar|userbox|banner|button|badge|signature|placeholder|"
    r"wiki\.png|site[_ -]?(?:notice|logo)|navbox|ribbon|stub|infobox[_ -]?bg|background[_ -]?wiki|"
    r"gravatar|emoji|donate|patreon|discord|twitter|youtube|facebook",
    re.IGNORECASE,
)
_WIKI_ART_PREFER = re.compile(
    r"sprite|tile|screenshot|screen|concept|artwork|\bart\b|render|portrait|texture|sheet|animation|"
    r"character|enemy|monster|npc|building|map|ui|interface|icon|item|weapon|unit|terrain|biome",
    re.IGNORECASE,
)
_WIKI_FREE = re.compile(r"public domain|\bcc0\b|\bpd\b|cc[- ]zero", re.IGNORECASE)
_WIKI_LICENCE_TEMPLATE = re.compile(
    r"\{\{\s*([^|}\n]*(?:licen[cs]|cc-|cc0|\bpd\b|pd-|public ?domain|copyright|fair ?use|non-?free|permission)"
    r"[^|}\n]*)",
    re.IGNORECASE,
)
_HTML_TAG = re.compile(r"<[^>]+>")


def _wiki_api_for(fetch: PageFetcher, url: str) -> str:
    """The MediaWiki API behind any URL of the wiki: an article, `index.php`, or the bare site."""
    guess = wiki_guess(url)
    if guess is None:
        parts = urllib.parse.urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        folder = parts.path.rstrip("/")
        apis = (origin + "/w/api.php", origin + "/api.php", origin + "/mediawiki/api.php")
        if folder:
            apis = (origin + folder + "/api.php", origin + folder + "/w/api.php", *apis)
        guess = WikiGuess("", tuple(dict.fromkeys(apis)), known=False)
    try:
        api = confirm_wiki_api(fetch, guess, [])
    except (RobotsDisallowed, OSError) as error:
        raise LibraryError(f"{url}: the wiki's API could not be asked: {error}") from error
    if not api:
        tried = ", ".join(guess.apis)
        raise LibraryError(f"{url}: no MediaWiki API answered ({tried}) — `wiki` reads MediaWiki sites only")
    return api


def _wiki_call(fetch: PageFetcher, api: str, params: dict[str, str]) -> dict[str, Any]:
    """One API request, waiting out `maxlag` as the wiki asks rather than pressing on."""
    query = urllib.parse.urlencode({**params, "format": "json", "formatversion": "2", "maxlag": "5"})
    for _ in range(5):
        try:
            got = fetch_page(fetch, f"{api}?{query}")
        except RobotsDisallowed as error:
            # Wikipedia disallows its own API (`/w/`) to automated clients (seen 2026-12-10).
            raise LibraryError(
                f"{api}: robots.txt asks automated clients to stay off this wiki's API — use its dumps "
                "(Wikimedia wikis: dumps.wikimedia.org), or `page` for the few articles you need"
            ) from error
        except OSError as error:
            raise LibraryError(f"{api}: {error}") from error
        if got.status == 429:
            raise WikiRateLimited(f"{api}: HTTP 429 — the wiki asked for fewer requests; stopped, resume later")
        try:
            data = json.loads(got.text)
        except ValueError as error:
            raise LibraryError(f"{api}: HTTP {got.status}, and not the API's JSON") from error
        error = data.get("error") or {}
        if error.get("code") == "maxlag":
            time.sleep(min(int(got.header("Retry-After") or "5"), 30))
            continue
        if error:
            raise LibraryError(f"{api}: {error.get('code')}: {error.get('info')}")
        return data
    raise LibraryError(f"{api}: the wiki stayed too busy through five waits — run the same command later with --resume")


class WikiRateLimited(LibraryError):
    """The wiki answered 429 after the polite fetcher's own waits: stop, never press on."""


def _wiki_file(title: str, taken: set[str], suffix: str = ".wiki") -> str:
    """A file name for a title, unique even on a case-insensitive disk. TITLES.tsv maps it back."""
    stem = _WIKI_UNSAFE.sub("_", title.replace(" ", "_")).strip(". ")[:120] or "untitled"
    name, counter = stem, 1
    while name.lower() in taken:
        counter += 1
        name = f"{stem}~{counter}"
    taken.add(name.lower())
    return f"{name}{suffix}"


def wiki_entry_name(api: str) -> str:
    parts = urllib.parse.urlsplit(api)
    folder = parts.path.rsplit("/", 1)[0].removesuffix("/w").strip("/").replace("/", "--")
    return entry_dir_name(f"{parts.netloc}--{folder}--wiki" if folder else f"{parts.netloc}--wiki")


def _wiki_site(fetch: PageFetcher, api: str) -> dict[str, Any]:
    """What `wiki-info` reports and a mirror records: the name, size and licence terms of the site."""
    data = _wiki_call(fetch, api, {"action": "query", "meta": "siteinfo", "siprop": "general|statistics|rightsinfo"})
    query = data.get("query", {})
    general = query.get("general", {})
    stats = query.get("statistics", {})
    rights = query.get("rightsinfo", {})
    article_path = str(general.get("articlepath") or "")
    return {
        "api": api,
        "sitename": str(general.get("sitename", "")),
        "generator": str(general.get("generator", "")),
        "language": str(general.get("lang", "")),
        "article_base": urllib.parse.urljoin(api, article_path.replace("$1", "")) if article_path else "",
        "articles": int(stats.get("articles", 0)),
        "pages": int(stats.get("pages", 0)),
        "files": int(stats.get("images", 0)),
        "edits": int(stats.get("edits", 0)),
        "licence": str(rights.get("text") or general.get("rights") or "").strip() or "unknown",
        "licence_url": str(rights.get("url") or ""),
    }


def _wiki_state(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _wiki_categories(values: Sequence[str] | None) -> list[str | None]:
    """`Category:`-prefixed names, or [None] for the whole wiki."""
    names = [v if v.lower().startswith("category:") else f"Category:{v}" for v in values or ()]
    return [name.replace("_", " ") for name in names] or [None]


def _wiki_titles_read(target: Path) -> dict[str, list[str]]:
    rows: dict[str, list[str]] = {}
    for line in _lines(target / WIKI_TITLES)[1:]:
        cells = line.split("\t")
        cells += [""] * (6 - len(cells))
        rows[cells[1]] = cells
    return rows


def _wiki_titles_write(target: Path, rows: dict[str, list[str]]) -> None:
    body = "".join("\t".join(cells) + "\n" for cells in rows.values())
    (target / WIKI_TITLES).write_text(WIKI_TITLES_HEADER + "\n" + body, encoding="utf-8", newline="\n")


def _wiki_pages(
    fetch: PageFetcher,
    site: dict[str, Any],
    target: Path,
    limit: int | None,
    namespace: int,
    categories: Sequence[str] | None,
    since: str,
) -> tuple[int, bool]:
    """Write every article's wikitext under `pages/`, a batch at a time, saving the continue token
    after each. A page already held at the same revision is left alone, so running it again on a
    finished wiki rewrites only what changed. Returns `(articles written or updated this run,
    whether the wiki was read to its end)`."""
    api = site["api"]
    state_path = target / WIKI_STATE
    state = _wiki_state(state_path)
    rows = _wiki_titles_read(target)
    taken = {cells[0].removesuffix(".wiki").lower() for cells in rows.values()}
    (target / WIKI_PAGES).mkdir(parents=True, exist_ok=True)
    jobs = _wiki_categories(categories)
    job, cont, written = int(state.get("job", 0)), state.get("continue") or {}, 0
    while job < len(jobs):
        if jobs[job] is None:
            params = {"action": "query", "generator": "allpages", "gapnamespace": str(namespace)}
            params |= {"gapfilterredir": "nonredirects", "gaplimit": str(WIKI_BATCH)}
        else:
            params = {"action": "query", "generator": "categorymembers", "gcmtitle": str(jobs[job])}
            params |= {"gcmnamespace": str(namespace), "gcmlimit": str(WIKI_BATCH), "gcmtype": "page"}
        params |= {"prop": "revisions", "rvprop": "content|ids|timestamp", "rvslots": "main"}
        while limit is None or written < limit:
            # Ask for no more than the limit leaves, so `--limit 30` writes 30 and not a batch of 50.
            size = str(min(WIKI_BATCH, limit - written) if limit is not None else WIKI_BATCH)
            sized = {key: size if key in ("gaplimit", "gcmlimit") else value for key, value in params.items()}
            data = _wiki_call(fetch, api, {**sized, **cont})
            for page in data.get("query", {}).get("pages", []):
                revision = (page.get("revisions") or [{}])[0]
                content = revision.get("slots", {}).get("main", {}).get("content")
                title = str(page["title"])
                stamp = str(revision.get("timestamp", ""))
                if content is None or (since and stamp and stamp < since):
                    continue
                held = rows.get(title)
                if held and held[3] == str(revision.get("revid", "")) and (target / WIKI_PAGES / held[0]).is_file():
                    continue
                file = held[0] if held else _wiki_file(title, taken)
                (target / WIKI_PAGES / file).write_text(content, encoding="utf-8", newline="\n")
                link = (
                    site["article_base"] + urllib.parse.quote(title.replace(" ", "_")) if site["article_base"] else ""
                )
                cells = (file, title, page.get("pageid", ""), revision.get("revid", ""), stamp, link)
                rows[title] = [str(cell).replace("\t", " ") for cell in cells]
                written += 1
            _wiki_titles_write(target, rows)
            cont = data.get("continue") or {}
            if not cont:
                break
            state_path.write_text(json.dumps({"job": job, "continue": cont}), encoding="utf-8", newline="\n")
        else:
            return written, False  # the limit ended it, with this job's token saved
        job, cont = job + 1, {}
    state_path.unlink(missing_ok=True)
    return written, True


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


# -- files --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class WikiFileRules:
    """Which of a wiki's files are worth their bytes. Every refusal has a name, so a dry run can
    say what it left out and why."""

    mimes: tuple[str, ...] = WIKI_DEFAULT_MIMES
    min_side: int = 0  # the shorter side in pixels
    min_bytes: int = 0
    max_bytes: int = WIKI_MAX_FILE_MB * MB
    art: bool = False  # sprite sheets and screenshots preferred; logos and the like left out

    def refusal(self, image: dict[str, Any]) -> str:
        mime = str(image.get("mime") or "")
        if self.mimes and not any(mime == m or (m.endswith("/") and mime.startswith(m)) for m in self.mimes):
            return "mime"
        size = int(image.get("size") or 0)
        if size > self.max_bytes:
            return "too-big"
        if size < self.min_bytes:
            return "too-small-bytes"
        width, height = int(image.get("width") or 0), int(image.get("height") or 0)
        if width and height and min(width, height) < self.min_side:
            return "too-small-side"
        if self.art:
            name = str(image.get("title") or "")
            if _WIKI_ART_SKIP.search(name):
                return "furniture"
            if not (_WIKI_ART_PREFER.search(name) or (min(width, height) >= 64 if width and height else False)):
                return "not-art"
        return ""


def _wiki_image_records(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The API's file records, from `list=allimages` or from a category's `prop=imageinfo`, as one shape."""
    query = data.get("query", {})
    records: list[dict[str, Any]] = []
    records.extend(
        {
            "title": str(item.get("title") or f"File:{item.get('name', '')}"),
            "url": str(item.get("url", "")),
            "size": int(item.get("size") or 0),
            "width": int(item.get("width") or 0),
            "height": int(item.get("height") or 0),
            "mime": str(item.get("mime", "")),
            "sha1": str(item.get("sha1", "")),
            "timestamp": str(item.get("timestamp", "")),
            "description_url": str(item.get("descriptionurl", "")),
            "extmetadata": None,
        }
        for item in query.get("allimages", [])
    )
    for page in query.get("pages", []):
        info = (page.get("imageinfo") or [None])[0]
        if not info:
            continue
        records.append(
            {
                "title": str(page["title"]),
                "url": str(info.get("url", "")),
                "size": int(info.get("size") or 0),
                "width": int(info.get("width") or 0),
                "height": int(info.get("height") or 0),
                "mime": str(info.get("mime", "")),
                "sha1": str(info.get("sha1", "")),
                "timestamp": str(info.get("timestamp", "")),
                "description_url": str(info.get("descriptionurl", "")),
                "extmetadata": info.get("extmetadata") or {},
            }
        )
    return records


def _wiki_image_params(category: str | None, since: str) -> dict[str, str]:
    if category is not None:
        return {
            "action": "query",
            "generator": "categorymembers",
            "gcmtitle": category,
            "gcmnamespace": "6",
            "gcmtype": "file",
            "gcmlimit": str(WIKI_BATCH),
            "prop": "imageinfo",
            "iiprop": "url|size|mime|sha1|timestamp|extmetadata",
        }
    params = {"action": "query", "list": "allimages", "ailimit": str(WIKI_IMAGE_LIST)}
    params["aiprop"] = "timestamp|url|size|mime|sha1"
    if since:
        params |= {"aisort": "timestamp", "aidir": "newer", "aistart": since}
    return params


def _plain(value: str) -> str:
    return " ".join(html_unescape(_HTML_TAG.sub(" ", value)).split())


def wiki_file_licence(extmetadata: dict[str, Any] | None, page_text: str) -> tuple[str, str]:
    """`(licence, artist)` for one file, never guessed. The wiki's own extmetadata first
    (`LicenseShortName`, else `UsageTerms`; Wikimedia Commons and wikis with the CommonsMetadata
    extension have it), then a licence template or a "Licensing" section on the file's description
    page, quoted as found; `unknown` when neither says anything."""
    ext = extmetadata or {}

    def value(key: str) -> str:
        item = ext.get(key)
        return _plain(str(item.get("value", ""))) if isinstance(item, dict) else ""

    artist = " / ".join(part for part in (value("Artist"), value("Credit")) if part)[:200]
    found = value("LicenseShortName") or value("UsageTerms")
    if found:
        return found, artist
    if template := _WIKI_LICENCE_TEMPLATE.search(page_text or ""):
        return f"file page template: {' '.join(template.group(1).split())[:80]}", artist
    heading = re.search(
        r"==+\s*(?:licen[cs]ing|licen[cs]e|copyright)\s*==+\s*\n+([^\n=]{3,200})", page_text or "", re.IGNORECASE
    )
    if heading:
        return f"file page says: {_plain(heading.group(1))[:120]}", artist
    return "unknown", artist


def _wiki_file_details(fetch: PageFetcher, api: str, titles: Sequence[str]) -> dict[str, tuple[dict[str, Any], str]]:
    """`title -> (extmetadata, description page wikitext)` for the files about to be kept, 50 a request."""
    out: dict[str, tuple[dict[str, Any], str]] = {}
    for start in range(0, len(titles), WIKI_BATCH):
        chunk = list(titles[start : start + WIKI_BATCH])
        params = {"action": "query", "titles": "|".join(chunk), "prop": "imageinfo|revisions"}
        params |= {"iiprop": "extmetadata", "rvprop": "content", "rvslots": "main"}
        data = _wiki_call(fetch, api, params)
        for page in data.get("query", {}).get("pages", []):
            info = (page.get("imageinfo") or [{}])[0]
            text = ((page.get("revisions") or [{}])[0].get("slots", {}).get("main", {}).get("content")) or ""
            out[str(page.get("title", ""))] = (info.get("extmetadata") or {}, str(text)[:4000])
    return out


def _wiki_files_read(target: Path) -> dict[str, list[str]]:
    rows: dict[str, list[str]] = {}
    for line in _lines(target / WIKI_FILES_TSV)[1:]:
        cells = line.split("\t")
        cells += [""] * (len(WIKI_FILES_HEADER.split("\t")) - len(cells))
        rows[cells[1]] = cells
    return rows


@dataclass
class WikiFilesResult:
    stored: int = 0
    stored_bytes: int = 0
    kept: int = 0  # held from an earlier run
    duplicates: int = 0
    refused: dict[str, int] | None = None
    failed: list[str] | None = None
    finished: bool = False
    stopped: str = ""

    def refuse(self, why: str) -> None:
        if self.refused is None:
            self.refused = {}
        self.refused[why] = self.refused.get(why, 0) + 1

    def fail(self, line: str) -> None:
        if self.failed is None:
            self.failed = []
        self.failed.append(line)


def _wiki_files(  # noqa: C901 — one resumable download loop with its stop conditions
    fetch: PageFetcher,
    fetch_bytes: Fetcher,
    site: dict[str, Any],
    target: Path,
    rules: WikiFileRules,
    *,
    max_images: int | None,
    max_total: int | None,
    categories: Sequence[str] | None,
    since: str,
) -> WikiFilesResult:
    """Download the files that pass `rules`, into `files/`, recording each in FILES.tsv as it lands.
    Held files (by title, and by sha1 under another title) are skipped, so running it again is
    free. A 429 or a run of failures ends it with the continue token saved at the start of the
    batch it was in, which `--resume` re-reads without re-downloading anything held."""
    api = site["api"]
    result = WikiFilesResult()
    state_path = target / WIKI_FILES_STATE
    state = _wiki_state(state_path)
    rows = _wiki_files_read(target)
    held_sha = {cells[4] for cells in rows.values() if cells[4]}
    taken = {cells[0].lower() for cells in rows.values()}
    taken = {name.rsplit(".", 1)[0] if "." in name else name for name in taken}
    (target / WIKI_FILES).mkdir(parents=True, exist_ok=True)
    tsv = target / WIKI_FILES_TSV
    if not tsv.is_file():
        tsv.write_text(WIKI_FILES_HEADER + "\n", encoding="utf-8", newline="\n")
    jobs = _wiki_categories(categories)
    job, cont, in_a_row = int(state.get("job", 0)), state.get("continue") or {}, 0

    def save(token: dict[str, Any], at_job: int) -> None:
        state_path.write_text(json.dumps({"job": at_job, "continue": token}), encoding="utf-8", newline="\n")

    while job < len(jobs):
        params = _wiki_image_params(jobs[job], since)
        while True:
            if max_images is not None and result.stored >= max_images:
                result.stopped = f"--max-images {max_images} reached"
                save(cont, job)
                return result
            try:
                data = _wiki_call(fetch, api, {**params, **cont})
            except WikiRateLimited as error:
                result.stopped = str(error)
                return result
            batch_start, tally = cont, Tally()
            todo: list[dict[str, Any]] = []
            for image in _wiki_image_records(data):
                if why := rules.refusal(image):
                    result.refuse(why)
                    continue
                if image["title"] in rows and (target / WIKI_FILES / rows[image["title"]][0]).is_file():
                    result.kept += 1
                    continue
                if image["sha1"] and image["sha1"] in held_sha:
                    result.duplicates += 1
                    continue
                if image["sha1"]:
                    held_sha.add(image["sha1"])  # a second copy in this batch is the same file
                todo.append(image)
            wanted = [
                i["title"] for i in todo if not i["extmetadata"] or not (i["extmetadata"].get("LicenseShortName"))
            ]
            try:
                details = _wiki_file_details(fetch, api, wanted) if wanted else {}
            except WikiRateLimited as error:
                result.stopped = str(error)
                save(batch_start, job)
                return result
            for image in todo:
                if max_images is not None and result.stored >= max_images:
                    result.stopped = f"--max-images {max_images} reached"
                if max_total is not None and result.stored_bytes + image["size"] > max_total:
                    result.stopped = f"--max-bytes {max_total:,} would be passed"
                if result.stopped:
                    save(batch_start, job)
                    return result
                try:
                    body = fetch_bytes(image["url"])
                except urllib.error.HTTPError as error:
                    error.close()  # a temp-file wrapper: left open, Python 3.14 warns when it is collected
                    if error.code == 429:
                        result.stopped = "the host answered 429 — stopped, `--resume` later"
                        save(batch_start, job)
                        return result
                    in_a_row += 1
                    result.fail(f"{image['title']}: HTTP {error.code}")
                    held_sha.discard(image["sha1"])
                except OSError as error:  # RobotsDisallowed is one
                    in_a_row += 1
                    result.fail(f"{image['title']}: {error}")
                    held_sha.discard(image["sha1"])
                else:
                    in_a_row = 0
                    if image["sha1"] and hashlib.sha1(body, usedforsecurity=False).hexdigest() != image["sha1"]:
                        result.fail(f"{image['title']}: the bytes do not match the sha1 the wiki states, not kept")
                        held_sha.discard(image["sha1"])
                        continue
                    ext, text = details.get(image["title"], (image["extmetadata"] or {}, ""))
                    licence, artist = wiki_file_licence(ext, text)
                    suffix = PurePosixPath(image["url"].split("?")[0]).suffix.lower() or ".bin"
                    base = image["title"].split(":", 1)[-1]
                    base = base[: -len(suffix)] if base.lower().endswith(suffix) else base
                    file = _wiki_file(base, taken, suffix)
                    write_member(target / WIKI_FILES, PurePosixPath(file), body, tally)
                    if not tally.kept:
                        result.fail(f"{image['title']}: {(tally.failed or ['not written'])[-1]}")
                        held_sha.discard(image["sha1"])
                        continue
                    use = "free-licence-check-file-page" if _WIKI_FREE.search(licence) else "study-only"
                    cells = (
                        file, image["title"], image["url"], len(body), image["sha1"], image["mime"], image["width"],
                        image["height"], image["timestamp"], licence, use, artist, image["description_url"], today(),
                    )  # fmt: skip
                    cleaned = [str(cell).replace("\t", " ").replace("\n", " ") for cell in cells]
                    rows[image["title"]] = cleaned
                    with tsv.open("a", encoding="utf-8", newline="\n") as handle:
                        handle.write("\t".join(cleaned) + "\n")
                    result.stored += 1
                    result.stored_bytes += len(body)
                if in_a_row >= WIKI_FAILURE_RUN:
                    result.stopped = f"{WIKI_FAILURE_RUN} downloads in a row failed — stopped"
                    save(batch_start, job)
                    return result
            cont = data.get("continue") or {}
            if not cont:
                break
            save(cont, job)
        job, cont = job + 1, {}
    state_path.unlink(missing_ok=True)
    result.finished = True
    return result


def _wiki_plan(
    fetch: PageFetcher,
    site: dict[str, Any],
    rules: WikiFileRules,
    *,
    pages: bool,
    images: bool,
    max_images: int | None,
    categories: Sequence[str] | None,
    since: str,
) -> dict[str, Any]:
    """What a real run would take, counted without downloading a file: the files that pass the
    rules (listed through the API, at most `WIKI_SCAN_IMAGES` of them), their bytes, what was left
    out and why, and an estimate of the article text from one batch."""
    api = site["api"]
    plan: dict[str, Any] = {}
    if pages:
        params = {"action": "query", "generator": "allpages", "gapnamespace": "0", "gaplimit": str(WIKI_BATCH)}
        params |= {"gapfilterredir": "nonredirects", "prop": "revisions", "rvprop": "content", "rvslots": "main"}
        sample = [
            len((p.get("revisions") or [{}])[0].get("slots", {}).get("main", {}).get("content") or "")
            for p in _wiki_call(fetch, api, params).get("query", {}).get("pages", [])
        ]
        average = sum(sample) / len(sample) if sample else 0
        plan["pages_estimated_bytes"] = int(average * site["articles"])
        plan["pages_sample"] = len(sample)
    if images:
        refused: dict[str, int] = {}
        matched = scanned = total = 0
        seen: set[str] = set()
        mimes: dict[str, int] = {}
        duplicates = 0
        done = False
        for category in _wiki_categories(categories):
            cont: dict[str, Any] = {}
            while not done:
                data = _wiki_call(fetch, api, {**_wiki_image_params(category, since), **cont})
                for image in _wiki_image_records(data):
                    scanned += 1
                    if why := rules.refusal(image):
                        refused[why] = refused.get(why, 0) + 1
                    elif image["sha1"] and image["sha1"] in seen:
                        duplicates += 1
                    else:
                        seen.add(image["sha1"])
                        matched += 1
                        total += image["size"]
                        mimes[image["mime"]] = mimes.get(image["mime"], 0) + 1
                    if (max_images is not None and matched >= max_images) or scanned >= WIKI_SCAN_IMAGES:
                        done = True
                        break
                cont = data.get("continue") or {}
                if not cont:
                    break
        plan |= {
            "files_scanned": scanned,
            "files_matching": matched,
            "files_matching_bytes": total,
            "files_duplicates": duplicates,
            "files_refused": refused,
            "files_by_mime": mimes,
            "scan_complete": not done,
        }
    return plan


def _mb(count: int | float) -> str:
    return f"{count / MB:,.1f} MB"


def _wiki_rules(args: argparse.Namespace) -> WikiFileRules:
    art = getattr(args, "select", "all") == "art"
    mimes = tuple(m.strip() for raw in (getattr(args, "mime", None) or []) for m in raw.split(",") if m.strip())
    min_size = getattr(args, "min_size", None)
    return WikiFileRules(
        mimes=mimes or WIKI_DEFAULT_MIMES,
        min_side=min_size if min_size is not None else (16 if art else 0),
        min_bytes=getattr(args, "min_bytes", 0) or 0,
        max_bytes=int((getattr(args, "max_file_mb", None) or WIKI_MAX_FILE_MB) * MB),
        art=art,
    )


def cmd_wiki_info(args: argparse.Namespace, _runner: Runner, fetch: PageFetcher | None = None) -> dict[str, Any]:
    """A MediaWiki site's size and licence, before anything is downloaded. Reads only."""
    fetch = fetch or polite_fetcher(batch=True, autonomous=True, attempts=6, pause=2.0, documented=False).get
    api = _wiki_api_for(fetch, args.url)
    site = _wiki_site(fetch, api)
    site["entry"] = wiki_entry_name(api)
    if args.categories:
        listing = _wiki_call(
            fetch, api, {"action": "query", "list": "allcategories", "aclimit": str(args.categories), "acprop": "size"}
        )
        site["categories"] = [
            {"title": str(c.get("category", c.get("title", ""))), "pages": c.get("pages"), "files": c.get("files")}
            for c in listing.get("query", {}).get("allcategories", [])
        ]
    if not args.json:
        print(f"{site['sitename'] or api} ({site['generator'] or 'MediaWiki'}), API {api}")
        counts = f"articles {site['articles']:,}, pages {site['pages']:,}, files {site['files']:,}"
        print(f"  {counts}, edits {site['edits']:,}")
        print(f"  licence: {site['licence']} {site['licence_url']}".rstrip())
        print(f"  would be stored as docs/{site['entry']}; `wiki <url> --images --dry-run` estimates the bytes")
        for category in site.get("categories", []):
            print(f"  category {category['title']}: {category['pages']} pages, {category['files']} files")
    return site


def cmd_wiki(  # noqa: C901 — one command, pages and files
    args: argparse.Namespace,
    _runner: Runner,
    fetch: PageFetcher | None = None,
    fetch_bytes: Fetcher | None = None,
) -> dict[str, Any]:
    """Mirror a MediaWiki site into one `docs/` entry: wikitext, and with `--images` its files."""
    root = store_root(args.root)
    if fetch is None:
        live = polite_fetcher(batch=True, autonomous=True, attempts=6, pause=2.0, documented=False)
        fetch, fetch_bytes = live.get, fetch_bytes or live
    if fetch_bytes is None:
        page_fetch = fetch

        def fetch_bytes(url: str) -> bytes:
            got = fetch_page(page_fetch, url)
            if got.status >= 400:
                raise urllib.error.HTTPError(url, got.status, "refused", None, None)  # type: ignore[arg-type]
            return got.body

    images = bool(getattr(args, "images", False))
    pages = not getattr(args, "no_pages", False)
    if not pages and not images:
        raise LibraryError("--no-pages without --images asks for nothing")
    categories = getattr(args, "category", None)
    since = getattr(args, "since", None) or ""
    api = _wiki_api_for(fetch, args.url)
    site = _wiki_site(fetch, api)
    sitename, articles = site["sitename"], site["articles"]
    name = entry_dir_name(args.name) if args.name else wiki_entry_name(api)
    target = held_entry(root, "docs", name)
    root = target.parent.parent
    payload: dict[str, Any] = {"url": args.url, "api": api, "sitename": sitename, "articles": articles, "name": name}
    payload |= {"licence": site["licence"], "files_on_wiki": site["files"]}
    if pages and articles > args.max and not args.limit and not categories:
        raise LibraryError(
            f"{sitename or api} has {articles:,} articles, over the {args.max:,} this command reads through the API — "
            "use the wiki's own dumps (Wikimedia wikis: dumps.wikimedia.org; others: Special:Export or a dump link "
            "on Special:Statistics), or pass --limit (--max-pages), --category or a higher --max if the wiki's "
            "operators allow it"
        )
    if target.exists() and not args.resume:
        raise LibraryError(f"{target} already exists — pass --resume to continue it")
    rules = _wiki_rules(args)
    max_images = getattr(args, "max_images", None)
    if args.dry_run:
        plan = _wiki_plan(
            fetch, site, rules, pages=pages, images=images, max_images=max_images, categories=categories, since=since
        )
        payload |= {"dry_run": True, "path": str(target), "plan": plan}
        if not args.json:
            print(f"would mirror {sitename or api} into {target}; licence: {site['licence']}")
            if pages:
                print(
                    f"  pages: {articles:,} articles, about {_mb(plan['pages_estimated_bytes'])} of wikitext "
                    f"(estimated from {plan['pages_sample']} pages)"
                )
            if images:
                end = "" if plan["scan_complete"] else f" (stopped at {plan['files_scanned']:,} listed)"
                print(
                    f"  files: {plan['files_matching']:,} would be kept, {_mb(plan['files_matching_bytes'])}{end}; "
                    f"{plan['files_duplicates']} duplicates; left out {plan['files_refused'] or 'nothing'}"
                )
        return payload
    target.mkdir(parents=True, exist_ok=True)
    (target / WIKI_SITE).write_text(
        json.dumps({**site, "fetched": today(), "notice": WIKI_STUDY_NOTE}, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    written, finished, files = 0, True, None
    try:
        if pages:
            written, finished = _wiki_pages(fetch, site, target, args.limit, args.namespace, categories, since)
        if images:
            total_cap = getattr(args, "max_bytes", None)
            files = _wiki_files(
                fetch, fetch_bytes, site, target, rules,
                max_images=max_images, max_total=int(total_cap * MB) if total_cap else None,
                categories=categories, since=since,
            )  # fmt: skip
    except WikiRateLimited as error:
        finished = False
        payload["stopped"] = str(error)
    total = len(_wiki_titles_read(target))
    held_files = len(_wiki_files_read(target))
    note = args.note or ""
    stops = [s for s in (payload.get("stopped", ""), files.stopped if files else "") if s]
    if not finished or (files and not files.finished):
        stops = stops or ["stopped before the end; `wiki <url> --resume` continues"]
        note = "; ".join(filter(None, [note, *stops]))
    note = "; ".join(filter(None, [note, WIKI_STUDY_NOTE]))
    extra = (("api", api), ("articles", str(total) if total else ""), ("files", str(held_files) if held_files else ""))
    provenance = render_provenance(
        args.url, "site-mirror", today(), today(), note, licence=site["licence"], extra=extra
    )
    (target / PROVENANCE).write_text(provenance, encoding="utf-8", newline="\n")
    payload |= {
        "path": str(target),
        "written": written,
        "total": total,
        "finished": finished and (not files or files.finished),
    }
    if files:
        payload["files"] = {
            "stored": files.stored, "bytes": files.stored_bytes, "held": held_files, "kept": files.kept,
            "duplicates": files.duplicates, "refused": files.refused or {}, "failed": files.failed or [],
            "stopped": files.stopped, "finished": files.finished,
        }  # fmt: skip
    if not args.json:
        done = "the whole wiki" if payload["finished"] else "stopped early; --resume continues"
        if pages:
            print(f"mirrored {written} article(s) of {sitename or api} into {target} ({total} in all, {done})")
        if files:
            print(
                f"files: stored {files.stored} ({_mb(files.stored_bytes)}), {held_files} held in all, "
                f"{files.kept} already held, {files.duplicates} duplicates, left out {files.refused or 'nothing'}"
            )
            for line in files.failed or []:
                print(f"  failed: {line}")
            if files.stopped:
                print(f"  {files.stopped}")
    return payload


# --------------------------------------------------------------------------------------------
# page: one web page, as HTML and as text
#
# Most research is single articles, devlogs and wiki pages with no repository behind them. Until
# 2026-11-29 each was saved by a hand-written fetcher and a separate `provenance` call, so the
# metadata half was a step to remember. On 2026-11-29 a research subagent wrote exactly that script
# to save eleven pages; this is it as a command, sending this library's own User-Agent rather than
# the browser one the ad-hoc script impersonated.

PAGE_HTML = "page.html"
PAGE_TEXT = "page.txt"
_PAGE_SKIP = frozenset({"script", "style", "noscript", "svg", "head", "nav", "footer", "form", "template"})
_PAGE_BLOCK = frozenset(
    {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "pre", "blockquote", "section"}
    | {"article", "ul", "ol", "table", "dd", "dt", "figcaption", "hr"}
)


# Page furniture marked by role rather than by tag: documentation themes build their navigation from
# `<div role="navigation">`, which a tag list alone keeps (docs.python.org, 2026-11-29).
_PAGE_SKIP_ROLES = frozenset({"navigation", "banner", "contentinfo", "search", "menu", "menubar"})


class _PageText(HTMLParser):
    """Readable text out of HTML: block elements become line breaks, headings keep their level as
    `#`, list items a `- `, and an image its alt text, so a grep for a caption still lands.

    A skipped element ends at the end tag of its own name, counting only that name's nesting. Counting
    every tag would be wrong on real pages, which leave `</li>` and `</p>` out, and one unclosed item
    inside a skipped menu would then swallow the rest of the page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip_tag: str = ""
        self.skip_depth: int = 0
        self.prefix: str = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.skip_depth:
            self.skip_depth += tag == self.skip_tag
            return
        attributes = dict(attrs)
        if tag in _PAGE_SKIP or attributes.get("role") in _PAGE_SKIP_ROLES:
            self.skip_tag, self.skip_depth = tag, 1
            return
        if tag in _PAGE_BLOCK:
            self.out.append("\n")
        if tag == "li":
            self.prefix = "- "
        elif tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.prefix = "#" * int(tag[1]) + " "
        elif tag == "img" and (alt := attributes.get("alt")):
            self.out.append(f"{self.prefix}[image: {alt}]")
            self.prefix = ""

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # `<br/>`, `<img/>`: no content and no end tag, so never the start of a skipped region.
        if not self.skip_depth:
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if self.skip_depth:
            self.skip_depth -= tag == self.skip_tag
            return
        if tag in _PAGE_BLOCK:
            self.out.append("\n")

    def handle_data(self, data: str) -> None:
        if self.skip_depth:
            return
        # The marker waits for the item's first real text: an `<li>` is usually followed by
        # indentation before its link, and the marker would otherwise sit on a line of its own.
        if self.prefix and data.strip():
            self.out.append(self.prefix)
            self.prefix = ""
        self.out.append(data)


def page_text(html: str) -> str:
    """The page as text, whitespace-trimmed per line and with runs of blank lines folded to one."""
    parser = _PageText()
    parser.feed(html)
    parser.close()
    lines: list[str] = []
    for line in "".join(parser.out).splitlines():
        stripped = " ".join(line.split())
        if stripped or (lines and lines[-1]):
            lines.append(stripped)
    return "\n".join(lines).strip() + "\n"


# --------------------------------------------------------------------------------------------
# page.txt: the main content, under a header of what the page says about itself
#
# Review sites' whole-page text was mostly furniture (survey 2026-12-09: a games-press review kept
# its menus, a consent banner, "most read" and the comments around a 6,900-character article). The
# pass below is a stdlib prototype measured against trafilatura, readability-lxml and defuddle on
# five pages that day: close to them on articles, and it keeps a wiki's infobox where they drop it.
# The whole page stays beside it as page-full.txt, so nothing a grep could want is lost.

PAGE_FULL_TEXT = "page-full.txt"

# Mozilla Readability's `unlikelyCandidates`, plus the consent and share furniture of 2026; and its
# `okMaybeItsACandidate`, whose match rescues an element the first one caught.
_UNLIKELY = re.compile(
    r"-ad-|ai2html|banner|breadcrumbs|combx|comment|community|cover-wrap|disqus|extra|footer|gdpr|header|"
    r"legends|menu|related|remark|replies|rss|shoutbox|sidebar|skyscraper|social|sponsor|supplemental|"
    r"ad-break|agegate|pagination|pager|popup|yom-remote|newsletter|cookie|consent|promo|share",
    re.IGNORECASE,
)
_MAYBE = re.compile(r"and|article|body|column|content|main|mathjax|shadow|infobox", re.IGNORECASE)
# Furniture that `_MAYBE` must not rescue: `related-articles`, `share-content` and `comments-body`
# all carry a rescuing word, and all three are exactly what a reader of the article does not want.
_ALWAYS_FURNITURE = re.compile(
    r"related|share|comment|cookie|consent|newsletter|promo|social|sponsor|sidebar|breadcrumbs", re.IGNORECASE
)
_LANDMARK_CLASSES = re.compile(r"(^|\s)(mw-parser-output|entry-content|article-body|post-content)(\s|$)")
_LANDMARK_IDS = frozenset({"content", "main-content", "mw-content-text", "article-body"})
_VOID = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
)
_NEVER_FURNITURE = frozenset({"html", "body", "article", "main", "h1", "h2", "h3", "h4", "h5", "h6"})
# The largest landmark is the main content only if it holds this share of the page's text; less, and
# it is more likely a teaser block than the article, so the whole page is kept.
MAIN_SHARE = 0.3


class _MainText(_PageText):
    """`_PageText` that also drops furniture by class and id, and mirrors the text inside each
    outermost landmark (`<article>`, `<main>`, `role=main`, a wiki's parser output) into a region.

    `lenient` turns the class and id rules off, leaving the tag and role ones: the second pass
    `main_text` makes when the first kept almost nothing (see `MAIN_FLOOR`)."""

    def __init__(self, *, lenient: bool = False) -> None:
        super().__init__()
        self.lenient = lenient
        self.stack: list[tuple[str, int | None]] = []
        self.regions: list[list[str]] = []
        self.active: list[int] = []

    def _furniture(self, tag: str, attributes: dict[str, str | None]) -> bool:
        if tag in _NEVER_FURNITURE:
            return False
        label = f"{attributes.get('class') or ''} {attributes.get('id') or ''}".strip()
        if "infobox" in label.lower():
            return False  # a wiki's infobox is an <aside> and holds the page's data
        if tag == "aside":
            return True
        if self.lenient:
            return False
        if _ALWAYS_FURNITURE.search(label):
            return True
        return bool(label) and bool(_UNLIKELY.search(label)) and not _MAYBE.search(label)

    @staticmethod
    def _landmark(tag: str, attributes: dict[str, str | None]) -> bool:
        return (
            tag in {"article", "main"}
            or attributes.get("role") == "main"
            or bool(_LANDMARK_CLASSES.search(attributes.get("class") or ""))
            or (attributes.get("id") or "") in _LANDMARK_IDS
        )

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if not self.skip_depth and tag not in _VOID:
            if self._furniture(tag, attributes):
                self.skip_tag, self.skip_depth = tag, 1
                return
            mark = None
            if not self.active and self._landmark(tag, attributes):
                mark = len(self.regions)
                self.regions.append([])
                self.active.append(mark)
            self.stack.append((tag, mark))
        before = len(self.out)
        super().handle_starttag(tag, attrs)
        self._mirror(before)

    def handle_endtag(self, tag: str) -> None:
        skipping = self.skip_depth
        before = len(self.out)
        super().handle_endtag(tag)
        self._mirror(before)
        if skipping:
            return
        for index in range(len(self.stack) - 1, -1, -1):  # tolerate unclosed children
            if self.stack[index][0] == tag:
                for _, mark in self.stack[index:]:
                    if mark is not None and mark in self.active:
                        self.active.remove(mark)
                del self.stack[index:]
                break

    def handle_data(self, data: str) -> None:
        before = len(self.out)
        super().handle_data(data)
        self._mirror(before)

    def _mirror(self, before: int) -> None:
        for mark in self.active:
            self.regions[mark].extend(self.out[before:])


def _tidy(parts: Sequence[str]) -> str:
    lines: list[str] = []
    for line in "".join(parts).splitlines():
        stripped = " ".join(line.split())
        if stripped or (lines and lines[-1]):
            lines.append(stripped)
    return "\n".join(lines).strip() + "\n"


# A first pass that keeps less than this share of the page's text dropped the article with the
# furniture: a wrapper around the whole page carried a
# furniture word in its class. Measured 2026-12-10 over the library's 166 saved HTML pages against
# trafilatura: 10 came out nearly empty this way (Steam's `responsive_page_frame with_header`,
# arXiv's `flex-wrap-footer`, a Tailwind class naming the sidebar's width), where trafilatura failed
# on 1. Readability.js retries without its class rules when its result is short, and so does this.
MAIN_FLOOR = 0.15


MainParser = TypeVar("MainParser", bound=_MainText)


def _main_choice(parser: _MainText) -> tuple[int | None, str]:
    """The region `main_text` keeps, and its text: the largest landmark when it holds at least
    `MAIN_SHARE` of what is left, else the whole of it (region None)."""
    whole = _tidy(parser.out)
    if parser.regions:
        best = max(range(len(parser.regions)), key=lambda mark: len(_tidy(parser.regions[mark])))
        text = _tidy(parser.regions[best])
        if len(text) >= MAIN_SHARE * len(whole):
            return best, text
    return None, whole


def main_parse(html: str, kind: type[MainParser] = _MainText) -> tuple[MainParser, int | None, str]:
    """Parse for the main content, strictly and then, when that kept too little, leniently."""
    parser = kind()
    parser.feed(html)
    parser.close()
    best, text = _main_choice(parser)
    page = len(page_text(html))
    if len(text) >= MAIN_FLOOR * page:
        return parser, best, text
    retry = kind(lenient=True)
    retry.feed(html)
    retry.close()
    return retry, *_main_choice(retry)


def main_text(html: str) -> str:
    """The page's main content as text: furniture dropped, then the largest landmark if it holds at
    least `MAIN_SHARE` of what is left, else all of it."""
    return main_parse(html)[2]


# --------------------------------------------------------------------------------------------
# page images: the article's own figures, never the furniture around it
#
# Asked for 2026-12-10: "the things that are not software should keep their images if the images are
# part of the original article/paper/blog contents, but not videos or ads or banners". An image is
# kept when it sits inside the same main-content region `main_text` chose, so the rules that already
# drop menus, banners, sidebars, consent boxes and "related" blocks from page.txt decide which images
# are furniture too. Then four filters for what that region still carries: a tracking pixel (a
# declared width or height of 2 or less), an ad or tracking host, a `data:` URI, and any answer
# whose content type is not an image. Video and audio are never fetched; an `<img>` is the only tag
# read. Each image is capped in size and the page in count, so a gallery cannot fill a disk.

PAGE_IMAGES = "images"
IMAGE_MAX_BYTES = 15 * MB
IMAGE_MAX_COUNT = 150
_AD_HOSTS = re.compile(
    r"(^|\.)(doubleclick\.net|googlesyndication\.com|googleadservices\.com|adservice\.google\.[a-z.]+|"
    r"amazon-adsystem\.com|adnxs\.com|taboola\.com|outbrain\.com|scorecardresearch\.com|quantserve\.com|"
    r"criteo\.(com|net)|pubmatic\.com|rubiconproject\.com|moatads\.com|adsrvr\.org|facebook\.com|"
    r"google-analytics\.com|googletagmanager\.com|pixel\.wp\.com|stats\.wp\.com)$",
    re.IGNORECASE,
)
_IMAGE_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/svg+xml": ".svg",
    "image/avif": ".avif",
    "image/bmp": ".bmp",
}
_LAZY_SOURCES = ("data-src", "data-lazy-src", "data-original", "src")


def _srcset_best(srcset: str) -> str:
    """The widest candidate of a `srcset`, or its last when none says a width."""
    best, best_width = "", -1.0
    for candidate in srcset.split(","):
        parts = candidate.strip().split()
        if not parts:
            continue
        width = -1.0
        if len(parts) > 1 and parts[1][:-1].replace(".", "", 1).isdigit():
            width = float(parts[1][:-1]) * (1000 if parts[1].endswith("x") else 1)
        if width >= best_width:
            best, best_width = parts[0], width
    return best


def _tiny(attributes: dict[str, str | None]) -> bool:
    for key in ("width", "height"):
        value = (attributes.get(key) or "").strip().removesuffix("px")
        if value.isdigit() and int(value) <= 2:
            return True
    return False


class _MainImages(_MainText):
    """`_MainText` that also records each `<img>` outside furniture, against the page as a whole
    and against every landmark region it sits in, so the same region choice picks both."""

    def __init__(self, *, lenient: bool = False) -> None:
        super().__init__(lenient=lenient)
        self.all_images: list[tuple[str, str]] = []
        self.region_images: dict[int, list[tuple[str, str]]] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        super().handle_starttag(tag, attrs)
        if tag != "img" or self.skip_depth:
            return
        attributes = dict(attrs)
        if _tiny(attributes) or (attributes.get("aria-hidden") == "true" and not attributes.get("alt")):
            return
        source = _srcset_best(attributes.get("srcset") or attributes.get("data-srcset") or "")
        source = source or next((attributes[k] or "" for k in _LAZY_SOURCES if attributes.get(k)), "")
        if not source or source.startswith("data:"):
            return
        found = (source.strip(), (attributes.get("alt") or "").strip())
        self.all_images.append(found)
        for mark in self.active:
            self.region_images.setdefault(mark, []).append(found)


def content_images(html: str, base: str) -> list[tuple[str, str]]:
    """`(absolute URL, alt text)` of each image in the page's main content, first occurrence only,
    ad and tracking hosts dropped. The region is the one `main_text` keeps."""
    parser, best, _ = main_parse(html, _MainImages)
    chosen = parser.all_images if best is None else parser.region_images.get(best, [])
    seen: set[str] = set()
    images: list[tuple[str, str]] = []
    for source, alt in chosen:
        url = urllib.parse.urljoin(base, html_unescape(source))
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or _AD_HOSTS.search(parts.hostname or "") or url in seen:
            continue
        seen.add(url)
        images.append((url, alt))
    return images


def _image_file_name(url: str, content_type: str, taken: set[str]) -> str:
    """A readable, unique file name: the URL's own last segment, its extension from the content
    type when the segment has none an image viewer would recognise."""
    segment = urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1]) or "image"
    stem, dot, suffix = segment.rpartition(".")
    if not dot:
        stem, suffix = segment, ""
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-.")[:80] or "image"
    extension = _IMAGE_TYPES.get(content_type.split(";", maxsplit=1)[0].strip().lower(), "")
    if f".{suffix.lower()}" in _IMAGE_TYPES.values() or suffix.lower() == "jpeg":
        extension = f".{suffix.lower()}"
    name, counter = f"{stem}{extension}", 1
    while name.lower() in taken:
        counter += 1
        name = f"{stem}-{counter}{extension}"
    taken.add(name.lower())
    return name


def closed_images(left_out: list[str]) -> str:
    """The figures robots.txt kept out, as the entry records them."""
    return " ".join(line.removesuffix(CLOSED_SUFFIX) for line in left_out if line.endswith(CLOSED_SUFFIX))


def _page_images(target: Path, copy: Any, args: argparse.Namespace, fetch: Any) -> tuple[Any, int, list[str]]:
    """The image step of `page`: `(the copy with `images:` recorded, how many, what was left out)`.

    Two routes keep no images. A page saved by hand promises that nothing is fetched. A page read
    through the browser came from a site that refused a direct fetch, so asking that site again
    directly, once per image, is the request it already said no to."""
    if not copy.html or getattr(args, "no_images", False):
        return copy, 0, []
    if getattr(args, "from_file", None) or copy.via.startswith("browser render"):
        return copy, 0, ["not fetched: this copy came from a saved file or a browser, not a direct fetch"]
    images, left_out = save_images(target, copy.html, copy.url or args.url, fetch)
    if images:
        copy = replace(copy, extra=(*copy.extra, (FIGURES_FIELD, str(images))))
    if closed := closed_images(left_out):
        copy = replace(copy, extra=(*copy.extra, (CLOSED_IMAGES_FIELD, closed)))
    return copy, images, left_out


def save_images(target: Path, html: str, base: str, fetch: Any) -> tuple[int, list[str]]:
    """Fetch the main content's images into `images/` with a MANIFEST.tsv of file, URL and alt
    text. Returns `(how many kept, one line per image left out and why)`. A failure never fails
    the page: the text is the entry, the images are its illustrations."""
    found = content_images(html, base)
    skipped: list[str] = []
    if len(found) > IMAGE_MAX_COUNT:
        skipped.append(f"{len(found) - IMAGE_MAX_COUNT} image(s) past the first {IMAGE_MAX_COUNT}")
        found = found[:IMAGE_MAX_COUNT]
    folder = target / PAGE_IMAGES
    rows: list[str] = []
    taken: set[str] = {"manifest.tsv"}
    for url, alt in found:
        try:
            got = fetch_page(fetch, url)
        except RobotsDisallowed:
            skipped.append(url + CLOSED_SUFFIX)
            continue
        except (OSError, ValueError, http.client.HTTPException, LibraryError) as error:
            skipped.append(f"{url}: {error}")
            continue
        if not 200 <= got.status < 300:
            skipped.append(f"{url}: HTTP {got.status}")
            continue
        kind = (got.content_type or "").split(";")[0].strip().lower()
        if not kind.startswith("image/"):
            skipped.append(f"{url}: not an image ({kind or 'no content type'})")
            continue
        if len(got.body) > IMAGE_MAX_BYTES:
            skipped.append(f"{url}: {len(got.body) // MB} MB, over the {IMAGE_MAX_BYTES // MB} MB cap")
            continue
        name = _image_file_name(got.url or url, kind, taken)
        folder.mkdir(exist_ok=True)
        (folder / name).write_bytes(got.body)
        rows.append("\t".join((name, url, " ".join(alt.split()))))
    if rows:
        manifest = "file\turl\talt\n" + "".join(row + "\n" for row in rows)
        (folder / "MANIFEST.tsv").write_text(manifest, encoding="utf-8", newline="\n")
    return len(rows), skipped


class _PageMeta(HTMLParser):
    """What a page says about itself in `<head>`: title, canonical link, `<meta>` and JSON-LD."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: str = ""
        self.meta: dict[str, str] = {}
        self.canonical: str = ""
        self.ld: list[str] = []
        self._in: str = ""
        self._buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {k: v or "" for k, v in attrs}
        if tag == "title" and not self.title:
            self._in, self._buffer = "title", []
        elif tag == "script" and attributes.get("type", "").lower() == "application/ld+json":
            self._in, self._buffer = "ld", []
        elif tag == "meta":
            key = (attributes.get("property") or attributes.get("name") or "").lower()
            if key and attributes.get("content") and key not in self.meta:
                self.meta[key] = attributes["content"]
        elif tag == "link" and "canonical" in attributes.get("rel", "").lower().split() and not self.canonical:
            self.canonical = attributes.get("href", "")

    def handle_endtag(self, tag: str) -> None:
        if self._in == "title" and tag == "title":
            self.title = " ".join("".join(self._buffer).split())
            self._in = ""
        elif self._in == "ld" and tag == "script":
            self.ld.append("".join(self._buffer))
            self._in = ""

    def handle_data(self, data: str) -> None:
        if self._in:
            self._buffer.append(data)


def _ld_nodes(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, list):
        for item in value:
            yield from _ld_nodes(item)
    elif isinstance(value, dict):
        yield value
        yield from _ld_nodes(value.get("@graph", []))


def _ld_names(value: Any) -> str:
    items = value if isinstance(value, list) else [value]
    names = [str(i.get("name", "")) if isinstance(i, dict) else str(i) for i in items]
    return ", ".join(n for n in names if n)


# JSON-LD types that describe a page's content, rather than the site or a breadcrumb trail.
_LD_CONTENT_TYPES = re.compile(r"Article|Review|Posting|Report|Page|CreativeWork|Recipe|Event|Product|VideoObject")


def page_meta(html: str) -> list[tuple[str, str]]:
    """The header `page.txt` starts with, in a fixed order, omitting what the page does not say."""
    parser = _PageMeta()
    try:
        parser.feed(html)
        parser.close()
    except AssertionError:  # pragma: no cover — HTMLParser on badly broken markup
        pass
    meta = parser.meta
    ld: dict[str, str] = {}
    for block in parser.ld:
        try:
            nodes = list(_ld_nodes(json.loads(block)))
        except ValueError:
            continue
        for node in nodes:
            kind = node.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if not any(isinstance(k, str) and _LD_CONTENT_TYPES.search(k) for k in kinds):
                continue
            ld.setdefault("type", ", ".join(str(k) for k in kinds))
            for source, key in (("datePublished", "published"), ("dateModified", "modified")):
                if node.get(source):
                    ld.setdefault(key, str(node[source]))
            if node.get("author"):
                ld.setdefault("author", _ld_names(node["author"]))
    fields = [
        ("title", parser.title or meta.get("og:title", "")),
        ("canonical", parser.canonical or meta.get("og:url", "")),
        ("site", meta.get("og:site_name", "")),
        ("description", meta.get("description") or meta.get("og:description", "")),
        ("type", ld.get("type", "") or meta.get("og:type", "")),
        ("published", meta.get("article:published_time") or ld.get("published", "")),
        ("modified", meta.get("article:modified_time") or ld.get("modified", "")),
        ("author", meta.get("author") or meta.get("article:author") or ld.get("author", "")),
    ]
    return [(key, " ".join(value.split())) for key, value in fields if value and value.strip()]


def page_main_text(html: str) -> str:
    """`page.txt`: the metadata header, a `---` line, then the main content."""
    header = "".join(f"{key}: {value}\n" for key, value in page_meta(html))
    body = main_text(html)
    return f"{header}---\n\n{body}" if header else body


def is_raw_wiki(url: str) -> bool:
    """MediaWiki's `action=raw` returns the page's own wikitext, which is cleaner to search than any
    text scraped from the rendered page, so it is kept as it comes rather than parsed as HTML."""
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    return "raw" in query.get("action", [])


_PAGE_ID_KEYS = ("id", "p", "t", "v", "pid", "article", "story")


def page_entry_name(url: str) -> str:
    """`<host>--<slug>`, like the other buckets, so two copies of one page collide visibly. The slug
    is the last path segment, or a wiki's `title=` when the path is only `index.php`."""
    parts = urllib.parse.urlsplit(url)
    query = urllib.parse.parse_qs(parts.query)
    title = query.get("title", [""])[0]
    segments = [urllib.parse.unquote(s) for s in parts.path.split("/") if s]
    slug = title or (segments[-1] if segments else "")
    slug = re.sub(r"\.(html?|php|aspx?)$", "", slug, flags=re.IGNORECASE)
    # `forum?id=X`, `item?id=X`, `viewtopic.php?t=X`: the path names the view and the query the page,
    # so without the id every page of the site claims one entry (openreview.net, 2026-12-10).
    identifier = next((query[key][0] for key in _PAGE_ID_KEYS if query.get(key)), "")
    if identifier and not title:
        slug = f"{slug}-{identifier}" if slug else identifier
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", slug).strip("-.")
    if not parts.hostname or not slug:
        raise LibraryError(f"cannot name an entry from {url!r} — pass --name")
    return f"{parts.hostname}--{slug}"


class PageFetcher(Protocol):
    """`LiveFetcher.get`, or anything returning bytes the way `Fetcher` does — which is what lets a
    test hand `page` a lambda."""

    def __call__(self, url: str) -> Fetched | bytes: ...


class ConditionalFetcher(Protocol):
    """`LiveFetcher.get` with request headers: what a conditional refresh asks through."""

    def __call__(self, url: str, headers: dict[str, str]) -> Fetched | bytes: ...


def fetch_page(fetch: PageFetcher, url: str) -> Fetched:
    """One GET as a `Fetched`, whichever shape the fetcher answers in. An `HTTPError` is an answer
    here, not a failure: the 403's body is what says whether a challenge stood in the way."""
    return _answer(lambda: fetch(url), url)


def fetch_conditional(fetch: ConditionalFetcher, url: str, headers: dict[str, str]) -> Fetched:
    """`fetch_page` with request headers. A 304 arrives as an `HTTPError` from urllib, and comes
    back here as a `Fetched` with status 304 and no body."""
    return _answer(lambda: fetch(url, headers), url)


def _answer(call: Any, url: str) -> Fetched:
    try:
        result = call()
    except urllib.error.HTTPError as error:
        headers = error.headers
        try:
            raw = error.read()
        except (OSError, AttributeError):
            raw = b""
        error.close()
        encoding = headers.get("Content-Encoding", "") if headers else ""
        content_type = headers.get("Content-Type", "") if headers else ""
        return Fetched(url, error.code, decode_body(raw, encoding), content_type, header_pairs(headers))
    if isinstance(result, Fetched):
        # Again, whatever the fetcher did: undoing a gzip twice is a no-op, missing it is noise.
        return Fetched(result.url, result.status, decode_body(result.body), result.content_type, result.headers)
    return Fetched(url, 200, decode_body(result))


def _admit_page(args: argparse.Namespace, fetch: Any) -> None:
    """Refuse a closed page before any route. A saved file and the archive's copy ask the site for
    nothing; a list keeps its archive fallback, but its `--render` must not open a closed page."""
    policy = fetch_policy(fetch)
    if policy and not args.from_file and not args.archive and (args.render or not policy.enforce):
        admit_first(fetch, args.url)


def cmd_page(
    args: argparse.Namespace, runner: Runner, fetch: PageFetcher | None = None, render: Renderer | None = None
) -> dict[str, Any]:
    """Mirror one web page into `pages/`: the HTML as fetched and its text, plus the provenance file.

    One URL per call, deliberately. A list into one entry would need its own per-file origin record to
    say which text came from where, which `asset` has and a page set does not, and a call per page
    keeps every entry's `url` true.
    """
    root = store_root(args.root)
    tried = tried_instead(args)
    given = args.url
    # Fetched, named and recorded without its fragment or tracking tags, a mobile wiki host as its
    # desktop one: the entry is the page, not the link someone happened to share.
    args.url = clean_url(given)
    name = entry_dir_name(args.name) if args.name else page_entry_name(args.url)
    target = held_entry(root, "pages", name, args.url, getattr(args, "held_urls", None))
    root = target.parent.parent
    raw = args.raw_wiki or is_raw_wiki(args.url)
    payload: dict[str, Any] = {"url": args.url, "name": name, "path": str(target), "raw_wiki": raw}
    if given != args.url:
        payload["given_url"] = given
    if target.exists():
        raise LibraryError(f"{target} already exists — delete it to fetch the page again")
    if args.dry_run:
        provenance = render_provenance(args.url, "site-mirror", today(), today(), args.note or "")
        payload |= {"dry_run": True, "provenance": provenance}
        if not args.json:
            print(f"would mirror {args.url} into {target}")
        return payload

    attempts: list[str] = []
    fetch = fetch or polite_fetcher(batch=False, tried=tried).get
    _admit_page(args, fetch)
    copy = page_copy(args, fetch, attempts, raw=raw, render=render)
    if copy is None:
        # Loud on purpose: an agent that gets nothing here must say so, not quietly fall back to a
        # search engine's summary of the page and present that as having read it.
        raise LibraryError(
            f"{args.url}: nothing saved — every route failed ({'; '.join(attempts)}). "
            "Report the page as unreadable; do not substitute a search-result summary for it."
        )
    written = write_page(target, copy, runner)
    copy, images, left_out = _page_images(target, copy, args, fetch)
    if images:
        written.append(f"{PAGE_IMAGES}/ ({images})")
    if getattr(args, "extract", None) and (target / PAGE_HTML).is_file():
        problem = extract_markdown(runner, args.extract, target / PAGE_HTML, copy.url or args.url)
        if problem:
            attempts.append(f"extract: {problem}")
        else:
            written.append(PAGE_MARKDOWN)
            copy = PageCopy(
                copy.via,
                url=copy.url,
                ref=copy.ref,
                note=copy.note,
                extra=(*copy.extra, ("extracted-by", args.extract)),
            )
    note = "; ".join(n for n in (args.note, copy.note) if n)
    cadence = (REFRESH_FIELD, str(args.refresh)) if getattr(args, "refresh", None) else ("", "")
    extra = (*copy.extra, (SHA_FIELD, page_sha(target)), cadence, despite_record(fetch))
    provenance = render_provenance(copy.url or args.url, "site-mirror", copy.ref or today(), today(), note, extra=extra)
    (target / PROVENANCE).write_text(provenance, encoding="utf-8", newline="\n")
    text = (target / PAGE_TEXT).read_text(encoding="utf-8") if (target / PAGE_TEXT).is_file() else ""
    payload |= {
        "provenance": provenance,
        "via": copy.via,
        "files": written,
        "attempts": attempts,
        "text_bytes": len(text.encode("utf-8")),
        "images": images,
        "images_left_out": left_out,
    }
    if not args.json:
        _print_page(args.url, target, copy.via, attempts, written, text, left_out)
    return payload


def _print_page(
    url: str, target: Path, via: str, attempts: list[str], written: list[str], text: str, left_out: list[str]
) -> None:
    archived = via.startswith(WAYBACK_VIA)
    print(f"mirrored {'an ARCHIVED copy, not the live page, of ' if archived else ''}{url} into {target}")
    for line in attempts:
        print(f"  tried {line}")
    print(f"  via {via}: kept {', '.join(written)}, {len(text.splitlines())} lines of text")
    for line in left_out[:5]:
        print(f"  image left out: {line}")
    if len(left_out) > 5:
        print(f"  … and {len(left_out) - 5} more image(s) left out")


# --------------------------------------------------------------------------------------------
# discover: a blog's posts, from its feed and its sitemap, as a list for `page --from-list`
#
# Asked for 2026-12-10: keep whole blogs, not one post at a time. A feed names a site's recent posts
# and is usually capped at ten to fifty; a sitemap names every page, posts and tag pages alike. So
# both are read: the feed's links say what a post's URL looks like (their shared path prefix), and
# that prefix picks the posts out of the sitemap. Nothing is saved here — the list is what
# `page --from-list` reads, so the batch keeps its own politeness, resume and one entry per post.


def third_party(module: str, distribution: str | None = None) -> Any:
    """Import a dependency the script's block declares, or say how to run the script so it is there."""
    try:
        return importlib.import_module(module)
    except ImportError as error:
        raise LibraryError(
            f"this command needs {distribution or module}, which `uv run` installs from the script's own "
            f"block — run it as `uv run {Path(__file__).resolve()} …` rather than with python3"
        ) from error


FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/feed+json", "application/xml")
FEED_GUESSES = ("feed", "feed.xml", "rss", "rss.xml", "atom.xml", "index.xml", "feeds/posts/default")
SITEMAP_GUESSES = ("sitemap.xml", "sitemap_index.xml", "wp-sitemap.xml")
SITEMAP_LIMIT = 50  # sitemap files read, an index's children included
FEED_PAGES = 100  # feed pages followed when no sitemap lists the posts
_SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
# A sitemap lists every page; these are the ones that are never a post.
_NOT_A_POST = re.compile(r"/(tags?|categor(y|ies)|authors?|page|feed|wp-content|comments)/", re.IGNORECASE)
# Within a sitemap index, the child sitemaps of posts, where a site splits them out (WordPress core,
# Yoast, Rank Math, Hugo's per-section ones).
_POST_SITEMAP = re.compile(r"posts?[-_.]|[-_]post[-_]|/posts?/", re.IGNORECASE)


class _FeedLinks(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.feeds: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        rel = (found.get("rel") or "").lower().split()
        if tag == "link" and "alternate" in rel and (found.get("type") or "").lower() in FEED_TYPES:
            self.feeds.append(found.get("href") or "")


def _web_url(url: str) -> bool:
    """An absolute http(s) URL. A robots.txt has been seen declaring `Sitemap: {{ … }}`, a template
    nobody filled in (danluu.com, 2026-12-10), and urllib raises on it rather than answering."""
    return urllib.parse.urlsplit(url).scheme in ("http", "https")


def _get(fetch: PageFetcher, url: str) -> Fetched | None:
    """A 2xx answer, or None for anything else — discovery tries guesses, and a miss is normal."""
    if not _web_url(url):
        return None
    try:
        got = fetch_page(fetch, url)
    except (OSError, ValueError, LibraryError):
        return None
    return got if 200 <= got.status < 300 and got.body else None


@dataclass(frozen=True)
class FeedPage:
    links: list[str]
    next_url: str | None  # RFC 5005 paging, or WordPress's `?paged=`


def _feed_page(fetch: PageFetcher, url: str, page: int = 1) -> FeedPage | None:
    """The entry links of the feed at `url`, and where its next page is, or None when it is not a feed."""
    got = _get(fetch, url)
    if got is None:
        return None
    parsed = third_party("feedparser").parse(got.body)
    links = [urllib.parse.urljoin(got.url or url, str(e.get("link") or "")) for e in parsed.entries if e.get("link")]
    if not links:
        return None
    feed = parsed.get("feed", {})
    next_url = next((str(link.get("href")) for link in feed.get("links", []) if link.get("rel") == "next"), None)
    if next_url is None and "wordpress" in str(feed.get("generator", "")).lower():
        parts = urllib.parse.urlsplit(url)
        query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if k != "paged"] + [("paged", str(page + 1))]
        next_url = urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))
    return FeedPage(links, next_url)


def _feed_archive(fetch: PageFetcher, first: FeedPage, notes: list[str]) -> list[str]:
    """Every page of a paged feed: the way to a blog's old posts when it has no sitemap."""
    links, page, current = list(first.links), 1, first
    while current.next_url and page < FEED_PAGES:
        page += 1
        following = _feed_page(fetch, current.next_url, page)
        if following is None or not set(following.links) - set(links):
            return links
        links.extend(link for link in following.links if link not in links)
        current = following
    if current.next_url:
        notes.append(f"stopped after {FEED_PAGES} feed pages")
    return links


def _sitemap_urls(fetch: PageFetcher, start: list[str], notes: list[str]) -> list[str]:
    """Every `<loc>` of the sitemaps reachable from `start`, an index followed, capped. From an
    index that splits posts out, only the posts' sitemaps are read."""
    queue, seen, pages = list(start), set[str](), list[str]()
    while queue and len(seen) < SITEMAP_LIMIT:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        got = _get(fetch, url)
        if got is None:
            continue
        try:
            body = gzip.decompress(got.body) if got.body[:2] == GZIP_MAGIC else got.body  # a sitemap.xml.gz
            root = ElementTree.fromstring(body)
        except (ElementTree.ParseError, OSError, EOFError):
            continue
        locs = [loc for node in root.iter(f"{_SITEMAP_NS}loc") if _web_url(loc := (node.text or "").strip())]
        if root.tag == f"{_SITEMAP_NS}sitemapindex":
            posts = [loc for loc in locs if _POST_SITEMAP.search(urllib.parse.urlsplit(loc).path)]
            queue.extend(posts or locs)
        else:
            pages.extend(locs)
    if queue:
        notes.append(f"stopped after {SITEMAP_LIMIT} sitemap files; {len(queue)} more not read")
    return pages


def _shared_prefix(urls: list[str]) -> str:
    """The longest path prefix, ending at a `/`, that every URL shares — `/` when they share none."""
    folders = [urllib.parse.urlsplit(url).path.split("/")[:-1] for url in urls]
    shared: list[str] = []
    for parts in zip(*folders, strict=False):
        if len(set(parts)) != 1:
            break
        shared.append(parts[0])
    return "/".join(shared) + "/" if shared else "/"


def _find_feed(fetch: PageFetcher, home: Fetched | None, base: str) -> tuple[str | None, FeedPage | None]:
    parser = _FeedLinks()
    if home is not None:
        parser.feed(home.text)
    folder = base if base.endswith("/") else base + "/"
    candidates = [urllib.parse.urljoin(base, href) for href in parser.feeds if href]
    candidates += [urllib.parse.urljoin(folder, guess) for guess in FEED_GUESSES]
    for candidate in dict.fromkeys(candidates):
        found = _feed_page(fetch, candidate)
        if found:
            return candidate, found
    return None, None


def _sitemap_starts(fetch: PageFetcher, base: str) -> list[str]:
    """robots.txt's `Sitemap:` lines, then the usual names at the site's root and in its folder — a
    blog installed under `/blog/` keeps its sitemap there (gridsagegames.com, 2026-12-10)."""
    parts = urllib.parse.urlsplit(base)
    origin = f"{parts.scheme}://{parts.netloc}/"
    robots = _get(fetch, origin + "robots.txt")
    declared = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", robots.text) if robots else []
    folder = origin + parts.path.strip("/") + "/" if parts.path.strip("/") else origin
    guesses = [folder + guess for guess in SITEMAP_GUESSES] + [origin + guess for guess in SITEMAP_GUESSES]
    return list(dict.fromkeys(url for url in [*declared, *guesses] if _web_url(url)))


def discover_posts(fetch: PageFetcher, site: str, prefix: str | None) -> dict[str, Any]:
    """The posts a site lists, from its feed and its sitemap, under `prefix` or the feed's own."""
    notes: list[str] = []
    home = _get(fetch, site)
    base = home.url if home and home.url else site
    feed_url, first = _find_feed(fetch, home, base)
    feed_posts = first.links if first else []
    chosen = prefix or (_shared_prefix(feed_posts) if len(feed_posts) > 1 else urllib.parse.urlsplit(base).path or "/")
    host = urllib.parse.urlsplit(base).netloc

    def keep(urls: list[str]) -> list[str]:
        return [
            url
            for url in dict.fromkeys(urls)
            if urllib.parse.urlsplit(url).netloc == host
            and urllib.parse.urlsplit(url).path.startswith(chosen)
            and urllib.parse.urlsplit(url).path.rstrip("/") != chosen.rstrip("/")
            and not _NOT_A_POST.search(urllib.parse.urlsplit(url).path)
        ]

    sitemap_posts = _sitemap_urls(fetch, _sitemap_starts(fetch, base), notes)
    posts = keep([*feed_posts, *sitemap_posts])
    paged = 0
    if first and first.next_url and len(posts) <= len(feed_posts):
        archive = _feed_archive(fetch, first, notes)
        paged = len(archive) - len(feed_posts)
        posts = keep([*archive, *sitemap_posts])
    if not feed_url and not sitemap_posts:
        notes.append("no feed and no sitemap found — list the posts by hand for `page --from-list`")
    return {
        "site": base,
        "feed": feed_url,
        "feed_pages_added": paged,
        "sitemap_urls": len(sitemap_posts),
        "prefix": chosen,
        "posts": posts,
        "notes": notes,
    }


def cmd_discover(args: argparse.Namespace, _runner: Runner, fetch: PageFetcher | None = None) -> dict[str, Any]:
    fetch = fetch or polite_fetcher(batch=False, tried=tried_instead(args)).get
    admit_first(fetch, args.url)
    found = discover_posts(fetch, args.url, args.prefix)
    posts = found["posts"][: args.limit] if args.limit else found["posts"]
    if args.out:
        Path(args.out).write_text("".join(post + "\n" for post in posts), encoding="utf-8", newline="\n")
    if not args.json:
        print(f"{len(posts)} post(s) under {found['prefix']} on {found['site']}")
        print(f"  feed: {found['feed'] or 'none found'}; sitemap: {found['sitemap_urls']} URL(s)")
        for note in found["notes"]:
            print(f"  {note}")
        if args.out:
            print(f"  wrote {args.out} — next: page --from-list {args.out}")
        else:
            for post in posts:
                print(post)
    return {**found, "posts": posts, "out": args.out}


# --------------------------------------------------------------------------------------------
# page --from-list: many pages, one entry each
#
# One entry per URL, never a list in one entry, so every entry's `url` stays true (the reason `page`
# takes one URL). Hosts run in parallel and each host's URLs one after another, so no site sees more
# than one request at a time from a run, and robots.txt is obeyed: a list is a batch even when a
# person wrote it.

BATCH_DIR = ".batch"  # at the store's root; `check` and `index` read only the four buckets


def read_url_list(path: Path) -> list[str]:
    """The URLs in a list file, one per line; blank lines and `#` comments skipped."""
    if not path.is_file():
        raise LibraryError(f"--from-list {path}: no such file")
    lines = (line.strip() for line in path.read_text(encoding="utf-8", errors="replace").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def cmd_page_list(
    args: argparse.Namespace, runner: Runner, fetch: PageFetcher | None = None, render: Renderer | None = None
) -> dict[str, Any]:
    """`page --from-list <file>`: each URL through `cmd_page`, hosts in parallel, a host's URLs in
    order, and the failures written where `--from-list` can read them again."""
    root = store_root(args.root)
    listed = Path(args.from_list)
    plan = _plan_list(read_url_list(listed))
    args.held_urls = held_urls(root, "pages")  # read once, not once a URL
    fetch = fetch or polite_fetcher(batch=True).get
    lock = threading.Lock()
    base_render = render or live_renderer(args.channel, args.headed)

    def one_browser_at_a_time(url: str) -> RenderedPage:
        with lock:  # one Chrome at a time, whichever host's thread asks
            return base_render(url)

    def run_host(batch: list[str]) -> list[tuple[str, str, str]]:
        return [(url, *_save_listed(root, url, args, runner, fetch, one_browser_at_a_time)) for url in batch]

    by_host: dict[str, list[str]] = {}
    outcome: dict[str, tuple[str, str]] = {}
    for url, why in plan:
        if why:
            state, _, detail = why.partition(": ")
            outcome[url] = (state, detail)
        else:
            by_host.setdefault(urllib.parse.urlsplit(clean_url(url)).netloc, []).append(url)
    workers = max(1, min(args.workers, len(by_host)))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        for results in pool.map(run_host, by_host.values()):
            outcome |= {url: (state, detail) for url, state, detail in results}
    return _report_list(root, listed, [(url, *outcome[url]) for url, _ in plan], args.json)


def _plan_list(urls: list[str]) -> list[tuple[str, str]]:
    """Each URL with why it will not be fetched ("state: detail"), or "" when it will: a repeat of
    an earlier line's page is skipped, and a second URL wanting an entry name already claimed fails
    rather than overwriting the first."""
    claimed: dict[str, str] = {}  # entry name -> the URL this run saves under it
    seen: dict[str, str] = {}  # canonical URL -> the first line naming it
    plan: list[tuple[str, str]] = []
    for url in urls:
        identity = canonical_url(url)
        try:
            name = page_entry_name(clean_url(url)) if is_web_url(url) else ""
        except LibraryError:
            name = ""
        if not name:
            plan.append((url, "failed: not a web URL with a path to name an entry by; save it alone with --name"))
        elif identity in seen:
            plan.append((url, f"skipped: the same page as {seen[identity]}"))
        elif name in claimed:
            taken = f"entry name {name} is taken by {claimed[name]}; save this one alone with --name"
            plan.append((url, f"failed: {taken}"))
        else:
            seen[identity], claimed[name] = url, url
            plan.append((url, ""))
    return plan


def _save_listed(
    root: Path, url: str, args: argparse.Namespace, runner: Runner, fetch: PageFetcher, render: Renderer
) -> tuple[str, str]:
    """One listed URL through `cmd_page`, as `(saved|skipped|failed, detail)`."""
    cleaned = clean_url(url)
    target = held_entry(root, "pages", page_entry_name(cleaned), cleaned, getattr(args, "held_urls", None))
    saved = provenance_path(target).is_file()
    if target.exists() and (saved or not _only_page_files(target)):
        if saved and args.resume:
            return "skipped", f"already saved as {target.name}"
        return "failed", f"{target.name} already exists" + (" — --resume skips saved entries" if saved else "")
    # Page files and no SOURCE.md is what an interrupted run leaves; anything else was refused above.
    # A dry run removes nothing, and it read `via`, which only a real save sets (audit, 2026-12-10).
    if not args.dry_run:
        shutil.rmtree(target, ignore_errors=True)
    one = argparse.Namespace(**{**vars(args), "url": url, "name": None, "from_list": None, "json": True})
    try:
        payload = cmd_page(one, runner, fetch=fetch, render=render)
    except (LibraryError, OSError, ValueError, http.client.HTTPException) as error:
        return "failed", str(error)
    if payload.get("dry_run"):
        return "saved", f"would save {payload['name']}"
    return "saved", f"{payload['name']} via {payload['via']}"


def _only_page_files(target: Path) -> bool:
    return target.is_dir() and all(p.name in PAGE_FILES for p in target.iterdir())


def _report_list(root: Path, listed: Path, rows: list[tuple[str, str, str]], quiet: bool) -> dict[str, Any]:
    """Print each URL's outcome in list order and write the failures as a list `--from-list` reads."""
    failed = [(url, detail) for url, state, detail in rows if state == "failed"]
    # Rerunning the failures file itself rewrites it, rather than growing a -failures-failures chain.
    failures = root / BATCH_DIR / f"{listed.stem.removesuffix('-failures')}-failures.txt"
    if failed:
        failures.parent.mkdir(exist_ok=True)
        body = "".join(f"# {' '.join(detail.split())}\n{url}\n" for url, detail in failed)
        failures.write_text(
            f"# page --from-list {listed.name}: {len(failed)} failed\n{body}", encoding="utf-8", newline="\n"
        )
    else:
        failures.unlink(missing_ok=True)
    payload: dict[str, Any] = {
        "list": str(listed),
        "pages": [{"url": u, "state": s, "detail": d} for u, s, d in rows],
        "failed": len(failed),
        "failures_file": str(failures) if failed else "",
        "exit": 1 if failed else 0,
    }
    if not quiet:
        for url, state, detail in rows:
            print(f"  {state:7} {url}  ({detail})")
        counts = {s: sum(1 for _, state, _ in rows if state == s) for s in ("saved", "skipped", "failed")}
        print(f"{len(rows)} URL(s): {counts['saved']} saved, {counts['skipped']} skipped, {counts['failed']} failed")
        if failed:
            print(f"  failures written to {failures}; rerun with --from-list {failures} --resume")
    return payload


def _page_command(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    if args.from_list:
        if args.url or args.name or args.from_file:
            raise LibraryError("--from-list takes no URL, --name or --from-file: each line is its own page")
        if args.despite_robots is not None:
            raise LibraryError("--despite-robots is for one page at a time, not a list")
        return cmd_page_list(args, runner)
    if not args.url:
        raise LibraryError("pass a URL, or --from-list <file>")
    return cmd_page(args, runner)


@dataclass(frozen=True)
class PageCopy:
    """What one route brought back, and what the provenance file must say about it.

    `html` is markup to save and read text from, `wikitext` a wiki page's own source, `text` a body
    kept verbatim as `page.txt` (an `action=raw` URL). `url` and `ref` override the recorded ones
    when the copy is not the page asked for, as a Wayback snapshot is not."""

    via: str
    html: str = ""
    wikitext: str = ""
    text: str = ""
    url: str = ""
    ref: str = ""
    note: str = ""
    extra: tuple[tuple[str, str], ...] = ()
    pdf: bytes = b""
    markdown: str = ""


PAGE_WIKI = "page.wiki"
PAGE_PDF = "page.pdf"
# What a page entry records so a later `update --pages` can ask "has it changed?" cheaply: the
# server's own validators for a conditional GET, and a hash of the text, for a server that sends
# neither or answers 200 with the same page.
ETAG_FIELD = "etag"
MODIFIED_FIELD = "last-modified"
SHA_FIELD = "sha256"
CHECKED_FIELD = "checked"
REFRESH_FIELD = "refresh"
# What was tried before a page its site closes to robots was read all the same.
ROBOTS_FIELD = "despite-robots"
CLOSED_IMAGES_FIELD = "images-closed"  # the URLs of figures robots.txt kept out
CLOSED_SUFFIX = ": closed to robots"
# How many of a page's own images sit in images/. Not `images:`, which is a clone's yes/no flag.
FIGURES_FIELD = "figures"

# PDF text through uv, as optional extras: pypdf (BSD-3) first, pdfplumber (MIT) when pypdf raises.
# Never PyMuPDF, which is AGPL. Each prints `[page N]` before a page's text, so a hit can be found
# in the PDF again; stdout is UTF-8 whatever the console's code page.
_PDF_TEXT = {
    "pypdf": (
        "import sys\nsys.stdout.reconfigure(encoding='utf-8')\nfrom pypdf import PdfReader\n"
        "for n, p in enumerate(PdfReader(sys.argv[1]).pages, 1):\n"
        "    sys.stdout.write(f'\\n[page {n}]\\n' + (p.extract_text() or '') + '\\n')\n"
    ),
    "pdfplumber": (
        "import sys\nsys.stdout.reconfigure(encoding='utf-8')\nimport pdfplumber\n"
        "with pdfplumber.open(sys.argv[1]) as pdf:\n"
        "    for n, p in enumerate(pdf.pages, 1):\n"
        "        sys.stdout.write(f'\\n[page {n}]\\n' + (p.extract_text() or '') + '\\n')\n"
    ),
}


def pdf_text(runner: Runner, path: Path) -> tuple[str, str]:
    """`(text, the library that read it)`, or `("", why not)`."""
    failures: list[str] = []
    for package, script in _PDF_TEXT.items():
        ran = runner(["uv", "run", "--no-project", "--with", package, "python", "-c", script, str(path)])
        if ran.ok and ran.out.strip():
            return ran.out.strip() + "\n", package
        failures.append(f"{package}: {(ran.err.strip() or 'no text').splitlines()[-1]}")
    return "", "; ".join(failures)


PAGE_MARKDOWN = "page.md"
# A pinned version, so what runs is a release someone chose rather than whatever npm serves today.
# Read 2026-12-09 from the registry: 0.19.13, MIT.
DEFUDDLE = "defuddle@0.19.13"
_TRAFILATURA = (
    "import sys, pathlib, trafilatura\n"
    "html = pathlib.Path(sys.argv[1]).read_text(encoding='utf-8')\n"
    "md = trafilatura.extract(html, url=sys.argv[3] or None, output_format='markdown', with_metadata=True,\n"
    "                         include_links=True, include_images=True, include_tables=True)\n"
    "pathlib.Path(sys.argv[2]).write_text(md or '', encoding='utf-8')\n"
)
EXTRACTORS = ("defuddle", "trafilatura")


def extract_markdown(runner: Runner, extractor: str, html: Path, url: str) -> str:
    """`page.md` from the **saved** `page.html` — never from the URL, so the extractor reads exactly
    the copy the entry holds and makes no request of its own. Returns why not, or ""."""
    out = html.with_name(PAGE_MARKDOWN)
    if extractor == "defuddle":
        # On Windows npx is `npx.cmd`, which a bare name passed without a shell never finds.
        argv = [shutil.which("npx") or "npx", "-y", DEFUDDLE, "parse", str(html), "--markdown", "--output", str(out)]
    else:
        argv = [
            "uv",
            "run",
            "--no-project",
            "--with",
            "trafilatura",
            "python",
            "-c",
            _TRAFILATURA,
            str(html),
            str(out),
            url,
        ]
    ran = runner(argv)
    if ran.code == 127:
        return f"{extractor} needs {'node (npx)' if extractor == 'defuddle' else 'uv'} on PATH"
    if not ran.ok or not out.is_file() or not out.read_text(encoding="utf-8", errors="replace").strip():
        out.unlink(missing_ok=True)
        return f"{extractor} produced nothing: {(ran.err.strip() or str(ran.code)).splitlines()[-1]}"
    return ""


def write_page(target: Path, copy: PageCopy, runner: Runner | None = None) -> list[str]:
    target.mkdir(parents=True)
    files: dict[str, str] = {}
    if copy.pdf:
        (target / PAGE_PDF).write_bytes(copy.pdf)
        text, reader = pdf_text(runner or LiveRunner(), target / PAGE_PDF)
        if text:
            files[PAGE_TEXT] = text
        else:
            print(f"  kept {PAGE_PDF}, but no text came out of it ({reader}); is uv on PATH?", file=sys.stderr)
        written = [PAGE_PDF]
    else:
        written = []
    if copy.html:
        paper = files.get(PAGE_TEXT, "")
        files[PAGE_HTML] = copy.html
        files[PAGE_TEXT] = page_main_text(copy.html)
        files[PAGE_FULL_TEXT] = page_text(copy.html)
        if paper:  # a paper's landing page and its PDF: one grep finds the abstract and the body
            files[PAGE_TEXT] += f"\n\n## The paper, from {PAGE_PDF}\n\n{paper}"
    if copy.wikitext:
        files[PAGE_WIKI] = copy.wikitext
        files.setdefault(PAGE_TEXT, copy.wikitext)
    if copy.markdown:
        files[PAGE_MARKDOWN] = copy.markdown
        files.setdefault(PAGE_TEXT, copy.markdown)
    if copy.text:
        files[PAGE_TEXT] = copy.text
    for file, content in files.items():
        (target / file).write_text(content, encoding="utf-8", newline="\n")
    return [*written, *files]


def _browsable(args: argparse.Namespace) -> bool:
    """Whether a browser may be the route. Never to YouTube: a browser asks it dozens of things at
    its own pace."""
    if not youtube_module().is_youtube(args.url):
        return not args.no_render
    if args.render:
        raise LibraryError(f"{args.url}: YouTube is not read in a browser — `transcript` saves a video's words")
    return False


def page_copy(
    args: argparse.Namespace,
    fetch: PageFetcher,
    attempts: list[str],
    *,
    raw: bool,
    render: Renderer | None = None,
) -> PageCopy | None:
    """The routes, in order, each recording why it gave nothing in `attempts`.

    A wiki page goes through its own API first, which answers where the HTML is refused and gives the
    wikitext and revision besides; then the page as served; then, only when that was **refused** (a
    403, 429 or 503, or a bot-check page), the page read by a real browser. A 404 is an answer about
    the page, which no browser changes."""
    if getattr(args, "from_file", None):
        return saved_copy(Path(args.from_file))
    if raw:
        got = _try_get(fetch, args.url, "direct", attempts)
        return PageCopy("direct (wikitext as served)", text=got.text) if got else None
    if args.archive:
        return archive_copy(fetch, args.url, attempts)
    browsable = _browsable(args)
    refused = True
    if not args.render:
        guess = wiki_guess(args.url)
        api = confirm_wiki_api(fetch, guess, attempts) if guess else ""
        if guess and api:
            copy = wiki_copy(fetch, api, guess, attempts)
            if copy:
                return copy
        copy, refused = direct_copy(fetch, args.url, attempts)
        if copy:
            return copy
    if refused and browsable:
        copy = render_copy(render or live_renderer(args.channel, args.headed), args.url, attempts)
        if copy:
            return with_paper(fetch, copy, args.url, attempts)
    return None if args.no_archive else with_paper(fetch, archive_copy(fetch, args.url, attempts), args.url, attempts)


def saved_copy(path: Path) -> PageCopy:
    """A page someone saved from their own browser ("Save page as", HTML only), for a site that
    refuses every automated route. Recorded as exactly that, with the file's own modification time,
    so nobody mistakes it for a fetch this library made."""
    if not path.is_file():
        raise LibraryError(f"--from-file {path}: no such file")
    body = path.read_bytes()
    saved = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    note = "saved by hand from a browser and handed to the library; not fetched by it"
    extra = (("saved", saved),)
    if body.startswith(b"%PDF"):
        return PageCopy("a file saved by hand (PDF)", pdf=body, note=note, extra=extra)
    return PageCopy("a file saved by hand", html=decode_text(decode_body(body)), note=note, extra=extra)


_ALTERNATE = re.compile(r"<link\b[^>]*>", re.IGNORECASE)


def markdown_alternate(html: str, base: str) -> str:
    """The URL a page names for its own Markdown (`<link rel="alternate" type="text/markdown">`)."""
    for tag in _ALTERNATE.findall(html[:200000]):
        lowered = tag.lower()
        if "alternate" in lowered and "text/markdown" in lowered and (href := re.search(r'href=["\']([^"\']+)', tag)):
            return urllib.parse.urljoin(base, html_unescape(href.group(1)))
    return ""


REFUSED_STATUSES = frozenset({401, 403, 429, 503})


def is_pdf(got: Fetched) -> bool:
    """By its first bytes or the type the server names."""
    return got.body.startswith(b"%PDF") or "application/pdf" in got.content_type.lower()


def direct_copy(fetch: PageFetcher, url: str, attempts: list[str]) -> tuple[PageCopy | None, bool]:
    """The page as served, or None and whether the site refused this client (as against the page
    not existing, which no other route can fix)."""
    try:
        got = fetch_page(fetch, url)
    except RobotsClosed:
        raise  # a redirect into a closed page: no browser or archive route goes round it
    except OSError as error:
        attempts.append(f"direct: {error}")
        return None, False
    challenge = not is_pdf(got) and is_challenge(got.text)
    if got.status < 400 and not challenge:
        return served_copy(fetch, got, url, attempts), False
    reason = f"HTTP {got.status}" + (", a bot-check page" if challenge else "")
    attempts.append(f"direct: {reason}")
    return None, challenge or got.status in REFUSED_STATUSES


def served_copy(fetch: PageFetcher, got: Fetched, url: str, attempts: list[str]) -> PageCopy:
    """A page the site served, as the entry keeps it, with the validators a later refresh asks
    with: `etag` and `last-modified`, recorded only when the server sent them."""
    validators = tuple(
        (k, v) for k, v in ((ETAG_FIELD, got.header("ETag")), (MODIFIED_FIELD, got.header("Last-Modified"))) if v
    )
    if is_pdf(got):
        return PageCopy("direct (PDF)", pdf=got.body, extra=validators)
    if "text/markdown" in got.content_type.lower():
        return PageCopy("direct (Markdown as served)", markdown=got.text, extra=validators)
    alternate = markdown_alternate(got.text, got.url or url)
    if alternate and (md := _try_get(fetch, alternate, "Markdown alternate", attempts)):
        return PageCopy("direct, with its Markdown alternate", html=got.text, markdown=md.text, extra=validators)
    paper = citation_pdf(got.text, got.url or url)
    if paper and (pdf := _try_get(fetch, paper, "the paper's PDF", attempts)):
        if pdf.body.startswith(b"%PDF") and len(pdf.body) <= PAPER_MAX_BYTES:
            return PageCopy(
                "direct, with its paper's PDF", html=got.text, pdf=pdf.body, extra=(*validators, ("pdf-url", paper))
            )
        attempts.append(f"the paper's PDF: not a PDF of at most {PAPER_MAX_BYTES // MB} MB ({paper})")
    return PageCopy("direct", html=got.text, extra=validators)


# A paper's landing page names its PDF for Google Scholar: arXiv, OpenReview, ACM, bioRxiv and most
# journals carry `<meta name="citation_pdf_url">` (Highwire Press tags). Asked for 2026-12-10: an
# arXiv abstract URL saved the abstract and never the paper.
_META = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
PAPER_MAX_BYTES = 50 * MB


def citation_pdf(html: str, base: str) -> str:
    """The PDF a paper's landing page names in `citation_pdf_url`, or ""."""
    for tag in _META.findall(html[:300000]):
        if re.search(r"""name\s*=\s*["']?citation_pdf_url\b""", tag, re.IGNORECASE):
            content = re.search(r"""content\s*=\s*["']([^"']+)""", tag, re.IGNORECASE)
            if content:
                return urllib.parse.urljoin(base, html_unescape(content.group(1)))
    return ""


@dataclass(frozen=True)
class RenderedPage:
    html: str
    url: str
    browser: str


class RenderFailed(Exception):
    """The browser route could not run or could not get past the page; the message says which."""


class Renderer(Protocol):
    def __call__(self, url: str) -> RenderedPage: ...


@functools.cache
def browser_module() -> Any:
    """`browser_download.py`, the sibling script that owns every Playwright call, loaded by path:
    it imports Playwright only when a browser actually opens, so loading it costs nothing."""
    path = Path(__file__).with_name("browser_download.py")
    spec = importlib.util.spec_from_file_location("research_library_browser", path)
    if spec is None or spec.loader is None:  # pragma: no cover — the file ships beside this one
        raise LibraryError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their module by name while the class is built
    spec.loader.exec_module(module)
    return module


def is_challenge(html: str) -> bool:
    return bool(browser_module().is_challenge(html))


def live_renderer(channel: str | None, headed: bool) -> Renderer:
    def run(url: str) -> RenderedPage:
        browser = browser_module()
        chosen = channel if channel is not None else browser.RENDER_CHANNEL
        try:
            got = within_time(lambda _: browser.render(url, channel=chosen, headed=headed), url, RENDER_LIMIT)
        except TooSlow as error:
            raise LibraryError(str(error)) from error
        except browser.DownloadError as error:
            message = str(error)
            if "needs Playwright" in message:
                message = (
                    "Playwright is not importable here; rerun as "
                    f"`uv run --with playwright {Path(__file__).resolve()} page <url>` with Chrome installed "
                    "(or `--channel ''` after `python -m playwright install chromium`)"
                )
            raise RenderFailed(message) from error
        return RenderedPage(got.html, got.url, got.browser)

    return run


WAYBACK_AVAILABLE = "https://archive.org/wayback/available?"
WAYBACK_CDX = "https://web.archive.org/cdx/search/cdx?"
WAYBACK = "https://web.archive.org/web/"
WAYBACK_VIA = "Wayback Machine snapshot"


def wayback_snapshot(fetch: PageFetcher, url: str, attempts: list[str]) -> tuple[str, str] | None:
    """`(timestamp, original URL)` of the newest snapshot that answered 200: the availability API
    first, then CDX, which still finds one when the availability API says nothing (it often does
    for a URL captured only under a slightly different spelling)."""
    got = _try_get(fetch, WAYBACK_AVAILABLE + urllib.parse.urlencode({"url": url}), "archive availability", attempts)
    if got:
        try:
            closest = json.loads(got.text).get("archived_snapshots", {}).get("closest") or {}
        except (ValueError, AttributeError):
            closest = {}
        if closest.get("available") and str(closest.get("status", "200")) == "200" and closest.get("timestamp"):
            original = re.sub(r"^https?://web\.archive\.org/web/\d+/", "", str(closest.get("url", ""))) or url
            return str(closest["timestamp"]), original
    query = urllib.parse.urlencode({"url": url, "output": "json", "filter": "statuscode:200", "limit": "-1"})
    got = _try_get(fetch, WAYBACK_CDX + query, "archive CDX", attempts)
    if got:
        try:
            rows = json.loads(got.text) if got.text.strip() else []
        except ValueError:
            rows = []
        if len(rows) > 1 and len(rows[-1]) > 2:
            return str(rows[-1][1]), str(rows[-1][2])
    return None


def archive_copy(fetch: PageFetcher, url: str, attempts: list[str]) -> PageCopy | None:
    """The newest Wayback Machine snapshot, its original HTML (`id_`, no toolbar or rewritten
    links), recorded as what it is: `url` is the snapshot, `ref` its timestamp, and the note names
    the live URL and the capture date, so nobody reads it as today's page."""
    found = wayback_snapshot(fetch, url, attempts)
    if found is None:
        attempts.append("archive: no snapshot in the Wayback Machine")
        return None
    stamp, original = found
    got = _try_get(fetch, f"{WAYBACK}{stamp}id_/{original}", "archive snapshot", attempts)
    if got is None:
        return None
    try:
        when = datetime.strptime(stamp[:14].ljust(14, "0"), "%Y%m%d%H%M%S").replace(tzinfo=UTC)
        captured = when.isoformat(timespec="seconds").replace("+00:00", "Z")
    except ValueError:
        captured = stamp
    # A PDF's bytes read as markup are damaged beyond re-reading, and save as if they were the page.
    pdf = got.body if is_pdf(got) else b""
    return PageCopy(
        f"{WAYBACK_VIA} {stamp}" + (" (PDF)" if pdf else ""),
        html="" if pdf else got.text,
        pdf=pdf,
        url=f"{WAYBACK}{stamp}/{original}",
        ref=stamp,
        note=f"an archived copy of {url} captured {captured}, not the live page; the live page refused or was gone",
        extra=(("original-url", url), ("captured", captured)),
    )


def with_paper(fetch: PageFetcher, copy: PageCopy | None, url: str, attempts: list[str]) -> PageCopy | None:
    """A landing page read through the browser or the Wayback Machine, with its paper's PDF when it
    names one: asked directly, then from the Wayback Machine. A site that refuses its landing page to
    this client often serves the PDF (openreview.net, 2026-12-10), and an archive keeps PDFs too."""
    if copy is None or not copy.html or copy.pdf:
        return copy
    paper = citation_pdf(copy.html, url)
    if not paper:
        return copy
    got = _try_get(fetch, paper, "the paper's PDF", attempts)
    origin = paper
    if got is None or not got.body.startswith(b"%PDF"):
        found = wayback_snapshot(fetch, paper, attempts)
        got = (
            _try_get(fetch, f"{WAYBACK}{found[0]}id_/{found[1]}", "the paper's PDF, archived", attempts)
            if found
            else None
        )
        origin = f"{WAYBACK}{found[0]}/{found[1]}" if found else paper
    if got is None or not got.body.startswith(b"%PDF") or len(got.body) > PAPER_MAX_BYTES:
        attempts.append(f"the paper's PDF: not found as a PDF of at most {PAPER_MAX_BYTES // MB} MB ({paper})")
        return copy
    return replace(copy, pdf=got.body, extra=(*copy.extra, ("pdf-url", origin)))


def render_copy(render: Renderer, url: str, attempts: list[str]) -> PageCopy | None:
    try:
        got = render(url)
    except RenderFailed as error:
        attempts.append(f"browser render: {error}")
        return None
    moved = (("final-url", got.url),) if got.url and got.url != url else ()
    return PageCopy(
        f"browser render ({got.browser})",
        html=got.html,
        note="read through a real browser after the site refused a direct fetch; the DOM after its scripts ran",
        extra=(("rendered-by", got.browser), *moved),
    )


def _try_get(fetch: PageFetcher, url: str, label: str, attempts: list[str]) -> Fetched | None:
    """A 2xx answer, or None with the reason recorded under `label`."""
    try:
        got = fetch_page(fetch, url)
    except OSError as error:
        attempts.append(f"{label}: {error}")
        return None
    if got.status >= 400:
        attempts.append(f"{label}: HTTP {got.status}")
        return None
    return got


# --------------------------------------------------------------------------------------------
# MediaWiki: a wiki page through the wiki's own API
#
# Measured 2026-12-09: Fandom answered `/wiki/Guts` with a 403 Cloudflare challenge and the same
# page through `api.php?action=parse` with a 200, and wiki.gg, UESP and PCGamingWiki the same way.
# The API also hands over the wikitext and the revision, which no scrape of the HTML can.

# Hosts known to run MediaWiki, and where each keeps `api.php` below the path before `/wiki/` —
# Fandom's language wikis are `/<lang>/wiki/...` with `/<lang>/api.php`. Read from each site's own
# siteinfo `scriptpath` on 2026-12-09. Any other `/wiki/<Title>` URL is asked (`confirm_wiki_api`).
MEDIAWIKI_HOSTS: tuple[tuple[str, str], ...] = (
    ("fandom.com", "/api.php"),
    ("wiki.gg", "/api.php"),
    ("wikipedia.org", "/w/api.php"),
    ("uesp.net", "/w/api.php"),
    ("pcgamingwiki.com", "/w/api.php"),
)
_WIKI_PATH = re.compile(r"^(?P<prefix>.*?)/wiki/(?P<title>.+)$")


@dataclass(frozen=True)
class WikiGuess:
    title: str
    apis: tuple[str, ...]
    known: bool
    article_base: str = ""  # `<origin><prefix>/wiki/`, for the canonical link; "" for index.php URLs


def wiki_guess(url: str) -> WikiGuess | None:
    """Where this URL's wiki would keep its API, if it is a wiki page at all: a `/wiki/<Title>` path,
    or `index.php?title=<Title>`."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    origin = f"{parts.scheme}://{parts.netloc}"
    known = [path for domain, path in MEDIAWIKI_HOSTS if host == domain or host.endswith("." + domain)]
    query_title = urllib.parse.parse_qs(parts.query).get("title", [""])[0]
    if query_title and parts.path.endswith("index.php"):
        return WikiGuess(query_title, (origin + parts.path.removesuffix("index.php") + "api.php",), bool(known))
    matched = _WIKI_PATH.match(parts.path)
    if not matched or not host:
        return None
    prefix = matched.group("prefix")
    apis = tuple(origin + prefix + path for path in (known or ["/w/api.php", "/api.php"]))
    title = urllib.parse.unquote(matched.group("title"))
    return WikiGuess(title, apis, bool(known), origin + prefix + "/wiki/")


def confirm_wiki_api(fetch: PageFetcher, guess: WikiGuess, attempts: list[str]) -> str:
    """The API to use: a known host's without asking, else the first candidate whose siteinfo says
    MediaWiki — one small JSON request each, so a `/wiki/` path on a site that is no wiki (a GitHub
    wiki) costs two quick 404s and nothing else."""
    if guess.known:
        return guess.apis[0]
    for api in guess.apis:
        try:
            got = fetch_page(fetch, api + "?action=query&meta=siteinfo&format=json")
            general = json.loads(got.text)["query"]["general"] if got.status == 200 else {}
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if str(general.get("generator", "")).startswith("MediaWiki"):
            return api
    return ""


def wiki_copy(fetch: PageFetcher, api: str, guess: WikiGuess, attempts: list[str]) -> PageCopy | None:
    """`action=parse` for the rendered HTML, the wikitext and the revision; `action=raw` for the
    wikitext alone when the parse API will not answer."""
    query = urllib.parse.urlencode(
        {
            "action": "parse",
            "page": guess.title,
            "redirects": "1",
            "prop": "text|wikitext|displaytitle|revid",
            "format": "json",
            "formatversion": "2",
        }
    )
    got = _try_get(fetch, f"{api}?{query}", "MediaWiki parse API", attempts)
    parsed: dict[str, Any] = {}
    if got:
        try:
            answer = json.loads(got.text)
            parsed = answer.get("parse") or {}
            if not parsed:
                error = answer.get("error") or {}
                attempts.append(f"MediaWiki parse API: {error.get('code', 'no parse in the answer')}")
        except ValueError:
            attempts.append("MediaWiki parse API: the answer was not JSON")
    if parsed.get("text"):
        title = str(parsed.get("title") or guess.title)
        heading = str(parsed.get("displaytitle") or html_escape(title))
        canonical = guess.article_base + urllib.parse.quote(title.replace(" ", "_")) if guess.article_base else ""
        link = f'<link rel="canonical" href="{html_escape(canonical)}">' if canonical else ""
        document = (
            f'<!DOCTYPE html>\n<html><head><meta charset="utf-8"><title>{html_escape(title)}</title>{link}</head>\n'
            f"<body><h1>{heading}</h1>\n{parsed['text']}\n</body></html>\n"
        )
        revision = str(parsed.get("revid") or "")
        return PageCopy(
            f"MediaWiki parse API ({api})",
            html=document,
            wikitext=str(parsed.get("wikitext") or ""),
            extra=(("title", title), ("revision", revision)),
        )
    index = api.removesuffix("api.php") + "index.php"
    raw = _try_get(
        fetch,
        f"{index}?{urllib.parse.urlencode({'title': guess.title, 'action': 'raw'})}",
        "MediaWiki action=raw",
        attempts,
    )
    if raw is None:
        return None
    return PageCopy(f"MediaWiki action=raw ({index})", wikitext=raw.text, extra=(("title", guess.title),))


# --------------------------------------------------------------------------------------------
# refreshing pages: a conditional GET, and the old text kept when the page really changed
#
# A page is a snapshot of something that moves. Re-fetching every page on every refresh costs the
# site a full answer for what is usually the same page, so a refresh asks with the validators the
# server sent last time (`If-None-Match`, `If-Modified-Since`) and a 304 costs both sides nothing.
# A server that sends neither is still compared by the hash of `page.txt`, so an unchanged page
# never becomes a new version. A changed one keeps its old text beside the new as `page-<date>.txt`.

PAGE_FILES = (PAGE_HTML, PAGE_TEXT, PAGE_FULL_TEXT, PAGE_WIKI, PAGE_PDF, PAGE_MARKDOWN, PAGE_IMAGES)


def page_sha(entry: Path) -> str:
    """The sha256 of the entry's `page.txt`, or "" when it has none."""
    path = entry / PAGE_TEXT
    return _sha256(path) if path.is_file() else ""


def never_refreshed(entry: Path, fields: dict[str, str]) -> str:
    """Why this entry is never refreshed from the live site, or "" when it can be."""
    if fields.get("original-url") or fields.get("captured"):
        return "a Wayback Machine snapshot: an archived copy is never refreshed from the live site"
    if fields.get("saved"):
        return "saved by hand from a browser: the library never fetched it, so it never refreshes it"
    if fields.get("query"):
        return "an `api` answer: ask again with `api` under a new name to compare"
    if fields.get("captions"):
        return "a transcript: captions are fetched again with `transcript`"
    if fields.get("rendered-by"):
        return "read through a browser after the site refused a direct fetch; save it again with `page --render`"
    if fields.get("kind") != "site-mirror" or not (entry / PAGE_TEXT).is_file():
        return "not a page saved by `page` (no page.txt, or another kind)"
    if not is_web_url(fields.get("url", "")):
        return "its url is not a web URL"
    return ""


def page_age(fields: dict[str, str], on: str) -> int | None:
    """Days since the entry was last fetched or checked, or None when neither date reads."""
    last = fields.get(CHECKED_FIELD) or fields.get("fetched") or ""
    try:
        then = datetime.strptime(last[:10], "%Y-%m-%d").replace(tzinfo=UTC).date()
        now = datetime.strptime(on, "%Y-%m-%d").replace(tzinfo=UTC).date()
    except ValueError:
        return None
    return (now - then).days


def is_due(fields: dict[str, str], default_days: int, on: str) -> bool:
    """Due when its own `refresh:` cadence, else `default_days`, has passed since it was last looked
    at. An unreadable date is due: asking once settles it."""
    age = page_age(fields, on)
    cadence = fields.get(REFRESH_FIELD, "")
    days = int(cadence) if cadence.isdigit() else default_days
    return age is None or age >= days


def _keep_old_text(entry: Path, fields: dict[str, str]) -> str:
    """Rename the current `page.txt` to `page-<the date it was fetched>.txt`; returns that name."""
    stamp = (fields.get("fetched") or today())[:10]
    name, n = f"page-{stamp}.txt", 1
    while (entry / name).exists():
        n += 1
        name = f"page-{stamp}-{n}.txt"
    (entry / PAGE_TEXT).rename(entry / name)
    return name


def _refetch(entry: Path, fields: dict[str, str], fetch: Any, attempts: list[str]) -> tuple[PageCopy | None, str]:
    """The page again, or None and why: "unchanged: ..." when the server or the wiki said so, else
    the failure."""
    url = fields["url"]
    guess = wiki_guess(url) if fields.get("revision") else None
    if guess:
        api = confirm_wiki_api(fetch, guess, attempts)
        copy = wiki_copy(fetch, api, guess, attempts) if api else None
        if copy is None:
            return None, "; ".join(attempts) or "the wiki's API did not answer"
        if dict(copy.extra).get("revision") == fields["revision"]:
            return None, f"unchanged: revision {fields['revision']}"
        return copy, ""
    conditional = {
        name: fields[field]
        for name, field in (("If-None-Match", ETAG_FIELD), ("If-Modified-Since", MODIFIED_FIELD))
        if fields.get(field)
    }
    try:
        got = fetch_conditional(fetch, url, conditional)
    except (OSError, YouTubeStopped) as error:
        return None, str(error)
    if got.status == 304:
        return None, "unchanged: 304 Not Modified"
    is_pdf = got.body.startswith(b"%PDF")
    if got.status >= 400 or (not is_pdf and is_challenge(got.text)):
        return None, f"HTTP {got.status}" + ("" if got.status >= 400 else ", a bot-check page")
    return served_copy(lambda url: fetch(url, {}), got, url, attempts), ""


def refresh_page(root: Path, entry: Path, fetch: Any, runner: Runner, *, dry_run: bool = False) -> dict[str, Any]:
    """One page entry asked again. Unchanged: only `checked:` moves. Changed: the old `page.txt`
    becomes `page-<date>.txt`, the page's files are replaced, and the record says what it is now."""
    record: dict[str, Any] = {"entry": entry.relative_to(root).as_posix()}
    fields = parse_provenance(provenance_path(entry).read_text(encoding="utf-8", errors="replace"))
    if why := never_refreshed(entry, fields):
        return record | {"skipped": True, "action": why}
    if dry_run:
        return record | {"action": f"would ask {fields['url']}", "dry_run": True}
    attempts: list[str] = []
    copy, why = _refetch(entry, fields, fetch, attempts)
    if copy is None:
        if why.startswith("unchanged"):
            set_provenance_field(entry, CHECKED_FIELD, today())
            return record | {"action": why}
        return record | {"error": f"{why} — the entry is kept as it was"}
    work = entry.parent / f".{entry.name}.refresh"
    shutil.rmtree(work, ignore_errors=True)
    try:
        write_page(work, copy, runner)
        new_sha = page_sha(work)
        if new_sha and new_sha == (fields.get(SHA_FIELD) or page_sha(entry)):
            # The server's new validators, and a wiki's new revision, still describe the same text.
            same = (ETAG_FIELD, MODIFIED_FIELD, *(("revision",) if fields.get("revision") else ()))
            _set_fields(entry, dict(copy.extra), same)
            set_provenance_field(entry, CHECKED_FIELD, today())
            return record | {"action": "unchanged: the same text"}
        kept = _keep_old_text(entry, fields)
        had_figures = (entry / PAGE_IMAGES).is_dir()
        _clear_page_files(entry)
        for path in work.iterdir():
            path.replace(entry / path.name)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    # The new page's own figures, only where the entry kept figures before: a page saved with
    # `--no-images`, or before images were kept, stays text-only rather than gaining them in a sweep.
    figures = 0
    if had_figures and copy.html:
        figures, left_out = save_images(entry, copy.html, copy.url or fields["url"], fetch)
        attempts.extend(f"image left out: {line}" for line in left_out)
        copy = replace(copy, extra=(*copy.extra, (CLOSED_IMAGES_FIELD, closed_images(left_out))))
    extractor = fields.get("extracted-by", "")
    if extractor in EXTRACTORS:
        # page.md was the old page's; extracted again from the new one, or the record stops claiming it.
        problem = (
            extract_markdown(runner, extractor, entry / PAGE_HTML, fields["url"])
            if (entry / PAGE_HTML).is_file()
            else "no page.html"
        )
        if problem:
            attempts.append(f"extract: {problem}")
            extractor = ""
    values = dict(copy.extra) | {
        "fetched": today(),
        "ref": copy.ref or today(),
        SHA_FIELD: new_sha,
        CHECKED_FIELD: today(),
        "extracted-by": extractor,
        FIGURES_FIELD: str(figures) if figures else "",
    }
    keys = (
        *(ETAG_FIELD, MODIFIED_FIELD, "revision", "title", "fetched", "ref", SHA_FIELD, CHECKED_FIELD, "extracted-by"),
        *(FIGURES_FIELD, CLOSED_IMAGES_FIELD, "pdf-url"),
    )
    _set_fields(entry, values, keys)
    return record | {"action": f"changed: the old text kept as {kept}", "attempts": attempts}


def _clear_page_files(entry: Path) -> None:
    """Remove a page's own files before the new copy moves in. `images/` is a directory: unlinked
    like the files, a changed page with figures crashed its own refresh (found 2026-12-10)."""
    for name in PAGE_FILES:
        old = entry / name
        if old.is_dir():
            shutil.rmtree(old)
        else:
            old.unlink(missing_ok=True)


def _set_fields(entry: Path, values: dict[str, str], keys: Sequence[str]) -> None:
    """Each key set to its new value, or dropped when the new answer has none (a server that
    stopped sending an ETag must not leave the old one to be asked with)."""
    for key in keys:
        if values.get(key):
            set_provenance_field(entry, key, values[key])
        else:
            drop_provenance_field(entry, key)


def page_entries(root: Path) -> list[Path]:
    return [e for e in iter_entries(root) if e.parent.name == "pages" and e.is_dir()]


def due_pages(root: Path, default_days: int) -> list[dict[str, Any]]:
    """Refreshable page entries past their cadence, oldest first. Snapshots and hand-saved pages are
    never due: nothing about the live site changes them."""
    rows: list[dict[str, Any]] = []
    on = today()
    for entry in page_entries(root):
        fields = _fields(entry)
        if never_refreshed(entry, fields) or not is_due(fields, default_days, on):
            continue
        cadence = fields.get(REFRESH_FIELD, "")
        rows.append(
            {
                "entry": entry.relative_to(root).as_posix(),
                "age": page_age(fields, on),
                "cadence": f"{cadence} days (its own)" if cadence.isdigit() else f"{default_days} days",
            }
        )
    return sorted(rows, key=lambda r: -(r["age"] or 0))


def cmd_update_pages(args: argparse.Namespace, runner: Runner, fetch: Any = None) -> dict[str, Any]:
    """`update --pages`: every page entry (or the named ones, or with `--stale` only those due)
    asked again, conditionally."""
    root = store_root(args.root)
    chosen = [root / "pages" / name for name in args.entry] if args.entry else page_entries(root)
    for entry in chosen:
        if not provenance_path(entry).is_file():
            raise LibraryError(f"{entry} is not a page entry with a {PROVENANCE}")
    if args.stale is not None:
        chosen = [e for e in chosen if is_due(_fields(e), args.stale, today())]
    # One entry named by a person is that person's request, as `page` is; a sweep is a crawl.
    one = len(args.entry) == 1
    tried = tried_instead(args)
    if tried and not one:
        raise LibraryError("--despite-robots is for one page at a time: name one entry")
    fetch = fetch or polite_fetcher(batch=not one, autonomous=not one, tried=tried).get
    results = [refresh_page(root, entry, fetch, runner, dry_run=args.dry_run) for entry in chosen]
    if (field := despite_record(fetch)) != ("", ""):
        for entry in chosen:
            set_provenance_field(entry, *field)
    payload = {"root": str(root), "updated": results}
    if not args.json:
        for record in results:
            state = "SKIPPED" if record.get("skipped") else "FAILED " if record.get("error") else "ok     "
            print(f"  {state} {record['entry']}: {record.get('error') or record['action']}")
        print(f"{len(results)} page(s), {sum(1 for r in results if r.get('action', '').startswith('changed'))} changed")
    return payload


def _fields(entry: Path) -> dict[str, str]:
    path = provenance_path(entry)
    return parse_provenance(path.read_text(encoding="utf-8", errors="replace")) if path.is_file() else {}


# --------------------------------------------------------------------------------------------
# canonical URLs: one identity per page, however it was spelled


# Query parameters that say how someone arrived, never which page: campaign tags and click ids.
_TRACKING = re.compile(r"^(utm_\w+|fbclid|gclid|gclsrc|dclid|msclkid|mc_cid|mc_eid)$", re.IGNORECASE)
# Wikimedia's mobile hosts serve the same article as the desktop host.
_MOBILE_WIKI = re.compile(
    r"^(?P<lang>[a-z0-9-]+)\.m\.(?P<site>wikipedia|wiktionary|wikibooks|wikiquote|wikisource|wikivoyage|"
    r"wikinews|wikiversity|wikimedia|wikidata)\.org$"
)
# What may sit beside `title=` and still mean "the article": reading it, raw or rendered.
_WIKI_READ_ACTIONS = frozenset({"raw", "view", "render"})


def clean_url(url: str) -> str:
    """The URL worth fetching and recording: the fragment and tracking parameters dropped, the host
    lowercased with its default port gone, and a Wikimedia mobile host read as its desktop host. It
    still names the same resource as the URL given, so it is what `page` asks for and records."""
    parts = urllib.parse.urlsplit(url.strip())
    scheme, host = parts.scheme.lower(), (parts.hostname or "").lower()
    if mobile := _MOBILE_WIKI.match(host):
        host = f"{mobile['lang']}.{mobile['site']}.org"
    if ":" in host:
        host = f"[{host}]"  # `hostname` strips an IPv6 literal's brackets; the netloc needs them back
    port = f":{parts.port}" if parts.port and (scheme, parts.port) not in (("http", 80), ("https", 443)) else ""
    # Filtered as text, never re-encoded: a server may care about `?flag` against `?flag=`, or `/`
    # against `%2F`, and the cleaned URL must still be the one it answers.
    query = "&".join(p for p in parts.query.split("&") if p and not _TRACKING.match(p.split("=", 1)[0]))
    return urllib.parse.urlunsplit((scheme, host + port, parts.path or "/", query, ""))


def canonical_url(url: str) -> str:
    """The URL's identity, for finding two spellings of one page: `clean_url`, a lone root slash
    dropped, and a MediaWiki page read through `index.php?title=X` (raw or rendered) written as its
    `/wiki/X` article, so a wiki page saved both ways is one page. Not a URL to fetch."""
    cleaned = clean_url(url)
    parts = urllib.parse.urlsplit(cleaned)
    query = urllib.parse.parse_qs(parts.query, keep_blank_values=True)
    title = query.get("title", [""])[0]
    reading = set(query) <= {"title", "action"} and set(query.get("action", ["view"])) <= _WIKI_READ_ACTIONS
    if title and reading and parts.path.endswith("index.php"):
        base = parts.path.removesuffix("index.php").removesuffix("w/")
        return f"{parts.scheme}://{parts.netloc}{base}wiki/{_wiki_title(title)}"
    if (match := _WIKI_PATH.match(parts.path)) and not parts.query:
        return (
            f"{parts.scheme}://{parts.netloc}{match['prefix']}/wiki/{_wiki_title(urllib.parse.unquote(match['title']))}"
        )
    path = parts.path if parts.path != "/" else ""
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def _wiki_title(title: str) -> str:
    return urllib.parse.quote(title.replace(" ", "_"), safe="/:()_,!'*-.~@$;=&+")


def _empty_page(entry: Path) -> bool:
    text = entry / PAGE_TEXT
    return entry.is_dir() and text.is_file() and not text.read_bytes().strip()


def duplicates(root: Path) -> dict[str, list[str]]:
    """Entries that are copies of one another, as findings keyed by entry path: the same canonical
    URL (what the entry stands for, so a snapshot by its `original-url`), or a byte-identical
    `page.txt`. A Wayback snapshot beside a live copy of the same page is two captures on purpose,
    so only identical text pairs it with one."""
    by_url: dict[str, list[tuple[str, bool]]] = {}
    by_text: dict[str, list[str]] = {}
    findings_empty = [e.relative_to(root).as_posix() for e in iter_entries(root) if _empty_page(e)]
    for entry in iter_entries(root):
        fields, path = _fields(entry), entry.relative_to(root).as_posix()
        identity = fields.get("original-url") or fields.get("url") or ""
        if is_web_url(identity):
            by_url.setdefault(canonical_url(identity), []).append((path, bool(fields.get("original-url"))))
        # An empty extraction is not a copy of another empty extraction: two pages whose text came
        # out blank were reported as each other's duplicate (sha256 of "\n", 2026-12-10), which
        # hid the real fault, that neither holds any text. That is its own finding.
        if entry.is_dir() and not _empty_page(entry) and (sha := page_sha(entry)):
            by_text.setdefault(sha, []).append(path)
    findings: dict[str, list[str]] = {
        path: [
            f"{PAGE_TEXT} is empty — the extraction found no text; `update --pages {path.split('/', 1)[1]}` "
            "asks the page again, and a JS-only page needs `page --from-file` with a browser-saved copy"
        ]
        for path in findings_empty
    }
    for url, holders in by_url.items():
        for path, snapshot in holders:
            others = [p for p, other_snapshot in holders if p != path and other_snapshot == snapshot]
            if others:
                findings.setdefault(path, []).append(f"the same page as {', '.join(others)} ({url})")
    for sha, paths in by_text.items():
        for path in paths:
            if others := [p for p in paths if p != path]:
                findings.setdefault(path, []).append(f"the same page.txt as {', '.join(others)} (sha256 {sha[:12]}...)")
    return findings


def entry_urls(fields: dict[str, str]) -> list[str]:
    """Every URL an entry is the copy of: the one fetched, the live page a snapshot stands for, and
    where a redirect or a render ended up."""
    return [fields[key] for key in ("url", "original-url", "final-url") if fields.get(key)]


# --------------------------------------------------------------------------------------------
# cite-check: whether the links in a piece of writing lead anywhere
#
# A research note or a plan cites URLs, and a model writing one can produce a plausible URL that
# never existed. Each cited URL is either already in the library, live, dead but archived (it existed
# once), or dead and never archived, which for a URL nobody can find a trace of is the mark of one
# that was invented.

_CITED = re.compile(r"""https?://[^\s<>"'`\[\]{}|\\^]+""")
_EXAMPLE_HOSTS = re.compile(r"(^|\.)(example\.(com|org|net)|example|test|invalid|localhost)$|^127\.|^localhost$")
CITE_CLASSES = ("library", "live", "refused", "archived", "dead", "invented", "disallowed", "example")


def cited_urls(text: str) -> list[str]:
    """Every http(s) URL in Markdown or plain text, once each, in order, with the punctuation and
    the closing bracket a sentence or a Markdown link wraps around it taken off."""
    found: list[str] = []
    for match in _CITED.finditer(text):
        url = match.group(0).rstrip(".,;:!?*_~'")
        while url.endswith(")") and url.count("(") < url.count(")"):
            url = url[:-1].rstrip(".,;:!?*_~'")
        if url not in found:
            found.append(url)
    return found


def library_copy(root: Path, url: str) -> str:
    """The entry holding this URL, as a path from the store's root, or "". A repo clone holds every
    URL below its own (`.../blob/main/x.py`)."""
    wanted = canonical_url(url)
    for entry in iter_entries(root):
        fields = _fields(entry)
        for known in map(canonical_url, entry_urls(fields)):
            repo = fields.get("kind") == "repo-clone" and wanted.startswith(known.removesuffix(".git") + "/")
            if known == wanted or repo:
                return entry.relative_to(root).as_posix()
    return ""


def classify_citation(fetch: PageFetcher, url: str) -> tuple[str, str]:
    """`(class, detail)` for a URL not in the library: live, refused (the site answered and would
    not say), archived (dead now, captured once) or invented (dead and never captured)."""
    if _EXAMPLE_HOSTS.search((urllib.parse.urlsplit(url).hostname or "").lower()):
        return "example", "a reserved example host; not checked"
    try:
        got = fetch_page(fetch, url)
        status = f"HTTP {got.status}"
        refused = got.status in REFUSED_STATUSES or (got.status < 400 and is_challenge(got.text))
        if got.status < 400 and not refused:
            # A dead site often redirects everything to its home page; the final URL says so.
            moved = got.url and canonical_url(got.url) != canonical_url(url)
            return "live", f"{status}, redirected to {got.url}" if moved else status
    except RobotsDisallowed as error:
        return "disallowed", f"{error}; not checked"
    except YouTubeStopped as error:
        return "refused", f"not asked again: {str(error).splitlines()[0]}"
    except OSError as error:
        status, refused = f"no answer ({error})", False
    attempts: list[str] = []
    snapshot = wayback_snapshot(fetch, url, attempts)
    if refused:
        archived = f", archived {snapshot[0]}" if snapshot else ""
        return "refused", f"{status}: the site refused this client, so it cannot say{archived}"
    if snapshot:
        return "archived", f"{status} now; the Wayback Machine captured it {snapshot[0]}"
    if attempts:
        # The archive itself did not answer, so "never archived" is not known: dead, not invented.
        return "dead", f"{status}; the Wayback Machine could not be asked ({'; '.join(attempts)})"
    return "invented", f"{status} and never archived — likely an invented URL"


def cmd_cite_check(args: argparse.Namespace, runner: Runner, fetch: PageFetcher | None = None) -> dict[str, Any]:
    """Every URL a file cites, classified; `--save` keeps the live ones as page entries."""
    root = store_root(args.root)
    path = Path(args.file)
    if not path.is_file():
        raise LibraryError(f"{path}: no such file")
    cache: dict[str, Fetched] = {}
    live_fetch = fetch or polite_fetcher(batch=True, autonomous=True, attempts=2).get

    def cached(url: str) -> Fetched:
        # The page `--save` stores is the answer already read, never a second request for it.
        if url not in cache:
            cache[url] = fetch_page(live_fetch, url)
        return cache[url]

    rows: list[dict[str, str]] = []
    for url in cited_urls(path.read_text(encoding="utf-8", errors="replace")):
        held = library_copy(root, url)
        kind, detail = ("library", held) if held else classify_citation(cached, url)
        rows.append({"url": url, "class": kind, "detail": detail})
    if args.save:
        for row in rows:
            if row["class"] == "live":
                row["saved"] = _save_cited(root, row["url"], cached, runner)
    invented = [r for r in rows if r["class"] == "invented"]
    payload: dict[str, Any] = {"file": str(path), "urls": rows, "invented": len(invented), "exit": 1 if invented else 0}
    if not args.json:
        _print_citations(rows, path)
    return payload


def _print_citations(rows: list[dict[str, str]], path: Path) -> None:
    for row in rows:
        saved = f" -> saved as {row['saved']}" if row.get("saved") else ""
        print(f"  {row['class'].upper():9} {row['url']}  ({row['detail']}){saved}")
    counts = ", ".join(f"{sum(1 for r in rows if r['class'] == c)} {c}" for c in CITE_CLASSES)
    print(f"{len(rows)} URL(s) in {path}: {counts}")
    if any(r["class"] == "invented" for r in rows):
        print("  an INVENTED URL was never live as far as anything recorded: find the real source or drop it")


def _save_cited(root: Path, url: str, fetch: PageFetcher, runner: Runner) -> str:
    args = build_parser().parse_args(["page", url, "--root", str(root), "--no-render", "--no-archive", "--json"])
    try:
        return str(cmd_page(args, runner, fetch=fetch)["name"])
    except LibraryError as error:
        return f"not saved: {error}"


# --------------------------------------------------------------------------------------------
# api: a site's own public read API, kept with the query that produced it
#
# Where a site publishes structured data, its API answers what its pages make you scrape for, and
# answers an automated client without a fight. Each source is one URL template over a public,
# key-free, read-only endpoint, read 2026-12-09 from each provider's own documentation.

API_SOURCES: dict[str, tuple[str, str]] = {
    # name: (URL template with {q} quoted for a query string or {p} quoted for a path, what it is)
    "hn": ("https://hn.algolia.com/api/v1/search?query={q}&tags=story&hitsPerPage=50", "Hacker News stories (Algolia)"),
    "hn-item": ("https://hn.algolia.com/api/v1/items/{p}", "one Hacker News item with its comment tree"),
    "arxiv": ("https://export.arxiv.org/api/query?search_query={q}&max_results=50", "arXiv search, Atom XML"),
    "ia-search": (
        "https://archive.org/advancedsearch.php?q={q}&fl[]=identifier&fl[]=title&fl[]=year&fl[]=mediatype"
        "&rows=100&output=json",
        "Internet Archive item search",
    ),
    "ia-item": ("https://archive.org/metadata/{p}", "one Internet Archive item's metadata and file list"),
    "steam": ("https://store.steampowered.com/api/appdetails?appids={p}", "one Steam app's store details"),
    "steam-search": (
        "https://store.steampowered.com/api/storesearch/?term={q}&cc=us&l=english",
        "Steam store search by name",
    ),
}


def api_url(source: str, query: str) -> str:
    template, _ = API_SOURCES[source]
    return template.format(q=urllib.parse.quote_plus(query), p=urllib.parse.quote(query, safe=""))


def cmd_api(args: argparse.Namespace, runner: Runner, fetch: PageFetcher | None = None) -> dict[str, Any]:
    """One API answer into `pages/<host>--<source>-<query>/`: `response.json` (or `.xml`) as served,
    `page.txt` readable, and SOURCE.md with the exact request and the query."""
    root = store_root(args.root)
    tried = tried_instead(args)
    url = api_url(args.source, args.query)
    host = (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.")
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", args.query).strip("-.")[:60] or "query"
    name = entry_dir_name(args.name) if args.name else f"{host}--{args.source}-{slug}"
    target = held_entry(root, "pages", name, url)
    if target.exists():
        raise LibraryError(f"{target} already exists — delete it to ask again")
    payload: dict[str, Any] = {
        "source": args.source,
        "query": args.query,
        "url": url,
        "name": name,
        "path": str(target),
    }
    if args.dry_run:
        if not args.json:
            print(f"would ask {url}\n  into {target}")
        return payload | {"dry_run": True}
    fetch = fetch or polite_fetcher(batch=False, tried=tried).get
    try:
        got = fetch_page(fetch, url)
    except RobotsClosed:
        raise
    except OSError as error:
        raise LibraryError(f"{url}: {error}") from error
    if got.status >= 400:
        raise LibraryError(f"{url}: HTTP {got.status}")
    text = got.text
    try:
        readable = json.dumps(json.loads(text), indent=1, ensure_ascii=False) + "\n"
        suffix = "json"
    except ValueError:
        readable, suffix = text, ("xml" if text.lstrip().startswith("<") else "txt")
    target.mkdir(parents=True)
    (target / f"response.{suffix}").write_text(text, encoding="utf-8", newline="\n")
    (target / PAGE_TEXT).write_text(readable, encoding="utf-8", newline="\n")
    extra = (("source", f"{args.source} ({API_SOURCES[args.source][1]})"), ("query", args.query), despite_record(fetch))
    provenance = render_provenance(url, "site-mirror", today(), today(), args.note or "", extra=extra)
    (target / PROVENANCE).write_text(provenance, encoding="utf-8", newline="\n")
    payload["provenance"] = provenance
    if not args.json:
        print(f"saved {args.source} for {args.query!r} into {target} ({len(text):,} characters)")
    return payload


# --------------------------------------------------------------------------------------------
# screenshots: a game's store screenshots, kept as study material
#
# Art research compares our pictures with successful games' at the same scale, and a game's store
# screenshots are the pictures its makers chose to show. This finds the game on Steam (its own
# store search, by name, an exact match preferred), keeps its store details as an `api steam` page,
# and its first screenshots as an asset entry whose licence says what they are: copyrighted, kept to
# look at and measure, never to use. Added 2026-12-09 for a pixel-art study.

STUDY_ONLY = "unknown: copyrighted game screenshots, study only, not for use"


def steam_appid(term: str, fetch: PageFetcher) -> tuple[str, str]:
    """`(appid, store name)` for a game: `term` itself when it is an appid, else the store search's
    exact name match (case aside), else its first hit."""
    if term.isdigit():
        return term, term
    got = fetch_page(fetch, api_url("steam-search", term))
    if got.status >= 400:
        raise LibraryError(f"the Steam store search answered HTTP {got.status} for {term!r}")
    items = json.loads(got.text).get("items", [])
    exact = [item for item in items if str(item.get("name", "")).lower() == term.lower()]
    chosen = (exact or items)[:1]
    if not chosen:
        raise LibraryError(f"the Steam store search found nothing called {term!r}")
    return str(chosen[0]["id"]), str(chosen[0]["name"])


# itch.io and GOG, from the game's own page. GOG's product API is closed to robots (checked
# 2026-12-30), and the page carries the same pictures. A press kit has no common shape: save its
# page with `page` and its files with `asset`.
_ITCH_SHOT = re.compile(r"<a\b[^>]*data-image_lightbox[^>]*>")
_GOG_SHOT = re.compile(
    r'<img class="mobile-slider__image" src="(https://images\.gog-statics\.com/[0-9a-f]+)_product_card[^"]*"'
)


def store_shots(url: str, html: str) -> list[str]:
    """The screenshots an itch.io or GOG game page shows, in the page's order."""
    if (urllib.parse.urlsplit(url).hostname or "").endswith(".itch.io"):
        found = [m.group(1) for tag in _ITCH_SHOT.findall(html) if (m := re.search(r'href="([^"]+)"', tag))]
    else:
        found = [f"{base}.jpg" for base in _GOG_SHOT.findall(html)]
    return list(dict.fromkeys(html_unescape(shot) for shot in found))


def _page_screenshots(
    args: argparse.Namespace, runner: Runner, root: Path, pages: PageFetcher, fetch_bytes: Fetcher | None
) -> dict[str, Any]:
    url = args.game
    try:
        got = fetch_page(pages, url)
    except RobotsClosed:
        raise
    except OSError as error:
        raise LibraryError(f"{url}: {error}") from error
    shots = store_shots(url, got.text)[: args.count] if got.status < 400 else []
    if not shots:
        raise LibraryError(f"{url}: HTTP {got.status}, no screenshots found on the page")
    parts = urllib.parse.urlsplit(url)
    last = [s for s in parts.path.split("/") if s][-1:]
    name = f"{parts.hostname}--{args.slug or (last[0] if last else 'game')}"
    argv = ["asset", *shots, "--page", url, "--license", STUDY_ONLY, "--name", name, "--root", str(root), "--json"]
    argv += [*(["--resume"] if args.resume else []), *(["--dry-run"] if args.dry_run else [])]
    payload = cmd_asset(build_parser().parse_args(argv), runner, fetch=fetch_bytes)
    if not args.json:
        print(f"{len(shots)} screenshot(s) into {payload['path']}")
    return payload


def cmd_screenshots(
    args: argparse.Namespace,
    runner: Runner,
    fetch: PageFetcher | None = None,
    fetch_bytes: Fetcher | None = None,
) -> dict[str, Any]:
    """A game's store screenshots into `assets/store.steampowered.com--<slug>/`, study only."""
    root = store_root(args.root)
    pages = fetch or polite_fetcher(batch=False).get
    host = (urllib.parse.urlsplit(args.game).hostname or "") if is_web_url(args.game) else ""
    if host.endswith(".itch.io") or host in ("www.gog.com", "gog.com"):
        return _page_screenshots(args, runner, root, pages, fetch_bytes)
    appid, found = steam_appid(args.game, pages)
    details = f"store.steampowered.com--steam-{appid}"
    entry = held_entry(root, "pages", details, api_url("steam", appid))
    if not entry.exists():
        api_args = build_parser().parse_args(["api", "steam", appid, "--name", details, "--root", str(root), "--json"])
        cmd_api(api_args, runner, fetch=pages)
    data = json.loads((entry / "response.json").read_text(encoding="utf-8")).get(appid, {}).get("data") or {}
    shots = [str(s["path_full"]).split("?")[0] for s in data.get("screenshots", [])][: args.count]
    if not shots:
        raise LibraryError(f"{found} (app {appid}) shows no screenshots on its store page")
    slug = args.slug or re.sub(r"[^a-z0-9]+", "-", str(data.get("name") or found).lower()).strip("-")
    argv = ["asset", *shots, "--page", f"https://store.steampowered.com/app/{appid}/"]
    argv += ["--license", STUDY_ONLY, "--name", f"store.steampowered.com--{slug}", "--root", str(root)]
    argv += ["--json", *(["--resume"] if args.resume else []), *(["--dry-run"] if args.dry_run else [])]
    payload = cmd_asset(build_parser().parse_args(argv), runner, fetch=fetch_bytes)
    payload |= {"appid": appid, "game": data.get("name") or found, "type": data.get("type"), "details": details}
    if not args.json:
        print(f"{payload['game']} (app {appid}, {payload['type']}): {len(shots)} screenshot(s) into {payload['path']}")
    return payload


# --------------------------------------------------------------------------------------------
# transcript: what a video says, as text
#
# A talk, a devlog video or a GDC postmortem is research material whose words are its whole value,
# and the captions are text the host already publishes. yt-dlp fetches them without the video
# (`--skip-download`), from YouTube and the other sites it supports; youtube-transcript-api is the
# fallback for YouTube alone. Both run through uv as optional extras, never imported here, and
# yt-dlp is given no `--impersonate` target: it asks as itself.

TRANSCRIPT_VTT = "transcript.vtt"
YTDLP = ("uvx", "yt-dlp")
# A download needs YouTube's JavaScript challenges solved: yt-dlp's own extras bring the solver and
# the runtime it asks for. Without them it warns and offers fewer formats (its wiki, EJS).
YTDLP_DOWNLOAD = ("uvx", "--from", "yt-dlp[default,deno]", "yt-dlp")
_VTT_TIME = re.compile(r"^(\d+:)?\d{2}:\d{2}[.,]\d{3}\s+-->")
_VTT_TAG = re.compile(r"<[^>]+>")


def vtt_text(vtt: str, every: int = 60) -> str:
    """Caption text with a `[mm:ss]` mark about every `every` seconds. Auto-captions roll: each cue
    repeats the previous line before adding a word or two, so a line equal to the last one kept is
    dropped, which is what turns a rolling transcript back into prose."""
    lines: list[str] = []
    next_mark = 0
    for seconds, text in _cues(vtt):
        if text is None:
            if int(seconds) >= next_mark:
                lines.append(f"\n[{int(seconds) // 60:02d}:{int(seconds) % 60:02d}]")
                next_mark = int(seconds) + every
        else:
            lines.append(text)
    return "\n".join(lines).strip() + "\n"


def _cues(vtt: str) -> Iterator[tuple[float, str | None]]:
    """`(seconds, None)` at each cue's start and `(seconds, line)` for each line it adds, `seconds`
    being that cue's start: when a rolling caption first shows a line, it is being said."""
    last, seconds = "", 0.0
    for raw in vtt.splitlines():
        line = raw.strip()
        if _VTT_TIME.match(line):
            parts = [float(p) for p in line.split("-->")[0].strip().replace(",", ".").split(":")]
            seconds = parts[-1] + 60 * parts[-2] + (3600 * parts[-3] if len(parts) > 2 else 0)
            yield seconds, None
            continue
        if not line or line == "WEBVTT" or line.startswith(("Kind:", "Language:", "NOTE", "STYLE")) or line.isdigit():
            continue
        text = " ".join(html_unescape(_VTT_TAG.sub("", line)).split())
        if text and text != last:
            yield seconds, text
            last = text


def _youtube_id(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    if host.endswith("youtu.be"):
        return parts.path.strip("/").split("/")[0]
    if "youtube" in host:
        found = urllib.parse.parse_qs(parts.query).get("v", [""])[0]
        if found:
            return found
        segments = [s for s in parts.path.split("/") if s]
        if len(segments) >= 2 and segments[0] in {"shorts", "live", "embed"}:
            return segments[1]
    return ""


# Every one of these runs for a YouTube video goes through the machine's one queue
# (`polite_youtube.py`): one request at a time across sessions, a minute or more apart, capped for the
# day, stopped for all of them by a refusal. yt-dlp is told to read no config file of the user's and
# no cookie, and not to retry.
YTDLP_POLITE = (
    "--ignore-config",
    "--no-cookies",
    "--no-cookies-from-browser",
    "--sleep-requests",
    "1",
    "--sleep-subtitles",
    "5",
    "--retries",
    "0",
    "--extractor-retries",
    "0",
)
# One language, one request: `en.*` asked for every English variant, each a request of its own.
LANGUAGE = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]+)*")
NO_CAPTIONS = "yt-dlp found no captions in the language asked for"
NO_CAPTIONS_HOLDS = 7 * 24 * 3600.0  # a young video gets its captions later
CACHED_INFO = (
    "title",
    "channel",
    "uploader",
    "upload_date",
    "duration_string",
    "webpage_url",
    "view_count",
    "like_count",
    "comment_count",
)

# The fallback, run as `uv run --with youtube-transcript-api python -c` so nothing is imported here.
_TRANSCRIPT_API = (
    "import json, sys\n"
    "from youtube_transcript_api import YouTubeTranscriptApi\n"
    "got = YouTubeTranscriptApi().fetch(sys.argv[1], languages=[sys.argv[2], 'en'])\n"
    "print(json.dumps([{'start': s.start, 'text': s.text} for s in got]))\n"
)


def _ytdlp(runner: Runner, url: str, langs: str, work: Path, turn: Any = None) -> tuple[str, dict[str, Any], str]:
    """`(vtt, info, kind)` from yt-dlp, or a LibraryError saying what it said. `turn` is the place in
    the YouTube queue this runs in, told when yt-dlp says it was refused."""
    argv = [
        *YTDLP,
        *YTDLP_POLITE,
        "--skip-download",
        "--write-subs",
        "--write-auto-subs",
        "--sub-langs",
        langs,
        "--sub-format",
        "vtt",
        "--write-info-json",
        "--no-playlist",
        "-o",
        str(work / "%(id)s.%(ext)s"),
        url,
    ]
    ran = runner(argv)
    if ran.code == 127:
        raise LibraryError("yt-dlp runs through `uvx`, and uv is not on PATH — install uv (https://docs.astral.sh/uv/)")
    # A refused caption download can be a warning on a run that exits 0.
    if turn and (line := youtube_module().refusal_line(ran.err, prefixed=True)):
        turn.refused(line)
    if not ran.ok:
        raise LibraryError(f"yt-dlp: {(ran.err.strip() or ran.out.strip()).splitlines()[-1:] or ran.code}")
    infos = sorted(work.glob("*.info.json"))
    info: dict[str, Any] = json.loads(infos[0].read_text(encoding="utf-8")) if infos else {}
    subtitles = sorted(work.glob("*.vtt"))
    if not subtitles:
        raise LibraryError(NO_CAPTIONS)
    # Several tracks can arrive (`en`, `en-orig`, `en-en`...). A track the uploader wrote beats any
    # automatic one, and among automatic ones `-orig` is the speech recognised as spoken rather than
    # machine-translated into the same language. The info JSON says which were written by hand.
    manual = set(info.get("subtitles") or {})

    def language(path: Path) -> str:
        return path.suffixes[-2].lstrip(".") if len(path.suffixes) >= 2 else ""

    chosen = min(subtitles, key=lambda p: (language(p) not in manual, not language(p).endswith("-orig"), p.name))
    kind = "manual" if language(chosen) in manual else "automatic"
    return chosen.read_text(encoding="utf-8", errors="replace"), info, kind


def _transcript_api(runner: Runner, video: str, language: str, turn: Any = None) -> str:
    ran = runner(
        [
            "uv",
            "run",
            "--no-project",
            "--with",
            "youtube-transcript-api",
            "python",
            "-c",
            _TRANSCRIPT_API,
            video,
            language,
        ]
    )
    if turn and not ran.ok and (line := youtube_module().refusal_line(ran.err, prefixed=False)):
        turn.refused(line)
    if not ran.ok:
        raise LibraryError(f"youtube-transcript-api: {(ran.err.strip() or str(ran.code)).splitlines()[-1]}")
    lines: list[str] = []
    for cue in json.loads(ran.out or "[]"):
        start = int(float(cue.get("start", 0)))
        stamp = f"{start // 3600:02d}:{start // 60 % 60:02d}:{start % 60:02d}"
        lines.append(f"{stamp}.000 --> {stamp}.900")
        lines.append(str(cue.get("text", "")))
        lines.append("")
    return "WEBVTT\n\n" + "\n".join(lines)


def _youtube_place(gate: Any, what: str) -> Any:
    """A turn in the YouTube queue for a video's captions, or nothing to wait for on another site."""
    return gate.turn(what, captions=True) if gate else contextlib.nullcontext()


def _held_words(
    gate: Any, key: str, url: str, video: str, language: str
) -> tuple[str, dict[str, Any], str, str, list[str]] | None:
    """What the video answered before, or None when it has to be asked."""
    held = gate.cached(key)
    if held and held.get("vtt"):
        gate.log(f"transcript {video}", "cached")
        return held["vtt"], held["info"], held["kind"], held["via"], []
    if gate.cached(key, max_age=NO_CAPTIONS_HOLDS) == {"none": language}:
        raise LibraryError(f"{url}: no transcript — {NO_CAPTIONS} (asked before; not asked again for a week)")
    return None


def _second_route(runner: Runner, gate: Any, video: str, language: str, attempts: list[str]) -> str:
    """youtube-transcript-api's captions, in a turn of its own, or "" with why in `attempts`."""
    try:
        with _youtube_place(gate, f"transcript {video}, second route") as turn:
            return _transcript_api(runner, video, language, turn)
    except YouTubeStopped:
        raise
    except (LibraryError, ValueError) as error:
        attempts.append(str(error))
    return ""


def _fetch_words(
    runner: Runner, url: str, video: str, language: str
) -> tuple[str, dict[str, Any], str, str, list[str]]:
    """`(vtt, info, kind, via, attempts)`: from the cache, or asked for. A YouTube video waits its turn
    for each request, and what it answered is kept, so that nothing is asked twice. youtube-transcript-api
    is tried only when yt-dlp failed for a reason of its own: not after a refusal, and not after "no
    captions", which is an answer."""
    gate = youtube_gate() if video else None
    key = f"transcript-{video}.{language}"
    if gate and (held := _held_words(gate, key, url, video, language)):
        return held
    attempts: list[str] = []
    info: dict[str, Any] = {}
    vtt, kind, via, none = "", "", "", False
    work = Path(tempfile.mkdtemp(prefix="research-transcript-"))
    try:
        with _youtube_place(gate, f"transcript {video}") as turn:
            vtt, info, kind = _ytdlp(runner, url, language, work, turn)
        via = "yt-dlp"
    except YouTubeStopped:
        raise
    except LibraryError as error:
        attempts.append(str(error))
        none = str(error) == NO_CAPTIONS
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if not vtt and video and not none and (vtt := _second_route(runner, gate, video, language, attempts)):
        kind, via = "as listed", "youtube-transcript-api"
    if gate and vtt:
        kept = {name: info[name] for name in CACHED_INFO if info.get(name) is not None}
        gate.store(key, {"vtt": vtt, "info": kept, "kind": kind, "via": via})
    elif gate and none:
        gate.store(key, {"none": language})
    if not vtt:
        raise LibraryError(f"{url}: no transcript — {'; '.join(attempts)}")
    return vtt, info, kind, via, attempts


def cmd_transcript(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """A video's captions into `pages/<host>--<video id>/`: `transcript.vtt` as published,
    `page.txt` as readable text under a header, and the provenance."""
    root = store_root(args.root)
    video = _youtube_id(args.url)
    if not video and youtube_module().is_youtube(args.url):
        raise LibraryError(
            f"{args.url}: not a video's address — a channel or a list here would fetch every video in it"
        )
    if video and not re.fullmatch(r"[A-Za-z0-9_-]+", video):
        raise LibraryError(f"{args.url}: not a video's address")
    if not LANGUAGE.fullmatch(args.lang):
        raise LibraryError(f"--lang takes one language code, such as en or pt-BR, not {args.lang!r}")
    host = (urllib.parse.urlsplit(args.url).hostname or "").lower().removeprefix("www.").removeprefix("m.")
    name = (
        entry_dir_name(args.name)
        if args.name
        else (f"{'youtube.com' if video else host}--{video}" if video else page_entry_name(args.url))
    )
    target = held_entry(root, "pages", name, args.url)
    if target.exists():
        raise LibraryError(f"{target} already exists — delete it to fetch the transcript again")
    payload: dict[str, Any] = {"url": args.url, "name": name, "path": str(target)}
    if args.dry_run:
        if not args.json:
            print(f"would save the captions of {args.url} into {target}")
        return payload | {"dry_run": True}

    asked = f"https://www.youtube.com/watch?v={video}" if video else args.url
    vtt, info, kind, via, attempts = _fetch_words(runner, asked, video, args.lang)

    if video and info.get("id"):  # asked just now: keep everything that came with the request
        youtube_store().keep_video(youtube_entry(root), stamp(), info)

    header = [
        ("title", str(info.get("title", ""))),
        ("channel", str(info.get("channel") or info.get("uploader") or "")),
        ("published", str(info.get("upload_date", ""))),
        ("duration", str(info.get("duration_string", ""))),
        ("url", str(info.get("webpage_url") or args.url)),
        ("captions", kind),
    ]
    text = "".join(f"{k}: {v}\n" for k, v in header if v) + "---\n" + vtt_text(vtt)
    target.mkdir(parents=True)
    (target / TRANSCRIPT_VTT).write_text(vtt, encoding="utf-8", newline="\n")
    (target / PAGE_TEXT).write_text(text, encoding="utf-8", newline="\n")
    extra = (("via", via), ("captions", kind), ("title", str(info.get("title", ""))))
    provenance = render_provenance(args.url, "site-mirror", today(), today(), args.note or "", extra=extra)
    (target / PROVENANCE).write_text(provenance, encoding="utf-8", newline="\n")
    payload |= {"via": via, "captions": kind, "attempts": attempts, "provenance": provenance}
    if not args.json:
        print(f"saved the {kind} captions of {args.url} into {target} via {via}")
        for line in attempts:
            print(f"  tried {line}")
    return payload


def cmd_youtube(args: argparse.Namespace, _runner: Runner) -> dict[str, Any]:
    """Where the machine's YouTube queue stands: today's count, and whether it was refused."""
    status = youtube_gate().status()
    if not args.json:
        print(f"{status['used_today']} of {status['day_cap']} YouTube requests used in the last 24 hours")
        print(f"{status['captions_today']} of {status['captions_day_cap']} caption downloads among them")
        if status["stopped_until"]:
            print(f"REFUSED: nothing is asked before {status['stopped_until']}. It said: {status['why']}")
        print(f"log: {status['log']}")
    return status


# --------------------------------------------------------------------------------------------
# facts, comments, frames: what else is known about a video, all of it kept
#
# Every answer is kept in `docs/youtube.com--videos/` (`youtube_store.py`) and read from there the
# next time: YouTube is asked again only with `--refresh`, and the new reading goes beside the old.

SEARCH_PAGE, LIST_PAGE, COMMENT_PAGE = 20, 30, 20  # about what one request answers, for the queue
CHANNEL_TABS = ("videos", "shorts", "streams")
VIDEO_LICENSE = "unknown: frames and sound of a copyrighted video, private study only, not for use, never in a repo"
FRAME_FORMAT = "bv*[height<=720]/b[height<=720]/bv*/b"
AUDIO_FORMAT = "ba"  # the best audio-only stream, kept in the container it was served in
CLIP_ENCODING = ("-vn", "-c:a", "libmp3lame", "-q:a", "2")  # MP3: every player and browser takes it
MOMENT_BEFORE, MOMENT_AFTER = 2.0, 10.0  # seconds around one time, or around a phrase that runs on


def stamp() -> str:
    return datetime.now().astimezone().isoformat(sep=" ", timespec="minutes")


def youtube_entry(root: Path) -> Path:
    entry = root / "docs" / youtube_store().ENTRY
    if not (entry / PROVENANCE).is_file():
        entry.mkdir(parents=True, exist_ok=True)
        note = "facts, lists and comments as YouTube answered them, and Gemini's answers about videos, each dated"
        record = render_provenance("https://www.youtube.com/", "site-mirror", today(), today(), note)
        (entry / PROVENANCE).write_text(record, encoding="utf-8", newline="\n")
    return entry


def _video_id(url: str) -> str:
    video = _youtube_id(url) if youtube_module().is_youtube(url) else ""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", video):
        raise LibraryError(f"{url}: not a YouTube video's address")
    return video


def _watch(video: str) -> str:
    return f"https://www.youtube.com/watch?v={video}"


def _ask_json(runner: Runner, what: str, cost: int, url: str, *extra: str) -> dict[str, Any]:
    """One turn in the queue: what yt-dlp knows about `url`, nothing downloaded."""
    argv = [*YTDLP, *YTDLP_POLITE, *extra, "--skip-download", "--dump-single-json", url]
    with youtube_gate().turn(what, cost) as turn:
        ran = runner(argv)
        if ran.code == 127:
            raise LibraryError("yt-dlp runs through `uvx`, and uv is not on PATH")
        if line := youtube_module().refusal_line(ran.err, prefixed=True):
            turn.refused(line)
        if not ran.ok:
            raise LibraryError(f"yt-dlp: {(ran.err.strip().splitlines() or [str(ran.code)])[-1]}")
    return json.loads(ran.out)


def _channel_of(url: str) -> tuple[str, str, tuple[str, ...]]:
    """`(key, base address, tabs)` for a channel's or a playlist's address, else `("", "", ())`."""
    parts = urllib.parse.urlsplit(url)
    segments = [s for s in parts.path.split("/") if s]
    listed = urllib.parse.parse_qs(parts.query).get("list", [""])[0]
    if segments[:1] == ["playlist"] and listed:
        return listed, f"https://www.youtube.com/playlist?list={listed}", ("",)
    size = 1 if segments and segments[0].startswith("@") else 2
    if not segments or (size == 2 and (segments[0] not in ("channel", "c", "user") or len(segments) < 2)):
        return "", "", ()
    tab = segments[size] if len(segments) > size and segments[size] in CHANNEL_TABS else ""
    base = "https://www.youtube.com/" + "/".join(segments[:size])
    return segments[size - 1], base, (tab,) if tab else ("videos", "shorts")


def _list_facts(runner: Runner, entry: Path, kind: str, key: str, addresses: list[str], count: int) -> list[Any]:
    """A channel's tabs or a search, flat: one request for each page, none for each video."""
    videos: list[Any] = []
    about: dict[str, Any] = {}
    cost = -(-count // (SEARCH_PAGE if kind == "searches" else LIST_PAGE))
    for address in addresses:
        try:
            info = _ask_json(runner, f"list {address}", cost, address, "--flat-playlist", "--playlist-end", str(count))
        except LibraryError as error:
            if isinstance(error, YouTubeStopped) or "does not have a" not in str(error):
                raise
            continue  # a channel with no shorts, or no videos
        if channel := info.get("channel") or info.get("uploader"):
            about = {"channel": channel, "channel_id": info.get("channel_id"), "handle": key}
        videos.extend(youtube_store().trimmed(v) for v in info.get("entries") or [] if v and v.get("id"))
    read = stamp()
    videos = [v | {k: about[k] for k in ("channel",) if k in about and not v.get(k)} for v in videos]
    youtube_store().add_reading(entry, kind, key, read, {"videos": videos}, **about)
    youtube_store().add_counts(entry, read, videos)
    return videos


def _one_facts(runner: Runner, entry: Path, url: str, count: int, refresh: bool) -> dict[str, Any]:
    store = youtube_store()
    key, base, tabs = _channel_of(url)
    if key:
        held = store.latest(store.path_of(entry, "channels", key))
        if held and not refresh:
            return {"channel": key, "read": held["read"], "videos": held["videos"], "asked": False}
        addresses = [f"{base}/{tab}" if tab else base for tab in tabs]
        videos = _list_facts(runner, entry, "channels", key, addresses, count)
        return {"channel": key, "read": stamp(), "videos": videos, "asked": True}
    video = _video_id(url)
    path = store.path_of(entry, "videos", video)
    if (held := store.latest(path)) and not refresh:
        return {"video": held, "asked": False}
    info = _ask_json(runner, f"facts {video}", 1, _watch(video), "--no-playlist")
    store.keep_video(entry, stamp(), info)
    return {"video": store.latest(path), "asked": True}


def _say_video(video: dict[str, Any]) -> None:
    counts = ", ".join(
        f"{video[key]:,} {name}"
        for key, name in (("view_count", "views"), ("like_count", "likes"), ("comment_count", "comments"))
        if isinstance(video.get(key), int)
    )
    day = video.get("upload_date") or "day unknown"
    print(f"  {video.get('id')}  {day}  {video.get('title', '')}" + (f"  ({counts})" if counts else ""))


def cmd_facts(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """What YouTube says of videos, channels, playlists or a search, with the day it was read."""
    if not args.urls and not args.search:
        raise LibraryError("name a video, channel or playlist address, or pass --search TERMS")
    if not 0 < args.count <= 300:
        raise LibraryError("--count is 1 to 300")
    entry = youtube_entry(store_root(args.root))
    results = [_one_facts(runner, entry, url, args.count, args.refresh) for url in args.urls]
    if args.search:
        key = youtube_store().slug(args.search.lower())
        held = youtube_store().latest(youtube_store().path_of(entry, "searches", key))
        if held and not args.refresh:
            results.append({"search": args.search, "read": held["read"], "videos": held["videos"], "asked": False})
        else:
            address = f"ytsearch{args.count}:{args.search}"
            videos = _list_facts(runner, entry, "searches", key, [address], args.count)
            results.append({"search": args.search, "read": stamp(), "videos": videos, "asked": True})
    if not args.json:
        for result in results:
            if "video" in result:
                video = result["video"]
                print(f"read {video['read']}" + ("" if result["asked"] else " (from disk; --refresh asks again)"))
                _say_video(video)
            else:
                name = result.get("channel") or f"search {result.get('search')!r}"
                old = "" if result["asked"] else " (from disk; --refresh asks again)"
                print(f"{name}: {len(result['videos'])} video(s), read {result['read']}{old}")
                for video in result["videos"]:
                    _say_video(video)
        print(f"kept in {entry}")
    return {"path": str(entry), "results": results}


def cmd_videos(args: argparse.Namespace, _runner: Runner) -> dict[str, Any]:
    """The videos already known, from disk alone, with what their views gained between readings."""
    entry = store_root(args.root) / "docs" / youtube_store().ENTRY
    found = youtube_store().query(entry, channel=args.channel or "", word=args.grep or "", since=args.since or "")
    if not args.json:
        for video in found:
            views = "" if video["views"] is None else f"  {video['views']:,} views"
            gained = "" if video["gained"] is None else f" ({video['gained']:+,} since {video['since']})"
            day = video["published"] or "day unknown"
            print(f"{video['id']}  {day}  {video['channel']}: {video['title']}{views}{gained}")
        print(f"{len(found)} video(s); the counts table: {entry / youtube_store().COUNTS}")
    return {"videos": found, "counts": str(entry / youtube_store().COUNTS)}


def cmd_comments(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """A video's top comments, kept with the day they were read."""
    video = _video_id(args.url)
    if not 0 < args.max <= 500:
        raise LibraryError("--max is 1 to 500")
    store = youtube_store()
    entry = youtube_entry(store_root(args.root))
    path = store.path_of(entry, "comments", video)
    held = store.latest(path)
    asked = not held or args.refresh
    if asked:
        info = _ask_json(
            runner,
            f"comments {video}",
            1 + -(-args.max // COMMENT_PAGE),
            _watch(video),
            "--no-playlist",
            "--write-comments",
            "--extractor-args",
            f"youtube:max_comments={args.max},all,0,0;comment_sort=top",
            "--sleep-requests",
            "2",
        )
        names = ("author", "text", "like_count", "timestamp", "id", "parent")
        comments = [{k: c[k] for k in names if c.get(k) is not None} for c in info.get("comments") or []]
        read = stamp()
        store.add_reading(entry, "comments", video, read, {"comments": comments})
        store.keep_video(entry, read, info)
        held = store.latest(path)
    if not args.json:
        old = "" if asked else " (from disk; --refresh asks again)"
        print(f"{len(held['comments'])} comment(s) of {video}, read {held['read']}{old}: {path}")
    return {"video": video, "read": held["read"], "comments": len(held["comments"]), "path": str(path), "asked": asked}


def _clip(video: str, facts: dict[str, Any], start: float | None, end: float | None) -> Any:
    """The part of the video to send, and how many seconds of the free day it is."""
    # Public videos only: what goes to Google is an address anyone can open.
    if (availability := facts.get("availability")) not in (None, "public"):
        raise LibraryError(f"{video} is {availability}, not public: it is not sent")
    length = None if facts.get("is_live") else facts.get("duration")
    if length and (start or 0) >= length:
        raise LibraryError(f"--start is past the end: the video is {_clock(length)} long")
    stop = min(end, length) if end is not None and length else end
    last = stop if stop is not None else length
    if not last:
        raise LibraryError(f"{video}: its length is not known (a live stream?), so name the clip with --end")
    return gemini_video().Clip(video, start, stop, float(last - (start or 0)))


def _ask_gemini(
    args: argparse.Namespace, runner: Runner, entry: Path, video: str, asked: dict[str, Any]
) -> dict[str, Any]:
    """Send one question, and give back what the kept reading holds."""
    # A refusal by YouTube stops this route too: it is never the second way to the same video.
    queue = youtube_gate().status()
    if queue["stopped_until"]:
        raise YouTubeStopped(
            f"YouTube refused this machine, so no video is asked about by another way either, until "
            f"{queue['stopped_until']}. It said: {queue['why']}"
        )
    gemini = gemini_video()
    facts = _one_facts(runner, entry, _watch(video), 0, False)["video"]
    clip = _clip(video, facts, asked["start"], asked["end"])
    try:
        answer = gemini.ask(clip, asked["question"], model=args.model, resolution=args.resolution, quota=gemini_quota())
    except gemini.NoKey as error:
        raise NoGeminiKey(str(error)) from error
    except gemini.Stopped as error:
        raise GeminiStopped(str(error)) from error
    except gemini.GeminiError as error:
        raise LibraryError(str(error)) from error
    return asked | {
        "seconds": clip.seconds,
        "status": answer.status,
        "answer": answer.text,
        "usage": answer.usage,
        "service_tier": answer.service_tier,
    }


def _say_watch(video: str, reading: dict[str, Any], sent: bool, path: Path) -> None:
    where = f"from disk; --refresh asks again, read {reading['read']}"
    if sent:
        requests, seconds = gemini_quota().today()
        where = f"asked now; in the last 24 hours {requests} request(s), {seconds / 3600:.2f} of 8 free hours"
    print(f"{video}, {reading['model']}, {reading['resolution']} resolution ({where})")
    if reading["status"] != "completed":
        print("INCOMPLETE ANSWER: ask about a shorter clip")
    print(f"\n{reading['answer']}\n\nkept in {path}")


def cmd_watch(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """A question about what is seen in a public video, answered by Gemini once and then from disk."""
    # A video's id is 11 characters; anything else has to be its address.
    video = args.video if re.fullmatch(r"[A-Za-z0-9_-]{11}", args.video) else _video_id(args.video)
    question = " ".join(args.question.split())
    if not question:
        raise LibraryError("the question is empty")
    start = None if args.start is None else _seconds(args.start, "--start")
    end = None if args.end is None else _seconds(args.end, "--end")
    if end is not None and end <= (start or 0):
        raise LibraryError("--end is not after --start")
    store = youtube_store()
    entry = youtube_entry(store_root(args.root))
    path = store.path_of(entry, "answers", video)
    asked = {"question": question, "model": args.model, "resolution": args.resolution, "start": start, "end": end}
    held = [
        reading
        for reading in store.load(path)["readings"]
        if reading["status"] == "completed" and all(reading[k] == v for k, v in asked.items())
    ]
    sent = args.refresh or not held
    if sent:
        answered, read = _ask_gemini(args, runner, entry, video, asked), stamp()
        store.add_reading(entry, "answers", video, read, answered)
        reading = {"read": read} | answered
    else:
        reading = held[-1]
    paid = reading["service_tier"] in ("flex", "priority")
    if paid:
        print(
            f"PAID TIER: Gemini answered on {reading['service_tier']!r}, which is not free. Tell the user now; "
            "nothing more is sent.",
            file=sys.stderr,
        )
    if not args.json:
        _say_watch(video, reading, sent, path)
    return {"video": video, "path": str(path), "asked": sent, "paid": paid, **reading}


def _seconds(text: str, flag: str = "--at") -> float:
    parts = text.strip().split(":")
    try:
        numbers = [float(part) for part in parts]
    except ValueError:
        numbers = []
    if not 0 < len(numbers) <= 3 or any(n < 0 for n in numbers):
        raise LibraryError(f"{flag} takes seconds or m:ss, not {text!r}")
    return sum(n * 60**i for i, n in enumerate(reversed(numbers)))


def _ffmpeg(runner: Runner) -> str:
    if found := shutil.which("ffmpeg"):
        return found
    code = "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"
    ran = runner(["uv", "run", "--no-project", "--with", "imageio-ffmpeg", "python", "-c", code])
    if not ran.ok or not ran.out.strip():
        raise LibraryError("no ffmpeg on PATH, and `uv run --with imageio-ffmpeg` gave none")
    return ran.out.strip().splitlines()[-1]


def _download(runner: Runner, entry: Path, video: str, kind: str, *options: str) -> Path:
    """One stream of the video, from the queue's cache or downloaded once, in one turn of the queue."""
    folder = youtube_gate().cache_dir / kind

    def held() -> list[Path]:
        return [p for p in folder.glob(f"{video}.*") if p.suffix not in (".json", ".part", ".ytdl")]

    if held():
        return held()[0]
    folder.mkdir(parents=True, exist_ok=True)
    argv = [*YTDLP_DOWNLOAD, *YTDLP_POLITE, "--no-playlist", *options, "--limit-rate", "2M"]
    argv += ["--max-filesize", "300M", "--write-info-json", "-o", str(folder / "%(id)s.%(ext)s"), _watch(video)]
    with youtube_gate().turn(f"{kind} {video}") as turn:
        ran = runner(argv)
        line = youtube_module().refusal_line(ran.err, prefixed=True)
        if line or not ran.ok:  # all of what it said: the last line alone does not tell why
            said = youtube_gate().state_dir / "last-download-error.txt"
            said.write_text(ran.err, encoding="utf-8", newline="\n")
        if line:
            turn.refused(line)
        if not ran.ok:
            raise LibraryError(f"yt-dlp: {(ran.err.strip().splitlines() or [str(ran.code)])[-1]}")
    info = folder / f"{video}.info.json"
    if info.is_file():
        youtube_store().keep_video(entry, stamp(), json.loads(info.read_text(encoding="utf-8")))
        info.unlink()
    if not held():
        raise LibraryError(f"{video}: nothing was downloaded (a file over 300 MB is left)")
    return held()[0]


def _record_media(target: Path, video: str, origins: dict[str, str]) -> None:
    """The entry's provenance and manifest, after frames or sound were added to it."""
    note = "frames and sound taken by the library from the video"
    record = render_provenance(_watch(video), ASSET_KIND, today(), today(), note, licence=VIDEO_LICENSE, downloads=[])
    (target / PROVENANCE).write_text(record, encoding="utf-8", newline="\n")
    write_manifest(target, origins)


def cmd_frames(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """Pictures of a video at chosen seconds into `assets/youtube.com--<id>/`, study only."""
    video = _video_id(args.url)
    times = [_seconds(t) for t in args.at.split(",") if t.strip()]
    if not times:
        raise LibraryError("--at takes seconds or m:ss, comma separated")
    root = store_root(args.root)
    target = held_entry(root, "assets", f"youtube.com--{video}")
    wanted = {f"t{seconds:08.2f}s.png": seconds for seconds in times}
    missing = {name: s for name, s in wanted.items() if not (target / name).is_file()}
    if missing:
        source = _download(runner, youtube_entry(root), video, "video", "-f", FRAME_FORMAT)
        ffmpeg = _ffmpeg(runner)
        target.mkdir(parents=True, exist_ok=True)
        for name, seconds in missing.items():
            out = target / name
            ran = runner(
                [ffmpeg, "-v", "error", "-y", "-ss", f"{seconds}", "-i", str(source), "-frames:v", "1", str(out)]
            )
            if not ran.ok or not out.is_file():
                raise LibraryError(f"no frame at {seconds} s (past the end?): {ran.err.strip()[-300:]}")
        _record_media(target, video, {name: f"{_watch(video)} at {s} s" for name, s in missing.items()})
    paths = [str(target / name) for name in wanted]
    if not args.json:
        print("\n".join(paths))
    return {"path": str(target), "frames": paths}


def _spans(text: str) -> list[tuple[float, float]]:
    """`--at` of `audio`: `from-to` spans, or one time, which gets the seconds around it."""
    spans: list[tuple[float, float]] = []
    for piece in filter(str.strip, text.split(",")):
        first, dash, last = piece.partition("-")
        start = _seconds(first)
        if not dash:
            spans.append((max(0.0, start - MOMENT_BEFORE), start + MOMENT_AFTER))
            continue
        end = _seconds(last)
        if end <= start:
            raise LibraryError(f"--at: {piece.strip()!r} ends before it starts")
        spans.append((start, end))
    if not spans:
        raise LibraryError("--at takes from-to or one time, comma separated: 0:05-0:12,1:30")
    return spans


def _plain_words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower().replace("'", "").replace("\u2019", ""))


def phrase_spans(vtt: str, phrase: str) -> list[tuple[float, float]]:
    """Where the captions say `phrase`, as spans to listen to. Captions time lines, not words, so a
    span starts with the line the phrase starts in and ends where the line after it starts."""
    lines = [(seconds, text) for seconds, text in _cues(vtt) if text is not None]
    said = [(word, index) for index, (_, text) in enumerate(lines) for word in _plain_words(text)]
    words, wanted = [word for word, _ in said], _plain_words(phrase)
    spans: list[tuple[float, float]] = []
    for i in range(len(words) - len(wanted) + 1):
        if not wanted or words[i : i + len(wanted)] != wanted:
            continue
        first, last = said[i][1], said[i + len(wanted) - 1][1]
        ends = lines[last][0]
        later = next((seconds for seconds, _ in lines[last + 1 :] if seconds > ends), ends + MOMENT_AFTER)
        span = (round(max(0.0, lines[first][0] - 1), 2), round(min(later, ends + MOMENT_AFTER) + 1, 2))
        if span not in spans:
            spans.append(span)
    return spans


def _held_vtt(runner: Runner, root: Path, video: str, language: str) -> str:
    """The video's captions from its `pages/` entry, made by `transcript` when there is none."""
    path = held_entry(root, "pages", f"youtube.com--{video}") / TRANSCRIPT_VTT
    if not path.is_file():
        argv = ["transcript", _watch(video), "--lang", language, "--root", str(root), "--json"]
        path = Path(cmd_transcript(build_parser().parse_args(argv), runner)["path"]) / TRANSCRIPT_VTT
    return path.read_text(encoding="utf-8")


def _play(runner: Runner, path: Path) -> None:
    """Open a file in this machine's player."""
    if sys.platform == "win32":
        os.startfile(path)
    else:
        ran = runner(["open" if sys.platform == "darwin" else "xdg-open", str(path)])
        if not ran.ok:
            raise LibraryError(f"no player opened {path}: {ran.err.strip()[-300:]}")


def _clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{seconds % 60:04.1f}"


def _audio_spans(
    args: argparse.Namespace, runner: Runner, root: Path, video: str
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """`(spans to cut, every place --find matched)`. Read before any download: a span that cannot be
    read, or a phrase that is not there, costs no sound."""
    if args.at is not None and args.find is not None:
        raise LibraryError("--at or --find, not both")
    spans = _spans(args.at) if args.at is not None else []
    matches: list[tuple[float, float]] = []
    if args.find is not None:
        if not LANGUAGE.fullmatch(args.lang):
            raise LibraryError(f"--lang takes one language code, such as en or pt-BR, not {args.lang!r}")
        matches = phrase_spans(_held_vtt(runner, root, video, args.lang), args.find)
        if not matches:
            raise LibraryError(f"the captions of {video} do not say {args.find!r} (automatic ones mishear)")
        spans = matches[:1]
    if args.play and len(spans) > 1:
        raise LibraryError("--play plays one thing: name one span")
    return spans, matches


def _take_audio(runner: Runner, root: Path, video: str, target: Path) -> tuple[Path, bool]:
    """The whole sound into the entry, and whether YouTube was asked for it."""
    asked = not list((youtube_gate().cache_dir / "audio").glob(f"{video}.*"))
    got = _download(runner, youtube_entry(root), video, "audio", "-f", AUDIO_FORMAT, "--fixup", "never")
    target.mkdir(parents=True, exist_ok=True)
    whole = target / f"audio{got.suffix}"
    shutil.move(got, whole)
    _record_media(target, video, {whole.name: f"{_watch(video)} the audio stream as served"})
    return whole, asked


def _cut_clip(runner: Runner, video: str, whole: Path, start: float, end: float, length: float | None) -> Path:
    """One MP3 of `start` to `end` seconds beside the whole sound, cut once."""
    if length and start >= length:
        raise LibraryError(f"{_clock(start)} is past the end: the video is {_clock(length)} long")
    stop = min(end, length or end)
    clip = whole.parent / f"a{start:08.2f}-{stop:08.2f}s.mp3"
    if not clip.is_file():
        argv = [_ffmpeg(runner), "-v", "error", "-y", "-ss", f"{start}", "-i", str(whole)]
        ran = runner([*argv, "-t", f"{stop - start:.2f}", *CLIP_ENCODING, str(clip)])
        if not ran.ok or not clip.is_file():
            raise LibraryError(f"no clip from {start} s: {ran.err.strip()[-300:]}")
        _record_media(whole.parent, video, {clip.name: f"{_watch(video)} from {start} s to {stop} s, as MP3"})
    return clip


def cmd_audio(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """A video's sound into `assets/youtube.com--<id>/`: all of it as served, and clips of it."""
    video = _video_id(args.url)
    root = store_root(args.root)
    spans, matches = _audio_spans(args, runner, root, video)
    target = held_entry(root, "assets", f"youtube.com--{video}")
    whole, asked = next(iter(sorted(target.glob("audio.*"))), None), False
    if whole is None:
        whole, asked = _take_audio(runner, root, video, target)
    store = youtube_store()
    length = store.latest(store.path_of(youtube_entry(root), "videos", video)).get("duration")
    clips = [_cut_clip(runner, video, whole, start, end, length) for start, end in spans]
    size = whole.stat().st_size
    if args.play:
        _play(runner, clips[0] if clips else whole)
    if not args.json:
        how = "1 request in the YouTube queue" if asked else "no request for the sound"
        print(f"{whole}  ({size:,} bytes, {how})")
        for clip in clips:
            print(clip)
        if len(matches) > 1:
            print("also said at: " + ", ".join(_clock(start) for start, _ in matches[1:]) + " (--at <time>)")
    return {
        "path": str(target),
        "audio": str(whole),
        "bytes": size,
        "asked": asked,
        "clips": [str(clip) for clip in clips],
        "matches": [list(span) for span in matches],
    }


# --------------------------------------------------------------------------------------------
# assets: files kept for their bytes
#
# Everything above keeps what a search reads. Art research is the case where the bytes are the point
# — a tileset's sprite sheet, a palette, a sample — so this keeps every file it downloads, under
# `assets/`, and records the licence, without which an asset cannot be used for anything.

ARCHIVE_SUFFIXES = (".zip", ".tar", ".tgz", ".tar.gz", ".tar.bz2", ".tar.xz")


def asset_entry_name(page: str) -> str:
    """`<host>--<last path segment>`, like a repo's `<host>--<owner>--<repo>`, so two copies of one
    pack from one site collide visibly instead of hiding under two hand-picked names."""
    parts = urllib.parse.urlsplit(page)
    segments = [urllib.parse.unquote(s) for s in parts.path.split("/") if s]
    if not parts.hostname or not segments:
        raise LibraryError(f"cannot name an entry from {page!r} — pass --name")
    # A `File:` page of a wiki has a colon, which Windows refuses in a name (2026-12-26).
    return f"{parts.hostname}--{windows_safe(segments[-1], '/' + chr(92)).rstrip('. ')}"


def windows_safe(name: str, also: str = "") -> str:
    """`name` with `-` for each character that Windows allows in no file name."""
    refused = re.escape('<>:"|?*' + also)
    return re.sub(rf"[{refused}\x00-\x1f]", "-", name)


def _download_name(url: str) -> PurePosixPath | None:
    segments = [s for s in urllib.parse.urlsplit(url).path.split("/") if s]
    return safe_relative(windows_safe(urllib.parse.unquote(segments[-1]))) if segments else None


def _archive_stem(name: str) -> str | None:
    """The folder an archive unpacks into, or None for a file that is not named as an archive."""
    lower = name.lower()
    for suffix in sorted(ARCHIVE_SUFFIXES, key=len, reverse=True):
        if lower.endswith(suffix):
            return name[: -len(suffix)]
    return None


def is_web_url(source: str) -> bool:
    return urllib.parse.urlsplit(source).scheme in ("http", "https")


# Origin records, so anything later used from the library can be traced back to where it came from
# and under what terms. Added 2026-11-28 at the user's request: "make sure the research library has
# a clear record of origin for everything, in case we need to trace what we used".
#
# - `MANIFEST.tsv` lists every file in an asset entry with its size, sha256 and origin: the URL it
#   was fetched from, the archive it was unpacked out of, or the browser download it arrived as.
# - `_origin/` keeps the evidence: the page as it was when the files were taken (`page.html`, which
#   is where the licence wording lives and can change later), and for a browser download the
#   `<file>.origin.json` that `browser_download.py` wrote beside it (page, final download URL,
#   clicks, time).
MANIFEST = "MANIFEST.tsv"
ORIGIN_DIR = "_origin"
SIDECAR_SUFFIX = ".origin.json"
MANIFEST_HEADER = "path\tbytes\tsha256\torigin"
UNRECORDED = "unrecorded (stored before origins were tracked)"
OWN_FILES = frozenset({PROVENANCE, MANIFEST})


def _source_label(source: str) -> str:
    """What the manifest calls a source: the URL itself, or for a file already on disk the download
    URL its sidecar recorded. Never the local path, which names this machine and not the origin."""
    if is_web_url(source):
        return source
    sidecar = Path(source + SIDECAR_SUFFIX)
    if sidecar.is_file():
        try:
            record = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            record = {}
        url = record.get("download_url") if isinstance(record, dict) else None
        if isinstance(url, str) and url:
            return f"browser download {url}"
    return f"browser download {Path(source).name} (no origin record beside it)"


def _content_files(target: Path) -> list[Path]:
    """Every stored file, leaving out the entry's own records."""
    return sorted(
        p
        for p in target.rglob("*")
        if p.is_file() and p.name not in OWN_FILES and ORIGIN_DIR not in p.relative_to(target).parts
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_manifest(target: Path) -> dict[str, str]:
    """`path -> origin` from an existing manifest, so a resumed run keeps what an earlier one knew."""
    path = target / MANIFEST
    if not path.is_file():
        return {}
    origins: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) == 4:
            origins[parts[0]] = parts[3]
    return origins


def write_manifest(target: Path, origins: dict[str, str]) -> int:
    """Rewrite `MANIFEST.tsv` over every file now in the entry; returns how many it lists."""
    known = read_manifest(target) | origins
    rows = [MANIFEST_HEADER]
    files = _content_files(target)
    for path in files:
        relative = path.relative_to(target).as_posix()
        origin = known.get(relative, UNRECORDED).replace("\t", " ")
        rows.append(f"{relative}\t{path.stat().st_size}\t{_sha256(path)}\t{origin}")
    (target / MANIFEST).write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    return len(files)


def keep_evidence(target: Path, sources: Sequence[str], page: str, fetch: Fetcher | None) -> list[str]:
    """Copy each browser download's sidecar and the page snapshot into `_origin/`; fetch the page
    when nothing captured it. An existing snapshot is kept: the first one is the one that counts."""
    evidence = target / ORIGIN_DIR
    evidence.mkdir(exist_ok=True)
    notes: list[str] = []
    for source in sources:
        if is_web_url(source):
            continue
        local = Path(source)
        sidecar = Path(source + SIDECAR_SUFFIX)
        if sidecar.is_file():
            shutil.copyfile(sidecar, evidence / sidecar.name)
        for snapshot in ("page.html", "page.txt"):
            staged = local.parent / snapshot
            if staged.is_file() and not (evidence / snapshot).exists():
                shutil.copyfile(staged, evidence / snapshot)
    if not (evidence / "page.html").exists() and fetch is not None and is_web_url(page):
        try:
            (evidence / "page.html").write_bytes(fetch(page))
        except OSError as error:
            notes.append(f"page snapshot failed: {error}")
    return notes


def _store_download(
    url: str,
    target: Path,
    fetch: Fetcher,
    tally: Tally,
    unpacked: list[str],
    keep_archives: bool,
    origins: dict[str, str],
) -> None:
    """One URL, or one file already downloaded, into the entry: skipped if an earlier run stored
    it, unpacked whole if an archive. Every file it writes gets its origin in `origins`."""
    web = is_web_url(url)
    relative = _download_name(url) if web else safe_relative(Path(url).name)
    if relative is None:
        tally.fail(f"{url}: no file name in the URL to save it under")
        return
    stem = None if keep_archives else _archive_stem(relative.name)
    if (stem and (target / stem).is_dir()) or target.joinpath(*relative.parts).is_file():
        tally.kept += 1  # stored by an earlier, interrupted run
        return
    try:
        data = fetch(url) if web else Path(url).read_bytes()
    except OSError as error:
        tally.fail(f"{url}: {error}")
        return
    label = _source_label(url)
    if not (stem and _archive_kind(data)):
        write_member(target, relative, data, tally)
        origins[relative.as_posix()] = label
        return
    unpacked.append(stem)
    try:
        unpack_into(data, target / stem, "", (), tally, keep_all=True)
    except (LibraryError, tarfile.TarError, zipfile.BadZipFile) as error:
        tally.fail(f"{url}: {error}")
        return
    if (target / stem).is_dir():  # absent when every member was refused
        hoist_single_directory(target / stem)
        for path in (target / stem).rglob("*"):
            if path.is_file():
                origins[path.relative_to(target).as_posix()] = f"{label}, unpacked from {relative.name}"


def _asset_sources(sources: Sequence[str], page: str | None) -> tuple[list[str], list[str]]:
    """Split web URLs from files already downloaded, refusing a file that is not there or one with
    no page to record as its source."""
    urls = [s for s in sources if is_web_url(s)]
    files = [s for s in sources if not is_web_url(s)]
    missing = [f for f in files if not Path(f).is_file()]
    if missing:
        raise LibraryError(f"neither a web URL nor a file: {', '.join(missing)}")
    if files and not page:
        raise LibraryError("a downloaded file has no URL to record — pass --page <the page it came from>")
    return urls, files


def _despite_line(fetch: Any) -> str:
    """The `despite-robots:` line an asset's record ends with, or ""."""
    key, value = despite_record(fetch)
    return f"{key}: {value}\n" if key else ""


def _one_url_reason(args: argparse.Namespace, urls: list[str]) -> str:
    tried = tried_instead(args)
    if tried and len(urls) > 1:
        raise LibraryError("--despite-robots is for one URL at a time")
    return tried


def _admit_asset(fetch: Any, urls: list[str], files: list[str], page: str, target: Path) -> None:
    """One URL a person named is refused before anything is written: the URL, and the page when it
    will be asked for. More than one URL is a batch, which skips as it goes."""
    policy = fetch_policy(fetch)
    if not policy or policy.enforce:
        return
    staged = [target / ORIGIN_DIR / "page.html", *(Path(f).parent / "page.html" for f in files)]
    asked = [page] if is_web_url(page) and not any(p.is_file() for p in staged) else []
    for url in [*urls, *asked]:
        admit_first(fetch, url)


def cmd_asset(args: argparse.Namespace, runner: Runner, fetch: Fetcher | None = None) -> dict[str, Any]:
    """Download files into `assets/<name>/`, every byte kept, and record the page and the licence."""
    root = store_root(args.root)
    urls, files = _asset_sources(args.urls, args.page)
    tried = _one_url_reason(args, urls)
    # Named by a person, so its User-Agent says so; more than one URL is a batch, and obeys robots.txt.
    fetch = fetch or polite_fetcher(batch=len(urls) > 1, attempts=6, pause=5.0, tried=tried)
    page = args.page or args.urls[0]
    name = entry_dir_name(args.name) if args.name else asset_entry_name(page)
    target = held_entry(root, "assets", name)
    root = target.parent.parent
    if target.exists() and not args.resume:
        raise LibraryError(f"{target} already exists — pass --resume to fetch only what it is missing")
    # A local file's path names this machine's folders, never where the file came from, so only web
    # URLs are recorded; the page is the source for the rest.
    note = args.note or ""
    if files:
        by_hand = f"{len(files)} file(s) downloaded from the page through a browser"
        note = f"{note}; {by_hand}" if note else by_hand
    provenance = render_provenance(
        page, ASSET_KIND, args.ref or today(), today(), note, licence=args.license, downloads=urls
    )
    payload: dict[str, Any] = {
        "name": name,
        "path": str(target),
        "downloads": urls,
        "files": [Path(f).name for f in files],
    }
    if args.dry_run:
        payload |= {"dry_run": True, "provenance": provenance}
        if not args.json:
            print(f"would download {len(args.urls)} file(s) into {target}")
            print(f"\n# {target / PROVENANCE}\n{provenance}")
        return payload

    _admit_asset(fetch, urls, files, page, target)
    provenance += _despite_line(fetch)

    target.mkdir(parents=True, exist_ok=True)
    tally = Tally()
    unpacked: list[str] = []
    origins: dict[str, str] = {}
    for url in args.urls:
        _store_download(url, target, fetch, tally, unpacked, args.keep_archives, origins)
    for problem in keep_evidence(target, args.urls, page, fetch):
        tally.fail(problem)

    (target / PROVENANCE).write_text(provenance, encoding="utf-8", newline="\n")
    listed = write_manifest(target, origins)
    payload |= {"provenance": provenance, "unpacked": unpacked, "manifest_files": listed, **tally.as_dict()}
    if not args.json:
        _print_tally(f"stored {len(args.urls)} download(s) in {target}", tally)
        for folder in unpacked:
            print(f"  unpacked an archive into {folder}/, every file kept")
    if tally.failed:
        # After the provenance file, as in `svn`: the entry is real and says where it came from.
        raise LibraryError(f"{len(tally.failed)} download(s) failed — rerun the same command with --resume")
    return payload


def infer_origins(target: Path) -> dict[str, str]:
    """For an entry stored before manifests existed: match its files to the URLs its provenance's
    `downloads` field lists — a file named like a URL's last segment came from that URL, and files
    under a folder named like an archive's stem were unpacked from it."""
    fields = parse_provenance((target / PROVENANCE).read_text(encoding="utf-8", errors="replace"))
    origins: dict[str, str] = {}
    for url in fields.get(DOWNLOADS_FIELD, "").split():
        name = _download_name(url)
        if name is None:
            continue
        stem = _archive_stem(name.name)
        for path in _content_files(target):
            relative = path.relative_to(target)
            if relative.as_posix() == name.as_posix():
                origins[relative.as_posix()] = url
            elif stem and relative.parts[0] == stem:
                origins[relative.as_posix()] = f"{url}, unpacked from {name.name}"
    return origins


def cmd_manifest(args: argparse.Namespace, runner: Runner, fetch: Fetcher | None = None) -> dict[str, Any]:
    """Write or verify `MANIFEST.tsv` for entries stored without one, and optionally capture the
    page now, under a dated name so nobody mistakes it for the page as it was at download time."""
    root = store_root(args.root)
    assets = root / "assets"
    names = args.entry or ([p.name for p in sorted(assets.iterdir()) if p.is_dir()] if assets.is_dir() else [])
    records: list[dict[str, Any]] = []
    for name in names:
        target = assets / name
        if not (target / PROVENANCE).is_file():
            records.append({"entry": name, "error": "no such asset entry"})
            continue
        if args.verify:
            if not (target / MANIFEST).is_file():
                records.append({"entry": name, "error": "no MANIFEST.tsv to verify — run manifest without --verify"})
            else:
                records.append({"entry": name, "changed": _verify_manifest(target)})
            continue
        listed = write_manifest(target, infer_origins(target) if not (target / MANIFEST).is_file() else {})
        record: dict[str, Any] = {"entry": name, "files": listed}
        url = parse_provenance((target / PROVENANCE).read_text(encoding="utf-8")).get("url", "")
        if args.capture_page and is_web_url(url) and not list((target / ORIGIN_DIR).glob("page*.html")):
            fetch = fetch or polite_fetcher(batch=True, autonomous=True)
            try:
                (target / ORIGIN_DIR).mkdir(exist_ok=True)
                (target / ORIGIN_DIR / f"page-captured-{today()}.html").write_bytes(fetch(url))
                record["page"] = "captured"
            except OSError as error:
                record["page"] = f"failed: {error}"
        records.append(record)
    payload: dict[str, Any] = {"root": str(root), "records": records}
    if not args.json:
        for record in records:
            detail = record.get("error") or (
                f"{len(record['changed'])} changed" if "changed" in record else f"{record['files']} files listed"
            )
            page = f", page {record['page']}" if "page" in record else ""
            print(f"{record['entry']}: {detail}{page}")
    return payload


def _verify_manifest(target: Path) -> list[str]:
    """Paths whose hash no longer matches the manifest, or that are gone."""
    changed: list[str] = []
    for line in (target / MANIFEST).read_text(encoding="utf-8").splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) != 4:
            continue
        path = target / parts[0]
        if not path.is_file() or _sha256(path) != parts[2]:
            changed.append(parts[0])
    return changed


def _print_tally(headline: str, tally: Tally) -> None:
    counts = tally.as_dict()
    print(headline)
    print(f"  kept {counts['kept']} files, {counts['kept_mb']} MB;", end=" ")
    print(f"skipped {counts['skipped']}, {counts['skipped_mb']} MB")
    if tally.archives:
        print(f"  opened {tally.archives} nested archive(s), each unpacked beside itself as <name>{NESTED_SUFFIX}/")
    for line in tally.failed or []:
        print(f"  failed: {line}")


# --------------------------------------------------------------------------------------------
# export / import: move holdings between libraries, projects and machines
#
# Asked for 2026-12-12: "enhance it to download or copy things it already contains to other places,
# so we can put all the things we've learned into it without having to maintain it here". An
# export is a tree in the library's own layout (`<bucket>/<entry>/…`) plus `EXPORT.json` and
# `EXPORT.tsv`, so it is itself a library that `import` merges into another one. Nothing is
# converted: an entry's SOURCE.md, MANIFEST.tsv, FILES.tsv and `_origin/` travel with its files,
# which is how each file's licence and origin travel with it. Files are matched by sha256, so
# both commands are idempotent and a second run copies nothing.

EXPORT_JSON = "EXPORT.json"
EXPORT_TSV = "EXPORT.tsv"
EXPORT_TSV_HEADER = "bucket\tentry\tpath\tbytes\tsha256\tlicence"
EXPORT_NOTE = (
    "Each entry's SOURCE.md names where it came from and under what licence; per-file records are in "
    "its MANIFEST.tsv or FILES.tsv. Material marked study-only is kept to look at, never to ship."
)


@dataclass
class TransferTally:
    """What a copy did, file by file."""

    copied: int = 0
    copied_bytes: int = 0
    linked: int = 0
    kept: int = 0  # already there with the same content
    updated: int = 0  # there with other content, replaced (export, or import --overwrite)
    conflicts: list[str] | None = None  # there with other content, left alone (import)
    skipped: list[str] | None = None
    rows: list[tuple[str, int, str]] | None = None  # (path inside the entry, bytes, sha256)

    def conflict(self, line: str) -> None:
        self.conflicts = [*(self.conflicts or []), line]

    def skip(self, line: str) -> None:
        self.skipped = [*(self.skipped or []), line]

    def add(self, other: TransferTally) -> None:
        for name in ("copied", "copied_bytes", "linked", "kept", "updated"):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        self.conflicts = [*(self.conflicts or []), *(other.conflicts or [])] or None
        self.skipped = [*(self.skipped or []), *(other.skipped or [])] or None

    def as_dict(self) -> dict[str, Any]:
        return {
            "copied": self.copied,
            "copied_mb": round(self.copied_bytes / MB, 1),
            "linked": self.linked,
            "kept": self.kept,
            "updated": self.updated,
            "conflicts": list(self.conflicts or []),
            "skipped": list(self.skipped or []),
        }


def _entry_files(entry: Path, skip_git: bool) -> Iterator[tuple[str, Path]]:
    """Every regular file of a directory entry as `(path inside it, path)`; symlinks are never
    followed or copied, and `.git` is left out on request."""
    for path in sorted(entry.rglob("*")):
        relative = path.relative_to(entry)
        if path.is_symlink() or not path.is_file() or (skip_git and ".git" in relative.parts):
            continue
        yield relative.as_posix(), path


def _copy_file(source: Path, destination: Path, how: str, tally: TransferTally, on_link: Path | None) -> None:
    """One file into place, through a `.part` name for a copy so an interruption leaves nothing
    half-written. `how` is `copy`, or `link` for a hard link (copy when the volume forbids it);
    `on_link` is an earlier file in this run with identical content to link to instead."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if how == "link" or on_link is not None:
        try:
            if destination.exists():
                destination.unlink()
            os.link(on_link or source, destination)
        except OSError:
            pass  # another volume, or a filesystem with no hard links: copy instead
        else:
            tally.linked += 1
            return
    partial = destination.with_name(destination.name + ".part")
    shutil.copyfile(source, partial)
    partial.replace(destination)
    tally.copied += 1
    tally.copied_bytes += source.stat().st_size


def transfer_tree(
    source: Path,
    destination: Path,
    *,
    how: str = "copy",
    dedupe: bool = False,
    overwrite: bool = True,
    skip_git: bool = False,
    dry_run: bool = False,
    seen: dict[str, Path] | None = None,
) -> TransferTally:
    """Merge the files of one entry into another directory. A file with the same sha256 at the same
    path is left alone; one with other content is replaced when `overwrite` and reported as a
    conflict when not; a file whose content an earlier copy in this run already placed is hard
    linked to it when `dedupe`."""
    tally = TransferTally(rows=[])
    seen = seen if seen is not None else {}
    for relative, path in _entry_files(source, skip_git):
        digest = _sha256(path)
        size = path.stat().st_size
        assert tally.rows is not None
        tally.rows.append((relative, size, digest))
        target = destination.joinpath(*relative.split("/"))
        if target.is_file() and not target.is_symlink():
            if target.stat().st_size == size and _sha256(target) == digest:
                tally.kept += 1
                seen.setdefault(digest, target)
                continue
            if not overwrite:
                tally.conflict(f"{relative}: held with other content, kept")
                continue
            tally.updated += 1
        if dry_run:
            tally.copied += 1
            tally.copied_bytes += size
            continue
        twin = seen.get(digest) if dedupe and size else None
        _copy_file(path, target, how, tally, twin)
        seen.setdefault(digest, target)
    return tally


def transfer_flat(
    entry: Path, destination: Path, how: str, overwrite: bool, dry_run: bool
) -> tuple[TransferTally, list[tuple[str, int, str]]]:
    """A flat entry (a file with its .source.md beside it) into destination, by the same rules."""
    tally, rows = TransferTally(), []
    for item in (entry, provenance_path(entry)):
        if not item.is_file():
            continue
        digest, size = _sha256(item), item.stat().st_size
        rows.append((item.name, size, digest))
        place = destination / item.name
        if place.is_file() and _sha256(place) == digest:
            tally.kept += 1
        elif place.is_file() and not overwrite:
            tally.conflict(f"{item.name}: held with other content, kept")
        elif dry_run:
            tally.copied += 1
            tally.copied_bytes += size
        else:
            _copy_file(item, place, how, tally, None)
    return tally, rows


def _selected_entries(root: Path, args: argparse.Namespace) -> list[dict[str, str]]:
    """Catalog rows chosen by bucket, kind, glob (on `bucket/name` or the name), words and names."""
    rows = catalog(root)
    if args.bucket:
        bucket = _BUCKET_ALIASES.get(args.bucket, args.bucket)
        rows = [r for r in rows if r["bucket"] == bucket]
    if args.kind:
        rows = [r for r in rows if r["kind"] == args.kind]
    if args.glob:
        rows = [
            r
            for r in rows
            if any(
                fnmatch.fnmatchcase(r["name"], g) or fnmatch.fnmatchcase(f"{r['bucket']}/{r['name']}", g)
                for g in args.glob
            )
        ]
    if args.grep:
        needle = args.grep.lower()
        rows = [r for r in rows if needle in " ".join(r.values()).lower()]
    if args.entry:
        wanted = set(args.entry)
        rows = [r for r in rows if r["name"] in wanted or f"{r['bucket']}/{r['name']}" in wanted]
    return rows


def _destination_problem(destination: Path, runner: Runner) -> str:
    """Why `destination` must not receive a library's files, or "". Inside the library itself, no.
    Inside a git working tree, only when the folder is gitignored: this library's whole reason is
    to keep third-party material out of every repo's read path and history."""
    probe = destination
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    top = runner(["git", "-C", str(probe), "rev-parse", "--show-toplevel"])
    if not top.ok:
        return ""
    ignored = runner(["git", "-C", str(probe), "check-ignore", "-q", str(destination / "x")])
    if ignored.ok:
        return ""
    return (
        f"{destination} is inside the git working tree {top.out.strip()} and is not gitignored — an export would "
        "land in that repo's history. Add the folder to .gitignore first, or pass --allow-tracked"
    )


def cmd_export(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """Copy chosen entries into another directory, in the library's own layout, with a manifest."""
    root = store_root(args.root)
    if not any((args.bucket, args.kind, args.glob, args.grep, args.entry, args.all)):
        raise LibraryError("choose what to export: --bucket, --kind, --glob, --grep, --entry, or --all")
    destination = Path(args.to).expanduser()
    if destination.resolve().is_relative_to(root.resolve()):
        raise LibraryError(f"{destination} is inside the library at {root} — export to another directory")
    if not args.allow_tracked and (problem := _destination_problem(destination, runner)):
        raise LibraryError(problem)
    rows = _selected_entries(root, args)
    if not rows:
        raise LibraryError("nothing in the library matches that selection")
    how = "link" if args.link else "copy"
    total, records, seen = TransferTally(), [], {}
    manifest_rows: list[str] = []
    for row in rows:
        source = root / row["bucket"] / row["name"]
        target = destination / row["bucket"] / row["name"]
        if source.is_dir():
            part = transfer_tree(
                source, target, how=how, dedupe=args.dedupe, skip_git=args.no_git, dry_run=args.dry_run, seen=seen
            )
            files = part.rows or []
        else:  # a flat entry: the file and the provenance beside it
            part, files = transfer_flat(source, destination / row["bucket"], how, True, args.dry_run)
        total.add(part)
        records.append({**row, "files": len(files), "bytes": sum(size for _, size, _ in files)})
        manifest_rows += [f"{row['bucket']}\t{row['name']}\t{p}\t{n}\t{d}\t{row['license']}" for p, n, d in files]
    payload: dict[str, Any] = {"to": str(destination), "entries": len(records), "dry_run": bool(args.dry_run)}
    payload |= total.as_dict()
    if not args.dry_run:
        destination.mkdir(parents=True, exist_ok=True)
        previous = destination / EXPORT_JSON
        held_records = {}
        if previous.is_file():
            held_records = {
                f"{r['bucket']}/{r['name']}": r for r in json.loads(previous.read_text("utf-8")).get("entries", [])
            }
        held_records |= {f"{r['bucket']}/{r['name']}": r for r in records}
        previous.write_text(
            json.dumps(
                {"format": 1, "exported": today(), "note": EXPORT_NOTE, "entries": list(held_records.values())},
                indent=1,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        replaced = {(r["bucket"], r["name"]) for r in records}
        kept_rows = [
            line for line in _lines(destination / EXPORT_TSV)[1:] if tuple(line.split("\t")[:2]) not in replaced
        ]
        (destination / EXPORT_TSV).write_text(
            "\n".join([EXPORT_TSV_HEADER, *kept_rows, *manifest_rows]) + "\n", encoding="utf-8", newline="\n"
        )
    if not args.json:
        verb = "would copy" if args.dry_run else "copied"
        print(
            f"{len(records)} entr{'y' if len(records) == 1 else 'ies'} -> {destination}: {verb} {total.copied} "
            f"file(s) ({_mb(total.copied_bytes)}), linked {total.linked}, already there {total.kept}, "
            f"replaced {total.updated}"
        )
    return payload


def cmd_import(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:  # noqa: C901 — one command, merge rules
    """Merge an exported tree (or any library's tree) into this library. Entries it lacks are added,
    files an entry lacks are added, and a file held with other content is never overwritten unless
    asked: it is reported, so two libraries' disagreements are seen, not decided silently."""
    root = store_root(args.root)
    source = Path(args.source).expanduser()
    if not source.is_dir():
        raise LibraryError(f"{source} is not a directory")
    if source.resolve() == root.resolve():
        raise LibraryError("that is this library")
    total, imported, skipped = TransferTally(), [], []
    for bucket in BUCKETS:
        for entry in sorted((source / bucket).iterdir()) if (source / bucket).is_dir() else []:
            if entry.name.startswith(".") or entry.name.endswith(".source.md") or entry.is_symlink():
                continue
            name = entry_dir_name(entry.name) if entry.is_dir() else entry.name
            if entry.is_dir() and not (entry / PROVENANCE).is_file():
                skipped.append(f"{bucket}/{name}: no SOURCE.md, so no origin or licence to carry — not imported")
                continue
            if entry.is_file() and not provenance_path(entry).is_file():
                skipped.append(f"{bucket}/{name}: no {entry.name}.source.md — not imported")
                continue
            held = root / bucket / name
            if entry.is_dir():
                part = transfer_tree(entry, held, overwrite=args.overwrite, dry_run=args.dry_run)
            else:
                part, _ = transfer_flat(entry, root / bucket, "copy", args.overwrite, args.dry_run)
            total.add(part)
            imported.append(f"{bucket}/{name}")
    payload: dict[str, Any] = {"from": str(source), "entries": imported, "unrecorded": skipped, "dry_run": args.dry_run}
    payload |= total.as_dict()
    if imported and not args.dry_run and not args.no_index:
        cmd_index(build_parser().parse_args(["index", "--root", str(root), "--json"]), runner)
        payload["indexed"] = True
    if not args.json:
        verb = "would add" if args.dry_run else "added"
        print(
            f"{len(imported)} entr{'y' if len(imported) == 1 else 'ies'} seen: {verb} {total.copied} file(s) "
            f"({_mb(total.copied_bytes)}), already held {total.kept}, {len(total.conflicts or [])} conflict(s)"
        )
        for line in [*skipped, *(total.conflicts or [])]:
            print(f"  {line}")
    return payload


# --------------------------------------------------------------------------------------------
# roots: several libraries read as one, and written by rule

ROOTS_ENV = "RESEARCH_ROOTS_CONFIG"
ROOT_KINDS = ("primary", "bulk", "archive")
ROOT_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")
PRUNED_TSV = "PRUNED.tsv"
PRUNED_HEADER = "path\tbytes\tsha256\treason\tdate"
# Files an entry keeps whatever a prune rule says: its provenance and per-file records are what
# stops the same bytes being fetched blindly again.
PRUNE_PROTECTED = (
    *(PROVENANCE, "MANIFEST.tsv", "FILES.tsv", "TITLES.tsv", "WIKI.json", PRUNED_TSV),
    *(".wiki-continue.json", ".wiki-files-continue.json"),  # a run stopped here still resumes
)
# Commands that look across every root, and the ones that name one entry and so find its root.
ROOTS_FANOUT = frozenset({"index", "size", "check", "update"})
ROOTS_BY_ENTRY = frozenset({"update", "deepen", "reshallow", "provenance", "mode", "map", "manifest"})
ROOTS_UNROUTED = frozenset({"roots", "guide", "wiki-info", "name", "init", "move", "prune", "archive", "lens", "ask"})
CLOUD_MARKERS = ("onedrive", "dropbox", "google drive", "googledrive", "icloud", "mobile documents", "pcloud")


@dataclass(frozen=True)
class Root:
    name: str
    path: Path
    kind: str
    volume: str = ""  # the volume label the path is under, when the root was added by label
    relative: str = ""  # the path below that volume

    @property
    def online(self) -> bool:
        return self.path.is_dir()


DRIVE_LETTERS = "CDEFGHIJKLMNOPQRSTUVWXYZ"
# A network or cloud drive can leave a question open for minutes, and every command that reads the
# roots asks. A drive that has not answered by then is unknown, and is not asked again in this run.
DRIVE_ANSWER_SECONDS = 3.0
_SILENT_DRIVES: set[str] = set()


def _ask_drives(question: Callable[[Path], Any]) -> list[tuple[Path, Any]]:
    """`question` of every drive letter side by side, under one time limit, as `(drive, answer)` for
    those that answered other than None. The threads are daemons: one still waiting on its drive
    must not keep the process alive."""
    answers: dict[str, Any] = {}

    def ask(letter: str) -> None:
        answers[letter] = question(Path(f"{letter}:\\"))

    asked = {
        letter: threading.Thread(target=ask, args=(letter,), daemon=True)
        for letter in DRIVE_LETTERS
        if letter not in _SILENT_DRIVES
    }
    for thread in asked.values():
        thread.start()
    deadline = time.monotonic() + DRIVE_ANSWER_SECONDS
    for letter, thread in asked.items():
        thread.join(max(0.0, deadline - time.monotonic()))
        if thread.is_alive():
            _SILENT_DRIVES.add(letter)
            print(
                f"note: drive {letter}: did not answer within {DRIVE_ANSWER_SECONDS:g} s; taken as unknown",
                file=sys.stderr,
            )
    return [(Path(f"{letter}:\\"), answers[letter]) for letter in asked if answers.get(letter) is not None]


def _drive_label(drive: Path) -> str | None:
    # The platform as a block: the only form the Linux type check narrows `windll` by.
    if sys.platform == "win32" and drive.exists():
        buffer = ctypes.create_unicode_buffer(261)
        if ctypes.windll.kernel32.GetVolumeInformationW(str(drive), buffer, 261, None, None, None, None, 0):
            return buffer.value
    return None


def volume_labels() -> dict[str, Path]:
    """Mounted volumes by label, read only. A label two volumes share is left out: it names no one
    drive. Windows asks each drive for its label; elsewhere the mount folder's name is the label
    (/media/USER/LABEL, /mnt/LABEL, /Volumes/LABEL)."""
    seen: dict[str, list[Path]] = {}
    if WINDOWS:
        for drive, label in _ask_drives(_drive_label):
            seen.setdefault(label, []).append(drive)
    else:
        for base in ("/media", "/mnt", "/Volumes"):
            for entry in sorted(Path(base).glob("*")):
                if entry.is_dir():
                    seen.setdefault(entry.name, []).append(entry)
                    if base == "/media":  # /media/USER/LABEL
                        for child in sorted(entry.iterdir()):
                            if child.is_dir():
                                seen.setdefault(child.name, []).append(child)
    return {label: drives[0] for label, drives in seen.items() if label and len(drives) == 1}


# A module constant rather than an `os.name` test inside the functions below, so a test can pin the
# platform without patching `os` itself: `os.name` is what `pathlib` reads to decide whether `Path()`
# is a PosixPath or a WindowsPath, and patching it globally makes every path in the process unusable.
WINDOWS = os.name == "nt"
SKILL_DIR = "research-library"
_LEGACY_NOTED: set[Path] = set()


def _xdg_dir(variable: str, *default: str) -> Path:
    """`$VARIABLE/research-library`, else `~/<default>/research-library`: the Linux layout on every OS,
    Windows included (`skill-authoring-taudelta`'s table), never the platform's own `%APPDATA%`."""
    base = os.environ.get(variable)
    return (Path(base).expanduser() if base else Path.home().joinpath(*default)) / SKILL_DIR


def legacy_windows_config_dir() -> Path:
    """Where this skill kept its config on Windows until 2026-12-12: `%APPDATA%\\research-library`."""
    roaming = os.environ.get("APPDATA")
    return (Path(roaming) if roaming else Path.home() / "AppData" / "Roaming") / SKILL_DIR


def roots_config_path() -> Path:
    """Where the list of roots lives: `$RESEARCH_ROOTS_CONFIG`, else `roots.toml` in
    `$XDG_CONFIG_HOME/research-library/` (`~/.config/research-library/`) on every OS.

    A Windows machine that wrote `roots.toml` to `%APPDATA%` before 2026-12-12 keeps using that file
    while the new path is absent, with a notice naming `roots migrate`: reading past it would answer
    with no roots at all, which reads as a library that never had a second drive. The notice names
    the move rather than doing it, and nothing is ever deleted."""
    explicit = os.environ.get(ROOTS_ENV)
    if explicit:
        return Path(explicit).expanduser()
    current = _xdg_dir("XDG_CONFIG_HOME", ".config") / "roots.toml"
    legacy = legacy_windows_config_dir() / "roots.toml"
    if not WINDOWS or current.exists() or not legacy.exists():
        return current
    if legacy not in _LEGACY_NOTED:
        _LEGACY_NOTED.add(legacy)
        print(
            f"note: using {legacy}, this skill's Windows location until 2026-12-12; "
            f"`library.py roots migrate` copies it to {current} and keeps the old file",
            file=sys.stderr,
        )
    return legacy


def state_dir() -> Path:
    """Where the tool's own records live: `backup-state.json` and `catalog-cache/`.

    `$XDG_STATE_HOME/research-library/` (`~/.local/state/research-library/`) on every OS: records of
    what happened on this machine, not configuration a person edits. The catalog cache sits here and
    not under `$XDG_CACHE_HOME` because it is not safe to delete at any moment: it is the only way to
    name an entry on a root whose drive is unplugged, and it cannot be rebuilt until that drive is
    back.

    A config pinned elsewhere (`$RESEARCH_ROOTS_CONFIG`, or the legacy Windows file while it is the
    only copy) keeps its records beside it, as they always sat, so a relocated setup stays one
    folder and a test that pins the config never reaches the real home."""
    config = roots_config_path()
    if config != _xdg_dir("XDG_CONFIG_HOME", ".config") / "roots.toml":
        return config.parent
    return _xdg_dir("XDG_STATE_HOME", ".local", "state")


def _config_roots(config: Path) -> list[Root]:
    if not config.is_file():
        return []
    try:
        data = tomllib.loads(config.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise LibraryError(f"{config} is not readable TOML: {error}") from error
    roots: list[Root] = []
    for item in data.get("root", []):
        name, kind, path = str(item.get("name", "")), str(item.get("kind", "bulk")), str(item.get("path", ""))
        if not ROOT_NAME.fullmatch(name):
            raise LibraryError(f"{config}: root name {name!r} must be lower-case letters, digits, - or _")
        if kind not in ROOT_KINDS:
            raise LibraryError(f"{config}: root {name} has kind {kind!r}; one of {', '.join(ROOT_KINDS)}")
        if not path:
            raise LibraryError(f"{config}: root {name} has no path")
        volume = str(item.get("volume", ""))
        if volume:  # a path under a volume found by its label, so a changed drive letter moves nothing
            drive = volume_labels().get(volume)
            resolved = (drive / path) if drive else Path(f"<volume {volume} not connected>") / path
        else:
            resolved = Path(path).expanduser()
        roots.append(Root(name, resolved, kind, volume, path if volume else ""))
    if len({r.name for r in roots}) != len(roots):
        raise LibraryError(f"{config}: two roots share a name")
    if sum(r.kind == "primary" for r in roots) > 1:
        raise LibraryError(f"{config}: more than one root has kind primary")
    return roots


def configured_roots() -> list[Root]:
    """The ordered roots. With no config this is the one root the library always had. `$RESEARCH_HOME`
    stays the primary: it replaces the primary's path when a config names one."""
    roots = _config_roots(roots_config_path())
    home = os.environ.get("RESEARCH_HOME")
    primary = next((r for r in roots if r.kind == "primary"), None)
    if primary is None:
        if roots and not home:
            raise LibraryError(f"{roots_config_path()} names no primary root; `roots kind NAME primary` sets one")
        primary = Root("primary", library_path(None), "primary")
        roots = [primary, *roots]
    elif home:
        roots = [replace(r, path=Path(home).expanduser()) if r is primary else r for r in roots]
    return roots


def _write_roots(roots: list[Root], config: Path) -> None:
    lines = ["# research-library roots, in reading order; the first root that holds an entry wins.\n"]
    for r in roots:
        lines.append(f"\n[[root]]\nname = {json.dumps(r.name)}\nkind = {json.dumps(r.kind)}\n")
        if r.volume:
            lines.append(f"volume = {json.dumps(r.volume)}\npath = {json.dumps(r.relative)}\n")
        else:
            lines.append(f"path = {json.dumps(str(r.path))}\n")
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("".join(lines), encoding="utf-8", newline="\n")


def cloud_warning(path: Path) -> str:
    """A note when the path sits inside a cloud-synced folder, where a library's many small files
    and a clone's `.git` are synced, locked and sometimes rewritten, or "" """
    lowered = [part.lower() for part in path.parts]
    hit = next((m for m in CLOUD_MARKERS if any(m in part for part in lowered)), "")
    if not hit:
        return ""
    return f"{path} looks cloud-synced ({hit}): a sync client can lock, duplicate or evict a library's files"


def _cache_path(root: Root) -> Path:
    return state_dir() / "catalog-cache" / f"{root.name}.jsonl"


def save_cache(root: Root, rows: list[dict[str, str]]) -> None:
    """The root's last catalog, kept in `state_dir()`, so its entries can be named while it is away."""
    path = _cache_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")


def read_cache(root: Root) -> list[dict[str, str]]:
    path = _cache_path(root)
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def detect_drives() -> list[dict[str, Any]]:
    """The machine's drives and their free space, read only. Nothing is created or chosen."""
    if WINDOWS:
        return [row for _, row in _ask_drives(_windows_drive_row)]
    found = [Path("/")]
    for base in ("/mnt", "/media", "/Volumes"):
        found += [p for p in sorted(Path(base).glob("*")) if p.is_dir()]
    return [row for p in found if (row := _drive_row(p, "fixed" if p == Path("/") else "mounted"))]


def _windows_drive_row(drive: Path) -> dict[str, Any] | None:
    if sys.platform == "win32" and drive.exists():
        kinds = {2: "removable", 3: "fixed", 4: "network", 5: "optical", 6: "ram"}
        return _drive_row(drive, kinds.get(ctypes.windll.kernel32.GetDriveTypeW(str(drive)), "other"))
    return None


def _drive_row(drive: Path, kind: str) -> dict[str, Any] | None:
    try:
        usage = shutil.disk_usage(drive)
    except OSError:
        return None
    return {
        "drive": str(drive),
        "kind": kind,
        "free_gb": round(usage.free / 1024**3, 1),
        "total_gb": round(usage.total / 1024**3, 1),
    }


def _root_row(root: Root, want_size: bool) -> dict[str, Any]:
    row: dict[str, Any] = {"name": root.name, "kind": root.kind, "path": str(root.path), "online": root.online}
    if root.online:
        rows = catalog(root.path)
        save_cache(root, rows)
        row["entries"] = len(rows)
        if want_size:
            row["size_mb"] = mb(tree_size(root.path))
        try:
            usage = shutil.disk_usage(root.path)
            row["free_gb"], row["volume_gb"] = round(usage.free / 1024**3, 1), round(usage.total / 1024**3, 1)
        except OSError:
            pass
    else:
        row["entries"] = len(read_cache(root))
        row["note"] = "offline: its entries are known only from the last index"
    row["backed_up"] = backed_up_on(root)
    row["volume"] = root.volume or next(
        (label for label, drive in volume_labels().items() if root.path.is_relative_to(drive)), ""
    )
    warning = cloud_warning(root.path)
    if warning:
        row["warning"] = warning
    return row


def _copy_verified(source: Path, target: Path, dry_run: bool) -> str:
    """One file of `roots migrate`: what happened to it. A target that exists is never overwritten."""
    if target.exists():
        return "already there" if _sha256(source) == _sha256(target) else "kept the new file: the old one differs"
    if dry_run:
        return "would copy"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    if _sha256(source) != _sha256(target):
        target.unlink()
        raise LibraryError(f"{target} did not match {source} after the copy; the copy is removed, the old file kept")
    return "copied and verified"


def _roots_migrate(args: argparse.Namespace) -> dict[str, Any]:
    """`roots migrate`: copy what the old Windows location holds into the XDG directories.

    `roots.toml` and `backup.toml` go to the config directory, `backup-state.json` and the catalog
    cache to the state directory. Each copy is checked by sha256 before it counts. A file the new
    place already holds is never overwritten, and the old files are never deleted: they stay where
    they are, and the output says so."""
    if os.environ.get(ROOTS_ENV):
        raise LibraryError(f"{ROOTS_ENV} pins the config at {roots_config_path()}; there is nothing to migrate")
    old = legacy_windows_config_dir()
    config_dir, state = _xdg_dir("XDG_CONFIG_HOME", ".config"), _xdg_dir("XDG_STATE_HOME", ".local", "state")
    pairs = [(old / name, config_dir / name) for name in ("roots.toml", "backup.toml")]
    pairs.append((old / "backup-state.json", state / "backup-state.json"))
    pairs += [(f, state / "catalog-cache" / f.name) for f in sorted((old / "catalog-cache").glob("*.jsonl"))]
    # %APPDATA% was only ever this skill's place on Windows, so elsewhere there is nothing to look at.
    rows = [
        {"from": str(s), "to": str(t), "result": _copy_verified(s, t, args.dry_run)}
        for s, t in (pairs if WINDOWS else [])
        if s.is_file()
    ]
    if not args.json:
        for row in rows:
            print(f"{row['result']:<22} {row['from']}  ->  {row['to']}")
        if not rows:
            print(f"nothing to migrate: no old file under {old}" if WINDOWS else "nothing to migrate: not Windows")
        elif not args.dry_run:
            print(f"the old files are untouched under {old}; this tool never deletes them, remove them yourself")
    return {"files": rows, "old_directory": str(old), "old_files_deleted": 0}


def cmd_roots(args: argparse.Namespace, _runner: Runner) -> dict[str, Any]:  # noqa: C901 — one verb per branch
    """List, add, remove and retype the library's roots; show the drives the machine has."""
    if args.action == "migrate":
        return _roots_migrate(args)
    config = roots_config_path()
    roots = configured_roots()
    if args.action == "drives":
        drives = detect_drives()
        if not args.json:
            for d in drives:
                print(f"{d['drive']:<10} {d['kind']:<10} {d['free_gb']:>8} GB free of {d['total_gb']} GB")
            print("nothing was written or chosen; `roots add NAME PATH --kind bulk` takes the path you pick")
        return {"drives": drives}
    if args.action == "list":
        rows = [_root_row(r, not args.no_size) for r in roots]
        if not args.json:
            print(f"{config if config.is_file() else '(no config: the one default root)'}")
            for row in rows:
                state = "" if row["online"] else "  OFFLINE"
                size = f", {row['size_mb']} MB" if "size_mb" in row else ""
                free = f", {row['free_gb']} GB free" if "free_gb" in row else ""
                label = f" [{row['volume']}]" if row["volume"] else ""
                head = f"  {row['name']:<10} {row['kind']:<8} {row['entries']:>5} entries"
                backup = f"  backed up {row['backed_up']}" if row["backed_up"] else "  NOT BACKED UP"
                print(f"{head}{size}{free}{state}{backup}  {row['path']}{label}")
                if "warning" in row:
                    print(f"    warning: {row['warning']}")
        return {"config": str(config), "roots": rows}
    if not args.name:
        raise LibraryError(f"roots {args.action} needs a NAME")
    existing = next((r for r in roots if r.name == args.name), None)
    if args.action == "add":
        return _roots_add(args, roots, existing, config)
    if existing is None:
        raise LibraryError(f"no root named {args.name}; `roots list` shows them")
    if args.action == "remove":
        if existing.kind == "primary":
            raise LibraryError("the primary root is not removed; make another root primary first")
        kept = [r for r in roots if r is not existing]
        if not args.dry_run:
            _write_roots(kept, config)
        if not args.json:
            print(f"removed {args.name} from {config}; its files at {existing.path} are untouched")
        return {"removed": args.name, "files_touched": 0}
    if args.action == "first":
        reordered = [existing, *[r for r in roots if r is not existing]]
        if not args.dry_run:
            _write_roots(reordered, config)
        if not args.json:
            print(f"{args.name} is now read first: {' > '.join(r.name for r in reordered)}")
        return {"order": [r.name for r in reordered]}
    if args.action == "kind":
        if args.kind not in ROOT_KINDS:
            raise LibraryError(f"roots kind NAME --kind {'|'.join(ROOT_KINDS)}")
        if args.kind == "primary" and any(r.kind == "primary" and r is not existing for r in roots):
            raise LibraryError("another root is primary; set that one to bulk or archive first")
        updated = [replace(r, kind=args.kind) if r is existing else r for r in roots]
        if not any(r.kind == "primary" for r in updated):
            raise LibraryError("that would leave no primary root")
        if not args.dry_run:
            _write_roots(updated, config)
        if not args.json:
            print(f"{args.name} is now {args.kind}")
        return {"name": args.name, "kind": args.kind}
    raise LibraryError(f"unknown roots action {args.action}")


def _roots_add(args: argparse.Namespace, roots: list[Root], existing: Root | None, config: Path) -> dict[str, Any]:  # noqa: C901 — one branch per verb
    if existing is not None:
        raise LibraryError(f"{args.name} already exists at {existing.path}")
    if not ROOT_NAME.fullmatch(args.name):
        raise LibraryError("a root name is lower-case letters, digits, - or _")
    if not args.path:
        raise LibraryError("roots add NAME PATH: the path is yours to choose; `roots drives` shows what is there")
    volume, relative = args.volume or "", ""
    if volume:
        drive = volume_labels().get(volume)
        if drive is None:
            have = ", ".join(volume_labels()) or "none"
            raise LibraryError(f"no connected volume is labelled {volume} (or its label is shared); connected: {have}")
        relative = args.path
        path = drive / relative
    else:
        path = Path(args.path).expanduser()
    if not volume and not path.is_absolute():
        raise LibraryError(
            f"{path} is not absolute: a root is named by its full path so a changed directory moves nothing"
        )
    kind = args.kind or "bulk"
    if kind == "primary" and any(r.kind == "primary" for r in roots):
        raise LibraryError("there is a primary root already; `roots kind` changes which")
    for other in roots:
        a, b = path.resolve(), other.path.resolve()
        if a == b or a.is_relative_to(b) or b.is_relative_to(a):
            raise LibraryError(f"{path} overlaps the root {other.name} at {other.path}")
    if not path.is_dir() and not args.create:
        raise LibraryError(f"{path} does not exist; `--create` makes it with the library's four buckets")
    warning = cloud_warning(path)
    payload: dict[str, Any] = {"name": args.name, "kind": kind, "path": str(path), "volume": volume, "warning": warning}
    if args.dry_run:
        return payload
    for bucket in BUCKETS if args.create else ():
        (path / bucket).mkdir(parents=True, exist_ok=True)
    _write_roots([*roots, Root(args.name, path, kind, volume, relative)], config)
    if not args.json:
        print(f"added {args.name} ({kind}) at {path}; config {config}")
        if warning:
            print(f"warning: {warning}")
    return payload


def _fan_out(args: argparse.Namespace, roots: list[Root], runner: Runner) -> dict[str, Any]:  # noqa: C901 — one branch per verb
    """Run a listing command over every online root, one after another, and say what is offline."""
    results: dict[str, Any] = {}
    offline: list[dict[str, Any]] = []
    for root in roots:
        if not root.online:
            cached = read_cache(root)
            offline.append({"name": root.name, "path": str(root.path), "entries_on_offline_root": len(cached)})
            if not args.json:
                print(
                    f"== {root.name} ({root.kind}) is offline at {root.path}: skipped; "
                    f"{len(cached)} entries last indexed there are on an offline root"
                )
            continue
        if not args.json:
            saved = backed_up_on(root)
            print(f"== {root.name} ({root.kind}) {root.path}  [{'backed up ' + saved if saved else 'NOT BACKED UP'}]")
        sub = argparse.Namespace(**{**vars(args), "root": str(root.path)})
        results[root.name] = COMMANDS[args.command](sub, runner)
        if args.command == "index" and not (args.kind or args.grep):
            save_cache(root, results[root.name]["rows"])
    seen: dict[str, list[str]] = {}
    for root in roots:
        rows = catalog(root.path) if root.online else read_cache(root)
        for row in rows:
            seen.setdefault(f"{row['bucket']}/{row['name']}", []).append(root.name)
    same = {entry: names for entry, names in seen.items() if len(names) > 1}
    if args.command == "index" and (args.kind or args.grep) and not args.json:
        for root in roots:
            if root.online:
                continue
            needle = (args.grep or "").lower()
            for row in read_cache(root):
                if (not args.kind or args.kind in (row["bucket"], row["kind"])) and needle in " ".join(
                    row.values()
                ).lower():
                    print(f"{index_line(row)}  [on an offline root: {root.name}]")
    if same and not args.json and args.command in ("check", "index"):
        print(f"\nheld by more than one root (the first wins): {len(same)}")
        for entry, names in sorted(same.items())[:20]:
            print(f"  {entry}: {', '.join(names)}")
    combined: dict[str, Any] = {"roots": results, "offline": offline, "held_twice": same}
    for key in ("entries", "flagged", "total_mb"):
        values = [r[key] for r in results.values() if isinstance(r.get(key), int)]
        if values:
            combined[key] = sum(values)
    combined["exit"] = max((int(r.get("exit") or 0) for r in results.values()), default=0)
    combined["needs_decision"] = any(r.get("needs_decision") for r in results.values())
    return combined


def locate_entry(roots: list[Root], name: str) -> Root | None:
    """The first online root holding `name`; a plain error naming the root when only an offline one's
    last index has it."""
    for root in roots:
        if root.online:
            try:
                entry_by_name(root.path, name)
            except LibraryError:
                continue
            return root
    base = name.rsplit("/", maxsplit=1)[-1]
    for root in roots:
        if not root.online and any(row["name"] == base for row in read_cache(root)):
            raise LibraryError(f"{name} is on an offline root: {root.name} ({root.path}); connect it and retry")
    return None


def sharing_roots(root: Path) -> list[Root]:
    """The other configured roots that hold one library with `root`. A `root` that is not one of the
    configured ones is a library of its own, so it has none."""
    roots = configured_roots()
    here = root.resolve()
    others = [r for r in roots if not r.online or r.path.resolve() != here]
    return others if len(others) < len(roots) else []


def _url_identity(url: str) -> str:
    try:
        return canonical_url(url)
    except ValueError:  # a port that is no number: the text is its own identity
        return url


def held_urls(root: Path, bucket: str) -> dict[str, Path]:
    """Each URL this bucket already holds, to the entry holding it, `root` before the other roots."""
    found: dict[str, Path] = {}
    for base in (root, *(r.path for r in sharing_roots(root) if r.online)):
        for entry in sorted((base / bucket).glob("*")):
            if not entry.is_dir():
                continue
            fields = _fields(entry)
            for key in ("original-url", "url"):
                if url := fields.get(key, ""):
                    _ = found.setdefault(_url_identity(url), entry)
    return found


def held_entry(root: Path, bucket: str, name: str, url: str = "", urls: dict[str, Path] | None = None) -> Path:
    """Where this item already is, else where it would go under `root`.

    The library keeps one copy of each item (the user, 2026-12-13), so a command that fetches asks
    here first: the same name in this bucket of any root, then, when `url` is given, the same URL
    under any name. Its caller then does what it does for an entry that is already there. An offline
    root answers from its last catalog, and holding the item there is an error that names it.
    """
    target = root / bucket / name
    if target.exists():
        return target
    others = sharing_roots(root)
    for other in others:
        if other.online and (other.path / bucket / name).exists():
            return other.path / bucket / name
    identity = _url_identity(url) if url else ""
    if identity and (found := (held_urls(root, bucket) if urls is None else urls).get(identity)):
        return found
    for other in others:
        if other.online:
            continue
        for row in read_cache(other):
            same = row.get("name") == name or (identity and _url_identity(row.get("url", "")) == identity)
            if row.get("bucket") == bucket and same:
                raise LibraryError(
                    f"{bucket}/{row.get('name')} is held on an offline root: {other.name} ({other.path}); "
                    "connect it and retry"
                )
    return target


def dispatch(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:  # noqa: C901 — routing is one decision list
    """Choose the root or roots a command works on, then run it. Writes go to one root: the one named
    by `--root NAME`, the bulk root for `--bulk` (and for `wiki --images`), else the primary. An entry
    named on the command line is looked up across every root, first match winning."""
    command = args.command
    if command in ROOTS_UNROUTED or not hasattr(args, "root"):
        return COMMANDS[command](args, runner)
    roots = configured_roots()
    by_name = {r.name: r for r in roots}
    if args.root and args.root not in by_name:
        return COMMANDS[command](args, runner)  # a path, as before
    target = by_name.get(args.root) if args.root else None
    if target is None and getattr(args, "bulk", False):
        target = next((r for r in roots if r.kind == "bulk"), None)
        if target is None:
            raise LibraryError("--bulk: no root has kind bulk; `roots add NAME PATH --kind bulk` adds one")
    if target is None and command == "wiki" and getattr(args, "images", False) and not getattr(args, "dry_run", False):
        target = next((r for r in roots if r.kind == "bulk" and r.online), None)
        if target is not None and not args.json:
            print(f"note: wiki files are large; writing to the bulk root {target.name} ({target.path})")
    if target is None and command in ROOTS_BY_ENTRY:
        wanted = getattr(args, "entry", None)
        names = [wanted] if isinstance(wanted, str) else list(wanted or [])
        homes = {}
        for name in names:
            if Path(name).is_absolute():
                continue
            home = locate_entry(roots, name)
            if home is not None:
                homes.setdefault(home.name, []).append(name)
        if len(homes) == 1:
            target = by_name[next(iter(homes))]
        elif len(homes) > 1:
            parts = {}
            for rootname, entries in homes.items():
                sub = argparse.Namespace(**{**vars(args), "root": str(by_name[rootname].path), "entry": entries})
                parts[rootname] = COMMANDS[command](sub, runner)
            return {"roots": parts}
    if target is None and command in ROOTS_FANOUT and len(roots) > 1 and not getattr(args, "entry", None):
        return _fan_out(args, roots, runner)
    chosen = target or next(r for r in roots if r.kind == "primary")
    if not chosen.online and command != "init":
        raise LibraryError(f"root {chosen.name} is offline: {chosen.path} is not there; connect it or choose another")
    args.root = str(chosen.path)
    payload = COMMANDS[command](args, runner)
    if command == "index" and not (args.kind or args.grep):
        save_cache(chosen, payload["rows"])
    if command == "check" and not args.json and not backed_up_on(chosen):
        print(f"\nbackup: {chosen.name} is NOT BACKED UP (library.py guide backup)")
    return payload


def _entry_path(root: Path, name: str) -> Path:
    """An entry, directory or flat file, given as `<name>` or `<bucket>/<name>`."""
    bucket, _, rest = name.partition("/")
    wanted = [(bucket, rest)] if rest and bucket in BUCKETS else [(b, name) for b in BUCKETS]
    found = [root / b / n for b, n in wanted if (root / b / n).exists()]
    if len(found) != 1:
        raise LibraryError(f"{name}: {'no such entry' if not found else 'in several buckets; name the bucket'}")
    return found[0]


def _same_volume(a: Path, b: Path) -> bool:
    """Whether a rename between the two cannot cross a drive: hard links and renames work only here."""
    return a.stat().st_dev == b.stat().st_dev


def _remove_tree(path: Path) -> None:
    def writable(function: Any, target: str, _info: Any) -> None:
        Path(target).chmod(0o700)  # git's objects are read-only on Windows
        function(target)

    if path.is_dir():
        shutil.rmtree(path, onerror=writable)
    else:
        path.unlink()


def cmd_move(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:  # noqa: C901 — one branch per verb
    """Move one entry from the root that holds it to another root, with its SOURCE.md and manifests."""
    roots = configured_roots()
    by_name = {r.name: r for r in roots}
    if args.to not in by_name:
        raise LibraryError(f"no root named {args.to}; one of {', '.join(by_name)}")
    destination = by_name[args.to]
    if not destination.online:
        raise LibraryError(f"root {args.to} is offline: {destination.path}")
    if args.source:
        if args.source not in by_name or not by_name[args.source].online:
            raise LibraryError(f"--from {args.source}: not a root, or offline")
        home: Root | None = by_name[args.source]
    else:
        home = locate_entry(roots, args.entry.split("/")[-1] if "/" in args.entry else args.entry)
    if home is None:
        raise LibraryError(f"{args.entry}: no such entry in any online root")
    if home.name == destination.name:
        raise LibraryError(f"{args.entry} is already in {destination.name}")
    source = _entry_path(home.path, args.entry)
    bucket = source.parent.name
    target = destination.path / bucket / source.name
    payload: dict[str, Any] = {"entry": f"{bucket}/{source.name}", "from": home.name, "to": destination.name}
    if target.exists():
        raise LibraryError(
            f"{destination.name} already holds {bucket}/{source.name}; remove one first, or `check` shows both"
        )
    same_volume = _same_volume(source, destination.path)
    payload["method"] = "rename" if same_volume else "copy, verify, delete"
    if args.dry_run:
        payload["bytes"] = tree_size(source) if source.is_dir() else source.stat().st_size
        if not args.json:
            route = f"from {home.name} to {destination.name}"
            print(f"would move {payload['entry']} {route} ({payload['method']}, {mb(payload['bytes'])} MB)")
        return payload
    (destination.path / bucket).mkdir(exist_ok=True)
    if same_volume:
        source.replace(target)
        if source.suffix and provenance_path(source).is_file():  # a flat entry's record beside it
            provenance_path(source).replace(provenance_path(target))
    else:
        if source.is_dir():
            tally = transfer_tree(source, target, overwrite=False)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            tally, _ = transfer_flat(source, target.parent, "copy", False, False)
        if tally.conflicts:
            raise LibraryError("not moved, the source is kept: " + "; ".join(tally.conflicts))
        _remove_tree(source)
        if not source.is_dir() and provenance_path(source).is_file():
            provenance_path(source).unlink()
    for root in (home, destination):
        index_args = argparse.Namespace(root=str(root.path), kind=None, grep=None, json=True)
        save_cache(root, cmd_index(index_args, runner)["rows"])
    if not args.json:
        print(f"moved {payload['entry']} from {home.name} to {destination.name} ({payload['method']})")
    return payload


def _prune_rules(args: argparse.Namespace) -> tuple[list[str], list[str], set[str]]:
    """Keep globs, drop globs and an explicit keep list, from the options and a rules file. A rules
    file has one rule a line: `keep GLOB`, `drop GLOB`, `list FILE` (paths, one a line); `#` comments."""
    keep, drop = list(args.keep or []), list(args.drop or [])
    rules: list[tuple[str, str]] = [("list", args.keep_list)] if args.keep_list else []
    if args.rules:
        for line in Path(args.rules).read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                verb, _, value = line.strip().partition(" ")
                rules.append((verb, value.strip()))
    listed: set[str] = set()
    for verb, value in rules:
        if verb == "keep" and value:
            keep.append(value)
        elif verb == "drop" and value:
            drop.append(value)
        elif verb == "list" and value:
            lines = Path(value).read_text(encoding="utf-8").splitlines()
            listed |= {ln.strip().replace("\\", "/") for ln in lines if ln.strip()}
        else:
            raise LibraryError(f"rules: {verb} {value}".strip() + " is not `keep GLOB`, `drop GLOB` or `list FILE`")
    return keep, drop, listed


def _glob_hit(relative: str, patterns: list[str]) -> bool:
    return any(
        fnmatch.fnmatchcase(relative, p) or ("/" not in p and fnmatch.fnmatchcase(relative.rsplit("/", 1)[-1], p))
        for p in patterns
    )


def cmd_prune(args: argparse.Namespace, _runner: Runner) -> dict[str, Any]:  # noqa: C901 — one branch per verb
    """Delete what an entry does not need to keep, and write down what was dropped and why."""
    roots = configured_roots()
    by_name = {r.name: r for r in roots}
    if args.root:
        root = by_name[args.root].path if args.root in by_name else store_root(args.root)
    else:
        home = locate_entry(roots, args.entry.split("/")[-1])
        root = home.path if home else store_root(None)
    entry = _entry_path(root, args.entry)
    if not entry.is_dir() or (entry / ".git").exists():
        raise LibraryError(f"{args.entry}: prune works on a directory entry that is not a git clone")
    keep, drop, listed = _prune_rules(args)
    if not (keep or drop or listed or args.drop_all):
        raise LibraryError("prune needs a rule: --keep, --drop, --keep-list, --rules or --drop-all")
    have_keep = bool(keep or listed)
    reason = args.reason or ("drop-all" if args.drop_all else "pruned by rule")
    dropped: list[tuple[str, Path, int]] = []
    kept = kept_bytes = 0
    for relative, path in _entry_files(entry, skip_git=True):
        size = path.stat().st_size
        protected = relative in PRUNE_PROTECTED or relative.startswith("_origin/")
        wanted = protected or (
            not args.drop_all
            and not _glob_hit(relative, drop)
            and (not have_keep or relative in listed or _glob_hit(relative, keep))
        )
        if wanted:
            kept += 1
            kept_bytes += size
        else:
            dropped.append((relative, path, size))
    total = sum(size for _, _, size in dropped)
    payload: dict[str, Any] = {
        "entry": args.entry, "root": str(root), "dropped": len(dropped), "dropped_mb": round(total / MB, 1),
        "kept": kept, "kept_mb": round(kept_bytes / MB, 1), "reason": reason, "dry_run": args.dry_run,
    }  # fmt: skip
    if args.dry_run:
        payload["sample"] = [relative for relative, _, _ in dropped[:20]]
        if not args.json:
            would = f"drop {len(dropped)} files ({payload['dropped_mb']} MB), keep {kept} ({payload['kept_mb']} MB)"
            print(f"{args.entry}: would {would}")
            for relative in payload["sample"]:
                print(f"  drop {relative}")
        return payload
    record = entry / PRUNED_TSV
    fresh = not record.is_file()
    stamp = today()
    with record.open("a", encoding="utf-8", newline="\n") as handle:
        if fresh:
            handle.write(PRUNED_HEADER + "\n")
        for relative, path, size in dropped:
            handle.write(f"{relative}\t{size}\t{_sha256(path)}\t{reason}\t{stamp}\n")
            path.unlink()
    for directory in sorted((p for p in entry.rglob("*") if p.is_dir()), key=lambda p: -len(p.parts)):
        if not any(directory.iterdir()):
            directory.rmdir()
    with (entry / PROVENANCE).open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(
            f"pruned: {stamp}; {len(dropped)} files, {payload['dropped_mb']} MB dropped ({reason}); see {PRUNED_TSV}\n"
        )
    if not args.json:
        done = f"dropped {len(dropped)} files ({payload['dropped_mb']} MB), kept {kept}"
        print(f"{args.entry}: {done}; recorded in {PRUNED_TSV}")
    return payload


def cmd_archive(args: argparse.Namespace, runner: Runner) -> dict[str, Any]:
    """Pull something large into the bulk root by the command that already does it: `wiki --images`
    for a wiki, `asset` for a file or archive."""
    target = args.target
    kind = args.kind or (
        "asset"
        if re.search(r"\.(zip|tar|tgz|7z|gz|bz2|xz)\b", target, re.IGNORECASE) or Path(target).exists()
        else "wiki"
    )
    extra = shlex.split(args.args or "")
    argv = ["wiki", target, "--images", "--bulk"] if kind == "wiki" else ["asset", target, "--bulk"]
    if args.dry_run and kind == "wiki":
        argv.append("--dry-run")
    parsed = build_parser().parse_args([*argv, *extra, *(["--json"] if args.json else [])])
    if not args.json:
        print(f"archive: library.py {' '.join(argv)} {' '.join(extra)}".rstrip())
    return dispatch(parsed, runner)


# --------------------------------------------------------------------------------------------
# lenses: one project's interests, asked of every root


LENS_DIR = ".research"
INTEREST_JSONL = "INTEREST.jsonl"
ASK_STOPWORDS = frozenset({"a", "an", "the", "for", "of", "and", "in", "to", "my", "our", "any", "stuff", "type", "on"})
ASK_NEXT = (
    "library.py page <article URL>  |  library.py screenshots <store page>  |  "
    "library.py wiki-info <wiki URL>  |  library.py discover <index URL>"
)


@dataclass(frozen=True)
class Lens:
    name: str
    about: str
    keywords: tuple[str, ...]
    include: tuple[str, ...]
    exclude: tuple[str, ...]
    wants: tuple[str, ...]
    path: Path
    checkout: str = ""  # what clones added from this project keep (`CHECKOUT_MODES`)


def _lens_file(directory: Path, name: str) -> Path:
    return directory / LENS_DIR / f"lens-{name}.toml"


def load_lens(path: Path) -> Lens:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise LibraryError(f"{path} is not a readable lens file: {error}") from error
    name = str(data.get("name") or path.stem.removeprefix("lens-"))
    checkout = str(data.get("checkout", ""))
    if checkout and checkout not in CHECKOUT_MODES:
        raise LibraryError(f"{path}: checkout is {checkout!r}; say one of {', '.join(CHECKOUT_MODES)}")
    listed = {
        k: tuple(str(v).lower() if k == "keywords" else str(v) for v in data.get(k, []))
        for k in ("keywords", "include", "exclude", "wants")
    }
    return Lens(
        name,
        str(data.get("about", "")),
        listed["keywords"],
        listed["include"],
        listed["exclude"],
        listed["wants"],
        path,
        checkout,
    )


def project_checkout(start: Path | None = None) -> tuple[str, Path | None]:
    """What the project here asks its clones to keep, and the lens that says so, or ("", None):
    the lenses of the nearest directory at or above this one that has any; with several, the one
    that keeps most."""
    here = (start or Path.cwd()).resolve()
    for directory in (here, *here.parents):
        if files := sorted((directory / LENS_DIR).glob("lens-*.toml")):
            asked = [(lens.checkout, lens.path) for lens in map(load_lens, files) if lens.checkout]
            return max(asked, key=lambda found: CHECKOUT_MODES.index(found[0]), default=("", None))
    return "", None


def find_lens(name: str | None, start: Path | None = None) -> Lens:
    """A lens by name or file path, or the only lens found walking up from the current directory."""
    if name and Path(name).is_file():
        return load_lens(Path(name))
    here = (start or Path.cwd()).resolve()
    found: list[Path] = []
    for directory in (here, *here.parents):
        folder = directory / LENS_DIR
        if folder.is_dir():
            found += sorted(folder.glob("lens-*.toml"))
        if found and not name:
            break
    if name:
        match = [p for p in found if p.stem == f"lens-{name}"]
        if not match:
            raise LibraryError(f"no lens named {name}: `lens init {name}` writes {LENS_DIR}/lens-{name}.toml here")
        return load_lens(match[0])
    if not found:
        raise LibraryError("no lens file found above here; `lens init NAME` makes one, or pass --lens NAME")
    if len(found) > 1:
        raise LibraryError(
            "several lenses here, name one with --lens: " + ", ".join(p.stem.removeprefix("lens-") for p in found)
        )
    return load_lens(found[0])


def _entry_key(row: dict[str, str]) -> str:
    return f"{row['bucket']}/{row['name']}"


def _row_text(row: dict[str, str]) -> str:
    return " ".join(str(v) for v in row.values()).lower()


def _glob_entry(key: str, name: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatchcase(key, p) or fnmatch.fnmatchcase(name, p) for p in patterns)


def read_interest(root: Path, lens: str | None = None) -> list[dict[str, Any]]:
    path = root / INTEREST_JSONL
    if not path.is_file():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [r for r in rows if lens is None or r.get("lens") == lens]


def write_interest(root: Path, lens: str, rows: list[dict[str, Any]]) -> None:
    others = [r for r in read_interest(root) if r.get("lens") != lens]
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [*others, *rows])
    (root / INTEREST_JSONL).write_text(text, encoding="utf-8", newline="\n")


def lens_members(lens: Lens, rows: list[dict[str, str]], tagged: dict[str, str]) -> list[dict[str, Any]]:
    """Entries of interest: tagged by hand (and not untagged), or matching an include glob and no
    exclude glob. Keywords never admit an entry by themselves: `lens suggest` shows them first."""
    members: list[dict[str, Any]] = []
    for row in rows:
        key = _entry_key(row)
        mark = tagged.get(key)
        if mark == "untagged":
            continue
        if mark == "tagged":
            members.append({"lens": lens.name, "entry": key, "how": "tagged"})
        elif _glob_entry(key, row["name"], lens.include) and not _glob_entry(key, row["name"], lens.exclude):
            members.append({"lens": lens.name, "entry": key, "how": "auto"})
    return members


def backed_up_on(root: Root) -> str:
    """The date of the last verified backup that covers this root, from the backup tool's state file,
    or "" when none is recorded."""
    state = state_dir() / "backup-state.json"
    try:
        data = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    entry = data.get("sources", {}).get(str(root.path.resolve()).casefold())
    return str(entry.get("verified", "")) if isinstance(entry, dict) else ""


def _root_rows(root: Root) -> list[dict[str, str]]:
    return catalog(root.path) if root.online else read_cache(root)


def _lens_roots(args: argparse.Namespace) -> list[Root]:
    roots = configured_roots()
    if args.root:
        roots = [r for r in roots if r.name == args.root]
        if not roots:
            raise LibraryError(f"no root named {args.root}")
    return roots


def _has(text: str, term: str) -> bool:
    """A word in a row's text, a plural taken as its singular (`cutaways` finds `cutaway`)."""
    return term in text or (len(term) > 3 and term.endswith("s") and term[:-1] in text)


def _terms(text: str) -> list[str]:
    words = [w for w in re.split(r"[^\w+-]+", text.lower()) if len(w) > 1 and w not in ASK_STOPWORDS]
    return list(dict.fromkeys(words))


def _state(root: Root) -> str:
    saved = backed_up_on(root)
    return f"{'online' if root.online else 'OFFLINE'}, {'backed up ' + saved if saved else 'NOT BACKED UP'}"


def cmd_ask(args: argparse.Namespace, _runner: Runner) -> dict[str, Any]:  # noqa: C901 — one question, several outputs
    """Does the library hold this? Held entries with their root, then what is not held."""
    terms = _terms(args.question)
    if not terms:
        raise LibraryError("ask needs words to look for")
    lens = find_lens(args.lens) if args.lens or not args.all else None
    roots = _lens_roots(args)
    hits: list[dict[str, Any]] = []
    seen: set[str] = set()
    pool: list[tuple[Root, dict[str, str], bool]] = []
    interest_missing: list[str] = []
    for root in roots:
        rows = _root_rows(root)
        member_keys: set[str] | None = None
        if lens is not None:
            saved = read_interest(root.path, lens.name) if root.online else []
            if saved:
                member_keys = {r["entry"] for r in saved if r["how"] != "untagged"}
            else:
                member_keys = {m["entry"] for m in lens_members(lens, rows, {})}
                if root.online and rows:
                    interest_missing.append(root.name)
        for row in rows:
            key = _entry_key(row)
            in_lens = member_keys is None or key in member_keys
            if lens is not None and not in_lens and not args.all:
                continue
            if key in seen:
                continue
            seen.add(key)
            pool.append((root, row, in_lens))
    for root, row, in_lens in pool:
        text = _row_text(row)
        matched = [t for t in terms if _has(text, t)]
        if len(matched) == len(terms):
            hits.append(
                {
                    "entry": _entry_key(row),
                    "root": root.name,
                    "online": root.online,
                    "backed_up": backed_up_on(root),
                    "kind": row.get("kind", ""),
                    "licence": row.get("license", row.get("licence", "")),
                    "url": row.get("url", ""),
                    "matched": matched,
                    "in_lens": in_lens,
                }
            )
    counts = {t: sum(_has(_row_text(row), t) for _, row, _ in pool) for t in terms}
    gaps = [{"word": t, "entries": n} for t, n in counts.items() if n <= 1 and (not hits or n == 0)]
    payload: dict[str, Any] = {
        "lens": lens.name if lens else None,
        "asked": args.question,
        "terms": terms,
        "hits": hits,
        "gaps": gaps,
        "offline": [r.name for r in roots if not r.online],
        "interest_index_missing": interest_missing,
        "next": ASK_NEXT,
    }
    if args.json:
        return payload
    head = f"lens {lens.name} ({lens.path.parent.name}/{lens.path.name}): " if lens else "no lens: whole library, "
    print(f"{head}{len(roots)} roots read, {len(payload['offline'])} offline\nasked: {args.question}\n")
    print(f"held ({len(hits)})")
    for hit in hits:
        saved = f"backed up {hit['backed_up']}" if hit["backed_up"] else "NOT BACKED UP"
        place = f"{hit['root']} ({'online' if hit['online'] else 'OFFLINE'}, {saved})"
        outside = "  [outside lens]" if not hit["in_lens"] else ""
        print(f"  {hit['entry']}  {place}  {hit['kind']}  {hit['licence']}{outside}")
        print(f"      matches: {', '.join(hit['matched'])}")
        if not hit["online"]:
            print(f"      connect the root {hit['root']} to read it")
    if not hits:
        print("  nothing matches every word")
    if gaps or not hits:
        print("\nnot held")
        for gap in gaps:
            what = "matches no entry" if gap["entries"] == 0 else "is in only one entry"
            print(f'  "{gap["word"]}" {what}')
        print(f"  next: {ASK_NEXT}")
    if interest_missing:
        names = ", ".join(interest_missing)
        print(f"\n(no interest index at root {names}: answered from the lens rules; `lens index` writes it)")
    return payload


def _lens_args(args: argparse.Namespace) -> Lens:
    return find_lens(args.lens)


def cmd_lens(args: argparse.Namespace, _runner: Runner) -> dict[str, Any]:  # noqa: C901 — one branch per verb
    """init, show, index, suggest, tag, untag, members and report for a project's lens."""
    action = args.action
    if action == "init":
        if not args.names:
            raise LibraryError("lens init NAME")
        name = args.names[0]
        path = _lens_file(Path.cwd(), name)
        if path.exists():
            raise LibraryError(f"{path} exists; edit it")

        def array(values: list[str] | None) -> str:
            return "[" + ", ".join(json.dumps(v) for v in values or []) + "]"

        keywords = [k.strip() for k in (args.keywords or "").split(",") if k.strip()]
        checkout = f"checkout = {json.dumps(args.checkout)}\n" if args.checkout else ""
        path.parent.mkdir(exist_ok=True)
        path.write_text(
            f"name = {json.dumps(name)}\nabout = {json.dumps(args.about or '')}\nkeywords = {array(keywords)}\n"
            f"include = {array(args.include)}\nexclude = {array(args.exclude)}\nwants = {array(args.want)}\n{checkout}",
            encoding="utf-8",
            newline="\n",
        )
        if not args.json:
            print(f"wrote {path} (edit it freely)")
        return {"written": str(path)}
    lens = _lens_args(args)
    if action == "show":
        payload = {"lens": lens.name, "file": str(lens.path), "keywords": lens.keywords, "include": lens.include,
                   "exclude": lens.exclude, "wants": lens.wants, "checkout": lens.checkout}  # fmt: skip
        if not args.json:
            print(json.dumps(payload, indent=1))
        return payload
    roots = _lens_roots(args)
    if action in ("tag", "untag"):
        if not args.names:
            raise LibraryError(f"lens {action} ENTRY...")
        tagged: dict[str, list[str]] = {}
        for name in args.names:
            home = locate_entry(roots, name.split("/")[-1])
            if home is None:
                raise LibraryError(f"{name}: no such entry in any online root")
            key = f"{_entry_path(home.path, name).parent.name}/{_entry_path(home.path, name).name}"
            tagged.setdefault(home.name, []).append(key)
        by_name = {r.name: r for r in roots}
        for root_name, keys in tagged.items():
            current = [r for r in read_interest(by_name[root_name].path, lens.name) if r["entry"] not in keys]
            how = "tagged" if action == "tag" else "untagged"
            write_interest(
                by_name[root_name].path,
                lens.name,
                [*current, *({"lens": lens.name, "entry": k, "how": how} for k in keys)],
            )
        if not args.json:
            done = "tagged" if action == "tag" else "untagged"
            print(f"{done} {sum(map(len, tagged.values()))} entries for lens {lens.name}")
        return {"lens": lens.name, "action": action, "entries": tagged}
    if action in ("index", "members", "suggest", "report"):
        return _lens_over_roots(args, lens, roots)
    raise LibraryError(f"unknown lens action {action}")


def _lens_over_roots(args: argparse.Namespace, lens: Lens, roots: list[Root]) -> dict[str, Any]:  # noqa: C901 — one pass per verb
    action = args.action
    per_root: list[dict[str, Any]] = []
    out: dict[str, Any] = {"lens": lens.name, "roots": per_root}
    all_rows: list[dict[str, str]] = []
    for root in roots:
        rows = _root_rows(root)
        all_rows += rows
        saved = read_interest(root.path, lens.name) if root.online else []
        tagged = {r["entry"]: r["how"] for r in saved if r["how"] in ("tagged", "untagged")}
        members = lens_members(lens, rows, tagged)
        keys = {m["entry"] for m in members}
        info: dict[str, Any] = {"root": root.name, "online": root.online, "entries": len(rows), "members": sorted(keys)}
        if root.online:
            info["bytes"] = sum(tree_size(root.path / k) for k in keys if (root.path / k).is_dir())
        per_root.append(info)
        if action == "index" and root.online and not args.dry_run:
            write_interest(
                root.path,
                lens.name,
                [
                    *members,
                    *({"lens": lens.name, "entry": e, "how": "untagged"} for e, h in tagged.items() if h == "untagged"),
                ],
            )
        if action == "suggest":
            suggestions = []
            for row in rows:
                key = _entry_key(row)
                found = [k for k in lens.keywords if k in _row_text(row)]
                if found and key not in keys and tagged.get(key) != "untagged":
                    suggestions.append({"entry": key, "matched": found})
            info["suggested"] = suggestions
            if args.apply and root.online and suggestions:
                added = [{"lens": lens.name, "entry": s["entry"], "how": "tagged"} for s in suggestions]
                write_interest(root.path, lens.name, [*read_interest(root.path, lens.name), *added])
    if args.json:
        if action == "report":
            out |= _lens_report(lens, roots, per_root, all_rows)
        return out
    if action == "members":
        for info in per_root:
            for key in info["members"]:
                print(f"{info['root']}\t{key}")
    elif action in ("index", "suggest"):
        verb = "would be" if getattr(args, "dry_run", False) else "are"
        for info in per_root:
            state = "online" if info["online"] else "OFFLINE (last catalog)"
            size = f"   {round(info.get('bytes', 0) / 1024**3, 2)} GB" if info["online"] else ""
            line = f"root {info['root']:<10} {state:<22} {info['entries']:>5} entries read"
            print(f"{line} {len(info['members']):>4} {verb} of interest{size}")
            for s in info.get("suggested", []):
                print(f"  + {s['entry']}  (matches: {', '.join(s['matched'])})")
        if action == "suggest":
            print(f"\nlens suggest --lens {lens.name} --apply   to add them (as tagged)")
    else:
        report = _lens_report(lens, roots, per_root, all_rows)
        out |= report
        total = sum(len(i["members"]) for i in per_root)
        print(f"of interest: {total} entries, {round(sum(i.get('bytes', 0) for i in per_root) / 1024**3, 2)} GB")
        for root, info in zip(roots, per_root, strict=True):
            print(f"  {root.name:<10} {len(info['members']):>4} entries   {_state(root)}")
        print("\nwants (lens file)                          held")
        for want in report["wants"]:
            tail = "" if want["held"] else "   GAP  next: " + ASK_NEXT.split("  |  ", maxsplit=1)[0]
            print(f"  {want['want']:<40} {want['held']:>4}{tail}")
    return out


def _lens_report(
    lens: Lens, roots: list[Root], per_root: list[dict[str, Any]], rows: list[dict[str, str]]
) -> dict[str, Any]:
    wants = []
    for want in lens.wants:
        terms = _terms(want)
        held = sum(all(_has(_row_text(row), t) for t in terms) for row in rows)
        wants.append({"want": want, "held": held, "gap": held == 0})
    state = [{"root": r.name, "online": r.online, "backed_up": backed_up_on(r)} for r in roots]
    return {"wants": wants, "state": state}


# --------------------------------------------------------------------------------------------
# cli


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output")
    common.add_argument(
        "--root", help="the library root: a path, or a root's name from `roots list` (default: the primary root)"
    )
    common.add_argument(
        "--bulk", action="store_true", help="write to the bulk root (`roots add NAME PATH --kind bulk`)"
    )

    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[common],
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    name = subparsers.add_parser("name", parents=[common], help="the entry name a URL maps to")
    name.add_argument("url", nargs="?", help="repo URL in any of the usual spellings")
    name.add_argument("--from-clone", help="read the name from an existing clone's own origin remote")

    add = subparsers.add_parser("add", parents=[common], help="clone a repo into the library and record it")
    add.add_argument(
        "url", help="a repository URL, or a package: pypi:<name>, npm:<name>, crates:<name>, each optionally @<version>"
    )
    add.add_argument("--kind", default="repo-clone", choices=KINDS)
    add.add_argument("--ref", help="what to record as ref (default: the cloned branch and short sha)")
    add.add_argument("--note", help="only when non-obvious, per the store's README")
    add.add_argument("--depth", type=int, default=1, help="clone this many commits (default: 1)")
    add.add_argument("--full", action="store_true", help="clone the whole history; recorded as depth: full")
    add.add_argument(
        "--min",
        type=int,
        default=PROBLEMATIC_MB,
        metavar="MB",
        help="with --all-files, the host-reported size that makes this a question",
    )
    add.add_argument("--yes", action="store_true", help="clone without asking the host how big it is")
    add.add_argument("--dry-run", action="store_true", help="print the clone and the provenance file, write nothing")
    add.add_argument(
        "--update", action="store_true", help="when the repo is already here, refresh it (as `update` would) instead"
    )
    text = add.add_mutually_exclusive_group()
    text.add_argument(
        "--text-only",
        action="store_true",
        help=f"skip the file types a grep skips anyway (the default; a lens or {TEXT_ONLY_ENV}=0 changes it)",
    )
    text.add_argument("--all-files", action="store_true", help="check out every file, images and binaries included")
    text.add_argument(
        "--images", action="store_true", help="text-only plus image files (sprites, palettes), never video or audio"
    )

    mode = subparsers.add_parser(
        "mode",
        parents=[common],
        help="switch a clone between text-only, --images and --all-files (none: what the project's lens asks)",
    )
    mode.add_argument("entry")
    chosen = mode.add_mutually_exclusive_group()
    chosen.add_argument("--text-only", action="store_true")
    chosen.add_argument("--images", action="store_true")
    chosen.add_argument("--all-files", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    add.add_argument("--license", help="the licence, recorded in SOURCE.md; worth it for a repo kept for its assets")

    size = subparsers.add_parser("size", parents=[common], help="what the library costs, biggest entry first")
    size.add_argument(
        "--min",
        type=int,
        default=PROBLEMATIC_MB,
        metavar="MB",
        help=f"report entries at or above this (default: {PROBLEMATIC_MB}; 0 for all)",
    )
    size.add_argument(
        "--ungreppable",
        action="store_true",
        help="also measure what no text search can read (reads every file; ~3s on a 3 GB library)",
    )

    update = subparsers.add_parser("update", parents=[common], help="refresh clones at their intended depth")
    update.add_argument("entry", nargs="*", help="entry names (default: every clone under repos/)")
    update.add_argument("--dry-run", action="store_true", help="print what each entry would run")
    update.add_argument(
        "--workers", type=int, default=CHECK_WORKERS, help=f"clones refreshed at once (default {CHECK_WORKERS})"
    )
    update.add_argument(
        "--pages",
        action="store_true",
        help="refresh page entries under pages/ instead, conditionally (ETag, Last-Modified, then the text's hash)",
    )
    update.add_argument(
        "--stale",
        type=int,
        metavar="DAYS",
        help="with --pages, only pages due: past their own refresh: cadence, else DAYS since last checked",
    )

    deepen = subparsers.add_parser("deepen", parents=[common], help="fetch more history for one entry, and record it")
    deepen.add_argument("entry")
    deepen.add_argument("--depth", type=int, default=100, help="commits to add (default: 100)")
    deepen.add_argument("--full", action="store_true", help="unshallow completely")
    deepen.add_argument("--dry-run", action="store_true")

    flatten = subparsers.add_parser("reshallow", parents=[common], help="return one entry to a depth-1 footprint")
    flatten.add_argument("entry")
    flatten.add_argument("--force", action="store_true", help="proceed on a detached HEAD, whose tags may be the point")
    flatten.add_argument("--dry-run", action="store_true")

    prov = subparsers.add_parser("provenance", parents=[common], help="write an entry's provenance file")
    prov.add_argument("entry", help="path to the entry, absolute or relative to the library root")
    prov.add_argument("--url", required=True)
    prov.add_argument("--kind", required=True, choices=KINDS)
    prov.add_argument("--ref", help="branch/tag/commit, or the fetch date for a mirror (default: today)")
    prov.add_argument("--note")
    prov.add_argument("--license", help=f"the licence; required for --kind {ASSET_KIND}")
    prov.add_argument("--dry-run", action="store_true")

    unpack = subparsers.add_parser(
        "unpack", parents=[common], help="unpack a downloaded source archive into docs/, text-only, and record it"
    )
    unpack.add_argument("archive", help="the downloaded .tar.* or .zip")
    unpack.add_argument("--name", required=True, help="the entry under docs/, e.g. <host>--<project>-<version>")
    unpack.add_argument("--url", required=True, help="where the archive was downloaded from")
    unpack.add_argument("--ref", required=True, help="the version the archive is")
    unpack.add_argument("--note")
    unpack.add_argument(
        "--skip",
        action="append",
        metavar="TEXT",
        help="leave out every path containing TEXT (repeatable); one starting with - is written --skip='-gfx.team'",
    )
    unpack.add_argument("--dry-run", action="store_true", help="count the outer layer, write nothing")

    svn = subparsers.add_parser(
        "svn", parents=[common], help="mirror a Subversion path over its HTTP view into docs/, text-only"
    )
    svn.add_argument("url", help="the HTTP URL of a directory in the repository, e.g. .../trunk/")
    svn.add_argument("--name", help="the entry under docs/ (default: <host>--<path>-r<revision>)")
    svn.add_argument("--note")
    svn.add_argument("--resume", action="store_true", help="continue into an existing entry, fetching what it lacks")
    svn.add_argument("--dry-run", action="store_true", help="read the revision and name the entry, fetch no files")

    discover = subparsers.add_parser(
        "discover",
        parents=[common],
        help="list a blog's posts from its feed and sitemap, one URL a line, for page --from-list",
    )
    discover.add_argument("url", help="the blog's home page, e.g. https://example.org/blog/")
    discover.add_argument("--prefix", help="keep URLs whose path starts here (default: what the feed's posts share)")
    discover.add_argument("--out", metavar="FILE", help="write the list here instead of printing it")
    discover.add_argument("--limit", type=int, help="at most this many posts")
    wiki = subparsers.add_parser(
        "wiki",
        parents=[common],
        help="mirror a MediaWiki site into docs/: every article as wikitext, and with --images its files",
    )
    wiki.add_argument("url", help="any page of the wiki, or the site itself")
    wiki.add_argument("--name", help="the entry under docs/ (default: <host>--wiki)")
    wiki.add_argument("--note")
    wiki.add_argument(
        "--limit", "--max-pages", dest="limit", type=int, help="stop after this many articles (--resume continues)"
    )
    wiki.add_argument(
        "--max", type=int, default=WIKI_MAX_ARTICLES, help=f"refuse a larger wiki (default: {WIKI_MAX_ARTICLES:,})"
    )
    wiki.add_argument("--namespace", type=int, default=0, help="the namespace to read (default: 0, the articles)")
    wiki.add_argument(
        "--category",
        action="append",
        metavar="NAME",
        help="only the members of this category (repeatable): its articles, and with --images its files",
    )
    wiki.add_argument("--since", metavar="ISO-TIMESTAMP", help="only articles and files changed at or after this time")
    wiki.add_argument("--resume", action="store_true", help="continue an entry, or bring a finished one up to date")
    wiki.add_argument("--dry-run", action="store_true", help="count and estimate the bytes, write nothing")
    wiki.add_argument(
        "--images", action="store_true", help="also download the wiki's files into files/, with FILES.tsv"
    )
    wiki.add_argument("--no-pages", action="store_true", help="with --images, leave the articles out")
    wiki.add_argument("--max-images", type=int, metavar="N", help="stop after storing this many files")
    wiki.add_argument("--max-bytes", type=float, metavar="MB", help="stop before the files pass this many megabytes")
    wiki.add_argument(
        "--max-file-mb",
        type=float,
        default=WIKI_MAX_FILE_MB,
        help=f"skip a file larger than this (default: {WIKI_MAX_FILE_MB})",
    )
    wiki.add_argument(
        "--min-size",
        type=int,
        metavar="PX",
        help="skip a file whose shorter side is below this many pixels (--select art: 16)",
    )
    wiki.add_argument("--min-bytes", type=int, default=0, metavar="N", help="skip a file smaller than this")
    wiki.add_argument(
        "--mime",
        action="append",
        metavar="TYPE",
        help="keep only these MIME types, comma-separated or repeated; image/ keeps every image "
        f"(default: {', '.join(WIKI_DEFAULT_MIMES)})",
    )
    wiki.add_argument(
        "--select",
        choices=("all", "art"),
        default="all",
        help="art: prefer sprites, tilesets, screenshots, concept art; leave out logos, flags, banners, tiny files",
    )
    wiki_info = subparsers.add_parser(
        "wiki-info", parents=[common], help="a MediaWiki site's size and licence, before mirroring it"
    )
    wiki_info.add_argument("url", help="any page of the wiki, or the site itself")
    wiki_info.add_argument(
        "--categories", type=int, metavar="N", help="also list the first N categories with their sizes"
    )
    page = subparsers.add_parser(
        "page", parents=[common], help="mirror one web page into pages/: its HTML, its text and the provenance"
    )
    page.add_argument("url", nargs="?", help="the page; a MediaWiki ...?title=X&action=raw URL is kept as wikitext")
    page.add_argument(
        "--from-list",
        metavar="FILE",
        help="one page entry per URL in FILE (one per line, # comments); hosts in parallel, robots.txt obeyed",
    )
    page.add_argument(
        "--resume", action="store_true", help="with --from-list, skip URLs already saved instead of failing them"
    )
    page.add_argument("--workers", type=int, default=4, help="with --from-list, hosts fetched at once (default: 4)")
    page.add_argument("--name", help="the entry under pages/ (default: <host>--<last path segment or title>)")
    page.add_argument("--raw-wiki", action="store_true", help="keep the response as text, unparsed")
    page.add_argument(
        "--no-images",
        action="store_true",
        help="skip the article's own images (kept by default in images/; never ads, banners or video)",
    )
    rendering = page.add_mutually_exclusive_group()
    rendering.add_argument(
        "--render", action="store_true", help="read the page through Chrome (Playwright) straight away"
    )
    rendering.add_argument(
        "--no-render", action="store_true", help="never open a browser, even when the site refuses a direct fetch"
    )
    page.add_argument(
        "--from-file",
        metavar="PATH",
        help="store a page you saved from your own browser (HTML or PDF) as this URL's entry; fetches nothing",
    )
    page.add_argument(
        "--extract",
        choices=EXTRACTORS,
        help="also write page.md from the saved page.html: defuddle (npx, pinned) or trafilatura (uv)",
    )
    archiving = page.add_mutually_exclusive_group()
    archiving.add_argument(
        "--archive", action="store_true", help="take the newest Wayback Machine snapshot straight away"
    )
    archiving.add_argument("--no-archive", action="store_true", help="never fall back to the Wayback Machine")
    page.add_argument("--headed", action="store_true", help="show the browser window, for a site refusing headless")
    page.add_argument("--channel", help="the browser to render with: chrome (default), or '' for Playwright's Chromium")
    page.add_argument("--note")
    page.add_argument(
        "--refresh",
        type=int,
        metavar="DAYS",
        help="record a refresh cadence: `update --pages --stale` asks again after DAYS",
    )
    page.add_argument("--dry-run", action="store_true", help="name the entry and print its provenance, fetch nothing")

    api = subparsers.add_parser(
        "api", parents=[common], help="a site's public read API into pages/, with the query recorded"
    )
    api.add_argument(
        "source", choices=sorted(API_SOURCES), help="; ".join(f"{k}: {v[1]}" for k, v in API_SOURCES.items())
    )
    api.add_argument("query", help="search words, or the id for hn-item, ia-item and steam")
    api.add_argument("--name", help="the entry under pages/ (default: <host>--<source>-<query>)")
    api.add_argument("--note")
    api.add_argument("--dry-run", action="store_true")

    shots = subparsers.add_parser(
        "screenshots", parents=[common], help="a game's Steam, itch.io or GOG screenshots into assets/, study only"
    )
    shots.add_argument("game", help="the game's name as the store shows it, or its Steam appid")
    shots.add_argument("--count", type=int, default=6, help="how many, in the store's order (default: 6)")
    shots.add_argument("--slug", help="the entry's name after store.steampowered.com-- (default: from the name)")
    shots.add_argument("--resume", action="store_true", help="continue into an existing entry")
    shots.add_argument("--dry-run", action="store_true", help="find the game and name the entry, keep nothing")

    transcript = subparsers.add_parser(
        "transcript", parents=[common], help="a video's captions into pages/: transcript.vtt, page.txt, SOURCE.md"
    )
    transcript.add_argument("url", help="a YouTube URL, or any page yt-dlp supports")
    transcript.add_argument("--lang", default="en", help="one caption language code (default: en)")
    transcript.add_argument("--name", help="the entry under pages/ (default: youtube.com--<video id>)")
    transcript.add_argument("--note")
    transcript.add_argument("--dry-run", action="store_true")

    asset = subparsers.add_parser(
        "asset", parents=[common], help="download files kept for their bytes (art, tilesets) into assets/, every file"
    )
    asset.add_argument(
        "urls",
        nargs="+",
        metavar="url-or-file",
        help="direct file URLs, or files already downloaded (browser_download.py); a .zip or .tar.* is unpacked",
    )
    asset.add_argument("--license", required=True, help="as the page states it, e.g. CC0, CC-BY 4.0, or unknown")
    asset.add_argument("--page", help="the page the files are offered on, recorded as url (default: the first URL)")
    asset.add_argument("--name", help="the entry under assets/ (default: <host>--<last segment of the page>)")
    asset.add_argument("--ref", help="a version, if the pack has one (default: today)")
    asset.add_argument("--note")
    asset.add_argument("--keep-archives", action="store_true", help="store archives as downloaded, unopened")
    asset.add_argument("--resume", action="store_true", help="continue into an existing entry, fetching what it lacks")
    asset.add_argument("--dry-run", action="store_true", help="name the entry and print its provenance, fetch nothing")

    manifest = subparsers.add_parser(
        "manifest", parents=[common], help="write or verify the per-file origin record (MANIFEST.tsv) of asset entries"
    )
    manifest.add_argument("entry", nargs="*", help="entry names under assets/ (default: every asset entry)")
    manifest.add_argument("--verify", action="store_true", help="recompute every hash and report what changed")
    manifest.add_argument(
        "--capture-page", action="store_true", help="save the page now, as _origin/page-captured-<date>.html"
    )

    index = subparsers.add_parser(
        "index", parents=[common], help="write INDEX.md and catalog.jsonl: one line per entry; filters print instead"
    )
    index.add_argument("--kind", help="a bucket (repo, page, doc, asset) or a provenance kind")
    index.add_argument("--grep", help="only entries whose name, url or summary contains this (any case)")

    mapping = subparsers.add_parser(
        "map", parents=[common], help="an entry's tree with file counts and ~tokens, and where README, docs, tests are"
    )
    mapping.add_argument("entry", help="a name in any bucket, <bucket>/<name>, or a path")
    mapping.add_argument("--depth", type=int, default=2, help="directory levels shown (default: 2)")

    roots = subparsers.add_parser(
        "roots", parents=[common], help="the library's roots: list, add, remove, kind, first, drives, migrate"
    )
    roots.add_argument(
        "action", choices=("list", "add", "remove", "kind", "first", "drives", "migrate"), nargs="?", default="list"
    )
    roots.add_argument("name", nargs="?", help="a root's name (lower case)")
    roots.add_argument("path", nargs="?", help="add: the root's full path, chosen by you")
    roots.add_argument(
        "--kind", choices=ROOT_KINDS, help="add or kind: primary, bulk or archive (default for add: bulk)"
    )
    roots.add_argument(
        "--volume", help="add: the volume's LABEL; PATH is then a folder on it, found by label each time"
    )
    roots.add_argument("--create", action="store_true", help="add: create the directory and the four buckets")
    roots.add_argument("--no-size", action="store_true", help="list: skip walking each root for its size")
    roots.add_argument("--dry-run", action="store_true")

    move = subparsers.add_parser("move", parents=[common], help="move one entry to another root, keeping its record")
    move.add_argument("entry", help="a name, or <bucket>/<name>")
    move.add_argument("--to", required=True, help="the destination root's name")
    move.add_argument("--from", dest="source", help="the root it is in (default: the first that has it)")
    move.add_argument("--dry-run", action="store_true")

    prune = subparsers.add_parser("prune", parents=[common], help="drop what an entry need not keep, and record it")
    prune.add_argument("entry", help="a name, or <bucket>/<name>")
    prune.add_argument("--keep", action="append", metavar="GLOB", help="keep only files matching (repeatable)")
    prune.add_argument(
        "--drop", action="append", metavar="GLOB", help="drop files matching (repeatable; wins over keep)"
    )
    prune.add_argument("--keep-list", metavar="FILE", help="a file of paths to keep, one a line (a manifest list)")
    prune.add_argument("--rules", metavar="FILE", help="rules, one a line: keep GLOB, drop GLOB, list FILE")
    prune.add_argument("--drop-all", action="store_true", help="drop everything but the record of what was here")
    prune.add_argument("--reason", help="written beside each dropped file in PRUNED.tsv")
    prune.add_argument("--dry-run", action="store_true", help="count and list; delete nothing")

    archive = subparsers.add_parser("archive", parents=[common], help="pull a large wiki or archive into the bulk root")
    archive.add_argument("action", choices=("add",))
    archive.add_argument("target", help="a wiki URL, or an archive URL or file")
    archive.add_argument(
        "--as", dest="kind", choices=("wiki", "asset"), help="default: an archive name or file is an asset, else a wiki"
    )
    archive.add_argument("--args", help="extra options for wiki or asset, one string, e.g. '--max-images 500'")
    archive.add_argument("--dry-run", action="store_true")

    lens = subparsers.add_parser(
        "lens", parents=[common], help="a project's interests: init, index, suggest, tag, report"
    )
    lens.add_argument("action", choices=("init", "show", "index", "suggest", "tag", "untag", "members", "report"))
    lens.add_argument("names", nargs="*", help="init: the lens name; tag and untag: entries")
    lens.add_argument("--lens", help="the lens name or file (default: the only one found above here)")
    lens.add_argument("--about", help="init: what the project is")
    lens.add_argument("--keywords", help="init: comma-separated words that show an entry may matter")
    lens.add_argument("--include", action="append", metavar="GLOB", help="init: entries always of interest")
    lens.add_argument("--exclude", action="append", metavar="GLOB", help="init: entries never of interest")
    lens.add_argument("--want", action="append", help="init: something the project should hold (repeatable)")
    lens.add_argument("--checkout", choices=CHECKOUT_MODES, help="init: what clones added from this project keep")
    lens.add_argument("--apply", action="store_true", help="suggest: add the suggestions as tagged")
    lens.add_argument("--dry-run", action="store_true", help="index: count, write nothing")

    ask = subparsers.add_parser("ask", parents=[common], help="does the library hold this, for a project's lens?")
    ask.add_argument("question", help="words that must all match, e.g. 'isometric wall cutaways'")
    ask.add_argument("--lens", help="the lens name or file (default: the only one found above here)")
    ask.add_argument("--all", action="store_true", help="the whole library, not only the lens's interests")

    export = subparsers.add_parser(
        "export",
        parents=[common],
        help="copy chosen entries into another directory, in the library's layout, with a manifest and their licences",
    )
    export.add_argument(
        "--to", required=True, metavar="DIR", help="the directory to fill (created; never inside the library)"
    )
    export.add_argument("--all", action="store_true", help="every entry")
    export.add_argument("--bucket", help="one bucket: repos, pages, docs, assets (or repo, page, doc, asset)")
    export.add_argument("--kind", help="one provenance kind, e.g. site-mirror or asset-pack")
    export.add_argument(
        "--glob", action="append", metavar="PATTERN", help="entries whose name or bucket/name matches (repeatable)"
    )
    export.add_argument("--grep", help="entries whose name, url or summary contains this (the index's own filter)")
    export.add_argument("--entry", action="append", metavar="NAME", help="an entry by name or bucket/name (repeatable)")
    export.add_argument(
        "--link", action="store_true", help="hard-link instead of copying where the volume allows (same disk only)"
    )
    export.add_argument("--dedupe", action="store_true", help="hard-link identical content already placed in this run")
    export.add_argument(
        "--no-git", action="store_true", help="leave a clone's .git out (the copy can no longer update)"
    )
    export.add_argument(
        "--allow-tracked", action="store_true", help="allow a destination inside a git repo that does not ignore it"
    )
    export.add_argument("--dry-run", action="store_true", help="count what would be copied, write nothing")
    importing = subparsers.add_parser(
        "import", parents=[common], help="merge an exported tree, or another library, into this one (idempotent)"
    )
    importing.add_argument("source", help="the exported directory")
    importing.add_argument(
        "--overwrite", action="store_true", help="replace a file held with other content (default: report it)"
    )
    importing.add_argument(
        "--no-index", action="store_true", help="do not rewrite INDEX.md and catalog.jsonl afterwards"
    )
    importing.add_argument("--dry-run", action="store_true", help="say what would be added, write nothing")

    cite = subparsers.add_parser(
        "cite-check",
        parents=[common],
        help="classify every URL a Markdown or text file cites: in the library, live, archived, or likely invented",
    )
    cite.add_argument("file", help="the Markdown or text file whose URLs to check")
    cite.add_argument("--save", action="store_true", help="save each live URL as a page entry")

    check = subparsers.add_parser("check", parents=[common], help="every entry against the store's conventions")
    check.add_argument("--strict", action="store_true", help="exit 1 when any entry has a finding")
    check.add_argument(
        "--remote",
        action="store_true",
        help="also ask each remote for its default branch (network; the only complete refresh check)",
    )
    check.add_argument(
        "--stale",
        type=int,
        metavar="DAYS",
        help="also list page entries due a refresh: past their own refresh: cadence, else DAYS since last checked",
    )
    init = subparsers.add_parser("init", parents=[common], help="create the library and its buckets, once")
    init.add_argument("--dry-run", action="store_true", help="say what it would create")
    fix = subparsers.add_parser(
        "fix", parents=[common], help="bring files an older version wrote up to the current standard (LF endings)"
    )
    fix.add_argument("--apply", action="store_true", help="convert them; without it, only list what would change")
    health = subparsers.add_parser(
        "health",
        parents=[common],
        help="record each repo entry's package health (dependents, vulnerabilities, Scorecard) in its SOURCE.md",
    )
    health.add_argument("entries", nargs="*", help="repo entries to check now; default: every one due")
    health.add_argument(
        "--stale-days",
        type=int,
        default=HEALTH_STALE_DAYS,
        metavar="DAYS",
        help=f"recheck an entry checked this many days ago or more (default {HEALTH_STALE_DAYS})",
    )
    health.add_argument("--force", action="store_true", help="recheck every entry, however recently checked")
    health.add_argument("--limit", type=int, metavar="N", help="stop after recording N entries")
    health.add_argument("--dry-run", action="store_true", help="say which entries would be asked about")

    facts = subparsers.add_parser(
        "facts", parents=[common], help="what YouTube says of videos, channels or a search, kept and dated"
    )
    facts.add_argument("urls", nargs="*", help="video, channel or playlist addresses")
    facts.add_argument("--search", help="search YouTube for these words (a flat list, no video looked up)")
    facts.add_argument("--count", type=int, default=30, help="videos of a channel or search (default: 30)")
    facts.add_argument("--refresh", action="store_true", help="ask again; the old reading is kept")
    videos = subparsers.add_parser("videos", parents=[common], help="the videos already known, from disk alone")
    videos.add_argument("--channel", help="part of a channel's name, id or handle")
    videos.add_argument("--grep", help="a word in the title, description or tags")
    videos.add_argument("--since", help="published on or after YYYY-MM-DD")
    comments = subparsers.add_parser("comments", parents=[common], help="a video's top comments, kept and dated")
    comments.add_argument("url", help="a YouTube video")
    comments.add_argument("--max", type=int, default=100, help="top comments to read (default: 100)")
    comments.add_argument("--refresh", action="store_true", help="ask again; the old reading is kept")
    frames = subparsers.add_parser("frames", parents=[common], help="pictures of a video at chosen seconds")
    frames.add_argument("url", help="a YouTube video")
    frames.add_argument("--at", required=True, help="seconds or m:ss, comma separated: 0:05,42")
    audio = subparsers.add_parser("audio", parents=[common], help="a video's sound, whole and in clips")
    audio.add_argument("url", help="a YouTube video")
    audio.add_argument("--at", help="clips: from-to, or one time, comma separated: 0:05-0:12,1:30")
    audio.add_argument("--find", metavar="PHRASE", help="a clip of where the captions say this")
    audio.add_argument("--lang", default="en", help="captions that --find reads (default: en)")
    audio.add_argument("--play", action="store_true", help="open the clip, else the whole, in the player")
    watch = subparsers.add_parser(
        "watch", parents=[common], help="ask Gemini what is seen in a public video (free quota), kept"
    )
    watch.add_argument("video", help="a YouTube video: its address or 11-character id")
    watch.add_argument("question", help="about what is on screen; it is sent to Google as written")
    watch.add_argument("--start", help="the clip's start, seconds or m:ss")
    watch.add_argument("--end", help="the clip's end, seconds or m:ss")
    gemini = gemini_video()
    watch.add_argument("--resolution", choices=gemini.RESOLUTIONS, default=gemini.DEFAULT_RESOLUTION)
    watch.add_argument("--model", choices=gemini.MODELS, default=gemini.MODELS[0], help="free-tier models only")
    watch.add_argument("--refresh", action="store_true", help="ask again; the old answer is kept")
    youtube = subparsers.add_parser("youtube", help="where the machine's YouTube queue stands")
    youtube.add_argument("--json", action="store_true", help="machine-readable output")
    guide = subparsers.add_parser("guide", parents=[common], help="print the procedure for one moment")
    guide.add_argument("moment", nargs="?", help="one of the moments `guide` alone lists")

    for sub in (page, discover, api, asset, update):
        sub.add_argument(
            "--despite-robots",
            metavar="WHAT-WAS-TRIED",
            help="read one URL the site's robots.txt closes, after looking elsewhere; say what was tried",
        )

    for command, sub in subparsers.choices.items():
        foot = [f"  library.py {example}" for example in COMMAND_EXAMPLES.get(command, ())]
        foot = ["examples:", *foot, ""] if foot else []
        if command in COMMAND_GUIDES:
            foot.append(f"procedure: library.py guide {COMMAND_GUIDES[command]}")
        sub.epilog = "\n".join(foot) or None
        sub.formatter_class = argparse.RawDescriptionHelpFormatter
    return parser


# SKILL.md is the part read on every use; each moment's procedure is a reference read when that
# moment arrives. Split 2026-12-10 from a 51k-character SKILL.md, the shape plan-conveyor's A/B
# measured at 43% less cost for the same behaviour.
GUIDES: dict[str, tuple[str, str]] = {
    "add": ("adding-entries", "adding a clone, a page, a transcript, a snapshot; text-only clones"),
    "wiki": ("wikis", "mirroring a MediaWiki site: its articles and files, filters, licences, resuming"),
    "move": ("moving", "exporting holdings to another folder, project or machine; importing them back"),
    "backup": ("backup", "copying the library's roots to a drive by label; restore test; what is not backed up"),
    "lens": ("lenses", "asking whether the library holds what one project cares about; lenses and gaps"),
    "roots": ("roots", "several libraries on several drives: roots, bulk root, move, prune, archive"),
    "dossier": ("dossiers", "gathering what is known about a subject: store page, reviews, wikis, critics"),
    "assets": ("assets", "keeping art and other files for their bytes, licences, manifests"),
    "maintain": ("maintaining", "what the library costs; updating, deepening, getting disk back"),
    "fetch": ("fetching", "robots.txt and politeness; the order of routes; cite-check's verdicts"),
    "youtube": ("youtube", "a video's facts, words, comments, frames and sound; what is kept; the queue"),
    "gemini": ("gemini-video", "asking Gemini what is on screen in a video; the free key; limits and payment"),
    "dependency": ("judging-a-dependency", "judging a package: which command, which report lines are traps"),
    "traps": ("dependency-health", "before writing a dependency recommendation: what the numbers hide"),
    "disclosure": ("disclosure", "exactly what each command reads, runs and writes"),
    "rationale": ("rationale", "why the library exists in this shape, and what was rejected"),
}
GUIDE_ALIASES = {
    "page": "add",
    "discover": "add",
    "clone": "add",
    "transcript": "add",
    "asset": "assets",
    "update": "maintain",
    "size": "maintain",
    "robots": "fetch",
    "cite-check": "fetch",
    "package": "dependency",
    "health": "dependency",
}
COMMAND_GUIDES = {
    "name": "add",
    "add": "add",
    "mode": "add",
    "provenance": "add",
    "check": "add",
    "index": "fetch",
    "map": "fetch",
    "size": "maintain",
    "health": "dependency",
    "update": "maintain",
    "deepen": "maintain",
    "reshallow": "maintain",
    "unpack": "add",
    "svn": "add",
    "page": "add",
    "discover": "add",
    "wiki": "wiki",
    "wiki-info": "wiki",
    "export": "move",
    "import": "move",
    "roots": "roots",
    "move": "roots",
    "prune": "roots",
    "archive": "roots",
    "lens": "lens",
    "ask": "lens",
    "transcript": "add",
    "youtube": "fetch",
    "facts": "youtube",
    "videos": "youtube",
    "comments": "youtube",
    "frames": "youtube",
    "audio": "youtube",
    "watch": "gemini",
    "screenshots": "assets",
    "api": "add",
    "asset": "assets",
    "manifest": "assets",
    "cite-check": "fetch",
    "fix": "maintain",
    "init": "maintain",
}
COMMAND_EXAMPLES: dict[str, tuple[str, ...]] = {
    "name": ("name https://github.com/owner/repo",),
    "add": (
        "add https://github.com/owner/repo",
        "add https://github.com/owner/repo --dry-run",
        "add https://github.com/owner/repo --update",
        "add pypi:httpx",
        "add npm:zod@3.22.0",
    ),
    "page": ("page https://example.org/post", "page https://example.org/post --extract defuddle"),
    "discover": (
        "discover https://example.org/blog/",
        "discover https://example.org/ --prefix /posts/ --out posts.txt",
    ),
    "wiki": (
        "wiki https://wiki.example.org/ --dry-run",
        "wiki https://wiki.example.org/wiki/Main_Page --limit 500",
        "wiki https://wiki.example.org/ --images --select art --max-images 200 --dry-run",
        "wiki https://wiki.example.org/ --images --select art --max-images 200",
        "wiki https://wiki.example.org/ --resume",
    ),
    "wiki-info": ("wiki-info https://wiki.example.org/", "wiki-info https://wiki.example.org/ --categories 30"),
    "export": (
        "export --to ../study --bucket assets --dry-run",
        "export --to ../study --glob 'store.steampowered.com--*' --dedupe",
        "export --to /mnt/usb/research --all --link",
    ),
    "import": ("import ../study --dry-run", "import /mnt/usb/research"),
    "lens": (
        "lens init isogame --keywords isometric,sprite --include 'docs/*wiki'",
        "lens index --lens isogame --dry-run",
        "lens report --lens isogame",
    ),
    "ask": ("ask --lens isogame 'isometric wall cutaways'", "ask --all 'tileset'"),
    "roots": ("roots", "roots drives", "roots add bulk /path/you/chose --kind bulk --create", "roots remove bulk"),
    "move": ("move docs/www.example.org--wiki --to bulk --dry-run", "move docs/www.example.org--wiki --to bulk"),
    "prune": (
        "prune docs/www.example.org--wiki --keep 'files/*sprite*' --keep 'pages/*' --dry-run",
        "prune docs/www.example.org--wiki --rules rules.txt --reason 'study set only'",
    ),
    "archive": (
        "archive add https://wiki.example.org/ --args '--max-images 500'",
        "archive add ./pack.zip --args '--license CC0'",
    ),
    "transcript": ("transcript https://www.youtube.com/watch?v=abc",),
    "youtube": ("youtube", "youtube --json"),
    "facts": (
        "facts https://www.youtube.com/watch?v=abc",
        "facts https://www.youtube.com/@someone",
        "facts --search 'isometric devlog' --count 20",
    ),
    "videos": ("videos --channel someone", "videos --grep isometric --since 2026-01-01"),
    "comments": ("comments https://youtu.be/abc --max 100",),
    "frames": ("frames https://youtu.be/abc --at 0:05,0:42",),
    "audio": (
        "audio https://youtu.be/abc",
        "audio https://youtu.be/abc --at 0:05-0:12,1:30",
        "audio https://youtu.be/abc --find 'mumble speech' --play",
    ),
    "watch": (
        "watch https://youtu.be/abc 'how is the water animated?' --start 1:00 --end 2:30",
        "watch dQw4w9WgXcQ 'what palette do the tiles use?' --resolution low",
    ),
    "api": ('api hn "rate limiting"', "api arxiv 'sparse attention'"),
    "index": ("index", "index --grep tokenizer", "index --kind repo"),
    "map": ("map github.com--owner--repo",),
    "check": ("check", "check --stale 90", "check --strict --json"),
    "update": ("update --dry-run", "update github.com--owner--repo", "update --pages --stale 90"),
    "size": ("size", "size --ungreppable"),
    "cite-check": ("cite-check notes.md", "cite-check notes.md --save"),
    "fix": ("fix", "fix --apply", "fix --root /tmp/library-copy --apply"),
    "health": ("health --dry-run", "health github.com--encode--httpx", "health --limit 20"),
    "init": ("init", "init --dry-run", "init --root ~/elsewhere/research"),
    "guide": ("guide", "guide add"),
}
REFERENCES = Path(__file__).resolve().parent.parent / "references"


def cmd_guide(args: argparse.Namespace, _runner: Runner) -> dict[str, Any]:
    """Print the procedure for one moment, or the list of moments."""
    if args.moment is None:
        moments = [{"moment": k, "file": f"references/{f}.md", "when": w} for k, (f, w) in GUIDES.items()]
        if not args.json:
            print("the moments, each with its procedure — library.py guide <moment>:\n")
            for row in moments:
                print(f"  {row['moment']:<12} {row['when']}")
        return {"guides": moments}
    moment = GUIDE_ALIASES.get(args.moment, args.moment)
    if moment not in GUIDES:
        raise LibraryError(f"no guide named {args.moment!r} — one of: {', '.join(GUIDES)}")
    path = REFERENCES / f"{GUIDES[moment][0]}.md"
    if not path.is_file():
        raise LibraryError(f"{path} is missing — this install of research-library is incomplete; reinstall it")
    text = path.read_text(encoding="utf-8")
    if not args.json:
        print(text, end="")
    return {"moment": moment, "file": f"references/{path.name}", "text": text}


COMMANDS = {
    "name": cmd_name,
    "add": cmd_add,
    "mode": cmd_mode,
    "provenance": cmd_provenance,
    "check": cmd_check,
    "index": cmd_index,
    "map": cmd_map,
    "size": cmd_size,
    "update": cmd_update,
    "deepen": cmd_deepen,
    "reshallow": cmd_reshallow,
    "unpack": cmd_unpack,
    "svn": cmd_svn,
    "page": _page_command,
    "discover": cmd_discover,
    "wiki": cmd_wiki,
    "wiki-info": cmd_wiki_info,
    "export": cmd_export,
    "import": cmd_import,
    "roots": cmd_roots,
    "move": cmd_move,
    "prune": cmd_prune,
    "archive": cmd_archive,
    "lens": cmd_lens,
    "ask": cmd_ask,
    "transcript": cmd_transcript,
    "youtube": cmd_youtube,
    "facts": cmd_facts,
    "videos": cmd_videos,
    "comments": cmd_comments,
    "frames": cmd_frames,
    "audio": cmd_audio,
    "watch": cmd_watch,
    "screenshots": cmd_screenshots,
    "api": cmd_api,
    "asset": cmd_asset,
    "manifest": cmd_manifest,
    "cite-check": cmd_cite_check,
    "fix": cmd_fix,
    "health": cmd_health,
    "init": cmd_init,
    "guide": cmd_guide,
}


def main(argv: Sequence[str] | None = None, runner: Runner | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        payload = dispatch(args, runner or LiveRunner())
    except RobotsClosed as error:
        print(f"closed to robots: {error.url}\n{ROBOTS_ADVICE}", file=sys.stderr)
        return ROBOTS_CLOSED
    except YouTubeStopped as error:
        print(f"error: {error}", file=sys.stderr)
        return YOUTUBE_STOPPED
    except NoGeminiKey as error:
        print(f"error: {error}", file=sys.stderr)
        return NO_KEY
    except GeminiStopped as error:
        print(f"error: {error}", file=sys.stderr)
        return GEMINI_STOPPED
    except LibraryError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(payload, indent=1, default=str))
    if payload.get("needs_decision"):
        return NEEDS_DECISION
    if payload.get("exit"):  # a run that finished and still has a finding to exit on (cite-check)
        return int(payload["exit"])
    if args.command == "check" and args.strict and payload.get("flagged"):
        return 1
    return 0


if __name__ == "__main__":
    # UTF-8 out whatever the console's code page: on Windows a pipe defaults to cp1252, and the
    # first `→` or `┐` printed raised UnicodeEncodeError (measured 2026-11-29). Inside the guard
    # because the setting is process-wide and the tests load this module by path.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    # A cut pipe is the reader's decision, not this script's error: die on SIGPIPE (exit 141)
    # rather than print a BrokenPipeError traceback that reads as a crash. Inside the guard because
    # the disposition is process-wide and the tests load this module by path.
    if hasattr(signal, "SIGPIPE"):  # absent on Windows
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    raise SystemExit(main())
