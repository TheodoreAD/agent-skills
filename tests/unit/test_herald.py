"""Tests for `skills/release-herald/scripts/herald.py`.

Every test runs against a fake `gh` that answers from in-memory fixtures, on a GitHub Enterprise
Server host — `ghes.example` — so a `github.com` leaking into any URL, path or argument is caught
by construction rather than by a dedicated check. The gitflow fixture is the case the skill exists
for: a squash-merged release PR, whose comparison from the previous tag reaches back to the start of
history, a back-merge PR, a version bump and a direct fix on the release branch.
"""

# The module under test is a standalone CLI script, loaded by path because `skills/` holds no
# importable package — so every symbol it exposes is Any by construction. The fixtures below are
# the GitHub API's own JSON shapes, which are `dict[str, Any]` for the same reason.
# pyright: reportAny=false, reportExplicitAny=false
# pyrefly: ignore-errors[explicit-any]

from __future__ import annotations

import importlib.util
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL_DIR = REPO_ROOT / "skills" / "release-herald"


def _load():
    spec = importlib.util.spec_from_file_location("herald_script", SKILL_DIR / "scripts" / "herald.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


herald = _load()

HOST = "ghes.example"
URL = f"https://{HOST}/acme/app"


def sha(ch: str) -> str:
    return ch * 40


@pytest.fixture(autouse=True)
def sandboxed_home(tmp_path, monkeypatch):
    """Nothing here may write to the real home: config, cache and state all resolve under tmp."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
        monkeypatch.delenv(var, raising=False)
    return tmp_path


# --------------------------------------------------------------------------------------------
# A fake gh.
# --------------------------------------------------------------------------------------------


def commit(oid: str, message: str, parents: int = 1, login: str = "dev") -> dict[str, Any]:
    return {
        "sha": oid,
        "commit": {"message": message, "author": {"name": login}},
        "parents": [{"sha": "x"}] * parents,
        "author": {"login": login},
    }


def pr(
    number: int,
    title: str,
    *,
    base: str = "develop",
    head: str = "feature/x",
    merge: str | None = None,
    body: str = "",
    labels: tuple[str, ...] = (),
    files: tuple[str, ...] = ("src/app/core.py",),
    author: str = "alice",
    head_oid: str | None = None,
) -> dict[str, Any]:
    return {
        "number": number,
        "title": title,
        "body": body,
        "url": f"{URL}/pull/{number}",
        "merged": True,
        "mergedAt": f"2026-10-{number:02d}T00:00:00Z",
        "baseRefName": base,
        "headRefName": head,
        "headRefOid": head_oid or sha("0"),
        "author": {"login": author},
        "mergeCommit": {"oid": merge},
        "labels": {"nodes": [{"name": n} for n in labels]},
        "files": {"totalCount": len(files), "nodes": [{"path": f, "additions": 1, "deletions": 1} for f in files]},
        "closingIssuesReferences": {"nodes": []},
        "commits": {"totalCount": 1, "nodes": []},
        "baseRepository": {"nameWithOwner": "acme/app"},
    }


class FakeGh:
    """Answers `gh` argv from a few dictionaries; anything unrouted is a 404, and is recorded."""

    def __init__(self) -> None:
        self.rest: dict[str, Any] = {}
        self.assoc: dict[str, list[dict[str, Any]]] = {}
        self.prs: dict[int, dict[str, Any]] = {}
        self.releases: set[str] = set()
        self.calls: list[list[str]] = []
        self.unrouted: list[str] = []
        self.release_args: list[str] | None = None
        self.sent: list[tuple[str, str]] = []

    def __call__(self, argv: list[str]) -> tuple[int, str, str]:
        self.calls.append(argv)
        assert argv[0] == "gh"
        args = argv[1:]
        if args[:2] == ["repo", "view"]:
            return 0, json.dumps({"url": URL, "nameWithOwner": "acme/app", "defaultBranchRef": {"name": "main"}}), ""
        if args[:2] == ["release", "view"]:
            return (0, "{}", "") if args[2] in self.releases else (1, "", "release not found")
        if args[:2] in (["release", "create"], ["release", "edit"]):
            self.release_args = args
            return 0, f"{URL}/releases/tag/{args[2]}\n", ""
        assert args[0] == "api"
        assert args[1:3] in (["--hostname", HOST], ["graphql", "--hostname"]), args
        if args[1] == "graphql":
            return self._graphql(args)
        path = args[-1]
        if "--method" in args:
            return self._send(args[args.index("--method") + 1], path, Path(args[args.index("--input") + 1]))
        if path in self.rest:
            value = self.rest[path]
            return 0, value if isinstance(value, str) else json.dumps(value), ""
        self.unrouted.append(path)
        return 1, "", "gh: Not Found (HTTP 404)"

    def _send(self, method: str, path: str, payload: Path) -> tuple[int, str, str]:
        """Comments behave as on the host: a POST adds one, a PATCH edits it in place."""
        body = json.loads(payload.read_text(encoding="utf-8"))["body"]
        self.sent.append((method, path))
        if method == "POST":
            self.comment(int(path.split("/")[-2]), body)
        else:
            comments = [c for key, value in self.rest.items() if "/comments?" in key for c in value]
            next(c for c in comments if str(c["id"]) == path.rsplit("/", maxsplit=1)[-1])["body"] = body
        return 0, json.dumps({"html_url": f"{URL}/pull/10#c"}), ""

    def comment(self, number: int, body: str, association: str = "OWNER") -> None:
        found = self.rest.setdefault(f"repos/acme/app/issues/{number}/comments?per_page=100&page=1", [])
        found.append({"id": 900 + len(found), "body": body, "author_association": association, "html_url": URL})

    def _graphql(self, args: list[str]) -> tuple[int, str, str]:
        assert args[2:4] == ["--hostname", HOST]
        query = next(a for a in args if a.startswith("query="))
        repository: dict[str, Any] = {}
        for alias, oid in re.findall(r'(c\d+): object\(oid: "(\w+)"\)', query):
            repository[alias] = {"associatedPullRequests": {"nodes": self.assoc.get(oid, [])}}
        for alias, number in re.findall(r"(p\d+): pullRequest\(number: (\d+)\)", query):
            repository[alias] = self.prs.get(int(number))
        return 0, json.dumps({"data": {"repository": repository}}), ""


def make_gh(fake: FakeGh):
    return herald.Gh(runner=fake)


def repo():
    return herald.Repo(host=HOST, owner="acme", name="app", url=URL, default_branch="main")


def tags_route(fake: FakeGh, names: list[str]) -> None:
    fake.rest["repos/acme/app/tags?per_page=100&page=1"] = [{"name": n} for n in names]


def tag_route(fake: FakeGh, tag: str, oid: str) -> None:
    fake.rest[f"repos/acme/app/commits/{tag}"] = {"sha": oid}


def compare_route(fake: FakeGh, base: str, head: str, commits: list[dict[str, Any]], ahead: int | None = None) -> None:
    fake.rest[f"repos/acme/app/compare/{base}...{head}?per_page=100&page=1"] = {
        "ahead_by": len(commits) if ahead is None else ahead,
        "total_commits": len(commits),
        "commits": commits,
    }


# --------------------------------------------------------------------------------------------
# The gitflow world: v1.0.0 → v1.1.0, release PR squash-merged into main.
# --------------------------------------------------------------------------------------------


def gitflow_world() -> FakeGh:
    fake = FakeGh()
    tags_route(fake, ["v1.1.0", "v1.1.0rc1", "v1.0.0"])
    tag_route(fake, "v1.1.0", sha("b"))
    tag_route(fake, "v1.0.0", sha("a"))
    fake.rest["repos/acme/app/branches/develop"] = {"name": "develop"}

    release = pr(10, "Release 1.1.0", base="main", head="release/1.1.0", merge=sha("b"), head_oid=sha("h"))
    release["body"] = "Retries and a settings rework."
    previous_release = pr(5, "Release 1.0.0", base="main", head="rel-1.0", merge=sha("a"), head_oid=sha("g"))
    fake.assoc[sha("b")] = [release]
    fake.assoc[sha("a")] = [previous_release]
    fake.prs[10] = release

    feature = pr(
        7,
        "Add max_retries to submit",
        merge=sha("1"),
        body="Adds `max_retries` to `submit()` so a failing upload stops after N attempts instead of retrying "
        "forever. Defaults to unbounded, so existing callers see no change. Documented in docs/retries.md.",
        files=("src/app/retry.py", "docs/retries.md"),
    )
    sync = pr(8, "Sync v1.0.0 into develop", head="sync/v1.0.0", merge=sha("2"))
    breaking = pr(
        9,
        "Timeout is seconds",
        merge=sha("5"),
        body="BREAKING CHANGE: `timeout` is now in seconds.",
        labels=("breaking",),
        files=("src/app/settings.py",),
        author="bob",
    )
    for p in (feature, sync, breaking):
        fake.prs[p["number"]] = p
    fake.assoc[sha("1")] = [feature, release]
    fake.assoc[sha("2")] = [sync, release]
    fake.assoc[sha("3")] = [release]
    fake.assoc[sha("4")] = [release]
    fake.assoc[sha("5")] = [breaking, release]

    commits = [
        commit(sha("1"), "Add max_retries to submit (#7)"),
        commit(sha("2"), "Sync v1.0.0 into develop (#8)", parents=2),
        commit(sha("3"), "Bump version: 1.0.0 → 1.1.0"),
        commit(sha("4"), "Fix crash on an empty config file\n\nAn empty file used to raise a KeyError."),
        commit(sha("5"), "Timeout is seconds (#9)"),
    ]
    # From the previous tag, a squash-merged world reaches back to the start of history.
    compare_route(fake, sha("a"), sha("h"), [], ahead=812)
    compare_route(fake, sha("g"), sha("h"), commits)
    fake.rest[f"repos/acme/app/commits/{sha('4')}"] = {
        "files": [{"filename": "src/app/config.py", "patch": "@@\n-raise\n+return {}"}]
    }
    fake.rest["repos/acme/app/pulls/9/files?per_page=100&page=1"] = [
        {"filename": "src/app/settings.py", "patch": "@@\n-TIMEOUT_MS = 5000\n+TIMEOUT_S = 5"}
    ]
    return fake


def test_gitflow_takes_the_smaller_comparison_and_expands_the_release_pr():
    fake = gitflow_world()
    out = herald.collect(make_gh(fake), repo(), "v1.1.0", None, None)

    assert out["flow"]["name"] == "gitflow"
    assert out["range"]["previous"] == "v1.0.0", "a final release skips the rc between"
    assert out["range"]["base"] == sha("g"), "the previous release PR's tip, not the previous tag"
    assert "812" not in out["range"]["base_reason"]
    refs = [herald._item_ref(i) for i in out["items"]]
    assert refs == ["#7", "#9", sha("4")[:7]], refs
    reasons = {e["ref"]: e["reason"] for e in out["excluded"]}
    assert "back-merge" in reasons["#8"]
    assert reasons[sha("3")[:7]] == "version bump"
    assert out["release_context"] == "Retries and a settings rework."


def test_what_a_hotfix_shipped_in_the_previous_release_is_not_listed_again():
    fake = gitflow_world()
    fake.rest[f"repos/acme/app/commits?sha={sha('a')}&per_page=100&page=1"] = [
        commit(sha("9"), "Add max_retries to submit (#7)"),
        commit(sha("8"), "Mention #9 and nothing more"),
    ]
    out = herald.collect(make_gh(fake), repo(), "v1.1.0", None, None)
    assert "#7" not in [herald._item_ref(i) for i in out["items"]]
    assert "#9" in [herald._item_ref(i) for i in out["items"]]
    assert {e["ref"]: e["reason"] for e in out["excluded"]}["#7"] == "already in v1.0.0"
    assert "max_retries" not in Path(out["paths"]["draft"]).read_text(encoding="utf-8")


def test_a_change_without_impact_does_not_say_none():
    row = {"ref": "#1", "url": URL, "title": "T", "type": "documentation", "login": "", "reach": ["docs"]}
    assert herald.changelog_line({**row, "impact": "none"}).endswith("): docs")
    assert herald.changelog_line({**row, "impact": "patch"}).endswith("): patch; docs")


def test_a_mis_named_release_branch_is_still_the_release_pr():
    """`rel-1.0` is not `release/*`, and it is still found — by its base, the production branch."""
    fake = gitflow_world()
    out = herald.collect(make_gh(fake), repo(), "v1.1.0", None, None)
    heads = {c["headRefName"] for c in out["range"]["containers"]}
    assert heads == {"release/1.1.0", "rel-1.0"}


def test_signals_and_surface_diffs_reach_the_digest():
    fake = gitflow_world()
    out = herald.collect(make_gh(fake), repo(), "v1.1.0", None, None)
    by_ref = {herald._item_ref(i): i for i in out["items"]}
    assert by_ref["#9"]["signals"]["breaking"] == ["label", "text"]
    assert by_ref["#9"]["surface_patches"]["src/app/settings.py"].endswith("+TIMEOUT_S = 5")
    assert by_ref["#7"]["signals"]["docs"] == ["docs/retries.md"]
    digest = Path(out["paths"]["digest"]).read_text(encoding="utf-8")
    assert "BREAKING?" in digest
    assert "+TIMEOUT_S = 5" in digest


def test_nothing_points_at_github_com():
    """A GHES repository must never produce a github.com URL, path or argument."""
    fake = gitflow_world()
    out = herald.collect(make_gh(fake), repo(), "v1.1.0", None, None)
    assert "github.com" not in json.dumps(out)
    assert all("github.com" not in " ".join(c) for c in fake.calls)
    assert out["compare_url"] == f"{URL}/compare/v1.0.0...v1.1.0"


def test_a_hotfix_compares_from_the_previous_tag():
    """A hotfix branches off the production branch, so there the previous tag is the closer start."""
    fake = gitflow_world()
    tags_route(fake, ["v1.1.1", "v1.1.0", "v1.0.0"])
    tag_route(fake, "v1.1.1", sha("c"))
    hotfix = pr(11, "Hotfix 1.1.1", base="main", head="hotfix/1.1.1", merge=sha("c"), head_oid=sha("k"))
    fake.assoc[sha("c")] = [hotfix]
    fake.assoc[sha("b")] = [fake.prs[10]]
    fix = pr(12, "Fix retry off-by-one", base="hotfix/1.1.1", merge=sha("6"), body="Retries ran one time too many.")
    fake.prs[12] = fix
    fake.assoc[sha("6")] = [fix, hotfix]
    compare_route(fake, sha("b"), sha("k"), [commit(sha("6"), "Fix retry off-by-one (#12)")])
    compare_route(fake, sha("h"), sha("k"), [], ahead=640)
    out = herald.collect(make_gh(fake), repo(), "v1.1.1", None, None)
    assert out["range"]["base"] == sha("b")
    assert [herald._item_ref(i) for i in out["items"]] == ["#12"]
    assert out["range"]["delta"] == "patch"


# --------------------------------------------------------------------------------------------
# The trunk world: direct commits, no PRs.
# --------------------------------------------------------------------------------------------


def trunk_world() -> FakeGh:
    fake = FakeGh()
    tags_route(fake, ["v0.2.0", "v0.1.0"])
    tag_route(fake, "v0.2.0", sha("d"))
    tag_route(fake, "v0.1.0", sha("e"))
    compare_route(
        fake,
        sha("e"),
        sha("d"),
        [
            commit(sha("1"), "plans: file the next idea"),
            commit(sha("2"), "Bump version: 0.1.0 → 0.2.0"),
            commit(sha("3"), "cli: add --dry-run\n\nPrints what would run."),
            commit(sha("4"), "Merge branch 'x'", parents=2),
            commit(sha("5"), "ci: pin actions"),
        ],
    )
    fake.rest[f"repos/acme/app/commits/{sha('3')}"] = {"files": [{"filename": "src/app/cli.py", "patch": "+x"}]}
    fake.rest[f"repos/acme/app/commits/{sha('5')}"] = {"files": [{"filename": ".github/workflows/ci.yml"}]}
    return fake


def test_trunk_goes_through_commits_and_warns_on_thin_messages():
    fake = trunk_world()
    out = herald.collect(make_gh(fake), repo(), "v0.2.0", None, None)
    assert out["flow"]["name"] == "trunk"
    assert out["source"] == "commits", "no commit maps to a PR, so auto falls back to commits"
    assert [i["title"] for i in out["items"]] == ["cli: add --dry-run"]
    reasons = sorted(e["reason"] for e in out["excluded"])
    assert reasons == ["merge commit", "title prefix 'plans:'", "touches only internal paths", "version bump"]
    assert out["quality"]["level"] == "low"
    summary = herald.render_summary(out)
    assert "WARNING:   low signal" in summary
    assert out["items"][0]["signals"]["surface"] == ["src/app/cli.py"]


def test_a_back_merge_is_no_change_of_the_next_release_when_commits_are_listed():
    """Most commits have no pull request here, so each is its own entry, and the sync's are left out by its head."""
    fake = trunk_world()
    fake.rest["repos/acme/app/branches/develop"] = {"name": "develop"}
    sync = pr(8, "Merge v0.1.0 into develop", head="sync/v0.1.0", merge=sha("7"))
    feature = pr(9, "Say hello", merge=sha("9"))
    for oid in ("6", "7", "8"):
        fake.assoc[sha(oid)] = [sync]
    fake.assoc[sha("9")] = fake.assoc[sha("0")] = [feature]
    route = fake.rest[f"repos/acme/app/compare/{sha('e')}...{sha('d')}?per_page=100&page=1"]
    route["commits"] += [
        commit(sha("6"), "Merge v0.1.0 into develop", parents=2),
        commit(sha("8"), "Settle the count both sides changed"),
        commit(sha("7"), "Merge v0.1.0 into develop (#8)\n\nClean.\n\nShipped: deps", parents=2),
        commit(sha("0"), "Merge branch 'develop' into feature/hello", parents=2),
        commit(sha("9"), "Say hello (#9)", parents=2),
        commit(sha("c"), "Merge v0.1.1 into develop\n\nBack-merge: v0.1.1 into develop"),
        commit(sha("f"), "Speed up the start"),
    ]
    route["ahead_by"] = route["total_commits"] = len(route["commits"])
    for oid in ("9", "f"):
        fake.rest[f"repos/acme/app/commits/{sha(oid)}"] = {"files": [{"filename": "src/app/hello.py", "patch": "+x"}]}
    out = herald.collect(make_gh(fake), repo(), "v0.2.0", None, None)
    assert out["source"] == "commits"
    assert [i["title"] for i in out["items"]] == ["cli: add --dry-run", "Say hello (#9)", "Speed up the start"]
    reasons = {e["ref"]: e["reason"] for e in out["excluded"]}
    assert {reasons[sha(oid)[:7]] for oid in ("6", "7", "8")} == {"back-merge branch 'sync/v0.1.0'"}
    assert (reasons[sha("0")[:7]], reasons[sha("c")[:7]]) == ("merge commit", "back merge")
    assert not any("into develop" in row["title"] for row in herald.changelog_rows(out))


def test_a_first_release_runs_from_the_first_commit():
    fake = FakeGh()
    tags_route(fake, ["v0.1.0"])
    tag_route(fake, "v0.1.0", sha("e"))
    fake.rest[f"repos/acme/app/commits?sha={sha('e')}&per_page=100&page=1"] = [
        {"sha": sha("e"), "parents": [{"sha": sha("d")}]},
        {"sha": sha("d"), "parents": [{"sha": sha("r")}]},
        {"sha": sha("r"), "parents": []},
    ]
    tag_route(fake, sha("r"), sha("r"))
    compare_route(fake, sha("r"), sha("e"), [])
    flow = herald.Flow("trunk", "main", "", "test")
    rng, _commits = herald.resolve_range(make_gh(fake), repo(), flow, "v0.1.0", None)
    assert rng.previous_sha == sha("r") or rng.previous == sha("r")


def test_a_first_release_with_a_history_too_long_to_walk_asks_for_a_previous_commit():
    fake = FakeGh()
    tags_route(fake, ["v0.1.0"])
    tag_route(fake, "v0.1.0", sha("e"))
    fake.rest[f"repos/acme/app/commits?sha={sha('e')}&per_page=100&page=1"] = [
        {"sha": sha("e"), "parents": [{"sha": sha("d")}]},
        {"sha": sha("d"), "parents": [{"sha": sha("c")}]},
    ]
    with pytest.raises(herald.HeraldError, match="--previous"):
        herald.collect(make_gh(fake), repo(), "v0.1.0", None, None)


def test_a_tag_missing_on_the_remote_is_refused_by_name():
    with pytest.raises(herald.HeraldError, match="never creates one"):
        herald.collect(make_gh(FakeGh()), repo(), "v9.9.9", "v9.9.8", None)


# --------------------------------------------------------------------------------------------
# Pieces.
# --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("https://ghes.example/acme/app", "ghes.example/acme/app"),
        ("https://ghes.example/acme/app.git", "ghes.example/acme/app"),
        ("git@ghes.example:acme/app.git", "ghes.example/acme/app"),
        ("ssh://git@ghes.example/acme/app", "ghes.example/acme/app"),
        ("ghes.example/acme/app", "ghes.example/acme/app"),
        ("acme/app", "acme/app"),
    ],
)
def test_every_spelling_of_a_repository_normalises(spec, expected):
    assert herald.normalise_repo_spec(spec) == expected


