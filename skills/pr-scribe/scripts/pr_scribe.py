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
from typing import Any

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
}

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
BULLET_RE = re.compile(r"^- (.*)$")
CANDIDATE_RE = re.compile(r"^`([0-9a-f]{6})` (.*)$")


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
    rules = [*(settings.rules if settings else []), *DEFAULT_RULES]
    for kind, scope, globs in rules:
        if any(glob_match(path, g) for g in globs):
            return kind, scope
    return "code", "shipped"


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
MEMBER_LINE = re.compile(r"(?m)^- #\d+ .*$")


def visible_words(text: str) -> int:
    """Words a reader sees: hidden comments are not counted, neither is table punctuation, and neither are the
    one-line-per-member list of a bundle or a release, which is an index to read by title and not prose."""
    return len(VISIBLE_WORD.findall(MEMBER_LINE.sub("", re.sub(r"(?s)<!--.*?-->", "", text))))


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


def _is_private_manifest(head: str, path: str, cwd: str | Path | None) -> bool:
    """A `package.json` that says `"private": true` at the head."""
    if not path.endswith("package.json"):
        return False
    try:
        manifest = json.loads(git("show", f"{head}:{path}", cwd=cwd))
    except (ToolError, ValueError):
        return False
    return isinstance(manifest, dict) and manifest.get("private") is True


def find_candidates(
    base: str, head: str, changes: list[FileChange], settings: Settings, cwd: str | Path | None
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Names and keys removed or changed on a surface file (candidates), and ones added (additions)."""
    candidates: list[dict[str, Any]] = []
    additions: list[dict[str, str]] = []
    for change in changes:
        if not any(glob_match(change.path, g) for g in settings.surface):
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
        if _is_private_manifest(head, change.path, cwd):
            # A private package has no consumer holding its name, so renaming it breaks no one.
            gone.pop("name", None)
            came.pop("name", None)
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


def dump_data(data: dict[str, Any]) -> str:
    """JSON that cannot end its own comment: `--` and `<` are written as escapes, valid in a string."""
    raw = json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True)
    return raw.replace("--", "\\u002d\\u002d").replace("<", "\\u003c")


HEADING_RE = re.compile(r"\A## [^\n]*\n+")


def parse_sections(text: str) -> dict[str, str]:
    """Each section's text between its tags, without its `## Heading`: the tag names the section, and a
    reader that wants the body (a squash message, another skill) does not want the title of it."""
    return {m.group(1): HEADING_RE.sub("", m.group(2), count=1) for m in SECTION_RE.finditer(text)}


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


def render_surface(facts: dict[str, Any]) -> list[str]:
    """What moved on surface files, one bullet per file with its names listed inline: the path is said once
    instead of once per name, which is what made a pull request that adds a config file 200 lines long."""
    new_files = [a["path"] for a in facts.get("additions", []) if a.get("kind") == "file"]
    by_file: dict[str, dict[str, list[str]]] = {}
    for a in facts.get("additions", []):
        # A new file's keys all arrive with it: the file is the one fact, and its keys are one open away.
        if a.get("kind") != "file" and a["path"] not in new_files:
            by_file.setdefault(a["path"], {}).setdefault("added", []).append(a["name"])
    for c in facts.get("candidates", []):
        by_file.setdefault(c["path"], {}).setdefault(c["kind"], []).append(c["name"])
    lines = [f"- new files: {', '.join(f'`{p}`' for p in new_files)}"] if new_files else []
    for path in sorted(by_file):
        parts = [
            f"{kind}: {', '.join(f'`{n}`' for n in by_file[path][kind])}"
            for kind in ("added", "removed", "changed")
            if kind in by_file[path]
        ]
        lines.append(f"- `{path}` — {'; '.join(parts)}")
    return lines


def render_changes(facts: dict[str, Any]) -> str:
    ch = facts["changes"]
    lines = [
        f"Compared `{ch['base'][:8]}..{ch['head'][:8]}` ({ch['base_ref']} to {ch['head_ref']}): "
        f"**{ch['files']} files, +{ch['added']} -{ch['removed']}**.",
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
    pattern = re.compile(rf"(<!-- prs:section {sid} -->\n## [^\n]*\n\n).*?(\n<!-- /prs:section {sid} -->)", re.DOTALL)
    return pattern.sub(lambda m: m.group(1) + content.strip("\n") + m.group(2), text, count=1)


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
    rows = rows_for(changes, settings)
    candidates, additions = find_candidates(base, head, changes, settings, cwd)
    additions += new_config_files(base, head, settings, cwd)
    if kind == "back-merge":
        candidates = []  # answered in the pull requests that made them; the branch's own part is its residue
    return {
        "kind": kind,
        "synthetic": synthetic,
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
        "surface_files": [c.path for c in changes if any(glob_match(c.path, g) for g in settings.surface)],
        "hotspots": hotspots(changes, rows, settings),
    }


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
    a PR that has not been fetched yet)."""
    in_range = set(git("rev-list", f"{base}..{head}", cwd=cwd).split())
    found = {
        int(m.group(1))
        for s in git("log", "--format=%s", f"{base}..{head}", cwd=cwd).splitlines()
        if (m := SQUASH_PR_RE.search(s))
    }
    for page in (repo.cache / "prs").glob("*.md"):
        if page.name.endswith(".body.md") or page.name == "index.md":
            continue
        match = re.search(r'^merge_commit: "([0-9a-f]{40})"', page.read_text(encoding="utf-8"), re.MULTILINE)
        if match and match.group(1) in in_range:
            found.add(int(page.stem))
    return found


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
                "title": data.get("title") or f"#{number}",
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


def highest_impact(items: list[dict[str, Any]]) -> str:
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


def release_blocks(facts: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, str]:
    """The computed parts of a release description, by name."""
    live = {c["id"] for c in facts["candidates"]}
    floor = impact_floor(facts["changes"]["rows"], set(), facts["additions"])
    breaking = [f"Semver impact: **{max([floor, highest_impact(items)], key=IMPACTS.index)}**", ""]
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
    if not breaks and not _unanswered(facts, items):
        breaking.append("None. No pull request in this release declared a breaking change.")
    if dismissed:
        breaking += ["", "Dismissed candidates:", "", *dismissed]
    required = [f"- {a} (from #{i['number']})" for i in items for a in i["required"]]
    recommended = [f"- {a} (from #{i['number']})" for i in items for a in i["recommended"]]
    listing = [f"- #{i['number']} {i['title']} ({i['impact']})" for i in items]
    return {
        "members": "\n".join(
            ["Pull requests in this release:", "", *listing]
            if listing
            else ["No pull request was found in this range."]
        ),
        "breaking": "\n".join(breaking).rstrip("\n"),
        "actions": "\n".join(
            ["Required:", *(required or ["- None"]), "", "Recommended:", *(recommended or ["- None"])]
        ),
    }


def release_sections(facts: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, str]:
    """The sections of a release that differ from another change's: an author's part, then the computed one."""
    blocks = release_blocks(facts, items)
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
        "summary": "<TODO: what this release is for, in a few sentences; the list below says what is in it>\n\n"
        + auto_block("members", blocks["members"]),
        "breaking": breaking,
        "actions": auto_block("actions", blocks["actions"]),
    }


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


