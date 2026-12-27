#!/usr/bin/env python3
"""Everything deterministic about drafting a GitHub release, so the agent only writes prose.

    herald.py repo    [--repo HOST/OWNER/REPO]          # host, flow, config path — read-only
    herald.py setup   [--repo …]                         # first-time proposal: flow, surface, artifacts
    herald.py setup   --accept PROPOSAL.toml             # write the confirmed proposal as config
    herald.py collect --tag v1.2.0 [--previous v1.1.0]   # the change set, signals, quality, digest
    herald.py seal    NOTES.md --tag v1.2.0              # rewrite a draft's computed part
    herald.py check   NOTES.md --tag v1.2.0              # lint a draft against what was collected
    herald.py publish --tag v1.2.0 --notes-file NOTES.md # a draft release; --live to publish

    herald.py collect --proposed v1.2.0 --head release/1.2.0    # the same before there is a tag
    herald.py propose --pr 12 --notes-file NOTES.md             # post it on the release pull request
    herald.py propose --pr 12 --refresh                         # after more commits: renew its computed part
    herald.py publish --tag v1.2.0 --notes-from-pr 12           # the reviewed proposal becomes the draft

    herald.py explain                                    # how quality is graded (offline)

**Runs `gh` and nothing else — never `git`.** The repository is resolved once, from `--repo` or from
`gh repo view` in the current directory (where `gh` reads the remote itself), and every later call
names it explicitly: `-R HOST/OWNER/REPO` for repository commands and `--hostname HOST` for `gh api`,
which otherwise talks to `gh`'s default host whatever repository it is pointed at. No host is ever
written into this file, so a GitHub Enterprise Server repository works exactly like a github.com one.

**Notes have two layers.** The words come first and are yours: overview, upgrade verdict, what to do,
highlights, how to try it. The computed layer follows, between `<!-- herald:auto changes -->` markers: every
change on one line, grouped by type and ranked by importance, then the artifacts and the compare link, then
the same rows as JSON in a hidden `<!-- herald:data -->` comment. `collect` and `seal` write that layer, and
`check` refuses one that is not what the change set says.

**The gitflow change set is chosen by the smaller of two comparisons.** A release is the merged pull
request into the production branch (identified by its *base*, so a mis-named release branch is still
found). Its changes are the commits between a start and its branch tip, and there are two candidate
starts: the previous tag, and the previous release PR's branch tip. Each yields a superset of the
release — the first reaches back to the start of history when release PRs are squash-merged, the
second does the same for a hotfix cut from the production branch — so the one with the smaller
`ahead_by` is the closer fit. For merge-committed releases the two agree.

Config is keyed by the repository's URL on its host — never by a working-tree path — and lives at
`$XDG_CONFIG_HOME/release-herald/repos/<host>/<owner>/<repo>.toml`, `~/.config/…` on every OS.
Collected data is cache (`~/.cache/release-herald/…`); a draft goes to state
(`~/.local/state/release-herald/…`).

**A proposal is one comment on the release pull request**, found by a hidden marker and never by its
title, holding the notes exactly as the release page will show them. It follows the branch until the
pull request is merged and is frozen then. Its marker counts only from an account that can write to the
repository: anybody may comment on a public pull request, and `publish` turns this comment into a release.

Stdlib only. Exit codes: 0 ok, 1 a blocking finding (`check`, a refused `propose` or `publish`, words a
refresh found wanting), 2 usage, a failed `gh` call, or a refusal (a missing tag, an existing release, a
pull request that is merged or closed).
"""

from __future__ import annotations

import io
import sys

# A version guard before any 3.11-only import, so an older interpreter gets a sentence, not a
# ModuleNotFoundError naming a stdlib module.
if sys.version_info[:2] < (3, 11):  # noqa: UP036 — runs exactly where requires-python is not enforced
    sys.exit(f"herald.py needs Python 3.11 or newer; this is {sys.version.split()[0]} ({sys.executable})")

import argparse
import fnmatch
import hashlib
import itertools
import json
import os
import re
import subprocess
import tomllib
import urllib.parse
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SKILL = "release-herald"

# --------------------------------------------------------------------------------------------
# Thresholds. Printed by `explain`; the standalone prompt states the same numbers, and a test keeps
# the two in step.
# --------------------------------------------------------------------------------------------

THIN_MIN_WORDS = 1
ADEQUATE_MIN_WORDS = 15
RICH_MIN_WORDS = 60
LOW_SIGNAL_SHARE = 0.5
"""Half or more of the kept items thin or empty: warn that there is little to go on."""
MIXED_SIGNAL_SHARE = 0.25
"""A quarter or more: say so in one line."""

GRADES = ("empty", "thin", "adequate", "rich")
COMPARE_PAGE = 100
GRAPHQL_COMMIT_BATCH = 40
GRAPHQL_PR_BATCH = 15
MAX_PATCH_LINES = 80
MAX_BODY_CHARS = 2500
MAX_SURFACE_ITEMS = 40
MAX_DIRECT_COMMIT_DETAILS = 300

# --------------------------------------------------------------------------------------------
# The two GraphQL selections. `references/prompt.md` quotes both verbatim, so a reader without the
# skill runs the same query; `tests/unit/test_herald.py` fails when they drift apart.
# --------------------------------------------------------------------------------------------

ASSOCIATED_PR_FIELDS = """
          nodes {
            number
            merged
            baseRefName
            headRefName
            headRefOid
            mergeCommit { oid }
          }
"""

PR_FIELDS = """
      number
      title
      body
      url
      merged
      mergedAt
      baseRefName
      headRefName
      headRefOid
      author { login }
      mergeCommit { oid }
      labels(first: 30) { nodes { name } }
      files(first: 100) { totalCount nodes { path additions deletions changeType } }
      closingIssuesReferences(first: 10) { nodes { number title url } }
      commits(first: 100) { totalCount nodes { commit { oid messageHeadline messageBody } } }
"""

# --------------------------------------------------------------------------------------------
# Defaults a repository's config can override. Each is a starting point the setup proposal shows,
# not a verdict: the agent and the user decide what is breaking or internal.
# --------------------------------------------------------------------------------------------

DEFAULT_SURFACE = (
    "*config*.toml",
    "*config*.yaml",
    "*config*.yml",
    "*config*.json",
    "*settings*.py",
    "*settings*.toml",
    "*schema*.json",
    "*openapi*.yaml",
    "*openapi*.yml",
    "*openapi*.json",
    "*.proto",
    "*.graphql",
    "*/cli.py",
    "*/cli/*",
    "*/__init__.py",
    "*/api/*",
    "*/migrations/*",
    "*values.yaml",
    "*.env.example",
    "pyproject.toml",
    "package.json",
    "Cargo.toml",
    "action.yml",
    "action.yaml",
)

DEFAULT_EXCLUDE: dict[str, tuple[str, ...]] = {
    "labels": ("internal", "skip-changelog", "no-changelog", "no-release-note", "ignore-for-release"),
    "title_prefixes": ("plans:", "Bump version", "chore(release)"),
    "head_patterns": ("sync/*",),
    "internal_paths": (
        ".github/*",
        "tests/*",
        "test/*",
        "plans/*",
        ".gitignore",
        ".editorconfig",
        ".pre-commit-config.yaml",
    ),
    "dependency_authors": ("dependabot[bot]", "renovate[bot]"),
}

DOC_PATTERNS = ("docs/*", "doc/*", "*.md", "*.rst")
DOC_IGNORE = ("CHANGELOG*", "*/CHANGELOG*", "HISTORY*", "NEWS*")
BREAKING_LABELS = frozenset({"breaking", "breaking-change", "breaking change", "semver-major", "major"})
BREAKING_TITLE_RE = re.compile(r"^\w+(\([^)]*\))?!:")
BREAKING_TEXT_RE = re.compile(r"BREAKING[ -]CHANGE|(?i:(?<!no )action required)")
DEPRECATION_RE = re.compile(r"\bdeprecat", re.IGNORECASE)
SECURITY_RE = re.compile(r"\bCVE-\d{4}-\d{4,}\b|\bGHSA(?:-[0-9a-z]{4}){3}\b", re.IGNORECASE)
BUMP_RE = re.compile(r"^(bump version|chore\(release\)|release v?\d|prepare (the )?release)", re.IGNORECASE)

VERSION_RE = re.compile(
    r"^(?P<prefix>.*?)(?P<nums>\d+(?:\.\d+){1,3})(?:[-.]?(?P<pre>dev|alpha|a|beta|b|pre|rc)\.?(?P<pren>\d+)?)?$",
    re.IGNORECASE,
)
PRE_RANK = {"dev": 0, "a": 1, "alpha": 1, "b": 2, "beta": 2, "pre": 3, "rc": 3}
FINAL_RANK = 9


class HeraldError(Exception):
    """A failure the user can act on; printed as one line, exit 2."""


# --------------------------------------------------------------------------------------------
# gh, behind one seam a test can replace.
# --------------------------------------------------------------------------------------------

Runner = Callable[[list[str]], tuple[int, str, str]]