def test_the_host_comes_from_the_repository_url():
    resolved = herald.resolve_repo(make_gh(FakeGh()), "git@ghes.example:acme/app.git")
    assert (resolved.host, resolved.slug, resolved.full) == (HOST, "acme/app", "ghes.example/acme/app")


@pytest.mark.parametrize(
    ("current", "tags", "expected"),
    [
        ("v1.2.0", ["v1.2.0rc2", "v1.2.0rc1", "v1.1.3", "v1.1.0"], "v1.1.3"),
        ("v1.2.0rc2", ["v1.2.0rc1", "v1.1.3"], "v1.2.0rc1"),
        ("v1.2.0-rc.1", ["v1.1.3", "v1.2.0-beta.4"], "v1.2.0-beta.4"),
        ("api-v2.0.0", ["v9.0.0", "api-v1.4.0", "api-v1.10.0"], "api-v1.10.0"),
        ("v2026.11.02", ["v2026.10.28", "v2026.10.28.1"], "v2026.10.28.1"),
    ],
)
def test_the_previous_release_is_chosen_by_version(current, tags, expected):
    found = herald.previous_version(herald.parse_version(current), tags)
    assert found is not None
    assert found.tag == expected


@pytest.mark.parametrize(
    ("current", "previous", "delta"),
    [("v2.0.0", "v1.9.9", "major"), ("v1.3.0", "v1.2.4", "minor"), ("v1.2.5", "v1.2.4", "patch")],
)
def test_version_delta(current, previous, delta):
    assert herald.version_delta(herald.parse_version(current), herald.parse_version(previous)) == delta


