#!/usr/bin/env python3
"""Everything deterministic about describing, checking, opening and merging a pull request.

    pr_scribe.py repo                                       # host/owner/repo and the three directories
    pr_scribe.py describe --base BASE [--head HEAD] [--title T] [--out FILE] [--from-commits]
                          [--synthetic]                     # a skeleton: computed parts filled, TODOs for you
    pr_scribe.py seal     FILE [--base BASE] [--head HEAD]  # recompute the table and the data block
    pr_scribe.py check    FILE | --pr N [--json]            # the gate: exit 1 on any finding
    pr_scribe.py squash   FILE | --pr N [--out FILE]        # the commit message a squash merge keeps
    pr_scribe.py sections list|get FILE|N [NAME] [--json]   # for other skills: read one tagged section
    pr_scribe.py sync     [--pr N] [--max 30]               # gh -> Markdown files in the cache
    pr_scribe.py show     N [--refresh] [--section NAME]    # a cached PR, as Markdown
    pr_scribe.py history  N [--show FILE]                   # every version of a PR's description
    pr_scribe.py open     FILE --base BASE [--head H] [--draft]   # check, push, gh pr create
    pr_scribe.py update   N FILE                            # check, gh pr edit
    pr_scribe.py refresh  N                                 # bring PR N's description to its current head
    pr_scribe.py merge    N [--wait SECONDS] [--ci none] [--method auto|squash|merge]  # check, CI, merge
    pr_scribe.py gate     run -- COMMAND...                 # run the repo's gate, record evidence
    pr_scribe.py commit-check MESSAGE_FILE|-                # lint a commit message
    pr_scribe.py explain                                    # the format and every rule (offline)

**The description is the contract.** A description is Markdown a person reads and a set of hidden HTML
comments a program reads: `<!-- prs:section NAME -->` ... `<!-- /prs:section NAME -->` around each of
seven sections, and one `<!-- prs:data {json} -->` block that `seal` derives from the prose, so nobody
edits JSON by hand. Other skills find a section by its tag, never by its heading. `explain` prints
the grammar; `references/format.md` is the same text.

**Runs `git` and `gh`**, with an argument list and never a shell. A repository is named by its URL on
its host (`HOST/OWNER/REPO`, from `origin` or `--repo`), so a worktree or a second clone shares one
cache, and a GitHub Enterprise Server host needs nothing else.

Directories, `~/…` on every OS, overridden by the XDG variables: **cache** `~/.cache/pr-scribe/<host>/
<owner>/<repo>/prs/<n>.md` (safe to delete; `sync` rebuilds it), **state** `~/.local/state/pr-scribe/…`
(description history, gate evidence: not disposable), **config** `~/.config/pr-scribe/…` plus an
optional `pr-scribe.toml` in a repository's root. Nothing is written into the working tree.

Stdlib only. Exit codes: 0 ok, 1 a finding somebody has to act on (`check`, `refresh`), 2 usage, a failed
`git`/`gh` call, or a refusal (`merge`).
"""

from __future__ import annotations

import sys

# A version guard before any 3.11-only import, so an older interpreter gets a sentence, not a
# ModuleNotFoundError naming a stdlib module.
if sys.version_info[:2] < (3, 11):  # noqa: UP036 — runs exactly where requires-python is not enforced
    sys.exit(f"pr_scribe.py needs Python 3.11 or newer; this is {sys.version.split()[0]} ({sys.executable})")

import argparse
import datetime as dt
import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

SKILL = "pr-scribe"
FORMAT_VERSION = 1
MAX_TITLE = 72
MAX_BODY_CHARS = 60000
"""GitHub rejects a description over 65,536 characters; stay clear of it."""

SECTIONS: tuple[tuple[str, str], ...] = (
    ("summary", "Summary"),
    ("breaking", "Breaking changes"),
    ("actions", "Configuration changes and user actions"),
    ("review", "Review guide"),
    ("changes", "What changed"),
    ("verification", "Verification"),
    ("trailers", "Trailers"),
)
SECTION_IDS = tuple(s for s, _ in SECTIONS)
IMPACTS = ("none", "patch", "minor", "major")
TODO_RE = re.compile(r"<TODO\b|\bTODO:")

# Groups inside a section: the line that opens each, in the order they may appear.
GROUPS: dict[str, tuple[str, ...]] = {
    "actions": ("Required:", "Recommended:"),
    "review": ("Look at first:", "Safe to skip:"),
    "verification": ("Ran:", "Not run:"),
}

# What a change is for, which decides what its description holds: the name `--kind` takes and the words a
# reader sees on the first line.
CHANGE_KINDS: dict[str, str] = {
    "feature": "Change",
    "back-merge": "Back merge",
    "release": "Release",
    "hotfix": "Hotfix",
    "revert": "Revert",
    "dependency-bump": "Dependency bump",
    "regeneration": "Regeneration",
}
# Kinds whose description code writes whole, so nothing of it is held against an author.
CODE_WRITTEN = ("back-merge", "dependency-bump")

# --------------------------------------------------------------------------------------------
# What a changed file is. First match wins; a repository overrides with `[[rule]]` tables in its
# `pr-scribe.toml` (kind, scope, glob), which are tried before these.
# A glob without a slash matches a file name at any depth; `**` crosses directories.
# --------------------------------------------------------------------------------------------

KINDS = ("code", "config", "infra", "deps", "docs", "tests", "scripts", "ci", "generated")
SHIPPED_KINDS = frozenset({"code", "config", "infra", "deps"})
DEFAULT_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "deps",
        "dev",
        ("uv.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "Cargo.lock", "poetry.lock", "go.sum"),
    ),
    ("generated", "dev", ("*.min.js", "*.snap", "dist/**", "**/generated/**", "*_pb2.py")),
    (
        "tests",
        "dev",
        ("tests/**", "test/**", "**/__tests__/**", "test_*.py", "*_test.py", "*.test.*", "*.spec.*", "conftest.py"),
    ),
    ("ci", "dev", (".github/**", ".gitlab-ci.yml", "azure-pipelines.yml", "Jenkinsfile")),
    ("infra", "shipped", ("Dockerfile*", "docker/**", "docker-compose*", "*.tf", "helm/**", "charts/**", "k8s/**")),
    ("deps", "shipped", ("requirements*.txt", "package.json", "Cargo.toml", "go.mod", "pyproject.toml")),
    ("docs", "dev", ("plans/**", "contributing/**", "AGENTS.md", "CLAUDE.md", "CONTRIBUTING.md")),
    ("docs", "shipped", ("docs/**", "*.md", "*.rst", "LICENSE*")),
    ("scripts", "dev", ("scripts/**", "tasks/**", "tasks.py", "Makefile", "*.sh", "*.ps1")),
    ("config", "dev", (".*",)),
    ("config", "shipped", ("*.json", "*.toml", "*.yaml", "*.yml", "*.ini", "*.cfg")),
)

# A repository's own tool configuration, by its path from the root: it reaches only the people building it. The
# same name further down may be a file the project ships, so it is left to the rules above.
ROOT_TOOL_CONFIGS = frozenset(
    {
        "basedpyrightconfig.json",
        "dprint.json",
        "dprint.jsonc",
        "lefthook.yml",
        "lychee.toml",
        "mypy.ini",
        "pr-scribe.toml",
        "pyrefly.toml",
        "pyrightconfig.json",
        "pytest.ini",
        "repo-tasks.toml",
        "ruff.toml",
        "taplo.toml",
        "tox.ini",
        "typos.toml",
    }
)

# The tables of a `pyproject.toml` that only the people building the project read. `[tool.*]` tables not listed
# here may steer what is built (hatch, setuptools, uv's sources), so a change to one counts as shipped.
DEV_TOOL_TABLES = frozenset(
    {
        "basedpyright",
        "black",
        "codespell",
        "coverage",
        "dprint",
        "isort",
        "mypy",
        "pylint",
        "pyrefly",
        "pyright",
        "pytest",
        "repo-tasks",
        "ruff",
        "ty",
        "typos",
    }
)

# Files whose public names and keys a change can break. A repository adds to this in its config.
DEFAULT_SURFACE = (
    "mod.json",
    "keys.json",
    "*schema*.json",
    "*/__init__.py",
    "__init__.py",
    "cli.py",
    "*/cli.py",
    "index.js",
    "*/index.js",
    "main.js",
    "*/main.js",
    "pyproject.toml",
    "package.json",
    "action.yml",
    "setup.toml",
    "repo-tasks.toml",
    "*config*.toml",
    "*config*.json",
    "*settings*.py",
)

PY_NAME = re.compile(r"^(?:async\s+def|def|class)\s+([A-Za-z][A-Za-z0-9_]*)")
JS_NAME = re.compile(r"^export\s+(?:default\s+)?(?:async\s+)?(?:function\*?|class|const|let|var)\s+([A-Za-z_$][\w$]*)")
JSON_KEY = re.compile(r'^\s*"([^"]+)"\s*:')
TOML_KEY = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*=")
YAML_KEY = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*:")

HOTSPOT_BIG_GENERATED = 500
TRAILER_RE = re.compile(r"^([A-Za-z][A-Za-z0-9-]*): (\S.*)$")
CODE_SPAN_RE = re.compile(r"`[^`\n]*`")
BULLET_RE = re.compile(r"^- (.*)$")
CANDIDATE_RE = re.compile(r"^`([0-9a-f]{6})`(?=:|\s|$):?\s*(.*)$")


class ToolError(Exception):
    """A refusal or a failed call: printed as one line, exit 2."""


# --------------------------------------------------------------------------------------------
# Processes. One seam, so a test substitutes it and nothing else reaches git or gh.
# --------------------------------------------------------------------------------------------


def run(cmd: list[str], *, cwd: str | Path | None = None, check: bool = True, stdin: str | None = None) -> str:
    done = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd, input=stdin, check=False
    )
    if check and done.returncode != 0:
        raise ToolError(
            f"`{' '.join(cmd[:4])}` failed ({done.returncode}): {(done.stderr or done.stdout).strip()[:600]}"
        )
    return done.stdout


def git(*args: str, cwd: str | Path | None = None, check: bool = True) -> str:
    return run(["git", *args], cwd=cwd, check=check)


def gh(*args: str, check: bool = True) -> str:
    return run(["gh", *args], check=check)


def pause(seconds: float) -> None:
    """A beat after a write, so a run of pull requests never looks like a burst to the host."""
    time.sleep(seconds)


# --------------------------------------------------------------------------------------------
# Where things live.
# --------------------------------------------------------------------------------------------


def _xdg(var: str, default: str) -> Path:
    value = os.environ.get(var)
    return Path(value) if value else Path.home() / default


@dataclass(frozen=True)
class Repo:
    host: str
    owner: str
    name: str

    @property
    def slug(self) -> str:
        return f"{self.host}/{self.owner}/{self.name}"

    def _under(self, root: Path) -> Path:
        return root / SKILL / self.host / self.owner / self.name

    @property
    def cache(self) -> Path:
        return self._under(_xdg("XDG_CACHE_HOME", ".cache"))

    @property
    def state(self) -> Path:
        return self._under(_xdg("XDG_STATE_HOME", ".local/state"))

    @property
    def config(self) -> Path:
        return self._under(_xdg("XDG_CONFIG_HOME", ".config")).with_suffix(".toml")


def parse_remote(url: str) -> Repo:
    """`git@host:o/r.git`, `ssh://git@host/o/r`, `https://host/o/r.git` or `HOST/OWNER/REPO`.

    An ssh alias such as `github.com-personal` (a `Host` entry that picks a key) is read as the host
    before its suffix, because the cache is keyed by the real host."""
    text = url.strip()
    match = re.match(r"^[\w.-]+@([\w.-]+):(.+)$", text)
    if match:
        host, path = match.group(1), match.group(2)
    else:
        parsed = re.match(r"^(?:[a-z+]+://)?(?:[^@/]+@)?([\w.-]+)(?::\d+)?/(.+)$", text)
        if not parsed:
            raise ToolError(f"cannot read a repository from {url!r}; pass --repo HOST/OWNER/REPO")
        host, path = parsed.group(1), parsed.group(2)
    host = re.sub(r"^(github\.com)-.*$", r"\1", host)
    parts = [p for p in path.removesuffix(".git").split("/") if p]
    if len(parts) < 2:
        raise ToolError(f"cannot read OWNER/REPO from {url!r}")
    return Repo(host.lower(), parts[-2], parts[-1])


def resolve_repo(arg: str | None, cwd: str | Path | None = None) -> Repo:
    if arg:
        if re.match(r"^[\w.-]+/[\w.-]+$", arg):
            return Repo("github.com", *arg.split("/"))
        return parse_remote(arg)
    return parse_remote(git("remote", "get-url", "origin", cwd=cwd).strip())


# --------------------------------------------------------------------------------------------
# Files changed, and what each is.
# --------------------------------------------------------------------------------------------


def _glob_re(pattern: str) -> re.Pattern[str]:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(f"^{out}$")


def glob_match(path: str, pattern: str) -> bool:
    if "/" not in pattern:
        return bool(_glob_re(pattern).match(path.rsplit("/", 1)[-1]))
    return bool(_glob_re(pattern).match(path))


@dataclass(frozen=True)
class FileChange:
    path: str
    added: int
    removed: int


def numstat(base: str, head: str, cwd: str | Path | None = None) -> list[FileChange]:
    """Lines added and removed per file between two commits or two trees."""
    raw = git("diff", "--numstat", "--no-renames", "-z", base, head, cwd=cwd)
    changes = []
    for record in raw.split("\0"):
        if not record.strip():
            continue
        added, removed, path = record.lstrip("\n").split("\t", 2)
        changes.append(FileChange(path, int(added) if added.isdigit() else 0, int(removed) if removed.isdigit() else 0))
    return sorted(changes, key=lambda c: c.path)


@dataclass
class Settings:
    rules: list[tuple[str, str, tuple[str, ...]]] = field(default_factory=list)
    surface: tuple[str, ...] = DEFAULT_SURFACE
    dev_manifests: frozenset[str] = frozenset()
    """The `pyproject.toml` files whose change, in this comparison, touches nothing a consumer gets."""


def load_settings(cwd: str | Path | None) -> Settings:
    settings = Settings()
    try:
        top = Path(git("rev-parse", "--show-toplevel", cwd=cwd).strip())
    except ToolError:
        return settings
    path = top / "pr-scribe.toml"
    if path.is_file():
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        for rule in data.get("rule", []):
            settings.rules.append(
                (
                    rule["kind"],
                    rule.get("scope", "shipped"),
                    tuple(rule["glob"] if isinstance(rule["glob"], list) else [rule["glob"]]),
                )
            )
        if "surface" in data:
            settings.surface = (*DEFAULT_SURFACE, *data["surface"])
    return settings


def classify(path: str, settings: Settings | None = None) -> tuple[str, str]:
    for kind, scope, globs in settings.rules if settings else []:
        if any(glob_match(path, g) for g in globs):
            return kind, scope
    if path in ROOT_TOOL_CONFIGS:
        return "config", "dev"
    if settings and path in settings.dev_manifests:
        return "deps", "dev"
    for kind, scope, globs in DEFAULT_RULES:
        if any(glob_match(path, g) for g in globs):
            return kind, scope
    return "code", "shipped"


def _consumer_part(manifest: dict[str, Any], *, dev_version: bool) -> dict[str, Any]:
    """A `pyproject.toml` without what never reaches somebody who installs the project."""
    kept = {k: v for k, v in manifest.items() if k != "dependency-groups"}
    tool = {k: v for k, v in (kept.get("tool") or {}).items() if k not in DEV_TOOL_TABLES}
    if "uv" in tool:
        tool["uv"] = {k: v for k, v in tool["uv"].items() if k != "dev-dependencies"}
    kept["tool"] = {k: v for k, v in tool.items() if v}
    if dev_version and "project" in kept:
        kept["project"] = {k: v for k, v in kept["project"].items() if k != "version"}
    return kept


def dev_only_manifests(base: str, head: str, paths: list[str], cwd: str | Path | None) -> frozenset[str]:
    """The `pyproject.toml` files whose change is dependency groups, a tool's settings or the version of the
    next development cycle. A file that is added, removed or unreadable is not one."""
    found = set()
    for path in (p for p in paths if p.rsplit("/", 1)[-1] == "pyproject.toml"):
        try:
            old, new = (tomllib.loads(file_at(ref, path, cwd)) for ref in (base, head))
            dev = bool(re.search(r"\.dev\d*$", str((new.get("project") or {}).get("version", ""))))
            if old and new and _consumer_part(old, dev_version=dev) == _consumer_part(new, dev_version=dev):
                found.add(path)
        except (ValueError, AttributeError, TypeError):
            continue
    return frozenset(found)


def rows_for(changes: list[FileChange], settings: Settings | None = None) -> list[dict[str, Any]]:
    table: dict[tuple[str, str], list[int]] = {}
    for change in changes:
        key = classify(change.path, settings)
        cell = table.setdefault(key, [0, 0, 0])
        cell[0] += 1
        cell[1] += change.added
        cell[2] += change.removed
    order = {k: i for i, k in enumerate(KINDS)}
    return [
        {"kind": kind, "scope": scope, "files": cell[0], "added": cell[1], "removed": cell[2]}
        for (kind, scope), cell in sorted(
            table.items(), key=lambda kv: (order.get(kv[0][0], 99), kv[0][1] != "shipped")
        )
    ]


def totals(rows: list[dict[str, Any]]) -> dict[str, int]:
    return {k: sum(r[k] for r in rows) for k in ("files", "added", "removed")}


# --------------------------------------------------------------------------------------------
# Candidates for "this breaks someone": a public name or a key that left a surface file.
# --------------------------------------------------------------------------------------------


# What a reviewer reads before a description stops being read. Advisory: the author owns the text, and a check
# that refuses teaches a wrapper that skips it. repo-tasks' `pullrequest.pr_text` warns at the same 500.
REVIEW_SUMMARY_WORDS = 150
REVIEW_TOTAL_WORDS = 500
VISIBLE_WORD = re.compile(r"[A-Za-z0-9][\w'.-]*")
MEMBER_LINE = re.compile(r"(?m)^- (?:#\d+|\d{4}-\d\d-\d\d|`[0-9a-f]{8}`) .*$")
# A release or a replay is read as an overview and a list. Its members' reasoning is in their own pull requests
# and commits, and a bundle that repeats it is what made one description 2,650 words.
BUNDLE_OVERVIEW_WORDS = 100


def visible_words(text: str) -> int:
    """Words a reader sees: hidden comments are not counted, neither is table punctuation, what a closed
    `<details>` holds, or the one-line-per-member list of a bundle, which is an index to read by title."""
    text = re.sub(r"(?s)<details>\s*<summary>(.*?)</summary>.*?</details>", r"\1", re.sub(r"(?s)<!--.*?-->", "", text))
    return len(VISIBLE_WORD.findall(MEMBER_LINE.sub("", text)))


IGNORED_KEYS = frozenset({"version"})
"""A key whose value changes on every release is release mechanics, not a changed contract."""


def _names(path: str, line: str) -> str | None:
    suffix = path.rsplit(".", 1)[-1].lower() if "." in path else ""
    if suffix == "py":
        found = PY_NAME.match(line)
    elif suffix in ("js", "mjs", "ts"):
        found = JS_NAME.match(line)
    elif suffix == "json":
        found = JSON_KEY.match(line)
    elif suffix == "toml":
        found = TOML_KEY.match(line)
    elif suffix in ("yml", "yaml"):
        found = YAML_KEY.match(line)
    else:
        found = None
    if found and suffix in ("json", "toml", "yml", "yaml") and found.group(1) in IGNORED_KEYS:
        return None
    return found.group(1) if found else None


def _names_in_diff(path: str, diff: str) -> tuple[dict[str, tuple[int, str]], dict[str, str]]:
    """Public names or keys on the removed side (with the old line number) and on the added side."""
    gone: dict[str, tuple[int, str]] = {}
    came: dict[str, str] = {}
    old_line = 0
    for line in diff.splitlines():
        hunk = re.match(r"^@@ -(\d+)", line)
        if hunk:
            old_line = int(hunk.group(1))
        elif line.startswith(("---", "+++")):
            continue
        elif line.startswith("-"):
            if name := _names(path, line[1:]):
                gone.setdefault(name, (old_line, line[1:].strip()))
            old_line += 1
        elif line.startswith("+") and (name := _names(path, line[1:])):
            came.setdefault(name, line[1:].strip())
    return gone, came