def _subprocess_runner(argv: list[str]) -> tuple[int, str, str]:
    env = dict(os.environ)
    # A background harness exports FORCE_COLOR, and colour escapes break JSON parsing.
    env.pop("FORCE_COLOR", None)
    env.update({"NO_COLOR": "1", "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "CLICOLOR": "0"})
    try:
        # UTF-8 by name: gh writes it, and the locale default is cp1252 on Windows.
        ran = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            check=False,
            timeout=300,
        )
    except FileNotFoundError as exc:
        raise HeraldError("`gh` is not installed or not on PATH; this skill needs it") from exc
    return ran.returncode, ran.stdout, ran.stderr


@dataclass
class Gh:
    runner: Runner = _subprocess_runner
    calls: int = 0

    def run(self, args: Sequence[str]) -> tuple[int, str, str]:
        self.calls += 1
        return self.runner(["gh", *args])

    def api(self, host: str, path: str, *, raw: bool = False, missing_ok: bool = False) -> Any:
        args = ["api", "--hostname", host]
        if raw:
            args += ["-H", "Accept: application/vnd.github.raw"]
        args.append(path)
        code, out, err = self.run(args)
        if code != 0:
            if missing_ok and ("HTTP 404" in err or "Not Found" in err):
                return None
            raise HeraldError(f"gh api {path} failed on {host}: {err.strip() or out.strip()}")
        if raw:
            return out
        return json.loads(out) if out.strip() else None

    def send(self, host: str, method: str, path: str, payload: Path) -> Any:
        """POST or PATCH a JSON file; a file, because a body can be longer than a command line may be."""
        code, out, err = self.run(["api", "--hostname", host, "--method", method, "--input", str(payload), path])
        if code != 0:
            raise HeraldError(f"gh api {method} {path} failed on {host}: {err.strip() or out.strip()}")
        return json.loads(out) if out.strip() else None

    def graphql(self, host: str, query: str, variables: dict[str, str]) -> dict[str, Any]:
        args = ["api", "graphql", "--hostname", host, "-f", f"query={query}"]
        for key, value in variables.items():
            args += ["-f", f"{key}={value}"]
        code, out, err = self.run(args)
        if code != 0:
            raise HeraldError(f"GraphQL query failed on {host}: {err.strip() or out.strip()}")
        data = json.loads(out)
        if data.get("errors") and not data.get("data"):
            raise HeraldError(f"GraphQL errors on {host}: {data['errors']}")
        return data.get("data") or {}


# --------------------------------------------------------------------------------------------
# The repository, resolved once.
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Repo:
    host: str
    owner: str
    name: str
    url: str
    default_branch: str

    @property
    def slug(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def full(self) -> str:
        return f"{self.host}/{self.owner}/{self.name}"

    def link(self, path: str) -> str:
        return f"{self.url}/{path}"


SCP_RE = re.compile(r"^[\w.-]+@(?P<host>[^:/]+):(?P<path>.+)$")


def normalise_repo_spec(spec: str) -> str:
    """Any spelling of a repository → what `gh repo view` accepts: `HOST/OWNER/REPO` or `OWNER/REPO`."""
    spec = spec.strip()
    if m := SCP_RE.match(spec):
        host, path = m.group("host"), m.group("path")
    elif "://" in spec:
        parsed = urllib.parse.urlparse(spec)
        host, path = parsed.hostname or "", parsed.path
    else:
        return spec.removesuffix(".git").strip("/")
    parts = [p for p in path.removesuffix(".git").split("/") if p]
    if len(parts) < 2 or not host:
        raise HeraldError(f"cannot read a repository out of {spec!r}; pass HOST/OWNER/REPO")
    return f"{host}/{parts[0]}/{parts[1]}"


def resolve_repo(gh: Gh, spec: str | None) -> Repo:
    args = ["repo", "view"]
    if spec:
        args.append(normalise_repo_spec(spec))
    args += ["--json", "url,nameWithOwner,defaultBranchRef"]
    code, out, err = gh.run(args)
    if code != 0:
        where = spec or "the current directory"
        raise HeraldError(f"cannot resolve the repository for {where}: {err.strip()} — pass --repo HOST/OWNER/REPO")
    data = json.loads(out)
    url = str(data["url"]).rstrip("/")
    owner, name = str(data["nameWithOwner"]).split("/", 1)
    branch = (data.get("defaultBranchRef") or {}).get("name") or "main"
    return Repo(host=urllib.parse.urlparse(url).netloc, owner=owner, name=name, url=url, default_branch=branch)


# --------------------------------------------------------------------------------------------
# Locations: the Linux layout on every OS, so one backup covers every machine.
# --------------------------------------------------------------------------------------------


def _xdg(var: str, *default: str) -> Path:
    base = os.environ.get(var, "").strip()
    return (Path(base).expanduser() if base else Path.home().joinpath(*default)) / SKILL


def config_root() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config")


def cache_root() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache")


def state_root() -> Path:
    return _xdg("XDG_STATE_HOME", ".local", "state")


def _safe(part: str) -> str:
    return re.sub(r"[^\w.@+-]", "_", part)


def _repo_parts(repo: Repo) -> tuple[str, str, str]:
    return _safe(repo.host), _safe(repo.owner), _safe(repo.name)


def config_path(repo: Repo) -> Path:
    host, owner, name = _repo_parts(repo)
    return config_root() / "repos" / host / owner / f"{name}.toml"


def repo_cache_dir(repo: Repo) -> Path:
    return cache_root().joinpath(*_repo_parts(repo))


def repo_state_dir(repo: Repo) -> Path:
    return state_root().joinpath(*_repo_parts(repo))


# --------------------------------------------------------------------------------------------
# Per-repository config.
# --------------------------------------------------------------------------------------------

CONFIG_KEYS = frozenset(
    {
        "url",
        "flow",
        "production_branch",
        "integration_branch",
        "source",
        "surface",
        "workflow_digest",
        "exclude",
        "artifacts",
    }
)
EXCLUDE_KEYS = frozenset(DEFAULT_EXCLUDE)
ARTIFACT_KEYS = frozenset({"kind", "name", "destination", "workflow", "job", "evidence", "confidence"})


@dataclass
class RepoConfig:
    path: Path
    exists: bool
    data: dict[str, Any] = field(default_factory=dict)

    @property
    def flow(self) -> str | None:
        value = self.data.get("flow")
        return str(value) if value else None

    @property
    def source(self) -> str:
        return str(self.data.get("source") or "auto")

    @property
    def surface(self) -> tuple[str, ...]:
        value = self.data.get("surface")
        return tuple(str(v) for v in value) if isinstance(value, list) else DEFAULT_SURFACE

    def exclude(self, key: str) -> tuple[str, ...]:
        section = self.data.get("exclude") or {}
        value = section.get(key) if isinstance(section, dict) else None
        return tuple(str(v) for v in value) if isinstance(value, list) else DEFAULT_EXCLUDE[key]

    @property
    def artifacts(self) -> list[dict[str, Any]]:
        value = self.data.get("artifacts")
        return [a for a in value if isinstance(a, dict)] if isinstance(value, list) else []


def validate_config(data: dict[str, Any]) -> list[str]:
    problems = [f"unknown key {k!r}" for k in sorted(set(data) - CONFIG_KEYS)]
    if data.get("flow") not in (None, "gitflow", "trunk"):
        problems.append("flow must be 'gitflow' or 'trunk' (or absent, to detect)")
    if data.get("source") not in (None, "auto", "prs", "commits"):
        problems.append("source must be 'auto', 'prs' or 'commits'")
    exclude = data.get("exclude")
    if isinstance(exclude, dict):
        problems += [f"unknown exclude key {k!r}" for k in sorted(set(exclude) - EXCLUDE_KEYS)]
    for i, art in enumerate(data.get("artifacts") or []):
        if not isinstance(art, dict):
            problems.append(f"artifacts[{i}] is not a table")
            continue
        problems += [f"artifacts[{i}]: unknown key {k!r}" for k in sorted(set(art) - ARTIFACT_KEYS)]
        if not art.get("kind"):
            problems.append(f"artifacts[{i}] has no kind")
    return problems


def load_config(repo: Repo) -> RepoConfig:
    path = config_path(repo)
    if not path.is_file():
        return RepoConfig(path=path, exists=False)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise HeraldError(f"{path} is not valid TOML: {exc}") from exc
    problems = validate_config(data)
    if problems:
        raise HeraldError(f"{path}: " + "; ".join(problems))
    url = str(data.get("url") or "").rstrip("/")
    if url and url.lower() != repo.url.lower():
        raise HeraldError(f"{path} is for {url}, not {repo.url}; the file is keyed by URL, so it was copied by hand")
    return RepoConfig(path=path, exists=True, data=data)


def _toml_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _toml_list(values: Iterable[str]) -> str:
    items = [_toml_str(v) for v in values]
    if sum(len(i) for i in items) < 70:
        return "[" + ", ".join(items) + "]"
    return "[\n" + "".join(f"  {i},\n" for i in items) + "]"


# --------------------------------------------------------------------------------------------
# Versions and the range.
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Version:
    tag: str
    prefix: str
    nums: tuple[int, ...]
    pre_rank: int
    pre_num: int

    @property
    def is_pre(self) -> bool:
        return self.pre_rank != FINAL_RANK

    @property
    def padded(self) -> tuple[int, ...]:
        return self.nums + (0,) * (4 - len(self.nums))

    @property
    def key(self) -> tuple[tuple[int, ...], int, int]:
        return (self.padded, self.pre_rank, self.pre_num)

    @property
    def bare(self) -> str:
        return self.tag[len(self.prefix) :]


def parse_version(tag: str) -> Version | None:
    m = VERSION_RE.match(tag)
    if not m:
        return None
    pre = (m.group("pre") or "").lower()
    return Version(
        tag=tag,
        prefix=m.group("prefix"),
        nums=tuple(int(n) for n in m.group("nums").split(".")),
        pre_rank=PRE_RANK[pre] if pre else FINAL_RANK,
        pre_num=int(m.group("pren") or 0),
    )


def previous_version(current: Version, tags: Iterable[str]) -> Version | None:
    """Final → the previous final (rcs between are skipped); pre-release → the previous tag of any kind."""
    candidates = []
    for tag in tags:
        v = parse_version(tag)
        if v is None or v.prefix != current.prefix or v.key >= current.key:
            continue
        if not current.is_pre and v.is_pre:
            continue
        candidates.append(v)
    return max(candidates, key=lambda v: v.key) if candidates else None


def version_delta(current: Version, previous: Version | None) -> str:
    if previous is None:
        return "initial"
    for i, name in enumerate(("major", "minor", "patch", "patch")):
        if current.padded[i] != previous.padded[i]:
            return f"{name}-prerelease" if current.is_pre else name
    return "prerelease"


def list_tags(gh: Gh, repo: Repo, limit_pages: int = 20) -> list[str]:
    tags: list[str] = []
    for page in range(1, limit_pages + 1):
        batch = gh.api(repo.host, f"repos/{repo.slug}/tags?per_page=100&page={page}") or []
        tags += [str(t["name"]) for t in batch]
        if len(batch) < 100:
            break
    return tags


def commit_sha(gh: Gh, repo: Repo, ref: str) -> str:
    data = gh.api(repo.host, f"repos/{repo.slug}/commits/{urllib.parse.quote(ref, safe='')}", missing_ok=True)
    if not data:
        raise HeraldError(f"{ref!r} does not exist on {repo.url} — push the tag first; this skill never creates one")
    return str(data["sha"])


def branch_tip(gh: Gh, repo: Repo, branch: str) -> str:
    data = gh.api(repo.host, f"repos/{repo.slug}/branches/{urllib.parse.quote(branch, safe='')}", missing_ok=True)
    if not data:
        raise HeraldError(f"branch {branch!r} is not on {repo.url}; push it first, this skill reads only the remote")
    return str(data["commit"]["sha"])


def root_commit(gh: Gh, repo: Repo, sha: str, limit_pages: int = 30) -> str | None:
    """The first commit reachable from `sha`, found by paging the commit list to its end, or None when the
    history is longer than `limit_pages` pages (3,000 commits) and a guess would be wrong."""
    last: dict[str, Any] | None = None
    for page in range(1, limit_pages + 1):
        batch = gh.api(repo.host, f"repos/{repo.slug}/commits?sha={sha}&per_page=100&page={page}") or []
        last = batch[-1] if batch else last
        if len(batch) < 100:
            return str(last["sha"]) if last and not last.get("parents") else None
    return None


def branch_exists(gh: Gh, repo: Repo, branch: str) -> bool:
    path = f"repos/{repo.slug}/branches/{urllib.parse.quote(branch, safe='')}"
    return gh.api(repo.host, path, missing_ok=True) is not None


# --------------------------------------------------------------------------------------------
# Flow.
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Flow:
    name: str
    production: str
    integration: str
    evidence: str


def detect_flow(gh: Gh, repo: Repo, config: RepoConfig) -> Flow:
    integration = str(config.data.get("integration_branch") or "develop")
    production = str(config.data.get("production_branch") or "")
    if not production:
        production = repo.default_branch
        if production == integration:
            production = next((b for b in ("main", "master") if branch_exists(gh, repo, b)), "main")
    if config.flow:
        return Flow(config.flow, production, integration, f"set in {config.path}")
    if branch_exists(gh, repo, integration):
        return Flow("gitflow", production, integration, f"branch {integration!r} exists")
    return Flow("trunk", production, integration, f"no {integration!r} branch")


# --------------------------------------------------------------------------------------------
# The change set.
# --------------------------------------------------------------------------------------------


def compare_page(gh: Gh, repo: Repo, base: str, head: str, page: int) -> dict[str, Any]:
    path = f"repos/{repo.slug}/compare/{base}...{head}?per_page={COMPARE_PAGE}&page={page}"
    return gh.api(repo.host, path) or {}


def compare_all(gh: Gh, repo: Repo, base: str, head: str, first: dict[str, Any]) -> list[dict[str, Any]]:
    total = int(first.get("total_commits") or 0)
    commits: list[dict[str, Any]] = list(first.get("commits") or [])
    page = 1
    while len(commits) < total:
        page += 1
        batch = list(compare_page(gh, repo, base, head, page).get("commits") or [])
        if not batch:
            break
        commits += batch
    return commits


def _repository_query(parts: Iterable[str]) -> str:
    head = "query($owner: String!, $name: String!) {\n  repository(owner: $owner, name: $name) {\n"
    return head + "\n".join(parts) + "\n  }\n}"


def associated_prs(gh: Gh, repo: Repo, oids: Sequence[str]) -> dict[str, list[dict[str, Any]]]:
    """Each commit's merged pull requests into this repository."""
    found: dict[str, list[dict[str, Any]]] = {}
    for start in range(0, len(oids), GRAPHQL_COMMIT_BATCH):
        chunk = oids[start : start + GRAPHQL_COMMIT_BATCH]
        extra = "          nodes { baseRepository { nameWithOwner } }\n"
        parts = [
            f'    c{i}: object(oid: "{oid}") {{ ... on Commit {{ associatedPullRequests(first: 10) {{'
            f"{ASSOCIATED_PR_FIELDS}{extra}    }} }} }}"
            for i, oid in enumerate(chunk)
        ]
        data = gh.graphql(repo.host, _repository_query(parts), {"owner": repo.owner, "name": repo.name})
        repository = data.get("repository") or {}
        for i, oid in enumerate(chunk):
            nodes = ((repository.get(f"c{i}") or {}).get("associatedPullRequests") or {}).get("nodes") or []
            found[oid] = [n for n in nodes if n.get("merged") and _same_repo(n, repo)]
    return found


def _same_repo(node: dict[str, Any], repo: Repo) -> bool:
    name = (node.get("baseRepository") or {}).get("nameWithOwner") or repo.slug
    return str(name).lower() == repo.slug.lower()


def pr_details(gh: Gh, repo: Repo, numbers: Sequence[int]) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    for start in range(0, len(numbers), GRAPHQL_PR_BATCH):
        chunk = [int(n) for n in numbers[start : start + GRAPHQL_PR_BATCH]]
        parts = [f"    p{n}: pullRequest(number: {n}) {{{PR_FIELDS}    }}" for n in chunk]
        data = gh.graphql(repo.host, _repository_query(parts), {"owner": repo.owner, "name": repo.name})
        repository = data.get("repository") or {}
        out.update({n: pr for n in chunk if (pr := repository.get(f"p{n}"))})
    return out


def _merge_oid(node: dict[str, Any]) -> str | None:
    return (node.get("mergeCommit") or {}).get("oid")


def find_container(assoc: list[dict[str, Any]], sha: str, production: str) -> dict[str, Any] | None:
    """The release PR a tag commit came from: merged into the production branch, ideally as that commit."""
    into_production = [n for n in assoc if n.get("baseRefName") == production]
    exact = [n for n in into_production if _merge_oid(n) == sha]
    chosen = exact or into_production
    return min(chosen, key=lambda n: int(n["number"])) if chosen else None


def choose_pr(nodes: list[dict[str, Any]], oid: str, production: str, flow: str) -> dict[str, Any] | None:
    exact = [n for n in nodes if _merge_oid(n) == oid]
    if exact:
        return exact[0]
    if flow == "gitflow":
        not_release = [n for n in nodes if n.get("baseRefName") != production]
        if not_release:
            return min(not_release, key=lambda n: int(n["number"]))
    return min(nodes, key=lambda n: int(n["number"])) if nodes else None


@dataclass
class Range:
    tag: str
    previous: str
    tag_sha: str
    previous_sha: str
    base: str
    head: str
    base_reason: str
    delta: str
    prerelease: bool
    container: dict[str, Any] | None = None
    previous_container: dict[str, Any] | None = None
    candidates: list[dict[str, Any]] = field(default_factory=list)
    branch: str = ""
    """The pushed branch a release with no tag yet is read from; empty once there is a tag."""
    candidate: str = ""
    """The newest release candidate of that version, and `candidate_sha` where it points."""
    candidate_sha: str = ""

    @property
    def container_numbers(self) -> set[int]:
        return {int(c["number"]) for c in (self.container, self.previous_container) if c}


def newest_candidate(version: Version | None, tags: Iterable[str]) -> str:
    """The newest pre-release tag of the same version, or nothing outside a candidate cycle."""
    if version is None or version.is_pre:
        return ""
    known = [v for t in tags if (v := parse_version(t)) and v.is_pre]
    same = [v for v in known if v.prefix == version.prefix and v.padded == version.padded]
    return max(same, key=lambda v: v.key).tag if same else ""


def resolve_range(
    gh: Gh, repo: Repo, flow: Flow, tag: str, previous: str | None, branch: str = ""
) -> tuple[Range, list[dict[str, Any]]]:
    current = parse_version(tag)
    tag_sha = branch_tip(gh, repo, branch) if branch else commit_sha(gh, repo, tag)
    if previous is None and current is not None:
        found = previous_version(current, list_tags(gh, repo))
        previous = found.tag if found else None
    if previous is None:
        previous = root_commit(gh, repo, tag_sha)  # a first release is everything since the first commit
    if previous is None:
        raise HeraldError(
            f"no previous release found before {tag} and its history is too long to find the first commit; "
            "pass --previous <tag or commit>"
        )
    prev_v = parse_version(previous)
    delta = version_delta(current, prev_v) if current else "unknown"
    prerelease = bool(current and current.is_pre)
    prev_sha = commit_sha(gh, repo, previous)
    rng = Range(tag, previous, tag_sha, prev_sha, prev_sha, tag_sha, "trunk: previous tag", delta, prerelease)
    if branch:
        rng.branch = branch
        rng.candidate = newest_candidate(current, list_tags(gh, repo))
        rng.candidate_sha = commit_sha(gh, repo, rng.candidate) if rng.candidate else ""
    if flow.name != "gitflow":
        return rng, compare_all(gh, repo, prev_sha, tag_sha, compare_page(gh, repo, prev_sha, tag_sha, 1))
    return _gitflow_range(gh, repo, flow, rng)


def _gitflow_range(gh: Gh, repo: Repo, flow: Flow, rng: Range) -> tuple[Range, list[dict[str, Any]]]:
    assoc = associated_prs(gh, repo, [rng.tag_sha, rng.previous_sha])
    if not rng.branch:  # a branch without commits of its own ends in the previous release's pull request
        rng.container = find_container(assoc.get(rng.tag_sha, []), rng.tag_sha, flow.production)
    rng.previous_container = find_container(assoc.get(rng.previous_sha, []), rng.previous_sha, flow.production)
    if rng.container and rng.container.get("headRefOid"):
        rng.head = str(rng.container["headRefOid"])
    starts: list[tuple[str, str]] = [("previous tag", rng.previous_sha)]
    if rng.previous_container and rng.previous_container.get("headRefOid"):
        starts.append(("previous release PR's branch tip", str(rng.previous_container["headRefOid"])))
    tried = []
    for reason, start in starts:
        page = compare_page(gh, repo, start, rng.head, 1)
        tried.append((int(page.get("ahead_by") or 0), reason, start, page))
    ahead, reason, base, first = min(tried, key=lambda t: t[0])
    rng.base = base
    rng.base_reason = f"gitflow: {reason} (the smaller of {len(tried)} comparisons, {ahead} commits)"
    rng.candidates = [{"start": r, "sha": s, "ahead_by": a} for a, r, s, _ in tried]
    return rng, compare_all(gh, repo, base, rng.head, first)


# --------------------------------------------------------------------------------------------
# Items: exclusions, signals, quality.
# --------------------------------------------------------------------------------------------

COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
# A pull-request description sealed by the pr-scribe skill carries its facts in hidden tags: a JSON block it
# computed and sections named by tag, not heading. Read tolerantly and read-only; anything else is plain text.
PRS_DATA_RE = re.compile(r"<!-- prs:data\s*\n(.*?)\n-->", re.DOTALL)
PRS_SECTION_RE = re.compile(r"<!-- prs:section (\w+) -->\n?(.*?)<!-- /prs:section \1 -->", re.DOTALL)
PRS_HEADING_RE = re.compile(r"\A## [^\n]*\n+")
PRS_AUTO_RE = re.compile(r"(?m)^<!-- /?prs:auto [\w-]+ -->\n?")
LINK_ONLY_RE = re.compile(r"^\s*(?:[-*]\s*)?(?:!?\[[^\]]*\]\([^)]*\)|<?https?://\S+>?)\s*$")
CHECKBOX_RE = re.compile(r"^\s*[-*]\s*\[[ xX]\]")
WORD_RE = re.compile(r"[A-Za-z0-9][\w'`.-]*")


def informative_words(text: str | None) -> int:
    """Words left once a PR template's scaffolding is gone: comments, headings, checkboxes, bare links."""
    if not text:
        return 0
    kept = []
    for line in COMMENT_RE.sub("", text).splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or set(stripped) <= set("-=*_|: "):
            continue
        if CHECKBOX_RE.match(line) or LINK_ONLY_RE.match(line):
            continue
        kept.append(stripped)
    return len(WORD_RE.findall(" ".join(kept)))


def grade(words: int) -> str:
    if words >= RICH_MIN_WORDS:
        return "rich"
    if words >= ADEQUATE_MIN_WORDS:
        return "adequate"
    if words >= THIN_MIN_WORDS:
        return "thin"
    return "empty"


def _match_any(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatch(path, p) for p in patterns)


def signals_for(
    *, title: str, texts: Sequence[str], labels: Iterable[str], files: Sequence[str], surface: Sequence[str]
) -> dict[str, Any]:
    joined = "\n".join(t for t in texts if t)
    lower_labels = {lbl.lower() for lbl in labels}
    checks = (
        ("label", bool(lower_labels & BREAKING_LABELS)),
        ("title `!:`", bool(BREAKING_TITLE_RE.match(title))),
        ("text", bool(BREAKING_TEXT_RE.search(joined))),
    )
    security = sorted(set(SECURITY_RE.findall(title + "\n" + joined)))
    if not security and "security" in lower_labels:
        security = ["label"]
    return {
        "breaking": [reason for reason, hit in checks if hit],
        "surface": [f for f in files if _match_any(f, surface)],
        "deprecation": bool(DEPRECATION_RE.search(title + "\n" + joined)),
        "security": security,
        "docs": [f for f in files if _match_any(f, DOC_PATTERNS) and not _match_any(f, DOC_IGNORE)],
    }


def read_prs(body: str) -> dict[str, Any] | None:
    """What a sealed pr-scribe description declares: impact, breaking changes with migrations, required and
    recommended actions, what was not run, and the summary prose. None for any other description."""
    if "<!-- prs:v1 -->" not in body:
        return None
    block = PRS_DATA_RE.search(body)
    try:
        data = json.loads(block.group(1)) if block else None
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    sections = {
        m.group(1): PRS_AUTO_RE.sub("", PRS_HEADING_RE.sub("", m.group(2).strip(), count=1)).strip()
        for m in PRS_SECTION_RE.finditer(body)
    }
    actions = data.get("actions") or {}
    return {
        "impact": str(data.get("impact") or "unknown"),
        "summary": sections.get("summary", ""),
        "breaking": [b for b in data.get("breaking") or [] if isinstance(b, dict)],
        "required": [str(a) for a in actions.get("required") or []],
        "recommended": [str(a) for a in actions.get("recommended") or []],
        "not_run": [str(a) for a in (data.get("verification") or {}).get("not_ran") or []],
        "shipped": sorted(
            {r["kind"] for r in (data.get("changes") or {}).get("rows") or [] if r.get("scope") == "shipped"}
        ),
        "rollup": [int(n) for n in data.get("rollup") or []],
        "synthetic": bool(data.get("synthetic")),
        "type": next((t[6:].strip() for t in data.get("trailers") or [] if str(t).startswith("Type: ")), ""),
    }


RANK_TRAILER_RE = re.compile(r"(?m)^(Impact|Shipped|Dev|Type): +(\S.*?) *$")


BACK_MERGE_RE = re.compile(r"(?m)^Back-merge: \S")
"""The trailer pr-scribe leaves on a back merge, read where no pull request says which branch it was."""


def message_trailers(text: str) -> dict[str, str]:
    """The trailers that rank a change: `Impact:`, `Shipped:` and `Dev:` as pr-scribe computes them for a squash
    commit, and `Type:`, which an author may add to say what kind of change it is."""
    return {m.group(1).lower(): m.group(2) for m in RANK_TRAILER_RE.finditer(text)}


def _split_message(message: str) -> tuple[str, str]:
    head, _, body = message.partition("\n")
    return head.strip(), body.strip()


def _trim(text: str | None, limit: int = MAX_BODY_CHARS) -> str:
    text = COMMENT_RE.sub("", text or "").strip()
    return text if len(text) <= limit else text[:limit].rstrip() + " …[truncated]"


def _trim_patch(patch: str | None) -> str:
    lines = (patch or "").splitlines()
    if len(lines) <= MAX_PATCH_LINES:
        return "\n".join(lines)
    return "\n".join(lines[:MAX_PATCH_LINES]) + f"\n… [{len(lines) - MAX_PATCH_LINES} more lines]"


@dataclass
class Rules:
    """The repository's exclusion and surface settings, read once."""

    surface: tuple[str, ...]
    labels: frozenset[str]
    title_prefixes: tuple[str, ...]
    head_patterns: tuple[str, ...]
    internal_paths: tuple[str, ...]
    dependency_authors: frozenset[str]

    @classmethod
    def from_config(cls, config: RepoConfig) -> Rules:
        return cls(
            surface=config.surface,
            labels=frozenset(lbl.lower() for lbl in config.exclude("labels")),
            title_prefixes=config.exclude("title_prefixes"),
            head_patterns=config.exclude("head_patterns"),
            internal_paths=config.exclude("internal_paths"),
            dependency_authors=frozenset(a.lower().removesuffix("[bot]") for a in config.exclude("dependency_authors")),
        )

    def internal_only(self, files: Sequence[str]) -> bool:
        return bool(files) and all(_match_any(f, self.internal_paths) for f in files)

    def pr_exclusion(self, title: str, head: str, labels: Sequence[str]) -> str | None:
        if _match_any(head, self.head_patterns):
            return f"back-merge branch {head!r}"
        hit = sorted({lbl for lbl in labels if lbl.lower() in self.labels})
        if hit:
            return f"label {', '.join(hit)}"
        return self._prefix(title)

    def commit_exclusion(self, message: str, parents: int, pr: dict[str, Any] | None, own: bool) -> str | None:
        """`pr` is the pull request a commit came through and `own` says whether it is that one's merge commit.
        A back merge brings home what a release already listed, so none of its commits is a change of the next."""
        headline, body = _split_message(message)
        head = str((pr or {}).get("headRefName") or "")
        if head and _match_any(head, self.head_patterns):
            return f"back-merge branch {head!r}"
        if BACK_MERGE_RE.search(body):
            return "back merge"
        if parents > 1 and not own:
            return "merge commit"
        if BUMP_RE.match(headline):
            return "version bump"
        return self._prefix(headline)

    def _prefix(self, title: str) -> str | None:
        hit = next((p for p in self.title_prefixes if title.startswith(p)), None)
        return f"title prefix {hit!r}" if hit else None

    @staticmethod
    def is_listed(title: str, reason: str) -> bool:
        """An excluded change is still listed, undescribed, under Internal. What only moves commits or versions
        about is not a change, and a label that asks to be left out of the changelog is obeyed."""
        if reason == "touches only internal paths":
            return True
        if reason.startswith("label "):
            return "internal" in reason.lower() or "no-release-note" in reason.lower()
        return reason.startswith("title prefix") and not BUMP_RE.match(title)

    def is_dependency_bot(self, login: str) -> bool:
        return login.lower().removesuffix("[bot]") in self.dependency_authors


def _nodes(conn: dict[str, Any] | None) -> list[dict[str, Any]]:
    return list((conn or {}).get("nodes") or [])


def make_pr_item(pr: dict[str, Any], range_commits: list[dict[str, Any]], rules: Rules) -> dict[str, Any]:
    title = str(pr.get("title") or "")
    labels = [str(n["name"]) for n in _nodes(pr.get("labels"))]
    files = [str(n["path"]) for n in _nodes(pr.get("files"))]
    pr_commits = [
        {"oid": n["commit"]["oid"], "headline": n["commit"]["messageHeadline"], "body": n["commit"]["messageBody"]}
        for n in _nodes(pr.get("commits"))
    ]
    squashed = len(range_commits) == 1 and _merge_oid(pr) == str(range_commits[0]["sha"])
    squash_body = _split_message(str(range_commits[0]["commit"]["message"]))[1] if squashed else ""
    body = str(pr.get("body") or "")
    body_words = informative_words(body)
    commit_words = informative_words(squash_body) if squashed else sum(informative_words(c["body"]) for c in pr_commits)
    issues = [
        {"number": n["number"], "title": n["title"], "url": n["url"]} for n in _nodes(pr.get("closingIssuesReferences"))
    ]
    return {
        "kind": "pr",
        "number": int(pr["number"]),
        "url": pr.get("url"),
        "title": title,
        "author": str((pr.get("author") or {}).get("login") or "ghost"),
        "login": str((pr.get("author") or {}).get("login") or ""),
        "labels": labels,
        "base": pr.get("baseRefName"),
        "head": str(pr.get("headRefName") or ""),
        "merged_at": pr.get("mergedAt"),
        "merge": "squash" if squashed else "merge-or-rebase",
        "body": _trim(body),
        "declared": read_prs(body),
        "trailers": message_trailers(squash_body if squashed else body),
        "squash_message_body": _trim(squash_body, 1200),
        "commits": [] if squashed else pr_commits,
        "commits_total": (pr.get("commits") or {}).get("totalCount", len(pr_commits)),
        "files": files,
        "files_total": (pr.get("files") or {}).get("totalCount", len(files)),
        "issues": issues,
        "signals": signals_for(
            title=title,
            texts=[body, squash_body, *(c["body"] for c in pr_commits)],
            labels=labels,
            files=files,
            surface=rules.surface,
        ),
        "quality": {
            "description_words": body_words,
            "description": grade(body_words),
            "commit_words": commit_words,
            "commits": grade(commit_words),
            "overall": grade(body_words + commit_words),
        },
    }


def make_commit_item(
    repo: Repo, c: dict[str, Any], pr_number: int | None, detail: dict[str, Any], rules: Rules
) -> dict[str, Any]:
    sha = str(c["sha"])
    headline, body = _split_message(str(c["commit"]["message"]))
    files_raw = list(detail.get("files") or [])
    files = [str(f["filename"]) for f in files_raw]
    words = informative_words(body)
    author = (c.get("author") or {}).get("login") or (c["commit"].get("author") or {}).get("name") or "unknown"
    return {
        "kind": "commit",
        "sha": sha,
        "url": repo.link(f"commit/{sha}"),
        "title": headline,
        "author": str(author),
        "login": str((c.get("author") or {}).get("login") or ""),
        "trailers": message_trailers(body),
        "pr": pr_number,
        "body": _trim(body),
        "files": files,
        "signals": signals_for(title=headline, texts=[body], labels=(), files=files, surface=rules.surface),
        "quality": {"commit_words": words, "commits": grade(words), "overall": grade(words)},
        "_files_raw": files_raw,
    }


def _item_ref(item: dict[str, Any]) -> str:
    return f"#{item['number']}" if item["kind"] == "pr" else str(item["sha"])[:7]


def _ref(item: dict[str, Any]) -> dict[str, Any]:
    return {"ref": _item_ref(item), "url": item["url"], "title": item["title"]}


def _excluded(item: dict[str, Any], reason: str) -> dict[str, Any]:
    return {**_ref(item), "login": item["login"], "reason": reason, "listed": Rules.is_listed(item["title"], reason)}


@dataclass
class Collected:
    items: list[dict[str, Any]] = field(default_factory=list)
    excluded: list[dict[str, Any]] = field(default_factory=list)
    dependencies: list[dict[str, Any]] = field(default_factory=list)


def map_commits(
    assoc: dict[str, list[dict[str, Any]]], commits: list[dict[str, Any]], containers: set[int], flow: Flow
) -> tuple[dict[int, list[dict[str, Any]]], list[dict[str, Any]]]:
    by_pr: dict[int, list[dict[str, Any]]] = {}
    unmapped: list[dict[str, Any]] = []
    for c in commits:
        nodes = [n for n in assoc.get(str(c["sha"]), []) if int(n["number"]) not in containers]
        chosen = choose_pr(nodes, str(c["sha"]), flow.production, flow.name)
        if chosen:
            by_pr.setdefault(int(chosen["number"]), []).append(c)
        else:
            unmapped.append(c)
    return by_pr, unmapped


def _add_pr_items(
    out: Collected, details: dict[int, dict[str, Any]], by_pr: dict[int, list[dict[str, Any]]], rules: Rules
) -> list[dict[str, Any]]:
    """PR items in merge order; returns commits whose PR could not be read, to be treated as direct."""
    orphans: list[dict[str, Any]] = []
    for number in sorted(by_pr, key=lambda n: str((details.get(n) or {}).get("mergedAt") or "")):
        pr = details.get(number)
        if pr is None:
            orphans += by_pr[number]
            continue
        item = make_pr_item(pr, by_pr[number], rules)
        reason = rules.pr_exclusion(item["title"], item["head"], item["labels"])
        if reason:
            out.excluded.append(_excluded(item, reason))
        elif rules.is_dependency_bot(item["author"]):
            out.dependencies.append({**_ref(item), "author": item["author"], "login": item["login"]})
        elif item["files_total"] == len(item["files"]) and rules.internal_only(item["files"]):
            out.excluded.append(_excluded(item, "touches only internal paths"))
        else:
            out.items.append(item)
    return orphans


def _add_commit_items(
    gh: Gh, repo: Repo, out: Collected, candidates: list[tuple[dict[str, Any], dict[str, Any] | None]], rules: Rules
) -> None:
    detailed = 0
    for c, node in candidates:
        pr_number = int(node["number"]) if node else None
        own = node is not None and _merge_oid(node) == str(c["sha"])
        reason = rules.commit_exclusion(str(c["commit"]["message"]), len(c.get("parents") or []), node, own)
        if reason:
            out.excluded.append(_excluded(make_commit_item(repo, c, pr_number, {}, rules), reason))
            continue
        detail: dict[str, Any] = {}
        if detailed < MAX_DIRECT_COMMIT_DETAILS:
            detail = gh.api(repo.host, f"repos/{repo.slug}/commits/{c['sha']}") or {}
            detailed += 1
        item = make_commit_item(repo, c, pr_number, detail, rules)
        if rules.internal_only(item["files"]):
            out.excluded.append(_excluded(item, "touches only internal paths"))
        else:
            out.items.append(item)


def surface_patches(gh: Gh, repo: Repo, item: dict[str, Any], surface: Sequence[str]) -> dict[str, str]:
    files: list[dict[str, Any]] = list(item.get("_files_raw") or [])
    if item["kind"] == "pr":
        for page in range(1, 4):
            batch = gh.api(repo.host, f"repos/{repo.slug}/pulls/{item['number']}/files?per_page=100&page={page}") or []
            files += batch
            if len(batch) < 100:
                break
    return {
        str(f["filename"]): _trim_patch(f.get("patch"))
        for f in files
        if f.get("patch") and _match_any(str(f.get("filename", "")), surface)
    }


def build_items(
    gh: Gh,
    repo: Repo,
    flow: Flow,
    config: RepoConfig,
    rng: Range,
    commits: list[dict[str, Any]],
    source: str,
    pulls: Repo | None = None,
) -> dict[str, Any]:
    """`pulls` is the repository the pull requests are read from, when a copy of the history has none of its own."""
    rules = Rules.from_config(config)
    pulls = pulls or repo
    assoc = associated_prs(gh, pulls, [str(c["sha"]) for c in commits]) if commits else {}
    containers = rng.container_numbers if pulls == repo else set[int]()  # the release PR's number is the copy's own
    by_pr, unmapped = map_commits(assoc, commits, containers, flow)
    mapped_share = (len(commits) - len(unmapped)) / len(commits) if commits else 0.0
    effective = source if source != "auto" else ("prs" if mapped_share >= 0.5 else "commits")
    out = Collected()
    candidates: list[tuple[dict[str, Any], dict[str, Any] | None]]
    if effective == "prs":
        details = pr_details(gh, pulls, sorted(by_pr)) if by_pr else {}
        orphans = _add_pr_items(out, details, by_pr, rules)
        candidates = [(c, None) for c in unmapped + orphans]
    else:
        nodes = {int(n["number"]): n for found in assoc.values() for n in found}
        pr_of = {str(c["sha"]): nodes[n] for n, cs in by_pr.items() for c in cs}
        candidates = [(c, pr_of.get(str(c["sha"]))) for c in commits]
    _add_commit_items(gh, repo, out, candidates, rules)
    for item in [i for i in out.items if i["signals"]["surface"]][:MAX_SURFACE_ITEMS]:
        item["surface_patches"] = surface_patches(gh, pulls, item, rules.surface)
    for item in out.items:
        item.pop("_files_raw", None)
    return {
        "source": effective,
        "mapped_share": round(mapped_share, 2),
        "items": out.items,
        "excluded": out.excluded,
        "dependencies": out.dependencies,
    }


def quality_report(items: list[dict[str, Any]], commits: list[dict[str, Any]]) -> dict[str, Any]:
    overall = dict.fromkeys(GRADES, 0)
    descriptions = dict.fromkeys(GRADES, 0)
    messages = dict.fromkeys(GRADES, 0)
    for item in items:
        overall[item["quality"]["overall"]] += 1
        if item["kind"] == "pr":
            descriptions[item["quality"]["description"]] += 1
    for c in commits:
        messages[grade(informative_words(_split_message(str(c["commit"]["message"]))[1]))] += 1
    share = (overall["empty"] + overall["thin"]) / len(items) if items else 0.0
    level = "low" if share >= LOW_SIGNAL_SHARE else "mixed" if share >= MIXED_SIGNAL_SHARE else "ok"
    weakest = sorted(
        (i for i in items if i["quality"]["overall"] in ("empty", "thin")),
        key=lambda i: (i["quality"]["overall"] != "empty", _item_ref(i)),
    )
    return {
        "items": overall,
        "pr_descriptions": descriptions,
        "commit_messages": messages,
        "thin_share": round(share, 2),
        "level": level,
        "weakest": [_ref(i) for i in weakest],
    }


# --------------------------------------------------------------------------------------------
# The changelog: every change on one line, by type and then by importance. Computed, never typed.
# --------------------------------------------------------------------------------------------

CHANGE_TYPES: dict[str, str] = {
    "breaking": "Breaking",
    "feature": "Features",
    "fix": "Fixes",
    "performance": "Performance",
    "other": "Other changes",
    "documentation": "Documentation",
    "dependency": "Dependencies",
    "internal": "Internal",
}
"""In the order they are shown, which is also the order a release too long for the host is shortened from the end."""

IMPACT_ORDER = ("major", "minor", "patch", "none")

TYPE_WORDS: dict[str, str] = {
    **dict.fromkeys(("breaking", "major"), "breaking"),
    **dict.fromkeys(("feature", "features", "feat", "enhancement", "minor"), "feature"),
    **dict.fromkeys(("fix", "fixes", "bug", "bugfix", "security", "hotfix", "revert"), "fix"),
    **dict.fromkeys(("performance", "perf"), "performance"),
    **dict.fromkeys(("documentation", "docs", "doc"), "documentation"),
    **dict.fromkeys(("dependency", "dependencies", "deps"), "dependency"),
    **dict.fromkeys(("internal", "ci", "test", "tests", "build", "chore", "refactor", "style"), "internal"),
    "other": "other",
}
"""How a `Type:` trailer, a conventional title prefix or a label spells each type."""

CONVENTIONAL_RE = re.compile(r"^(\w+)(?:\([^)]*\))?!?:\s")
AREA_RE = re.compile(r"^[\w./ -]{1,40}:\s+")
TITLE_VERBS = (
    (
        "fix",
        re.compile(
            r"^(fix(es|ed)?|correct(s|ed)?|repair(s|ed)?|stop(s|ped)?|prevent(s|ed)?|avoid(s|ed)?)\b", re.IGNORECASE
        ),
    ),
    ("performance", re.compile(r"^(speed(s)? up|optimi[sz]e[sd]?)\b|\bfaster\b", re.IGNORECASE)),
    ("documentation", re.compile(r"^(document(s|ed)?|docs(?!\.\w))\b", re.IGNORECASE)),
    ("feature", re.compile(r"^(add(s|ed)?|support(s|ed)?|allow(s|ed)?|introduce[sd]?|new)\b", re.IGNORECASE)),
)


def _reads_as_breaking(signals: list[str], impact: str | None) -> bool:
    """Words in a commit ("Action required: redeploy") are contradicted by an `Impact:` below major beside
    them; a label or a `!:` title is not."""
    if signals == ["text"] and impact in ("none", "patch", "minor"):
        return False
    return bool(signals) or impact == "major"


def change_type(item: dict[str, Any]) -> str:
    """What kind of change this is: what somebody said (a declared break, a `Type:` trailer, a breaking signal
    nobody contradicted, a conventional title, a label), then what it reaches, then its title's verb, then its
    impact. `other` when nothing says."""
    declared = item.get("declared") or {}
    trailers = item.get("trailers") or {}
    typed = TYPE_WORDS.get((declared.get("type") or trailers.get("type") or "").lower())
    if declared.get("breaking") or typed == "breaking":
        return "breaking"
    if typed:
        return typed
    if not declared and _reads_as_breaking(item["signals"]["breaking"], trailers.get("impact")):
        return "breaking"
    conventional = CONVENTIONAL_RE.match(item["title"])
    for word in (conventional.group(1) if conventional else "", *item.get("labels", ())):
        if (kind := TYPE_WORDS.get(word.lower())) and kind != "breaking":
            return kind
    reach = _reach(item)
    if reach is not None:
        by_reach = {"": "internal", "docs": "documentation", "deps": "dependency"}
        if (kind := by_reach.get(",".join(reach))) is not None:
            return kind
    elif (files := item.get("files")) and set(files) == set(item["signals"].get("docs") or ()):
        return "documentation"
    title = AREA_RE.sub("", item["title"])
    # A change that reaches code is not documentation because its title says so.
    verbs = (v for v in TITLE_VERBS if v[0] != "documentation" or "code" not in (reach or ()))
    if verb := next((kind for kind, pattern in verbs if pattern.search(title)), None):
        return verb
    return "feature" if _impact(item) in ("major", "minor") else "other"


def _impact(item: dict[str, Any]) -> str:
    said = (item.get("declared") or {}).get("impact") or (item.get("trailers") or {}).get("impact") or ""
    return said if said in IMPACT_ORDER else ""


def _reach(item: dict[str, Any]) -> list[str] | None:
    """The kinds of file that reach a user, an empty list for development only, None when nobody said."""
    if declared := item.get("declared"):
        return list(declared["shipped"])
    trailers = item.get("trailers") or {}
    if "shipped" in trailers:
        return sorted(p.strip() for p in trailers["shipped"].split(",") if p.strip())
    return [] if "dev" in trailers else None


def changelog_rows(collected: dict[str, Any]) -> list[dict[str, Any]]:
    """Every change, most important first: by type, then impact, then what reaches users before what does not,
    then the order they were merged in."""
    rows = [
        {
            **_ref(i),
            "type": change_type(i),
            "impact": _impact(i),
            "reach": _reach(i),
            "login": i.get("login") or "",
        }
        for i in collected["items"]
    ]
    rows += [
        {**{k: d[k] for k in ("ref", "url", "title")}, "type": "dependency", "impact": "", "reach": None}
        | {"login": d.get("login") or ""}
        for d in collected["dependencies"]
    ]
    rows += [
        {**{k: e[k] for k in ("ref", "url", "title")}, "type": "internal", "impact": "", "reach": []}
        | {"login": e.get("login") or ""}
        for e in collected["excluded"]
        if e.get("listed")
    ]
    kinds, impacts = list(CHANGE_TYPES), [*IMPACT_ORDER, ""]
    return sorted(rows, key=lambda r: (kinds.index(r["type"]), impacts.index(r["impact"]), r["reach"] == []))


def _plain(title: str) -> str:
    """A title as text: markup in it must not open a tag or a comment on the release page."""
    parts = re.split(r"(`[^`]*`)", title)
    return "".join(p if p.startswith("`") else p.replace("<", "&lt;") for p in parts)


def changelog_line(row: dict[str, Any], at: str = "@") -> str:
    """One change. `at` is empty in a proposal: `@login` in a comment sends that person a notification, and a
    release page is where being named belongs."""
    who = f", {at}{row['login'].removesuffix('[bot]')}" if row["login"] else ""
    line = f"- {_plain(row['title'])} ([{row['ref']}]({row['url']}){who})"
    if row["type"] == "internal":
        return line  # listed, never described
    reach = row["reach"]
    impact = "" if row["impact"] == "none" else row["impact"]
    facts = [impact, ", ".join(reach) if reach else "development only" if reach == [] else ""]
    said = "; ".join(f for f in facts if f)
    return f"{line}: {said}" if said else line


def render_changes(collected: dict[str, Any], rows: list[dict[str, Any]], omitted: int = 0) -> str:
    """The computed layer a reader sees: the changelog, what the release publishes, and the compare link."""
    out = ["## All changes", ""]
    at = "" if collected["range"].get("branch") else "@"
    for kind, heading in CHANGE_TYPES.items():
        if group := [changelog_line(r, at) for r in rows if r["type"] == kind]:
            out += [f"### {heading}", "", *group, ""]
    if omitted:
        noun = "change is" if omitted == 1 else "changes are"
        out += [f"The {omitted} least important {noun} left out here to fit the page; the link below has them.", ""]
    if collected["artifacts"]:
        out += ["## Artifacts", ""]
        out += [
            f"- {a.get('kind')}: {a.get('name') or collected['repo']['name']}"
            + (f", {a['destination']}" if a.get("destination") else "")
            for a in collected["artifacts"]
        ]
        out.append("")
    rng = collected["range"]
    end = rng["head"] if rng.get("branch") else rng["tag"]  # a release branch is deleted once it is merged
    if rng["delta"] == "initial":
        out.append(f"**Full Changelog**: [every commit]({collected['repo']['url']}/commits/{end})")
    else:
        out.append(f"**Full Changelog**: [{rng['previous']}...{rng['tag']}]({collected['compare_url']})")
    return "\n".join(out)


NOTES_AUTO_RE = re.compile(r"<!-- herald:auto changes -->\n.*?\n<!-- /herald:auto changes -->", re.DOTALL)
NOTES_DATA_RE = re.compile(r"<!-- herald:data\n(.*?)\n-->", re.DOTALL)
COMMENT_LIMIT = 65_000
"""GitHub refuses a comment over 65,536 characters; a little is kept back for how the host counts some of them."""
RELEASE_LIMIT = 124_000
"""The same for a release body, whose limit is 125,000."""


def notes_data(text: str) -> dict[str, Any]:
    """What a notes file or a published release says about itself, for an agent that will not parse prose."""
    found = NOTES_DATA_RE.search(text)
    try:
        data = json.loads(found.group(1)) if found else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _data_block(collected: dict[str, Any], rows: list[dict[str, Any]], omitted: int, dropped: Iterable[str]) -> str:
    rng = collected["range"]
    data = {
        "schema": 1,
        "tag": rng["tag"],
        "previous": rng["previous"],
        "head": rng["head"],
        "delta": rng["delta"],
        "repo": collected["repo"]["url"],
        "changes": [{k: r[k] for k in ("ref", "url", "type", "impact", "reach", "login", "title")} for r in rows],
        **({"omitted": omitted} if omitted else {}),
        **({"dropped": sorted(dropped)} if dropped else {}),
        **({"proposal": proposal} if (proposal := collected.get("proposal")) else {}),
    }
    lines = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("--", "\\u002d\\u002d")
    return f"<!-- herald:data\n{lines.replace('<', chr(92) + 'u003c')}\n-->"


def seal_notes(
    text: str, collected: dict[str, Any], dropped: Iterable[str] = (), *, limit: int | None = None, extra: int = 0
) -> str:
    """The notes with their computed layer derived again and the words left alone. Over `limit` characters
    (`extra` more are added around it), whole lines go from the least important end and the page says how many."""
    rows = changelog_rows(collected)
    dropped = {_bare(d) for d in dropped if d.strip()}

    def build(kept: int) -> str:
        omitted = len(rows) - kept
        block = "\n".join(
            (
                "<!-- herald:auto changes -->",
                render_changes(collected, rows[:kept], omitted),
                "<!-- /herald:auto changes -->",
            )
        )
        out = NOTES_AUTO_RE.sub(lambda _: block, text, count=1) if NOTES_AUTO_RE.search(text) else ""
        out = out or f"{NOTES_DATA_RE.sub('', text).rstrip()}\n\n{block}"
        data = _data_block(collected, rows[:kept], omitted, dropped)
        if NOTES_DATA_RE.search(out):
            return NOTES_DATA_RE.sub(lambda _: data, out, count=1).rstrip() + "\n"
        return f"{out.rstrip()}\n\n{data}\n"

    kept = len(rows)
    if limit is not None and len(build(kept)) + extra > limit:
        low, high = 0, kept
        while low < high:
            middle = (low + high + 1) // 2
            low, high = (middle, high) if len(build(middle)) + extra <= limit else (low, middle - 1)
        kept = low
        if len(build(kept)) + extra > limit:
            raise HeraldError(f"the words alone are over the {limit} characters the host allows; shorten them")
    return build(kept)


def notes_words(text: str) -> str:
    """The author's layer: the notes without what code writes, and without what is inside a code fence, where a
    `#` starts a comment and not a section."""
    return FENCE_RE.sub("(code)", COMMENT_RE.sub("", NOTES_DATA_RE.sub("", NOTES_AUTO_RE.sub("", text))))


def _bare(ref: str) -> str:
    return ref.strip().lstrip("#").lower()


def asks_users_to_act(item: dict[str, Any]) -> str:
    """Why a change belongs under Action required, by its author's own declaration; empty when it does not."""
    declared = item.get("declared") or {}
    if declared.get("breaking"):
        return "declares a breaking change"
    return "asks users to act" if declared.get("required") else ""


def _overview_hint(delta: str) -> str:
    if delta == "initial":
        return "what this is and what a user can do with it, in one short paragraph"
    size = {"major": "one short paragraph of themes", "minor": "one to three sentences"}.get(
        delta.split("-", maxsplit=1)[0]
    )
    return f"what users get, in their terms: {size or 'one line at most'}"


def draft_words(collected: dict[str, Any]) -> str:
    """A new draft's first layer: what the authors declared is filled in, and the rest is asked for."""
    delta = str(collected["range"]["delta"])
    acting = [] if delta == "initial" else [i for i in collected["items"] if asks_users_to_act(i)]
    if delta == "initial":
        verdict = "This is the first release, so there is nothing to upgrade from."
    elif acting:
        one = len(acting) == 1
        verdict = f"{len(acting)} change{'' if one else 's'} require{'s' if one else ''} action, see below."
    else:
        verdict = "No action is required to upgrade."
    out = [f"<TODO: {_overview_hint(delta)}> {verdict}", ""]
    if acting:
        out += ["## ⚠ Action required", ""]
        for item in acting:
            link = f"([{_item_ref(item)}]({item['url']}))"
            out += [f"**{b['what']}** {link} {b['migration']}\n" for b in item["declared"]["breaking"]]
            out += [f"- {action} {link}" for action in item["declared"]["required"]] + [""]
    types = {change_type(i) for i in collected["items"]}
    if not delta.startswith("patch"):
        out += ["## Highlights", "", "<TODO: one to three, each under its own `###` with usage a reader can copy>", ""]
    if types & {"feature", "breaking"}:
        out += ["## Try it", "", "- <TODO: per user-facing change, one line on how to see it working>", ""]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))