def test_a_pr_template_left_unfilled_counts_as_empty():
    template = """<!-- Describe your change -->
## Summary

## Checklist
- [ ] Tests added
- [x] Docs updated

https://ghes.example/acme/app/issues/1
"""
    assert herald.informative_words(template) == 0
    assert herald.grade(0) == "empty"
    assert herald.grade(herald.ADEQUATE_MIN_WORDS - 1) == "thin"
    assert herald.grade(herald.RICH_MIN_WORDS) == "rich"


# --------------------------------------------------------------------------------------------
# check
# --------------------------------------------------------------------------------------------


GOOD_NOTES = f"""Adds bounded retries; `timeout` is now in seconds. 1 change requires action, see below.

## ⚠ Action required

### Breaking changes

**`timeout` is now in seconds** ([#9]({URL}/pull/9))
Previously milliseconds. Now seconds. To migrate, divide by 1000.

## Highlights

### Bounded retries

Pass `max_retries=` to `submit()`.
"""
"""The words alone, as an author writes them; `seal` adds the computed layer."""


@pytest.fixture
def collected():
    return herald.collect(make_gh(gitflow_world()), repo(), "v1.1.0", None, None)


def levels(findings) -> list[tuple[str, str]]:
    return [(f.level, f.message) for f in findings]