HEAD_KINDS = (("sync/", "back-merge"), ("release/", "release"))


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
    verification = (
        "Ran:\n- None\n\nNot run:\n- CI, which had not run when this was written: "
        "the pull request's checks say how it went"
    )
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
        "- <TODO: what a reviewer can skip, with the command that regenerates it, or `nothing to skip`>",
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


def description_trailers(trailers: list[str], *, rollup: bool) -> list[str]:
    """The trailers a description carries from its commits. A release's own are its authors: each member's
    Rejected and Plan lines stay in that member's commit, where `git log` finds them, instead of a thousand
    words of them in the release description."""
    kept = ("Co-Authored-By:",) if rollup else ("Co-Authored-By:", "Plan:", "Rejected:")
    return [t for t in trailers if t.startswith(kept)]


def cmd_describe(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    # The branch's own name says the kind; `HEAD` does not, so it is resolved before it is read.
    head_name = current_branch(cwd) if args.head == "HEAD" else args.head
    kind = "release" if args.rollup else description_kind(args.kind, head_name)
    facts = gather_facts(args.base, args.head, cwd, synthetic=args.synthetic, kind=kind)
    ch = facts["changes"]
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
        own = release_sections(facts, rollup_items(numbers, repo))
    trailers = commit_trailers(ch["base"], ch["head"], cwd)
    trailers = description_trailers(trailers, rollup=kind == "release")
    trailers += gate_trailers(cwd, repo, ch["head"])
    title = args.title or "<TODO: title>"
    if kind == "back-merge":
        own = {sid: auto_block(sid, content) for sid, content in back_merge_blocks(facts, cwd).items()}
        trailers = back_merge_trailers(trailers, facts)
        title = args.title or f"Merge {bare_ref(ch['head_ref']).removeprefix('sync/')} into {bare_ref(ch['base_ref'])}"
    seed = ""
    if args.from_commits and kind == "feature":
        records = git("log", "--reverse", "--format=%s%x1f%b%x00", f"{ch['base']}..{ch['head']}", cwd=cwd).split("\0")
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
            seed = "\n\n".join(kept[0][1])
        else:
            seed = "\n\n".join(
                f"**{subject}.** " + "\n\n".join(parts) if parts else f"**{subject}.**" for subject, parts in kept
            )
    text = skeleton(facts, title, trailers, seed, own)
    data = derive_data(text, facts)
    text = replace_data(text, data)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8", newline="\n")
        todo = "fill every <TODO>, then `seal`, then `check`" if TODO_RE.search(text) else "complete as written"
        print(f"wrote {args.out}: {todo}")
    else:
        print(text)
    floor = impact_floor(ch["rows"], set(), facts["additions"])
    print(
        f"\ncandidates: {len(facts['candidates'])}; impact floor: {floor}; "
        f"{ch['files']} files +{ch['added']} -{ch['removed']}",
        file=sys.stderr,
    )
    shipped_code = any(r["kind"] == "code" and r["scope"] == "shipped" for r in ch["rows"])
    if kind != "back-merge" and shipped_code and not facts["surface_files"]:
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


def computed_blocks(facts: dict[str, Any], old: dict[str, Any], cwd: str | Path | None) -> dict[str, str]:
    """The computed parts inside this kind's prose, by the name of their markers. For a release it also settles
    which pull requests are in it, which `facts` then says."""
    if facts["kind"] == "back-merge":
        return back_merge_blocks(facts, cwd)
    if facts["kind"] == "release":
        repo = resolve_repo(None, cwd)
        facts["rollup"] = release_members(facts, old, repo, cwd)
        return release_blocks(facts, rollup_items(facts["rollup"], repo))
    return {}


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
    for name, content in computed_blocks(facts, old, cwd).items():
        text = replace_auto(text, name, content)
    text = replace_section(text, "changes", render_changes(facts))
    if facts["kind"] in ("back-merge", "release"):
        text = add_coauthors(text, recorded.get("head"), facts["changes"]["head"], cwd)
    text = refresh_verified(text, cwd, facts["changes"]["head"])
    text = set_kind_line(text, kind_line(facts["kind"], facts["changes"]))
    return replace_data(text, derive_data(text, facts))


def cmd_seal(args: argparse.Namespace) -> int:
    path = Path(args.file)
    text = seal_text(path.read_text(encoding="utf-8"), Path.cwd(), args.base, args.head)
    path.write_text(text, encoding="utf-8", newline="\n")
    data = parse_data(text) or {}
    ch = data["changes"]
    print(
        f"sealed {path}: {ch['files']} files +{ch['added']} -{ch['removed']} at {ch['head'][:8]}; "
        f"{len(data['candidates'])} candidate(s)"
    )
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


CODE_SPAN_RE = re.compile(r"`[^`\n]*`")


def _check_title(title: str, kind: str | None, found: Findings) -> None:
    if not title or "TODO" in title:
        found.errors.append("no title: `describe --title` or a `<!-- prs:title … -->` line")
    elif kind == "back-merge":
        return  # built from a tag and a branch name, which nobody can shorten here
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


def _check_shape(text: str, sections: dict[str, str], found: Findings, kind: str | None = None) -> None:
    """Markers, sections, placeholders, the title, the summary: what needs no diff."""
    if len(text) > MAX_BODY_CHARS:
        found.errors.append(
            f"the description is {len(text)} characters; GitHub refuses 65,536 and this gate stops at {MAX_BODY_CHARS}"
        )
    version = VERSION_RE.search(text)
    if int(version.group(1) if version else 0) != FORMAT_VERSION:
        found.errors.append(f"no `<!-- prs:v{FORMAT_VERSION} -->` marker: not a pr-scribe description (run `describe`)")
    opened = OPEN_RE.findall(text)
    if opened != list(SECTION_IDS):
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
    if kind != "back-merge" and len(strip_auto(sections.get("summary", "")).split()) < 25:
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


def _check_trailers(
    sections: dict[str, str], cwd: str | Path | None, ran: list[str], found: Findings, kind: str | None
) -> None:
    trailers, problems = parse_trailers(sections.get("trailers", ""))
    found.errors.extend(problems)
    if kind == "back-merge":
        return  # its trailers are the merged commits' own, people included, and code wrote the rest
    co = [t for t in trailers if t.startswith("Co-Authored-By: ")]
    if not co:
        found.errors.append("trailers need a `Co-Authored-By:` naming the model")
    wrong = [msg for line in co if (msg := check_model_trailer(line))]
    if kind != "release" or len(wrong) == len(co):  # a release carries its commits' co-authors, people included
        found.errors.extend(wrong)
    for line in trailers:
        if line.startswith("Plan: ") and cwd is not None:
            plan = line.split(": ", 1)[1].strip()
            if git("ls-files", "--error-unmatch", plan, cwd=cwd, check=False).strip() == "":
                found.errors.append(f"`Plan:` names {plan!r}, which this repository does not track")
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
    if data.get("rollup"):
        _check_rollup(sections, list(data["rollup"]), cwd, found)
    ran = _check_groups(sections, found, claims_nothing=bool(data.get("synthetic")) or kind == "back-merge")
    _check_trailers(sections, cwd, ran, found, kind)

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
    return lines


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
        Path(args.out).write_text(message, encoding="utf-8", newline="\n")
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
    must_pass(text, cwd)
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
    url = gh(*cmd).strip().splitlines()[-1]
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
    command = [c for c in args.command if c != "--"]
    if not command:
        raise ToolError("name the command after `--`, for example: gate run -- inv quality.precommit")
    repo = resolve_repo(args.repo, cwd)
    tree = git("rev-parse", "HEAD^{tree}", cwd=cwd).strip()
    dirty = bool(git("status", "--porcelain", cwd=cwd).strip())
    started = time.monotonic()
    done = subprocess.run(
        command, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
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

and ends with `<!-- prs:data ... -->`, JSON that `seal` derives; never edit it. Text between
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
        help="what the change is for; auto reads the head's name (sync/*, release/*), else a feature",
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