ENTRY_ID = ("command", "id", "name", "key")
"""What tells one object of a JSON list from the next, first match first."""


def _json_parts(text: str) -> tuple[dict[str, Any], dict[str, list[Any]]]:
    """The objects that stand in lists, by what identifies each, and every key outside them with its values."""
    entries: dict[str, Any] = {}
    keys: dict[str, list[Any]] = {}

    def walk(node: Any, listed: bool) -> None:
        if isinstance(node, list):
            for one in node:
                walk(one, True)
        elif isinstance(node, dict):
            ident = next((node[k] for k in ENTRY_ID if isinstance(node.get(k), str)), None) if listed else None
            if ident:
                entries.setdefault(ident, node)
                return
            for key, value in node.items():
                keys.setdefault(key, []).append(value)
                walk(value, False)

    walk(json.loads(text) if text.strip() else {}, False)
    return entries, keys


def _by_entry(
    gone: dict[str, tuple[int, str]], came: dict[str, str], before: str, after: str
) -> tuple[dict[str, tuple[int, str]], dict[str, str]]:
    """A changed object in a list is one name, its own, and not one for each of its fields: `title`, `command` and
    `words` of a palette entry say nothing to a reviewer and asked an author the same question three times."""
    try:
        (old, old_keys), (new, new_keys) = _json_parts(before), _json_parts(after)
    except ValueError:
        return gone, came  # JSON with comments, or broken: its lines are all there is to go by
    own = {k for k in {*gone, *came} if old_keys.get(k) != new_keys.get(k)}
    gone = {k: v for k, v in gone.items() if k in own}
    came = {k: v for k, v in came.items() if k in own}
    lines = before.splitlines()
    for ident in (i for i in old if old[i] != new.get(i)):
        at = next((n for n, line in enumerate(lines, 1) if json.dumps(ident, ensure_ascii=False) in line), 0)
        gone.setdefault(ident, (at, lines[at - 1].strip() if at else ident))
    for ident in (i for i in new if new[i] != old.get(i)):
        came.setdefault(ident, ident)
    return gone, came


def _is_private_manifest(head: str, path: str, cwd: str | Path | None) -> bool:
    """A `package.json` that says `"private": true` at the head."""
    if not path.endswith("package.json"):
        return False
    try:
        manifest = json.loads(git("show", f"{head}:{path}", cwd=cwd))
    except (ToolError, ValueError):
        return False
    return isinstance(manifest, dict) and manifest.get("private") is True


def is_surface(path: str, settings: Settings) -> bool:
    """A test's stub may be called `index.js` too, and nobody outside depends on it. Nor does anybody on a key of
    the repository's own tool configuration, or of a manifest whose change stays with the people building it."""
    kind, scope = classify(path, settings)
    own = scope == "dev" and (path in ROOT_TOOL_CONFIGS or path in settings.dev_manifests)
    return any(glob_match(path, g) for g in settings.surface) and kind != "tests" and not own