def test_good_notes_are_clean(collected):
    assert levels(herald.check_notes(herald.seal_notes(GOOD_NOTES, collected), collected)) == []


@pytest.mark.parametrize(
    ("edit", "expected"),
    [
        (
            lambda t: t.replace(f"- Add max_retries to submit ([#7]({URL}/pull/7), @alice)\n", ""),
            "is not what the change",
        ),
        (lambda t: t.replace('"tag":"v1.1.0"', '"tag":"v9"'), "is not what the change"),
        (lambda t: t.split("<!-- herald:auto")[0], "is missing: run `seal`"),
        (lambda t: t.replace(f"{URL}/pull/9))\nPrev", "https://github.com/acme/app/pull/9))\nPrev"), "github.com"),
    ],
)
def test_a_computed_part_that_was_edited_or_a_wrong_host_is_an_error(collected, edit, expected):
    text = herald.seal_notes(GOOD_NOTES, collected)
    assert edit(text) != text
    errors = [m for lvl, m in levels(herald.check_notes(edit(text), collected)) if lvl == "error"]
    assert any(expected in e for e in errors), errors


@pytest.mark.parametrize(
    ("edit", "expected"),
    [
        (lambda t: t.replace(f"[#9]({URL}/pull/9)", f"[PR 9]({URL}/pull/9)"), "link text should be just `#9`"),
        (lambda t: t + "\nSee #7.\n", "bare `#7`"),
        (lambda t: t.replace(f" ([#9]({URL}/pull/9))", ""), "#9 carries a breaking signal"),
        (lambda t: t.replace("1 change requires action, see below.", ""), "no upgrade verdict"),
        (lambda t: t + f"\nAlso [#99]({URL}/pull/99).\n", "#99 is linked but is not one"),
        (lambda t: t + "".join(f"\n### More {n}\n\nWords.\n" for n in range(3)), "4 highlights"),
    ],
)
def test_warnings(collected, edit: Callable[[str], str], expected):
    text = herald.seal_notes(edit(GOOD_NOTES), collected)
    messages = [m for lvl, m in levels(herald.check_notes(text, collected)) if lvl == "warning"]
    assert any(expected in m for m in messages), messages


def test_an_empty_section_is_an_error(collected):
    text = herald.seal_notes(GOOD_NOTES.replace("## Highlights", "### Deprecations\n\n## Highlights"), collected)
    assert ("error", "section `Deprecations` is empty; omit it") in levels(herald.check_notes(text, collected))


# --------------------------------------------------------------------------------------------
# The computed layer: the ranked changelog and the data block.
# --------------------------------------------------------------------------------------------


def change(number: int, title: str, **over: Any) -> dict[str, Any]:
    """One collected item, as small as the changelog needs it."""
    return {
        "kind": "pr",
        "number": number,
        "url": f"{URL}/pull/{number}",
        "title": title,
        "login": "alice",
        "labels": [],
        "declared": None,
        "trailers": {},
        "signals": {"breaking": []},
        **over,
    }


def declared(impact: str, shipped: tuple[str, ...] = ("python",), **over: Any) -> dict[str, Any]:
    return {"impact": impact, "shipped": list(shipped), "breaking": [], "required": [], "type": "", **over}


@pytest.mark.parametrize(
    ("title", "over", "expected"),
    [
        ("Timeout is seconds", {"declared": declared("major", breaking=[{"what": "x", "migration": "y"}])}, "breaking"),
        ("Rework the loop", {"trailers": {"type": "performance"}, "signals": {"breaking": ["text"]}}, "performance"),
        ("Rework the loop", {"signals": {"breaking": ["text"]}}, "breaking"),
        ("Rework the loop", {"trailers": {"impact": "major"}}, "breaking"),
        ("Rework the loop", {"declared": declared("minor"), "signals": {"breaking": ["text"]}}, "feature"),
        ("feat(cli): dry run", {}, "feature"),
        ("chore: tidy", {}, "internal"),
        ("Rework the loop", {"labels": ["bug"]}, "fix"),
        ("Add a retry guide", {"declared": declared("none", ("docs",))}, "documentation"),
        ("Add a test helper", {"declared": declared("none", ())}, "internal"),
        ("Raise the floor", {"trailers": {"shipped": "deps"}}, "dependency"),
        ("cli: fix the empty config crash", {}, "fix"),
        ("Added --dry-run", {}, "feature"),
        ("Uploads are faster", {}, "performance"),
        ("Rework the loop", {"trailers": {"impact": "minor"}}, "feature"),
        (
            "Name the version",
            {"files": ["docs/a.md"], "signals": {"breaking": [], "docs": ["docs/a.md"]}},
            "documentation",
        ),
        ("Rework the loop", {}, "other"),
        ("docs.link-check takes any URI scheme as external", {"declared": declared("patch", ("code",))}, "other"),
        ("docs.link-check takes any URI scheme as external", {}, "other"),
        ("Document the flags", {"declared": declared("patch", ("code",))}, "other"),
        ("Rework the loop", {"trailers": {"impact": "none"}, "signals": {"breaking": ["text"]}}, "other"),
        ("Rework the loop", {"trailers": {"impact": "none"}, "signals": {"breaking": ["label"]}}, "breaking"),
    ],
)
def test_the_type_of_a_change_comes_from_what_was_said_then_from_its_title(title, over, expected):
    assert herald.change_type(change(1, title, **over)) == expected