# --------------------------------------------------------------------------------------------
# Rendering: the digest the agent reads, and the summary the user sees.
# --------------------------------------------------------------------------------------------


def _quote(text: str, prefix: str = "> ") -> list[str]:
    return [f"{prefix}{line}" for line in text.splitlines()]


def _digest_flags(sig: dict[str, Any]) -> list[str]:
    pairs = (
        ("BREAKING?", sig["breaking"]),
        ("surface", sig["surface"]),
        ("deprecation", sig["deprecation"]),
        ("security", sig["security"]),
        ("docs", sig["docs"]),
    )
    return [name for name, on in pairs if on]


def _declared_lines(d: dict[str, Any], item: dict[str, Any]) -> list[str]:
    """A sealed description, compact: the prose and the declared facts, without the sections computed from the
    diff, the trailers, the squash copy or the patches, all of which restate what is already here."""
    out = [
        f"- declared by the author (pr-scribe): impact **{d['impact']}**"
        + (f"; reaches users through {', '.join(d['shipped'])}" if d["shipped"] else "; nothing shipped"),
        "",
        "Summary:",
        "",
        *_quote(d["summary"]),
        "",
    ]
    for label, key in (("Breaking", "breaking"), ("Required of users", "required"), ("Recommended", "recommended")):
        rows = d[key]
        if not rows:
            continue
        out += [f"{label}:", ""]
        for r in rows:
            out.append(f"- **{r['what']}** — {r['migration']}" if key == "breaking" else f"- {r}")
        out.append("")
    if d["not_run"]:
        out += ["Not verified by the author:", "", *(f"- {n}" for n in d["not_run"]), ""]
    if item["signals"]["breaking"] and not d["breaking"]:
        out += [
            "Disagreement: a signal reads this as breaking, but the author declared none. Ask before writing it up.",
            "",
        ]
    out.append(f"(full description and diff: {item['url']})")
    return out