def find_candidates(
    base: str, head: str, changes: list[FileChange], settings: Settings, cwd: str | Path | None
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Names and keys removed or changed on a surface file (candidates), and ones added (additions)."""
    candidates: list[dict[str, Any]] = []
    additions: list[dict[str, str]] = []
    for change in changes:
        if not is_surface(change.path, settings):
            continue
        diff = git(
            "diff",
            "-U0",
            "--no-color",
            "--no-renames",
            "--ignore-cr-at-eol",
            f"{base}..{head}",
            "--",
            change.path,
            cwd=cwd,
        )
        gone, came = _names_in_diff(change.path, diff)
        if change.path.endswith(".json") and (gone or came):
            gone, came = _by_entry(gone, came, *(file_at(ref, change.path, cwd) for ref in (base, head)))
        if _is_private_manifest(head, change.path, cwd):
            # A private package has no consumer holding its name, so renaming it breaks no one.
            gone.pop("name", None)
            came.pop("name", None)
        if gone and "\n+++ /dev/null" in diff:
            # One question for the file, not one for each of its names: a deleted config made 35.
            whole = change.path.rsplit("/", 1)[-1]
            listed = f"the whole file, {len(gone)} name(s): {', '.join(gone)}"
            gone = {whole: (1, listed)}
        for name, (lineno, text) in gone.items():
            kind = "changed" if name in came else "removed"
            cid = hashlib.sha1(f"{kind}:{change.path}:{name}".encode()).hexdigest()[:6]
            candidates.append(
                {"id": cid, "kind": kind, "path": change.path, "name": name, "line": lineno, "text": text[:120]}
            )
        additions.extend({"path": change.path, "name": name} for name in came if name not in gone)
    return sorted(candidates, key=lambda c: (c["path"], c["line"], c["name"])), additions


def new_config_files(base: str, head: str, settings: Settings, cwd: str | Path | None) -> list[dict[str, str]]:
    """A file added in this change that a consumer's configuration lives in is a new public name, whether or
    not its path is on the surface list: nobody could have listed a file that did not exist yet."""
    added = git("diff", "--name-status", "--no-renames", "-z", f"{base}..{head}", cwd=cwd).split("\0")
    paths = [added[i + 1] for i in range(0, len(added) - 1, 2) if added[i] == "A"]
    return [
        {"path": p, "name": p.rsplit("/", 1)[-1], "kind": "file"}
        for p in paths
        if classify(p, settings) == ("config", "shipped")
    ]


def impact_floor(rows: list[dict[str, Any]], breaking_ids: set[str], additions: list[dict[str, str]]) -> str:
    """The lowest semver level the facts allow: a confirmed break is major, a new public name minor,
    any other change to shipped code, configuration, infrastructure or dependencies patch."""
    if breaking_ids:
        return "major"
    if additions:
        return "minor"
    if any(r["scope"] == "shipped" and r["kind"] in SHIPPED_KINDS for r in rows):
        return "patch"
    return "none"


def hotspots(changes: list[FileChange], rows: list[dict[str, Any]], settings: Settings) -> list[dict[str, str]]:
    spots: list[dict[str, str]] = []
    kinds = {c.path: classify(c.path, settings) for c in changes}
    for change in changes:
        kind, scope = kinds[change.path]
        if kind == "tests" and change.removed > change.added:
            spots.append({"path": change.path, "why": f"tests shrank (+{change.added}/-{change.removed})"})
        elif kind == "ci" and "workflows" in change.path:
            spots.append({"path": change.path, "why": "a workflow changed: check permissions and what it can reach"})
        elif kind == "deps" and scope == "shipped":
            spots.append({"path": change.path, "why": "a shipped dependency or manifest changed"})
    shipped_code = any(r["kind"] == "code" and r["scope"] == "shipped" for r in rows)
    if shipped_code and not any(r["kind"] == "tests" for r in rows):
        spots.append({"path": "(no test file)", "why": "shipped code changed and no test did"})
    spots.extend(
        {
            "path": "(generated files)",
            "why": f"{row['added'] + row['removed']} generated lines: read the generator, not the output",
        }
        for row in rows
        if row["kind"] == "generated" and row["added"] + row["removed"] > HOTSPOT_BIG_GENERATED
    )
    return spots


# --------------------------------------------------------------------------------------------
# The description: tags, sections, groups, and the data block derived from them.
# --------------------------------------------------------------------------------------------

SECTION_RE = re.compile(r"<!-- prs:section (\w+) -->\n(.*?)\n<!-- /prs:section \1 -->", re.DOTALL)
OPEN_RE = re.compile(r"<!-- prs:section (\w+) -->")
DATA_RE = re.compile(r"<!-- prs:data\n(.*?)\n-->", re.DOTALL)
TITLE_RE = re.compile(r"<!-- prs:title (.*?) -->")
VERSION_RE = re.compile(r"<!-- prs:v(\d+) -->")
AUTO_MARK_RE = re.compile(r"(?m)^<!-- /?prs:auto [\w-]+ -->\n?")
KIND_LINE_RE = re.compile(rf"^\*\*(?:{'|'.join(CHANGE_KINDS.values())})\*\*: `[^`\n]*` into `[^`\n]*`$")
KIND_TARGET_RE = re.compile(rf"(?m)^\*\*(?:{'|'.join(CHANGE_KINDS.values())})\*\*: `[^`\n]*` into `([^`\n]*)`$")


def dump_data(data: dict[str, Any]) -> str:
    """JSON that cannot end its own comment: `--` and `<` are written as escapes, valid in a string."""
    raw = json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True)
    return raw.replace("--", "\\u002d\\u002d").replace("<", "\\u003c")


HEADING_RE = re.compile(r"\A## [^\n]*\n+")


def parse_sections(text: str) -> dict[str, str]:
    """Each section's text between its tags, without its `## Heading`: the tag names the section, and a
    reader that wants the body (a squash message, another skill) does not want the title of it. A folded
    section reads as if it stood open."""
    return {
        m.group(1): _open_body(m.group(1), HEADING_RE.sub("", m.group(2), count=1)) for m in SECTION_RE.finditer(text)
    }


# A section that declares nothing says so in one line, and all of those stand together in one closed `<details>`:
# a reviewer reads one line, and a program still finds each section by its tag. `seal` folds and opens them.
FOLDABLE = ("breaking", "actions", "review")
FOLD_RE = re.compile(r"<!-- prs:folded -->\n.*?\n<!-- /prs:folded -->\n*", re.DOTALL)
NO_ACTIONS = "Required:\n- None\n\nRecommended:\n- None"
NO_REVIEW = "Look at first:\n- None\n\nSafe to skip:\n- nothing to skip"
# A space may start only the first line: where one could start another round of the group, a failed match tried
# every way to split the sentence, twice as long for each word more.
NOTHING_BREAKS = re.compile(
    r"Semver impact: \*\*(none|patch|minor)\*\*\n+None\."
    r"((?: (?!- |Dismissed)[^\n]+)?(?:\n(?!\n|- |Dismissed)[^\n]+)*)"
)
ONE_LINE_RE = re.compile(r"\*\*[^*\n]+\*\*: none\.(?: Semver impact: \*\*(\w+)\*\*\.(?: ([^\n]*))?)?")
AUTO_WHOLE_RE = re.compile(r"<!-- prs:auto ([\w-]+) -->\n(.*)\n<!-- /prs:auto \1 -->", re.DOTALL)


EMPTY_HALF_RE = re.compile(
    r"(?m)\n*^(Required|Recommended|Look at first|Safe to skip):\n+(?:- None|(?:- )?nothing to skip)\.?$(?!\n+- )"
)
HIDDEN_HALF_RE = re.compile(r"<!-- prs:none ([\w ]+) -->")


def hide_empty_halves(text: str) -> str:
    """One half of a section says something and the other nothing: the empty one becomes a hidden mark, since
    "Safe to skip: nothing to skip" is a line to read that skips nothing."""
    return EMPTY_HALF_RE.sub(lambda m: f"\n<!-- prs:none {m.group(1)} -->", text)


def show_empty_halves(text: str) -> str:
    return HIDDEN_HALF_RE.sub(
        lambda m: f"\n{m.group(1)}:\n- {'nothing to skip' if m.group(1) == 'Safe to skip' else 'None'}", text
    )


def _unmarked(body: str) -> tuple[str, str]:
    """A section's text and the name of the computed part, when that part is all of it."""
    whole = AUTO_WHOLE_RE.fullmatch(body.strip())
    return (
        (whole.group(2).strip(), whole.group(1)) if whole and "prs:auto" not in whole.group(2) else (body.strip(), "")
    )


def _one_line(sid: str, body: str) -> str | None:
    """The line that says a section declares nothing, or None when it declares something."""
    text, auto = _unmarked(body)
    line = f"**{dict(SECTIONS)[sid]}**: none."
    if sid == "breaking":
        nothing = NOTHING_BREAKS.fullmatch(text)
        if not nothing:
            return None
        line += f" Semver impact: **{nothing.group(1)}**. {' '.join(nothing.group(2).split())}"
    elif re.sub(r"\n+", "\n", text) != re.sub(r"\n+", "\n", NO_ACTIONS if sid == "actions" else NO_REVIEW):
        return None
    return auto_block(auto, line.rstrip()) if auto else line.rstrip()


def _open_body(sid: str, body: str) -> str:
    """The full form of a section written as one line or with a hidden half; any other text as it is."""
    body = show_empty_halves(body)
    text, auto = _unmarked(body)
    line = ONE_LINE_RE.fullmatch(text) if sid in FOLDABLE else None
    if not line:
        return body
    full = {"actions": NO_ACTIONS, "review": NO_REVIEW}.get(sid) or (
        f"Semver impact: **{line.group(1)}**\n\n" + f"None. {line.group(2) or ''}".rstrip()
    )
    return auto_block(auto, full) if auto else full


def folded_sections(text: str) -> list[str]:
    return [sid for block in FOLD_RE.findall(text) for sid in OPEN_RE.findall(block)]


def _take_sections(text: str, sids: tuple[str, ...]) -> tuple[str, dict[str, str]]:
    """The text without these sections, and their bodies in full."""
    bodies = {sid: body for sid, body in parse_sections(text).items() if sid in sids}
    for sid in bodies:
        text = re.sub(
            rf"<!-- prs:section {sid} -->\n.*?\n<!-- /prs:section {sid} -->\n*", "", text, count=1, flags=re.DOTALL
        )
    return text, bodies


def unfold(text: str) -> str:
    """Every section open and in the format's own order."""
    text = show_empty_halves(text)
    if not FOLD_RE.search(text) or OPEN_RE.findall(text).count("changes") != 1:
        return text
    text, bodies = _take_sections(text, FOLDABLE)
    text = FOLD_RE.sub("", text)
    opened = [
        f"<!-- prs:section {sid} -->\n## {heading}\n\n{bodies[sid].strip(chr(10))}\n<!-- /prs:section {sid} -->\n\n"
        for sid, heading in SECTIONS
        if sid in bodies
    ]
    return text.replace("<!-- prs:section changes -->", "".join(opened) + "<!-- prs:section changes -->", 1)


def fold(text: str) -> str:
    """The sections that declare nothing as one line each, together and closed, after those that say something.
    Not while a placeholder is left: until then an author needs to see what there is to fill."""
    if TODO_RE.search(CODE_SPAN_RE.sub("", text)) or OPEN_RE.findall(text).count("changes") != 1:
        return text
    lines = {sid: _one_line(sid, body) for sid, body in parse_sections(text).items() if sid in FOLDABLE}
    empty = {sid: lines[sid] for sid in FOLDABLE if lines.get(sid)}
    if not empty:
        return hide_empty_halves(text)
    impact = parse_breaking(parse_sections(text)["breaking"])["impact"] if "breaking" in empty else ""
    says = {
        "breaking": f"no breaking change (semver impact {impact})",
        "actions": "nothing to do",
        "review": "no review notes",
    }
    title = ", ".join(says[sid] for sid in empty)
    text, _ = _take_sections(text, tuple(empty))
    block = [
        "<!-- prs:folded -->",
        "<details>",
        f"<summary>{title[0].upper()}{title[1:]}</summary>",
        "",
        *(f"<!-- prs:section {sid} -->\n{line}\n<!-- /prs:section {sid} -->\n" for sid, line in empty.items()),
        "</details>",
        "<!-- /prs:folded -->",
        "",
        "",
    ]
    text = hide_empty_halves(text)
    return text.replace("<!-- prs:section changes -->", "\n".join(block) + "<!-- prs:section changes -->", 1)


OWN_LINE_RE = re.compile(
    r"\s*(?:[-*+] |\d+[.)] |#{1,6} |>|\||<|```|Semver impact: |None\.|Dismissed candidates:|"
    r"(?:Required|Recommended|Look at first|Safe to skip|Ran|Not run):\s*$)|\s{4}"
)
"""A line that starts something, so that it is never the rest of the one before."""
STANDS_ALONE_RE = re.compile(r"\s*(?:#{1,6} |>|\||<|```|Semver impact: )|.*(?:  |\\|:)$")
"""A line nothing is joined to: a heading, a quote, a table, a marker, a header, or one that ends in a hard break."""


def join_wrapped(body: str) -> str:
    """Each paragraph and each bullet on one line. The host shows every line end of a description as a break, and
    a bullet's second line was no part of the action or the reason that a program read from it."""
    out: list[str] = []
    fenced = computed = False
    for line in body.splitlines():
        fence = line.lstrip().startswith("```")
        rest = line.strip() and not OWN_LINE_RE.match(line)
        if rest and out and out[-1].strip() and not (fenced or computed or STANDS_ALONE_RE.match(out[-1])):
            out[-1] += f" {line.strip()}"
        else:
            out.append(line)
        fenced ^= fence
        if line.startswith(("<!-- prs:auto", "<!-- /prs:auto")):
            computed = line.startswith("<!-- prs:auto")
    return "\n".join(out)


def unwrap(text: str) -> str:
    """The sections an author writes, without the line ends of the editor or the commit they came from."""
    for sid in ("summary", "breaking", "actions", "review", "verification"):
        found = re.search(rf"(?s)(?<=<!-- prs:section {sid} -->\n).*?(?=\n<!-- /prs:section {sid} -->)", text)
        if found:
            text = text[: found.start()] + join_wrapped(found.group(0)) + text[found.end() :]
    return text


def parse_data(text: str) -> dict[str, Any] | None:
    match = DATA_RE.search(text)
    if not match:
        return None
    try:
        loaded = json.loads(match.group(1))
    except json.JSONDecodeError:
        return None
    return loaded if isinstance(loaded, dict) else None


def parse_title(text: str) -> str:
    match = TITLE_RE.search(text)
    return match.group(1).strip() if match else ""


def parse_groups(section: str, names: tuple[str, ...]) -> dict[str, list[str]]:
    """Bullets under each group header. A line that is a header opens a group; text before the first
    header is ignored; `- None` is kept as a bullet so the caller can tell 'none' from 'forgot'."""
    groups: dict[str, list[str]] = {n: [] for n in names}
    current: str | None = None
    for line in section.splitlines():
        stripped = line.strip()
        if stripped in groups:
            current = stripped
        elif current and (m := BULLET_RE.match(stripped)):
            groups[current].append(m.group(1).strip())
        elif current and stripped.lower().rstrip(".") == "nothing to skip":
            groups[current].append(stripped)  # the placeholder's own words, put there without its dash
    return groups


def _impact_rank(impact: str) -> int:
    return IMPACTS.index(impact) if impact in IMPACTS else -1


def parse_breaking(section: str) -> dict[str, Any]:  # noqa: C901 — one small branch per line shape of the section
    impact = None
    items: list[dict[str, str | None]] = []
    dismissed: list[dict[str, str]] = []
    none = False
    errors: list[str] = []
    mode = "items"
    for line in section.splitlines():
        stripped = line.strip()
        if m := re.match(r"^Semver impact: \*\*(\w+)\*\*\s*$", stripped):
            # A release's computed part has its own such line: the author's may raise it and not lower it.
            impact = max(impact, m.group(1), key=_impact_rank) if impact else m.group(1)
            mode = "items"
        elif re.match(r"^None\.(\s|$)", stripped):
            none = True  # `None.` opens the line; the reason may follow it
        elif stripped == "Dismissed candidates:":
            mode = "dismissed"
        elif m := BULLET_RE.match(stripped):
            text = m.group(1).strip()
            cid = None
            if c := CANDIDATE_RE.match(text):
                cid, text = c.group(1), c.group(2)
            if mode == "dismissed":
                if not cid:
                    errors.append(f"a dismissed candidate needs its id in backticks: {text[:60]!r}")
                elif not text.strip():
                    errors.append(f"dismissed candidate {cid} needs a reason")
                else:
                    dismissed.append({"candidate": cid, "reason": text.strip()})
            else:
                parts = re.split(r"\s+[—-]\s+", text, maxsplit=1)
                what = parts[0].strip().strip("*").strip()
                if len(parts) < 2 or not parts[1].strip():
                    errors.append(f"a breaking change needs `**what** — migration`: {text[:60]!r}")
                else:
                    items.append({"candidate": cid, "what": what, "migration": parts[1].strip()})
    return {"impact": impact, "none": none, "items": items, "dismissed": dismissed, "errors": errors}


def parse_trailers(section: str) -> tuple[list[str], list[str]]:
    """The lines of the fenced block, and what is wrong with them."""
    match = re.search(r"```(?:text)?\n(.*?)\n```", section, re.DOTALL)
    if not match:
        return [], ["the trailers section needs a fenced block with the trailer lines"]
    lines = [line for line in match.group(1).splitlines() if line.strip()]
    problems = [f"not a one-line trailer (`Key: value`): {line[:70]!r}" for line in lines if not TRAILER_RE.match(line)]
    return lines, problems


def derive_data(text: str, facts: dict[str, Any]) -> dict[str, Any]:
    """Everything structured in a description, read from its prose plus the computed facts."""
    sections = parse_sections(text)
    breaking = parse_breaking(sections.get("breaking", ""))
    actions = parse_groups(sections.get("actions", ""), GROUPS["actions"])
    review = parse_groups(sections.get("review", ""), GROUPS["review"])
    verification = parse_groups(sections.get("verification", ""), GROUPS["verification"])
    trailers, _ = parse_trailers(sections.get("trailers", ""))

    def _none(items: list[str]) -> list[str]:
        return [i for i in items if i.lower().rstrip(".") != "none"]

    def _split(item: str) -> dict[str, str]:
        head, _, tail = item.partition(" — ")
        return {"what": head.strip(), "detail": tail.strip()}

    plan = next((t.split(": ", 1)[1] for t in trailers if t.startswith("Plan: ")), None)
    return {
        "schema": FORMAT_VERSION,
        # Absent in a description sealed before kinds were recorded, which stays valid until it is sealed again.
        **({"kind": facts["kind"]} if facts.get("kind") else {}),
        "title": parse_title(text),
        "impact": breaking["impact"],
        "synthetic": bool(facts.get("synthetic")),
        "breaking": breaking["items"],
        "dismissed": breaking["dismissed"],
        "actions": {"required": _none(actions["Required:"]), "recommended": _none(actions["Recommended:"])},
        "risk": [
            {"path": p.split(" — ")[0].strip("` "), "why": p.partition(" — ")[2]}
            for p in _none(review["Look at first:"])
        ],
        "skip": [_split(s) for s in _none(review["Safe to skip:"])],
        "verification": {"ran": _none(verification["Ran:"]), "not_ran": _none(verification["Not run:"])},
        "trailers": trailers,
        "plan": plan,
        "changes": facts["changes"],
        "candidates": [c["id"] for c in facts["candidates"]],
        "rollup": facts.get("rollup") or [],
    }


BUNDLE_NAMES, BUNDLE_FILES = 3, 5


def is_bundle(facts: dict[str, Any]) -> bool:
    """A release, or a replay of more than one commit: many changes under one description."""
    return facts.get("kind") == "release" or bool(facts.get("rollup")) or len(facts.get("replayed") or []) > 1


def render_surface(facts: dict[str, Any]) -> list[str]:
    """What moved on surface files, one bullet per file with its names listed inline: the path is said once
    instead of once per name, which is what made a pull request that adds a config file 200 lines long.
    A bundle names the first few and counts the rest, since each member's own description has them all."""
    short = is_bundle(facts)
    new_files = [a["path"] for a in facts.get("additions", []) if a.get("kind") == "file"]
    by_file: dict[str, dict[str, list[str]]] = {}
    for a in facts.get("additions", []):
        # A new file's keys all arrive with it: the file is the one fact, and its keys are one open away.
        if a.get("kind") != "file" and a["path"] not in new_files:
            by_file.setdefault(a["path"], {}).setdefault("added", []).append(a["name"])
    for c in facts.get("candidates", []):
        by_file.setdefault(c["path"], {}).setdefault(c["kind"], []).append(c["name"])
    if short and len(new_files) > BUNDLE_NAMES:
        lines = [f"- {len(new_files)} new files: {_some(new_files, BUNDLE_NAMES)}"]
    else:
        lines = [f"- new files: {', '.join(f'`{p}`' for p in new_files)}"] if new_files else []
    shown = sorted(by_file)[: BUNDLE_FILES if short else None]
    for path in shown:
        parts = [
            f"{kind}: {_some(by_file[path][kind], BUNDLE_NAMES if short else None)}"
            for kind in ("added", "removed", "changed")
            if kind in by_file[path]
        ]
        lines.append(f"- `{path}` — {'; '.join(parts)}")
    if len(by_file) > len(shown):
        lines.append(f"- and {len(by_file) - len(shown)} more files")
    return lines


def render_changes(facts: dict[str, Any]) -> str:
    ch = facts["changes"]
    lines = [
        f"Compared `{ch['base'][:8]}..{ch['head'][:8]}` ({ch['base_ref']} to {ch['head_ref']}): "
        f"**{_count(ch['files'], 'file')}, +{ch['added']} -{ch['removed']}**.",
        "<!-- computed from the diff; `seal` regenerates this section -->",
        "",
        "| Kind | Reaches | Files | Added | Removed |",
        "| --- | --- | --- | --- | --- |",
    ]
    lines.extend(
        f"| **{row['kind']}** | {row['scope']} | {row['files']} | {row['added']} | {row['removed']} |"
        for row in ch["rows"]
    )
    lines.append(f"| **Total** | | {ch['files']} | {ch['added']} | {ch['removed']} |")
    # What a back merge carries was listed where it was made; repeated here it would hide the residue.
    surface = [] if facts.get("kind") == "back-merge" else render_surface(facts)
    if surface:
        lines += ["", "Public names and keys that moved on a surface file:", "", *surface]
    return "\n".join(lines)


def parse_table(section: str) -> tuple[list[tuple[str, str, int, int, int]], tuple[int, int, int] | None]:
    rows = []
    total = None
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 5 or not cells[2].isdigit():
            continue
        kind = cells[0].strip("*")
        if kind == "Total":
            total = (int(cells[2]), int(cells[3]), int(cells[4]))
        else:
            rows.append((kind, cells[1], int(cells[2]), int(cells[3]), int(cells[4])))
    return rows, total


def assemble(title: str, sections: dict[str, str], data: dict[str, Any]) -> str:
    out = [f"<!-- prs:v{FORMAT_VERSION} -->", f"<!-- prs:title {title} -->", ""]
    for sid, heading in SECTIONS:
        out += [
            f"<!-- prs:section {sid} -->",
            f"## {heading}",
            "",
            sections[sid].strip("\n"),
            f"<!-- /prs:section {sid} -->",
            "",
        ]
    out += ["<!-- prs:data", dump_data(data), "-->", ""]
    return "\n".join(out)


def replace_section(text: str, sid: str, content: str) -> str:
    # A section written by hand may hold only its heading, or nothing: it is filled all the same.
    pattern = re.compile(rf"(<!-- prs:section {sid} -->)(\n## [^\n]*)?.*?(\n<!-- /prs:section {sid} -->)", re.DOTALL)
    heading = f"\n## {dict(SECTIONS)[sid]}"
    return pattern.sub(
        lambda m: m.group(1) + (m.group(2) or heading) + "\n\n" + content.strip("\n") + m.group(3), text, count=1
    )


def replace_data(text: str, data: dict[str, Any]) -> str:
    block = f"<!-- prs:data\n{dump_data(data)}\n-->"
    if DATA_RE.search(text):
        return DATA_RE.sub(lambda _: block, text, count=1)
    return text.rstrip("\n") + "\n\n" + block + "\n"


# --------------------------------------------------------------------------------------------
# Facts: the live diff, computed once and used by describe, seal and check alike.
# --------------------------------------------------------------------------------------------


def commit_ref(ref: str, cwd: str | Path | None) -> str:
    return git("rev-parse", "--verify", f"{ref}^{{commit}}", cwd=cwd).strip()


def replayed_commits(base: str, head: str, cwd: str | Path | None) -> list[str]:
    """The commits of a replayed change, each with the day it was first made."""
    listed = git("log", "--reverse", "--no-merges", "--date=short", "--format=%ad %s", f"{base}..{head}", cwd=cwd)
    return listed.splitlines()


def replay_block(facts: dict[str, Any]) -> str:
    return "\n".join(["What it replays:", "", *(f"- {c}" for c in facts["replayed"])])


def gather_facts(
    base_ref: str,
    head_ref: str,
    cwd: str | Path | None,
    *,
    base_sha: str | None = None,
    head_sha: str | None = None,
    synthetic: bool = False,
    rollup: list[int] | None = None,
    kind: str | None = None,
) -> dict[str, Any]:
    """`base_sha`/`head_sha` pin a recorded comparison, so a check run later sees the same diff. `rollup` is the
    PR numbers a release description aggregates, fixed when it was written."""
    settings = load_settings(cwd)
    if head_ref == "HEAD":
        # `HEAD` means nothing to the next reader of the description; the branch name does.
        name = current_branch(cwd)
        head_ref = name if name != "HEAD" else head_ref
    head = head_sha or commit_ref(head_ref, cwd)
    base = base_sha or git("merge-base", base_ref, head, cwd=cwd).strip()
    changes = numstat(base, head, cwd)
    settings.dev_manifests = dev_only_manifests(base, head, [c.path for c in changes], cwd)
    rows = rows_for(changes, settings)
    candidates, additions = find_candidates(base, head, changes, settings, cwd)
    additions += new_config_files(base, head, settings, cwd)
    moves: list[dict[str, Any]] = []
    if kind == "back-merge":
        candidates = []  # answered in the pull requests that made them; the branch's own part is its residue
    elif kind == "dependency-bump":
        moves = dependency_moves(base, head, [c.path for c in changes], cwd)
        candidates, additions = without_moved(candidates, moves), without_moved(additions, moves)
    return {
        "kind": kind,
        "moves": moves,
        "synthetic": synthetic,
        "replayed": replayed_commits(base, head, cwd) if synthetic else [],
        "rollup": rollup or [],
        "changes": {
            "base_ref": base_ref,
            "head_ref": head_ref,
            "base": base,
            "head": head,
            **totals(rows),
            "rows": rows,
        },
        "candidates": candidates,
        "additions": additions,
        "surface_files": [c.path for c in changes if is_surface(c.path, settings)],
        "hotspots": hotspots(changes, rows, settings),
    }


def warn_of_stale_base(base_ref: str, head: str, cwd: str | Path | None) -> None:
    """A base named without `origin/` is this clone's own branch, which stays behind while pull requests are merged
    on the host. The description then covers those changes again, and agrees with itself while it does."""
    local, tracked = f"refs/heads/{base_ref}", f"refs/remotes/origin/{base_ref}"
    if not all(git("rev-parse", "--verify", "--quiet", ref, cwd=cwd, check=False).strip() for ref in (local, tracked)):
        return
    used = git("merge-base", local, head, cwd=cwd, check=False).strip()
    there = git("merge-base", tracked, head, cwd=cwd, check=False).strip()
    if used and there and used != there and _contains(there, used, cwd):
        count = git("rev-list", "--count", f"{used}..{there}", cwd=cwd).strip()
        print(
            f"warning: the local `{base_ref}` ({used[:8]}) is behind `origin/{base_ref}` ({there[:8]}), so this "
            f"describes {count} commit(s) that are there already: pass --base origin/{base_ref}",
            file=sys.stderr,
        )


def refuse_base_behind_host(text: str, base_name: str, cwd: Path, file: str) -> None:
    """A description compared with an older commit than the branch on the host holds says too much, and `merge`
    would write it into the squash commit."""
    data = parse_data(text) or {}
    changes = data.get("changes") or {}
    if data.get("synthetic") or not changes.get("base"):
        return
    try:
        tip = remote_tips(cwd, base_name).get(base_name)
    except ToolError:
        return  # the host cannot be asked; `gh` says so itself in a moment
    if not tip:
        return
    if git("cat-file", "-t", tip, cwd=cwd, check=False).strip() != "commit":
        git("fetch", "origin", f"refs/heads/{base_name}", cwd=cwd, check=False)
    there = git("merge-base", tip, changes["head"], cwd=cwd, check=False).strip()
    if there and there != changes["base"] and _contains(there, changes["base"], cwd):
        raise ToolError(
            f"this description is compared with {changes['base'][:8]}, and `{base_name}` on the host already has "
            f"what came after it, up to {there[:8]}: run `seal {file} --base origin/{base_name}`, read it again"
        )


def gate_trailers(cwd: str | Path | None, repo: Repo | None, head: str = "HEAD") -> list[str]:
    """`Verified:` lines from evidence recorded for the tree of the commit described, and only from a run on a
    clean working copy."""
    if repo is None:
        return []
    tree = git("rev-parse", f"{head}^{{tree}}", cwd=cwd).strip()
    checked_out = git("rev-parse", "HEAD^{tree}", cwd=cwd).strip()
    if tree == checked_out and git("status", "--porcelain", cwd=cwd).strip():
        return []
    path = repo.state / "evidence.jsonl"
    if not path.is_file():
        return []
    lines, seen = [], set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(raw)
        if rec["tree"] == tree and not rec.get("dirty") and rec["exit"] == 0 and rec["cmd"] not in seen:
            seen.add(rec["cmd"])
            lines.append(f"Verified: {rec['cmd']} (exit 0, {rec['seconds']}s)")
    return lines


def refresh_verified(text: str, cwd: str | Path | None, head: str = "HEAD") -> str:
    """Re-seal after a fix: the `Verified:` lines the ledger can back for this tree replace the ones written
    when the description was started, so a description carries the proof of the commit it describes. With no
    evidence for this tree (dirty, never run, or failing) the block is left alone."""
    try:
        repo: Repo | None = resolve_repo(None, cwd)
    except ToolError:
        return text
    fresh = gate_trailers(cwd, repo, head)
    if not fresh:
        return text
    lines, _ = parse_trailers(parse_sections(text).get("trailers", ""))
    kept = [line for line in lines if not line.startswith("Verified:")]
    return replace_section(text, "trailers", "```text\n" + "\n".join([*kept, *fresh]) + "\n```")


def said_of_checks(base: str, head: str, cwd: str | Path | None) -> dict[str, str]:
    """What the commits' own `Verified:` and `Not-verified:` lines say, as the bullets of the verification section.
    They are the author's words to go on from; the `Verified:` trailer still comes from the gate's record alone."""
    raw = git("log", "--reverse", "--format=%(trailers:only,unfold)", f"{base}..{head}", cwd=cwd).splitlines()
    ran = _without_repeats(dict.fromkeys(x.partition(": ")[2] for x in raw if x.startswith("Verified: ")))
    missed = dict.fromkeys(x.partition(": ")[2] for x in raw if x.startswith("Not-verified: "))
    return {
        "- <TODO: command — result>": "\n".join(f"- {x}" for x in ran),
        "- <TODO: what was not run — why, or None>": "\n".join(
            "- " + re.sub(r"^(.*\S) \((.*)\)$", r"\1 — \2", x) for x in missed
        ),
    }


def _without_repeats(said: Iterable[str]) -> list[str]:
    """Without a line that another one says and adds to: `X` beside `X; Y` or `X on the swept tree`. A line that
    only goes on with another argument (`pytest tests/e2e`) is another run and stays."""
    lines = list(said)
    return [x for x in lines if not any(y.startswith((f"{x};", f"{x},", f"{x} on ")) for y in lines)]


def commit_trailers(base: str, head: str, cwd: str | Path | None) -> list[str]:
    raw = git("log", "--format=%(trailers:only,unfold)", f"{base}..{head}", cwd=cwd)
    seen: list[str] = []
    for line in raw.splitlines():
        if TRAILER_RE.match(line) and line not in seen and not line.startswith(("Verified:", "Not-verified:")):
            seen.append(line)
    return seen


# --------------------------------------------------------------------------------------------
# A release aggregates its pull requests: what each declared is what the release must say.
# --------------------------------------------------------------------------------------------

SQUASH_PR_RE = re.compile(r"\(#(\d+)\)\s*$")


def released_numbers(repo: Repo, production: str) -> set[int]:
    """PR numbers an earlier merged release into `production` already aggregated."""
    seen: set[int] = set()
    for page in (repo.cache / "prs").glob("*.md"):
        if page.name.endswith(".body.md") or page.name == "index.md":
            continue
        text = page.read_text(encoding="utf-8")
        if f'base: "{production}"' in text and 'state: "MERGED"' in text:
            body = page.with_name(f"{page.stem}.body.md")
            data = parse_data(body.read_text(encoding="utf-8")) if body.is_file() else None
            seen.update((data or {}).get("rollup") or [])
    return seen


def numbers_in_range(repo: Repo, base: str, head: str, cwd: str | Path | None) -> set[int]:
    """The PRs whose squash commit lies in `base..head`: by the merge commit each cached PR page records, and
    by the `(#N)` in a subject, because either alone misses a PR (a commit made before the suffix existed, or
    a PR that has not been fetched yet). One whose number a commit of `base` also carries was brought there by
    a hotfix and has shipped, though its first commit lies in the range."""
    in_range = set(git("rev-list", f"{base}..{head}", cwd=cwd).split())
    found, shipped = (
        {
            int(m.group(1))
            for s in git("log", "--format=%s", span, cwd=cwd).splitlines()
            if (m := SQUASH_PR_RE.search(s))
        }
        for span in (f"{base}..{head}", base)
    )
    for page in (repo.cache / "prs").glob("*.md"):
        if page.name.endswith(".body.md") or page.name == "index.md":
            continue
        match = re.search(r'^merge_commit: "([0-9a-f]{40})"', page.read_text(encoding="utf-8"), re.MULTILINE)
        if match and match.group(1) in in_range:
            found.add(int(page.stem))
    return found - shipped


def host_title(number: int, repo: Repo) -> str:
    """What a cached pull request is called, for one whose description this skill did not write."""
    page = repo.cache / "prs" / f"{number}.md"
    found = re.search(r"(?m)^title: (\".*\")$", page.read_text(encoding="utf-8")) if page.is_file() else None
    return json.loads(found.group(1)) if found else ""


def is_back_merge(number: int, repo: Repo) -> bool:
    """A `sync/*` pull request lies in the next release's range and is no part of what it ships."""
    load_cached_body(repo, number, refresh=False)
    page = (repo.cache / "prs" / f"{number}.md").read_text(encoding="utf-8")
    return re.search(r'(?m)^head: "sync/', page) is not None


def rollup_items(numbers: list[int], repo: Repo) -> list[dict[str, Any]]:
    items = []
    for number in numbers:
        data = parse_data(load_cached_body(repo, number, refresh=False)) or {}
        items.append(
            {
                "number": number,
                "title": data.get("title") or host_title(number, repo) or "(no title)",
                "impact": data.get("impact") or "unknown",
                "breaking": data.get("breaking") or [],
                "dismissed": data.get("dismissed") or [],
                "required": (data.get("actions") or {}).get("required") or [],
                "recommended": (data.get("actions") or {}).get("recommended") or [],
            }
        )
    return items


def release_members(facts: dict[str, Any], old: dict[str, Any], repo: Repo, cwd: str | Path | None) -> list[int]:
    """The members a release description recorded, and those merged since the head it recorded."""
    recorded = list(old.get("rollup") or [])
    ch, before = facts["changes"], (old.get("changes") or {}).get("head")
    if not before or before == ch["head"]:
        return recorded
    arrived = numbers_in_range(repo, ch["base"], ch["head"], cwd)
    if git("cat-file", "-t", before, cwd=cwd, check=False).strip() == "commit":
        arrived &= numbers_in_range(repo, before, ch["head"], cwd)
    else:
        arrived -= released_numbers(repo, bare_ref(ch["base_ref"]))  # rewritten away: judge the whole range again
    new = {n for n in arrived - set(recorded) if not is_back_merge(n, repo)}
    return sorted({*recorded, *new})


def direct_commits(facts: dict[str, Any], repo: Repo, production: str, cwd: str | Path | None) -> list[dict[str, str]]:
    """The commits made on the branch itself, by no pull request, whose `Impact:` trailer says users see them.
    A squashed release leaves the ones before it in every later range, so what its head held is left out."""
    ch = facts["changes"]
    members, released = set(), []
    for page in (repo.cache / "prs").glob("*.md"):
        if page.name.endswith(".body.md") or page.name == "index.md":
            continue
        text = page.read_text(encoding="utf-8")
        members.update(re.findall(r'(?m)^merge_commit: "([0-9a-f]{40})"', text))
        body = page.with_name(f"{page.stem}.body.md")
        if f'base: "{production}"' in text and 'state: "MERGED"' in text and body.is_file():
            data = parse_data(body.read_text(encoding="utf-8")) or {}
            released += [head] if (head := (data.get("changes") or {}).get("head")) else []
    form = (
        "--format=%H%x1f%s%x1f%(trailers:key=Impact,valueonly,separator=%x2c)%x1f%(trailers:key=Back-merge,valueonly)"
    )
    out = git(
        "log", "-z", "--first-parent", "--ignore-missing", form, ch["head"], "--not", ch["base"], *released, cwd=cwd
    )
    found = []
    for sha, subject, impact, back in (x.split("\x1f") for x in out.split("\0") if x):
        said = [i for i in IMPACTS if i in impact.replace(",", " ").split()]
        if said and said[-1] != "none" and not back.strip() and sha not in members and not SQUASH_PR_RE.search(subject):
            found.append({"sha": sha, "title": subject, "impact": said[-1]})
    return found[::-1]


def highest_impact(items: Sequence[Mapping[str, Any]]) -> str:
    known = [i["impact"] for i in items if i["impact"] in IMPACTS]
    return max(known, key=IMPACTS.index) if known else "none"


# --------------------------------------------------------------------------------------------
# describe, seal
# --------------------------------------------------------------------------------------------


def breaking_lines(facts: dict[str, Any], floor: str) -> list[str]:
    """The breaking section's skeleton: the floor, then every candidate left open for the author."""
    lines = [f"Semver impact: **{floor}**", ""]
    if not facts["candidates"]:
        return [
            *lines,
            "None. <TODO: say what makes you sure, or list the breaking changes as `- **what** — migration`>",
        ]
    return [*lines, *(_open_candidate(c) for c in facts["candidates"]), "", "Dismissed candidates:", ""]


def _open_candidate(c: dict[str, Any]) -> str:
    return (
        f"- `{c['id']}` {c['kind']} `{c['name']}` in `{c['path']}` line {c['line']}: "
        "<TODO: either move this line here as `**what** — migration`, or under Dismissed candidates with a reason>"
    )


# --------------------------------------------------------------------------------------------
# What a release takes from its pull requests: computed, so a later candidate's fixes reach the description
# without an author. What only the release can say (an overview, a candidate nobody answered) stays outside.
# --------------------------------------------------------------------------------------------


def _unanswered(facts: dict[str, Any], items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The candidates of a release's own diff that none of its pull requests answered."""
    answered = {b.get("candidate") for i in items for b in i["breaking"]}
    answered |= {d["candidate"] for i in items for d in i["dismissed"]}
    return [c for c in facts["candidates"] if c["id"] not in answered]


def release_blocks(facts: dict[str, Any], items: list[dict[str, Any]], direct: list[dict[str, str]]) -> dict[str, str]:
    """The computed parts of a release description, by name."""
    live = {c["id"] for c in facts["candidates"]}
    floor = impact_floor(facts["changes"]["rows"], set(), facts["additions"])
    impact = max([floor, highest_impact(items), highest_impact(direct)], key=IMPACTS.index)
    breaking = [f"Semver impact: **{impact}**", ""]
    dismissed: list[str] = []
    breaks = [(i["number"], b) for i in items for b in i["breaking"]]
    for number, b in breaks:
        # A name one member removed and another brought back is no candidate of the whole range.
        cid = f"`{b['candidate']}` " if b.get("candidate") in live else ""
        breaking.append(f"- {cid}**{b['what']}** — {b['migration']} (from #{number})")
    for item in items:
        dismissed += [
            f"- `{d['candidate']}` {d['reason']} (from #{item['number']})"
            for d in item["dismissed"]
            if d["candidate"] in live
        ]
    if not breaks and not _unanswered(facts, items) and highest_impact(direct) != "major":
        breaking.append("None. No pull request in this release declared a breaking change.")
    if dismissed:
        breaking += ["", "Dismissed candidates:", "", *dismissed]
    required = [f"- {a} (from #{i['number']})" for i in items for a in i["required"]]
    recommended = [f"- {a} (from #{i['number']})" for i in items for a in i["recommended"]]
    says = {"none": "nothing for users", "unknown": "impact not declared"}
    listing = [f"- #{i['number']} {i['title']} ({says.get(i['impact'], i['impact'])})" for i in items]
    alone = [f"- `{c['sha'][:8]}` {c['title']} ({c['impact']})" for c in direct]
    return {
        "members": "\n".join(
            ["Pull requests in this release:", "", *listing]
            if listing
            else ["No pull request was found in this range."]
        )
        + ("\n".join(["", "", "Committed without a pull request:", "", *alone]) if alone else ""),
        "breaking": "\n".join(breaking).rstrip("\n"),
        "actions": "\n".join(
            ["Required:", *(required or ["- None"]), "", "Recommended:", *(recommended or ["- None"])]
        ),
    }


def release_sections(
    facts: dict[str, Any], items: list[dict[str, Any]], direct: list[dict[str, str]]
) -> dict[str, str]:
    """The sections of a release that differ from another change's: an author's part, then the computed one."""
    blocks = release_blocks(facts, items, direct)
    breaking = auto_block("breaking", blocks["breaking"])
    if unanswered := _unanswered(facts, items):
        breaking = "\n".join(
            [
                "Candidates found on a surface file that no pull request in this release answered:",
                "",
                *(_open_candidate(c) for c in unanswered),
                "",
                breaking,
            ]
        )
    return {
        "summary": "<TODO: what this release is for, in under 100 words; the list below says what is in it>\n\n"
        + auto_block("version", "")
        + "\n\n"
        + auto_block("members", blocks["members"]),
        "breaking": breaking,
        "actions": auto_block("actions", blocks["actions"]),
        "review": NO_REVIEW,
    }


# --------------------------------------------------------------------------------------------
# What a hotfix, a revert, a dependency bump and a regenerated file say that another change does not.
# --------------------------------------------------------------------------------------------

VERSION_FILES = ("pyproject.toml", "package.json", "Cargo.toml", "mod.json", "setup.cfg", "__init__.py", "VERSION")
VERSION_LINE = re.compile(r"""(?m)^\s*"?(?:__)?version(?:__)?"?\s*[:=]\s*["']?([^"'\s,]+)""")


def file_at(ref: str, path: str, cwd: str | Path | None) -> str:
    """A file's text at a commit; empty where it does not exist."""
    return git("show", f"{ref}:{path}", cwd=cwd, check=False)


def version_changes(base: str, head: str, paths: list[str], cwd: str | Path | None) -> list[tuple[str, str, str]]:
    """Each changed file whose own version line moved: path, before, after."""

    def version(ref: str, path: str) -> str:
        text = file_at(ref, path, cwd)
        found = VERSION_LINE.search(text)
        return text.strip() if path.rsplit("/", 1)[-1] == "VERSION" else found.group(1) if found else ""

    named = [p for p in paths if p.rsplit("/", 1)[-1] in VERSION_FILES]
    moved = [(p, version(base, p), version(head, p)) for p in named]
    return [(p, old, new) for p, old, new in moved if new and old != new]


def tag_name(version: str, cwd: str | Path | None) -> str:
    """The tag a version gets here: with a `v` unless this repository's tags have none."""
    tags = git("tag", "--list", cwd=cwd).split()
    bare = any(re.match(r"\d+\.\d", t) for t in tags) and not any(re.match(r"v\d", t) for t in tags)
    return version if bare else f"v{version}"


def branch_version(head_ref: str) -> str:
    """The version a `release/*` or `hotfix/*` branch is named for."""
    match = re.match(r"(?:release|hotfix)/v?(\d+\.\d+\S*)$", bare_ref(head_ref))
    return match.group(1) if match else ""


def open_branches(pattern: str, landed_in: str | None, cwd: str | Path | None) -> dict[str, str]:
    """Branches matching a pattern, as this clone last saw them, without those that have wholly landed."""
    found: dict[str, str] = {}
    for prefix in ("refs/remotes/origin/", "refs/heads/"):
        for ref in git("for-each-ref", "--format=%(refname)", prefix + pattern, cwd=cwd).split():
            found.setdefault(ref.removeprefix(prefix), ref)
    return {name: ref for name, ref in found.items() if not (landed_in and _contains(landed_in, ref, cwd))}


def hotfix_block(facts: dict[str, Any], cwd: str | Path | None) -> str:
    """The version line, and where else the fix has to land and what it will conflict with there."""
    ch = facts["changes"]
    paths = [c.path for c in numstat(ch["base"], ch["head"], cwd)]
    versions = version_changes(ch["base"], ch["head"], paths, cwd)
    named = branch_version(ch["head_ref"])
    if versions:
        moved = "; ".join(f"`{old or 'none'}` to `{new}` in `{path}`" for path, old, new in versions)
        lines = [f"- Version: {moved}."]
    elif named:
        lines = [f"- Version: `{named}`, from the branch's name; no version line changes."]
    else:
        lines = ["- Version: none named, neither by the branch nor by a version line."]
    target = bare_ref(ch["base_ref"])
    if target.startswith("support/"):
        return "\n".join([*lines, f"- Also has to reach: nothing. `{target}` is an old line, and no sync follows it."])
    others = open_branches("release/*", ch["base"], cwd) or open_branches("develop", None, cwd)
    others.pop(target, None)
    if not others:
        return "\n".join([*lines, "- Also has to reach: nothing. There is no open release and no `develop`."])
    tag = tag_name(named, cwd) if named else "its tag"
    for name, ref in sorted(others.items()):
        then = "; `develop` gets it when that release comes back" if name.startswith("release/") else ""
        lines.append(f"- Also has to reach: `{name}`, by the back merge that follows `{tag}`{then}.")
        lines.append(f"  {_conflict_note(ref, name, ch['head'], [p for p, *_ in versions], cwd)}")
    return "\n".join(lines)


def _conflict_note(ref: str, name: str, head: str, version_files: list[str], cwd: str | Path | None) -> str:
    merged = _auto_merge(ref, head, cwd)
    if merged is None:
        return "Whether it conflicts there is unknown: this git could not try the merge (it needs 2.38 or newer)."
    conflicts = merged[1]
    if not conflicts:
        return "It merges there without a conflict."
    own = [f"`{p}`" for p in conflicts if p in version_files]
    rest = [f"`{p}`" for p in conflicts if p not in version_files]
    notes = [f"on {', '.join(own)}, where the version line of `{name}` stays"] if own else []
    notes += [f"on {', '.join(rest)}, which needs both sides read"] if rest else []
    return f"It will conflict there {' and '.join(notes)}."


REVERTED_RE = re.compile(r"This reverts commit ([0-9a-f]{7,64})")


def reverted_commits(ch: dict[str, Any], cwd: str | Path | None) -> list[tuple[str, str]]:
    """What a revert takes out, as commit and subject: from git's own sentence in the messages, else from the
    pull request the branch is named for (`revert-12-feature/x`, as the host names it)."""
    messages = git("log", "--reverse", "--format=%B", f"{ch['base']}..{ch['head']}", cwd=cwd)
    shas = list(dict.fromkeys(REVERTED_RE.findall(messages)))
    number = re.match(r"revert-(\d+)-", bare_ref(ch["head_ref"]))
    if not shas and number:
        suffix = f"(#{number.group(1)})"
        shas = git("log", "-1", "--format=%H", "--fixed-strings", f"--grep={suffix}", ch["base"], cwd=cwd).split()
        if not shas:
            return [("", f"#{number.group(1)}")]
    return [(sha, git("log", "-1", "--format=%s", sha, cwd=cwd, check=False).strip()) for sha in shas]


def revert_block(facts: dict[str, Any], cwd: str | Path | None) -> str:
    """What is taken out, and whether anybody already has it. Empty when neither the messages nor the branch say."""
    ch = facts["changes"]
    lines = []
    for sha, subject in reverted_commits(ch, cwd):
        if not sha or not subject:
            lines.append(
                f"- {subject or f'`{sha[:8]}`'}: its commit is not in this clone, so what shipped it is unknown."
            )
            continue
        tag = next(iter(git("tag", "--contains", sha, "--sort=creatordate", cwd=cwd).splitlines()), "")
        shipped = f"shipped in `{tag}`, so users may already rely on it" if tag else "in no tag, so no release has it"
        holding = [n for n, r in open_branches("release/*", ch["base"], cwd).items() if _contains(r, sha, cwd)]
        also = f"; also in the open `{'`, `'.join(sorted(holding))}`" if holding else ""
        lines.append(f"- `{sha[:8]}` {subject}: {shipped}{also}.")
    return "\n".join(["Takes out:", "", *lines]) if lines else ""


# What each file that pins a dependency says, and where a reader finds that dependency's own history.
REGISTRY_PAGES = {
    "pypi": ("https://pypi.org/project/{name}/", "{version}/"),
    "npm": ("https://www.npmjs.com/package/{name}", "/v/{version}"),
    "crates": ("https://crates.io/crates/{name}", "/{version}"),
    "go": ("https://pkg.go.dev/{name}", "@v{version}"),
    "actions": ("https://github.com/{name}/releases", ""),
}
MANIFESTS = ("pyproject.toml", "package.json", "Cargo.toml")
REQUIREMENT_RE = re.compile(r"^\s*([A-Za-z0-9][\w.-]*)\s*(?:\[[^\]]*\])?\s*((?:[=<>!~]=?|===).*)$")
USES_RE = re.compile(r"(?m)^\s*(?:-\s*)?uses:\s*[\"']?([\w.-]+/[\w./-]+)@([^\s\"'#]+)[\"']?(?:\s*#\s*(\S+))?")
FROM_RE = re.compile(r"(?mi)^FROM\s+(?:--\S+\s+)?([^\s:@]+):([^\s@]+)")
GO_RE = re.compile(r"(?m)^\s*(?:require\s+)?([\w-]+(?:\.[\w-]+)+/\S+)\s+(v\d\S*)")
MAX_LISTED = 10


def _python_requirements(manifest: dict[str, Any]) -> dict[str, str]:
    project = manifest.get("project") or {}
    groups = [project.get("dependencies"), *(project.get("optional-dependencies") or {}).values()]
    groups += [
        *(manifest.get("dependency-groups") or {}).values(),
        (manifest.get("build-system") or {}).get("requires"),
    ]
    found = [REQUIREMENT_RE.match(r.split(";")[0]) for g in groups for r in g or [] if isinstance(r, str)]
    return {m.group(1): m.group(2).strip() for m in found if m}


def _tables(manifest: dict[str, Any], *names: str) -> dict[str, str]:
    pinned: dict[str, str] = {}
    for name in names:
        for key, value in (manifest.get(name) or {}).items():
            version = value.get("version") if isinstance(value, dict) else value
            if isinstance(version, str):
                pinned[key] = version
    return pinned


def _pinned(path: str, text: str) -> tuple[str, dict[str, str]]:
    """The ecosystem of a file that names dependencies, and each one's version or constraint in it."""
    name = path.rsplit("/", 1)[-1]
    if name in ("uv.lock", "poetry.lock", "Cargo.lock"):
        own = ("editable", "virtual", "directory")
        packages = [
            p for p in tomllib.loads(text).get("package") or [] if not any(k in (p.get("source") or {}) for k in own)
        ]
        found = {p["name"]: p["version"] for p in packages if "version" in p}
        return "crates" if name == "Cargo.lock" else "pypi", found
    if name == "package-lock.json":
        packages = json.loads(text).get("packages") or {}
        return "npm", {
            k.rpartition("node_modules/")[2]: v["version"]
            for k, v in packages.items()
            if "node_modules/" in k and "version" in v
        }
    if name == "pyproject.toml":
        return "pypi", _python_requirements(tomllib.loads(text))
    if re.fullmatch(r"requirements.*\.txt", name):
        lines = [REQUIREMENT_RE.match(re.split(r";| #| --hash", x)[0]) for x in text.splitlines()]
        return "pypi", {m.group(1): m.group(2).strip() for m in lines if m}
    if name == "package.json":
        kinds = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
        return "npm", _tables(json.loads(text), *kinds)
    if name == "Cargo.toml":
        return "crates", _tables(tomllib.loads(text), "dependencies", "dev-dependencies", "build-dependencies")
    if name == "go.mod":
        return "go", dict(GO_RE.findall(text))
    if name.startswith("Dockerfile"):
        return "docker", dict(FROM_RE.findall(text))
    if name.endswith((".yml", ".yaml")):
        return "actions", {"/".join(uses.split("/")[:2]): note or ref for uses, ref, note in USES_RE.findall(text)}
    return "", {}


def pinned(path: str, text: str) -> tuple[str, dict[str, str]]:
    try:
        return _pinned(path, text) if text else ("", {})
    except (ValueError, AttributeError, TypeError, KeyError):
        return "", {}  # not the shape its name promises: the change table still counts it


def own_page(path: str, text: str, name: str) -> str | None:
    """Where a locked package comes from when that is not its ecosystem's public registry: its git repository, or
    "" for a private index. None says the public registry, whose page can be linked."""
    try:
        if path.endswith("package-lock.json"):
            entry = (json.loads(text).get("packages") or {}).get(f"node_modules/{name}") or {}
            origin = str(entry.get("resolved") or "https://registry.npmjs.org/")
        elif path.endswith(".lock"):
            packages = tomllib.loads(text).get("package") or []
            source = next((p.get("source") for p in packages if p.get("name") == name), None) or ""
            if isinstance(source, dict):
                source = next((source[k] for k in ("git", "registry", "url") if k in source), "")
            origin = str(source)
        else:
            return None
    except (ValueError, AttributeError, TypeError):
        return None
    if not origin or re.search(r"//(pypi\.org|registry\.npmjs\.org|github\.com/rust-lang/crates\.io-index)", origin):
        return None
    repository = re.search(r"https://[^\s?#@]+", origin)
    return repository.group(0) if repository and "git" in origin else ""


def same_package(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def dependency_moves(base: str, head: str, paths: list[str], cwd: str | Path | None) -> list[dict[str, Any]]:
    """Each dependency whose version differs between two commits, read from whole files and not from diff lines:
    a lock file's version line does not say whose it is. A lock file's exact version wins over a constraint."""
    moves: dict[str, dict[str, Any]] = {}
    direct: set[str] = set()
    exact = (".lock", "package-lock.json")
    for path in sorted(paths, key=lambda p: p.endswith(exact), reverse=True):
        (kind, old), (kind_now, new) = pinned(path, file_at(base, path, cwd)), pinned(path, file_at(head, path, cwd))
        folder = path.rpartition("/")[0]
        for manifest in MANIFESTS if path.endswith(exact) else ():
            beside = f"{folder}/{manifest}" if folder else manifest
            direct |= {same_package(n) for n in pinned(beside, file_at(head, beside, cwd))[1]}
        for name in sorted({*old, *new}):
            if old.get(name) == new.get(name):
                continue
            move = moves.setdefault(
                same_package(name) if (kind_now or kind) == "pypi" else name,
                {"name": name, "ecosystem": kind_now or kind, "old": old.get(name), "new": new.get(name), "files": []},
            )
            move["files"].append(path)
            move.setdefault("page", own_page(path, file_at(head, path, cwd), name))
            if not path.endswith(exact):
                direct.add(same_package(name))
    for move in moves.values():
        move["direct"] = same_package(move["name"]) in direct
    if not any(m["direct"] for m in moves.values()):
        moves = {k: {**m, "direct": True} for k, m in moves.items()}
    return sorted(moves.values(), key=lambda m: (not m["direct"], m["name"].lower()))


def without_moved(found: list[dict[str, Any]], moves: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Candidates or additions without the ones that are only a dependency's own line in a manifest."""
    names = {m["name"] for m in moves}
    return [
        c
        for c in found
        if c["path"].rsplit("/", 1)[-1] not in MANIFESTS
        or not (c["name"] in names or any(n in c.get("text", "") for n in names))
    ]


UPSTREAM_NAME = re.compile(r"(?:Bumps|Updates|Update dependency) (?:the )?(?:\[([^\]]+)\]|`([^`]+)`)")
UPSTREAM_LINK = re.compile(r"\[(Changelog|Release notes)\]\((https?://[^\s)]+)\)", re.IGNORECASE)


def upstream_links(messages: str) -> dict[str, str]:
    """The changelog a bot's commit message links for each dependency, release notes where it links none."""
    links: dict[str, dict[str, str]] = {}
    name = ""
    for line in messages.splitlines():
        if found := UPSTREAM_NAME.search(line):
            name = found.group(1) or found.group(2)
        for label, url in UPSTREAM_LINK.findall(line) if name else ():
            links.setdefault(name, {})[label.lower()] = url
    return {n: by.get("changelog") or by["release notes"] for n, by in links.items()}


def used_by(move: dict[str, Any], head: str, cwd: str | Path | None) -> list[str]:
    """The files that import a dependency by its own name. A package imported under another name is not found,
    which is why the sentence says what was searched for."""
    name = move["name"]
    module = re.sub(r"[-.]", "_", name).lower()
    quoted = name.replace(".", "[.]")
    pattern, globs = {
        "pypi": (rf"^[[:space:]]*(import|from)[[:space:]]+{module}([.,[:space:]]|$)", ["*.py"]),
        "crates": (rf"(use|crate)[[:space:]]+{module}(::|;)", ["*.rs"]),
        "npm": (
            rf"(from|import|require\()[[:space:]]*[\"']{quoted}[\"'/]",
            ["*.js", "*.mjs", "*.cjs", "*.ts", "*.tsx"],
        ),
        "go": (rf'"{quoted}["/]', ["*.go"]),
    }.get(move["ecosystem"], ("", []))
    if not pattern:
        return []
    listed = git("grep", "-l", "-i", "-E", pattern, head, "--", *globs, cwd=cwd, check=False)
    return [x.partition(":")[2] for x in listed.splitlines()]


def _span(move: dict[str, Any]) -> str:
    if move["old"] and move["new"]:
        return f"from `{move['old']}` to `{move['new']}`"
    return f"added at `{move['new']}`" if move["new"] else f"removed, was `{move['old']}`"


def _some(names: list[str], limit: int | None = 3) -> str:
    rest = f" and {len(names) - limit} more" if limit and len(names) > limit else ""
    return ", ".join(f"`{n}`" for n in names[:limit]) + rest


def bump_line(move: dict[str, Any], links: dict[str, str], head: str, cwd: str | Path | None) -> str:
    page = links.get(move["name"]) or move["page"]
    if page is None and move["ecosystem"] in REGISTRY_PAGES:
        root, versioned = REGISTRY_PAGES[move["ecosystem"]]
        exact = re.fullmatch(r"(?:==|v)?(\d[\w.+-]*)", move["new"] or "")  # a constraint is no page
        page = (root + (versioned if exact else "")).format(name=move["name"], version=exact.group(1) if exact else "")
    where = f" ([{'changelog' if move['name'] in links else 'upstream'}]({page}))" if page else ""
    line = f"- `{move['name']}` {_span(move)} in {_some(move['files'])}{where}."
    if move["ecosystem"] in ("actions", "docker"):
        return line
    users = used_by(move, head, cwd)
    return f"{line} Imported by {_some(users)}." if users else f"{line} No file here imports it by that name."


def bump_blocks(facts: dict[str, Any], cwd: str | Path | None) -> dict[str, str]:
    """All of a dependency bump's prose: what moved, where its history is, what here uses it."""
    ch = facts["changes"]
    direct = [m for m in facts["moves"] if m["direct"]]
    carried = [m for m in facts["moves"] if not m["direct"]]
    links = upstream_links(git("log", "--format=%B", f"{ch['base']}..{ch['head']}", cwd=cwd))
    if direct:
        lines = [bump_line(m, links, ch["head"], cwd) for m in direct[:MAX_LISTED]]
        if len(direct) > MAX_LISTED:
            lines.append(f"- and {len(direct) - MAX_LISTED} more")
    else:
        lines = ["No version moved in a manifest or lock file this script can read; the table below is the change."]
    if carried:
        lines += ["", f"The lock file moves with it: {_some([m['name'] for m in carried], 8)}."]
    return {
        "summary": "\n".join(lines),
        "breaking": f"Semver impact: **{impact_floor(ch['rows'], set(), facts['additions'])}**\n\n"
        "None. Only dependency versions move; whether one breaks its own users is in its changelog.",
        "actions": NO_ACTIONS,
        "review": NO_REVIEW,
        "verification": gate_verification(facts, cwd),
    }


CI_NOT_RUN = "- CI, which had not run when this was written: the pull request's checks say how it went"


def gate_verification(facts: dict[str, Any], cwd: str | Path | None) -> str:
    """What the recorded gate runs prove for the commit described, for a kind whose check is only that."""
    try:
        ran = gate_trailers(cwd, resolve_repo(None, cwd), facts["changes"]["head"])
    except ToolError:
        ran = []
    listed = "\n".join(f"- {t.removeprefix('Verified: ')}" for t in ran) or "- None"
    return f"Ran:\n{listed}\n\nNot run:\n{CI_NOT_RUN}"


REGENERATED_RE = re.compile(r"Regenerated by `([^`]+)`")


def regeneration_blocks(text: str, facts: dict[str, Any], cwd: str | Path | None) -> dict[str, str]:
    """What follows from the one thing an author says about a regenerated file: the command that wrote it."""
    command = REGENERATED_RE.search(text)
    skip = f"- the generated lines: run `{command.group(1)}` again and compare" if command else "- nothing to skip"
    blocks = {
        "actions": NO_ACTIONS,
        "review": f"Look at first:\n- None\n\nSafe to skip:\n{skip}",
        "verification": gate_verification(facts, cwd),
    }
    if not facts["candidates"]:
        floor = impact_floor(facts["changes"]["rows"], set(), facts["additions"])
        blocks["breaking"] = f"Semver impact: **{floor}**\n\nNone. No public name or key left a surface file."
    return blocks


def release_verdict(text: str, facts: dict[str, Any], cwd: str | Path | None) -> str:
    """The version a release makes and what upgrading costs, read from its own sections."""
    sections = parse_sections(text)
    breaking = parse_breaking(sections.get("breaking", ""))
    required = [
        a
        for a in parse_groups(sections.get("actions", ""), GROUPS["actions"])["Required:"]
        if a.lower().rstrip(".") != "none"
    ]
    version = branch_version(facts["changes"]["head_ref"])
    tag = f"Releases `{version}`, to be tagged `{tag_name(version, cwd)}`. " if version else ""
    asks = [_count(len(breaking["items"]), "breaking change")] if breaking["items"] else []
    asks += [_count(len(required), "required action")] if required else []
    return (
        f"{tag}Upgrade impact: **{breaking['impact']}**, {' and '.join(asks) or 'nothing breaks and nothing is asked'}."
    )


def kind_sections(facts: dict[str, Any], cwd: str | Path | None, seed: str) -> dict[str, str]:
    """The sections a kind writes differently from a feature, computed parts marked. The rest is a feature's."""
    kind = facts["kind"]
    if kind == "back-merge":
        return _marked(back_merge_blocks(facts, cwd))
    if kind == "dependency-bump":
        return _marked(_only_if_settled(bump_blocks(facts, cwd), facts))
    if kind == "hotfix":
        fix = seed or "<TODO: what was broken, for whom, and what fixes it. Not a list of features.>"
        return {"summary": f"{fix}\n\n{auto_block('hotfix', hotfix_block(facts, cwd))}"}
    if kind == "revert":
        block = revert_block(facts, cwd)
        what = auto_block("revert", block) if block else "Takes out <TODO: the commit or pull request this reverts>."
        return {"summary": f"{what}\n\n<TODO: why it is taken out, and what somebody who relied on it does now>"}
    if kind == "regeneration":
        summary = (
            "Regenerated by <TODO: the command, in backticks>. Every changed line is its output, none is an edit.\n\n"
            "<TODO: what made it differ this time: a new upstream version, a changed source>"
        )
        return {"summary": summary, **_marked(regeneration_blocks("", facts, cwd))}
    if is_bundle(facts):
        overview = "<TODO: what this set of changes is for, in under 100 words; the list below says what is in it>"
        return {"summary": f"{overview}\n\n{auto_block('members', replay_block(facts))}"}
    return {}


def _marked(blocks: dict[str, str]) -> dict[str, str]:
    return {sid: auto_block(sid, content) for sid, content in blocks.items()}


def _only_if_settled(blocks: dict[str, str], facts: dict[str, Any]) -> dict[str, str]:
    """Without the breaking section where a candidate is open: that one is an author's to answer."""
    return {sid: c for sid, c in blocks.items() if sid != "breaking" or not facts["candidates"]}


def add_coauthors(text: str, before: str | None, head: str, cwd: str | Path | None) -> str:
    """The co-authors of the commits made since a description was sealed, added to its trailers."""
    if not before or before == head or git("cat-file", "-t", before, cwd=cwd, check=False).strip() != "commit":
        return text
    lines, _ = parse_trailers(parse_sections(text).get("trailers", ""))
    came = [t for t in commit_trailers(before, head, cwd) if t.startswith("Co-Authored-By:") and t not in lines]
    if not came:
        return text
    return replace_section(text, "trailers", "```text\n" + "\n".join([*lines, *came]) + "\n```")


def bare_ref(ref: str) -> str:
    """A branch as a reader names it: without the remote, and a full commit id shortened."""
    name = ref.removeprefix("origin/")
    return name[:8] if re.fullmatch(r"[0-9a-f]{40}", name) else name


def description_kind(requested: str, head: str) -> str:
    """The kind of description this change gets: what was asked for, else what the head's name says."""
    if requested != "auto":
        return requested
    name = bare_ref(head)
    return next((kind for prefix, kind in HEAD_KINDS if name.startswith(prefix)), "feature")


HEAD_KINDS = (
    ("sync/", "back-merge"),
    ("release/", "release"),
    ("hotfix/", "hotfix"),
    ("revert-", "revert"),
    ("dependabot/", "dependency-bump"),
    ("renovate/", "dependency-bump"),
)


def kind_line(kind: str, changes: dict[str, Any]) -> str:
    """The description's first visible line."""
    return f"**{CHANGE_KINDS[kind]}**: `{bare_ref(changes['head_ref'])}` into `{bare_ref(changes['base_ref'])}`"


def set_kind_line(text: str, line: str) -> str:
    """Put the kind on the first visible line, in place of the one a previous seal wrote."""
    head, tag, rest = text.partition("<!-- prs:section ")
    kept = [x for x in head.splitlines() if x.strip() and not KIND_LINE_RE.match(x)]
    title = next((i for i, x in enumerate(kept) if TITLE_RE.search(x)), len(kept) - 1)
    kept[title + 1 : title + 1] = ["", line, ""]
    return "\n".join(kept).rstrip("\n") + "\n\n" + tag + rest


# --------------------------------------------------------------------------------------------
# A back merge: the production branch coming back into the development one. Code writes all of it, so its
# description passes `check` with no hand on it, whatever the range holds.
# --------------------------------------------------------------------------------------------

MAX_RESIDUE_FILES = 40


def _contains(commit: str, other: str, cwd: str | Path | None) -> bool:
    """Whether `commit` has `other` in its history."""
    return not git("rev-list", "-1", other, f"^{commit}", cwd=cwd).strip()


def _brought(base: str, head: str, head_ref: str, cwd: str | Path | None) -> tuple[str, str] | None:
    """The commit a back merge brings across, and its name: the tag the branch is named for, else the parent a
    merge on the branch took from outside the target. None when nothing was merged."""
    name = bare_ref(head_ref).removeprefix("sync/")
    tagged = git("rev-parse", "--verify", "--quiet", f"refs/tags/{name}^{{commit}}", cwd=cwd, check=False).strip()
    if tagged and _contains(head, tagged, cwd):
        return tagged, name
    outside: list[str] = []
    for merge in git("rev-list", "--merges", "--first-parent", f"{base}..{head}", cwd=cwd).split():
        first, *others = git("rev-list", "--parents", "-n", "1", merge, cwd=cwd).split()[1:]
        found = [p for p in others if not _contains(base, p, cwd)]
        if found:
            outside = found
            break
        if not outside and not _contains(base, first, cwd):
            outside = [first]
    if not outside:
        return None
    tag = git("describe", "--tags", "--exact-match", outside[0], cwd=cwd, check=False).strip()
    return outside[0], tag or outside[0][:8]


def _auto_merge(ours: str, theirs: str, cwd: str | Path | None) -> tuple[str, list[str]] | None:
    """The tree git builds by merging two commits on its own, and the files it could not merge. None where git
    cannot say (older than 2.38, or histories with nothing in common)."""
    done = subprocess.run(
        ["git", "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", ours, theirs],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    tree, *conflicted = [part for part in done.stdout.split("\0") if part] or [""]
    if done.returncode not in (0, 1) or not re.fullmatch(r"[0-9a-f]{40,64}", tree):
        return None
    return tree, conflicted


def merge_residue(base: str, head: str, cwd: str | Path | None, head_ref: str = "") -> dict[str, Any] | None:
    """What a back merge changed that is in neither side: the diff between the tree git builds by merging the
    two sides on its own and the tree the branch ended with. The sides are the target commit the branch last
    took and the commit it brings, not one merge commit's parents, so a second merge on the branch cannot hide
    how the first was resolved. None when the branch brings nothing by a merge."""
    brought = _brought(base, head, head_ref, cwd)
    if brought is None:
        return None
    theirs, name = brought
    merged = _auto_merge(base, theirs, cwd)
    arrived = git("rev-list", "--count", f"{base}..{theirs}", cwd=cwd).strip()

    def blob(ref: str, path: str) -> str:
        return git("rev-parse", "--verify", "--quiet", f"{ref}:{path}", cwd=cwd, check=False).strip()

    conflicts = {}
    for path in merged[1] if merged else []:
        now = blob(head, path)
        conflicts[path] = "ours" if now == blob(base, path) else "theirs" if now == blob(theirs, path) else "both"
    return {
        "clean": not conflicts if merged else None,
        "other": name,
        "arrived": int(arrived),
        "conflicts": conflicts,
        "files": [vars(c) for c in numstat(merged[0], f"{head}^{{tree}}", cwd)] if merged else [],
    }


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _residue_lines(residue: dict[str, Any], target: str) -> list[str]:
    """One line per file: how a conflict was settled, or how much the branch changed on its own."""
    side = {
        "ours": f"conflicted, `{target}`'s side kept",
        "theirs": f"conflicted, `{residue['other']}`'s side taken",
        "both": "conflicted, settled by combining the two sides",
    }
    lines = [f"- `{path}`: {side[how]}" for path, how in residue["conflicts"].items()]
    lines += [
        f"- `{f['path']}` (+{f['added']} -{f['removed']})"
        for f in residue["files"]
        if f["path"] not in residue["conflicts"]
    ]
    if len(lines) > MAX_RESIDUE_FILES:
        rest = len(lines) - MAX_RESIDUE_FILES
        lines = [*lines[:MAX_RESIDUE_FILES], f"- and {_count(rest, 'more file')}"]
    return lines


def back_merge_text(residue: dict[str, Any] | None, base: str) -> dict[str, str]:
    """The prose of a back merge, which needs no author: the verdict, then the residue, and what a reviewer can
    skip. It says only what the commits show; CI has not run when it is written."""
    target = bare_ref(base)
    verification = f"Ran:\n- None\n\nNot run:\n{CI_NOT_RUN}"
    if residue is None:
        return {
            "summary": f"Brings production's changes into `{target}`. No merge commit was found on the branch, so "
            "there is no residue to show: everything in the table below is the branch's own change.",
            "review": "Look at first:\n- the whole diff, since no merge separates what arrived from what was written "
            "here\n\nSafe to skip:\n- nothing to skip",
            "verification": verification,
        }
    verdict = {
        True: "Clean: the merge had no conflicts.",
        False: "The merge conflicted; the residue shows how it was settled.",
        None: "This git could not repeat the merge (it needs 2.38 or newer), so the residue is unknown.",
    }[residue["clean"]]
    lines = _residue_lines(residue, target)
    if residue["clean"] is None:
        found = ""
    elif lines:
        found = "\n\nResidue, what this branch changed that neither side had:\n\n" + "\n".join(lines)
    else:
        found = "\n\nResidue: none, the branch is the merge and nothing else."
    other = residue["other"]
    return {
        "summary": f"Merges `{other}` ({_count(residue['arrived'], 'commit')}) into `{target}`. {verdict}{found}",
        "review": "Look at first:\n- the residue in the summary, the only part that did not come from either side\n\n"
        f"Safe to skip:\n- what the merge brought across, already on the other branch: "
        f"`git log --oneline {target}..{other}` lists it",
        "verification": verification,
    }


def back_merge_blocks(facts: dict[str, Any], cwd: str | Path | None) -> dict[str, str]:
    """Every computed part of a back merge, by section, for `describe` to write and `seal` to write again."""
    ch = facts["changes"]
    residue = merge_residue(ch["base"], ch["head"], cwd, ch["head_ref"])
    floor = impact_floor(ch["rows"], set(), facts["additions"])
    return {
        **back_merge_text(residue, ch["base_ref"]),
        "breaking": f"Semver impact: **{floor}**\n\nNone. A back merge makes no change of its own beyond the residue; "
        "what it carries was declared where it was made.",
        "actions": "Required:\n- None\n\nRecommended:\n- None",
    }


def back_merge_trailers(trailers: list[str], facts: dict[str, Any]) -> list[str]:
    """The merged commits' co-authors, and one line of its own so the block is never empty."""
    ch = facts["changes"]
    name = bare_ref(ch["head_ref"]).removeprefix("sync/")
    own = f"Back-merge: {name} into {bare_ref(ch['base_ref'])}"
    return [*(t for t in trailers if t.startswith(("Co-Authored-By:", "Verified:"))), own]


# --------------------------------------------------------------------------------------------
# Computed parts inside prose: between markers, so a later seal rewrites them and nothing else.
# --------------------------------------------------------------------------------------------


def auto_block(name: str, content: str) -> str:
    return f"<!-- prs:auto {name} -->\n{content.strip(chr(10))}\n<!-- /prs:auto {name} -->"


def replace_auto(text: str, name: str, content: str) -> str:
    """Rewrite one computed block in place. A description without it (an older one, or an author who deleted the
    block to say it themselves) is left alone."""
    pattern = re.compile(rf"<!-- prs:auto {re.escape(name)} -->\n.*?\n<!-- /prs:auto {re.escape(name)} -->", re.DOTALL)
    return pattern.sub(lambda _: auto_block(name, content), text, count=1)


def strip_auto(text: str) -> str:
    """The prose without the markers, for a reader that wants the words: a commit message, another skill."""
    return AUTO_MARK_RE.sub("", text)


def skeleton(
    facts: dict[str, Any],
    title: str,
    trailers: list[str],
    seed: str,
    own: dict[str, str] | None = None,
) -> str:
    """The description to fill. `own` is the sections this kind of change writes differently."""
    ch = facts["changes"]
    floor = impact_floor(ch["rows"], set(), facts["additions"])
    summary = (
        seed
        or "<TODO: what changed and why, in the words a reader would search for. Then what it beat and what it cost.>"
    )
    review = ["Look at first:"]
    review += [f"- `{h['path']}` — {h['why']}" for h in facts["hotspots"]] or ["- <TODO: the riskiest file, and why>"]
    review += [
        "",
        "Safe to skip:",
        "- <TODO: what a reviewer can skip, with the command that regenerates it, or `- nothing to skip`>",
    ]
    verification = ["Ran:", "- <TODO: command — result>", "", "Not run:", "- <TODO: what was not run — why, or None>"]
    sections = {
        "summary": summary,
        "breaking": "\n".join(breaking_lines(facts, floor)),
        "actions": "Required:\n- None\n\nRecommended:\n- None",
        "review": "\n".join(review),
        "changes": render_changes(facts),
        "verification": "\n".join(verification),
        "trailers": "```text\n"
        + "\n".join(trailers or ["Co-Authored-By: <TODO model and version> <noreply@vendor.example>"])
        + "\n```",
    }
    sections.update(own or {})
    if facts["synthetic"]:
        sections["summary"] = (
            "> Replayed history: this change was rebuilt from commits made in another repository, so its dates, "
            "sizes and the reviewer notes are reconstructed, and it was not rebuilt or tested as a release.\n\n"
            + sections["summary"]
        )
    text = assemble(title, sections, {"schema": FORMAT_VERSION})
    return set_kind_line(text, kind_line(facts.get("kind") or "feature", ch))


def description_trailers(trailers: list[str], *, rollup: bool, people: bool = False) -> list[str]:
    """The trailers a description carries from its commits. A release's own are its authors: each member's
    Rejected and Plan lines stay in that member's commit, where `git log` finds them, instead of a thousand
    words of them in the release description. `people` keeps the same, for a kind code writes whole."""
    kept = ("Co-Authored-By:",) if rollup or people else ("Co-Authored-By:", "Plan:", "Rejected:")
    # `Sonnet 5.5` and `Claude Sonnet 5.5` at one address are one author, written two ways.
    longer = {f"Co-Authored-By: {t.split(' ', 2)[2]}" for t in trailers if t.startswith("Co-Authored-By: Claude ")}
    return [t for t in trailers if t.startswith(kept) and t not in longer]


def _move_title(move: dict[str, Any]) -> str:
    if move["old"] and move["new"]:
        return f"Bump {move['name']} from {move['old']} to {move['new']}"
    return f"Add {move['name']} {move['new']}" if move["new"] else f"Remove {move['name']}"


def kind_title(facts: dict[str, Any], cwd: str | Path | None) -> str:
    """The title code can give, for the kinds where the facts are the title."""
    kind, ch = facts["kind"], facts["changes"]
    title = ""
    if kind == "back-merge":
        return f"Merge {bare_ref(ch['head_ref']).removeprefix('sync/')} into {bare_ref(ch['base_ref'])}"
    if kind == "dependency-bump":
        direct = [m for m in facts["moves"] if m["direct"]]
        if len(direct) == 1:
            title = _move_title(direct[0])
        else:
            title = f"Bump {len(direct)} dependencies" if direct else f"Update {bare_ref(ch['head_ref'])}"
        return title.replace("--", "-")
    if kind == "release" and (version := branch_version(ch["head_ref"])):
        title = f"Release {version}"
    elif kind == "revert" and len(found := reverted_commits(ch, cwd)) == 1:
        title = f'Revert "{found[0][1]}"' if found[0][1] else ""
    return title if title and len(title) <= MAX_TITLE and "--" not in title else "<TODO: title>"


def commit_seed(ch: dict[str, Any], cwd: str | Path | None) -> str:
    """The summary a change's own commits make: their bodies, without their trailers."""
    span = f"{ch['base']}..{ch['head']}"
    records = git("log", "--reverse", "--no-merges", "--format=%s%x1f%b%x00", span, cwd=cwd).split("\0")
    kept = []
    for record in (r for r in records if r.strip()):
        subject, _, body = record.strip().partition("\x1f")
        parts = [
            p
            for p in body.strip().split("\n\n")
            if p.strip() and not all(TRAILER_RE.match(x) for x in p.strip().splitlines())
        ]
        kept.append((subject.strip(), parts))
    # One commit: the PR is that commit, so its subject is the title and only the body is the seed.
    # Several: each commit's subject leads its own paragraphs, so the seed still says which is which.
    if len(kept) == 1:
        return "\n\n".join(kept[0][1])
    return "\n\n".join(
        f"**{subject}.** " + "\n\n".join(parts) if parts else f"**{subject}.**" for subject, parts in kept
    )


def fill_checks(text: str, ch: dict[str, Any], cwd: str | Path | None) -> str:
    """The verification section's placeholders, where the commits answer them."""
    for asked, said in said_of_checks(ch["base"], ch["head"], cwd).items():
        text = text.replace(asked, said or asked)
    return text


def warn_of_title(title: str | None, kind: str) -> None:
    """What `check` will refuse about a title somebody gave, said before the text is written."""
    refused = Findings()
    if title:
        _check_title(title, kind, refused)
    for problem in refused.errors:
        print(f"`check` will refuse this: {problem}", file=sys.stderr)


def cmd_describe(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    # The branch's own name says the kind; `HEAD` does not, so it is resolved before it is read.
    head_name = current_branch(cwd) if args.head == "HEAD" else args.head
    kind = "release" if args.rollup else description_kind(args.kind, head_name)
    facts = gather_facts(args.base, args.head, cwd, synthetic=args.synthetic, kind=kind)
    ch = facts["changes"]
    warn_of_stale_base(args.base, ch["head"], cwd)
    try:
        repo: Repo | None = resolve_repo(args.repo, cwd)
    except ToolError:
        repo = None
    own: dict[str, str] | None = None
    if kind == "release":
        if repo is None:
            raise ToolError("a release needs the repository (run inside a clone, or pass --repo)")
        sync_repo(repo, 30)  # the merge commits of recent PRs are what ties them to this range
        found = numbers_in_range(repo, ch["base"], ch["head"], cwd)
        found -= released_numbers(repo, args.rollup_into)
        numbers = [n for n in sorted(found) if not is_back_merge(n, repo)]
        facts["rollup"] = numbers
        own = release_sections(facts, rollup_items(numbers, repo), direct_commits(facts, repo, args.rollup_into, cwd))
    trailers = commit_trailers(ch["base"], ch["head"], cwd)
    trailers = description_trailers(trailers, rollup=kind == "release", people=kind in CODE_WRITTEN)
    trailers += gate_trailers(cwd, repo, ch["head"])
    title = args.title or kind_title(facts, cwd)
    if kind == "back-merge":
        trailers = back_merge_trailers(trailers, facts)
    elif kind == "dependency-bump":
        trailers += [f"Dependency: {_move_title(m)}" for m in facts["moves"] if m["direct"]][:MAX_LISTED]
        trailers = trailers or [f"Dependency: {bare_ref(ch['head_ref'])}"]
    seed = commit_seed(ch, cwd) if args.from_commits and kind in ("feature", "hotfix") else ""
    text = skeleton(facts, title, trailers, seed, own or kind_sections(facts, cwd, seed))
    if seed:
        text = fill_checks(text, ch, cwd)
    if kind == "release":
        text = replace_auto(text, "version", release_verdict(text, facts, cwd))
    text = fold(unwrap(text))
    data = derive_data(text, facts)
    text = replace_data(text, data)
    if args.out:
        write(Path(args.out), text)
        todo = "fill every <TODO>, then `seal`, then `check`" if TODO_RE.search(text) else "complete as written"
        print(f"wrote {args.out}: {todo}")
    else:
        print(text)
    warn_of_title(args.title, kind)
    floor = impact_floor(ch["rows"], set(), facts["additions"])
    print(
        f"\ncandidates: {len(facts['candidates'])}; impact floor: {floor}; "
        f"{ch['files']} files +{ch['added']} -{ch['removed']}",
        file=sys.stderr,
    )
    shipped_code = any(r["kind"] == "code" and r["scope"] == "shipped" for r in ch["rows"])
    if kind not in CODE_WRITTEN and shipped_code and not facts["surface_files"]:
        print(
            "hint: shipped code changed but no changed file is on the surface, so no name or key can be "
            "flagged as removed. If this repository's public names live in other files, add "
            '`surface = ["src/*.py"]` to its pr-scribe.toml.',
            file=sys.stderr,
        )
    return 0


def recorded_kind(data: dict[str, Any], head_ref: str) -> str:
    """The kind a description says it is, or for one sealed before kinds were recorded, what it looks like."""
    if data.get("kind") in CHANGE_KINDS:
        return data["kind"]
    return "release" if data.get("rollup") else description_kind("auto", head_ref)


def computed_blocks(text: str, facts: dict[str, Any], old: dict[str, Any], cwd: str | Path | None) -> dict[str, str]:
    """The computed parts inside this kind's prose, by the name of their markers. For a release it also settles
    which pull requests are in it, which `facts` then says."""
    if facts["kind"] == "back-merge":
        return back_merge_blocks(facts, cwd)
    if facts["kind"] == "dependency-bump":
        return bump_blocks(facts, cwd)
    if facts["kind"] == "hotfix":
        return {"hotfix": hotfix_block(facts, cwd)}
    if facts["kind"] == "revert":
        return {"revert": revert_block(facts, cwd)}
    if facts["kind"] == "regeneration":
        return regeneration_blocks(text, facts, cwd)
    if facts["kind"] == "release":
        repo = resolve_repo(None, cwd)
        facts["rollup"] = release_members(facts, old, repo, cwd)
        direct = direct_commits(facts, repo, bare_ref(facts["changes"]["base_ref"]), cwd)
        return release_blocks(facts, rollup_items(facts["rollup"], repo), direct)
    return {"members": replay_block(facts)} if is_bundle(facts) else {}


def seal_text(
    text: str,
    cwd: str | Path | None,
    base: str | None = None,
    head: str | None = None,
    *,
    base_sha: str | None = None,
    head_sha: str | None = None,
) -> str:
    """The description with every computed part derived again. Without `base` and `head` it is for the same two
    branches as they are now: new commits are the usual reason to seal again. The two ids pin the comparison for
    a caller that knows better than this clone's branches."""
    text = unwrap(unfold(text))
    old = parse_data(text) or {}
    recorded = old.get("changes") or {}
    base, head = base or recorded.get("base_ref"), head or recorded.get("head_ref")
    if not (base and head):
        raise ToolError("this description records no comparison; pass --base and --head")
    facts = gather_facts(
        base,
        head,
        cwd,
        base_sha=base_sha,
        head_sha=head_sha,
        synthetic=bool(old.get("synthetic")),
        rollup=old.get("rollup"),
        kind=recorded_kind(old, head),
    )
    for name, content in computed_blocks(text, facts, old, cwd).items():
        text = replace_auto(text, name, content)
    if facts["kind"] == "release":
        text = replace_auto(text, "version", release_verdict(text, facts, cwd))
    text = replace_section(text, "changes", render_changes(facts))
    if facts["kind"] in (*CODE_WRITTEN, "release"):
        text = add_coauthors(text, recorded.get("head"), facts["changes"]["head"], cwd)
    text = refresh_verified(text, cwd, facts["changes"]["head"])
    text = fold(set_kind_line(text, kind_line(facts["kind"], facts["changes"])))
    return replace_data(text, derive_data(text, facts))


def cmd_seal(args: argparse.Namespace) -> int:
    path = Path(args.file)
    before = path.read_text(encoding="utf-8")
    recorded = (parse_data(before) or {}).get("changes") or {}
    named = KIND_TARGET_RE.search(before)
    text = seal_text(before, Path.cwd(), args.base, args.head)
    path.write_text(text, encoding="utf-8", newline="\n")
    data = parse_data(text) or {}
    ch = data["changes"]
    print(
        f"sealed {path}: {ch['files']} files +{ch['added']} -{ch['removed']} at {ch['head'][:8]}, "
        f"compared with `{ch['base_ref']}` ({ch['base'][:8]}); {len(data['candidates'])} candidate(s)"
    )
    # A base recorded for one branch is taken again for the next one, which may have started somewhere else.
    was_head = recorded.get("head_ref")
    if not args.base and args.head and was_head and bare_ref(was_head) != bare_ref(ch["head_ref"]):
        print(
            f"note: the base `{ch['base_ref']}` is the one recorded for `{was_head}`, another head: pass --base "
            "if this branch is compared with something else",
            file=sys.stderr,
        )
    if named and named.group(1) != bare_ref(ch["base_ref"]):
        print(
            f"note: compared with `{ch['base_ref']}`, though the **Change** line named `{named.group(1)}`",
            file=sys.stderr,
        )
    warn_of_stale_base(ch["base_ref"], ch["head"], Path.cwd())
    return 0


# --------------------------------------------------------------------------------------------
# check
# --------------------------------------------------------------------------------------------

_MODEL_RE = re.compile(r"^(?P<name>[^<]+?)\s*<(?P<email>[^>]+@[^>]+)>$")


def check_model_trailer(line: str) -> str | None:
    value = line.split(": ", 1)[1]
    m = _MODEL_RE.match(value)
    if not m or not re.search(r"\d", m.group("name")) or len(m.group("name").split()) < 2:
        return (
            "Co-Authored-By must name the model and its version and give an address "
            f"(`Claude Sonnet 5.5 <noreply@anthropic.com>`), not {value!r}"
        )
    return None


@dataclass
class Findings:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _check_title(title: str, kind: str | None, found: Findings) -> None:
    if not title or "TODO" in title:
        found.errors.append("no title: `describe --title` or a `<!-- prs:title … -->` line")
    elif kind in CODE_WRITTEN:
        return  # built from a tag, a branch or a package's name, which nobody can shorten here
    elif len(title) > MAX_TITLE:
        found.errors.append(f"the title is {len(title)} characters; keep it to {MAX_TITLE}")
    elif "--" in title:
        found.errors.append("a title cannot contain `--` (it would end the hidden comment)")


def _check_kind(text: str, data: dict[str, Any], found: Findings) -> None:
    kind = data.get("kind")
    if kind is None:
        return  # sealed before kinds were recorded
    if kind not in CHANGE_KINDS:
        found.errors.append(f"unknown kind {kind!r}: one of {', '.join(CHANGE_KINDS)}")
    elif kind_line(kind, data["changes"]) not in text.partition("<!-- prs:section ")[0].splitlines():
        found.errors.append("the first line does not say what kind of change this is: run `seal`")


def _check_said(sections: dict[str, str], kind: str | None, found: Findings) -> None:
    """The one thing some kinds are for, which their author has to say."""
    summary = strip_auto(sections.get("summary", ""))
    if kind == "revert" and not re.search(r"#\d+|\b[0-9a-f]{7,40}\b", summary):
        found.errors.append("a revert names the commit or the pull request it takes out")
    if kind == "regeneration" and not REGENERATED_RE.search(summary):
        found.errors.append("a regeneration names the command that wrote it: Regenerated by `COMMAND`")


def _check_bundle(sections: dict[str, str], facts: dict[str, Any], found: Findings) -> None:
    """An overview under a hundred words, then one line per member."""
    summary = sections.get("summary", "")
    lines = strip_auto(summary).splitlines()
    members = [x for x in lines if MEMBER_LINE.match(x) or (facts["synthetic"] and x.startswith("- "))]
    written = re.sub(r"(?s)<!-- prs:auto ([\w-]+) -->.*?<!-- /prs:auto \1 -->", "", summary)
    overview = "\n".join(x for x in written.splitlines() if x not in members and not x.startswith(">"))
    if (words := visible_words(overview)) > BUNDLE_OVERVIEW_WORDS:
        found.errors.append(
            f"the overview is {words} words; a release or a replay gets {BUNDLE_OVERVIEW_WORDS} and one line per "
            "member, whose own pull request or commit keeps its reasoning"
        )
    for number in facts["rollup"]:
        if (listed := sum(x.startswith(f"- #{number} ") for x in members)) != 1:
            found.errors.append(f"#{number} has {listed} lines in the summary and needs one: `- #{number} title`")
    if len(facts["replayed"]) > len(members) and not facts["rollup"]:
        found.errors.append(
            f"the summary lists {len(members)} of the {len(facts['replayed'])} commits this replays: one line each"
        )


def _check_shape(text: str, sections: dict[str, str], found: Findings, kind: str | None = None) -> None:
    """Markers, sections, placeholders, the title, the summary: what needs no diff."""
    if len(text) > MAX_BODY_CHARS:
        found.errors.append(
            f"the description is {len(text)} characters; GitHub refuses 65,536 and this gate stops at {MAX_BODY_CHARS}"
        )
    version = VERSION_RE.search(text)
    if int(version.group(1) if version else 0) != FORMAT_VERSION:
        found.errors.append(f"no `<!-- prs:v{FORMAT_VERSION} -->` marker: not a pr-scribe description (run `describe`)")
    opened, folded = OPEN_RE.findall(text), folded_sections(text)
    # What is folded stands together after the sections that say something, just before the change table.
    away = [s for s in FOLDABLE if s in folded]
    order = [s for s in SECTION_IDS if s not in away]
    order[order.index("changes") : order.index("changes")] = away
    found.errors.extend(
        f"section {sid} is folded away and declares something: run `seal` (it opens what a reader has to see)"
        for sid in folded
        if sid in sections and (sid not in FOLDABLE or not _one_line(sid, sections[sid]))
    )
    if opened != order:
        missing = [s for s in SECTION_IDS if s not in opened]
        extra = [s for s in dict.fromkeys(opened) if s not in SECTION_IDS]
        repeated = [s for s in dict.fromkeys(opened) if opened.count(s) > 1]
        detail = "; ".join(
            part
            for part in (
                f"missing: {', '.join(missing)}" if missing else "",
                f"unknown: {', '.join(extra)}" if extra else "",
                f"repeated: {', '.join(repeated)}" if repeated else "",
                "out of order" if not (missing or extra or repeated) else "",
            )
            if part
        )
        found.errors.append(f"sections must be exactly {', '.join(SECTION_IDS)}, each once, in that order ({detail})")
    found.errors.extend(
        f"section {sid} is opened and never closed with `<!-- /prs:section {sid} -->`"
        for sid in SECTION_IDS
        if sid in opened and sid not in sections
    )
    found.errors.extend(
        f"line {lineno}: an unfilled placeholder: {line.strip()[:80]!r}"
        for lineno, line in enumerate(text.splitlines(), 1)
        if TODO_RE.search(CODE_SPAN_RE.sub("", line))  # a file or a key may be called that; it is not a gap
    )
    _check_title(parse_title(text), kind, found)
    if kind in (None, "feature", "hotfix") and len(strip_auto(sections.get("summary", "")).split()) < 25:
        found.warnings.append("the summary is under 25 words: say what changed, why, what it beat and what it cost")
    summary_words, total_words = visible_words(sections.get("summary", "")), visible_words(text)
    if summary_words > REVIEW_SUMMARY_WORDS:
        found.warnings.append(
            f"the summary is {summary_words} words; over {REVIEW_SUMMARY_WORDS} reads as a log: keep the reasoning "
            "that outlives the change and leave each commit's detail to its commit"
        )
    if total_words > REVIEW_TOTAL_WORDS:
        found.warnings.append(
            f"the description is {total_words} visible words; a reviewer reads about {REVIEW_TOTAL_WORDS}"
        )


def _check_table(sections: dict[str, str], live: dict[str, Any], found: Findings) -> None:
    rows, total = parse_table(sections.get("changes", ""))
    want = [(r["kind"], r["scope"], r["files"], r["added"], r["removed"]) for r in live["rows"]]
    # Sorted: descriptions sealed on 2026-12-22 have the same rows in another order.
    if sorted(rows) != sorted(want) or total != (live["files"], live["added"], live["removed"]):
        found.errors.append("the change table does not match the diff: run `seal` (it recomputes the table)")


def _impact_reason(floor: str) -> str:
    return {
        "major": "a confirmed breaking change",
        "minor": "a new public name",
    }.get(floor, "shipped code or configuration changed")


def _check_breaking(sections: dict[str, str], facts: dict[str, Any], found: Findings) -> None:
    breaking = parse_breaking(sections.get("breaking", ""))
    found.errors.extend(breaking["errors"])
    if breaking["impact"] not in IMPACTS:
        found.errors.append("the breaking section needs a line `Semver impact: **none|patch|minor|major**`")
    if not breaking["none"] and not breaking["items"]:
        found.errors.append("the breaking section must say `None.` or list at least one `- **what** — migration`")
    if breaking["none"] and breaking["items"]:
        found.errors.append("the breaking section says `None.` and also lists breaking changes")
    confirmed = {i["candidate"] for i in breaking["items"] if i["candidate"]}
    resolved = confirmed | {d["candidate"] for d in breaking["dismissed"]}
    live_ids = {c["id"] for c in facts["candidates"]}
    found.errors.extend(
        f"candidate `{cid}` is not answered: list it as a breaking change or under `Dismissed candidates:` "
        "with a reason"
        for cid in sorted(live_ids - resolved)
    )
    found.errors.extend(
        f"`{cid}` is answered but is not a candidate of this diff (stale after a change? run `seal`)"
        for cid in sorted(resolved - live_ids)
    )
    floor = impact_floor(
        facts["changes"]["rows"], confirmed or ({"x"} if breaking["items"] else set()), facts["additions"]
    )
    declared = breaking["impact"]
    if declared in IMPACTS and IMPACTS.index(declared) < IMPACTS.index(floor):
        found.errors.append(
            f"the declared impact `{declared}` is below what the diff implies (`{floor}`): {_impact_reason(floor)}"
        )
    if declared == "patch" and bare_ref(facts["changes"]["head_ref"]).startswith(("feature/", "feat/")):
        found.warnings.append(
            "a feature branch declares `patch`: something new a user can do is `minor`, also without a new name, "
            "and the release notes list a patch under Other changes"
        )
    if declared == "major" and not breaking["items"]:
        found.warnings.append("impact is major with no breaking change listed: is that deliberate?")


def _check_rollup(sections: dict[str, str], numbers: list[int], cwd: str | Path | None, found: Findings) -> None:
    """A release description may not say less than the pull requests in it: not a lower impact, not a missing
    breaking change, not a missing required action. The PRs are read from the cache, as they were sealed."""
    try:
        repo = resolve_repo(None, cwd)
    except ToolError:
        found.warnings.append("a release rollup could not be checked: no repository to read the PRs from")
        return
    items = rollup_items(numbers, repo)
    declared = parse_breaking(sections.get("breaking", ""))["impact"]
    top = highest_impact(items)
    if declared in IMPACTS and IMPACTS.index(declared) < IMPACTS.index(top):
        found.errors.append(f"the release declares `{declared}` but a pull request in it declared `{top}`")
    breaking_text, action_text = sections.get("breaking", ""), sections.get("actions", "")
    for item in items:
        found.errors.extend(
            f"breaking change from #{item['number']} is missing from the release: {b['what'][:70]!r}"
            for b in item["breaking"]
            if b["what"] not in breaking_text
        )
        found.errors.extend(
            f"required action from #{item['number']} is missing from the release: {a[:70]!r}"
            for a in item["required"]
            if a not in action_text
        )


def _check_groups(sections: dict[str, str], found: Findings, *, claims_nothing: bool) -> list[str]:
    """Actions, review and verification: each group needs a bullet. Returns what `Ran:` lists."""
    for sid, label in (("actions", "configuration and user actions"), ("review", "review guide")):
        for group, items in parse_groups(sections.get(sid, ""), GROUPS[sid]).items():
            if not items:
                hint = "`- nothing to skip`" if group == "Safe to skip:" else "`- None`"
                found.errors.append(f"{label}: `{group}` needs a bullet (write {hint} when there is nothing)")
    review = parse_groups(sections.get("review", ""), GROUPS["review"])
    found.errors.extend(
        f"a skip item must name the command that regenerates it in backticks, or be `nothing to skip`: {item[:60]!r}"
        for item in review["Safe to skip:"]
        if item.lower().rstrip(".") != "nothing to skip" and "`" not in item
    )
    verification = parse_groups(sections.get("verification", ""), GROUPS["verification"])
    if not verification["Ran:"] or not verification["Not run:"]:
        found.errors.append("verification needs both `Ran:` and `Not run:` (each may be `- None`)")
    ran = [i for i in verification["Ran:"] if i.lower().rstrip(".") != "none"]
    if not ran and not claims_nothing:
        found.warnings.append("nothing is listed under `Ran:`: the description claims no verification")
    return ran


def _is_file(commit: str, path: str, cwd: str | Path | None) -> bool:
    return git("cat-file", "-t", f"{commit}:{path}", cwd=cwd, check=False).strip() == "blob"


def _check_trailers(
    sections: dict[str, str],
    cwd: str | Path | None,
    span: tuple[str, str],
    ran: list[str],
    found: Findings,
    kind: str | None,
) -> None:
    """`span` is the base and the commit described: a plan is looked for in them, whatever branch the folder
    stands on. In the base too, since a change may retire the plan it carried out."""
    trailers, problems = parse_trailers(sections.get("trailers", ""))
    found.errors.extend(problems)
    if kind in CODE_WRITTEN:
        return  # its trailers are its commits' own, people included, and code wrote the rest
    co = [t for t in trailers if t.startswith("Co-Authored-By: ")]
    if not co:
        found.errors.append("trailers need a `Co-Authored-By:` naming the model")
    wrong = [msg for line in co if (msg := check_model_trailer(line))]
    if kind != "release" or len(wrong) == len(co):  # a release carries its commits' co-authors, people included
        found.errors.extend(wrong)
    for line in trailers:
        if line.startswith("Plan: ") and cwd is not None:
            plan = line.split(": ", 1)[1].strip()
            if not any(_is_file(commit, plan, cwd) for commit in span):
                head = span[1][:8]
                found.errors.append(f"`Plan:` names {plan!r}, which is no file in {head}, the commit described")
    if ran and not any(t.startswith("Verified: ") for t in trailers):
        found.warnings.append("commands are listed under `Ran:` but no `Verified:` trailer carries them")


def check_text(
    text: str,
    cwd: str | Path | None,
    *,
    expect_head: str | None = None,
) -> tuple[list[str], list[str]]:
    found = Findings()
    sections = parse_sections(text)
    data = parse_data(text)
    kind = (data or {}).get("kind")
    _check_shape(text, sections, found, kind)
    if not VERSION_RE.search(text):
        return found.errors, found.warnings
    if data is None:
        found.errors.append(
            "the `prs:data` block is missing or not JSON: run `seal FILE --base BASE --head HEAD` (it writes the block)"
        )
        return found.errors, found.warnings
    recorded = data.get("changes") or {}
    if not recorded:
        found.errors.append("the data block records no comparison: run `describe`/`seal` with --base")
        return found.errors, found.warnings

    # Facts come from the recorded SHAs, so a later check sees the diff the description was written for.
    try:
        facts = gather_facts(
            recorded["base_ref"],
            recorded["head_ref"],
            cwd,
            base_sha=recorded["base"],
            head_sha=recorded["head"],
            synthetic=bool(data.get("synthetic")),
            rollup=data.get("rollup"),
            kind=kind,
        )
    except ToolError as exc:
        span = f"{recorded.get('base', '?')[:8]}..{recorded.get('head', '?')[:8]}"
        found.errors.append(f"cannot recompute the diff for {span} here: {exc}")
        return found.errors, found.warnings
    if expect_head and recorded["head"] != expect_head:
        found.errors.append(
            f"the description is for {recorded['head'][:8]} and the branch is at {expect_head[:8]}: "
            "run `seal`, review the new commits, `update`"
        )
    _check_kind(text, data, found)
    _check_table(sections, facts["changes"], found)
    _check_breaking(sections, facts, found)
    if is_bundle(facts):
        _check_bundle(sections, facts, found)
    if data.get("rollup"):
        _check_rollup(sections, list(data["rollup"]), cwd, found)
    _check_said(sections, kind, found)
    ran = _check_groups(sections, found, claims_nothing=bool(data.get("synthetic")) or kind in CODE_WRITTEN)
    _check_trailers(sections, cwd, (recorded["base"], recorded["head"]), ran, found, kind)

    derived = derive_data(text, facts)
    stored = {k: data.get(k) for k in derived}
    if stored != derived:
        stale = [k for k in derived if stored.get(k) != derived[k]]
        found.errors.append(f"the data block is out of step with the prose ({', '.join(stale)}): run `seal`")
    return found.errors, found.warnings


def report(errors: list[str], warnings: list[str], as_json: bool) -> int:
    if as_json:
        print(json.dumps({"ok": not errors, "errors": errors, "warnings": warnings}, indent=1))
    else:
        for e in errors:
            print(f"error: {e}")
        for w in warnings:
            print(f"warning: {w}")
        print("ok" if not errors else f"{len(errors)} error(s)")
    return 1 if errors else 0


def cmd_check(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    if args.pr:
        repo = resolve_repo(args.repo, cwd)
        text = load_cached_body(repo, args.pr, refresh=True)
    else:
        text = Path(args.file).read_text(encoding="utf-8")
    errors, warnings = check_text(text, cwd)
    return report(errors, warnings, args.json)


# --------------------------------------------------------------------------------------------
# squash: what `git log` keeps.
# --------------------------------------------------------------------------------------------


def derived_trailers(data: dict[str, Any]) -> list[str]:
    """Facts an agent reading `git log` wants without opening the PR, as trailers it can query:
    `git log --format='%(trailers:key=Impact,valueonly)'`. Computed, so they cannot be forgotten or wrong."""
    rows = data["changes"]["rows"]
    shipped = [r["kind"] for r in rows if r["scope"] == "shipped"]
    dev = [r["kind"] for r in rows if r["scope"] != "shipped"]
    lines = [f"Impact: {data['impact']}"]
    if shipped:
        lines.append(f"Shipped: {', '.join(shipped)}")
    if dev:
        lines.append(f"Dev: {', '.join(dev)}")
    if data.get("kind") not in CODE_WRITTEN:
        lines += [f"Not-verified: {_with_reason(x)}" for x in data["verification"]["not_ran"]]
    return lines


def _with_reason(item: str) -> str:
    """`what — why` as a commit writes it: `what (why)`."""
    what, _, why = item.partition(" — ")
    return f"{what} ({why})" if why else what


def squash_message(text: str, number: int | None = None) -> str:
    data = parse_data(text)
    sections = parse_sections(text)
    if data is None or not sections:
        raise ToolError("not a sealed pr-scribe description")
    summary = strip_auto(sections["summary"]).strip()
    if data.get("synthetic"):
        summary = re.sub(r"^>.*\n+", "", summary, flags=re.MULTILINE).strip()
    # GitHub's own `(#N)` suffix, which an explicit subject otherwise loses: it is how a commit finds its PR.
    parts = [data["title"] + (f" (#{number})" if number else ""), "", summary]
    breaking = [f"BREAKING CHANGE: {b['what']} — {b['migration']}" for b in data["breaking"]]
    if breaking:
        parts += ["", *breaking]
    required = [f"Action required: {a}" for a in data["actions"]["required"]]
    if required:
        parts += ["", *required]
    own = {t.split(":", 1)[0] for t in data["trailers"]}
    parts += ["", *data["trailers"], *(t for t in derived_trailers(data) if t.split(":", 1)[0] not in own)]
    return "\n".join(parts).rstrip() + "\n"


def cmd_squash(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    text = (
        load_cached_body(resolve_repo(args.repo, cwd), args.pr, refresh=False)
        if args.pr
        else Path(args.file).read_text(encoding="utf-8")
    )
    message = squash_message(text)
    if args.out:
        write(Path(args.out), message)
        print(f"wrote {args.out}")
    else:
        print(message, end="")
    return 0


def cmd_sections(args: argparse.Namespace) -> int:
    target = args.target
    if Path(target).is_file():
        text = Path(target).read_text(encoding="utf-8")
    elif target.isdigit():
        text = load_cached_body(resolve_repo(args.repo, Path.cwd()), int(target), refresh=args.refresh)
    else:
        raise ToolError(f"{target!r} is neither a file nor a PR number")
    sections = parse_sections(text)
    if args.action == "list":
        print(json.dumps(list(sections), indent=1) if args.json else "\n".join(sections))
        return 0
    if not args.name or args.name not in sections:
        raise ToolError(f"name one of: {', '.join(SECTION_IDS)}")
    if args.name == "data":
        print(json.dumps(parse_data(text), indent=1))
        return 0
    body = sections[args.name]
    print(json.dumps({"section": args.name, "text": body}, indent=1) if args.json else body)
    return 0


# --------------------------------------------------------------------------------------------
# The cache: one Markdown file per PR, and a state directory for what must not be lost.
# --------------------------------------------------------------------------------------------

PR_FIELDS = (
    "number,title,body,state,isDraft,url,baseRefName,headRefName,headRefOid,author,labels,createdAt,updatedAt,mergedAt,"
    "mergeCommit,mergeable,mergeStateStatus,reviewDecision,comments,reviews,statusCheckRollup,commits,files,additions,deletions"
)


def now_iso() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def bucket(check: dict[str, Any]) -> tuple[str, str, str]:
    """(name, success|failure|pending|skipped, link) for a check run or a commit status."""
    if "context" in check:
        state = {"SUCCESS": "success", "PENDING": "pending", "EXPECTED": "pending"}.get(
            check.get("state", ""), "failure"
        )
        return check["context"], state, check.get("targetUrl") or ""
    name = check.get("name") or check.get("workflowName") or "check"
    if check.get("status") != "COMPLETED":
        return name, "pending", check.get("detailsUrl") or ""
    conclusion = check.get("conclusion")
    if conclusion in ("SUCCESS", "NEUTRAL"):
        state = "success"
    elif conclusion == "SKIPPED":
        state = "skipped"
    else:
        state = "failure"
    return name, state, check.get("detailsUrl") or ""


def checks_of(pr: dict[str, Any]) -> list[tuple[str, str, str]]:
    return [bucket(c) for c in pr.get("statusCheckRollup") or []]


def untrusted(text: str, who: str) -> str:
    return f"<!-- untrusted:begin {who} -->\n{text.strip()}\n<!-- untrusted:end -->"


def render_pr(pr: dict[str, Any], repo: Repo) -> str:
    checks = checks_of(pr)
    counts = {s: sum(1 for _, st, _ in checks if st == s) for s in ("success", "failure", "pending", "skipped")}
    author = (pr.get("author") or {}).get("login", "ghost")
    labels = [label["name"] for label in pr.get("labels") or []]
    front = {
        "number": pr["number"],
        "repo": repo.slug,
        "state": pr["state"],
        "draft": pr.get("isDraft", False),
        "title": pr["title"],
        "url": pr["url"],
        "base": pr["baseRefName"],
        "head": pr["headRefName"],
        "head_sha": pr["headRefOid"],
        "author": author,
        "labels": labels,
        "created_at": pr.get("createdAt"),
        "updated_at": pr.get("updatedAt"),
        "merged_at": pr.get("mergedAt"),
        "merge_commit": (pr.get("mergeCommit") or {}).get("oid"),
        "mergeable": pr.get("mergeable"),
        "review_decision": pr.get("reviewDecision") or None,
        "checks": counts,
        "fetched_at": now_iso(),
        "text_from_others_is_data": True,
    }
    out = [
        "---",
        *(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in front.items()),
        "---",
        "",
        f"# #{pr['number']} {pr['title']}",
        "",
    ]
    out += ["## Description", "", untrusted(pr.get("body") or "", author), ""]
    out += ["## Checks", ""]
    out += [f"- **{state}** {name}" + (f" ({link})" if link else "") for name, state, link in checks] or [
        "- none reported"
    ]
    out += ["", "## Reviews", ""]
    reviews = pr.get("reviews") or []
    out += [
        f"- **{r['state']}** {(r.get('author') or {}).get('login', 'ghost')} {r.get('submittedAt', '')}"
        for r in reviews
    ] or ["- none"]
    out += ["", "## Comments", ""]
    for c in pr.get("comments") or []:
        who = (c.get("author") or {}).get("login", "ghost")
        out += [f"### {who} · {c.get('createdAt', '')}", "", untrusted(c.get("body", ""), who), ""]
    if not pr.get("comments"):
        out += ["none", ""]
    out += ["## Commits", ""]
    out += [f"- `{c['oid'][:8]}` {c['messageHeadline']}" for c in pr.get("commits") or []]
    out += [
        "",
        f"## Files (+{pr.get('additions', 0)} -{pr.get('deletions', 0)})",
        "",
        "| Path | Added | Removed |",
        "| --- | --- | --- |",
    ]
    out += [f"| {f['path']} | {f['additions']} | {f['deletions']} |" for f in pr.get("files") or []]
    return "\n".join(out) + "\n"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def save_history(repo: Repo, number: int, body: str, head_sha: str) -> Path | None:
    folder = repo.state / "prs" / str(number) / "history"
    digest = hashlib.sha1(body.encode()).hexdigest()[:8]
    if folder.is_dir() and any(p.stem.endswith(f"-{digest}") for p in folder.iterdir()):
        return None
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%S%fZ")
    path = folder / f"{stamp}-{head_sha[:8]}-{digest}.md"
    write(path, body)
    return path


def fetch_pr(repo: Repo, number: int) -> dict[str, Any]:
    pr = json.loads(gh("pr", "view", str(number), "-R", repo.slug, "--json", PR_FIELDS))
    # An edit in the browser comes back with Windows line endings, which no tag in the format would match.
    pr["body"] = (pr.get("body") or "").replace("\r\n", "\n")
    write(repo.cache / "prs" / f"{number}.md", render_pr(pr, repo))
    write(repo.cache / "prs" / f"{number}.body.md", pr.get("body") or "")
    save_history(repo, number, pr.get("body") or "", pr["headRefOid"])
    return pr


def load_cached_body(repo: Repo, number: int, *, refresh: bool) -> str:
    path = repo.cache / "prs" / f"{number}.body.md"
    if refresh or not path.is_file():
        fetch_pr(repo, number)
    return path.read_text(encoding="utf-8")


def write_index(repo: Repo) -> None:
    rows = []
    for path in sorted(
        (repo.cache / "prs").glob("*.md"),
        key=lambda p: int(p.stem.split(".")[0]) if p.stem.split(".")[0].isdigit() else 0,
    ):
        if path.name.endswith(".body.md") or path.name == "index.md":
            continue
        front = dict(re.findall(r"^(\w+): (.*)$", path.read_text(encoding="utf-8").split("---")[1], re.MULTILINE))
        rows.append(
            (
                int(front["number"]),
                json.loads(front["state"]),
                json.loads(front["title"]),
                json.loads(front["updated_at"] or '""'),
                json.loads(front["checks"]),
            )
        )
    lines = [
        f"# Pull requests of {repo.slug}",
        "",
        f"Cached {now_iso()}. One file per PR next to this one.",
        "",
        "| PR | State | Checks (ok/fail/pending) | Updated | Title |",
        "| --- | --- | --- | --- | --- |",
    ]
    for number, state, title, updated, checks in sorted(rows, reverse=True):
        tally = f"{checks['success']}/{checks['failure']}/{checks['pending']}"
        lines.append(f"| [#{number}]({number}.md) | {state} | {tally} | {updated} | {title} |")
    write(repo.cache / "prs" / "index.md", "\n".join(lines) + "\n")


def sync_repo(repo: Repo, limit: int) -> tuple[int, int]:
    """One list call, then a fetch only for the PRs the host says changed since the cached copy."""
    listing = json.loads(
        gh("pr", "list", "-R", repo.slug, "--state", "all", "--limit", "100", "--json", "number,updatedAt,headRefOid")
    )
    stale = []
    for item in listing:
        path = repo.cache / "prs" / f"{item['number']}.md"
        if not path.is_file() or f'updated_at: "{item["updatedAt"]}"' not in path.read_text(encoding="utf-8"):
            stale.append(item["number"])
    stale = sorted(stale)[:limit]
    for number in stale:
        fetch_pr(repo, number)
        pause(0.4)
    write_index(repo)
    return len(listing), len(stale)


def cmd_sync(args: argparse.Namespace) -> int:
    repo = resolve_repo(args.repo, Path.cwd())
    if args.pr:
        fetch_pr(repo, args.pr)
        write_index(repo)
        print(f"synced #{args.pr} -> {repo.cache / 'prs' / f'{args.pr}.md'}")
        return 0
    total, fetched = sync_repo(repo, args.max)
    print(f"{total} PR(s) on the host, {fetched} fetched, index at {repo.cache / 'prs' / 'index.md'}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    repo = resolve_repo(args.repo, Path.cwd())
    path = repo.cache / "prs" / f"{args.number}.md"
    if args.refresh or not path.is_file():
        fetch_pr(repo, args.number)
        write_index(repo)
    if args.section:
        print(
            parse_sections(path.with_name(f"{args.number}.body.md").read_text(encoding="utf-8")).get(args.section, "")
        )
    else:
        print(path.read_text(encoding="utf-8"), end="")
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    repo = resolve_repo(args.repo, Path.cwd())
    folder = repo.state / "prs" / str(args.number) / "history"
    versions = sorted(folder.iterdir()) if folder.is_dir() else []
    if args.show:
        match = [p for p in versions if args.show in p.name]
        if len(match) != 1:
            raise ToolError(f"{len(match)} versions match {args.show!r}; list them first")
        print(match[0].read_text(encoding="utf-8"), end="")
        return 0
    for p in versions:
        print(p.name)
    if not versions:
        print(f"no history for #{args.number}; run `show {args.number} --refresh`")
    return 0


# --------------------------------------------------------------------------------------------
# open, update, merge
# --------------------------------------------------------------------------------------------


def current_branch(cwd: str | Path | None) -> str:
    return git("rev-parse", "--abbrev-ref", "HEAD", cwd=cwd).strip()


def must_pass(text: str, cwd: str | Path | None, **kw: Any) -> None:
    errors, warnings = check_text(text, cwd, **kw)
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    if errors:
        for e in errors:
            print(f"error: {e}", file=sys.stderr)
        raise ToolError(f"{len(errors)} finding(s): fix the description first")


def cmd_open(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    text = Path(args.file).read_text(encoding="utf-8")
    head = args.head or current_branch(cwd)
    described = bare_ref(((parse_data(text) or {}).get("changes") or {}).get("head_ref") or head)
    if described != head:
        raise ToolError(f"this describes `{described}` and would open `{head}`: run `seal {args.file} --head {head}`")
    must_pass(text, cwd)
    refuse_base_behind_host(text, args.base, cwd, args.file)
    repo = resolve_repo(args.repo, cwd)
    if not args.no_push:
        git("push", "-u", "origin", head, cwd=cwd)
        pause(1.0)
    cmd = [
        "pr",
        "create",
        "-R",
        repo.slug,
        "--base",
        args.base,
        "--head",
        head,
        "--title",
        parse_title(text),
        "--body-file",
        args.file,
    ]
    if args.draft:
        cmd.append("--draft")
    try:
        url = gh(*cmd).strip().splitlines()[-1]
    except ToolError as exc:
        if "already exists" not in str(exc):
            raise
        found = re.search(r"/pull/(\d+)", str(exc))
        number = found.group(1) if found else "N"
        raise ToolError(f"{head} already has a pull request: `update {number} {args.file}` edits it") from exc
    number = int(url.rstrip("/").rsplit("/", 1)[-1])
    pause(1.5)
    fetch_pr(repo, number)
    write_index(repo)
    print(url)
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    text = Path(args.file).read_text(encoding="utf-8")
    must_pass(text, cwd)
    repo = resolve_repo(args.repo, cwd)
    refuse_base_behind_host(text, fetch_pr(repo, args.number)["baseRefName"], cwd, args.file)
    gh("pr", "edit", str(args.number), "-R", repo.slug, "--title", parse_title(text), "--body-file", args.file)
    pause(1.0)
    fetch_pr(repo, args.number)
    write_index(repo)
    print(f"updated #{args.number}")
    return 0


def cmd_refresh(args: argparse.Namespace) -> int:
    """Bring an open pull request's description to its current head: every computed part again, the author's words
    as they are. The host is edited only when the text changed."""
    cwd = Path.cwd()
    repo = resolve_repo(args.repo, cwd)
    pr = fetch_pr(repo, args.number)
    if pr["state"] != "OPEN":
        raise ToolError(f"#{args.number} is {pr['state']}: its description stays as it was then")
    body = pr["body"]
    recorded = (parse_data(body) or {}).get("changes") or {}
    if not VERSION_RE.search(body) or not recorded:
        raise ToolError(
            f"#{args.number} has no description from pr-scribe: `describe`, then `update {args.number} FILE`"
        )
    base_name, head_name = pr["baseRefName"], pr["headRefName"]
    tips = remote_tips(cwd, base_name, head_name)
    if base_name not in tips:
        raise ToolError(f"origin has no branch {base_name!r}, which #{args.number} targets")
    git("fetch", "origin", f"refs/heads/{base_name}", cwd=cwd)
    fetch_pull_head(cwd, args.number)
    head = newest_head(cwd, pr["headRefOid"], tips.get(head_name))
    if recorded_kind(parse_data(body) or {}, head_name) == "release":
        sync_repo(repo, 30)  # what a new member declared, and which merge commit is whose
    text = seal_text(
        body,
        cwd,
        recorded["base_ref"] if bare_ref(recorded["base_ref"]) == base_name else f"origin/{base_name}",
        recorded["head_ref"] if bare_ref(recorded["head_ref"]) == head_name else head_name,
        base_sha=git("merge-base", tips[base_name], head, cwd=cwd).strip(),
        head_sha=head,
    )
    if text.strip() == body.strip():
        print(f"#{args.number} is current at {head[:8]}")
    else:
        edit_body(repo, args.number, text)
        print(f"updated #{args.number}: {recorded['head'][:8]} to {head[:8]}")
    return report(*check_text(text, cwd, expect_head=head), as_json=False)


def remote_tips(cwd: Path, *branches: str) -> dict[str, str]:
    """Where `origin` has each branch now. Asked, because a tracking branch is only what was last fetched."""
    listed = git("ls-remote", "origin", *(f"refs/heads/{b}" for b in branches), cwd=cwd)
    return {ref.removeprefix("refs/heads/"): sha for sha, ref in (x.split("\t") for x in listed.splitlines() if x)}


def newest_head(cwd: Path, reported: str, pushed: str | None) -> str:
    """The pull request's head. For a moment after a push the host still reports the commit before it, so the
    branch's own tip wins when it is ahead. A fork's branch may share a name with one here and is not ahead."""
    if not pushed or pushed == reported:
        return reported
    if git("cat-file", "-t", pushed, cwd=cwd, check=False).strip() != "commit":
        git("fetch", "origin", pushed, cwd=cwd, check=False)
    known = git("cat-file", "-t", pushed, cwd=cwd, check=False).strip() == "commit"
    return pushed if known and _contains(pushed, reported, cwd) else reported


def edit_body(repo: Repo, number: int, text: str) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    try:
        gh("pr", "edit", str(number), "-R", repo.slug, "--body-file", handle.name)
    finally:
        Path(handle.name).unlink()
    pause(1.0)
    fetch_pr(repo, number)
    write_index(repo)


def workflows_exist(repo: Repo, ref: str) -> bool:
    out = gh(
        "api",
        "--hostname",
        repo.host,
        f"repos/{repo.owner}/{repo.name}/contents/.github/workflows?ref={ref}",
        check=False,
    )
    try:
        listing = json.loads(out)
    except json.JSONDecodeError:
        return False  # a 404 (no such folder) prints an error object or nothing
    return isinstance(listing, list) and bool(listing)


def all_disabled(repo: Repo) -> int:
    """How many workflows the host knows when every one of them is switched off there, else 0."""
    try:
        found = json.loads(gh("workflow", "list", "-R", repo.slug, "--all", "--json", "name,state", check=False))
    except json.JSONDecodeError:
        return 0
    return len(found) if all(str(w["state"]).startswith("disabled") for w in found) else 0


def wait_for_checks(repo: Repo, pr: dict[str, Any], number: int, head: str, wait: int, *, ci_none: bool) -> None:
    """Return when every check on `head` has passed; raise on a failure, on a deadline, or on a branch that moved.

    With workflow files in the repository, "no check reported yet" is *pending*, not "none": a run takes a few
    seconds to register after a push, and a merge in that gap would skip CI."""
    has_workflows = not ci_none and workflows_exist(repo, head)
    deadline = time.monotonic() + wait
    while True:
        checks = checks_of(pr)
        failing = [n for n, s, _ in checks if s == "failure"]
        pending = [n for n, s, _ in checks if s == "pending"]
        if failing:
            raise ToolError(f"checks failed on {head[:8]}: {', '.join(failing)}")
        unreported = has_workflows and not checks
        if not pending and not unreported:
            break
        waiting_on = ", ".join(pending) if pending else "workflows that have not reported yet"
        if unreported and (off := all_disabled(repo)):
            raise ToolError(
                f"no check will report on {head[:8]}: {_count(off, 'workflow')}, all disabled on {repo.host}; "
                "pass --ci none to merge without"
            )
        if time.monotonic() >= deadline:
            raise ToolError(
                f"checks still pending on {head[:8]} after {wait}s: {waiting_on}"
                + ("; pass --wait SECONDS, or --ci none to merge without" if unreported and wait == 0 else "")
            )
        print(f"waiting on {waiting_on}")
        pause(min(15.0, max(1.0, deadline - time.monotonic())))
        pr = fetch_pr(repo, number)
        if pr["headRefOid"] != head:
            raise ToolError("the branch moved while waiting; start again")
    if not checks_of(pr):
        print("no checks reported and no workflows: merging on the description alone")


# A head named like this carries a release or a correction to a long-lived branch, and its commits must
# become ancestors of the branch it lands on: squashed, the next release finds a stale merge base and
# conflicts on the version line. Everything else is one change and keeps one commit.
MERGE_COMMIT_HEADS = ("release/", "hotfix/", "sync/")


def merge_method(head_ref: str, requested: str) -> str:
    """`squash` or `merge`: what was asked for, else by the head's name."""
    if requested != "auto":
        return requested
    return "merge" if head_ref.startswith(MERGE_COMMIT_HEADS) else "squash"


def fetch_pull_head(cwd: Path, number: int, *, attempts: int = 6, seconds: float = 5.0) -> None:
    """Fetch `pull/N/head`, which GitHub may not have created yet for a pull request opened a moment ago."""
    for attempt in range(1, attempts + 1):
        try:
            git("fetch", "origin", f"pull/{number}/head", cwd=cwd)
        except ToolError as error:
            if "couldn't find remote ref" not in str(error) or attempt == attempts:
                raise
            pause(seconds)
        else:
            return


def cmd_merge(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    repo = resolve_repo(args.repo, cwd)
    pr = fetch_pr(repo, args.number)
    if pr["state"] != "OPEN":
        raise ToolError(f"#{args.number} is {pr['state']}")
    if pr.get("isDraft"):
        raise ToolError(f"#{args.number} is a draft")
    if pr.get("mergeable") == "CONFLICTING":
        raise ToolError(f"#{args.number} conflicts with {pr['baseRefName']}")
    head = pr["headRefOid"]
    fetch_pull_head(cwd, args.number)
    body = pr.get("body") or ""
    must_pass(body, cwd, expect_head=head)
    method = merge_method(pr["headRefName"], args.method)

    wait_for_checks(repo, pr, args.number, head, args.wait, ci_none=args.ci == "none")
    message = squash_message(body, args.number)
    subject, _, rest = message.partition("\n")
    if method == "merge":
        # A release and a back merge are found in the history by what the pull request was called.
        subject = f"{pr['title']} (#{args.number})"
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8", newline="\n") as handle:
        handle.write(rest.lstrip("\n"))
        body_file = handle.name
    try:
        # A merge commit keeps its branch's own commits, so what the sealed message holds is the title and body.
        flags = [f"--{method}", "--subject", subject, "--body-file", body_file, "--match-head-commit", head]
        if not args.keep_branch:
            flags.append("--delete-branch")
        gh("pr", "merge", str(args.number), "-R", repo.slug, *flags)
    finally:
        Path(body_file).unlink()
    pause(1.5)
    fetch_pr(repo, args.number)
    write_index(repo)
    print(f"merged #{args.number} as a {method} of {head[:8]}")
    return 0


# --------------------------------------------------------------------------------------------
# gate evidence and commit messages
# --------------------------------------------------------------------------------------------


def cmd_gate(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if args.command[:1] in (["-h"], ["--help"]):  # taken as the command's first word, since it comes after `run`
        build_parser().parse_args(["gate", "--help"])
    if not command:
        raise ToolError("name the command after `--`, for example: gate run -- inv quality.precommit")
    repo = resolve_repo(args.repo, cwd)
    tree = git("rev-parse", "HEAD^{tree}", cwd=cwd).strip()
    dirty = bool(git("status", "--porcelain", cwd=cwd).strip())
    started = time.monotonic()
    try:
        done = subprocess.run(
            command, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
        )
    except OSError as exc:  # there is no such program, or it cannot be run
        raise ToolError(f"cannot run `{command[0]}`: {exc.strerror or exc}") from None
    seconds = round(time.monotonic() - started, 1)
    log = repo.state / "evidence-logs" / f"{dt.datetime.now(dt.UTC).strftime('%Y%m%dT%H%M%SZ')}.log"
    write(log, (done.stdout or "") + (done.stderr or ""))
    record = {
        "tree": tree,
        "dirty": dirty,
        "cmd": " ".join(command),
        "exit": done.returncode,
        "seconds": seconds,
        "at": now_iso(),
        "log": str(log),
    }
    ledger = repo.state / "evidence.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(record) + "\n")
    note = " (dirty: will not become a Verified trailer)" if dirty else ""
    print(f"exit {done.returncode} in {seconds}s; recorded for tree {tree[:8]}{note}; log {log}")
    if done.returncode:
        print("\n".join((done.stdout + done.stderr).strip().splitlines()[-15:]))
    return done.returncode


def lint_commit(message: str, cwd: str | Path | None) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    lines = message.rstrip("\n").split("\n")
    subject = lines[0] if lines else ""
    if not subject.strip():
        errors.append("the subject is empty")
    if len(subject) > MAX_TITLE:
        warnings.append(f"the subject is {len(subject)} characters; {MAX_TITLE} reads whole in `git log --oneline`")
    if len(lines) > 1 and lines[1].strip():
        errors.append("a blank line must follow the subject")
    paragraphs = [p for p in "\n".join(lines[1:]).strip().split("\n\n") if p.strip()]
    block: list[str] = []
    if paragraphs and all(TRAILER_RE.match(x) for x in paragraphs[-1].splitlines()):
        block = paragraphs[-1].splitlines()
        paragraphs = paragraphs[:-1]
    elif paragraphs and any(TRAILER_RE.match(x) for x in paragraphs[-1].splitlines()):
        errors.append(
            "the last block mixes trailers with other lines (a wrapped trailer?), so git reads none of them: "
            "keep every trailer on one line"
        )
    if not paragraphs:
        errors.append("a commit has a body: what changed by name, then what it is for, what it beat and what it cost")
    if not block:
        errors.append("no trailer block: the last paragraph must be `Key: value` lines")
    co = [t for t in block if t.startswith("Co-Authored-By: ")]
    if not co:
        errors.append("a commit an agent makes carries `Co-Authored-By:` naming the model")
    errors.extend(msg for line in co if (msg := check_model_trailer(line)))
    errors.extend(
        f"`Plan:` names a file this repository does not track: {line}"
        for line in block
        if line.startswith("Plan: ")
        and git("ls-files", "--error-unmatch", line.split(": ", 1)[1].strip(), cwd=cwd, check=False).strip() == ""
        and not _is_file("HEAD", line.split(": ", 1)[1].strip(), cwd)  # the commit being written retires it
    )
    return errors, warnings


def cmd_commit_check(args: argparse.Namespace) -> int:
    text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
    errors, warnings = lint_commit(text, Path.cwd())
    return report(errors, warnings, args.json)


EXPLAIN = f"""pr-scribe format {FORMAT_VERSION}

A description opens with `<!-- prs:v{FORMAT_VERSION} -->` and `<!-- prs:title TITLE -->`, then one line saying
what kind of change it is ({", ".join(CHANGE_KINDS)}),
then seven sections in this order, each wrapped in hidden tags a program finds by name:

  <!-- prs:section NAME -->
  ## Heading
  ...
  <!-- /prs:section NAME -->

  {chr(10).join(f"  {sid:<13} ## {heading}" for sid, heading in SECTIONS)}

A `breaking`, `actions` or `review` section that declares nothing is one line (`**Heading**: none.`), and those
stand together in one closed `<details>` before the change table. `seal` folds them once no TODO is left. To
declare something in one, write its full form in its place and run `seal`, which opens it again.

It ends with `<!-- prs:data ... -->`, JSON that `seal` derives; never edit it. Text between
`<!-- prs:auto NAME -->` and its closing tag is computed too: `seal` rewrites it, so your words go outside.

Grammar inside a section (every bullet is `- text`):
  breaking      `Semver impact: **none|patch|minor|major**`, then `None.` or `- **what** — migration`
                (prefix a bullet with `id` in backticks to answer a candidate), then `Dismissed candidates:`
                with `- `id` reason`
  actions       `Required:` and `Recommended:`, each with bullets or `- None`
  review        `Look at first:` and `Safe to skip:` (a skip names the regenerating command in backticks)
  changes       computed table; `seal` rewrites it
  verification  `Ran:` and `Not run:`, each with bullets or `- None`
  trailers      a fenced block, one `Key: value` per line, `Co-Authored-By:` with model and version

The impact floor: a confirmed breaking change is major, a new public name minor, a change to shipped code,
configuration, infrastructure or dependencies patch, anything else none. A name or key removed or changed on
a surface file is a candidate, and every candidate must be answered.
"""


def cmd_explain(_: argparse.Namespace) -> int:
    print(EXPLAIN)
    return 0


def cmd_repo(args: argparse.Namespace) -> int:
    repo = resolve_repo(args.repo, Path.cwd())
    print(
        json.dumps(
            {"repo": repo.slug, "cache": str(repo.cache), "state": str(repo.state), "config": str(repo.config)},
            indent=1,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pr_scribe.py", description=__doc__.split("\n\n", 1)[0])
    parser.add_argument(
        "--repo", help="HOST/OWNER/REPO, OWNER/REPO or a URL (default: origin of the current directory)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, func: Any, help_: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_)
        p.set_defaults(func=func)
        return p

    add("repo", cmd_repo, "the repository and its three directories")
    p = add("describe", cmd_describe, "a skeleton with the computed parts filled")
    p.add_argument("--base", required=True)
    p.add_argument("--head", default="HEAD")
    p.add_argument("--title")
    p.add_argument("--out")
    p.add_argument("--from-commits", action="store_true", help="seed the summary from the commit bodies")
    p.add_argument("--synthetic", action="store_true", help="a replay of history: say so in the description")
    p.add_argument("--rollup", action="store_true", help="the same as --kind release: aggregate the PRs in the range")
    p.add_argument(
        "--kind",
        choices=("auto", *CHANGE_KINDS),
        default="auto",
        help="what the change is for; auto reads the head's name (sync/*, release/*, hotfix/*, revert-*, "
        "dependabot/*, renovate/*), else a feature",
    )
    p.add_argument("--rollup-into", default="main", help="the production branch earlier releases merged into")
    p = add("seal", cmd_seal, "recompute the table and the data block")
    p.add_argument("file")
    p.add_argument("--base")
    p.add_argument("--head")
    p = add("check", cmd_check, "the gate")
    p.add_argument("file", nargs="?")
    p.add_argument("--pr", type=int)
    p.add_argument("--json", action="store_true")
    p = add("squash", cmd_squash, "the commit message a squash merge keeps")
    p.add_argument("file", nargs="?")
    p.add_argument("--pr", type=int)
    p.add_argument("--out")
    p = add("sections", cmd_sections, "read one tagged section")
    p.add_argument("action", choices=("list", "get"))
    p.add_argument("target", help="a file or a PR number")
    p.add_argument("name", nargs="?")
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--json", action="store_true")
    p = add("sync", cmd_sync, "gh to Markdown in the cache")
    p.add_argument("--pr", type=int)
    p.add_argument("--max", type=int, default=30)
    p = add("show", cmd_show, "a cached PR")
    p.add_argument("number", type=int)
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--section")
    p = add("history", cmd_history, "versions of a PR's description")
    p.add_argument("number", type=int)
    p.add_argument("--show")
    p = add("open", cmd_open, "check, push, create")
    p.add_argument("file")
    p.add_argument("--base", required=True)
    p.add_argument("--head")
    p.add_argument("--draft", action="store_true")
    p.add_argument("--no-push", action="store_true")
    p = add("update", cmd_update, "check, edit the PR")
    p.add_argument("number", type=int, help="the PR, as for merge and show")
    p.add_argument("file")
    p = add("refresh", cmd_refresh, "bring an open PR's description to its current head, keeping your words")
    p.add_argument("number", type=int)
    p = add("merge", cmd_merge, "check, wait for CI on the head SHA, squash merge")
    p.add_argument("number", type=int)
    p.add_argument("--wait", type=int, default=0, help="seconds to wait for pending checks (default: do not wait)")
    p.add_argument("--ci", choices=("auto", "none"), default="auto")
    p.add_argument(
        "--method",
        choices=("auto", "squash", "merge"),
        default="auto",
        help="auto: a merge commit for release/*, hotfix/* and sync/* heads, a squash for the rest",
    )
    p.add_argument("--keep-branch", action="store_true")
    p = add("gate", cmd_gate, "run the repo's gate and record the evidence")
    p.add_argument("action", choices=("run",))
    p.add_argument("command", nargs=argparse.REMAINDER)
    p = add("commit-check", cmd_commit_check, "lint a commit message")
    p.add_argument("file", help="a file, or - for stdin")
    p.add_argument("--json", action="store_true")
    add("explain", cmd_explain, "the format and every rule")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "check" and not (args.file or args.pr):
        print("check needs a FILE or --pr N", file=sys.stderr)
        return 2
    if args.command == "squash" and not (args.file or args.pr):
        print("squash needs a FILE or --pr N", file=sys.stderr)
        return 2
    try:
        return args.func(args)
    except ToolError as exc:
        print(f"pr_scribe: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    # UTF-8 out whatever the console's code page: on Windows a pipe defaults to cp1252, and the first
    # `—` printed raised UnicodeEncodeError. Inside the guard because the setting is process-wide and
    # the tests load this module by path.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