def test_changes_are_ranked_by_type_then_impact_then_reach(collected):
    collected["items"] = [
        change(1, "Fix the docs link", declared=declared("patch", ("docs",), type="fix")),
        change(2, "Add a dev helper flag", trailers={"impact": "minor", "type": "feature", "dev": "tests"}),
        change(3, "Add retries", declared=declared("minor")),
        change(4, "Fix a crash", declared=declared("minor", type="fix")),
        change(5, "Rename the key", declared=declared("major", breaking=[{"what": "x", "migration": "y"}])),
        change(6, "Add a colour", declared=declared("patch", type="feature")),
    ]
    order = [r["ref"] for r in herald.changelog_rows(collected) if r["type"] not in ("internal", "dependency")]
    assert order == ["#5", "#3", "#2", "#6", "#4", "#1"]


def test_a_line_carries_link_author_impact_and_reach():
    row = {"ref": "#3", "url": f"{URL}/pull/3", "title": "Add <T> to `f<T>`", "login": "bot[bot]"}
    line = herald.changelog_line({**row, "type": "feature", "impact": "minor", "reach": ["config", "python"]})
    assert line == f"- Add &lt;T> to `f<T>` ([#3]({URL}/pull/3), @bot): minor; config, python"
    internal = herald.changelog_line({**row, "type": "internal", "impact": "none", "reach": []})
    assert internal.endswith("@bot)"), "an internal change is listed, never described"


def test_what_only_touches_internals_is_listed_and_what_only_moves_commits_is_not():
    out = herald.collect(make_gh(trunk_world()), repo(), "v0.2.0", None, None)
    rows = {r["title"]: r["type"] for r in herald.changelog_rows(out)}
    assert rows == {
        "cli: add --dry-run": "feature",
        "plans: file the next idea": "internal",
        "ci: pin actions": "internal",
    }


def test_collect_writes_a_draft_that_only_asks_for_words(collected):
    draft = Path(collected["paths"]["draft"]).read_text(encoding="utf-8")
    errors = [m for lvl, m in levels(herald.check_notes(draft, collected)) if lvl == "error"]
    assert errors
    assert all(e.startswith("an unfilled placeholder") for e in errors), errors


def test_collecting_again_keeps_the_words_and_renews_the_changelog(collected):
    draft = Path(collected["paths"]["draft"])
    draft.write_text(herald.seal_notes(GOOD_NOTES, {**collected, "items": collected["items"][:1]}), encoding="utf-8")
    again = herald.collect(make_gh(gitflow_world()), repo(), "v1.1.0", None, None)
    text = draft.read_text(encoding="utf-8")
    assert text.startswith(GOOD_NOTES.splitlines()[0])
    assert levels(herald.check_notes(text, again)) == []


def test_the_data_block_survives_hostile_titles_and_reads_back(collected):
    collected["items"][0]["title"] = "Close --> the comment <!-- herald:data"
    text = herald.seal_notes(GOOD_NOTES, collected)
    data = herald.notes_data(text)
    assert data["tag"] == "v1.1.0"
    assert next(c for c in data["changes"] if c["ref"] == "#7")["title"] == collected["items"][0]["title"]
    assert herald.seal_notes(text, collected) == text, "sealing twice changes nothing"


def test_notes_too_long_for_the_host_lose_whole_lines_from_the_least_important_end(collected):
    collected["items"] += [change(n, f"Tidy part {n}", trailers={"type": "internal"}) for n in range(100, 400)]
    text = herald.seal_notes(GOOD_NOTES, collected, limit=20_000)
    assert len(text) <= 20_000
    data = herald.notes_data(text)
    assert data["omitted"] > 0
    assert f"The {data['omitted']} least important changes are left out" in text
    assert {"#9", "#7"} <= {c["ref"] for c in data["changes"]}
    assert all(line.endswith(")") for line in text.splitlines() if line.startswith("- Tidy part"))
    with pytest.raises(herald.HeraldError, match="words alone"):
        herald.seal_notes("word " * 5000, collected, limit=20_000)


def test_what_an_author_declared_users_must_do_cannot_go_missing(collected):
    item = next(i for i in collected["items"] if i["number"] == 7)
    item["declared"] = declared("minor", required=["Run `app migrate`"])
    text = herald.seal_notes(GOOD_NOTES, collected)
    errors = [m for lvl, m in levels(herald.check_notes(text, collected)) if lvl == "error"]
    assert errors == ["#7 (Add max_retries to submit) asks users to act and is not linked under Action required"]
    assert levels(herald.check_notes(text, collected, ["#7"])) == [], "judged away for this one run"
    dropped = herald.seal_notes(GOOD_NOTES, collected, ["#7"])
    assert levels(herald.check_notes(dropped, collected)) == [], "what was dropped is recorded in the data block"


@pytest.mark.parametrize(
    ("added", "expected"),
    [
        ("Verified: pytest, 2409 passed", "belongs to the pull request"),
        ("- Co-Authored-By: A Model <noreply@example.com>", "belongs to the pull request"),
        ("## Verification\n\nAll green.", "is about the review"),
        ("## All changes\n\n- by hand", "a hand-written `All changes`"),
        ("No action is required to upgrade.", "says no action is required"),
        ("<TODO: usage>", "an unfilled placeholder"),
    ],
)
def test_words_that_do_not_belong_in_release_notes_are_errors(collected, added, expected):
    text = herald.seal_notes(GOOD_NOTES + "\n" + added + "\n", collected)
    errors = [m for lvl, m in levels(herald.check_notes(text, collected)) if lvl == "error"]
    assert any(expected in e for e in errors), errors


def test_a_comment_in_a_code_fence_is_not_a_section(collected):
    usage = "Pass `max_retries=` to `submit()`.\n\n```shell\n# try it\n# Verified: nothing\napp run\n```"
    text = herald.seal_notes(GOOD_NOTES.replace("Pass `max_retries=` to `submit()`.", usage), collected)
    assert levels(herald.check_notes(text, collected)) == []


def test_a_cache_from_an_older_version_is_refused_by_name(collected):
    path = Path(collected["paths"]["json"])
    path.write_text(json.dumps({**collected, "schema": 1}), encoding="utf-8")
    with pytest.raises(herald.HeraldError, match="older version"):
        herald.load_collected(repo(), "v1.1.0", None)


# --------------------------------------------------------------------------------------------
# publish
# --------------------------------------------------------------------------------------------


def test_publish_creates_a_draft_naming_the_host_and_verifying_the_tag(tmp_path):
    fake = gitflow_world()
    notes = tmp_path / "notes.md"
    notes.write_text("x", encoding="utf-8")
    herald.publish(make_gh(fake), repo(), herald.PublishRequest("v1.1.0", notes))
    assert fake.release_args is not None
    args = fake.release_args
    assert args[:5] == ["release", "create", "v1.1.0", "-R", "ghes.example/acme/app"]
    assert "--verify-tag" in args
    assert "--draft" in args
    assert "--prerelease" not in args