def _digest_item(item: dict[str, Any]) -> list[str]:
    sig = item["signals"]
    meta = f"{item['kind']}, @{item['author']}, quality {item['quality']['overall']}"
    if item["kind"] == "pr":
        meta += f", {item['merge']}" + (f", labels: {', '.join(item['labels'])}" if item["labels"] else "")
    out = [f"### {_item_ref(item)} {item['title']}", "", f"- {meta}", f"- url: {item['url']}"]
    out.append(f"- listed under: {CHANGE_TYPES[change_type(item)]}")
    if flags := _digest_flags(sig):
        out.append(f"- signals: {', '.join(flags)}")
    details = (("breaking evidence", sig["breaking"]), ("surface files", sig["surface"]), ("docs files", sig["docs"]))
    out += [f"- {label}: {', '.join(values)}" for label, values in details if values]
    out += [f"- closes #{i['number']}: {i['title']}" for i in item.get("issues") or []]
    if declared := item.get("declared"):
        return [*out, *_declared_lines(declared, item), ""]
    if item.get("body"):
        out += ["", "Description:", "", *_quote(item["body"]), ""]
    if item.get("squash_message_body"):
        out += ["Squash commit message body:", "", *_quote(item["squash_message_body"]), ""]
    if item.get("commits"):
        out += [f"Commits ({item.get('commits_total', len(item['commits']))}):", ""]
        for c in item["commits"]:
            out += [f"- {c['headline']}", *_quote((c.get("body") or "").strip(), "  > ")[:12]]
        out.append("")
    for path, patch in (item.get("surface_patches") or {}).items():
        out += [f"Diff of {path}:", "", "```diff", patch, "```", ""]
    return [*out, ""]


