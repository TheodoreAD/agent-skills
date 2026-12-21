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
    pr_scribe.py update   FILE --pr N                       # check, gh pr edit
    pr_scribe.py merge    N [--wait SECONDS] [--ci none]    # check, CI on the head SHA, squash merge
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

Stdlib only. Exit codes: 0 ok, 1 a blocking finding (`check`, a refused `merge`), 2 usage, a failed
`git`/`gh` call, or a refusal.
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
    raw = git("diff", "--numstat", "--no-renames", "-z", f"{base}..{head}", cwd=cwd)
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


def find_candidates(
    base: str, head: str, changes: list[FileChange], settings: Settings, cwd: str | Path | None
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Names and keys removed or changed on a surface file (candidates), and ones added (additions)."""
    candidates: list[dict[str, Any]] = []
    additions: list[dict[str, str]] = []
    for change in changes:
        if not any(glob_match(change.path, g) for g in settings.surface):
            continue
        diff = git("diff", "-U0", "--no-color", "--no-renames", f"{base}..{head}", "--", change.path, cwd=cwd)
        gone, came = _names_in_diff(change.path, diff)
        for name, (lineno, text) in gone.items():
            kind = "changed" if name in came else "removed"
            cid = hashlib.sha1(f"{kind}:{change.path}:{name}".encode()).hexdigest()[:6]
            candidates.append(
                {"id": cid, "kind": kind, "path": change.path, "name": name, "line": lineno, "text": text[:120]}
            )
        additions.extend({"path": change.path, "name": name} for name in came if name not in gone)
    return sorted(candidates, key=lambda c: (c["path"], c["line"], c["name"])), additions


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


def dump_data(data: dict[str, Any]) -> str:
    """JSON that cannot end its own comment: `--` and `<` are written as escapes, valid in a string."""
    raw = json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True)
    return raw.replace("--", "\\u002d\\u002d").replace("<", "\\u003c")


def parse_sections(text: str) -> dict[str, str]:
    return {m.group(1): m.group(2) for m in SECTION_RE.finditer(text)}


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
            impact = m.group(1)
        elif stripped == "None.":
            none = True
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
    }


def render_changes(facts: dict[str, Any]) -> str:
    ch = facts["changes"]
    lines = [
        f"Compared `{ch['base'][:8]}..{ch['head'][:8]}` ({ch['base_ref']} to {ch['head_ref']}): "
        f"**{ch['files']} files, +{ch['added']} -{ch['removed']}**. "
        "Computed from the diff; `seal` regenerates it.",
        "",
        "| Kind | Reaches | Files | Added | Removed |",
        "| --- | --- | --- | --- | --- |",
    ]
    lines.extend(
        f"| **{row['kind']}** | {row['scope']} | {row['files']} | {row['added']} | {row['removed']} |"
        for row in ch["rows"]
    )
    lines.append(f"| **Total** | | {ch['files']} | {ch['added']} | {ch['removed']} |")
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
) -> dict[str, Any]:
    """`base_sha`/`head_sha` pin a recorded comparison, so a check run later sees the same diff."""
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
    return {
        "synthetic": synthetic,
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


def gate_trailers(cwd: str | Path | None, repo: Repo | None) -> list[str]:
    """`Verified:` lines from evidence recorded for this exact tree, clean working copy only."""
    if repo is None:
        return []
    tree = git("rev-parse", "HEAD^{tree}", cwd=cwd).strip()
    dirty = bool(git("status", "--porcelain", cwd=cwd).strip())
    if dirty:
        return []
    path = repo.state / "evidence.jsonl"
    if not path.is_file():
        return []
    lines, seen = [], set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(raw)
        if rec["tree"] == tree and rec["exit"] == 0 and rec["cmd"] not in seen:
            seen.add(rec["cmd"])
            lines.append(f"Verified: {rec['cmd']} (exit 0, {rec['seconds']}s)")
    return lines


def commit_trailers(base: str, head: str, cwd: str | Path | None) -> list[str]:
    raw = git("log", "--format=%(trailers:only,unfold)", f"{base}..{head}", cwd=cwd)
    seen: list[str] = []
    for line in raw.splitlines():
        if TRAILER_RE.match(line) and line not in seen and not line.startswith(("Verified:", "Not-verified:")):
            seen.append(line)
    return seen


# --------------------------------------------------------------------------------------------
# describe, seal
# --------------------------------------------------------------------------------------------


def skeleton(facts: dict[str, Any], title: str, trailers: list[str], seed: str) -> str:
    ch = facts["changes"]
    floor = impact_floor(ch["rows"], set(), facts["additions"])
    summary = (
        seed
        or "<TODO: what changed and why, in the words a reader would search for. Then what it beat and what it cost.>"
    )
    if facts["synthetic"]:
        summary = (
            "> Replayed history: this change was rebuilt from commits made in another repository, so its dates, "
            "sizes and the reviewer notes are reconstructed, and it was not rebuilt or tested as a release.\n\n"
            + summary
        )
    breaking = [f"Semver impact: **{floor}**", ""]
    if facts["candidates"]:
        breaking += ["Candidates found on a surface file (each needs an answer):", ""]
        for c in facts["candidates"]:
            breaking.append(
                f"- `{c['id']}` {c['kind']} `{c['name']}` in `{c['path']}` line {c['line']}: "
                "<TODO: either move this line here as `**what** — migration`, "
                "or under Dismissed candidates with a reason>"
            )
        breaking += ["", "Dismissed candidates:", ""]
    else:
        breaking += ["None. <TODO: say what makes you sure, or list the breaking changes as `- **what** — migration`>"]
    actions = ["Required:", "- None", "", "Recommended:", "- None"]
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
        "breaking": "\n".join(breaking),
        "actions": "\n".join(actions),
        "review": "\n".join(review),
        "changes": render_changes(facts),
        "verification": "\n".join(verification),
        "trailers": "```text\n"
        + "\n".join(trailers or ["Co-Authored-By: <TODO model and version> <noreply@vendor.example>"])
        + "\n```",
    }
    return assemble(title, sections, {"schema": FORMAT_VERSION})


def cmd_describe(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    facts = gather_facts(args.base, args.head, cwd, synthetic=args.synthetic)
    ch = facts["changes"]
    try:
        repo: Repo | None = resolve_repo(args.repo, cwd)
    except ToolError:
        repo = None
    trailers = commit_trailers(ch["base"], ch["head"], cwd)
    trailers = [t for t in trailers if t.startswith(("Co-Authored-By:", "Plan:", "Rejected:"))]
    trailers += gate_trailers(cwd, repo)
    seed = ""
    if args.from_commits:
        bodies = git("log", "--reverse", "--format=%s%n%n%b%x00", f"{ch['base']}..{ch['head']}", cwd=cwd).split("\0")
        kept = []
        for body in bodies:
            parts = [
                p
                for p in body.strip().split("\n\n")
                if p.strip() and not all(TRAILER_RE.match(x) for x in p.strip().splitlines())
            ]
            if parts:
                kept.append("\n\n".join(parts))
        seed = "\n\n".join(kept)
    text = skeleton(facts, args.title or "<TODO: title>", trailers, seed)
    data = derive_data(text, facts)
    text = replace_data(text, data)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {args.out}: fill every <TODO>, then `seal`, then `check`")
    else:
        print(text)
    floor = impact_floor(ch["rows"], set(), facts["additions"])
    print(
        f"\ncandidates: {len(facts['candidates'])}; impact floor: {floor}; "
        f"{ch['files']} files +{ch['added']} -{ch['removed']}",
        file=sys.stderr,
    )
    if not facts["surface_files"] and any(r["kind"] == "code" and r["scope"] == "shipped" for r in ch["rows"]):
        print(
            "hint: shipped code changed but no changed file is on the surface, so no name or key can be "
            "flagged as removed. If this repository's public names live in other files, add "
            '`surface = ["src/*.py"]` to its pr-scribe.toml.',
            file=sys.stderr,
        )
    return 0


def facts_from_text(text: str, cwd: str | Path | None, base: str | None, head: str | None) -> dict[str, Any]:
    data = parse_data(text) or {}
    recorded = data.get("changes") or {}
    synthetic = bool(data.get("synthetic"))
    if base or head or not recorded:
        if not (base and head):
            raise ToolError("this description records no comparison; pass --base and --head")
        return gather_facts(base, head, cwd, synthetic=synthetic)
    return gather_facts(
        recorded["base_ref"],
        recorded["head_ref"],
        cwd,
        base_sha=recorded["base"],
        head_sha=recorded["head"],
        synthetic=synthetic,
    )


def cmd_seal(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    path = Path(args.file)
    text = path.read_text(encoding="utf-8")
    old = parse_data(text) or {}
    base, head = args.base, args.head
    if not (base or head) and old.get("changes"):
        # Re-seal against the branch tip as it is now: new commits are the usual reason to seal again.
        rec = old["changes"]
        facts = gather_facts(rec["base_ref"], rec["head_ref"], cwd, synthetic=bool(old.get("synthetic")))
    else:
        facts = facts_from_text(text, cwd, base, head)
    text = replace_section(text, "changes", render_changes(facts))
    text = replace_data(text, derive_data(text, facts))
    path.write_text(text, encoding="utf-8", newline="\n")
    ch = facts["changes"]
    print(
        f"sealed {path}: {ch['files']} files +{ch['added']} -{ch['removed']} at {ch['head'][:8]}; "
        f"{len(facts['candidates'])} candidate(s)"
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


def _check_shape(text: str, sections: dict[str, str], found: Findings) -> None:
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
        found.errors.append(
            f"sections must be exactly {', '.join(SECTION_IDS)} in that order, each once; "
            f"found {', '.join(opened) or 'none'}"
        )
    found.errors.extend(
        f"section {sid} is opened and never closed with `<!-- /prs:section {sid} -->`"
        for sid in SECTION_IDS
        if sid in opened and sid not in sections
    )
    found.errors.extend(
        f"line {lineno}: an unfilled placeholder: {line.strip()[:80]!r}"
        for lineno, line in enumerate(text.splitlines(), 1)
        if TODO_RE.search(line)
    )
    title = parse_title(text)
    if not title or "TODO" in title:
        found.errors.append("no title: `describe --title` or a `<!-- prs:title … -->` line")
    elif len(title) > MAX_TITLE:
        found.errors.append(f"the title is {len(title)} characters; keep it to {MAX_TITLE}")
    elif "--" in title:
        found.errors.append("a title cannot contain `--` (it would end the hidden comment)")
    if len(sections.get("summary", "").split()) < 25:
        found.warnings.append("the summary is under 25 words: say what changed, why, what it beat and what it cost")


def _check_table(sections: dict[str, str], live: dict[str, Any], found: Findings) -> None:
    rows, total = parse_table(sections.get("changes", ""))
    want = [(r["kind"], r["scope"], r["files"], r["added"], r["removed"]) for r in live["rows"]]
    if rows != want or total != (live["files"], live["added"], live["removed"]):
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


def _check_groups(sections: dict[str, str], found: Findings, synthetic: bool) -> list[str]:
    """Actions, review and verification: each group needs a bullet. Returns what `Ran:` lists."""
    for sid, label in (("actions", "configuration and user actions"), ("review", "review guide")):
        for group, items in parse_groups(sections.get(sid, ""), GROUPS[sid]).items():
            if not items:
                found.errors.append(f"{label}: `{group}` needs a bullet (write `- None` when there is nothing)")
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
    if not ran and not synthetic:
        found.warnings.append("nothing is listed under `Ran:`: the description claims no verification")
    return ran


def _check_trailers(sections: dict[str, str], cwd: str | Path | None, ran: list[str], found: Findings) -> None:
    trailers, problems = parse_trailers(sections.get("trailers", ""))
    found.errors.extend(problems)
    co = [t for t in trailers if t.startswith("Co-Authored-By: ")]
    if not co:
        found.errors.append("trailers need a `Co-Authored-By:` naming the model")
    found.errors.extend(msg for line in co if (msg := check_model_trailer(line)))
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
    _check_shape(text, sections, found)
    if not VERSION_RE.search(text):
        return found.errors, found.warnings
    data = parse_data(text)
    if data is None:
        found.errors.append("the `prs:data` block is missing or not JSON: run `seal`")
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
    _check_table(sections, facts["changes"], found)
    _check_breaking(sections, facts, found)
    ran = _check_groups(sections, found, bool(data.get("synthetic")))
    _check_trailers(sections, cwd, ran, found)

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


def squash_message(text: str) -> str:
    data = parse_data(text)
    sections = parse_sections(text)
    if data is None or not sections:
        raise ToolError("not a sealed pr-scribe description")
    summary = (
        re.sub(r"^>.*\n+", "", sections["summary"].strip(), flags=re.MULTILINE).strip()
        if data.get("synthetic")
        else sections["summary"].strip()
    )
    parts = [data["title"], "", summary]
    breaking = [f"BREAKING CHANGE: {b['what']} — {b['migration']}" for b in data["breaking"]]
    if breaking:
        parts += ["", *breaking]
    required = [f"Action required: {a}" for a in data["actions"]["required"]]
    if required:
        parts += ["", *required]
    parts += ["", *data["trailers"]]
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


def cmd_sync(args: argparse.Namespace) -> int:
    repo = resolve_repo(args.repo, Path.cwd())
    if args.pr:
        fetch_pr(repo, args.pr)
        write_index(repo)
        print(f"synced #{args.pr} -> {repo.cache / 'prs' / f'{args.pr}.md'}")
        return 0
    listing = json.loads(
        gh("pr", "list", "-R", repo.slug, "--state", "all", "--limit", "100", "--json", "number,updatedAt,headRefOid")
    )
    stale = []
    for item in listing:
        path = repo.cache / "prs" / f"{item['number']}.md"
        if not path.is_file() or f'updated_at: "{item["updatedAt"]}"' not in path.read_text(encoding="utf-8"):
            stale.append(item["number"])
    stale = sorted(stale)[: args.max]
    for number in stale:
        fetch_pr(repo, number)
        pause(0.4)
    write_index(repo)
    print(f"{len(listing)} PR(s) on the host, {len(stale)} fetched, index at {repo.cache / 'prs' / 'index.md'}")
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
    gh("pr", "edit", str(args.pr), "-R", repo.slug, "--title", parse_title(text), "--body-file", args.file)
    pause(1.0)
    fetch_pr(repo, args.pr)
    write_index(repo)
    print(f"updated #{args.pr}")
    return 0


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


def cmd_merge(args: argparse.Namespace) -> int:  # noqa: C901 — one refusal per thing that can go wrong, in order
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
    git("fetch", "origin", f"pull/{args.number}/head", cwd=cwd)
    body = pr.get("body") or ""
    must_pass(body, cwd, expect_head=head)

    deadline = time.monotonic() + args.wait
    while True:
        checks = checks_of(pr)
        failing = [n for n, s, _ in checks if s == "failure"]
        pending = [n for n, s, _ in checks if s == "pending"]
        if failing:
            raise ToolError(f"checks failed on {head[:8]}: {', '.join(failing)}")
        if not pending:
            break
        if time.monotonic() >= deadline:
            raise ToolError(f"checks still pending on {head[:8]} after {args.wait}s: {', '.join(pending)}")
        print(f"waiting on {len(pending)} check(s): {', '.join(pending)}")
        pause(min(15.0, max(1.0, deadline - time.monotonic())))
        pr = fetch_pr(repo, args.number)
        if pr["headRefOid"] != head:
            raise ToolError("the branch moved while waiting; start again")
    if not checks:
        if args.ci != "none" and workflows_exist(repo, head):
            raise ToolError(
                f"workflows exist but no check is reported on {head[:8]}; "
                "wait for them, or pass --ci none to merge without"
            )
        print("no checks reported and no workflows: merging on the description alone")
    message = squash_message(body)
    subject, _, rest = message.partition("\n")
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8", newline="\n") as handle:
        handle.write(rest.lstrip("\n"))
        body_file = handle.name
    try:
        flags = ["--squash", "--subject", subject, "--body-file", body_file, "--match-head-commit", head]
        if not args.keep_branch:
            flags.append("--delete-branch")
        gh("pr", "merge", str(args.number), "-R", repo.slug, *flags)
    finally:
        Path(body_file).unlink()
    pause(1.5)
    fetch_pr(repo, args.number)
    write_index(repo)
    print(f"merged #{args.number} as a squash of {head[:8]}")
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
    seconds = round(time.monotonic() - started)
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

A description opens with `<!-- prs:v{FORMAT_VERSION} -->` and `<!-- prs:title TITLE -->`, then seven sections
in this order, each wrapped in hidden tags a program finds by name:

  <!-- prs:section NAME -->
  ## Heading
  ...
  <!-- /prs:section NAME -->

  {chr(10).join(f"  {sid:<13} ## {heading}" for sid, heading in SECTIONS)}

and ends with `<!-- prs:data ... -->`, JSON that `seal` derives; never edit it.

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
    p.add_argument("file")
    p.add_argument("--pr", type=int, required=True)
    p = add("merge", cmd_merge, "check, wait for CI on the head SHA, squash merge")
    p.add_argument("number", type=int)
    p.add_argument("--wait", type=int, default=0, help="seconds to wait for pending checks (default: do not wait)")
    p.add_argument("--ci", choices=("auto", "none"), default="auto")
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