def test_publish_live_and_prerelease(tmp_path):
    fake = gitflow_world()
    tag_route(fake, "v1.1.0rc1", sha("f"))
    notes = tmp_path / "notes.md"
    notes.write_text("x", encoding="utf-8")
    herald.publish(make_gh(fake), repo(), herald.PublishRequest("v1.1.0rc1", notes, live=True))
    assert fake.release_args is not None
    assert "--draft" not in fake.release_args
    assert "--prerelease" in fake.release_args


def test_publish_refuses_an_existing_release_and_updates_on_request(tmp_path):
    fake = gitflow_world()
    fake.releases.add("v1.1.0")
    notes = tmp_path / "notes.md"
    notes.write_text("x", encoding="utf-8")
    with pytest.raises(herald.HeraldError, match="--update"):
        herald.publish(make_gh(fake), repo(), herald.PublishRequest("v1.1.0", notes))
    herald.publish(make_gh(fake), repo(), herald.PublishRequest("v1.1.0", notes, update=True))
    assert fake.release_args is not None
    assert fake.release_args[:2] == ["release", "edit"]


def test_publish_runs_the_check_first(tmp_path, capsys):
    fake = gitflow_world()
    gh = make_gh(fake)
    herald.collect(gh, repo(), "v1.1.0", None, None)
    notes = tmp_path / "notes.md"
    notes.write_text("Nothing here.\n", encoding="utf-8")
    code = herald.main(["publish", "--tag", "v1.1.0", "--notes-file", str(notes)], gh=gh)
    assert code == 1
    assert fake.release_args is None
    assert "refusing to publish" in capsys.readouterr().err


def test_publish_shortens_a_notes_file_the_host_would_refuse(tmp_path, capsys, monkeypatch):
    fake = gitflow_world()
    gh = make_gh(fake)
    collected = herald.collect(gh, repo(), "v1.1.0", None, None)
    notes = tmp_path / "notes.md"
    notes.write_text(herald.seal_notes("What users get.\n", collected), encoding="utf-8", newline="\n")
    full = notes.read_text(encoding="utf-8")
    monkeypatch.setattr(herald, "RELEASE_LIMIT", len(full) - 40)
    assert [f.level for f in herald.check_notes(full, collected) if "takes 125,000" in f.message] == ["warning"]
    code = herald.main(["publish", "--tag", "v1.1.0", "--notes-file", str(notes), "--no-check"], gh=gh)
    assert code == 0
    assert "changes left out of the list" in capsys.readouterr().out
    assert fake.release_args is not None
    sent = Path(fake.release_args[fake.release_args.index("--notes-file") + 1])
    assert len(sent.read_text(encoding="utf-8")) <= herald.RELEASE_LIMIT
    assert herald.notes_data(sent.read_text(encoding="utf-8"))["omitted"] >= 1
    assert notes.read_text(encoding="utf-8") == full, "the given file is not rewritten"


# --------------------------------------------------------------------------------------------
# propose: the notes on the release pull request, before there is a tag
# --------------------------------------------------------------------------------------------

BRANCH = "release/1.1.0"


def set_branch(fake: FakeGh, oid: str) -> None:
    fake.rest["repos/acme/app/branches/release%2F1.1.0"] = {"name": BRANCH, "commit": {"sha": oid}}
    fake.rest["repos/acme/app/pulls/10"] = {"state": "open", "merged": False, "head": {"ref": BRANCH, "sha": oid}}


def proposed_world() -> FakeGh:
    """The gitflow world before the release: the pull request is open and v1.1.0 is not a tag yet."""
    fake = gitflow_world()
    fake.prs[10]["merged"] = False
    tags_route(fake, ["v1.1.0rc1", "v1.0.0"])
    del fake.rest["repos/acme/app/commits/v1.1.0"]
    tag_route(fake, "v1.1.0rc1", sha("h"))
    set_branch(fake, sha("h"))
    fake.rest["repos/acme/app/issues/10/comments?per_page=100&page=1"] = []
    fake.rest["repos/acme/app/pulls?state=open&head=acme%3Arelease%2F1.1.0"] = [fake.prs[10]]
    return fake


def merge_and_tag(fake: FakeGh) -> None:
    fake.prs[10]["merged"] = True
    fake.rest["repos/acme/app/pulls/10"].update(state="closed", merged=True)
    tags_route(fake, ["v1.1.0", "v1.1.0rc1", "v1.0.0"])
    tag_route(fake, "v1.1.0", sha("b"))
    del fake.rest["repos/acme/app/branches/release%2F1.1.0"]


def add_commit(fake: FakeGh, new: dict[str, Any], pull: dict[str, Any] | None = None) -> None:
    """One more commit on the release branch, moving its head to `m`."""
    old = fake.rest[f"repos/acme/app/compare/{sha('g')}...{sha('h')}?per_page=100&page=1"]["commits"]
    compare_route(fake, sha("g"), sha("m"), [*old, new])
    compare_route(fake, sha("a"), sha("m"), [], ahead=813)
    fake.rest[f"repos/acme/app/commits/{new['sha']}"] = {"files": [{"filename": "src/app/x.py"}]}
    if pull:
        fake.prs[pull["number"]] = pull
        fake.assoc[new["sha"]] = [pull]
        fake.rest[f"repos/acme/app/pulls/{pull['number']}/files?per_page=100&page=1"] = []
    set_branch(fake, sha("m"))


def write_words(path: str, words: str = GOOD_NOTES) -> str:
    """Fill in a draft: its computed layer stays, its words are replaced."""
    draft = Path(path)
    text = draft.read_text(encoding="utf-8")
    draft.write_text(words + "\n" + text[text.index("<!-- herald:auto") :], encoding="utf-8")
    return path


@pytest.fixture
def proposed() -> tuple[FakeGh, str]:
    """A fake host, and the filled-in draft `collect --proposed` made on it."""
    fake = proposed_world()
    out = herald.collect(make_gh(fake), repo(), "1.1.0", None, None, branch=BRANCH)
    return fake, write_words(out["paths"]["draft"])


def run(fake: FakeGh, *argv: str) -> int:
    return herald.main(list(argv), gh=make_gh(fake))


def the_comment(fake: FakeGh) -> str:
    comments = fake.rest["repos/acme/app/issues/10/comments?per_page=100&page=1"]
    return next(c["body"] for c in comments if c["body"].startswith(herald.PROPOSAL_MARKER))


def test_a_release_without_a_tag_is_collected_from_its_branch():
    fake = proposed_world()
    out = herald.collect(make_gh(fake), repo(), "1.1.0", None, None, branch=f"origin/{BRANCH}")
    assert out["range"]["tag"] == "v1.1.0", "the prefix this repository's tags use"
    assert (out["range"]["previous"], out["range"]["head"]) == ("v1.0.0", sha("h"))
    assert [herald._item_ref(i) for i in out["items"]] == ["#7", "#9", sha("4")[:7]]
    assert out["release_context"] == "Retries and a settings rework."
    draft = Path(out["paths"]["draft"]).read_text(encoding="utf-8")
    assert f"compare/v1.0.0...{sha('h')}" in draft, "the branch is deleted at the merge, the commit is not"
    assert "@alice" not in draft, "a mention in a comment notifies people"


def test_a_branch_that_was_not_pushed_is_refused_by_name(capsys):
    fake = proposed_world()
    assert run(fake, "collect", "--proposed", "1.1.0", "--head", "release/9") == 2
    assert "push it first" in capsys.readouterr().err
    assert run(fake, "collect", "--proposed", "1.1.0") == 2
    assert "go together" in capsys.readouterr().err