def _digest_tail(collected: dict[str, Any]) -> list[str]:
    deps = [f"- {d['ref']} {d['title']} ({d['url']})" for d in collected["dependencies"]]
    excluded = [f"- {e['ref']} {e['title']} — {e['reason']}" for e in collected["excluded"]]
    artifacts = [
        f"- {a.get('kind')}: {a.get('name', '')} → {a.get('destination') or 'unknown'}" for a in collected["artifacts"]
    ]
    out: list[str] = []
    for title, lines in (
        ("Dependency PRs (listed under Dependencies)", deps),
        ("Excluded (tell the user)", excluded),
        ("Artifacts (from the confirmed setup)", artifacts),
    ):
        if lines:
            out += [f"## {title}", "", *lines, ""]
    return out


def render_digest(collected: dict[str, Any]) -> str:
    rng = collected["range"]
    pre = ", pre-release" if rng["prerelease"] else ""
    out = [
        f"# Release digest: {collected['repo']['url']} {rng['tag']}",
        "",
        f"- range: {rng['previous']} → {rng['tag']} ({rng['delta']}{pre})" + _proposed_from(rng),
        f"- flow: {collected['flow']['name']} ({collected['flow']['evidence']}); {rng['base_reason']}",
        f"- source: {collected['source']} ({int(collected['mapped_share'] * 100)}% of commits map to a PR)",
        f"- compare: {collected['compare_url']}",
        f"- link base: {collected['repo']['url']}",
        *(
            [f"- docs links: {collected['repo']['url']}/blob/{rng['branch']}/…; publishing points them at the tag"]
            if rng.get("branch")
            else []
        ),
        *(
            f"- release PR: #{c['number']} {c.get('headRefName')} → {c.get('baseRefName')}"
            for c in rng.get("containers") or []
        ),
    ]
    declared = [(i["number"], i["declared"]["impact"]) for i in collected["items"] if i.get("declared")]
    if declared:
        order = ["none", "patch", "minor", "major"]
        top = max((imp for _, imp in declared), key=lambda s: order.index(s) if s in order else -1)
        who = ", ".join(f"#{n}" for n, imp in declared if imp == top)
        out += [
            f"- declared impact: **{top}** ({who}); the tag bump above is what the version numbers say, "
            "this is what the authors say"
        ]
    if ctx := collected.get("release_context"):
        out += ["", "## Release PR description (release-level context)", "", ctx]
    out += ["", "## Items", ""]
    for item in collected["items"]:
        out += _digest_item(item)
    return "\n".join(out + _digest_tail(collected))


def _proposed_from(rng: dict[str, Any]) -> str:
    return f", not tagged yet: read from {rng['branch']} at {rng['head'][:7]}" if rng.get("branch") else ""


def _counts(counts: dict[str, int]) -> str:
    return ", ".join(f"{k} {v}" for k, v in counts.items())


def _quality_lines(q: dict[str, Any]) -> list[str]:
    thin = int(q["thin_share"] * 100)
    if q["level"] == "low":
        return [
            f"WARNING:   low signal — {thin}% of kept items have thin or empty descriptions.",
            "           Tell the user before drafting; these are the ones to enrich first:",
            *(f"           {w['ref']} {w['title']} {w['url']}" for w in q["weakest"][:15]),
        ]
    if q["level"] == "mixed":
        return [f"note:      {thin}% of kept items are thin or empty; those entries rest on title and diff"]
    return []


def render_summary(collected: dict[str, Any]) -> str:
    rng = collected["range"]
    q = collected["quality"]
    pre = ", pre-release" if rng["prerelease"] else ""
    share = int(collected["mapped_share"] * 100)
    lines = [
        f"repo:      {collected['repo']['url']}",
        f"range:     {rng['previous']} → {rng['tag']} ({rng['delta']}{pre})" + _proposed_from(rng),
        f"flow:      {collected['flow']['name']} — {collected['flow']['evidence']}",
        f"base:      {rng['base_reason']}",
        f"commits:   {collected['commit_count']}, {share}% mapped to PRs; source {collected['source']}",
        f"items:     {len(collected['items'])} kept, {len(collected['excluded'])} excluded, "
        f"{len(collected['dependencies'])} dependency PRs",
        "quality:   items " + _counts(q["items"]),
        "           PR descriptions " + _counts(q["pr_descriptions"]),
        "           commit messages " + _counts(q["commit_messages"]),
    ]
    # In a first release every file is new, so "a surface file changed" is true of all of them and says nothing.
    first = rng["delta"] == "initial"
    flagged = [
        _item_ref(i) for i in collected["items"] if i["signals"]["breaking"] or (i["signals"]["surface"] and not first)
    ]
    if flagged:
        lines.append(f"review:    breaking or surface signals on {', '.join(flagged)}")
    lines += _quality_lines(q)
    if not collected["artifacts"]:
        lines.append("artifacts: none confirmed — run `setup` to propose them")
    if collected["config"].get("stale"):
        lines.append("setup:     the workflows changed since setup was confirmed — re-run `setup` and compare")
    lines += [
        f"digest:    {collected['paths']['digest']}",
        f"draft to:  {collected['paths']['draft']}",
        f"gh calls:  {collected['gh_calls']}",
    ]
    return "\n".join(lines)


EXPLAIN = f"""How quality is graded.

Each kept item's text — the PR description, plus its squash commit message or its own commits'
messages; a direct commit's body — has HTML comments, headings, checkbox lines and link-only lines
removed, and the remaining words are counted:

  empty     0 words
  thin      {THIN_MIN_WORDS}-{ADEQUATE_MIN_WORDS - 1} words
  adequate  {ADEQUATE_MIN_WORDS}-{RICH_MIN_WORDS - 1} words
  rich      {RICH_MIN_WORDS} or more words

When {int(LOW_SIGNAL_SHARE * 100)}% or more of the kept items are thin or empty, `collect` warns that there
is little to go on; from {int(MIXED_SIGNAL_SHARE * 100)}% it notes it. PR descriptions and commit messages are
also counted separately, so the user sees which of the two the repository actually relies on.

Signals are evidence, never verdicts: `BREAKING?` means a label, a `!:` title, or "BREAKING CHANGE" /
"action required" text was found; `surface` means a changed file matches the repo's surface globs
(diffs of those files are in the digest). Whether a change needs user action is decided by reading.
"""


# --------------------------------------------------------------------------------------------
# collect
# --------------------------------------------------------------------------------------------


def substitute(template: str, version: Version | None, tag: str) -> str:
    return template.replace("{tag}", tag).replace("{version}", version.bare if version else tag)


def _release_context(gh: Gh, repo: Repo, rng: Range) -> str:
    if not rng.container or _merge_oid(rng.container) != rng.tag_sha:
        return ""
    number = int(rng.container["number"])
    return _context_from(str((pr_details(gh, repo, [number]).get(number) or {}).get("body") or ""))


def _context_from(body: str) -> str:
    if declared := read_prs(body):
        # The release PR's own summary and the facts it declared; its items already carry their own.
        lines = ["Summary:", "", *_quote(declared["summary"].split("Pull requests in this release:")[0].strip()), ""]
        if declared["breaking"]:
            lines += ["Breaking:", "", *(f"- **{b['what']}** — {b['migration']}" for b in declared["breaking"]), ""]
        return "\n".join(lines).strip()
    return _trim(body)


def _range_dict(rng: Range) -> dict[str, Any]:
    keys = ("number", "headRefName", "baseRefName", "headRefOid")
    return {
        "tag": rng.tag,
        "previous": rng.previous,
        "tag_sha": rng.tag_sha,
        "previous_sha": rng.previous_sha,
        "base": rng.base,
        "head": rng.head,
        "base_reason": rng.base_reason,
        "delta": rng.delta,
        "prerelease": rng.prerelease,
        "containers": [{k: c.get(k) for k in keys} for c in (rng.container, rng.previous_container) if c],
        "candidates": rng.candidates,
        **(
            {"branch": rng.branch, "candidate": rng.candidate, "candidate_sha": rng.candidate_sha} if rng.branch else {}
        ),
    }


SQUASH_NUMBER_RE = re.compile(r"\(#(\d+)\)\s*$")


def leave_out_shipped(gh: Gh, repo: Repo, rng: Range, built: dict[str, Any]) -> None:
    """A change a hotfix brought into the previous release still lies in this range, by its first commit. The two
    commits share only the `(#N)` of their subjects. One page of the previous release's history is read: a hotfix
    is young."""
    if rng.delta == "initial":
        return
    path = f"repos/{repo.slug}/commits?sha={rng.previous_sha}&per_page=100&page=1"
    subjects = [_split_message(str(c["commit"]["message"]))[0] for c in gh.api(repo.host, path, missing_ok=True) or []]
    shipped = {int(m.group(1)) for x in subjects if (m := SQUASH_NUMBER_RE.search(x))}

    def number(item: dict[str, Any]) -> int | None:
        found = SQUASH_NUMBER_RE.search(item["title"])
        return item.get("number") or item.get("pr") or (int(found.group(1)) if found else None)

    again = [i for i in built["items"] if number(i) in shipped]
    built["items"] = [i for i in built["items"] if i not in again]
    built["excluded"] += [_excluded(i, f"already in {rng.previous}") for i in again]


def _setup_is_stale(gh: Gh, repo: Repo, config: RepoConfig) -> bool:
    """The workflows changed since the artifact answer was confirmed, so it may no longer be true."""
    recorded = config.data.get("workflow_digest")
    return bool(config.exists and recorded and recorded != _workflow_listing(gh, repo)[1])


COLLECTED_SCHEMA = 2


def write_draft(collected: dict[str, Any]) -> None:
    """A new draft with its words asked for, or the existing one with only its computed layer brought up to date."""
    draft = Path(collected["paths"]["draft"])
    text = draft.read_text(encoding="utf-8") if draft.is_file() else draft_words(collected)
    draft.parent.mkdir(parents=True, exist_ok=True)
    draft.write_text(seal_notes(text, collected, notes_data(text).get("dropped") or ()), encoding="utf-8", newline="\n")


def open_release_context(gh: Gh, repo: Repo, branch: str) -> str:
    """What the branch's open pull request says, as release-level context."""
    head = urllib.parse.quote(f"{repo.owner}:{branch}", safe="")
    found = gh.api(repo.host, f"repos/{repo.slug}/pulls?state=open&head={head}", missing_ok=True) or []
    return _context_from(str(found[0].get("body") or "")) if found else ""


def _as_dict(repo: Repo) -> dict[str, str]:
    return {"host": repo.host, "owner": repo.owner, "name": repo.name, "url": repo.url}


def proposed_tag(version: str, tags: Iterable[str]) -> str:
    """The tag a version will get: as written when it carries a prefix, else with the one this repository's own
    release tags use, `v` when it has none yet."""
    parsed = parse_version(version)
    if parsed is None:
        raise HeraldError(f"cannot read a version out of {version!r}")
    if parsed.prefix:
        return version
    prefixes = [v.prefix for t in tags if (v := parse_version(t))]
    return f"{max(set(prefixes), key=prefixes.count) if prefixes else 'v'}{version}"


def collect(
    gh: Gh,
    repo: Repo,
    tag: str,
    previous: str | None,
    source: str | None,
    *,
    branch: str = "",
    pulls_repo: str | None = None,
) -> dict[str, Any]:
    """`branch` collects for a release that has no tag yet, from the previous release to that pushed branch."""
    branch = branch.removeprefix("refs/heads/").removeprefix("origin/")
    config = load_config(repo)
    flow = detect_flow(gh, repo, config)
    if branch:
        tag = proposed_tag(tag, list_tags(gh, repo))
    pulls = resolve_repo(gh, pulls_repo) if pulls_repo else repo
    rng, commits = resolve_range(gh, repo, flow, tag, previous, branch)
    built = build_items(gh, repo, flow, config, rng, commits, source or config.source, pulls)
    leave_out_shipped(gh, repo, rng, built)
    version = parse_version(tag)
    cache = repo_cache_dir(repo)
    paths = {
        "json": str(cache / f"{_safe(tag)}.json"),
        "digest": str(cache / f"{_safe(tag)}.digest.md"),
        "draft": str(repo_state_dir(repo) / f"{_safe(tag)}.md"),
    }
    collected: dict[str, Any] = {
        "schema": COLLECTED_SCHEMA,
        "repo": _as_dict(repo),
        "pulls": _as_dict(pulls),
        "flow": flow.__dict__,
        "range": _range_dict(rng),
        "compare_url": repo.link(f"compare/{rng.previous}...{rng.head if branch else rng.tag}"),
        "commit_count": len(commits),
        "release_context": open_release_context(gh, repo, branch) if branch else _release_context(gh, repo, rng),
        **built,
        "quality": quality_report(built["items"], commits),
        "artifacts": [
            {**a, "destination": substitute(str(a.get("destination") or ""), version, tag) or None}
            for a in config.artifacts
        ],
        "config": {"path": str(config.path), "exists": config.exists, "stale": _setup_is_stale(gh, repo, config)},
        "paths": paths,
        "gh_calls": gh.calls,
    }
    if branch:
        # What a refresh needs to collect the same thing again, from the comment alone and on any machine.
        given = {"branch": branch, "previous": previous, "source": source, "pulls_repo": pulls_repo}
        collected["proposal"] = {k: v for k, v in given.items() if v}
    cache.mkdir(parents=True, exist_ok=True)
    Path(paths["json"]).write_text(json.dumps(collected, indent=2), encoding="utf-8", newline="\n")
    Path(paths["digest"]).write_text(render_digest(collected), encoding="utf-8", newline="\n")
    write_draft(collected)
    return collected