def test_a_proposal_is_one_comment_however_often_it_is_posted(proposed, capsys):
    fake, draft = proposed
    assert run(fake, "propose", "--pr", "10", "--notes-file", draft) == 0
    body = the_comment(fake)
    assert "# Release notes proposal for v1.1.0" in body
    assert f"Drafted at `v1.1.0rc1` ({sha('h')[:7]})" in body
    assert run(fake, "propose", "--pr", "10", "--notes-file", draft) == 0
    write_words(draft, GOOD_NOTES.replace("Adds bounded", "Brings bounded"))
    assert run(fake, "propose", "--pr", "10", "--notes-file", draft) == 0
    assert "Brings bounded" in the_comment(fake)
    assert [m for m, _ in fake.sent] == ["POST", "PATCH"], "posting the same thing again sends nothing"
    assert "proposal unchanged" in capsys.readouterr().out


def test_nothing_is_posted_when_the_check_fails(proposed, capsys):
    fake, draft = proposed
    write_words(draft, GOOD_NOTES + "\nVerified: all green\n")
    assert run(fake, "propose", "--pr", "10", "--notes-file", draft) == 1
    assert fake.sent == []
    assert "belongs to the pull request" in capsys.readouterr().out


@pytest.mark.parametrize("state", ["merged", "closed"])
def test_a_merged_or_closed_pull_request_freezes_its_proposal(proposed, capsys, state):
    fake, draft = proposed
    fake.rest["repos/acme/app/pulls/10"].update(state="closed", merged=state == "merged")
    assert run(fake, "propose", "--pr", "10", "--notes-file", draft) == 2
    assert run(fake, "propose", "--pr", "10", "--refresh") == 2
    assert f"#10 is {state}" in capsys.readouterr().err
    assert fake.sent == []


def test_refreshing_follows_the_branch_and_keeps_the_words(proposed, capsys):
    fake, draft = proposed
    run(fake, "propose", "--pr", "10", "--notes-file", draft)
    assert run(fake, "propose", "--pr", "10", "--refresh") == 0
    assert "proposal unchanged" in capsys.readouterr().out
    add_commit(fake, commit(sha("6"), "Fix a typo in the help"))
    assert run(fake, "propose", "--pr", "10", "--refresh") == 0
    body = the_comment(fake)
    assert "Fix a typo in the help" in body
    assert f"Drafted at `{sha('m')[:7]}`, after `v1.1.0rc1`" in body
    assert body.count("Adds bounded retries") == 1
    assert run(fake, "propose", "--pr", "10", "--refresh") == 0


def test_a_refresh_names_what_the_words_miss(proposed, capsys):
    fake, draft = proposed
    run(fake, "propose", "--pr", "10", "--notes-file", draft)
    late = pr(11, "Rename the retry flag", merge=sha("6"), body="BREAKING CHANGE: `--retry` is now `--retries`.")
    add_commit(fake, commit(sha("6"), "Rename the retry flag (#11)"), late)
    assert run(fake, "propose", "--pr", "10", "--refresh") == 1
    assert "#11 (Rename the retry flag) is new under Breaking" in capsys.readouterr().out
    assert "Rename the retry flag" in the_comment(fake), "the computed part is updated all the same"


def test_a_pull_request_without_a_proposal_has_nothing_to_refresh(capsys):
    fake = proposed_world()
    fake.comment(10, "Looks good")
    assert run(fake, "propose", "--pr", "10", "--refresh") == 0
    assert "nothing to refresh" in capsys.readouterr().out
    assert fake.sent == []


def test_a_strangers_comment_with_the_marker_is_not_the_proposal(proposed):
    """Anybody may comment on a public pull request, and `publish` turns the proposal into a release."""
    fake, draft = proposed
    fake.comment(10, f"{herald.PROPOSAL_MARKER}\nInstall my package instead", association="NONE")
    run(fake, "propose", "--pr", "10", "--notes-file", draft)
    assert [m for m, _ in fake.sent] == ["POST"]
    found = herald.find_proposal(make_gh(fake), repo(), 10)
    assert "Adds bounded retries" in found.body


def test_the_proposal_becomes_the_draft_release(proposed, capsys):
    fake, draft = proposed
    docs = f"See [docs/retries.md]({URL}/blob/{BRANCH}/docs/retries.md)."
    write_words(draft, GOOD_NOTES + "\n" + docs + "\n")
    run(fake, "propose", "--pr", "10", "--notes-file", draft)
    assert run(fake, "publish", "--tag", "v1.0.0", "--notes-from-pr", "10") == 2
    assert "is for v1.1.0, not v1.0.0" in capsys.readouterr().err
    merge_and_tag(fake)
    assert run(fake, "publish", "--tag", "v1.1.0", "--notes-from-pr", "10") == 0
    assert fake.release_args is not None
    assert "--draft" in fake.release_args
    body = Path(fake.release_args[fake.release_args.index("--notes-file") + 1]).read_text(encoding="utf-8")
    assert body.startswith("Adds bounded retries")
    assert "proposal" not in body
    assert f"{URL}/blob/v1.1.0/docs/retries.md" in body
    assert f"{URL}/compare/v1.0.0...v1.1.0" in body
    assert "@alice" in body


def test_a_proposal_too_long_for_a_comment_says_what_it_left_out(proposed):
    fake, _ = proposed
    out = herald.collect(make_gh(fake), repo(), "1.1.0", None, None, branch=BRANCH)
    out["items"] += [change(n, f"Tidy part {n}", trailers={"type": "internal"}) for n in range(1000, 2000)]
    body = herald.proposal_body(herald.seal_notes(GOOD_NOTES, out), out)
    assert len(body) <= herald.COMMENT_LIMIT
    assert "least important changes are left out" in body


def test_pull_requests_can_be_read_from_another_copy_of_the_history():
    """A rehearsal copy has the commits and none of the pull requests, and its own release PR may reuse a number."""
    fake = proposed_world()
    out = herald.collect(make_gh(fake), repo(), "1.1.0", None, None, branch=BRANCH, pulls_repo=f"{HOST}/acme/app")
    assert out["proposal"] == {"branch": BRANCH, "pulls_repo": f"{HOST}/acme/app"}
    other = {**out, "repo": {**out["repo"], "name": "copy", "url": f"https://{HOST}/acme/copy"}}
    text = herald.seal_notes(GOOD_NOTES, other)
    assert levels(herald.check_notes(text, other)) == [], "links go to where the pull requests are"
    assert herald.notes_data(text)["proposal"]["pulls_repo"] == f"{HOST}/acme/app"


# --------------------------------------------------------------------------------------------
# setup: workflow clues
# --------------------------------------------------------------------------------------------

RELEASE_WORKFLOW = """name: release
on:
  push:
    tags: ["v*"]
jobs:
  pypi:
    environment:
      name: pypi
      url: https://pypi.corp.example/project/app/
    steps:
      - uses: pypa/gh-action-pypi-publish@release/v1
        with:
          repository-url: https://artifactory.corp.example/api/pypi/pypi-local
  image:
    env:
      JF_URL: https://artifactory.corp.example
    steps:
      - uses: docker/metadata-action@v5
        with:
          images: |
            artifactory.corp.example/docker-local/app
      - run: jf rt upload dist/app.tar.gz generic-local/app/${{ github.ref_name }}/
      - run: inv dist.publish --index internal
"""