# --------------------------------------------------------------------------------------------
# check
# --------------------------------------------------------------------------------------------

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
MD_LINK_RE = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")
BARE_REF_RE = re.compile(r"(?<![\w/\[#&])#(\d+)\b")
FENCE_RE = re.compile(r"^```.*?^```", re.DOTALL | re.MULTILINE)
CODE_SPAN_RE = re.compile(r"`[^`\n]*`")
SECTION_ORDER = ("action required", "highlights", "try it", "all changes", "artifacts")
TODO_RE = re.compile(r"<TODO\b")
REVIEW_LINE_RE = re.compile(
    r"(?m)^\s*(?:[-*]\s+)?((?:Verified|Not-verified|Co-Authored-By|Rejected|Plan|Impact|Shipped|Dev): .*)$",
    re.IGNORECASE,
)
REVIEW_HEADINGS = ("verification", "review guide", "trailers", "what changed")
MAX_HIGHLIGHTS = 3
FORGE_PATH_RE = re.compile(
    r"^/(?P<owner>[^/]+)/(?P<repo>[^/]+)/(?P<kind>pull|issues|commit|compare|blob|tree)/(?P<rest>.+)$"
)


@dataclass
class Finding:
    level: str
    message: str


@dataclass
class Links:
    prs: set[int] = field(default_factory=set)
    shas: list[str] = field(default_factory=list)


def _check_links(prose: str, collected: dict[str, Any], findings: list[Finding]) -> Links:
    host = str(collected["repo"]["host"]).lower()
    slugs = {f"{r['owner']}/{r['name']}".lower() for r in (collected["repo"], collected.get("pulls") or {}) if r}
    links = Links()
    for label, url in MD_LINK_RE.findall(prose):
        parsed = urllib.parse.urlparse(url)
        m = FORGE_PATH_RE.match(parsed.path)
        if not parsed.netloc or not m:
            continue
        same_slug = f"{m['owner']}/{m['repo']}".lower() in slugs
        if parsed.netloc.lower() != host:
            if same_slug:
                findings.append(
                    Finding("error", f"link to {parsed.netloc} where the repository lives on {host}: {url}")
                )
            continue
        if not same_slug:
            continue
        if m["kind"] == "pull":
            number = int(re.split(r"[/#?]", m["rest"])[0])
            links.prs.add(number)
            if label.strip() != f"#{number}":
                findings.append(Finding("warning", f"PR link text should be just `#{number}`, got `{label}`"))
        elif m["kind"] == "commit":
            links.shas.append(m["rest"].split("/")[0].lower())
    bare = sorted({int(n) for n in BARE_REF_RE.findall(MD_LINK_RE.sub("", prose))})
    findings.extend(Finding("warning", f"bare `#{n}` autolinks only in a release body; use [#{n}](url)") for n in bare)
    return links


def _links_item(links: Links, item: dict[str, Any]) -> bool:
    if item["kind"] == "pr":
        return item["number"] in links.prs
    return any(str(item["sha"]).lower().startswith(s) for s in links.shas)


def words_missing(text: str, collected: dict[str, Any], dropped: Iterable[str] = ()) -> list[str]:
    """What an author declared users must act on and the words do not tell them. A first release has nobody to
    upgrade, so it owes nothing here."""
    if collected["range"]["delta"] == "initial":
        return []
    left_out = {_bare(d) for d in dropped if d.strip()}
    links = _check_links(_section_text(notes_words(text), "action required"), collected, [])
    return [
        f"{_item_ref(i)} ({i['title']}) {why} and is not linked under Action required"
        for i in collected["items"]
        if (why := asks_users_to_act(i)) and _bare(_item_ref(i)) not in left_out and not _links_item(links, i)
    ]


def _check_words(words: str, collected: dict[str, Any], findings: list[Finding]) -> None:
    """The author's layer: nothing left to fill in, nothing out of the review, a verdict, a handful of highlights."""
    findings.extend(
        Finding("error", f"an unfilled placeholder: {line.strip()[:80]!r}")
        for line in words.splitlines()
        if TODO_RE.search(CODE_SPAN_RE.sub("", line))
    )
    findings.extend(
        Finding("error", f"this belongs to the pull request, not to its release: {m.group(1)[:80]!r}")
        for m in REVIEW_LINE_RE.finditer(words)
    )
    heads = _headings(words.splitlines())
    findings.extend(
        Finding("error", f"section `{title}` is about the review; release notes are for users")
        for _, _, title in heads
        if title.lower() in REVIEW_HEADINGS
    )
    if any(title.lower() == "all changes" for _, _, title in heads):
        findings.append(Finding("error", "a hand-written `All changes`: `seal` writes that section, so remove it"))
    first = collected["range"]["delta"] == "initial"
    calm = re.search(r"\bno action is required\b", words, re.IGNORECASE)
    if calm and _section_text(words, "action required").strip():
        findings.append(Finding("error", "the overview says no action is required and Action required lists some"))
    if not first and not calm and not re.search(r"\brequires? action\b", words, re.IGNORECASE):
        findings.append(Finding("warning", "no upgrade verdict: say how many changes require action, or that none do"))
    shown = [t for _, level, t in _headings(_section_text(words, "highlights").splitlines()) if level == 3]
    if len(shown) > MAX_HIGHLIGHTS:
        findings.append(Finding("warning", f"{len(shown)} highlights; more than {MAX_HIGHLIGHTS} highlight nothing"))


def _check_computed(text: str, collected: dict[str, Any], findings: list[Finding]) -> None:
    if not NOTES_AUTO_RE.search(text) or not NOTES_DATA_RE.search(text):
        findings.append(Finding("error", "the computed changelog or its data block is missing: run `seal`"))
        return
    data = notes_data(text)
    limit = RELEASE_LIMIT if data.get("omitted") else None
    if seal_notes(text, collected, data.get("dropped") or (), limit=limit).rstrip() != text.rstrip():
        findings.append(Finding("error", "the computed changelog is not what the change set says: run `seal`"))


def _check_known(collected: dict[str, Any], links: Links, findings: list[Finding]) -> None:
    rows = {r["ref"]: r for r in changelog_rows(collected)}
    for number in sorted(links.prs):
        row = rows.get(f"#{number}")
        if row is None:
            findings.append(Finding("warning", f"#{number} is linked but is not one of this release's items"))
        elif row["type"] == "internal":
            findings.append(Finding("warning", f"#{number} is internal; it is listed below and needs no words"))


def _headings(lines: list[str]) -> list[tuple[int, int, str]]:
    return [(i, len(m.group(1)), m.group(2)) for i, line in enumerate(lines) if (m := HEADING_RE.match(line))]


def _check_sections(text: str, delta: str, findings: list[Finding]) -> None:
    lines = text.splitlines()
    heads = _headings(lines)
    for pos, (idx, level, title) in enumerate(heads):
        nxt = heads[pos + 1] if pos + 1 < len(heads) else None
        body = "\n".join(lines[idx + 1 : nxt[0] if nxt else len(lines)]).strip()
        if not body and (nxt is None or nxt[1] <= level):
            findings.append(Finding("error", f"section `{title}` is empty; omit it"))
    seen = [(i, t) for _, _, t in heads for i, name in enumerate(SECTION_ORDER) if name in t.lower()]
    findings.extend(
        Finding("warning", f"section `{tb}` comes after `{ta}`; the order is {', '.join(SECTION_ORDER)}")
        for (a, ta), (b, tb) in itertools.pairwise(seen)
        if b < a
    )
    if delta.startswith("patch") and any("highlights" in t.lower() for _, _, t in heads):
        findings.append(Finding("warning", "a patch release has a Highlights section; patch notes skip it"))


def _section_text(text: str, name: str) -> str:
    out: list[str] = []
    level: int | None = None
    for line in text.splitlines():
        m = HEADING_RE.match(line)
        if m and level is not None and len(m.group(1)) <= level:
            break
        if m and level is None and name in m.group(2).lower():
            level = len(m.group(1))
        elif level is not None:
            out.append(line)
    return "\n".join(out)


def check_notes(text: str, collected: dict[str, Any], dropped: Iterable[str] = ()) -> list[Finding]:
    """`dropped` names changes whose author declared something users must act on and the drafter judged otherwise."""
    findings: list[Finding] = []
    dropped = {_bare(d) for d in dropped if d.strip()} | set(notes_data(text).get("dropped") or ())
    words = notes_words(text)
    links = _check_links(CODE_SPAN_RE.sub("", words), collected, findings)
    _check_computed(text, collected, findings)
    if len(text) > RELEASE_LIMIT:
        message = f"the notes are {len(text)} characters and a release takes 125,000: `publish` shortens the changelog"
        findings.append(Finding("warning", message))
    _check_known(collected, links, findings)
    _check_words(words, collected, findings)
    _check_sections(FENCE_RE.sub("(code)", COMMENT_RE.sub("", text)), str(collected["range"]["delta"]), findings)
    findings.extend(Finding("error", problem) for problem in words_missing(text, collected, dropped))
    action = _section_text(words, "action required")
    findings.extend(
        Finding("warning", f"#{i['number']} carries a breaking signal but is not under Action required")
        for i in collected["items"]
        if i["kind"] == "pr" and i["signals"]["breaking"] and not i.get("declared")
        if f"/pull/{i['number']})" not in action and str(i["number"]) not in dropped
    )
    return findings


def load_collected(repo: Repo, tag: str, explicit: str | None) -> dict[str, Any]:
    path = Path(explicit) if explicit else repo_cache_dir(repo) / f"{_safe(tag)}.json"
    if not path.is_file():
        raise HeraldError(
            f"nothing collected for {tag} in the cache of {repo.slug} ({path}); run `collect --tag {tag}` first, "
            "from inside that repository or with `--repo HOST/OWNER/REPO`: the repository is read from the working "
            "directory, so another one's cache looks empty"
        )
    collected = json.loads(path.read_text(encoding="utf-8"))
    if collected.get("schema") != COLLECTED_SCHEMA:
        raise HeraldError(f"{path} was collected by an older version of this skill; run `collect` again")
    return collected


# --------------------------------------------------------------------------------------------
# propose: the notes as one comment on the release pull request, until the merge freezes it.
# --------------------------------------------------------------------------------------------

PROPOSAL_MARKER = "<!-- herald:proposal -->"
PROPOSAL_HEAD_RE = re.compile(r"\A<!-- herald:proposal -->\n.*?<!-- /herald:proposal -->\n+", re.DOTALL)
TRUSTED = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})


@dataclass(frozen=True)
class Proposal:
    comment: int
    url: str
    body: str

    @property
    def notes(self) -> str:
        return PROPOSAL_HEAD_RE.sub("", self.body, count=1)


def find_proposal(gh: Gh, repo: Repo, number: int) -> Proposal | None:
    """The proposal on a pull request: its first comment that opens with the marker and was written by somebody
    who can write to the repository."""
    page = 1
    while True:
        batch = gh.api(repo.host, f"repos/{repo.slug}/issues/{number}/comments?per_page=100&page={page}") or []
        for c in batch:
            body = str(c.get("body") or "").replace("\r\n", "\n")
            if body.startswith(PROPOSAL_MARKER) and c.get("author_association") in TRUSTED:
                return Proposal(int(c["id"]), str(c.get("html_url") or ""), body)
        if len(batch) < 100:
            return None
        page += 1


def pull_head(gh: Gh, repo: Repo, number: int) -> tuple[str, str]:
    """An open pull request's branch and its commit. A merged or closed one is refused: its proposal is frozen."""
    pr = gh.api(repo.host, f"repos/{repo.slug}/pulls/{number}", missing_ok=True)
    if not pr:
        raise HeraldError(f"no pull request #{number} on {repo.url}")
    if pr.get("state") != "open":
        how = "merged" if pr.get("merged") or pr.get("merged_at") else "closed"
        raise HeraldError(f"#{number} is {how}, so its proposal is frozen; edit the release itself instead")
    return str(pr["head"]["ref"]), str(pr["head"]["sha"])


def proposal_body(notes: str, collected: dict[str, Any]) -> str:
    """The comment: what the release page will say, under a title and the commit it was drafted at."""
    rng = collected["range"]
    head, candidate = rng["head"][:7], rng.get("candidate") or ""
    if candidate and rng.get("candidate_sha") == rng["head"]:
        where = f"`{candidate}` ({head})"
    else:
        where = f"`{head}`" + (f", after `{candidate}`" if candidate else "")
    top = (
        f"{PROPOSAL_MARKER}\n# Release notes proposal for {rng['tag']}\n\n"
        f"Drafted at {where}. What follows becomes the release page once {rng['tag']} is tagged.\n"
        "<!-- /herald:proposal -->\n\n"
    )
    dropped = notes_data(notes).get("dropped") or ()
    return top + seal_notes(notes, collected, dropped, limit=COMMENT_LIMIT, extra=len(top))


def recollect(gh: Gh, repo: Repo, data: dict[str, Any], *, branch: str = "") -> dict[str, Any]:
    """Collect again what a proposal's data block describes: at `branch`, or at its tag when no branch is given."""
    given = data.get("proposal") or {}
    return collect(
        gh,
        repo,
        str(data["tag"]),
        given.get("previous"),
        given.get("source"),
        branch=branch,
        pulls_repo=given.get("pulls_repo"),
    )


def _write_comment(gh: Gh, repo: Repo, number: int, body: str, old: Proposal | None) -> tuple[str, str]:
    """(created, updated or unchanged, the comment's URL)"""
    if old and old.body.rstrip() == body.rstrip():
        return "unchanged", old.url
    payload = repo_state_dir(repo) / f"proposal-{number}.json"
    payload.parent.mkdir(parents=True, exist_ok=True)
    payload.write_text(json.dumps({"body": body}), encoding="utf-8", newline="\n")
    method, path = ("PATCH", f"comments/{old.comment}") if old else ("POST", f"{number}/comments")
    sent = gh.send(repo.host, method, f"repos/{repo.slug}/issues/{path}", payload) or {}
    payload.unlink(missing_ok=True)
    return ("updated" if old else "created"), str(sent.get("html_url") or (old.url if old else ""))


def propose(gh: Gh, repo: Repo, number: int, notes_file: Path) -> tuple[list[Finding], str, str]:
    """Check a notes file and put it on the pull request. Nothing is posted when `check` finds an error."""
    if not notes_file.is_file():
        raise HeraldError(f"no notes file at {notes_file}")
    branch, head = pull_head(gh, repo, number)
    text = notes_file.read_text(encoding="utf-8")
    data = notes_data(text)
    if not data.get("tag"):
        raise HeraldError(f"{notes_file} has no data block; start from the draft `collect --proposed` prints")
    cached = repo_cache_dir(repo) / f"{_safe(str(data['tag']))}.json"
    collected = load_collected(repo, str(data["tag"]), None) if cached.is_file() else {}
    if collected.get("range", {}).get("head") != head or not collected.get("proposal"):
        collected = recollect(gh, repo, data, branch=branch)
    if data.get("head") != head:  # written before the branch's last commits: only its computed part is old
        text = seal_notes(text, collected, data.get("dropped") or ())
        notes_file.write_text(text, encoding="utf-8", newline="\n")
    findings = check_notes(text, collected)
    if any(f.level == "error" for f in findings):
        return findings, "", ""
    return findings, *_write_comment(gh, repo, number, proposal_body(text, collected), find_proposal(gh, repo, number))