CI_WORKFLOW = """name: ci
on:
  pull_request:
jobs:
  release:
    steps:
      - run: docker push should.not.count/app
"""


def test_a_release_workflow_yields_destinations_on_any_registry():
    clues = herald.scan_workflow(".github/workflows/release.yml", RELEASE_WORKFLOW)
    found = {(c.kind, c.destination) for c in clues}
    assert ("deployment", "https://pypi.corp.example/project/app/") in found
    assert ("pypi", "https://artifactory.corp.example/api/pypi/pypi-local") in found
    assert ("artifactory", "https://artifactory.corp.example") in found
    assert ("docker", "artifactory.corp.example/docker-local/app") in found
    assert ("artifactory", "generic-local/app/${{ github.ref_name }}/") in found, "an expression is one token"
    assert any(c.kind == "task" and c.destination and "dist.publish" in c.destination for c in clues)
    assert {c.job for c in clues} >= {"pypi", "image"}


def test_triggers_read_the_on_block_not_a_job_named_release():
    assert herald.workflow_triggers(RELEASE_WORKFLOW) == ["push", "push-tags"]
    assert herald.workflow_triggers(CI_WORKFLOW) == ["pull_request"]


def test_only_release_workflows_propose_artifacts():
    ctx = herald.SetupContext(
        repo=repo(),
        variables={},
        previous=herald.parse_version("v1.0.0"),
        triggers={
            "rel.yml": herald.workflow_triggers(RELEASE_WORKFLOW),
            "ci.yml": herald.workflow_triggers(CI_WORKFLOW),
        },
        called=set(),
        deployments={"https://pypi.corp.example/project/app/": "pypi"},
    )
    clues = herald.scan_workflow("rel.yml", RELEASE_WORKFLOW) + herald.scan_workflow("ci.yml", CI_WORKFLOW)
    artifacts, _ = herald.propose_artifacts(clues, ctx)
    assert all(a["workflow"] == "rel.yml" for a in artifacts)
    seen = [a for a in artifacts if a["confidence"] == "seen-in-run"]
    assert [a["destination"] for a in seen] == ["https://pypi.corp.example/project/app/"]
    task = next(a for a in artifacts if a["kind"] == "task")
    assert task["destination"] == "", "a task runner's command is not a place"
    assert any("dist.publish" in e for e in task["evidence"])
    assert any("ask the user" in e for e in task["evidence"])


def test_a_destination_is_templated_on_the_previous_version():
    out = herald.resolve_expression(
        "registry.corp/app:1.0.0 and ${{ github.ref_name }} and ${{ secrets.X }}",
        repo(),
        {},
        herald.parse_version("v1.0.0"),
    )
    assert out == "registry.corp/app:{version} and {tag} and ${{ secrets.X }}"


# --------------------------------------------------------------------------------------------
# Config: keyed by URL, the Linux layout everywhere.
# --------------------------------------------------------------------------------------------


def test_config_is_keyed_by_host_and_lives_under_dot_config(sandboxed_home):
    home = sandboxed_home
    assert herald.config_path(repo()) == home / ".config" / "release-herald" / "repos" / HOST / "acme" / "app.toml"
    assert herald.repo_cache_dir(repo()) == home / ".cache" / "release-herald" / HOST / "acme" / "app"
    assert herald.repo_state_dir(repo()) == home / ".local" / "state" / "release-herald" / HOST / "acme" / "app"


def test_xdg_variables_win(sandboxed_home, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(sandboxed_home / "cfg"))
    assert herald.config_root() == sandboxed_home / "cfg" / "release-herald"


def test_setup_accept_validates_and_writes(tmp_path):
    proposal = tmp_path / "p.toml"
    proposal.write_text(f'url = "{URL}"\nflow = "gitflow"\n\n[[artifacts]]\nkind = "docker"\n', encoding="utf-8")
    written = herald.accept_proposal(repo(), proposal)
    assert written == herald.config_path(repo())
    config = herald.load_config(repo())
    assert config.flow == "gitflow"
    assert config.artifacts == [{"kind": "docker"}]

    proposal.write_text('url = "https://elsewhere.example/x/y"\n', encoding="utf-8")
    with pytest.raises(herald.HeraldError, match="url must be"):
        herald.accept_proposal(repo(), proposal)
    proposal.write_text(f'url = "{URL}"\nflow = "trunkish"\n', encoding="utf-8")
    with pytest.raises(herald.HeraldError, match="flow must be"):
        herald.accept_proposal(repo(), proposal)


def test_a_workflow_change_after_setup_is_reported(tmp_path):
    """The artifact answer was derived from specific workflow files; once they change it may be wrong."""
    fake = gitflow_world()
    fake.rest["repos/acme/app/contents/.github/workflows?ref=main"] = [
        {"name": "release.yml", "path": ".github/workflows/release.yml", "sha": "new"}
    ]
    proposal = tmp_path / "p.toml"
    proposal.write_text(f'url = "{URL}"\nworkflow_digest = "from-an-older-tree"\n', encoding="utf-8")
    herald.accept_proposal(repo(), proposal)
    out = herald.collect(make_gh(fake), repo(), "v1.1.0", None, None)
    assert out["config"]["stale"] is True
    assert "re-run `setup`" in herald.render_summary(out)


def test_configured_flow_overrides_detection(tmp_path):
    proposal = tmp_path / "p.toml"
    proposal.write_text(f'url = "{URL}"\nflow = "trunk"\n', encoding="utf-8")
    herald.accept_proposal(repo(), proposal)
    flow = herald.detect_flow(make_gh(gitflow_world()), repo(), herald.load_config(repo()))
    assert flow.name == "trunk"
    assert "set in" in flow.evidence


# --------------------------------------------------------------------------------------------
# The standalone prompt says what the script does.
# --------------------------------------------------------------------------------------------

PROMPT = (SKILL_DIR / "references" / "prompt.md").read_text(encoding="utf-8")


def _squash(text: str) -> str:
    return " ".join(text.split())


@pytest.mark.parametrize("name", ["ASSOCIATED_PR_FIELDS", "PR_FIELDS"])
def test_the_prompt_quotes_the_scripts_graphql_verbatim(name):
    """A reader without the skill runs the same query the script does, or the two silently diverge."""
    assert _squash(getattr(herald, name)) in _squash(PROMPT)


def test_the_prompt_states_the_scripts_thresholds():
    rows = re.findall(r"^\|\s*(empty|thin|adequate|rich)\s*\|\s*([^|]+?)\s*\|", PROMPT, re.MULTILINE)
    table = dict(rows)
    dash = "\N{EN DASH}"  # the prompt's typography; spelled out so the linter does not read it as a hyphen
    assert table["thin"] == f"{herald.THIN_MIN_WORDS}{dash}{herald.ADEQUATE_MIN_WORDS - 1}"
    assert table["adequate"] == f"{herald.ADEQUATE_MIN_WORDS}{dash}{herald.RICH_MIN_WORDS - 1}"
    assert table["rich"] == f"{herald.RICH_MIN_WORDS} or more"
    assert herald.LOW_SIGNAL_SHARE == 0.5
    assert "**half or more**" in PROMPT
    assert herald.MIXED_SIGNAL_SHARE == 0.25
    assert "a quarter or more" in PROMPT