def _new_and_unmentioned(notes: str, before: dict[str, Any], collected: dict[str, Any]) -> list[Finding]:
    """Breaks and features that arrived since the proposal was last written, and that its words don't link."""
    known = {str(c.get("ref")) for c in before.get("changes") or []}
    links = _check_links(notes_words(notes), collected, [])
    return [
        Finding("error", f"{r['ref']} ({r['title']}) is new under {CHANGE_TYPES[r['type']]} and the words don't say so")
        for r in changelog_rows(collected)
        if r["ref"] not in known and not before.get("omitted")
        if r["type"] == "breaking" or (r["type"] == "feature" and r["impact"] in ("major", "minor"))
        if not (r["ref"].startswith("#") and int(r["ref"][1:]) in links.prs)
        if not any(str(r["url"]).lower().split("/")[-1].startswith(sha) for sha in links.shas)
    ]


def refresh_proposal(gh: Gh, repo: Repo, number: int) -> tuple[list[Finding], str, str]:
    """Renew the computed part of the proposal on a pull request, and say what its words now miss."""
    branch, _head = pull_head(gh, repo, number)
    old = find_proposal(gh, repo, number)
    if old is None:
        return [], "none", ""
    before = notes_data(old.notes)
    if not before.get("tag"):
        raise HeraldError(f"the proposal on #{number} lost its data block; post it again with --notes-file")
    collected = recollect(gh, repo, before, branch=branch)
    text = seal_notes(old.notes, collected, before.get("dropped") or ())
    findings = check_notes(text, collected) + _new_and_unmentioned(text, before, collected)
    return findings, *_write_comment(gh, repo, number, proposal_body(text, collected), old)


def notes_from_proposal(gh: Gh, repo: Repo, tag: str, number: int) -> tuple[Path, dict[str, Any]]:
    """The proposal as the notes of the release it was for: no title, and every link at the tag."""
    found = find_proposal(gh, repo, number)
    if found is None:
        raise HeraldError(f"#{number} on {repo.url} has no release notes proposal")
    data = notes_data(found.notes)
    if data.get("tag") != tag:
        raise HeraldError(f"the proposal on #{number} is for {data.get('tag') or 'no version it names'}, not {tag}")
    cached = repo_cache_dir(repo) / f"{_safe(tag)}.json"
    collected = load_collected(repo, tag, None) if cached.is_file() else {}
    if not collected or collected.get("proposal"):
        collected = recollect(gh, repo, data)
    branch = str((data.get("proposal") or {}).get("branch") or "")
    text = found.notes
    for ref in filter(None, (branch, data.get("head"))):
        text = re.sub(rf"({re.escape(repo.url)}/(?:blob|tree))/{re.escape(ref)}(?=[/)])", rf"\g<1>/{tag}", text)
    text = seal_notes(text, collected, data.get("dropped") or (), limit=RELEASE_LIMIT)
    target = repo_state_dir(repo) / f"{_safe(tag)}.release.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    return target, collected


# --------------------------------------------------------------------------------------------
# publish
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PublishRequest:
    tag: str
    notes_file: Path
    title: str | None = None
    live: bool = False
    update: bool = False
    prerelease: bool | None = None


def publish(gh: Gh, repo: Repo, req: PublishRequest) -> str:
    if not req.notes_file.is_file():
        raise HeraldError(f"no notes file at {req.notes_file}")
    exists = gh.run(["release", "view", req.tag, "-R", repo.full, "--json", "tagName"])[0] == 0
    if exists and not req.update:
        raise HeraldError(f"a release for {req.tag} already exists on {repo.url}; pass --update to replace its notes")
    if req.update and not exists:
        raise HeraldError(f"no release for {req.tag} on {repo.url} to update")
    if req.update:
        args = ["release", "edit", req.tag, "-R", repo.full, "--notes-file", str(req.notes_file)]
        args += ["--title", req.title] if req.title else []
    else:
        commit_sha(gh, repo, req.tag)  # refuses with a sentence when the tag is not on the remote
        args = ["release", "create", req.tag, "-R", repo.full, "--verify-tag", "--notes-file", str(req.notes_file)]
        args += ["--title", req.title or req.tag]
        args += [] if req.live else ["--draft"]
        version = parse_version(req.tag)
        if req.prerelease if req.prerelease is not None else bool(version and version.is_pre):
            args.append("--prerelease")
    code, out, err = gh.run(args)
    if code != 0:
        raise HeraldError(f"gh {' '.join(args[:2])} failed: {err.strip() or out.strip()}")
    return out.strip()


# --------------------------------------------------------------------------------------------
# setup: flow, surface and artifacts, proposed once and confirmed by the user.
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Clue:
    kind: str
    destination: str | None
    workflow: str
    job: str | None
    line: int
    evidence: str


DEST = r"((?:\$\{\{[^}]*\}\}|[^'\"\s])+)"
"""A destination token: no quotes or spaces, except inside a `${{ … }}` expression it may contain."""


def _q(body: str) -> re.Pattern[str]:
    return re.compile(body.replace(r"([^'\"\s]+)", DEST))


CLUE_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("npm", _q(r"\bregistry-url:\s*['\"]?([^'\"\s]+)"), "setup-node registry-url"),
    ("docker", _q(r"^\s*registry:\s*['\"]?([^'\"\s]+)"), "login registry"),
    ("docker", _q(r"^\s*images:\s*['\"]?([^'\"\s|>]+)"), "metadata images"),
    ("pypi", _q(r"\brepository-url:\s*['\"]?([^'\"\s]+)"), "pypi-publish repository-url"),
    ("pypi", _q(r"pypa/gh-action-pypi-publish()"), "pypi-publish action (default upload.pypi.org)"),
    ("pypi", _q(r"\buv publish\b.*?--publish-url[= ]['\"]?([^'\"\s]+)|\buv publish\b()"), "uv publish"),
    ("pypi", _q(r"\bUV_PUBLISH_URL:\s*['\"]?([^'\"\s]+)"), "UV_PUBLISH_URL"),
    ("pypi", _q(r"\btwine upload\b.*?--repository-url[= ]['\"]?([^'\"\s]+)|\btwine upload\b()"), "twine upload"),
    ("pypi", _q(r"\bTWINE_REPOSITORY_URL:\s*['\"]?([^'\"\s]+)"), "TWINE_REPOSITORY_URL"),
    ("npm", _q(r"\bnpm publish\b.*?--registry[= ]['\"]?([^'\"\s]+)|\bnpm publish\b()"), "npm publish"),
    ("artifactory", _q(r"\bJF_URL:\s*['\"]?([^'\"\s]+)"), "JF_URL"),
    ("artifactory", _q(r"\bjf rt (?:upload|u)\s+\S+\s+['\"]?([^'\"\s]+)"), "jf rt upload"),
    ("docker", _q(r"\bjf docker push\s+['\"]?([^'\"\s]+)"), "jf docker push"),
    ("docker", _q(r"\bdocker (?:image )?push\s+['\"]?([^'\"\s]+)"), "docker push"),
    ("helm", _q(r"\bhelm push\s+\S+\s+['\"]?(oci://[^'\"\s]+)"), "helm push"),
    ("helm", _q(r"helm/chart-releaser-action()"), "chart-releaser"),
    ("maven", _q(r"\bmvn\b.*\bdeploy\b()|\bgradlew?\b.*\bpublish\w*()"), "maven/gradle publish"),
    ("crates", _q(r"\bcargo publish\b()"), "cargo publish"),
    ("s3", _q(r"\baws s3 (?:cp|sync)\b.*?(s3://[^'\"\s]+)"), "aws s3"),
    ("gcs", _q(r"\bgsutil\b.*?\bcp\b.*?(gs://[^'\"\s]+)"), "gsutil cp"),
    ("azure", _q(r"\baz storage blob upload\b()"), "az storage"),
    ("github-release-asset", _q(r"\bgh release upload\b()"), "gh release upload"),
    (
        "github-release-asset",
        _q(r"(?:softprops/action-gh-release|ncipollo/release-action|goreleaser/goreleaser-action)()"),
        "release action",
    ),
    (
        "task",
        _q(
            r"^\s*(?:-\s*)?run:\s*((?:inv|invoke|make|just|task|npm run|nox|tox)\b"
            r"[^\n]*\b(?:publish|release|deploy|push|upload)\b[^\n]*)"
        ),
        "task runner step",
    ),
)
ENV_HINT_RE = re.compile(r"^\s*([A-Z][A-Z0-9_]*(?:REGISTRY|_URL|_REPOSITORY|_REPO)[A-Z0-9_]*):\s*['\"]?([^'\"\s#]+)")
IMAGES_BLOCK_RE = re.compile(r"^(\s*)images:\s*[|>][-+]?\s*$")
ENV_URL_RE = re.compile(r"^\s*url:\s*['\"]?([^'\"\s]+)")
TRIGGER_NAMES = ("push", "release", "workflow_dispatch", "workflow_call", "create", "schedule", "pull_request")
CALL_RE = re.compile(r"^\s*(?:-\s*)?uses:\s*(?:\./|\$/)(\.github/workflows/[\w./-]+\.ya?ml)")
RELEASE_TRIGGERS = frozenset({"push-tags", "release", "create", "workflow_dispatch", "workflow_call"})


def workflow_triggers(text: str) -> list[str]:
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if re.match(r"^(?:on|\"on\"|'on'|true):", line)), None)
    if start is None:
        return []
    inline = lines[start].split(":", 1)[1]
    found = {t for t in TRIGGER_NAMES if re.search(rf"\b{t}\b", inline)}
    for line in lines[start + 1 :]:
        if line and not line[0].isspace() and not line.startswith("#"):
            break
        key = re.match(r"^\s{1,4}([\w-]+):", line)
        if key and key.group(1) in TRIGGER_NAMES:
            found.add(key.group(1))
        if re.match(r"^\s+tags:", line):
            found.add("push-tags")
    return sorted(found)


def _line_clue(line: str) -> tuple[str, str | None, str] | None:
    for kind, pattern, evidence in CLUE_PATTERNS:
        if m := pattern.search(line):
            return kind, next((g for g in m.groups() if g), None), f"{evidence}: {line.strip()[:120]}"
    if m := ENV_HINT_RE.match(line):
        return "hint", m.group(2), f"env {m.group(1)}"
    return None


@dataclass
class _ScanState:
    job: str | None = None
    in_jobs: bool = False
    env_until: int = -1
    images_indent: int | None = None


def _images_line(st: _ScanState, line: str) -> str | None:
    """An entry of a multi-line `images: |` block, or None once the block has ended."""
    if st.images_indent is None or not line.strip():
        return None
    if len(line) - len(line.lstrip()) <= st.images_indent:
        st.images_indent = None
        return None
    return line.strip().removeprefix("- ").split(",")[0].removeprefix("name=").strip("'\"")


def _structural(st: _ScanState, line: str, no: int) -> tuple[bool, str | None]:
    """Track jobs, `images:` blocks and `environment:` blocks; (consumed, an environment url)."""
    if m := IMAGES_BLOCK_RE.match(line):
        st.images_indent = len(m.group(1))
        return True, None
    st.in_jobs = st.in_jobs or bool(re.match(r"^jobs:\s*$", line))
    if st.in_jobs and (m := re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)):
        st.job = m.group(1)
    if re.match(r"^\s*environment:", line):
        st.env_until = no + 4
        inline = re.search(r"url:\s*['\"]?([^'\"\s,}]+)", line)
        return True, inline.group(1) if inline else None
    if no <= st.env_until and (m := ENV_URL_RE.match(line)):
        return True, m.group(1)
    return False, None


def scan_workflow(path: str, text: str) -> list[Clue]:
    clues: list[Clue] = []
    st = _ScanState()
    for no, line in enumerate(text.splitlines(), start=1):
        if (image := _images_line(st, line)) is not None:
            clues.append(Clue("docker", image, path, st.job, no, f"metadata images: {image}"))
            continue
        consumed, env_url = _structural(st, line, no)
        if env_url:
            clues.append(Clue("deployment", env_url, path, st.job, no, "environment url"))
        if consumed:
            continue
        if found := _line_clue(line):
            clues.append(Clue(found[0], found[1], path, st.job, no, found[2]))
    return clues


VAR_RE = re.compile(r"\$\{\{\s*([^}]+?)\s*\}\}")


def resolve_expression(value: str, repo: Repo, variables: dict[str, str], previous: Version | None) -> str:
    def repl(m: re.Match[str]) -> str:
        expr = m.group(1)
        if expr == "github.repository":
            return repo.slug
        if expr == "github.repository_owner":
            return repo.owner
        if expr in ("github.ref_name", "github.event.release.tag_name") or re.search(r"inputs\.\w*(tag|version)", expr):
            return "{tag}"
        if expr.startswith("vars.") and expr[5:] in variables:
            return variables[expr[5:]]
        return m.group(0)

    out = VAR_RE.sub(repl, value)
    if previous:
        out = out.replace(previous.tag, "{tag}")
        if previous.bare != previous.tag:
            out = out.replace(previous.bare, "{version}")
    return out


def _workflow_listing(gh: Gh, repo: Repo) -> tuple[list[dict[str, Any]], str]:
    """The default branch's workflow files, and a digest of their blob SHAs — one API call."""
    ref = urllib.parse.quote(repo.default_branch, safe="")
    listing = gh.api(repo.host, f"repos/{repo.slug}/contents/.github/workflows?ref={ref}", missing_ok=True) or []
    files = [f for f in listing if str(f.get("name", "")).endswith((".yml", ".yaml"))]
    digest = hashlib.sha256("\n".join(f"{f['path']}:{f.get('sha')}" for f in files).encode()).hexdigest()[:16]
    return files, digest


def _fetch_workflows(gh: Gh, repo: Repo) -> tuple[dict[str, str], str]:
    files, digest = _workflow_listing(gh, repo)
    ref = urllib.parse.quote(repo.default_branch, safe="")
    texts = {
        str(f["path"]): str(gh.api(repo.host, f"repos/{repo.slug}/contents/{f['path']}?ref={ref}", raw=True))
        for f in files
    }
    return texts, digest


def _repo_variables(gh: Gh, repo: Repo) -> dict[str, str]:
    """`${{ vars.X }}` values, when the user may read them; reading needs collaborator access."""
    try:
        listing = gh.api(repo.host, f"repos/{repo.slug}/actions/variables?per_page=100", missing_ok=True) or {}
    except HeraldError:
        return {}
    return {str(v["name"]): str(v["value"]) for v in listing.get("variables", [])}


def _run_evidence(gh: Gh, repo: Repo, sha: str) -> tuple[list[str], dict[str, str]]:
    """Publishing jobs that ran on the previous release's commit, and the URLs its deployments reported."""
    runs = gh.api(repo.host, f"repos/{repo.slug}/actions/runs?head_sha={sha}&per_page=50", missing_ok=True) or {}
    jobs_seen: list[str] = []
    for run in runs.get("workflow_runs", [])[:10]:
        jobs = gh.api(repo.host, f"repos/{repo.slug}/actions/runs/{run['id']}/jobs?per_page=100", missing_ok=True) or {}
        jobs_seen += [
            f"{run.get('path')} / {job.get('name')} ({job.get('conclusion')})"
            for job in jobs.get("jobs", [])
            if re.search(r"publish|upload|push|deploy|release", str(job.get("name", "")), re.IGNORECASE)
        ]
    urls: dict[str, str] = {}
    for dep in gh.api(repo.host, f"repos/{repo.slug}/deployments?sha={sha}&per_page=30", missing_ok=True) or []:
        path = f"repos/{repo.slug}/deployments/{dep['id']}/statuses?per_page=5"
        statuses = gh.api(repo.host, path, missing_ok=True) or []
        url = next((s.get("environment_url") for s in statuses if s.get("environment_url")), None)
        if url:
            urls[str(url)] = str(dep.get("environment"))
    return jobs_seen, urls


@dataclass
class SetupContext:
    repo: Repo
    variables: dict[str, str]
    previous: Version | None
    triggers: dict[str, list[str]]
    called: set[str]
    deployments: dict[str, str]

    def resolve(self, value: str) -> str:
        return resolve_expression(value, self.repo, self.variables, self.previous)

    def is_release_workflow(self, path: str) -> bool:
        return bool(set(self.triggers.get(path, [])) & RELEASE_TRIGGERS) or path in self.called

    @property
    def previous_tag(self) -> str:
        return self.previous.tag if self.previous else "?"


def _artifact_from(clue: Clue, ctx: SetupContext) -> dict[str, Any]:
    # A task runner's step names a command, not a place; the command is evidence, the place is a question.
    dest = ctx.resolve(clue.destination) if clue.destination and clue.kind != "task" else ""
    evidence = [f"{clue.workflow}:{clue.line} {clue.evidence}"]
    if "${{" in dest:
        evidence.append("destination comes from an expression this script cannot read (a secret or an input)")
    if not dest:
        evidence.append("the workflow does not say where this publishes: ask the user")
    seen = [
        f"deployment {env} of {ctx.previous_tag} reported {url}"
        for url, env in ctx.deployments.items()
        if dest and ctx.resolve(url) == dest
    ]
    return {
        "kind": clue.kind,
        "name": ctx.repo.name,
        "destination": dest,
        "workflow": clue.workflow,
        "job": clue.job or "",
        "evidence": evidence + seen,
        "confidence": "seen-in-run" if seen else "inferred",
    }


def propose_artifacts(clues: list[Clue], ctx: SetupContext) -> tuple[list[dict[str, Any]], list[str]]:
    artifacts: list[dict[str, Any]] = []
    hints: list[str] = []
    seen: set[tuple[str, str]] = set()
    for clue in (c for c in clues if ctx.is_release_workflow(c.workflow)):
        if clue.kind == "hint":
            hints.append(f"{clue.workflow}:{clue.line} {clue.evidence} = {ctx.resolve(clue.destination or '')}")
            continue
        art = _artifact_from(clue, ctx)
        key = (art["kind"], art["destination"] or clue.evidence)
        if key not in seen:
            seen.add(key)
            artifacts.append(art)
    known = {a["destination"] for a in artifacts}
    artifacts += [
        {
            "kind": "deployment",
            "name": env,
            "destination": ctx.resolve(url),
            "workflow": "",
            "job": "",
            "evidence": [f"deployment {env} of {ctx.previous_tag}"],
            "confidence": "seen-in-run",
        }
        for url, env in ctx.deployments.items()
        if ctx.resolve(url) not in known
    ]
    return artifacts, hints


def propose_surface(gh: Gh, repo: Repo) -> tuple[list[str], dict[str, list[str]]]:
    ref = urllib.parse.quote(repo.default_branch, safe="")
    tree = gh.api(repo.host, f"repos/{repo.slug}/git/trees/{ref}?recursive=1", missing_ok=True) or {}
    paths = [str(t["path"]) for t in tree.get("tree", []) if t.get("type") == "blob"]
    hits = {p: [x for x in paths if fnmatch.fnmatch(x, p)] for p in DEFAULT_SURFACE}
    used = [p for p, h in hits.items() if h]
    return used or list(DEFAULT_SURFACE), {p: h[:5] for p, h in hits.items() if h}


def setup_proposal(gh: Gh, repo: Repo) -> tuple[str, dict[str, Any]]:
    flow = detect_flow(gh, repo, load_config(repo))
    texts, digest = _fetch_workflows(gh, repo)
    finals = sorted(
        (v for t in list_tags(gh, repo, 3) if (v := parse_version(t)) and not v.is_pre), key=lambda v: v.key
    )
    previous = finals[-1] if finals else None
    runs, deployments = _run_evidence(gh, repo, commit_sha(gh, repo, previous.tag)) if previous else ([], {})
    ctx = SetupContext(
        repo=repo,
        variables=_repo_variables(gh, repo),
        previous=previous,
        triggers={path: workflow_triggers(text) for path, text in texts.items()},
        called={m.group(1) for text in texts.values() for line in text.splitlines() if (m := CALL_RE.match(line))},
        deployments=deployments,
    )
    clues = [c for path, text in texts.items() for c in scan_workflow(path, text)]
    artifacts, hints = propose_artifacts(clues, ctx)
    surface, surface_hits = propose_surface(gh, repo)
    report = {
        "flow": flow.__dict__,
        "workflows": ctx.triggers,
        "called_workflows": sorted(ctx.called),
        "run_evidence": runs,
        "hints": hints,
        "surface_hits": surface_hits,
        "artifacts": artifacts,
        "previous_release": previous.tag if previous else None,
        "workflow_digest": digest,
    }
    return render_proposal(repo, flow, surface, artifacts, hints, runs, digest), report


def render_proposal(
    repo: Repo,
    flow: Flow,
    surface: Sequence[str],
    artifacts: list[dict[str, Any]],
    hints: list[str],
    runs: list[str],
    digest: str,
) -> str:
    out = [
        f"# release-herald setup for {repo.url}",
        "# Proposed by `herald.py setup`. Edit anything wrong, then `herald.py setup --accept <this file>`.",
        "# Destinations may use {version} and {tag}; they are filled in per release.",
        "",
        f"url = {_toml_str(repo.url)}",
        f"flow = {_toml_str(flow.name)}  # {flow.evidence}; delete the line to detect on every run",
        f"production_branch = {_toml_str(flow.production)}",
        f"integration_branch = {_toml_str(flow.integration)}",
        'source = "auto"  # auto | prs | commits',
        f"workflow_digest = {_toml_str(digest)}  # the workflows this answer was derived from",
        "",
        "# Files whose change is a user-facing API or configuration change.",
        f"surface = {_toml_list(surface)}",
        "",
        "[exclude]",
        *(f"{key} = {_toml_list(values)}" for key, values in DEFAULT_EXCLUDE.items()),
    ]
    if runs:
        out += ["", "# Publishing jobs that ran for the previous release:", *(f"#   {r}" for r in runs)]
    if hints:
        out += ["", "# Environment values that may name a destination:", *(f"#   {h}" for h in hints)]
    if not artifacts:
        out += ["", "# No artifacts found. Add [[artifacts]] tables by hand, for example:", "# [[artifacts]]"]
        out += ['# kind = "docker"', '# name = "app"', '# destination = "registry.example/app:{version}"']
    for art in artifacts:
        out += ["", "[[artifacts]]"]
        out += [f"{key} = {_toml_str(str(art[key]))}" for key in ("kind", "name", "destination", "workflow", "job")]
        out.append(f"evidence = {_toml_list(art['evidence'])}")
        out.append(f'confidence = {_toml_str(art["confidence"])}  # set to "confirmed" once checked')
    return "\n".join(out) + "\n"


def accept_proposal(repo: Repo, proposal: Path) -> Path:
    text = proposal.read_text(encoding="utf-8")
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise HeraldError(f"{proposal} is not valid TOML: {exc}") from exc
    problems = validate_config(data)
    if str(data.get("url") or "").rstrip("/").lower() != repo.url.lower():
        problems.append(f"url must be {repo.url}")
    if problems:
        raise HeraldError(f"{proposal}: " + "; ".join(problems))
    target = config_path(repo)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    return target


# --------------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="herald.py",
        description="Draft a GitHub release from its pull requests and commits, through gh only.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("\n\n", 2)[1] if __doc__ else None,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, help_text: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--repo", help="HOST/OWNER/REPO, OWNER/REPO or a URL; default: the current directory's")
        p.add_argument("--json", action="store_true", help="print JSON instead of text")
        return p

    add("repo", "the resolved repository, its flow and its config path (read-only)")

    p = add("setup", "propose the per-repository setup, or write a confirmed one")
    p.add_argument("--accept", type=Path, help="write this confirmed proposal as the repository's config")

    p = add("collect", "the release's change set, signals, quality report and digest")
    which = p.add_mutually_exclusive_group(required=True)
    which.add_argument("--tag", help="the release tag; must exist on the remote")
    which.add_argument("--proposed", metavar="VERSION", help="a version with no tag yet; needs --head")
    p.add_argument("--head", metavar="BRANCH", help="with --proposed: the pushed branch it will be released from")
    p.add_argument("--pulls-repo", metavar="REPO", help="read the pull requests from another copy of this history")
    p.add_argument("--previous", help="the previous release tag; default: derived by version")
    p.add_argument("--source", choices=("auto", "prs", "commits"), help="override the configured source")

    p = add("seal", "rewrite a notes file's computed part from what was collected, keeping the words")
    p.add_argument("notes", type=Path)
    p.add_argument("--tag", required=True)
    p.add_argument("--collected", help="the collected JSON; default: the cache entry for --tag")
    p.add_argument("--dropped", default="", help="as for check, and recorded in the data block")

    p = add("check", "lint a drafted notes file against what was collected")
    p.add_argument("notes", type=Path)
    p.add_argument("--tag", required=True)
    p.add_argument("--collected", help="the collected JSON; default: the cache entry for --tag")
    p.add_argument("--dropped", default="", help="changes that declare an action users need not take: 12,abc1234")

    p = add("propose", "put the notes on the open release pull request as one comment, or refresh that comment")
    p.add_argument("--pr", type=int, required=True)
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--notes-file", type=Path, help="the draft `collect --proposed` made, with its words written")
    what.add_argument("--refresh", action="store_true", help="renew the computed part at the current head")

    p = add("publish", "create the release as a draft (or --live), or --update its notes")
    p.add_argument("--tag", required=True)
    notes = p.add_mutually_exclusive_group(required=True)
    notes.add_argument("--notes-file", type=Path)
    notes.add_argument("--notes-from-pr", type=int, metavar="N", help="the proposal on that pull request")
    p.add_argument("--title")
    p.add_argument("--live", action="store_true", help="publish immediately instead of creating a draft")
    p.add_argument("--update", action="store_true", help="replace the notes of an existing release")
    p.add_argument("--prerelease", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--dropped", default="", help="as for check")
    p.add_argument("--no-check", action="store_true", help="skip the lint that publish runs first")

    sub.add_parser("explain", help="how quality is graded and what the signals mean (offline)")
    return parser


def cmd_repo(args: argparse.Namespace, gh: Gh, repo: Repo) -> int:
    config = load_config(repo)
    data = {
        **repo.__dict__,
        "config": str(config.path),
        "configured": config.exists,
        "flow": detect_flow(gh, repo, config).__dict__,
        "cache": str(repo_cache_dir(repo)),
        "state": str(repo_state_dir(repo)),
    }
    print(json.dumps(data, indent=2) if args.json else "\n".join(f"{k}: {v}" for k, v in data.items()))
    return 0


def cmd_setup(args: argparse.Namespace, gh: Gh, repo: Repo) -> int:
    if args.accept:
        print(f"wrote {accept_proposal(repo, args.accept)}")
        return 0
    text, report = setup_proposal(gh, repo)
    target = repo_state_dir(repo) / "setup-proposal.toml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    if args.json:
        print(json.dumps({**report, "proposal": str(target)}, indent=2))
    else:
        print(text)
        print(f"# proposal saved to {target}")
        print(f"# confirm or edit it with the user, then: herald.py setup --accept {target}")
    return 0


def cmd_collect(args: argparse.Namespace, gh: Gh, repo: Repo) -> int:
    if bool(args.proposed) != bool(args.head):
        raise HeraldError("--proposed VERSION and --head BRANCH go together: a version without a tag needs its branch")
    collected = collect(
        gh,
        repo,
        args.tag or args.proposed,
        args.previous,
        args.source,
        branch=args.head or "",
        pulls_repo=args.pulls_repo,
    )
    print(json.dumps(collected, indent=2) if args.json else render_summary(collected))
    return 0


def _lint(args: argparse.Namespace, repo: Repo, notes: Path) -> list[Finding]:
    collected = load_collected(repo, args.tag, getattr(args, "collected", None))
    dropped = [d for d in args.dropped.split(",") if d.strip()]
    return check_notes(notes.read_text(encoding="utf-8"), collected, dropped)


def cmd_seal(args: argparse.Namespace, gh: Gh, repo: Repo) -> int:
    collected = load_collected(repo, args.tag, args.collected)
    text = args.notes.read_text(encoding="utf-8")
    dropped = {*args.dropped.split(","), *(notes_data(text).get("dropped") or ())}
    args.notes.write_text(seal_notes(text, collected, dropped), encoding="utf-8", newline="\n")
    print(f"sealed {args.notes}: {len(changelog_rows(collected))} changes listed")
    return 0


def cmd_check(args: argparse.Namespace, gh: Gh, repo: Repo) -> int:
    findings = _lint(args, repo, args.notes)
    if args.json:
        print(json.dumps([f.__dict__ for f in findings], indent=2))
    else:
        print("\n".join(f"{f.level}: {f.message}" for f in findings) or "clean")
    return 1 if any(f.level == "error" for f in findings) else 0


def cmd_propose(args: argparse.Namespace, gh: Gh, repo: Repo) -> int:
    if args.refresh:
        findings, done, url = refresh_proposal(gh, repo, args.pr)
    else:
        findings, done, url = propose(gh, repo, args.pr, args.notes_file)
    errors = [f for f in findings if f.level == "error"]
    if args.json:
        report = {"proposal": done or "refused", "url": url, "findings": [f.__dict__ for f in findings]}
        print(json.dumps(report, indent=2))
        return 1 if errors else 0
    print("\n".join(f"{f.level}: {f.message}" for f in findings), end="\n" if findings else "")
    if done == "none":
        print(f"#{args.pr} has no release notes proposal; nothing to refresh")
    elif done:
        print(f"proposal {done}: {url}")
    else:
        print(f"nothing posted: {len(errors)} error(s) above to fix in {args.notes_file}")
    return 1 if errors else 0


def fit_for_release(args: argparse.Namespace, repo: Repo) -> Path:
    """The notes file, or a shortened copy of it where the host would refuse it. The given file is not changed."""
    notes: Path = args.notes_file
    text = notes.read_text(encoding="utf-8") if notes.is_file() else ""
    if len(text) <= RELEASE_LIMIT:
        return notes
    collected = load_collected(repo, args.tag, None)
    dropped = {*args.dropped.split(","), *(notes_data(text).get("dropped") or ())}
    short = seal_notes(text, collected, dropped, limit=RELEASE_LIMIT)
    copy = repo_state_dir(repo) / f"{_safe(args.tag)}.published.md"
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_text(short, encoding="utf-8", newline="\n")
    left_out = notes_data(short).get("omitted", 0)
    print(f"the notes were too long for a release: {left_out} changes left out of the list, in {copy}")
    return copy


def cmd_publish(args: argparse.Namespace, gh: Gh, repo: Repo) -> int:
    if args.notes_from_pr:
        args.notes_file, _ = notes_from_proposal(gh, repo, args.tag, args.notes_from_pr)
        print(f"notes: {args.notes_file}, from the proposal on #{args.notes_from_pr}")
    if not args.no_check:
        findings = _lint(args, repo, args.notes_file)
        for f in findings:
            print(f"{f.level}: {f.message}", file=sys.stderr)
        errors = sum(f.level == "error" for f in findings)
        if errors:
            print(f"refusing to publish: {errors} error(s) above (fix them, or pass --no-check)", file=sys.stderr)
            return 1
    args.notes_file = fit_for_release(args, repo)
    req = PublishRequest(args.tag, args.notes_file, args.title, args.live, args.update, args.prerelease)
    url = publish(gh, repo, req)
    print(f"{'updated' if args.update else 'published' if args.live else 'created as a draft'}: {url}")
    return 0


COMMANDS: dict[str, Callable[[argparse.Namespace, Gh, Repo], int]] = {
    "repo": cmd_repo,
    "setup": cmd_setup,
    "collect": cmd_collect,
    "seal": cmd_seal,
    "check": cmd_check,
    "propose": cmd_propose,
    "publish": cmd_publish,
}


def main(argv: Sequence[str] | None = None, gh: Gh | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "explain":
        print(EXPLAIN)
        return 0
    gh = gh or Gh()
    try:
        return COMMANDS[args.command](args, gh, resolve_repo(gh, args.repo))
    except HeraldError as exc:
        print(f"herald.py: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    # UTF-8 out whatever the console's code page: on Windows a pipe defaults to cp1252, and the
    # first `→` or `┐` printed raised UnicodeEncodeError (measured 2026-11-29). Inside the guard
    # because the setting is process-wide and the tests load this module by path.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
