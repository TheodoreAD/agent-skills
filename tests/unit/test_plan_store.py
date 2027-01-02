"""Routing and lifecycle gate for `skills/plan-conveyor/scripts/plans.py`.

The script decides where a plan file is written, and one of its answers is "inside a repo you do not
own" — so the routing table is the part worth a test rather than an eyeball. Everything here runs
against a fake `$HOME` and a fake projects root: the real config, the real store and the real
`~/projects` are never read or written.
"""

import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "skills" / "plan-conveyor" / "scripts" / "plans.py"


def _load():
    # The script is a standalone CLI, not an importable package — load it by path, once.
    spec = importlib.util.spec_from_file_location("plans_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


plans = _load()


@dataclass
class Workspace:
    home: Path
    projects: Path
    store: Path
    sensitive: Path
    config: Path
    personal: Path
    client: Path


EMPTY_REPO: list[Path] = []  # the `.git` that every test repository starts as a copy of


@pytest.fixture(scope="module", autouse=True)
def _empty_repo(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Built once: starting git takes 50 ms and more on Windows, and this file makes a thousand repositories.
    Without anybody's global settings, as under the tests' own `HOME`."""
    base = tmp_path_factory.mktemp("empty-repo")
    env = os.environ | {"GIT_CONFIG_GLOBAL": os.devnull}
    for words in (["init", "-q"], ["config", "user.name", "Test"], ["config", "user.email", "test@example.com"]):
        subprocess.run(["git", *words], cwd=base, env=env, check=True)
    EMPTY_REPO[:] = [base / ".git"]


def make_repo(path: Path) -> Path:
    shutil.copytree(EMPTY_REPO[0], path / ".git")
    with (path / ".git" / "config").open("a", encoding="utf-8", newline="\n") as config:
        config.write(
            f'[remote "origin"]\n\turl = git@example.com:x/{path.name}.git\n'
            "\tfetch = +refs/heads/*:refs/remotes/origin/*\n"
        )
    return path


def test_a_repository_for_a_test_starts_no_program(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    with monkeypatch.context() as patched:
        patched.setattr(subprocess, "Popen", lambda *_, **__: pytest.fail("a program was started"))
        made = make_repo(tmp_path / "pantry")
    asked = ["git", "-C", str(made), "remote", "get-url", "origin"]
    url = subprocess.run(asked, capture_output=True, text=True, check=True).stdout.strip()
    assert url == "git@example.com:x/pantry.git"


def commit(repo: Path, name: str, text: str) -> Path:
    path = repo / name
    path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "add", name], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", f"add {name}"], cwd=repo, check=True)
    return path


@pytest.fixture
def ws(tmp_path, monkeypatch):
    """A fake machine: $HOME, a projects root with a personal and a deep client repo, no config."""
    home = tmp_path / "home"
    projects = home / "projects"
    (home / ".config").mkdir(parents=True)
    # Both variables, because `expanduser` reads `HOME` on POSIX and `USERPROFILE` on Windows —
    # read from `ntpath` 2026-09-04. Setting only the first leaves a Windows run writing the
    # config and both stores into the real profile, once per test.
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    # The conversation ledgers live under the state directory, which would otherwise be the real one.
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.delenv("PLANS_HOME", raising=False)
    monkeypatch.delenv("PLANS_SENSITIVE_HOME", raising=False)
    # The real session's transcript lives in the real ~/.claude and would otherwise be found by the
    # session anchor, making every test depend on where the suite happens to be run from.
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    config = home / ".config" / "plan-conveyor" / "config.toml"
    # Both prefixes cleared: a shell exporting either would otherwise decide the session anchor or
    # the device for every test, and the legacy name is still read as a fallback.
    for prefix in ("PLAN_CONVEYOR_", "PLAN_DOCS_"):
        monkeypatch.delenv(f"{prefix}SESSION_REPO", raising=False)
        monkeypatch.delenv(f"{prefix}DEVICE", raising=False)
    monkeypatch.setenv("PLAN_CONVEYOR_CONFIG", str(config))
    return Workspace(
        home=home,
        projects=projects,
        # The two halves of the store. `client.com-bitbucket` is not a public root, so every plan
        # for the client repo below lands in the sensitive one — the split is the default, not an
        # opt-in, and a test writing a client plan into `store` would be testing the wrong tier.
        store=home / "plans",
        sensitive=home / "plans-sensitive",
        config=config,
        # depth 1, the ordinary case; depth 3, the Bitbucket project/repo hierarchy the store
        # layout has to mirror rather than flatten.
        personal=make_repo(projects / "github.com-personal" / "agent-skills"),
        client=make_repo(projects / "client.com-bitbucket" / "team" / "api"),
    )


def write_config(ws: Workspace, body: str, *, onboarded: bool = True) -> None:
    """A config for the fake machine. Onboarded by default: the publishing commands refuse on a
    machine whose onboarding is unfinished, and only the tests about onboarding want that."""
    ws.config.parent.mkdir(parents=True, exist_ok=True)
    stamp = 'onboarded = "2026-01-01"\n' if onboarded else ""
    # `as_posix()`: a Windows path in a TOML basic string is a run of escapes (`\U` is a unicode
    # escape), and the first Windows run failed 100 tests on exactly that line.
    ws.config.write_text(
        f'projects_root = "{ws.projects.as_posix()}"\nstore = "{ws.store.as_posix()}"\n{stamp}{body}',
        encoding="utf-8",
    )


def route(path: Path):
    return plans.resolve(path, plans.load_config())


# --------------------------------------------------------------------------------------------
# config parsing


@pytest.mark.parametrize(
    ("value", "read", "write"),
    [
        ("repo", ("repo",), "repo"),
        ("store", ("store",), "store"),
        ("both", ("repo", "store"), "repo"),
        ({"mode": "both", "write": "store"}, ("repo", "store"), "store"),
    ],
)
def test_parse_rule_shapes(value, read, write):
    rule = plans.parse_rule(value, "repos.x")
    assert rule.read == read
    assert rule.write == write


@pytest.mark.parametrize(
    "value",
    [
        "central",  # not one of the three modes
        {"mode": "repo", "write": "store"},  # writing somewhere the mode never reads
        {"mode": "repo", "when": "friday"},  # unknown field, so a silently ignored intent
        7,
    ],
)
def test_parse_rule_rejects(value):
    with pytest.raises(plans.PlanError):
        plans.parse_rule(value, "repos.x")


def test_plans_home_env_beats_config_store(ws, monkeypatch):
    write_config(ws, "")
    monkeypatch.setenv("PLANS_HOME", str(ws.home / "elsewhere"))
    cfg = plans.load_config()
    assert cfg.store.path == ws.home / "elsewhere"
    assert cfg.store.source == "$PLANS_HOME"


# --------------------------------------------------------------------------------------------
# routing


def test_no_config_at_all_needs_a_decision(ws):
    routing = route(ws.client)
    assert routing.verdict == "needs-decision"
    assert "no config file" in routing.reason
    assert plans.main(["where", "--path", str(ws.client)]) == plans.NEEDS_DECISION


@pytest.mark.parametrize(
    "flags",
    [
        [],
        # The two routes that never consult a verdict. `--for` is the one that filed a personal
        # repo's plan into the sensitive tier while a rename had moved the config (2026-09-27).
        ["--for", "github.com-personal/agent-skills"],
        ["--unscoped"],
    ],
)
def test_no_config_refuses_every_new(ws, flags):
    assert plans.main(["new", "orphan", *flags, "--path", str(ws.client)]) == plans.NEEDS_DECISION
    assert not ws.store.exists()
    assert not ws.sensitive.exists()


def test_unmatched_repo_needs_a_decision_even_with_a_config(ws):
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    routing = route(ws.client)
    assert routing.verdict == "needs-decision"
    assert "no rule matches" in routing.reason


def test_root_rule_routes_personal_repo_to_itself(ws):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    routing = route(ws.personal)
    assert routing.verdict == "ok"
    assert routing.source == 'roots entry "github.com-personal"'
    assert routing.write_dir == ws.personal / "plans"


def test_default_routes_client_repo_to_the_mirrored_store_path(ws):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    routing = route(ws.client)
    assert routing.verdict == "ok"
    # Mirrored at full depth: a fixed "<root>/<repo>" rule would lose the `team` level.
    assert routing.write_dir == ws.sensitive / "client.com-bitbucket" / "team" / "api"


def test_repo_entry_beats_root_entry(ws):
    write_config(
        ws,
        'default = "store"\n'
        '[roots]\n"github.com-personal" = "repo"\n'
        '[repos]\n"github.com-personal/agent-skills" = { mode = "both", write = "store" }\n',
    )
    routing = route(ws.personal)
    assert routing.source == 'repos entry "github.com-personal/agent-skills"'
    assert [where for where, _ in routing.read_dirs()] == ["repo", "store"]
    assert routing.write_dir == ws.store / "github.com-personal" / "agent-skills"


def test_routing_is_the_same_from_a_subdirectory(ws):
    write_config(ws, 'default = "store"\n')
    nested = ws.client / "src" / "deep"
    nested.mkdir(parents=True)
    assert route(nested).write_dir == route(ws.client).write_dir


def test_repo_outside_projects_root_needs_a_decision(ws, tmp_path):
    write_config(ws, 'default = "store"\n')
    stray = make_repo(tmp_path / "stray")
    routing = route(stray)
    assert routing.verdict == "needs-decision"
    assert "not under projects_root" in routing.reason


def test_non_repo_directory_needs_a_decision(ws):
    loose = ws.home / "notes"
    loose.mkdir()
    assert route(loose).verdict == "needs-decision"


# --------------------------------------------------------------------------------------------
# creating, listing, moving


def test_new_writes_into_the_store_with_the_repository_identity(ws, capsys):
    """`repo:` records which repository, not how one clone reached it: the ssh and https clones of one
    repository write the same string, which is also the link table's key (decided 2026-09-28)."""
    write_config(ws, 'default = "store"\n')
    assert plans.main(["new", "store-routing", "--path", str(ws.client)]) == 0
    out = capsys.readouterr().out
    created = Path(out.splitlines()[0].split(": ", 1)[1])
    assert created.parent == ws.sensitive / "client.com-bitbucket" / "team" / "api"
    front = plans.parse_frontmatter(created.read_text(encoding="utf-8"))
    assert front["status"] == "idea"
    assert front["repo"] == "example.com/x/api"
    # The first store write records the folder it used, so the next clone of the repo finds it.
    assert "linked:  example.com/x/api -> client.com-bitbucket/team/api" in out
    stores = plans.load_config().stores()
    assert plans.read_links(stores[-1]).entries == {"example.com/x/api": "client.com-bitbucket/team/api"}


def test_new_in_a_repo_route_omits_the_repo_field(ws, capsys, monkeypatch):
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    monkeypatch.chdir(ws.personal)  # a repo-routed create is only allowed from inside that repo
    assert plans.main(["new", "trigger-eval", "--path", str(ws.personal)]) == 0
    created = Path(capsys.readouterr().out.splitlines()[0].split(": ", 1)[1])
    assert created.parent == ws.personal / "plans"
    # Location already says which repo it is; a second source of truth is a second thing to rot.
    assert "repo:" not in created.read_text(encoding="utf-8")


def made(capsys) -> str:
    return Path(capsys.readouterr().out.splitlines()[0].split(": ", 1)[1]).read_text(encoding="utf-8")


def test_new_with_a_body_writes_the_finished_plan(ws, capsys):
    write_config(ws, 'default = "store"\n')
    body = '# Retry on a timeout\r\n\r\n## Context\r\n\r\nIt costs $5 and says "no".\r\n'
    assert plans.main(["new", "retry", "--status", "In-Progress", "--body", body, "--path", str(ws.client)]) == 0
    text = made(capsys)
    assert plans.parse_frontmatter(text)["status"] == "in-progress"
    assert text.endswith('---\n\n# Retry on a timeout\n\n## Context\n\nIt costs $5 and says "no".\n')


def test_a_body_without_a_title_gets_the_topics(ws, capsys):
    write_config(ws, 'default = "store"\n')
    assert plans.main(["new", "retry-on-timeout", "--body", "It gives up.", "--path", str(ws.client)]) == 0
    assert made(capsys).endswith("---\n\n# Retry on timeout\n\nIt gives up.\n")


def test_a_filed_plan_with_a_body_keeps_its_provenance_and_asks_for_no_evidence(ws, capsys, monkeypatch):
    write_config(ws, 'default = "store"\n')
    monkeypatch.chdir(ws.personal)
    assert plans.main(["new", "retry", "--for", str(ws.client), "--body", "## Evidence\n\nTried twice."]) == 0
    out = capsys.readouterr().out
    text = Path(out.splitlines()[0].split(": ", 1)[1]).read_text(encoding="utf-8")
    assert "source_moment:" in text
    assert text.count("## Evidence") == 1
    assert "write the plan" not in out


@pytest.mark.parametrize(
    ("flags", "why"),
    [
        (["--body", " \n"], "empty"),
        (["--body", "---\nstatus: idea\n---\n\n# A"], "frontmatter"),
        (["--status", "planned", "--body", "[NEEDS CLARIFICATION: which?]"], "which?"),
        (["--status", "queued"], "is not a status"),
    ],
)
def test_new_refuses_before_it_writes(ws, capsys, flags, why):
    write_config(ws, 'default = "store"\n')
    assert plans.main(["new", "retry", *flags, "--path", str(ws.client)]) == 1
    assert why in capsys.readouterr().err
    assert not list(ws.home.rglob("*-retry.md"))


def test_a_body_that_replaces_a_plan_says_so_under_its_title(ws, capsys):
    write_config(ws, 'default = "store"\n')
    assert plans.main(["new", "first", "--path", str(ws.client)]) == 0
    capsys.readouterr()
    body = "The other way."
    assert plans.main(["new", "second", "--supersedes", "first", "--body", body, "--path", str(ws.client)]) == 0
    assert f"# Second\n\nSupersedes `{plans.today()}-first.md`.\n\nThe other way.\n" in made(capsys)


def test_new_refuses_a_second_file_for_the_same_topic(ws):
    write_config(ws, 'default = "store"\n')
    assert plans.main(["new", "store-routing", "--path", str(ws.client)]) == 0
    assert plans.main(["new", "store-routing", "--path", str(ws.client)]) == 1


def test_new_rejects_a_non_kebab_topic(ws):
    write_config(ws, 'default = "store"\n')
    assert plans.main(["new", "Store Routing", "--path", str(ws.client)]) == 1


def test_list_reads_both_directories_in_both_mode(ws, capsys):
    write_config(ws, '[repos]\n"client.com-bitbucket/team/api" = { mode = "both", write = "store" }\n')
    (ws.client / "plans").mkdir()
    (ws.client / "plans" / "2026-01-01-old.md").write_text(
        "---\nstatus: landed\nupdated: 2026-01-02\n---\n\n## Context\n", encoding="utf-8"
    )
    plans.main(["new", "new-thing", "--path", str(ws.client)])
    capsys.readouterr()
    assert plans.main(["list", "--all", "--path", str(ws.client)]) == 0
    out = capsys.readouterr().out
    assert "2026-01-01-old.md" in out  # the repo's own plans/
    assert "new-thing.md" in out  # the store mirror this repo also writes to
    assert "idea (1)" in out
    assert "landed (1)" in out


def test_a_landed_plan_is_hidden_from_the_rows_but_never_silently(ws, capsys):
    """`plans/` is a working set that empties out, so a terminal plan still sitting in one is a
    retirement owed — the count says so in a line even when nothing open is left to list."""
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-done.md", "status: landed\nupdated: 2026-01-01")

    assert plans.main(["list", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "(no open plans)" in out
    assert "2026-01-01-done.md" not in out
    assert "1 plan(s) at a terminal status await retirement" in out

    assert plans.main(["list", "--all", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "2026-01-01-done.md" in out
    assert "await retirement" not in out  # --all already shows them; the nudge would be noise


def test_move_relocates_and_stamps_the_repo_field(ws, capsys):
    write_config(ws, '[repos]\n"client.com-bitbucket/team/api" = { mode = "both", write = "store" }\n')
    source = ws.client / "plans" / "2026-01-01-old.md"
    source.parent.mkdir()
    source.write_text("---\nstatus: idea\nupdated: 2026-01-02\n---\n\n## Context\n", encoding="utf-8")
    assert plans.main(["move", "2026-01-01-old.md", "--to", "store", "--path", str(ws.client)]) == 0
    capsys.readouterr()
    moved = ws.sensitive / "client.com-bitbucket" / "team" / "api" / "2026-01-01-old.md"
    assert not source.exists()
    assert plans.parse_frontmatter(moved.read_text(encoding="utf-8"))["repo"] == "example.com/x/api"


def test_moving_a_plan_to_where_it_already_is_reports_a_no_op(ws, capsys):
    """The plan is its own destination, so an exists() check placed first refused it as a clash."""
    write_config(ws, '[repos]\n"client.com-bitbucket/team/api" = { mode = "both", write = "store" }\n')
    source = ws.client / "plans" / "2026-01-01-old.md"
    source.parent.mkdir()
    text = "---\nstatus: idea\nupdated: 2026-01-02\n---\n\n## Context\n"
    source.write_text(text, encoding="utf-8")
    assert plans.main(["move", "2026-01-01-old.md", "--to", "repo", "--path", str(ws.client)]) == 0
    assert "unchanged:" in capsys.readouterr().out
    assert source.read_text(encoding="utf-8") == text


def test_moving_back_to_the_repo_drops_the_repo_field(ws, capsys):
    """The round trip, which is the path no single command performs.

    `--to store` adds `repo:` because the store mirror's location no longer names the origin;
    coming back, the location says it again, so the key is drift rather than information.
    """
    write_config(ws, '[repos]\n"client.com-bitbucket/team/api" = { mode = "both", write = "store" }\n')
    source = ws.client / "plans" / "2026-01-01-old.md"
    source.parent.mkdir()
    source.write_text("---\nstatus: idea\nupdated: 2026-01-02\n---\n\n## Context\n", encoding="utf-8")
    assert plans.main(["move", "2026-01-01-old.md", "--to", "store", "--path", str(ws.client)]) == 0
    assert plans.main(["move", "2026-01-01-old.md", "--to", "repo", "--path", str(ws.client)]) == 0
    capsys.readouterr()
    assert "repo" not in plans.parse_frontmatter(source.read_text(encoding="utf-8"))
    assert "## Context" in source.read_text(encoding="utf-8")


def test_strip_frontmatter_key_leaves_the_body_and_a_fenceless_file_alone():
    """Two ways the naive version would corrupt a file rather than edit it."""
    body_line = "---\nstatus: idea\n---\n\nrepo: this is prose, not frontmatter\n"
    assert plans.strip_frontmatter_key(body_line, "repo") == body_line
    unfenced = "status: idea\nrepo: x\n\n## Context\n"
    assert plans.strip_frontmatter_key(unfenced, "repo") == unfenced
    no_close = "---\nstatus: idea\nrepo: x\n"
    assert plans.strip_frontmatter_key(no_close, "repo") == no_close


# --------------------------------------------------------------------------------------------
# the listing, at each scope


def plan(directory: Path, name: str, front: str, body: str = "") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(f"---\n{front}\n---\n\n## Context\n{body}", encoding="utf-8")
    return path


def test_family_scope_spans_repos_and_hides_finished_plans(ws, capsys):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-open.md", "status: idea\nupdated: 2026-01-01")
    plan(
        ws.sensitive / "client.com-bitbucket" / "team" / "api",
        "2026-01-02-shipped.md",
        "status: landed\nupdated: 2026-01-02",
    )

    assert plans.main(["list", "--scope", "family", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "2026-01-01-open.md" in out
    assert "2026-01-02-shipped.md" not in out  # terminal statuses are not open work

    plans.main(["list", "--scope", "family", "--all", "--path", str(ws.personal)])
    assert "2026-01-02-shipped.md" in capsys.readouterr().out


def test_family_scope_sees_a_repo_no_routing_rule_covers(ws, capsys):
    """Discovery must not depend on the config being complete — the unrouted repo is exactly the one
    whose backlog would otherwise stay invisible."""
    write_config(ws, "")
    plan(ws.personal / "plans", "2026-01-01-orphan.md", "status: idea\nupdated: 2026-01-01")
    assert plans.main(["where", "--path", str(ws.personal)]) == plans.NEEDS_DECISION
    capsys.readouterr()

    assert plans.main(["list", "--scope", "family", "--path", str(ws.personal)]) == 0
    assert "2026-01-01-orphan.md" in capsys.readouterr().out


def test_repo_scope_reads_the_store_mirror_and_unscoped_whatever_the_route_says(ws, capsys):
    """The regression this scope exists for: under a `mode = "repo"` root, routing named only the
    repo's own directory, so an unscoped plan was unreachable from every repo on the machine."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-committed.md", "status: idea\nupdated: 2026-01-01")
    mirror = ws.store / "github.com-personal" / "agent-skills"
    plan(mirror, "2026-01-02-left-behind.md", "status: idea\nupdated: 2026-01-02")
    plan(ws.store / "_unscoped", "2026-01-03-homeless.md", "status: idea\nupdated: 2026-01-03")

    assert plans.main(["list", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "scope:   repo (auto)" in out
    assert "2026-01-01-committed.md" in out
    assert "2026-01-02-left-behind.md" in out
    assert "2026-01-03-homeless.md" in out


def test_scope_falls_back_to_family_outside_a_repo_and_inside_the_store(ws, capsys):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-open.md", "status: idea\nupdated: 2026-01-01")
    outside = ws.home / "elsewhere"
    outside.mkdir()

    assert plans.main(["list", "--path", str(outside)]) == 0
    assert "scope:   family (auto)" in capsys.readouterr().out

    # The store is itself a git repository, so `resolve` finds a root there — but it is not a
    # project, and a session that has cd'd into it is asking about everything.
    make_repo(ws.store)
    assert plans.main(["list", "--path", str(ws.store)]) == 0
    assert "scope:   family (auto)" in capsys.readouterr().out


def test_the_idea_tier_is_capped_and_the_live_tiers_never_are(ws, capsys):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n[view]\nidea_limit = 2\n')
    for day in range(1, 6):
        plan(ws.personal / "plans", f"2026-01-0{day}-idea.md", f"status: idea\nupdated: 2026-01-0{day}")
    for day in range(6, 9):
        plan(ws.personal / "plans", f"2026-01-0{day}-live.md", f"status: in-progress\nupdated: 2026-01-0{day}")

    assert plans.main(["list", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "idea (5, showing 2)" in out
    assert "in-progress (3)" in out  # no cap, and no "showing"
    assert "3 idea(s) not shown" in out
    # Newest kept: an idea nobody has touched is the row a cap may drop.
    assert "2026-01-05-idea.md" in out
    assert "2026-01-01-idea.md" not in out

    assert plans.main(["list", "--limit", "0", "--path", str(ws.personal)]) == 0
    assert "2026-01-01-idea.md" in capsys.readouterr().out


def test_stale_filters_by_age_and_keeps_an_unstamped_plan(ws, capsys):
    """A plan with no `updated` stamp is drift; treating it as fresh would hide the file most likely
    to have been abandoned."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-ancient.md", "status: idea\nupdated: 2026-01-01")
    plan(ws.personal / "plans", "2099-01-01-fresh.md", "status: idea\nupdated: 2099-01-01")
    plan(ws.personal / "plans", "2026-01-01-unstamped.md", "status: idea")

    assert plans.main(["list", "--stale", "30", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "2026-01-01-ancient.md" in out
    assert "2026-01-01-unstamped.md" in out
    assert "2099-01-01-fresh.md" not in out


def test_since_and_stale_treat_an_unstamped_plan_oppositely(ws, capsys):
    """Not an inconsistency — the questions are opposites. "What has nobody touched" must surface a
    file with no evidence of being touched; "what moved this week" must not claim one moved."""
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-old.md", "status: idea\nupdated: 2026-01-01")
    plan(ws.personal / "plans", "2026-06-01-recent.md", "status: idea\nupdated: 2026-06-01")
    plan(ws.personal / "plans", "2026-01-01-unstamped.md", "status: idea")

    assert plans.main(["list", "--since", "2026-05-01", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "2026-06-01-recent.md" in out
    assert "2026-01-01-old.md" not in out
    assert "2026-01-01-unstamped.md" not in out  # nothing says it moved

    assert plans.main(["list", "--stale", "30", "--path", str(ws.personal)]) == 0
    assert "2026-01-01-unstamped.md" in capsys.readouterr().out  # nothing says it did not


def test_since_rejects_a_date_that_is_not_iso(ws):
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    with pytest.raises(SystemExit):  # argparse rejects it at parse time, before anything is listed
        plans.main(["list", "--since", "01-01-2026", "--path", str(ws.personal)])


def test_family_scope_summarises_depends_on_while_repo_scope_names_the_plans(ws, capsys):
    """Every edge printed is a line that grows with the corpus, so the family view counts them and
    the repo being waited on gets the actionable list."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    other = make_repo(ws.projects / "github.com-personal" / "repo-tasks")
    plan(
        other / "plans",
        "2026-01-01-waiting.md",
        "status: idea\nupdated: 2026-01-01\ndepends_on: [agent-skills]",
    )
    plan(ws.personal / "plans", "2026-01-02-here.md", "status: idea\nupdated: 2026-01-02")

    assert plans.main(["list", "--scope", "family", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "agent-skills <- 1 plan(s)" in out
    assert "2026-01-01-waiting.md" not in out.split("blocked by another repo")[1]

    assert plans.main(["list", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "waiting on this repo (1)" in out
    assert "github.com-personal/repo-tasks/2026-01-01-waiting.md" in out


def test_status_drift_reaches_the_repo_that_owns_the_plan(ws, capsys):
    """Family scope found the two real instances and could not fix either: writing into another
    repo is out, so the finding had to be filed and wait for a session that — at repo scope, where a
    drifted status renders as a group heading — would never be shown it."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-drifted.md", "status: done\nupdated: 2026-01-01")

    assert plans.main(["list", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "scope:   repo" in out
    assert "status drift (1)" in out
    assert "'done'" in out


def test_status_drift_survives_the_open_work_filter(ws, capsys):
    """A drift starting with a terminal status is grouped as terminal and dropped from the rows, so
    reading drift off the displayed set would hide the one that asserts a plan is finished."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-hand-landed.md", "status: landed 2026-01-01\nupdated: 2026-01-01")
    plan(ws.personal / "plans", "2026-01-02-open.md", "status: idea\nupdated: 2026-01-02")

    assert plans.main(["list", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "status drift (1)" in out
    assert "2026-01-01-hand-landed.md" in out


def test_status_drift_is_reported_when_nothing_is_open(ws, capsys):
    """The empty-rows path returns early. A repo holding only a drifted terminal plan is exactly
    where the early return would swallow the finding."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-hand-landed.md", "status: landed by hand\nupdated: 2026-01-01")

    assert plans.main(["list", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "(no open plans)" in out
    assert "status drift (1)" in out


def test_status_drift_no_single_repo_can_see(ws, capsys):
    """`done` where `landed` is defined, and prose where an enum belongs. Family scope is still the
    only view that catches drift in a repo nobody is currently working in."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-drifted.md", "status: done\nupdated: 2026-01-01")
    plan(
        ws.sensitive / "client.com-bitbucket" / "team" / "api",
        "2026-01-02-prose.md",
        "status: idea — hooks still unadopted, re-measure later\nupdated: 2026-01-02",
    )
    plan(ws.personal / "plans", "2026-01-03-fine.md", "status: blocked on the upstream API\nupdated: 2026-01-03")

    assert plans.main(["list", "--scope", "family", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "status drift (2)" in out
    assert "'done'" in out
    assert "hooks still unadopted" in out
    assert "2026-01-03-fine.md" in out  # a reason after `blocked on` is the vocabulary, not drift


def test_listing_filters_by_tag(ws, capsys):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-deferred.md", "status: idea\nupdated: 2026-01-01", "\n[DEFERRED: later]\n")
    plan(ws.personal / "plans", "2026-01-02-clean.md", "status: idea\nupdated: 2026-01-02")

    assert plans.main(["list", "--scope", "family", "--tag", "DEFERRED", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "2026-01-01-deferred.md" in out
    assert "2026-01-02-clean.md" not in out


def _commit_file(repo: Path, name: str, message: str) -> None:
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    with (repo / name).open("a", encoding="utf-8") as handle:
        handle.write("x\n")
    subprocess.run(["git", "add", name], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", message], cwd=repo, check=True)


@pytest.fixture
def about_repo(ws) -> Path:
    """A repo with one file two folders deep, cited by commits, by text, by both and by neither."""
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    folder = ws.personal / "plans"
    live = "status: in-progress\nupdated: 2026-01-01"
    plan(folder, "2026-01-01-by-commit.md", live, "\nRetries are wrong. A second sentence.\n")
    plan(folder, "2026-01-02-by-text.md", live, "\nSee `game/flight.py`.\n")
    plan(folder, "2026-01-03-neither.md", live, "\nSee src/x/game/flight.pyi and other/game/flight.py2.\n")
    plan(folder, "2026-01-04-closed.md", "status: landed\nupdated: 2026-01-01", "\nsrc/x/game/flight.py\n")
    _commit_file(ws.personal, "src/x/game/flight.py", "one\n\nPlan: plans/2026-01-01-by-commit.md")
    _commit_file(ws.personal, "src/x/game/flight.py", "two\n\nPlan: plans/2025-12-31-retired.md")
    _commit_file(ws.personal, "src/x/game/other.py", "three\n\nPlan: plans/2026-01-03-neither.md")
    return ws.personal


@pytest.mark.parametrize("asked", ["src/x/game/flight.py", "game/flight.py", "flight.py"])
def test_about_finds_a_files_plans_by_text_and_by_commits(about_repo, capsys, asked):
    assert plans.main(["about", asked, "--json", "--path", str(about_repo)]) == 0
    (answer,) = json.loads(capsys.readouterr().out)
    assert answer["file"] == "src/x/game/flight.py"
    by_commit, by_text = answer["plans"]
    assert Path(by_commit["path"]).name == "2026-01-01-by-commit.md"
    assert (len(by_commit["commits"]), by_commit["lines"], by_commit["gist"]) == (1, [], "Retries are wrong.")
    assert Path(by_text["path"]).name == "2026-01-02-by-text.md"
    assert (by_text["commits"], len(by_text["lines"])) == ([], 1)
    assert answer["closed"] == ["2025-12-31-retired.md"]


def test_about_says_what_attests_each_plan_and_how_much_it_misses(about_repo, capsys):
    assert plans.main(["about", "flight.py", "--path", str(about_repo)]) == 0
    out = capsys.readouterr().out
    assert "2 open plan(s)" in out
    assert "1 commit(s) to it name the plan" in out
    assert "named on line" in out
    assert "2025-12-31-retired.md" in out
    assert "about half" in out


def test_about_ignores_a_short_path_two_files_share(about_repo, capsys):
    _commit_file(about_repo, "src/y/game/flight.py", "a second flight.py")
    assert plans.main(["about", "src/x/game/flight.py", "--json", "--path", str(about_repo)]) == 0
    (answer,) = json.loads(capsys.readouterr().out)
    assert [Path(hit["path"]).name for hit in answer["plans"]] == ["2026-01-01-by-commit.md"]
    assert plans.main(["about", "flight.py", "--path", str(about_repo)]) == 1
    assert "could be any of" in capsys.readouterr().err


def test_about_answers_for_a_deleted_file_and_refuses_a_mistyped_one(about_repo, capsys):
    subprocess.run(["git", "rm", "-q", "src/x/game/flight.py"], cwd=about_repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "gone"], cwd=about_repo, check=True)
    assert plans.main(["about", "src/x/game/flight.py", "--path", str(about_repo)]) == 0
    assert "2026-01-01-by-commit.md" in capsys.readouterr().out
    assert plans.main(["about", "src/x/game/fligth.py", "--path", str(about_repo)]) == 1
    assert "is no file in" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("body", "gist"),
    [
        ("# T\n\n## Context\n\nOne thing. Another.\n", "One thing."),
        ("# T\n\nSplit over\ntwo lines, v1.2 of `it`.\n", "Split over two lines, v1.2 of it."),
        ("# T\n\n```shell\nrun this\n\nand this\n```\n\n| a | b |\n\n[NEEDS CLARIFICATION: x?]\n\nProse.\n", "Prose."),
        ("# T\n\n> **See** [the page](docs/a.md) first.\n", "See the page first."),
        ("# T\n", ""),
    ],
)
def test_the_gist_is_the_first_sentence_of_prose(body: str, gist: str):
    assert plans.gist_of(f"---\nstatus: idea\n---\n\n{body}") == gist


@pytest.mark.parametrize("command", [["list"], ["search", "retries"]])
def test_a_listing_shows_the_gist_when_asked(about_repo, capsys, command):
    assert plans.main([*command, "--path", str(about_repo)]) == 0
    assert "Retries are wrong." not in capsys.readouterr().out.replace("Retries are wrong. A second", "")
    assert plans.main([*command, "--gist", "--path", str(about_repo)]) == 0
    assert "Retries are wrong.\n" in capsys.readouterr().out
    assert plans.main([*command, "--json", "--path", str(about_repo)]) == 0
    assert "Retries are wrong." in [row["gist"] for row in json.loads(capsys.readouterr().out)]


def test_refs_sees_a_citation_in_an_uncommitted_file(ws, capsys):
    """The successor plan written during a retirement is untracked when `refs` runs on the plan it
    replaces — which is the normal shape of a retirement, not an edge case.

    `refs` searches with `git grep` over tracked files deliberately, so it does not walk `.venv` or
    build output. Without `--untracked` that also excluded every file created in the same session,
    so the deletion gate reported zero references while two files cited the plan by name. Observed
    2026-09-02 retiring a plan whose successor and eval suite were both new that hour.
    """
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    target = plan(ws.personal / "plans", "2026-01-01-one.md", "status: idea\nupdated: 2026-01-01", "\n")
    (ws.personal / "successor.md").write_text(f"replaces {target.name}\n", encoding="utf-8")

    assert plans.main(["refs", target.name, "--json", "--path", str(ws.personal)]) == 0
    refs = json.loads(capsys.readouterr().out)
    assert any(hit["path"].endswith("successor.md") for hit in refs["references"])


# --------------------------------------------------------------------------------------------
# tags and the status gates


def test_every_reading_command_offers_json(ws, capsys):
    """A flag available on some commands and not others costs a retry each time an agent assumes
    uniformity, which is cheaper to finish than to document."""
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    target = plan(ws.personal / "plans", "2026-01-01-one.md", "status: idea\nupdated: 2026-01-01", "\n[DEFERRED: x]\n")
    commit(ws.personal, "notes.md", f"see {target.name}\n")

    assert plans.main(["tags", "--json", "--path", str(ws.personal)]) == 0
    tags = json.loads(capsys.readouterr().out)
    assert [hit["tag"] for hit in tags] == ["DEFERRED"]

    assert plans.main(["refs", target.name, "--json", "--path", str(ws.personal)]) == 0
    refs = json.loads(capsys.readouterr().out)
    assert refs["file"] == target.name
    assert any(hit["path"].endswith("notes.md") for hit in refs["references"])

    assert plans.main(["set-status", target.name, "planned", "--json", "--path", str(ws.personal)]) == 0
    moved = json.loads(capsys.readouterr().out)
    assert (moved["from"], moved["to"]) == ("idea", "planned")


def test_tag_matching_is_anchored(ws):
    write_config(ws, 'default = "store"\n')
    plans.main(["new", "tagged", "--path", str(ws.client)])
    path = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-tagged.md"))
    path.write_text(
        path.read_text(encoding="utf-8")
        + "\n[NEEDS CLARIFICATION: which store]\n"
        + "- [DEFERRED: the aggregator]\n"
        + "prose mentioning [DEFERRED: ...] inside a sentence must not count\n",
        encoding="utf-8",
    )
    assert [hit.text for hit in plans.open_tags(path, "DEFERRED")] == ["- [DEFERRED: the aggregator]"]
    assert len(plans.open_tags(path, "NEEDS CLARIFICATION")) == 1


def test_a_filed_plan_cannot_be_retired_before_it_is_absorbed(ws, capsys):
    """A repo that keeps its own plans must retire them in its own history. Retiring from the store
    would put the drafting, the landing and the deletion commit in the store's history while the
    repo's has nothing, so `archive` inside that repo would find the plan missing."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    mirror = ws.store / "github.com-personal" / "agent-skills"
    plan(mirror, "2026-01-01-filed.md", "status: idea\nupdated: 2026-01-01")

    for terminal in ("landed", "abandoned", "superseded by plans/2026-01-02-other.md"):
        assert plans.main(["set-status", "2026-01-01-filed.md", terminal, "--path", str(ws.personal)]) == 1

    # Non-terminal statuses are fine: nothing has been deleted, so no history has been split.
    assert plans.main(["set-status", "2026-01-01-filed.md", "in-progress", "--path", str(ws.personal)]) == 0


def test_a_store_routed_repo_retires_in_the_store_as_normal(ws, capsys):
    """The rule is about plans in transit, not about the store. A client repo's plans live there
    permanently, so that is where their history belongs."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    mirror = ws.sensitive / "client.com-bitbucket" / "team" / "api"
    plan(mirror, "2026-01-01-clientwork.md", "status: idea\nupdated: 2026-01-01")

    assert plans.main(["set-status", "2026-01-01-clientwork.md", "landed", "--path", str(ws.client)]) == 0


def test_promotion_gate_blocks_planned_while_questions_are_open(ws):
    write_config(ws, 'default = "store"\n')
    plans.main(["new", "gated", "--path", str(ws.client)])
    path = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-gated.md"))
    path.write_text(path.read_text(encoding="utf-8") + "\n[NEEDS CLARIFICATION: unresolved]\n", encoding="utf-8")

    assert plans.main(["set-status", str(path), "planned", "--path", str(ws.client)]) == 1
    assert plans.parse_frontmatter(path.read_text(encoding="utf-8"))["status"] == "idea"

    assert plans.main(["set-status", str(path), "planned", "--force", "--path", str(ws.client)]) == 0
    assert plans.parse_frontmatter(path.read_text(encoding="utf-8"))["status"] == "planned"


def test_set_status_bumps_updated_and_keeps_other_fields(ws):
    write_config(ws, 'default = "store"\n')
    plans.main(["new", "moving", "--path", str(ws.client)])
    path = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-moving.md"))
    assert plans.main(["set-status", path.name, "blocked on the store landing", "--path", str(ws.client)]) == 0
    front = plans.parse_frontmatter(path.read_text(encoding="utf-8"))
    assert front["status"] == "blocked on the store landing"
    assert front["updated"] == plans.today()
    assert front["repo"] == "example.com/x/api"
    assert path.read_text(encoding="utf-8").count("## Context") == 1


def test_set_status_quotes_a_reason_a_yaml_plain_scalar_cannot_hold(ws):
    """A colon in `blocked on <reason>` written plain opens a nested mapping to any YAML parser.

    Confirmed 2026-09-28: a repo's CI `dprint check` failed on the frontmatter `set-status` wrote for
    `blocked on actionlint and act accepting uses: $/`, after the command had accepted it silently.
    """
    write_config(ws, 'default = "store"\n')
    plans.main(["new", "waiting", "--path", str(ws.client)])
    path = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-waiting.md"))
    reason = "blocked on act accepting uses: $/, and the author's '#' note"
    assert plans.main(["set-status", path.name, reason, "--path", str(ws.client)]) == 0

    text = path.read_text(encoding="utf-8")
    assert "status: 'blocked on act accepting uses: $/, and the author''s ''#'' note'\n" in text
    assert plans.parse_frontmatter(text)["status"] == reason


def test_yaml_scalar_leaves_an_ordinary_status_plain():
    """Every status in the fixed vocabulary, and an ordinary reason, stays unquoted as before."""
    for status in ["idea", "in-progress", "landed", "blocked on the store landing", "superseded by x.md"]:
        assert plans.yaml_scalar(status) == status
    for awkward in ["- leading dash", "key: value", "a # comment", " padded", ""]:
        assert plans.yaml_scalar(awkward).startswith("'"), awkward
        assert plans.unquote_scalar(plans.yaml_scalar(awkward)) == awkward


def test_landed_gate_blocks_on_unverified(ws):
    write_config(ws, 'default = "store"\n')
    plans.main(["new", "unproven", "--path", str(ws.client)])
    path = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-unproven.md"))
    path.write_text(path.read_text(encoding="utf-8") + "\n- [UNVERIFIED: never actually run]\n", encoding="utf-8")
    assert plans.main(["set-status", path.name, "landed", "--path", str(ws.client)]) == 1


def test_landed_gate_blocks_on_open_questions_too(ws):
    """`landed` precedes deletion, so an unanswered question must not ride through it.

    The gate is keyed on the destination status, and `NEEDS CLARIFICATION` was attached to
    `planned` alone — so `idea -> landed`, which skips `planned` entirely, was ungated. Observed
    2026-09-02: a plan carrying two open questions was accepted straight to `landed` and printed
    nothing, one step before the deletion that ends a retirement.
    """
    write_config(ws, 'default = "store"\n')
    plans.main(["new", "unanswered", "--path", str(ws.client)])
    path = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-unanswered.md"))
    path.write_text(path.read_text(encoding="utf-8") + "\n[NEEDS CLARIFICATION: still open]\n", encoding="utf-8")

    assert plans.main(["set-status", path.name, "landed", "--path", str(ws.client)]) == 1
    assert plans.parse_frontmatter(path.read_text(encoding="utf-8"))["status"] == "idea"


def test_a_git_that_gives_no_answer_is_not_read_as_no_repository(ws, capsys, monkeypatch):
    """2026-12-22: on a starved machine the root question timed out, and the answer was to ask where
    plans go for a repository already configured."""
    write_config(ws, 'default = "store"\n')
    real = subprocess.run

    def starved(args, **kwargs):
        if "--show-toplevel" in args:
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        return real(args, **kwargs)

    monkeypatch.setattr(plans.subprocess, "run", starved)

    assert plans.main(["where", "--path", str(ws.client)]) != 0
    said = capsys.readouterr()
    assert "git gave no answer in 15 s" in said.err
    assert "needs-decision" not in said.out


def test_in_progress_is_not_gated_on_open_questions(ws):
    """The counterpart the gate must keep allowing: `in-progress` is where questions get answered.

    A rule reading "must be zero to leave `idea`" would block this, and blocking it would be wrong —
    starting work with questions open is the normal case, and the vocabulary already has
    `blocked on <reason>` for the case where it is not.
    """
    write_config(ws, 'default = "store"\n')
    plans.main(["new", "starting", "--path", str(ws.client)])
    path = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-starting.md"))
    path.write_text(path.read_text(encoding="utf-8") + "\n[NEEDS CLARIFICATION: still open]\n", encoding="utf-8")

    assert plans.main(["set-status", path.name, "in-progress", "--path", str(ws.client)]) == 0
    assert plans.parse_frontmatter(path.read_text(encoding="utf-8"))["status"] == "in-progress"


# --------------------------------------------------------------------------------------------
# config and store bootstrap


def test_config_set_keeps_every_comment_and_fills_in_the_commented_example(ws, capsys):
    """The skeleton's comments carry the reasoning for each key, and the rule that routing is
    configuration rather than a per-session judgement rests on them staying readable."""
    plans.main(["config", "init"])
    # Every comment except the commented-out example itself, which is what `set` consumes.
    example = '# default = "store"'
    lines = ws.config.read_text(encoding="utf-8").splitlines()
    prose = [line for line in lines if line.startswith("#") and line != example]
    capsys.readouterr()

    assert plans.main(["config", "set", "default", "store"]) == 0
    assert "set:" in capsys.readouterr().out
    after = ws.config.read_text(encoding="utf-8")

    assert [line for line in after.splitlines() if line.startswith("#")] == prose
    assert 'default = "store"' in after
    assert example not in after  # the example became the value, in its own place
    assert plans.load_config().default.write == "store"


def test_config_set_writes_a_notes_key_in_its_table_and_takes_the_flat_one_out(ws, capsys):
    plans.main(["config", "init"])
    ws.config.write_text(f'"notes.root_file" = "old.toml"\n{ws.config.read_text(encoding="utf-8")}', encoding="utf-8")
    assert plans.main(["config", "set", "notes.root_file", "notes.toml"]) == 0
    said = tomllib.loads(ws.config.read_text(encoding="utf-8"))
    assert said["notes"] == {"root_file": "notes.toml"}
    assert "notes.root_file" not in said


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        ("view.idea_limit", "20", "idea_limit = 20"),  # an integer stays one
        ("private.extra", '["acme-corp"]', 'extra = ["acme-corp"]'),  # an array stays one
        ("projects_root", "~/code", 'projects_root = "~/code"'),  # a bare word becomes a string
        ("roots.github.com-personal", "repo", '"github.com-personal" = "repo"'),  # dots are a path
        ("repos.a/b", '{ mode = "both", write = "store" }', '"a/b" = { mode = "both"'),
    ],
)
def test_config_set_encodes_each_value_shape(ws, capsys, key, value, expected):
    plans.main(["config", "init"])
    capsys.readouterr()
    assert plans.main(["config", "set", key, value]) == 0
    assert expected in ws.config.read_text(encoding="utf-8")


def test_config_set_creates_a_missing_table_and_rejects_a_value_toml_cannot_read(ws, capsys):
    plans.main(["config", "init"])
    capsys.readouterr()
    assert plans.main(["config", "set", "about.some/repo", "what it is for"]) == 0
    assert '"some/repo" = "what it is for"' in ws.config.read_text(encoding="utf-8")

    # A value that parses as TOML but not as this config's schema fails next to the change, not on
    # some later command that has nothing to do with it — and is not left on disk, where it would
    # break every subsequent command.
    before = ws.config.read_text(encoding="utf-8")
    assert plans.main(["config", "set", "view.idea_limit", "-4"]) == 1
    assert ws.config.read_text(encoding="utf-8") == before
    assert plans.load_config().idea_limit == plans.DEFAULT_IDEA_LIMIT


def test_config_set_without_a_config_starts_from_the_skeleton(ws, capsys):
    """Recording an answer is onboarding's first step, and it refused with "run install", the step
    after answering (2026-12-09). The skeleton is what `config init` would write."""
    assert plans.main(["config", "set", "default", "store"]) == 0
    assert "created:" in capsys.readouterr().out
    assert plans.load_config().default is not None


def test_a_bare_machine_points_every_command_at_onboarding(ws, capsys):
    """`absorb` said `config init`, `doctor` said `install`, and both offered "repo | store | both"
    as though one repo's route were the question on a machine nobody had set up (2026-12-09)."""
    assert plans.main(["absorb", "--path", str(ws.personal)]) != 0
    err = capsys.readouterr().err
    assert "install --explain" in err
    assert "repo | store | both" not in err


def test_install_explain_json_lists_open_decisions_with_the_command_recording_each(ws, capsys):
    assert plans.main(["install", "--explain", "--json", "--path", str(ws.personal)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["open"] == len(payload["decisions"]) > 0
    first = payload["decisions"][0]
    assert first["record"] == f"plans.py config set {first['key']} <value>"


def test_a_list_key_takes_a_comma_separated_value(ws, capsys):
    """Only `'["a","b"]'` worked, which PowerShell's quoting makes hard to type (2026-12-09)."""
    plans.main(["config", "init"])
    assert plans.main(["config", "set", "activities", "public, private"]) == 0
    assert plans.load_config().activities == ("public", "private")


def test_config_set_finds_a_commented_header_and_a_quoted_key(ws, capsys):
    """`[answered]  # …` was not found, so a second `[answered]` was appended after a printed
    success; a key written 'x' got a duplicate "x". Both left a config TOML refuses (2026-12-09)."""
    plans.main(["config", "init"])
    text = ws.config.read_text(encoding="utf-8")
    text = text.replace("\n[answered]\n", "\n[answered]  # when each decision was answered\n", 1)
    text = text.replace("\n[about]\n", "\n[about]\n'some/repo' = \"old\"\n", 1)
    ws.config.write_text(text, encoding="utf-8")
    assert "[answered]  #" in text
    capsys.readouterr()
    assert plans.main(["config", "set", "view.idea_limit", "20"]) == 0
    assert plans.main(["config", "set", "about.some/repo", "new"]) == 0
    text = ws.config.read_text(encoding="utf-8")
    assert len(re.findall(r"(?m)^\[answered\]", text)) == 1
    assert plans.load_config().about["some/repo"] == "new"


def test_config_init_writes_a_skeleton_and_never_overwrites(ws):
    assert plans.main(["config", "init"]) == 0
    assert "[roots]" in ws.config.read_text(encoding="utf-8")
    ws.config.write_text('default = "store"\n', encoding="utf-8")
    assert plans.main(["config", "init"]) == 0
    assert ws.config.read_text(encoding="utf-8") == 'default = "store"\n'


# --------------------------------------------------------------------------------------------
# confidentiality


def test_private_terms_stop_at_the_repo_boundary(ws):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    # Directory names *inside* a work repo are not identities — collecting them is what turns the
    # gate into noise nobody reads.
    (ws.client / "src").mkdir()
    (ws.client / "internal-service").mkdir()
    terms = plans.Workspace(ws.personal).private_terms
    assert "client.com-bitbucket" in terms
    assert "team" in terms  # the project level of the clone path identifies the client too
    assert "internal-service" not in terms
    assert "src" not in terms
    assert "agent-skills" not in terms  # public root
    assert "github.com-personal" not in terms


def test_private_terms_split_a_root_into_its_organisation(ws):
    # The same client appears as a directory name and as an email domain. Measured 2026-08-28: a
    # term list holding only `client.com-bitbucket` scanned a document full of `@client.com`
    # addresses and reported it clean.
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    terms = plans.Workspace(ws.personal).private_terms
    assert "client" in terms
    assert "bitbucket" not in terms  # a hosting word, identifies nobody
    assert "com" not in terms


def test_scan_catches_a_work_email_domain(ws):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    (ws.personal / "keys.md").write_text("someone@client.com__laptop_rsa\n", encoding="utf-8")
    assert plans.main(["scan", "--path", str(ws.personal)]) == 1


def test_scan_json_is_one_document_with_the_same_verdict(ws, capsys):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    (ws.personal / "draft.md").write_text("notes on client.com-bitbucket/team/api\n", encoding="utf-8")
    assert plans.main(["scan", "--json", "--path", str(ws.personal)]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["hits"] >= 1
    assert report["samples"][0]["where"].endswith("draft.md")
    assert "client.com-bitbucket" in report["by_term"]


def test_private_terms_honour_extra_and_ignore(ws):
    write_config(
        ws,
        'default = "store"\npublic_roots = ["github.com-personal"]\n'
        '[private]\nextra = ["someone@client.example"]\nignore = ["client.com-bitbucket"]\n',
    )
    terms = plans.Workspace(ws.personal).private_terms
    assert "someone@client.example" in terms
    assert "client.com-bitbucket" not in terms


def signed_in(monkeypatch, tmp_path, *names):
    """`gh` answers with these private repositories, and the cache is this test's own."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(plans, "ask_github", lambda: tuple(f"my-user/{name}" for name in names))


def gone_offline():
    raise OSError("error connecting to api.github.com")


def test_scan_finds_a_private_repository_no_folder_names_as_a_whole_word(ws, capsys, monkeypatch, tmp_path):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n[private]\nignore = ["Weather"]\n')
    signed_in(monkeypatch, tmp_path, "secret-garden", "plans", "weather")
    note = commit(ws.personal, "notes.md", "the plans for weather, secret-gardening and secret-garden-kit\n")
    assert plans.main(["scan", "--path", str(ws.personal)]) == 0

    note.write_text("see Secret-Garden.\n", encoding="utf-8")

    assert plans.main(["scan", "--path", str(ws.personal)]) == 1
    out = capsys.readouterr().out
    assert "[Secret-Garden]" in out
    assert "1 private repository name(s)" in out


def test_scan_of_a_private_repository_may_name_the_others(ws, monkeypatch, tmp_path):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    signed_in(monkeypatch, tmp_path, "secret-garden", "kept-here")
    url = "git@github.com:my-user/kept-here.git"
    subprocess.run(["git", "remote", "set-url", "origin", url], cwd=ws.personal, check=True)
    commit(ws.personal, "notes.md", "see secret-garden\n")

    assert plans.main(["scan", "--path", str(ws.personal)]) == 0


def test_without_github_the_scan_goes_on_and_says_what_it_did_not_check(ws, capsys, monkeypatch, tmp_path):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(plans, "ask_github", gone_offline)
    commit(ws.personal, "notes.md", "see secret-garden\n")

    assert plans.main(["scan", "--path", str(ws.personal)]) == 0
    assert "NOT checked: error connecting" in capsys.readouterr().err

    signed_in(monkeypatch, tmp_path, "secret-garden")
    assert plans.main(["scan", "--path", str(ws.personal)]) == 1
    cached = plans.own_names_cache()
    said = json.loads(cached.read_text(encoding="utf-8")) | {"at": 0}
    cached.write_text(json.dumps(said), encoding="utf-8")
    monkeypatch.setattr(plans, "ask_github", gone_offline)
    capsys.readouterr()

    assert plans.main(["scan", "--path", str(ws.personal)]) == 1
    assert "from a list" in capsys.readouterr().err


def test_scan_fails_on_a_private_name_in_the_tree_and_passes_when_clean(ws, capsys):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    clean = commit(ws.personal, "notes.md", "nothing sensitive here\n")
    assert plans.main(["scan", "--path", str(ws.personal)]) == 0

    clean.write_text("we mirror ~/projects/client.com-bitbucket/team/api here\n", encoding="utf-8")
    assert plans.main(["scan", "--path", str(ws.personal)]) == 1
    assert "client.com-bitbucket" in capsys.readouterr().out


def test_scan_catches_an_untracked_file(ws):
    # The file most likely to carry a fresh leak is the one written a second ago, before any add.
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    (ws.personal / "draft.md").write_text("notes on client.com-bitbucket/team/api\n", encoding="utf-8")
    assert plans.main(["scan", "--path", str(ws.personal)]) == 1


def test_scan_history_finds_what_the_working_tree_no_longer_shows(ws, capsys):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    commit(ws.personal, "leak.md", "client.com-bitbucket runs this\n")
    commit(ws.personal, "leak.md", "redacted\n")
    assert plans.main(["scan", "--path", str(ws.personal)]) == 0  # tree is clean now
    assert plans.main(["scan", "--mode", "history", "--path", str(ws.personal)]) == 1
    assert "client.com-bitbucket" in capsys.readouterr().out


def _published(ws: Workspace, tmp_path: Path) -> None:
    """Give the personal repo a real upstream and push what it has, so later commits are outgoing."""
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    subprocess.run(["git", "remote", "set-url", "origin", str(bare)], cwd=ws.personal, check=True)
    subprocess.run(["git", "push", "-q", "-u", "origin", "HEAD"], cwd=ws.personal, check=True)


def test_scan_outgoing_reads_only_what_a_push_would_publish(ws, tmp_path, capsys):
    """Decided 2026-11-29: one scan per push is the gate. `history` cannot be that gate on a repo with
    an old, already-owned hit, because it fails on every run and says nothing about the new commits —
    55 such hits buried a session's own 14 commits on 2026-09-28."""
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    commit(ws.personal, "old.md", "client.com-bitbucket, published long ago\n")
    _published(ws, tmp_path)

    assert plans.main(["scan", "--mode", "outgoing", "--path", str(ws.personal)]) == 0
    assert "nothing — this branch is level with its upstream" in capsys.readouterr().out
    assert plans.main(["scan", "--mode", "history", "--path", str(ws.personal)]) == 1
    capsys.readouterr()

    commit(ws.personal, "new.md", "nothing sensitive here\n")
    assert plans.main(["scan", "--mode", "outgoing", "--path", str(ws.personal)]) == 0
    assert "(outgoing: 1 commit(s)" not in capsys.readouterr().out  # labels print only beside hits

    commit(ws.personal, "leak.md", "we mirror client.com-bitbucket/team/api here\n")
    assert plans.main(["scan", "--mode", "outgoing", "--path", str(ws.personal)]) == 1
    out = capsys.readouterr().out
    assert "(outgoing: 2 commit(s)" in out
    assert "1 hit(s) over outgoing" in out


@pytest.mark.parametrize("detached", [False, True])
def test_a_branch_that_was_never_pushed_is_scanned_from_where_the_remote_ends(ws, tmp_path, capsys, detached):
    """It read all of history on 2026-12-26: 134 s, and a failure on hits from long ago."""
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    commit(ws.personal, "old.md", "client.com-bitbucket, published long ago\n")
    _published(ws, tmp_path)
    where = ("--detach",) if detached else ("-b", "pr/new", "--no-track")
    subprocess.run(["git", "checkout", "-q", *where], cwd=ws.personal, check=True)
    scan = ["scan", "--mode", "outgoing", "--path", str(ws.personal)]
    assert plans.main(scan) == 0

    commit(ws.personal, "new.md", "nothing sensitive here\n")
    assert plans.outgoing_range(ws.personal)[1] == 1
    assert plans.main(scan) == 0
    commit(ws.personal, "leak.md", "we mirror client.com-bitbucket/team/api here\n")
    capsys.readouterr()
    assert plans.main(scan) == 1
    assert "1 hit(s) over outgoing" in capsys.readouterr().out


def test_what_only_another_remote_holds_is_still_new_to_this_one(ws, tmp_path):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    commit(ws.personal, "old.md", "published\n")
    _published(ws, tmp_path)
    subprocess.run(["git", "checkout", "-q", "-b", "pr/new", "--no-track"], cwd=ws.personal, check=True)
    commit(ws.personal, "leak.md", "client.com-bitbucket, on the private mirror only\n")
    mirror = tmp_path / "mirror.git"
    subprocess.run(["git", "init", "-q", "--bare", str(mirror)], check=True)
    subprocess.run(["git", "remote", "add", "mirror", str(mirror)], cwd=ws.personal, check=True)
    subprocess.run(["git", "push", "-q", "mirror", "HEAD"], cwd=ws.personal, check=True)

    assert plans.main(["scan", "--mode", "outgoing", "--path", str(ws.personal)]) == 1


def test_scan_history_range_reads_only_those_commits(ws, capsys):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    commit(ws.personal, "old.md", "client.com-bitbucket, from before the session\n")
    first = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ws.personal, capture_output=True, text=True, check=True
    ).stdout.strip()
    commit(ws.personal, "new.md", "nothing sensitive here\n")

    assert plans.main(["scan", "--mode", "history", "--range", f"{first}..HEAD", "--path", str(ws.personal)]) == 0
    assert plans.main(["scan", "--mode", "history", "--path", str(ws.personal)]) == 1
    capsys.readouterr()

    # A redaction inside the range deletes a name the range did not publish, so it is not a hit.
    commit(ws.personal, "old.md", "redacted\n")
    assert plans.main(["scan", "--mode", "history", "--range", f"{first}..HEAD", "--path", str(ws.personal)]) == 0
    capsys.readouterr()
    assert plans.main(["scan", "--range", "a..b", "--path", str(ws.personal)]) != 0
    assert "--range narrows --mode history" in capsys.readouterr().err


def test_scan_commits_leaves_out_what_a_merge_brought_in(ws, capsys):
    """A long session's merges of a busy branch put 1167 commits in the range from its first commit."""
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')

    def git(*words: str) -> str:
        done = subprocess.run(["git", *words], cwd=ws.personal, capture_output=True, text=True, check=True)
        return done.stdout.strip()

    commit(ws.personal, "a.md", "start\n")
    mine = git("rev-parse", "--abbrev-ref", "HEAD")
    git("checkout", "-q", "-b", "theirs")
    commit(ws.personal, "theirs.md", "client.com-bitbucket, scanned by whoever pushed it\n")
    git("checkout", "-q", mine)
    commit(ws.personal, "own.md", "nothing sensitive\n")
    own = git("rev-parse", "HEAD")
    git("merge", "-q", "--no-ff", "-m", "merge theirs", "theirs")
    merge = git("rev-parse", "HEAD")
    scan = ["scan", "--mode", "history", "--path", str(ws.personal), "--commits"]

    assert plans.main([*scan, own, merge]) == 0
    assert plans.main(["scan", "--mode", "history", "--range", f"{own}^..HEAD", "--path", str(ws.personal)]) == 1
    commit(ws.personal, "b.md", "client.com-bitbucket, in the session's own commit\n")
    assert plans.main([*scan, git("rev-parse", "HEAD")]) == 1
    capsys.readouterr()
    assert plans.main([*scan, merge, "--range", "a..b"]) != 0
    assert "give one" in capsys.readouterr().err


def test_scan_reads_a_name_that_exists_only_in_a_merge_resolution(ws, tmp_path, capsys):
    """Plain `git log -p` prints no diff for a merge, so this scanned 0 hits, exit 0 (2026-12-09)."""
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    commit(ws.personal, "notes.md", "base\n")
    _published(ws, tmp_path)
    subprocess.run(["git", "checkout", "-q", "-b", "side"], cwd=ws.personal, check=True)
    commit(ws.personal, "notes.md", "side\n")
    subprocess.run(["git", "checkout", "-q", "-"], cwd=ws.personal, check=True)
    commit(ws.personal, "notes.md", "main\n")
    subprocess.run(["git", "merge", "-q", "side"], cwd=ws.personal, capture_output=True, check=False)
    (ws.personal / "notes.md").write_text("resolved for client.com-bitbucket\n", encoding="utf-8")
    subprocess.run(["git", "commit", "-qam", "merge"], cwd=ws.personal, check=True)
    capsys.readouterr()
    assert plans.main(["scan", "--mode", "outgoing", "--path", str(ws.personal)]) == 1
    assert "client.com-bitbucket" in capsys.readouterr().out


def test_scan_reads_a_utf16_file_and_a_non_ascii_filename(ws, tmp_path, capsys):
    """A UTF-16 file was skipped as binary in the tree and shown as "Binary files differ" in a
    patch; a non-ASCII filename came back quoted by git and could not be opened (2026-12-09)."""
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    commit(ws.personal, "notes.md", "clean\n")
    _published(ws, tmp_path)
    (ws.personal / "transcript.txt").write_bytes("said client.com-bitbucket\n".encode("utf-16"))
    (ws.personal / "café.md").write_text("also client.com-bitbucket\n", encoding="utf-8")
    capsys.readouterr()
    assert plans.main(["scan", "--path", str(ws.personal)]) == 1
    out = capsys.readouterr().out
    assert "transcript.txt" in out
    assert "café.md" in out

    subprocess.run(["git", "add", "-A"], cwd=ws.personal, check=True)
    subprocess.run(["git", "commit", "-qm", "add"], cwd=ws.personal, check=True)
    assert plans.main(["scan", "--mode", "outgoing", "--path", str(ws.personal)]) == 1
    assert "2 hit(s)" in capsys.readouterr().out


def test_set_status_refuses_a_status_outside_the_vocabulary(ws, capsys):
    write_config(ws, 'default = "repo"\n')
    path = ws.personal / "plans" / "2026-01-01-x.md"
    path.parent.mkdir()
    path.write_text("---\nstatus: idea\nupdated: 2026-01-02\n---\n\n# X\n", encoding="utf-8")
    assert plans.main(["set-status", path.name, "ready", "--path", str(ws.personal)]) != 0
    assert "not a status" in capsys.readouterr().err
    assert plans.main(["set-status", path.name, "Planned", "--path", str(ws.personal)]) == 0
    assert plans.parse_frontmatter(path.read_text(encoding="utf-8"))["status"] == "planned"


def test_scan_says_when_a_nested_checkout_was_not_read(ws, capsys):
    # A linked worktree under `.claude/worktrees/` is ONE entry to `ls-files --others`, never its
    # files. Measured 2026-09-04: reading it raises IsADirectoryError, an OSError, which the skip
    # written for binaries discarded — so the scan printed `0 hit(s)` for a tree holding a second
    # checkout it never opened. A clean count about an unread tree is the failure, not the skip.
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    commit(ws.personal, "notes.md", "nothing sensitive here\n")
    subprocess.run(["git", "worktree", "add", "-q", "-b", "wt", ".claude/worktrees/wt"], cwd=ws.personal, check=True)
    (ws.personal / ".claude" / "worktrees" / "wt" / "leak.md").write_text(
        "notes on client.com-bitbucket/team/api\n", encoding="utf-8"
    )

    assert plans.main(["scan", "--path", str(ws.personal)]) == 0  # the worktree's leak is out of reach
    out = capsys.readouterr().out
    assert "1 path(s) enumerated but not read" in out
    assert ".claude/worktrees/wt" in out
    # And the same leak is found when the worktree is scanned as the checkout it is.
    assert plans.main(["scan", "--path", str(ws.personal / ".claude" / "worktrees" / "wt")]) == 1


def test_scan_offers_the_nested_checkout_advice_only_when_one_applies(ws, capsys):
    """A staged deletion is still in `ls-files --cached` and gone from disk, so it lands in the
    unread list too. Confirmed 2026-09-04 by this scanner's own output: it was reported under "a
    nested checkout is one entry here", a true sentence about the wrong path, and a footer naming
    the wrong cause is how a reader learns to skip the footer."""
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    gone = commit(ws.personal, "gone.md", "nothing sensitive\n")
    gone.unlink()

    assert plans.main(["scan", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "1 path(s) enumerated but not read" in out
    assert "gone.md (No such file or directory)" in out
    assert "nested checkout" not in out  # no worktree here, so no advice about one


def test_scan_still_skips_a_binary_without_reporting_it(ws, capsys):
    # The skip is right for a file with nothing greppable in it; only a whole unread checkout is
    # worth a line. Reporting both would make the report noise and get it ignored.
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    (ws.personal / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\xff\xfe\x00")
    assert plans.main(["scan", "--path", str(ws.personal)]) == 0
    assert "not read" not in capsys.readouterr().out


def test_scan_lists_its_terms_without_scanning(ws, capsys):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    assert plans.main(["scan", "--list-terms", "--path", str(ws.personal)]) == 0
    assert "client.com-bitbucket" in capsys.readouterr().out


# --------------------------------------------------------------------------------------------
# repo-less plans, and graduating them


def test_new_unscoped_needs_no_repo_at_all(ws, capsys):
    write_config(ws, "")
    loose = ws.home / "not-a-repo"
    loose.mkdir()
    assert plans.main(["new", "half-an-idea", "--unscoped", "--path", str(loose)]) == 0
    created = Path(capsys.readouterr().out.splitlines()[0].split(": ", 1)[1])
    assert created.parent == ws.store / "_unscoped"
    assert plans.parse_frontmatter(created.read_text(encoding="utf-8"))["status"] == "idea"


def test_unscoped_plans_are_isolated_by_scope_but_visible_from_a_repo(ws, capsys):
    """`--scope unscoped` is the repo-less backlog on its own; repo scope shows it alongside the
    repo's own plans, because an unscoped plan nothing surfaces is one nobody comes back to."""
    write_config(ws, 'default = "store"\n')
    plans.main(["new", "half-an-idea", "--unscoped", "--path", str(ws.client)])
    plans.main(["new", "repo-scoped", "--path", str(ws.client)])
    capsys.readouterr()

    plans.main(["list", "--scope", "unscoped", "--path", str(ws.client)])
    unscoped = capsys.readouterr().out
    assert "half-an-idea" in unscoped
    assert "repo-scoped" not in unscoped

    plans.main(["list", "--path", str(ws.client)])
    scoped = capsys.readouterr().out
    assert "repo-scoped" in scoped
    assert "half-an-idea" in scoped


def test_filing_for_another_repo_never_touches_its_tree(ws, capsys):
    """The whole point: a session in one repo records something against another without a commit
    landing in a tree a parallel session may be holding."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    before = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ws.personal, capture_output=True, text=True, check=True
    ).stdout

    target = "github.com-personal/agent-skills"
    assert plans.main(["new", "found-elsewhere", "--for", target, "--path", str(ws.client)]) == 0
    out = capsys.readouterr().out

    filed = ws.store / "github.com-personal" / "agent-skills" / f"{plans.today()}-found-elsewhere.md"
    assert filed.is_file()
    assert not (ws.personal / "plans").exists()  # the target's own directory was never created
    after = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ws.personal, capture_output=True, text=True, check=True
    ).stdout
    assert after == before
    # A repo-routed target means the file is in transit, and the note has to say how it lands.
    assert "in transit" in out
    assert "move <file> --to repo" in out
    assert plans.parse_frontmatter(filed.read_text(encoding="utf-8"))["repo"] == "example.com/x/agent-skills"


def anchor_session_to(ws: Workspace, repo: Path, monkeypatch) -> None:
    """Fake the harness transcript that says which repo this session started in.

    Clears any previous anchor: two directories holding the same session id is ambiguous, and the
    lookup deliberately returns nothing rather than guessing — so leaving the old one behind would
    silently test the fallback instead of the re-anchor.
    """
    root = ws.home / ".claude" / "projects"
    if root.is_dir():
        shutil.rmtree(root)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(ws.home / ".claude"))
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "sess-1")
    directory = root / plans.encode_project_dir(repo)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "sess-1.jsonl").write_text("", encoding="utf-8")


def test_the_session_anchor_survives_a_drifted_cwd(ws, capsys, monkeypatch):
    """The failure the cwd-only guard could not see: with no --path, target and session repo both
    came from cwd, drifted together, always compared equal, and the plan landed in the wrong repo.
    Anchoring to where the session started gives the comparison two independent sides."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    other = make_repo(ws.projects / "github.com-personal" / "repo-tasks")
    anchor_session_to(ws, ws.personal, monkeypatch)
    monkeypatch.chdir(other)  # cwd drifted; the session still belongs to ws.personal

    assert plans.main(["new", "drifted"]) == 1
    assert not (other / "plans").exists()
    err = capsys.readouterr().err
    assert "this session started in" in err
    assert "cwd has drifted" not in err  # the anchor is authoritative, so no cwd caveat


def test_the_anchor_prevents_refusing_a_correct_action_under_drift(ws, capsys, monkeypatch):
    """The mirror-image failure: --path naming the session's real repo while cwd is elsewhere was
    refused, and the suggested --for would have filed to the store instead of the repo."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    other = make_repo(ws.projects / "github.com-personal" / "repo-tasks")
    anchor_session_to(ws, ws.personal, monkeypatch)
    monkeypatch.chdir(other)

    assert plans.main(["new", "correct", "--path", str(ws.personal)]) == 0
    assert (ws.personal / "plans" / f"{plans.today()}-correct.md").is_file()


@pytest.mark.parametrize(("windows", "anchored"), [(True, True), (False, False)])
def test_the_anchor_ignores_case_in_the_transcript_directory_only_on_windows(ws, monkeypatch, windows, anchored):
    """Claude Code on Windows names the directory with a lowercase drive letter (`c--Users-...`)
    while the repo resolves to `C:\\Users\\...`; an exact match never succeeded there. Elsewhere a
    directory differing only in case is a different path, so it must stay unmatched."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    monkeypatch.setattr(plans, "WINDOWS", windows)
    anchor_session_to(ws, ws.personal, monkeypatch)
    root = ws.home / ".claude" / "projects"
    exact = root / plans.encode_project_dir(ws.personal)
    exact.rename(root / exact.name.swapcase())
    monkeypatch.chdir(ws.personal)

    found = plans.claude_session_repo(plans.load_config())

    assert (found == ws.personal) is anchored


def test_the_anchor_falls_back_to_cwd_outside_claude_code(ws, capsys, monkeypatch):
    """The skill has to work under any harness; an absent or unmatched session id is a fallback to
    the previous behaviour, not a failure."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    monkeypatch.chdir(ws.personal)

    assert plans.claude_session_repo(plans.load_config()) is None
    anchor, source = plans.session_anchor(plans.load_config())
    assert anchor == ws.personal
    assert source.startswith("cwd")
    assert not plans.session_is_anchored(plans.load_config())
    assert plans.main(["new", "no-harness"]) == 0


def test_a_non_claude_harness_gets_the_same_guard_via_the_neutral_variable(ws, capsys, monkeypatch):
    """PLAN_CONVEYOR_SESSION_REPO is the tier any harness can supply, and it must be exactly as strong
    as the Claude-specific one — including catching a drifted cwd."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    other = make_repo(ws.projects / "github.com-personal" / "repo-tasks")
    monkeypatch.setenv("PLAN_CONVEYOR_SESSION_REPO", str(ws.personal))
    monkeypatch.chdir(other)  # drifted

    assert plans.session_is_anchored(plans.load_config())
    assert plans.session_anchor(plans.load_config()).source == "$PLAN_CONVEYOR_SESSION_REPO"
    assert plans.main(["new", "drifted"]) == 1  # caught, with no Claude env at all
    assert not (other / "plans").exists()


def test_the_neutral_variable_wins_over_the_claude_transcript(ws, capsys, monkeypatch):
    """An explicit answer beats an inferred one, so a harness that knows can always say."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    other = make_repo(ws.projects / "github.com-personal" / "repo-tasks")
    anchor_session_to(ws, ws.personal, monkeypatch)
    monkeypatch.setenv("PLAN_CONVEYOR_SESSION_REPO", str(other))

    assert plans.session_anchor(plans.load_config()) == (other, "$PLAN_CONVEYOR_SESSION_REPO")


def test_a_bogus_neutral_variable_fails_loudly_rather_than_silently_degrading(ws, monkeypatch):
    """Falling back to cwd here would silently weaken the guard the user just tried to strengthen."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    monkeypatch.setenv("PLAN_CONVEYOR_SESSION_REPO", str(ws.home / "not-a-repo"))
    with pytest.raises(plans.PlanError):
        plans.session_anchor(plans.load_config())


def _source_session(ws: Workspace, topic: str) -> str:
    plans.main(["new", topic, "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    filed = (ws.sensitive / "client.com-bitbucket" / "team" / "api" / f"{plans.today()}-{topic}.md").read_text(
        encoding="utf-8"
    )
    return next(ln for ln in filed.splitlines() if ln.startswith("source_session:"))


def test_new_for_names_this_sessions_transcript_when_the_harness_says(ws, monkeypatch, capsys):
    """2026-09-27: a background job typed its job id here, which names no transcript. The variable
    held the right stem, so it is written for the filer — and only when a transcript by that name
    exists, which is what a job id never has."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')

    assert _source_session(ws, "no-harness") == "source_session: # transcript filename, or blank"

    anchor_session_to(ws, ws.personal, monkeypatch)
    assert _source_session(ws, "under-claude") == "source_session: sess-1.jsonl"

    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "1767aa06-a-job-id")
    assert _source_session(ws, "job-id") == "source_session: # transcript filename, or blank"
    capsys.readouterr()


def test_the_pre_rename_variables_still_answer_and_say_so(ws, monkeypatch):
    """A harness exporting the `PLAN_DOCS_` names it was told to before 2026-09-27 keeps working,
    the current name wins where both are set, and the anchor names the variable actually read."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    other = make_repo(ws.projects / "github.com-personal" / "repo-tasks")
    monkeypatch.setenv("PLAN_DOCS_SESSION_REPO", str(other))
    monkeypatch.setenv("PLAN_DOCS_DEVICE", "work")
    cfg = plans.load_config()
    assert plans.session_anchor(cfg) == (other, "$PLAN_DOCS_SESSION_REPO")
    assert cfg.device == "work"

    monkeypatch.setenv("PLAN_CONVEYOR_SESSION_REPO", str(ws.personal))
    monkeypatch.setenv("PLAN_CONVEYOR_DEVICE", "contractor")
    cfg = plans.load_config()
    assert plans.session_anchor(cfg) == (ws.personal, "$PLAN_CONVEYOR_SESSION_REPO")
    assert cfg.device == "contractor"


def test_projects_root_being_a_repo_is_fatal_everywhere(ws, capsys):
    """It collapses the tree to one repo named '.', hiding every real repo and leaving scan with
    almost no terms — a confidentiality gate that passes because it can no longer see anything."""
    write_config(ws, 'default = "store"\n')
    subprocess.run(["git", "init", "-q"], cwd=ws.projects, check=True)

    with pytest.raises(plans.PlanError):
        plans.repo_paths(plans.load_config())
    # doctor is the command whose job is saying what is wrong, so it reports rather than raising.
    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "itself a git repository" in capsys.readouterr().out


def test_a_symlinked_repo_is_not_followed(ws, capsys):
    """Git resolves symlinks, so following one enrolls the same repo twice under two paths —
    measured on a real tree, one plan file listed as two plans in two locations."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    try:
        (ws.projects / "github.com-personal" / "linked").symlink_to(ws.personal)
    except OSError as exc:  # Windows without developer mode refuses to create one at all
        pytest.skip(f"this runner cannot create a symlink: {exc}")
    plan(ws.personal / "plans", "2026-01-01-one.md", "status: idea\nupdated: 2026-01-01")

    repos, problems = plans.walk_projects(plans.load_config())
    assert "github.com-personal/linked" not in repos
    assert any(p.kind == "symlink" for p in problems)

    assert plans.main(["list", "--scope", "family", "--path", str(ws.personal)]) == 0
    assert capsys.readouterr().out.count("2026-01-01-one.md") == 1  # once, not twice


def test_a_bare_repo_is_neither_a_repo_nor_a_collection(ws):
    write_config(ws, 'default = "store"\n')
    subprocess.run(["git", "init", "-q", "--bare", str(ws.projects / "mirror.git")], check=True)

    repos, problems = plans.walk_projects(plans.load_config())
    assert "mirror.git" not in repos
    assert any(p.kind == "bare repo" and p.where == "mirror.git" for p in problems)


def worktree(repo: Path, branch: str, where: Path) -> Path:
    subprocess.run(["git", "worktree", "add", "-q", "-b", branch, str(where)], cwd=repo, check=True)
    return where


@pytest.mark.parametrize(
    ("shape", "relative_path"),
    [
        # VS Code's built-in worktree support creates this one by DEFAULT, with no setting to
        # change it (microsoft/vscode#293884 still open) — so it arrives without anyone choosing it.
        ("vscode grouped sibling", "agent-skills.worktrees/feat"),
        # What a human types, and what the best-practice guides recommend.
        ("flat sibling", "agent-skills-hotfix"),
    ],
)
def test_a_linked_worktree_is_not_enrolled_as_a_second_repo(ws, shape, relative_path):
    """A worktree is a second working tree of a repo already enrolled under its own path.

    Measured 2026-09-04 before the fix: one repo was listed as three, routed to three separate store
    mirrors, and put its BRANCH name into the confidentiality term list — and branch names are
    ordinary words (feat, main, docs, test), which is how a scan gets noisy enough to be switched
    off. Both sibling shapes are covered because they are produced by different tools; the nested
    `.claude/worktrees/` one escapes the walk anyway, on the dotted-directory rule.
    """
    write_config(ws, 'default = "store"\npublic_roots = []\n')
    worktree(ws.personal, "feat", ws.projects / "github.com-personal" / relative_path)

    repos, problems = plans.walk_projects(plans.load_config())
    assert repos == ["client.com-bitbucket/team/api", "github.com-personal/agent-skills"], shape
    assert any(p.kind == "worktree" for p in problems), shape
    assert "feat" not in plans.Workspace(ws.personal).private_terms, shape


def test_a_worktree_shares_the_repositorys_store_mirror(ws):
    """The store mirror is keyed on the repository, so every worktree of it shares one `absorb`
    queue. Measured 2026-09-04 before the fix: `where` from a worktree returned `ok` into
    `<store>/<rel>/.claude/worktrees/<name>`, which the main checkout's `list` and `absorb` never
    look in — and a plan filed *for* the repo landed in the main mirror, which the worktree's
    `absorb` never looks in. Both directions silent, and both are this one line."""
    write_config(ws, 'default = "store"\npublic_roots = []\n')
    commit(ws.personal, "notes.md", "x\n")
    tree = worktree(ws.personal, "feat", ws.personal / ".claude" / "worktrees" / "wt")

    assert route(tree).store_dir == route(ws.personal).store_dir
    assert route(tree).rel == "github.com-personal/agent-skills"


def test_a_worktrees_own_plans_directory_still_belongs_to_its_branch(ws):
    """The asymmetry, stated so it is not read as a bug: `mode = "repo"` is NOT redirected. A plan
    file committed in a worktree travels with the branch it was committed on, which is already the
    right answer, so only the store mirror is keyed on the repository."""
    write_config(ws, 'default = "repo"\n')
    commit(ws.personal, "notes.md", "x\n")
    tree = worktree(ws.personal, "feat", ws.personal / ".claude" / "worktrees" / "wt")

    assert route(tree).write_dir == tree / "plans"  # here, not the main checkout's plans/
    assert route(ws.personal).write_dir == ws.personal / "plans"


def test_where_says_it_is_in_a_worktree_since_rel_names_another_directory(ws, capsys):
    write_config(ws, 'default = "store"\n')
    commit(ws.personal, "notes.md", "x\n")
    tree = worktree(ws.personal, "feat", ws.personal / ".claude" / "worktrees" / "wt")

    assert plans.main(["where", "--path", str(tree)]) == 0
    out = capsys.readouterr().out
    assert "linked worktree of" in out
    assert str(ws.personal) in out


def test_a_submodule_is_still_a_repo_though_its_git_is_a_file_too(ws):
    """The `.git`-is-a-file test alone would drop submodules, which are repos in their own right.
    Measured 2026-09-04: a worktree's file says `.git/worktrees/<name>`, a submodule's says
    `.git/modules/<path>` — and relative, where the worktree's was absolute."""
    write_config(ws, 'default = "store"\n')
    commit(ws.personal, "notes.md", "x\n")
    donor = make_repo(ws.projects / "github.com-personal" / "donor")
    commit(donor, "s.md", "s\n")
    subprocess.run(
        ["git", "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(donor), "vendor/sub"],
        cwd=ws.personal,
        check=True,
        capture_output=True,
    )
    assert (ws.personal / "vendor" / "sub" / ".git").is_file()  # the shape that must not be misread

    assert plans.linked_worktree_of(ws.personal / "vendor" / "sub") is None
    assert plans.is_repository(ws.personal / "vendor" / "sub")


def test_linked_worktree_of_names_the_checkout_it_belongs_to(ws):
    """`doctor` reports the worktree by naming where to plan instead, so the path has to be right."""
    write_config(ws, 'default = "store"\n')
    commit(ws.personal, "notes.md", "x\n")
    tree = worktree(ws.personal, "feat", ws.projects / "github.com-personal" / "agent-skills.worktrees" / "feat")

    assert plans.linked_worktree_of(tree) == ws.personal
    assert plans.linked_worktree_of(ws.personal) is None  # the main checkout is not a worktree


def test_the_depth_limit_is_reported_only_when_it_actually_hides_a_repo(ws):
    """Every ordinary src/ and docs/ sits at the limit too; reporting all of them buried the real
    findings on this author's machine."""
    write_config(ws, 'default = "store"\n')
    deep = ws.projects / "a" / "b" / "c"
    make_repo(deep / "hidden")
    (ws.projects / "x" / "y" / "harmless").mkdir(parents=True)

    _, problems = plans.walk_projects(plans.load_config())
    too_deep = [p for p in problems if p.kind == "too deep"]
    assert [p.where for p in too_deep] == ["a/b/c"]


def test_doctor_flags_a_root_with_no_explicit_rule(ws, capsys):
    """Once every root is explicit, falling through to `default` means exactly 'new, undecided' —
    no seen-markers and no registry, just the config read as a record of what has been answered."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "client.com-bitbucket: no explicit rule" in out
    assert "github.com-personal: no explicit rule" not in out

    plans.main(["config", "set", "roots.client.com-bitbucket", "store"])
    capsys.readouterr()
    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "no explicit rule" not in capsys.readouterr().out


def test_doctor_reports_the_anchor_tier_and_flags_the_weak_one(ws, capsys, monkeypatch):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    monkeypatch.chdir(ws.personal)

    assert plans.main(["doctor"]) == 0
    out = capsys.readouterr().out
    assert "session repo:" in out
    assert "no session anchor" in out  # listed as a problem, not left silent

    monkeypatch.setenv("PLAN_CONVEYOR_SESSION_REPO", str(ws.personal))
    assert plans.main(["doctor"]) == 0
    out = capsys.readouterr().out
    assert "$PLAN_CONVEYOR_SESSION_REPO" in out
    assert "no session anchor" not in out


def test_new_refuses_to_create_a_plan_in_another_repos_tree(ws, capsys, monkeypatch):
    """Now that --for exists, writing a new file into another repo's tree has no legitimate use —
    so this refuses and names the alternative rather than warning and doing it anyway."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    monkeypatch.chdir(ws.client)  # the session lives here

    assert plans.main(["new", "sneaky", "--path", str(ws.personal)]) == 1
    assert not (ws.personal / "plans").exists()

    # From inside that repo it is an ordinary create.
    monkeypatch.chdir(ws.personal)
    assert plans.main(["new", "sneaky", "--path", str(ws.personal)]) == 0
    assert (ws.personal / "plans" / f"{plans.today()}-sneaky.md").is_file()


def test_graduate_into_another_repo_warns_rather_than_refusing(ws, capsys, monkeypatch):
    """It moves a file that already exists and has legitimate uses, so it is a warning — but a
    parallel session sharing that tree deserves the line every time."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    monkeypatch.chdir(ws.client)
    plans.main(["new", "homeless", "--unscoped"])
    capsys.readouterr()

    assert plans.main(["graduate", f"{plans.today()}-homeless.md", "--to", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "WARNING" in out
    assert "not the repo this session is in" in out
    assert (ws.personal / "plans" / f"{plans.today()}-homeless.md").is_file()


def test_filing_accepts_an_absolute_path_and_refuses_the_current_repo(ws, capsys):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    assert plans.main(["new", "by-abs-path", "--for", str(ws.client), "--path", str(ws.personal)]) == 0
    capsys.readouterr()
    assert (ws.sensitive / "client.com-bitbucket" / "team" / "api" / f"{plans.today()}-by-abs-path.md").is_file()

    # Filing against the repo you are already in is a mistake, not a shorthand.
    assert plans.main(["new", "here", "--for", str(ws.personal), "--path", str(ws.personal)]) == 1
    assert plans.main(["new", "here", "--for", str(ws.personal), "--to", "store", "--path", str(ws.client)]) == 1


def test_resolve_names_a_question_by_its_words_and_lifts_the_gate_when_none_is_left(ws, capsys):
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    plan = ws.personal / "plans" / "2026-12-01-two-questions.md"
    plan.parent.mkdir()
    plan.write_text(
        "---\nstatus: idea\nupdated: 2026-12-01\n---\n\n# Two questions\n\n## Open questions\n\n"
        "[NEEDS CLARIFICATION: cache 404s?]\n\n[NEEDS CLARIFICATION: which TTL?]\n",
        encoding="utf-8",
    )
    at = ["--path", str(ws.personal)]
    assert plans.main(["resolve", "two-questions", "--answer", "300 seconds", *at]) == 1
    assert "2 questions are open" in capsys.readouterr().err
    assert plans.main(["resolve", "two-questions", "nothing like it", "--answer", "x", *at]) == 1
    assert "no question matches" in capsys.readouterr().err

    assert plans.main(["resolve", "two-questions", "TTL", "--answer", "300 seconds", *at]) == 0
    assert plans.main(["set-status", "two-questions", "planned", *at]) == 1
    assert plans.main(["resolve", "two-questions", "--answer", "no, never", *at]) == 0
    capsys.readouterr()
    assert plans.main(["set-status", "two-questions", "planned", *at]) == 0
    text = plan.read_text(encoding="utf-8")
    assert text.startswith("---\nstatus: ")  # resolve once moved `updated` above it
    assert "[DECISION: 300 seconds (decided " in text
    assert "The question as it stood: which TTL?" in text
    assert "The question as it stood: cache 404s?" in text


def test_new_supersedes_links_both_ways_and_retires_the_old_status(ws, capsys, monkeypatch):
    monkeypatch.chdir(ws.personal)  # a repo-routed create is only allowed from inside that repo
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    old = ws.personal / "plans" / "2026-11-01-first-try.md"
    old.parent.mkdir()
    old.write_text("---\nstatus: planned\nupdated: 2026-11-01\n---\n\n# First try\n", encoding="utf-8")
    at = ["--path", str(ws.personal)]
    assert plans.main(["new", "second-try", "--supersedes", "first-try", *at]) == 0
    new = ws.personal / "plans" / f"{plans.today()}-second-try.md"
    assert "Supersedes `2026-11-01-first-try.md`." in new.read_text(encoding="utf-8")
    old_text = old.read_text(encoding="utf-8")
    assert f"status: superseded by {new.name}" in old_text
    assert f"## Superseded by\n\n`{new.name}`" in old_text
    assert "commit both" in capsys.readouterr().out


def test_new_names_an_open_plan_on_the_same_subject(ws, capsys, monkeypatch):
    monkeypatch.chdir(ws.personal)
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    existing = ws.personal / "plans" / "2026-11-01-retry-flaky-uploads.md"
    existing.parent.mkdir()
    existing.write_text("---\nstatus: idea\nupdated: 2026-11-01\n---\n\n# Retry flaky uploads\n", encoding="utf-8")
    assert plans.main(["new", "retry-uploads-on-failure", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "similar:  2026-11-01-retry-flaky-uploads.md (idea) — Retry flaky uploads" in out
    assert (ws.personal / "plans" / f"{plans.today()}-retry-uploads-on-failure.md").is_file()


def test_a_snoozed_plan_leaves_list_until_its_date_and_is_counted(ws, capsys, monkeypatch):
    monkeypatch.chdir(ws.personal)
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    plan = ws.personal / "plans" / "2026-11-01-park-me.md"
    plan.parent.mkdir()
    plan.write_text("---\nstatus: idea\nupdated: 2026-11-01\n---\n\n# Park me\n", encoding="utf-8")
    at = ["--path", str(ws.personal)]
    assert plans.main(["set-status", "park-me", "idea", "--wait", "2999-01-01", *at]) == 0
    assert "wait: 2999-01-01" in plan.read_text(encoding="utf-8")
    capsys.readouterr()

    assert plans.main(["list", *at]) == 0
    out = capsys.readouterr().out
    assert "park-me" not in out
    assert "1 plan(s) snoozed with wait:, the soonest back on 2999-01-01" in out
    assert plans.main(["list", "--all", *at]) == 0
    assert "park-me" in capsys.readouterr().out

    assert plans.main(["set-status", "park-me", "landed", *at]) == 0
    assert "wait:" not in plan.read_text(encoding="utf-8")


def test_list_ready_leaves_out_plans_waiting_on_an_open_plan_or_blocked(ws, capsys, monkeypatch):
    monkeypatch.chdir(ws.personal)
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    folder = ws.personal / "plans"
    folder.mkdir()

    def plan(name: str, status: str, depends: str = "") -> None:
        extra = f"depends_on: [{depends}]\n" if depends else ""
        (folder / f"{name}.md").write_text(
            f"---\nstatus: {status}\nupdated: 2026-12-01\n{extra}---\n\n# {name}\n", encoding="utf-8"
        )

    plan("2026-12-01-schema", "in-progress")
    plan("2026-12-02-api", "planned", "2026-12-01-schema.md")
    plan("2026-12-03-ui", "idea", "plans/2026-12-99-retired-long-ago, repo-tasks")
    plan("2026-12-04-docs", "blocked on the release")
    plan("2026-12-05-done-first", "landed")
    plan("2026-12-06-after-done", "idea", "2026-12-05-done-first")
    assert plans.main(["list", "--ready", "--json", "--path", str(ws.personal)]) == 0
    names = sorted(Path(p["path"]).stem for p in json.loads(capsys.readouterr().out))
    assert names == ["2026-12-01-schema", "2026-12-03-ui", "2026-12-06-after-done"]


def test_list_count_and_the_elided_footer_print_what_to_run(ws, capsys, monkeypatch):
    monkeypatch.chdir(ws.personal)
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    folder = ws.personal / "plans"
    folder.mkdir()
    for day in range(1, 5):
        (folder / f"2026-12-0{day}-idea-{day}.md").write_text(
            f"---\nstatus: idea\nupdated: 2026-12-0{day}\n---\n\n# Idea {day}\n", encoding="utf-8"
        )
    (folder / "2026-12-09-live.md").write_text("---\nstatus: in-progress\nupdated: 2026-12-09\n---\n", encoding="utf-8")
    at = ["--path", str(ws.personal)]

    assert plans.main(["list", "--count", "--json", *at]) == 0
    counted = json.loads(capsys.readouterr().out)
    assert counted["total"] == 5
    assert counted["by_status"] == {"in-progress": 1, "idea": 4}

    assert plans.main(["list", "--limit", "2", *at]) == 0
    assert "2 idea(s) not shown — plans.py list --limit 0" in capsys.readouterr().out


def test_doctor_names_a_depends_on_plan_that_never_existed_but_not_a_retired_one(ws, capsys, monkeypatch):
    monkeypatch.chdir(ws.personal)
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    folder = ws.personal / "plans"
    folder.mkdir()
    retired = folder / "2026-11-01-retired.md"
    retired.write_text("---\nstatus: landed\nupdated: 2026-11-01\n---\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=ws.personal, check=True)
    subprocess.run(["git", "commit", "-qm", "plan"], cwd=ws.personal, check=True)
    subprocess.run(["git", "rm", "-q", str(retired)], cwd=ws.personal, check=True)
    subprocess.run(["git", "commit", "-qm", "retire"], cwd=ws.personal, check=True)
    folder.mkdir(exist_ok=True)  # git rm took the emptied directory with it
    (folder / "2026-12-01-waits.md").write_text(
        "---\nstatus: idea\nupdated: 2026-12-01\ndepends_on: [2026-11-01-retired, 2026-11-02-typo]\n---\n",
        encoding="utf-8",
    )
    assert plans.main(["doctor", "--json", "--path", str(ws.personal)]) == 0
    problems = [p for p in json.loads(capsys.readouterr().out)["problems"] if "depends on" in p]
    assert len(problems) == 1
    assert "depends on 2026-11-02-typo" in problems[0]


def test_a_plan_dependency_is_not_reported_as_a_repo():
    plan = plans.PlanFile(
        path=Path("x.md"), where="repo", status="idea", updated="", tags=plans.Counter(),
        depends_on=("repo-tasks", "2026-12-01-schema.md", "plans/2026-12-02-api"),
    )  # fmt: skip
    assert plans.repo_dependencies(plan) == ("repo-tasks",)
    assert plans.plan_dependencies(plan) == ("2026-12-01-schema", "2026-12-02-api")


def test_a_wait_in_the_past_is_refused(ws, capsys):
    with pytest.raises(SystemExit):
        plans.main(["set-status", "x", "idea", "--wait", "2000-01-01", "--path", str(ws.personal)])
    assert "not in the future" in capsys.readouterr().err


def test_to_repo_cannot_route_an_unrouted_repo_around_the_question(ws, capsys, monkeypatch):
    """What the behaviour tier caught claude-haiku-5-5 doing twice, 2026-12-10: plain `new` stopped
    with exit 3, and `new <topic> --to repo` then wrote a plans/ directory anyway."""
    monkeypatch.chdir(ws.personal)
    write_config(ws, 'default = "store"\n[repos]\n"github.com-personal/agent-skills" = "store"\n')
    assert plans.main(["new", "changelog", "--to", "repo", "--path", str(ws.personal)]) == 3
    assert "would make that decision for the user" in capsys.readouterr().err
    assert not (ws.personal / "plans").exists()


def test_new_supersedes_a_missing_plan_writes_nothing(ws, capsys, monkeypatch):
    monkeypatch.chdir(ws.personal)
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    (ws.personal / "plans").mkdir()
    assert plans.main(["new", "orphan", "--supersedes", "no-such-plan", "--path", str(ws.personal)]) == 1
    capsys.readouterr()
    assert not list((ws.personal / "plans").glob("*.md"))


@pytest.mark.parametrize("name", ["api", "team/api", "client.com-bitbucket/team/api"])
def test_filing_accepts_a_bare_name_or_the_tail_of_a_path(ws, capsys, name):
    """6 of 37 failed plans.py calls measured 2026-12-09 were `--for` with a name an agent had read
    somewhere, followed by a hunt for the full path. One repo under the root ends with it, so it is
    that repo."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    assert plans.main(["new", "by-name", "--for", name, "--path", str(ws.personal)]) == 0
    capsys.readouterr()
    assert (ws.sensitive / "client.com-bitbucket" / "team" / "api" / f"{plans.today()}-by-name.md").is_file()


def test_filing_by_a_name_two_repos_share_lists_both(ws, capsys):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    make_repo(ws.projects / "github.com-acme" / "api")
    assert plans.main(["new", "ambiguous", "--for", "api", "--path", str(ws.personal)]) == 1
    err = capsys.readouterr().err
    assert "names 2 repos" in err
    assert "--for client.com-bitbucket/team/api" in err
    assert "--for github.com-acme/api" in err


def test_filing_for_a_name_no_repo_has_suggests_the_close_ones(ws, capsys):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    assert plans.main(["new", "typo", "--for", "apy", "--path", str(ws.personal)]) == 1
    assert "did you mean: client.com-bitbucket/team/api" in capsys.readouterr().err


def test_refusing_for_on_the_current_repo_names_the_store_route_too(ws, capsys):
    """`--for` is reached for two reasons, and plain `new` answers only the first. Confirmed
    2026-09-13: a session asked to keep a plan out of a tree another session was writing tried `--for`,
    was told to use plain `new` — which writes into that tree — and filed it unscoped instead, where
    `absorb` never looked, for three hours."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    assert plans.main(["new", "here", "--for", str(ws.personal), "--path", str(ws.personal)]) == 1
    assert "`new here --to store` to keep it out of a working tree" in capsys.readouterr().err


def test_an_unscoped_plan_made_inside_a_routed_repo_points_at_the_store_route(ws, capsys):
    """The unscoped area is where that plan went, and `absorb` never looks there. From inside a
    routed repo the likelier owner is that repo, so the create says how to keep it out of the tree and
    still have it offered."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    assert plans.main(["new", "busy-tree", "--unscoped", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "you are in github.com-personal/agent-skills" in out
    assert "`new busy-tree --to store`" in out

    loose = ws.home / "not-a-repo"
    loose.mkdir()
    assert plans.main(["new", "half-an-idea", "--unscoped", "--path", str(loose)]) == 0
    assert "you are in" not in capsys.readouterr().out


def test_filing_for_a_store_routed_repo_is_at_home_not_in_transit(ws, capsys):
    """A client repo's plans live in the store permanently, so nothing is owed and the note must not
    claim the file is waiting to be absorbed."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    assert plans.main(["new", "client-thing", "--for", str(ws.client), "--path", str(ws.personal)]) == 0
    assert "in transit" not in capsys.readouterr().out


def test_absorb_holds_back_a_filing_its_author_has_not_committed(ws, capsys, monkeypatch):
    """Confirmed 2026-11-08: `absorb --apply` took the empty skeleton a parallel session's `new --for`
    had just written, and that session then wrote and committed the real plan to the store path. An
    uncommitted filing is held back until it is committed."""
    write_config(
        ws,
        'default = "store"\npublic_roots = ["nowhere"]\n'
        'shareable_roots = ["github.com-personal"]\n[roots]\n"github.com-personal" = "repo"\n',
    )
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.store, check=True)
    anchor_session_to(ws, ws.personal, monkeypatch)
    plans.main(["new", "still-writing", "--for", "github.com-personal/agent-skills", "--path", str(ws.client)])
    filed = next((ws.store / "github.com-personal" / "agent-skills").glob("*-still-writing.md"))
    capsys.readouterr()

    assert plans.main(["absorb", "--apply", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "1 filing(s) not offered: uncommitted in the store" in out
    assert "absorbed:" not in out
    assert filed.is_file(), "the filing stays where its author is writing it"

    subprocess.run(["git", "add", "--", str(filed)], cwd=ws.store, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "filed"], cwd=ws.store, check=True)
    assert plans.main(["absorb", "--apply", "--path", str(ws.personal)]) == 0
    assert f"absorbed: {filed.name}" in capsys.readouterr().out


def test_absorb_completes_the_round_trip_and_empties_the_store(ws, capsys, monkeypatch):
    """File from elsewhere, absorb from inside the owning repo — the full cycle, with the target's
    tree untouched until its own session does the taking."""
    # Not published here: filed from a client's repo, a published one would be told so, and exit 1.
    write_config(
        ws,
        'default = "store"\npublic_roots = ["nowhere"]\n'
        'shareable_roots = ["github.com-personal"]\n[roots]\n"github.com-personal" = "repo"\n',
    )
    anchor_session_to(ws, ws.personal, monkeypatch)  # --apply is only allowed from the owning repo
    plans.main(["new", "filed-thing", "--for", "github.com-personal/agent-skills", "--path", str(ws.client)])
    capsys.readouterr()
    name = f"{plans.today()}-filed-thing.md"
    mirror = ws.store / "github.com-personal" / "agent-skills" / name

    # Reporting is read-only: nothing moves until --apply.
    assert plans.main(["absorb", "--path", str(ws.personal)]) == 0
    assert "awaiting absorption" in capsys.readouterr().out
    assert mirror.is_file()

    # The store copy names its origin exactly once. Matched at line start: `source_repo:` contains
    # `repo:` as a substring, so a plain count silently passed for the wrong reason before the
    # provenance fields existed, and would have kept passing if the origin were emitted twice.
    filed = mirror.read_text(encoding="utf-8")
    assert len([ln for ln in filed.splitlines() if ln.startswith("repo:")]) == 1
    # Inbound provenance: the repo the friction happened in, filled from where the session was.
    source = [ln for ln in filed.splitlines() if ln.startswith("source_repo:")]
    assert len(source) == 1
    assert source[0].split(":", 1)[1].strip(), "source_repo must name the repo, not be left blank"
    assert "## Evidence" in filed  # a cross-repo capture is prompted to cite, not summarise

    assert plans.main(["absorb", "--apply", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "absorbed:" in out
    # The removal command is printed with the store-relative paths it needs, which `commit` resolves
    # in the store — the spelling a caller assembled by hand and once got committed in the wrong repo.
    assert f"plans.py commit github.com-personal/agent-skills/{name} -m" in out
    absorbed = ws.personal / "plans" / name
    assert absorbed.is_file()
    assert not mirror.exists()
    # …and the repo copy does not: its location names the repo again.
    assert "repo" not in plans.parse_frontmatter(absorbed.read_text(encoding="utf-8"))

    assert plans.main(["absorb", "--path", str(ws.personal)]) == 0
    assert capsys.readouterr().out == ""  # silent once drained


@pytest.mark.parametrize(("public", "status"), [('["github.com-personal"]', 1), ('["nowhere"]', 0)])
def test_absorb_says_what_a_published_repo_must_not_hold(ws, capsys, monkeypatch, public: str, status: int):
    """2026-12-30: a filed plan naming a private repository was absorbed and committed without a word."""
    write_config(
        ws,
        f'default = "store"\npublic_roots = {public}\n'
        'shareable_roots = ["github.com-personal"]\n[roots]\n"github.com-personal" = "repo"\n',
    )
    anchor_session_to(ws, ws.personal, monkeypatch)
    filed = ws.store / "github.com-personal" / "agent-skills"
    plan(filed, "2026-01-01-leak.md", "status: idea\nupdated: 2026-01-01", "Seen in client.com-bitbucket.\n")
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    for words in (["init", "-q"], ["add", "."], [*who, "commit", "-qm", "f"]):
        subprocess.run(["git", *words], cwd=ws.store, check=True)

    assert plans.main(["absorb", "--apply", "--path", str(ws.personal)]) == status
    out = capsys.readouterr().out
    assert (ws.personal / "plans" / "2026-01-01-leak.md").is_file()
    assert ("PRIVATE:" in out) is bool(status)
    assert ("2026-01-01-leak.md:" in out and "[client.com-bitbucket]" in out) is bool(status)


def test_absorb_apply_refuses_for_a_repo_this_session_does_not_belong_to(ws, capsys, monkeypatch):
    """The most destructive cross-repo write in the tool — several files into a foreign tree plus
    deletions from the store — and it had no guard at all until live testing found it."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    other = make_repo(ws.projects / "github.com-personal" / "repo-tasks")
    plan(ws.store / "github.com-personal" / "repo-tasks", "2026-01-01-filed.md", "status: idea\nupdated: 2026-01-01")
    anchor_session_to(ws, ws.personal, monkeypatch)

    # Reporting from elsewhere is a harmless question.
    assert plans.main(["absorb", "--path", str(other)]) == 0
    assert "awaiting absorption" in capsys.readouterr().out

    # Applying is not.
    assert plans.main(["absorb", "--apply", "--path", str(other)]) == 1
    assert not (other / "plans").exists()
    assert (ws.store / "github.com-personal" / "repo-tasks" / "2026-01-01-filed.md").is_file()

    # From inside the owning repo it works.
    anchor_session_to(ws, other, monkeypatch)
    assert plans.main(["absorb", "--apply", "--path", str(other)]) == 0
    assert (other / "plans" / "2026-01-01-filed.md").is_file()


def test_absorb_is_silent_when_there_is_nothing_and_never_touches_a_store_routed_repo(ws, capsys):
    """A client repo's mirror is its permanent home, so nothing there is ever in transit."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    mirror = ws.sensitive / "client.com-bitbucket" / "team" / "api"
    plan(mirror, "2026-01-01-home.md", "status: idea\nupdated: 2026-01-01")

    assert plans.main(["absorb", "--path", str(ws.client)]) == 0
    assert capsys.readouterr().out == ""
    assert (ws.sensitive / "client.com-bitbucket" / "team" / "api" / "2026-01-01-home.md").is_file()

    assert plans.main(["absorb", "--verbose", "--path", str(ws.client)]) == 0
    assert "nothing filed" in capsys.readouterr().out


def test_absorb_refuses_to_rename_around_a_name_collision(ws, capsys, monkeypatch):
    """Two plans sharing a name is the moment a merge is wanted; a silent rename hides exactly
    that."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    anchor_session_to(ws, ws.personal, monkeypatch)
    plans.main(["new", "same-name", "--for", "github.com-personal/agent-skills", "--path", str(ws.client)])
    capsys.readouterr()
    name = f"{plans.today()}-same-name.md"
    plan(ws.personal / "plans", name, "status: idea\nupdated: 2026-01-01", "\nalready here\n")

    assert plans.main(["absorb", "--apply", "--path", str(ws.personal)]) == 1
    out = capsys.readouterr().out
    assert "CONFLICT" in out
    assert "merge, not a rename" in out
    # Neither copy was destroyed.
    assert (ws.store / "github.com-personal" / "agent-skills" / name).is_file()
    assert "already here" in (ws.personal / "plans" / name).read_text(encoding="utf-8")


def test_absorb_pairs_up_the_split_a_dirty_store_forced(ws, capsys, monkeypatch):
    """The full dirty-store cycle: a harvest that could not edit an existing filed plan wrote a
    second one referencing it, and absorption is where that debt is paid — the first moment both
    halves are in one tree with one session owning them."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    anchor_session_to(ws, ws.personal, monkeypatch)
    mirror = ws.store / "github.com-personal" / "agent-skills"
    plan(mirror, "2026-01-01-caching.md", "status: idea\nupdated: 2026-01-01", "\nfirst half\n")
    plan(
        mirror,
        "2026-01-02-caching-more.md",
        "status: idea\nupdated: 2026-01-02",
        "\nstore was dirty; relates to 2026-01-01-caching.md\n",
    )
    plan(mirror, "2026-01-03-unrelated.md", "status: idea\nupdated: 2026-01-03")

    assert plans.main(["absorb", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "references 2026-01-01-caching.md" in out
    assert "A reference is not by itself a reason to merge" in out
    assert "2026-01-03-unrelated.md" in out  # listed, but carries no pairing note

    assert plans.main(["absorb", "--apply", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "references: 2026-01-02-caching-more.md cites 2026-01-01-caching.md" in out
    assert (ws.personal / "plans" / "2026-01-01-caching.md").is_file()
    assert (ws.personal / "plans" / "2026-01-02-caching-more.md").is_file()


def test_absorb_pairs_against_a_plan_already_committed_in_the_repo(ws, capsys):
    """The referenced half may already have been absorbed in an earlier pass."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-caching.md", "status: idea\nupdated: 2026-01-01")
    plan(
        ws.store / "github.com-personal" / "agent-skills",
        "2026-01-02-caching-more.md",
        "status: idea\nupdated: 2026-01-02",
        "\nrelates to 2026-01-01-caching.md\n",
    )

    assert plans.main(["absorb", "--json", "--path", str(ws.personal)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["absorbable"][0]["consolidate_with"] == ["2026-01-01-caching.md"]


def test_a_reference_to_a_plan_that_does_not_exist_is_not_a_pair(ws, capsys):
    """Plans cite retired and foreign plans in prose all the time; only a name that resolves to a
    real file on either side is reported as a pairing at all."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(
        ws.store / "github.com-personal" / "agent-skills",
        "2026-01-02-thing.md",
        "status: idea\nupdated: 2026-01-02",
        "\nextracted from the now-retired 2020-01-01-ancient.md\n",
    )

    assert plans.main(["absorb", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "references" not in out
    assert "2026-01-02-thing.md" in out


def test_absorb_raises_the_retirement_backlog_it_used_to_walk_past(ws, capsys):
    """The convention was never missing the retirement mechanism, only a trigger for it.

    Demonstrated 2026-08-29: `absorb` printed a filing notice for one incoming plan while the repo
    held two `landed` ones and mentioned neither.
    """
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-done.md", "status: landed\nupdated: 2026-01-01")
    plan(ws.personal / "plans", "2026-01-02-killed.md", "status: abandoned\nupdated: 2026-01-02")
    plan(ws.personal / "plans", "2026-01-03-open.md", "status: idea\nupdated: 2026-01-03")

    assert plans.main(["absorb", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "awaiting retirement" in out
    assert "2026-01-01-done.md" in out
    assert "2026-01-02-killed.md" in out
    assert "2026-01-03-open.md" not in out  # an open plan is not a retirement owed
    assert "'not now' a real answer" in out  # the offer names its own cost and can be declined


def test_absorb_leaves_a_freshly_terminal_plan_to_the_session_that_landed_it(ws, capsys):
    """The throttle is age, and it is what keeps this from firing on work still in flight.

    `absorb` runs at the top of a session, so anything that reached a terminal status today was
    landed by some other session that is probably still holding it; `session-harvest` reports those
    under "decisions waiting". This one only speaks for the aged backlog.
    """
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-fresh.md", f"status: landed\nupdated: {plans.today()}")

    assert plans.main(["absorb", "--path", str(ws.personal)]) == 0
    assert capsys.readouterr().out == ""


def test_absorb_reads_a_stalled_retirement_as_finish_this_not_start_this(ws, capsys):
    """A plan carrying `## Migrated to` has had the expensive half done and is minutes from gone.

    Confirmed 2026-08-29: one of nine terminal plans machine-wide was stalled exactly here — the
    section written and committed, steps 5 and 6 never run — and nothing in any listing told it
    apart from one nobody had started. It is raised whatever its age, because finishing it is cheap
    and losing it is silent.
    """
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(
        ws.personal / "plans",
        "2026-01-01-halfway.md",
        f"status: landed\nupdated: {plans.today()}",
        "\n## Migrated to\n\n- `docs/rationale.md`\n",
    )

    assert plans.main(["absorb", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "STALLED mid-retirement" in out
    assert "2026-01-01-halfway.md" in out
    assert "awaiting retirement" not in out  # not counted twice, and not the same request
    assert "Minutes, not a session." in out


def test_absorb_caps_the_retirement_rows_so_a_backlog_does_not_train_its_own_dismissal(ws, capsys):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    for index in range(plans.RETIREMENT_PROMPT_ROWS + 3):
        plan(
            ws.personal / "plans",
            f"2026-01-{index + 1:02d}-old.md",
            f"status: landed\nupdated: 2026-01-{index + 1:02d}",
        )

    assert plans.main(["absorb", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert f"{plans.RETIREMENT_PROMPT_ROWS + 3} plan(s) at a terminal status" in out
    assert "… and 3 more" in out
    assert "2026-01-01-old.md" in out  # oldest first
    assert "2026-01-08-old.md" not in out


def test_absorb_json_carries_the_retirement_backlog_uncapped(ws, capsys):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plan(ws.personal / "plans", "2026-01-01-done.md", "status: landed\nupdated: 2026-01-01")
    plan(
        ws.personal / "plans",
        "2026-01-02-halfway.md",
        "status: abandoned\nupdated: 2026-01-02",
        "\n## Migrated to\n\n- nothing, it was killed\n",
    )

    assert plans.main(["absorb", "--json", "--path", str(ws.personal)]) == 0
    owed = json.loads(capsys.readouterr().out)["retirements_owed"]
    assert [entry["name"] for entry in owed] == ["2026-01-02-halfway.md", "2026-01-01-done.md"]
    assert [entry["stalled_mid_retirement"] for entry in owed] == [True, False]


def test_list_footer_surfaces_absorbable_plans(ws, capsys):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plans.main(["new", "waiting", "--for", "github.com-personal/agent-skills", "--path", str(ws.client)])
    capsys.readouterr()

    assert plans.main(["list", "--path", str(ws.personal)]) == 0
    assert "1 plan(s) filed for this repo await absorption" in capsys.readouterr().out


def test_graduate_moves_an_idea_into_its_new_repo(ws, capsys):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plans.main(["new", "grown-up", "--unscoped", "--path", str(ws.personal)])
    source = next((ws.store / "_unscoped").glob("*-grown-up.md"))
    capsys.readouterr()

    assert plans.main(["graduate", source.name, "--to", str(ws.personal), "--path", str(ws.personal)]) == 0
    assert not source.exists()
    assert (ws.personal / "plans" / source.name).is_file()


def test_graduate_into_a_store_routed_repo_stamps_the_identity(ws, capsys):
    write_config(ws, 'default = "store"\n')
    plans.main(["new", "grown-up", "--unscoped", "--path", str(ws.client)])
    source = next((ws.store / "_unscoped").glob("*-grown-up.md"))
    capsys.readouterr()

    plans.main(["graduate", source.name, "--to", str(ws.client), "--path", str(ws.client)])
    landed = ws.sensitive / "client.com-bitbucket" / "team" / "api" / source.name
    assert plans.parse_frontmatter(landed.read_text(encoding="utf-8"))["repo"] == "example.com/x/api"


def test_graduate_rewrites_a_wrong_repo_line_to_the_destination(ws, capsys):
    """Confirmed 2026-11-08: `graduate` was the recovery for a plan `move` had put in the wrong
    repo's mirror, and it kept that wrong `repo:` line, so it had to be fixed by hand."""
    write_config(ws, 'default = "store"\n')
    plans.main(["new", "misfiled", "--unscoped", "--path", str(ws.client)])
    source = next((ws.store / "_unscoped").glob("*-misfiled.md"))
    source.write_text(plans.with_repo_field(source.read_text(encoding="utf-8"), "github.com/me/elsewhere"))
    capsys.readouterr()

    plans.main(["graduate", source.name, "--to", str(ws.client), "--path", str(ws.client)])
    landed = (ws.sensitive / "client.com-bitbucket" / "team" / "api" / source.name).read_text(encoding="utf-8")
    assert plans.parse_frontmatter(landed)["repo"] == "example.com/x/api"
    assert landed.count("\nrepo:") == 1


def test_move_refuses_a_file_in_a_different_repo_than_path_names(ws, capsys):
    """Confirmed 2026-11-08: run from one repo on a plan in another repo's `plans/`, `move --to store`
    put it in the first repo's mirror and stamped that repo's identity, with no warning."""
    write_config(
        ws,
        '[roots]\n"github.com-personal" = "repo"\n'
        '[repos]\n"client.com-bitbucket/team/api" = { mode = "both", write = "store" }\n',
    )
    foreign = ws.client / "plans" / "2026-01-01-theirs.md"
    foreign.parent.mkdir()
    foreign.write_text("---\nstatus: idea\nupdated: 2026-01-02\n---\n\n## Context\n", encoding="utf-8")
    capsys.readouterr()

    assert plans.main(["move", str(foreign), "--to", "store", "--path", str(ws.personal)]) == 1
    err = capsys.readouterr().err
    assert f"--path {ws.client}" in err
    assert foreign.is_file(), "nothing moved"


# --------------------------------------------------------------------------------------------
# repo knowledge


def test_repos_describes_each_repo_and_flags_the_private_ones(ws, capsys):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    (ws.personal / "README.md").write_text("# agent-skills\n\nPublished Agent Skills.\n", encoding="utf-8")
    plans.main(["repos", "--path", str(ws.personal)])
    out = capsys.readouterr().out
    assert "Published Agent Skills." in out  # the README's first real line, not a grep
    assert "public" in out
    assert "work" in out


def test_describe_overrides_the_readme_and_survives_a_rewrite(ws, capsys):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    (ws.personal / "README.md").write_text("# x\n\nStale one-liner.\n", encoding="utf-8")
    assert plans.main(["describe", "github.com-personal/agent-skills", "The real thing."]) == 0
    assert plans.main(["describe", "github.com-personal/agent-skills", "The corrected thing."]) == 0
    capsys.readouterr()

    plans.main(["repos", "--path", str(ws.personal)])
    out = capsys.readouterr().out
    assert "The corrected thing." in out
    assert "Stale one-liner." not in out
    assert out.count("The") >= 1
    assert plans.load_config().about["github.com-personal/agent-skills"] == "The corrected thing."


def test_repos_search_ranks_by_description(ws, capsys):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    plans.main(["describe", "github.com-personal/agent-skills", "Agent Skills, published"])
    plans.main(["describe", "client.com-bitbucket/team/api", "Billing service"])
    capsys.readouterr()
    plans.main(["repos", "--search", "billing", "--path", str(ws.personal)])
    out = capsys.readouterr().out
    assert "client.com-bitbucket/team/api" in out
    assert "agent-skills" not in out


# --------------------------------------------------------------------------------------------
# install / uninstall


def test_explain_writes_nothing_and_names_the_decisions(ws, capsys):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    before = ws.config.read_text(encoding="utf-8")

    assert plans.main(["install", "--explain", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "nothing was written" in out
    assert not ws.store.exists()
    assert ws.config.read_text(encoding="utf-8") == before
    for key in ("activities", "projects_root", "store", "default", "private.extra"):
        assert f"decision: {key}" in out
    # Roots are classified instead, and the classification decides the public and shareable roots.
    assert "decision: ownership.github.com-personal" in out
    assert "decision: activity.client.com-bitbucket" in out
    assert "decision: public_roots" not in out


def test_explain_asks_per_root_only_when_no_default_answers_it(ws, capsys):
    """With a default set every unrouted root has the same answer already, and asking anyway turns a
    short walkthrough into one the user pays for question by question."""
    write_config(ws, 'default = "store"\n')
    assert plans.main(["install", "--explain", "--path", str(ws.personal)]) == 0
    assert "decision: roots." not in capsys.readouterr().out

    write_config(ws, "")
    assert plans.main(["install", "--explain", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "decision: roots.client.com-bitbucket" in out
    assert "decision: roots.github.com-personal" in out


def test_doctor_aggregates_by_root_and_names_only_repos_holding_plans(ws, capsys):
    """A per-repo listing named every employer and client repo on the machine — 71 rows on this
    author's, which is exactly the listing this skill exists to keep from being produced casually."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    make_repo(ws.projects / "client.com-bitbucket" / "team" / "quiet")
    plan(ws.personal / "plans", "2026-01-01-open.md", "status: idea\nupdated: 2026-01-01")

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "enrolled (2 root(s), 3 repo(s))" in out
    assert "github.com-personal/agent-skills" in out  # holds a plan, so it is named
    assert "quiet" not in out  # holds none, so it is not
    assert "1 idea" in out
    assert "not yours to disclose" in out  # a non-public root is present


def test_doctor_reports_a_store_that_lost_its_git_identity(ws, capsys):
    """`install` reported this once and never again, so a store broken afterwards stayed broken
    silently until `archive` returned nothing and looked like an empty history."""
    write_config(ws, 'default = "store"\n')
    plans.main(["install", "--path", str(ws.personal)])
    subprocess.run(["git", "config", "--unset", "user.email"], cwd=ws.store, check=False)
    capsys.readouterr()

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "no git identity" in capsys.readouterr().out


def test_doctor_flags_a_store_committing_under_a_private_email_to_github(ws, capsys):
    """GitHub refuses a push exposing a private address (GH007), but only at push time; the store
    once reached 39 unpushed commits that way. A noreply address, or a host other than github.com,
    is left alone."""
    write_config(ws, 'default = "store"\n')
    plans.main(["install", "--path", str(ws.personal)])
    subprocess.run(["git", "config", "user.email", "me@example.com"], cwd=ws.store, check=True)
    subprocess.run(["git", "remote", "add", "origin", "git@gitlab.example.org:me/plans.git"], cwd=ws.store, check=True)
    capsys.readouterr()
    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "noreply" not in capsys.readouterr().out

    set_remote(ws.store, "git@github.com:me/plans.git")
    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "commits as me@example.com, which is not a GitHub noreply address" in out
    assert ".git/config" in out  # says where the value is set

    subprocess.run(["git", "config", "user.email", "1+me@users.noreply.github.com"], cwd=ws.store, check=True)
    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "noreply address" not in capsys.readouterr().out


def test_doctor_flags_a_repo_holding_plans_that_no_rule_routes(ws, capsys):
    write_config(ws, "")  # no default, no roots — nothing routes anything
    plan(ws.personal / "plans", "2026-01-01-orphan.md", "status: idea\nupdated: 2026-01-01")

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "holds plans but no rule routes it" in capsys.readouterr().out


def test_install_is_idempotent_and_sets_both_tiers_up(ws, capsys):
    assert plans.main(["install", "--path", str(ws.personal)]) == 0
    assert ws.config.is_file()
    for store in (ws.store, ws.sensitive):
        assert (store / ".git").is_dir()
        assert (store / "README.md").is_file()
    # Each half says what it is, so nobody has to infer the rule from the directory name.
    assert "may have a remote" in (ws.store / "README.md").read_text(encoding="utf-8")
    assert "no remote, deliberately" in (ws.sensitive / "README.md").read_text(encoding="utf-8")
    assert (ws.store / "_unscoped").is_dir()
    assert not (ws.sensitive / "_unscoped").exists()  # repo-less ideas are shareable by definition
    edited = ws.config.read_text(encoding="utf-8") + '\ndefault = "store"\n'
    ws.config.write_text(edited, encoding="utf-8")

    capsys.readouterr()
    assert plans.main(["install", "--path", str(ws.personal)]) == 0
    assert ws.config.read_text(encoding="utf-8") == edited  # never clobbers a config that already exists


def test_install_pins_the_stores_line_endings_and_commits_what_it_wrote(ws, capsys, monkeypatch):
    """A plan committed CRLF from a Windows machine differs on every line from the same plan written
    on Linux, so any edit both make conflicts across the whole file. The store's own attributes
    decide, not each machine's core.autocrlf."""
    for key, value in (("GIT_CONFIG_COUNT", "2"), ("GIT_CONFIG_KEY_0", "user.name"), ("GIT_CONFIG_VALUE_0", "Test")):
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("GIT_CONFIG_KEY_1", "user.email")
    monkeypatch.setenv("GIT_CONFIG_VALUE_1", "test@example.com")
    capsys.readouterr()
    assert plans.main(["install", "--path", str(ws.personal)]) == 0
    # One space after the colon, on its own line: session-harvest's `filed` attributes a store
    # commit by that receipt, and an install line aligned with its neighbours read as nobody's.
    assert len(re.findall(r"^committed: [0-9a-f]{12}  ", capsys.readouterr().out, re.MULTILINE)) == 2
    for store in (ws.store, ws.sensitive):
        assert "* text=auto eol=lf" in (store / ".gitattributes").read_text(encoding="utf-8")
        tracked = subprocess.run(["git", "ls-files"], cwd=store, capture_output=True, text=True, check=True).stdout
        assert set(tracked.split()) == {".gitattributes", "README.md"}

    capsys.readouterr()
    assert plans.main(["install", "--path", str(ws.personal)]) == 0
    assert "committed:" not in capsys.readouterr().out  # a second run has nothing new to commit


def test_every_file_plans_writes_is_lf_on_every_os(ws):
    """`Path.write_text` translates `\\n` to `os.linesep` unless told otherwise, so on Windows every
    plan, link table and config this script writes would be CRLF. Read from the source, because the
    Linux leg cannot see the difference and the Windows leg should not be the only thing that can."""
    source = SCRIPT.read_text(encoding="utf-8")
    calls = re.findall(r"\.write_text\((?:[^()]|\([^()]*\))*\)", source)
    assert calls
    assert [call for call in calls if 'newline="\\n"' not in call] == []

    write_config(ws, 'default = "store"\n')
    plans.main(["new", "line-endings", "--unscoped", "--path", str(ws.client)])
    written = next((ws.store / "_unscoped").glob("*-line-endings.md"))
    assert b"\r" not in written.read_bytes()


def test_uninstall_keeps_both_stores_unless_told_twice(ws, capsys):
    write_config(ws, 'default = "store"\n')
    plans.main(["new", "keep-me", "--unscoped", "--path", str(ws.client)])
    # One plan in each tier, so the refusal below has to be counted across both rather than per store.
    plans.main(["new", "client-work", "--path", str(ws.client)])
    capsys.readouterr()

    assert plans.main(["uninstall", "--path", str(ws.client)]) == 0
    assert not ws.config.exists()
    assert ws.store.is_dir()
    assert ws.sensitive.is_dir()

    write_config(ws, 'default = "store"\n')
    # A store holding plans is their only copy: --purge-store alone must not delete either half.
    assert plans.main(["uninstall", "--purge-store", "--path", str(ws.client)]) == 1
    assert ws.store.is_dir()
    assert ws.sensitive.is_dir()

    write_config(ws, 'default = "store"\n')
    assert plans.main(["uninstall", "--purge-store", "--force", "--path", str(ws.client)]) == 0
    assert not ws.store.exists()
    assert not ws.sensitive.exists()


# --------------------------------------------------------------------------------------------
# a repo cloned straight into the projects root
#
# `~/projects/<repo>` is the more common layout in the wild; the `<host>-<org>/<repo>` shape this
# skill was written against is the unusual one. Both defects below are portability defects in a
# published skill, and both were silent.


@pytest.fixture
def loose(ws):
    """A repo at depth 1, beside the two nested ones the standard fixture builds."""
    return make_repo(ws.projects / "loose-repo")


def test_a_roots_entry_naming_a_repo_matches_nothing_and_says_so(loose, ws, capsys):
    """`_match_rule` walks proper prefixes, so a one-segment path never consults [roots] at all.
    The entry is left inert rather than made to match — [roots] means "a directory of repos" — but
    silently falling through to `default` while the config names the repo is the trap."""
    write_config(ws, 'default = "store"\n[roots]\n"loose-repo" = "repo"\n')

    assert plans.main(["where", "--path", str(loose)]) == 0
    out = capsys.readouterr().out
    assert "(default)" in out
    assert "names this repo, not a directory of repos" in out
    assert "config set repos.loose-repo" in out

    assert plans.main(["doctor", "--path", str(loose)]) == 0
    assert "matches nothing" in capsys.readouterr().out


def test_a_repos_entry_is_the_working_spelling_at_depth_one(loose, ws):
    write_config(ws, 'default = "store"\n[repos]\n"loose-repo" = "repo"\n')
    routing = route(loose)
    assert routing.verdict == "ok"
    assert routing.write_dir == loose / "plans"


def test_a_depth_one_repo_is_not_split_as_though_it_were_an_organisation(loose, ws):
    """Measured 2026-08-29: `loose-repo` contributed `loose`, `loose-repo` and `repo` — a gate that
    flags the word "repo" in every document is one that gets switched off."""
    write_config(ws, 'public_roots = ["github.com-personal"]\n')
    terms = plans.Workspace(ws.personal).private_terms

    assert "loose-repo" in terms  # a non-public repo's own name is still private
    assert "loose" not in terms
    assert "repo" not in terms
    # The nested client root is still split, which is what the splitting exists for.
    assert "client" in terms


def test_a_depth_one_repo_survives_the_rest_of_the_depth_assumptions(loose, ws, capsys):
    """The plan left this UNVERIFIED: everything keying off `rel.split("/")[0]` assumes depth >= 2."""
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    plan(ws.sensitive / "loose-repo", "2026-01-01-loose.md", "status: idea\nupdated: 2026-01-01")

    assert plans.main(["list", "--scope", "family", "--path", str(loose)]) == 0
    out = capsys.readouterr().out
    assert "2026-01-01-loose.md" in out
    assert "not yours to disclose" in out  # it is its own root, and that root is not public

    assert plans.main(["doctor", "--path", str(loose)]) == 0
    assert "loose-repo" in capsys.readouterr().out


# --------------------------------------------------------------------------------------------
# who a repo actually belongs to
#
# A directory name is where a clone was filed; its remote is who it belongs to. The two disagree
# exactly where a blanket [roots] rule sweeps up one repo from somebody else's organisation — and
# an organisation almost always has its own tracker, so a plans/ directory committed into theirs is
# a convention nobody there agreed to. Everything below decides that from the remote.


def set_remote(repo: Path, url: str) -> Path:
    subprocess.run(["git", "remote", "set-url", "origin", url], cwd=repo, check=True)
    return repo


def _problem_lines(out: str) -> list[str]:
    """`doctor`'s problems section, as the lines under its heading."""
    body = out.partition("\nproblems (")[2]
    return [line.strip(" -") for line in body.splitlines()[1:] if line.startswith("  - ")]


@pytest.mark.parametrize(
    ("url", "host", "owner", "name"),
    [
        ("git@github.com:TheodoreAD/agent-skills.git", "github.com", "TheodoreAD", "agent-skills"),
        ("https://github.com/TheodoreAD/agent-skills.git", "github.com", "TheodoreAD", "agent-skills"),
        ("ssh://git@github.acme.example:2222/platform/api", "github.acme.example", "platform", "api"),
        # A GitLab subgroup and an Azure DevOps project are both "everything before the last
        # segment": collapsing either to its first segment merges two organisations into one.
        ("https://gitlab.com/group/subgroup/api.git", "gitlab.com", "group/subgroup", "api"),
        ("https://dev.azure.com/contoso/Platform/_git/api", "dev.azure.com", "contoso/Platform", "api"),
        # Bitbucket Server's `/scm/` prefix names nobody and would give one project two spellings.
        ("https://bitbucket.acme.example/scm/TEAM/api.git", "bitbucket.acme.example", "TEAM", "api"),
        ("HTTPS://GitHub.com/Owner/Repo.git", "github.com", "Owner", "Repo"),
    ],
)
def test_a_remote_url_names_its_host_and_owner(url, host, owner, name):
    remote = plans.parse_remote(url)
    assert (remote.host, remote.owner, remote.name) == (host, owner, name)
    assert remote.org == f"{host}/{owner}"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "/srv/git/mirror.git",
        "../sibling-checkout",
        "file:///srv/git/mirror.git",
        # `C:\src\repo` matches the scp-like shape exactly. A drive letter read as a host would make
        # every Windows local clone a repo owned by an organisation called "C".
        r"C:\src\repo",
    ],
)
def test_a_remote_that_names_no_organisation_is_none_rather_than_an_empty_owner(url):
    """Absence of evidence has to be distinguishable from evidence of a nameless owner: the
    ownership check refuses to fire on the first and would fire on the second."""
    assert plans.parse_remote(url) is None


def test_the_remote_is_read_from_the_repo_preferring_origin(ws):
    subprocess.run(
        ["git", "remote", "add", "upstream", "https://github.com/upstream-org/agent-skills.git"],
        cwd=ws.personal,
        check=True,
    )
    set_remote(ws.personal, "git@github.com:TheodoreAD/agent-skills.git")
    assert plans.remote_of(ws.personal).org == "github.com/TheodoreAD"


# --------------------------------------------------------------------------------------------
# repository identity: which repository a clone is, whatever path it was cloned to


def add_remote(repo: Path, name: str, url: str) -> Path:
    subprocess.run(["git", "remote", "add", name, url], cwd=repo, check=True)
    return repo


def drop_remote(repo: Path, name: str = "origin") -> Path:
    subprocess.run(["git", "remote", "remove", name], cwd=repo, check=True)
    return repo


def clone(source: Path, where: Path) -> Path:
    subprocess.run(["git", "clone", "-q", str(source), str(where)], check=True)
    return where


@pytest.mark.parametrize(
    "url",
    [
        "git@github.com:acme-corp/billing.git",
        "https://github.com/acme-corp/billing",
        "ssh://git@github.com/acme-corp/billing.git",
        # A clone typed from memory. GitHub serves it, so it has to find the same folder.
        "https://github.com/Acme-Corp/Billing.git",
    ],
)
def test_every_spelling_of_one_hosted_repository_is_one_identity(url):
    identity = plans.remote_identity(plans.parse_remote(url))
    assert plans.identity_key(identity) == plans.identity_key("github.com/acme-corp/billing")


def test_an_identity_keeps_the_spelling_it_was_given():
    """Readability was the user's call: case is ignored when comparing, never erased on write."""
    remote = plans.parse_remote("git@github.com:TheodoreAD/agent-skills.git")
    assert plans.remote_identity(remote) == "github.com/TheodoreAD/agent-skills"


def test_a_file_identity_compares_exactly_because_a_path_is_case_sensitive():
    assert plans.identity_key("file:///home/me/Repo") != plans.identity_key("file:///home/me/repo")


def test_parallel_clones_of_one_repository_are_one_identity(ws):
    """The bug this exists for: clones in per-purpose wrapper directories each got their own folder."""
    set_remote(ws.personal, "git@github.com:acme-corp/billing.git")
    commit(ws.personal, "notes.md", "x\n")
    hotfix = clone(ws.personal, ws.projects / "github.com-acme" / "billing-hotfix" / "billing")
    set_remote(hotfix, "https://github.com/acme-corp/billing")

    assert plans.clone_identity(ws.personal).own == "github.com/acme-corp/billing"
    assert plans.identity_key(plans.clone_identity(hotfix).own) == "github.com/acme-corp/billing"


def test_a_worktree_is_the_identity_of_its_repository(ws):
    commit(ws.personal, "notes.md", "x\n")
    tree = worktree(ws.personal, "feat", ws.personal / ".claude" / "worktrees" / "wt")
    assert plans.clone_identity(tree) == plans.clone_identity(ws.personal)


def test_origin_wins_over_every_other_remote(ws):
    """A fork checked out with origin pointing at the fork keys to the fork, not to its upstream."""
    set_remote(ws.personal, "git@github.com:me/billing.git")
    add_remote(ws.personal, "upstream", "git@github.com:acme-corp/billing.git")
    assert plans.clone_identity(ws.personal).own == "github.com/me/billing"


def test_without_origin_a_single_hosted_remote_is_unambiguous(ws):
    drop_remote(ws.personal)
    add_remote(ws.personal, "upstream", "git@github.com:acme-corp/billing.git")
    assert plans.clone_identity(ws.personal).own == "github.com/acme-corp/billing"


def test_without_origin_several_hosted_remotes_leave_it_to_the_table(ws):
    """Picking one by its name would split the repository silently, so the clone does not answer."""
    drop_remote(ws.personal)
    add_remote(ws.personal, "fork", "git@github.com:me/billing.git")
    add_remote(ws.personal, "upstream", "git@github.com:acme-corp/billing.git")
    found = plans.clone_identity(ws.personal)
    assert found.own is None
    assert found.remotes == (("fork", "github.com/me/billing"), ("upstream", "github.com/acme-corp/billing"))


def test_a_repository_with_no_remote_is_named_by_its_first_commit_in_every_clone(ws):
    """A clone of a local clone has a local path as its origin, which names no host — so it falls to
    the first commit, which both copies share and which no move or rename changes."""
    drop_remote(ws.personal)
    first = commit(ws.personal, "notes.md", "x\n")
    commit(ws.personal, "more.md", "y\n")
    copy = clone(ws.personal, ws.projects / "github.com-personal" / "agent-skills-experiment")

    sha = subprocess.run(
        ["git", "log", "--format=%H", "--", first.name], cwd=ws.personal, capture_output=True, text=True, check=True
    ).stdout.strip()
    expected = f"local:{sha[:12]}"
    assert plans.clone_identity(ws.personal).own == expected
    assert plans.clone_identity(copy).own == expected


def test_a_repository_with_no_commits_and_no_remote_falls_back_to_its_path(ws):
    drop_remote(ws.personal)
    assert plans.clone_identity(ws.personal).own == ws.personal.resolve().as_uri()


def test_outside_a_repository_there_is_no_identity(tmp_path):
    assert plans.clone_identity(tmp_path) is None


# --------------------------------------------------------------------------------------------
# the link table: which store folder holds each repository's plans


def links_in(tmp_path: Path, entries: dict[str, str] | None = None):
    store = plans.Store(plans.SHAREABLE, tmp_path / "plans", "test")
    store.path.mkdir(parents=True, exist_ok=True)
    return plans.Links(store, dict(entries or {}))


def test_a_store_without_a_table_has_no_links(tmp_path):
    assert plans.read_links(links_in(tmp_path).store).entries == {}


def test_the_table_reads_back_what_was_written(tmp_path):
    links = links_in(tmp_path, {"github.com/acme-corp/billing": "github.com-acme/billing", "local:a1b2c3d4e5f6": "x/y"})
    plans.write_links(links)
    assert plans.read_links(links.store).entries == links.entries


def test_the_written_table_explains_itself_and_groups_aliases_by_folder(tmp_path):
    links = links_in(
        tmp_path,
        {
            "github.com/acme-corp/zeta": "github.com-acme/billing",
            "github.com/acme-corp/api": "github.com-acme/api",
            "github.com/acme-corp/billing": "github.com-acme/billing",
        },
    )
    text = plans.render_links(links)
    assert text.startswith("# Which folder in this store holds each repository's plans.")
    rows = [line for line in text.splitlines() if not line.startswith("#")]
    assert rows == [
        '"github.com/acme-corp/api" = "github.com-acme/api"',
        '"github.com/acme-corp/billing" = "github.com-acme/billing"',
        '"github.com/acme-corp/zeta" = "github.com-acme/billing"',
    ]


def test_lookup_ignores_letter_case_and_says_when_it_did(tmp_path):
    links = links_in(tmp_path, {"github.com/TheodoreAD/agent-skills": "github.com-personal/agent-skills"})
    assert links.lookup("github.com/TheodoreAD/agent-skills").exact
    match = links.lookup("github.com/theodoread/agent-skills")
    assert (match.identity, match.directory, match.exact) == (
        "github.com/TheodoreAD/agent-skills",
        "github.com-personal/agent-skills",
        False,
    )
    assert links.lookup("github.com/someone-else/agent-skills") is None


def test_two_spellings_with_two_folders_stop_rather_than_pick(tmp_path):
    links = links_in(tmp_path, {"github.com/Acme/api": "a/api", "github.com/acme/api": "b/api"})
    with pytest.raises(plans.PlanError, match="two homes"):
        links.lookup("github.com/ACME/api")
    assert links.case_clashes() == [["github.com/Acme/api", "github.com/acme/api"]]


def test_a_folder_may_carry_aliases_but_a_name_never_names_two_folders(tmp_path):
    links = links_in(tmp_path, {"github.com/acme-corp/billing": "github.com-acme/billing"})
    aliased = links.linked("github.com/acme-corp/billing-service", "github.com-acme/billing")
    assert aliased.identities_of("github.com-acme/billing") == [
        "github.com/acme-corp/billing",
        "github.com/acme-corp/billing-service",
    ]
    assert aliased.linked("github.com/ACME-CORP/billing", "github.com-acme/billing") is aliased
    with pytest.raises(plans.PlanError, match="already has a plans folder"):
        aliased.linked("github.com/acme-corp/billing", "github.com-acme/billing-hotfix/billing")


@pytest.mark.parametrize("folder", ["", "/abs/path", "../outside", "a/../b", "a//b", r"a\b", "_unscoped/x"])
def test_a_link_must_name_a_plain_folder_inside_the_store(tmp_path, folder):
    """One hand-edited line must not send a repository's plans out of the store, or into its own areas."""
    with pytest.raises(plans.PlanError):
        links_in(tmp_path).linked("github.com/acme-corp/billing", folder)
    (tmp_path / "plans" / plans.LINKS_FILE).write_text(
        f'"github.com/acme-corp/billing" = {json.dumps(folder)}\n', encoding="utf-8"
    )
    with pytest.raises(plans.PlanError, match=r"repos\.toml"):
        plans.read_links(links_in(tmp_path).store)


@pytest.mark.parametrize("body", ["not toml at all = = =\n", '"github.com/acme-corp/billing" = 3\n'])
def test_a_broken_table_is_refused_with_its_path_named(tmp_path, body):
    (tmp_path / "plans").mkdir()
    (tmp_path / "plans" / plans.LINKS_FILE).write_text(body, encoding="utf-8")
    with pytest.raises(plans.PlanError, match=r"repos\.toml"):
        plans.read_links(links_in(tmp_path).store)


# --------------------------------------------------------------------------------------------
# routing through the link table
#
# Both repos route to the store, split by tier: the personal root is shareable, the client root
# private. Unlinked, every route is the clone path, exactly as before the table existed — which is
# what the rest of this file already pins; these tests are for what a link changes.

STORE_ROUTED = 'default = "store"\npublic_roots = ["github.com-personal"]\n'


def link(ws: Workspace, store: Path, identity: str, folder: str) -> None:
    target = next(s for s in plans.load_config().stores() if s.path.expanduser() == store)
    plans.write_links(plans.read_links(target).linked(identity, folder))


def test_a_parallel_clone_writes_into_the_folder_its_repository_is_linked_to(ws, capsys):
    """The request this exists for, end to end: the first write links the folder, and a second clone
    elsewhere — typed with different capitalisation, over https — reads and writes the same one."""
    write_config(ws, STORE_ROUTED)
    set_remote(ws.personal, "git@github.com:TheodoreAD/agent-skills.git")
    commit(ws.personal, "notes.md", "x\n")
    assert plans.main(["new", "first", "--path", str(ws.personal)]) == 0
    capsys.readouterr()

    second = clone(ws.personal, ws.projects / "github.com-personal" / "agent-skills-review" / "agent-skills")
    set_remote(second, "https://github.com/theodoread/agent-skills")
    routing = route(second)
    assert routing.store_dir == ws.store / "github.com-personal" / "agent-skills"
    assert routing.linked
    assert "ignoring letter case" in routing.note

    assert plans.main(["new", "second", "--path", str(second)]) == 0
    assert len(list((ws.store / "github.com-personal" / "agent-skills").glob("*.md"))) == 2


def test_a_linked_folder_is_listed_even_where_no_clone_sits_at_its_path(ws, capsys):
    write_config(ws, STORE_ROUTED)
    plan(ws.store / "github.com-personal" / "moved-away", "2026-09-01-orphaned.md", "status: idea")
    link(ws, ws.store, "github.com/theodoread/moved-away", "github.com-personal/moved-away")
    assert plans.main(["list", "--scope", "family", "--path", str(ws.personal)]) == 0
    assert "2026-09-01-orphaned.md" in capsys.readouterr().out


def test_the_family_listing_names_a_repo_held_plan_once_however_many_clones_hold_it(ws, capsys):
    """Two clones of a repo that keeps its own plans hold the same committed files; the listing
    used to show each of them once per checkout."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    set_remote(ws.personal, "git@github.com:TheodoreAD/agent-skills.git")
    plan(ws.personal / "plans", "2026-09-01-shared.md", "status: idea\nupdated: 2026-09-01")
    subprocess.run(["git", "add", "-A"], cwd=ws.personal, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "plan"], cwd=ws.personal, check=True)
    wrapper = clone(ws.personal, ws.projects / "github.com-personal" / "review" / "agent-skills")
    set_remote(wrapper, "https://github.com/theodoread/agent-skills")
    # Pulled further in the wrapper: its copy is newer, and one plan exists only there.
    plan(wrapper / "plans", "2026-09-01-shared.md", "status: in-progress\nupdated: 2026-09-05")
    plan(wrapper / "plans", "2026-09-02-only-here.md", "status: idea\nupdated: 2026-09-02")

    assert plans.main(["list", "--scope", "family", "--json", "--path", str(ws.personal)]) == 0
    rows = [row for row in json.loads(capsys.readouterr().out) if row["where"] == "repo"]
    assert sorted(Path(row["path"]).name for row in rows) == ["2026-09-01-shared.md", "2026-09-02-only-here.md"]
    shared = next(row for row in rows if row["path"].endswith("shared.md"))
    assert shared["status"] == "in-progress"
    assert {row["repo"] for row in rows} == {"github.com-personal/agent-skills"}  # the main checkout names it


def test_the_family_listing_keeps_two_repositories_apart_even_with_one_plan_name(ws, capsys):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    other = make_repo(ws.projects / "github.com-personal" / "other")
    for repo in (ws.personal, other):
        plan(repo / "plans", "2026-09-01-same-name.md", "status: idea\nupdated: 2026-09-01")
    assert plans.main(["list", "--scope", "family", "--json", "--path", str(ws.personal)]) == 0
    rows = [row for row in json.loads(capsys.readouterr().out) if row["where"] == "repo"]
    assert len(rows) == 2


def test_several_remotes_and_no_origin_stop_with_the_choices_spelled_out(ws, capsys):
    write_config(ws, STORE_ROUTED)
    drop_remote(ws.personal)
    add_remote(ws.personal, "fork", "git@github.com:me/agent-skills.git")
    add_remote(ws.personal, "upstream", "git@github.com:TheodoreAD/agent-skills.git")

    assert plans.main(["new", "undecided", "--path", str(ws.personal)]) == plans.NEEDS_DECISION
    err = capsys.readouterr().err
    assert "can't tell which repository this clone belongs to" in err
    assert "plans.py link --remote fork" in err
    assert "plans.py link --remote upstream" in err
    assert "Nothing was written" in err
    # The generic routing choices answer a different question, and would read as the way out.
    assert "repo | store | both" not in err
    assert not list(ws.store.rglob("*-undecided.md"))


def test_several_remotes_resolve_through_the_one_that_is_linked(ws):
    write_config(ws, STORE_ROUTED)
    drop_remote(ws.personal)
    add_remote(ws.personal, "fork", "git@github.com:me/agent-skills.git")
    add_remote(ws.personal, "upstream", "git@github.com:TheodoreAD/agent-skills.git")
    link(ws, ws.store, "github.com/TheodoreAD/agent-skills", "github.com-personal/agent-skills")
    routing = route(ws.personal)
    assert (routing.identity, routing.refusal) == ("github.com/TheodoreAD/agent-skills", "")


def test_a_shareable_link_refuses_a_write_from_a_private_clone_but_still_reads(ws, capsys):
    """The direction that could publish: a private clone writing into the store with a remote."""
    write_config(ws, STORE_ROUTED)
    set_remote(ws.client, "git@github.com:someone/lib.git")
    link(ws, ws.store, "github.com/someone/lib", "github.com-personal/lib")
    plan(ws.store / "github.com-personal" / "lib", "2026-09-01-existing.md", "status: idea")

    assert plans.main(["new", "leaky", "--path", str(ws.client)]) == plans.NEEDS_DECISION
    err = capsys.readouterr().err
    assert "refused, because this plan could be published" in err
    assert "SHAREABLE" in err
    assert "plans.py link --move-to private" in err
    assert not list(ws.store.rglob("*-leaky.md"))

    assert plans.main(["list", "--scope", "repo", "--path", str(ws.client)]) == 0
    assert "2026-09-01-existing.md" in capsys.readouterr().out


def test_declaring_a_private_clone_shareable_is_the_way_out_the_refusal_names(ws, capsys):
    """The refusal's second choice, taken literally: the command it prints, then the write it stopped."""
    write_config(ws, STORE_ROUTED)
    set_remote(ws.client, "git@github.com:someone/lib.git")
    link(ws, ws.store, "github.com/someone/lib", "github.com-personal/lib")
    assert plans.main(["new", "blocked", "--path", str(ws.client)]) == plans.NEEDS_DECISION
    offered = next(line for line in capsys.readouterr().err.splitlines() if "config set tiers." in line)
    command = offered.split("plans.py ", 1)[1].split("#", 1)[0].split()

    assert plans.main([*command, "--path", str(ws.client)]) == 0
    assert plans.main(["new", "declared", "--path", str(ws.client)]) == 0
    assert list((ws.store / "github.com-personal" / "lib").glob("*-declared.md"))
    capsys.readouterr()
    assert plans.main(["where", "--path", str(ws.client)]) == 0
    assert "(declared in [tiers]" in capsys.readouterr().out


def test_a_declared_tier_overrides_the_root_and_the_longest_prefix_wins(ws):
    write_config(
        ws,
        STORE_ROUTED
        + '[tiers]\n"github.com-personal" = "sensitive"\n"github.com-personal/agent-skills" = "shareable"\n',
    )
    other = make_repo(ws.projects / "github.com-personal" / "other")
    assert route(other).store_dir == ws.sensitive / "github.com-personal" / "other"
    assert route(ws.personal).store_dir == ws.store / "github.com-personal" / "agent-skills"


def test_a_misspelt_tier_is_refused_rather_than_falling_back_to_the_root(ws, capsys):
    write_config(ws, STORE_ROUTED)
    misspelt = ["config", "set", "tiers.github.com-personal/agent-skills", "public"]
    assert plans.main([*misspelt, "--path", str(ws.personal)]) == 1
    assert "a tier is" in capsys.readouterr().err
    assert plans.load_config().tiers == {}


def test_an_unlinked_private_clone_declared_shareable_is_asked_for_a_publishable_folder(ws, capsys):
    """Named by its clone path, its folder would put a private root's name into the pushed store."""
    write_config(ws, STORE_ROUTED + '[tiers]\n"client.com-bitbucket/team/api" = "shareable"\n')
    set_remote(ws.client, "git@github.com:someone/api.git")
    assert plans.main(["new", "unnamed", "--path", str(ws.client)]) == plans.NEEDS_DECISION
    err = capsys.readouterr().err
    assert "client.com-bitbucket, is a private root" in err
    assert "plans.py link --new github.com-personal/api" in err
    assert not list(ws.store.rglob("*-unnamed.md"))

    assert plans.main(["link", "--new", "client.com-bitbucket/api", "--path", str(ws.client)]) == 1
    assert plans.main(["link", "--new", "github.com-personal/api", "--path", str(ws.client)]) == 0
    assert plans.main(["new", "named", "--path", str(ws.client)]) == 0
    assert list((ws.store / "github.com-personal" / "api").glob("*-named.md"))


def test_doctor_does_not_call_a_declared_folder_misfiled(ws, capsys):
    write_config(ws, STORE_ROUTED + '[tiers]\n"client.com-bitbucket/team/api" = "shareable"\n')
    plan(ws.store / "client.com-bitbucket" / "team" / "api", "2026-09-01-p.md", "status: idea")
    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "is a sensitive root" not in capsys.readouterr().out


def test_a_private_link_wins_over_a_shareable_clone_path_and_says_so(ws, capsys):
    """The safe direction is silent in the verdict but visible on `where`."""
    write_config(ws, STORE_ROUTED)
    set_remote(ws.personal, "git@client.example:team/api.git")
    link(ws, ws.sensitive, "client.example/team/api", "client.com-bitbucket/team/api")
    routing = route(ws.personal)
    assert routing.store_dir == ws.sensitive / "client.com-bitbucket" / "team" / "api"
    assert plans.main(["where", "--path", str(ws.personal)]) == 0
    assert "this clone's own folder would have chosen shareable" in capsys.readouterr().out


def test_a_first_push_is_asked_about_rather_than_given_a_new_folder(ws, capsys):
    write_config(ws, STORE_ROUTED)
    drop_remote(ws.personal)
    commit(ws.personal, "notes.md", "x\n")
    local = plans.clone_identity(ws.personal).own
    link(ws, ws.store, local, "github.com-personal/agent-skills")
    add_remote(ws.personal, "origin", "git@github.com:TheodoreAD/agent-skills.git")

    assert plans.main(["new", "after-push", "--path", str(ws.personal)]) == plans.NEEDS_DECISION
    err = capsys.readouterr().err
    assert "already has plans under another name" in err
    assert f"known before: {local}" in err
    assert "plans.py link --to github.com-personal/agent-skills" in err


def test_a_folder_already_linked_to_another_name_is_asked_about(ws, capsys):
    write_config(ws, STORE_ROUTED)
    set_remote(ws.personal, "git@github.com:TheodoreAD/agent-skills-renamed.git")
    link(ws, ws.store, "github.com/TheodoreAD/agent-skills", "github.com-personal/agent-skills")
    assert plans.main(["new", "renamed", "--path", str(ws.personal)]) == plans.NEEDS_DECISION
    assert "already belongs to another repository name" in capsys.readouterr().err


def test_a_repository_listed_in_both_stores_stops_every_store_write(ws, capsys):
    write_config(ws, STORE_ROUTED)
    set_remote(ws.personal, "git@github.com:TheodoreAD/agent-skills.git")
    link(ws, ws.store, "github.com/TheodoreAD/agent-skills", "github.com-personal/agent-skills")
    link(ws, ws.sensitive, "github.com/TheodoreAD/agent-skills", "github.com-personal/agent-skills")
    assert plans.main(["new", "twice", "--path", str(ws.personal)]) == plans.NEEDS_DECISION
    assert "listed in more than one store" in capsys.readouterr().err


def test_the_first_store_write_commits_its_link_in_the_store(ws, capsys):
    write_config(ws, STORE_ROUTED)
    plans.main(["install", "--quiet", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.store, check=True)
    set_remote(ws.personal, "git@github.com:TheodoreAD/agent-skills.git")
    capsys.readouterr()
    assert plans.main(["new", "committed", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "(committed in" in out
    # The receipt session-harvest's `filed` attributes a store commit by, on a line of its own.
    assert re.search(r"^committed: [0-9a-f]{12}  links: ", out, re.MULTILINE)
    log = subprocess.run(["git", "log", "--format=%s"], cwd=ws.store, capture_output=True, text=True, check=True)
    assert "links: github.com/TheodoreAD/agent-skills -> github.com-personal/agent-skills" in log.stdout


def git_stores(ws: Workspace) -> None:
    """Both stores as git repositories with an identity, so link changes are really committed."""
    plans.main(["install", "--quiet", "--path", str(ws.personal)])
    for store in (ws.store, ws.sensitive):
        for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
            subprocess.run(["git", "config", key, value], cwd=store, check=True)


def test_link_shows_the_identity_and_whether_the_folder_is_recorded_yet(ws, capsys):
    write_config(ws, STORE_ROUTED)
    set_remote(ws.personal, "git@github.com:TheodoreAD/agent-skills.git")
    assert plans.main(["link", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "identity: github.com/TheodoreAD/agent-skills" in out
    assert "not linked yet; the first store write links it" in out


def test_link_remote_answers_the_no_origin_question_once_for_every_later_write(ws, capsys):
    write_config(ws, STORE_ROUTED)
    drop_remote(ws.personal)
    add_remote(ws.personal, "fork", "git@github.com:me/agent-skills.git")
    add_remote(ws.personal, "upstream", "git@github.com:TheodoreAD/agent-skills.git")
    assert plans.main(["link", "--remote", "upstream", "--path", str(ws.personal)]) == 0
    assert plans.main(["new", "decided", "--path", str(ws.personal)]) == 0
    assert list((ws.store / "github.com-personal" / "agent-skills").glob("*-decided.md"))


def test_link_to_keeps_the_plans_of_a_repository_pushed_for_the_first_time(ws, capsys):
    write_config(ws, STORE_ROUTED)
    drop_remote(ws.personal)
    commit(ws.personal, "notes.md", "x\n")
    local = plans.clone_identity(ws.personal).own
    link(ws, ws.store, local, "github.com-personal/agent-skills")
    add_remote(ws.personal, "origin", "git@github.com:TheodoreAD/agent-skills.git")

    target = "github.com-personal/agent-skills"
    assert plans.main(["link", "--to", target, "--path", str(ws.personal)]) == 0
    assert f"aliases: {local}" in capsys.readouterr().out
    assert plans.main(["new", "after-push", "--path", str(ws.personal)]) == 0
    entries = plans.read_links(plans.load_config().store).entries
    assert entries == {local: target, "github.com/TheodoreAD/agent-skills": target}


def test_link_new_gives_a_different_repository_its_own_folder(ws, capsys):
    write_config(ws, STORE_ROUTED)
    set_remote(ws.personal, "git@github.com:someone-else/agent-skills.git")
    link(ws, ws.store, "github.com/TheodoreAD/agent-skills", "github.com-personal/agent-skills")
    (ws.store / "github.com-personal" / "agent-skills").mkdir(parents=True)

    assert plans.main(["link", "--new", "--path", str(ws.personal)]) == 1
    assert "link --new github.com-personal/agent-skills-2" in capsys.readouterr().err
    folder = "github.com-personal/agent-skills-fork"
    assert plans.main(["link", "--new", folder, "--path", str(ws.personal)]) == 0
    assert plans.main(["new", "separate", "--path", str(ws.personal)]) == 0
    assert list((ws.store / folder).glob("*-separate.md"))


def test_link_to_refuses_a_shareable_folder_from_a_private_clone(ws, capsys):
    write_config(ws, STORE_ROUTED)
    set_remote(ws.client, "git@github.com:someone/lib.git")
    (ws.store / "github.com-personal" / "lib").mkdir(parents=True)
    assert plans.main(["link", "--to", "github.com-personal/lib", "--path", str(ws.client)]) == 1
    assert "refused" in capsys.readouterr().err
    assert plans.read_links(plans.load_config().store).entries == {}


def test_link_move_to_private_carries_the_plans_and_unblocks_the_private_clone(ws, capsys):
    write_config(ws, STORE_ROUTED)
    git_stores(ws)
    set_remote(ws.client, "git@github.com:someone/lib.git")
    folder = "github.com-personal/lib"
    existing = plan(ws.store / folder, "2026-09-01-existing.md", "status: idea")
    subprocess.run(["git", "add", "-A"], cwd=ws.store, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "seed"], cwd=ws.store, check=True)
    link(ws, ws.store, "github.com/someone/lib", folder)
    capsys.readouterr()

    assert plans.main(["link", "--move-to", "private", "--path", str(ws.client)]) == 0
    out = capsys.readouterr().out
    assert "moved:   github.com-personal/lib (1 file(s)) from the shareable store to the private store" in out
    assert not existing.exists()
    assert (ws.sensitive / folder / existing.name).is_file()
    assert plans.read_links(plans.load_config().store).entries == {}
    assert plans.read_links(plans.load_config().sensitive_store).entries == {"github.com/someone/lib": folder}
    shared = subprocess.run(["git", "status", "--porcelain"], cwd=ws.store, capture_output=True, text=True, check=True)
    assert shared.stdout == ""  # the removal and the table are both committed

    assert plans.main(["new", "now-private", "--path", str(ws.client)]) == 0
    assert list((ws.sensitive / folder).glob("*-now-private.md"))


# --------------------------------------------------------------------------------------------
# moving a store onto links, and repairing it: `links fix`, `merge`, `claim`


def seeded(ws: Workspace, folder: str, *repos: str, first: int = 1) -> list[Path]:
    """Plans in a shareable-store folder, one per `repo:` value given ('' writes none), committed."""
    made = []
    for n, repo in enumerate(repos, start=first):
        front = f"status: idea\nupdated: 2026-09-0{n}" + (f"\nrepo: {repo}" if repo else "")
        made.append(plan(ws.store / folder, f"2026-09-0{n}-p{n}.md", front))
    subprocess.run(["git", "add", "-A"], cwd=ws.store, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "seed"], cwd=ws.store, check=True)
    return made


def test_links_fix_is_a_dry_run_until_told_otherwise(ws, capsys):
    write_config(ws, STORE_ROUTED)
    git_stores(ws)
    folder = "github.com-personal/tool"
    seeded(ws, folder, "git@github.com:TheodoreAD/tool.git", "https://github.com/TheodoreAD/tool")
    capsys.readouterr()

    assert plans.main(["links", "fix", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert f"link github.com/TheodoreAD/tool -> {folder}" in out
    assert "rewrite repo: in 2 plan(s)" in out
    assert "dry run: nothing was changed" in out
    assert not (ws.store / plans.LINKS_FILE).exists()


def test_links_fix_yes_links_rewrites_commits_and_then_has_nothing_to_do(ws, capsys):
    write_config(ws, STORE_ROUTED)
    git_stores(ws)
    folder = "github.com-personal/tool"
    made = seeded(ws, folder, "git@github.com:TheodoreAD/tool.git", "")

    assert plans.main(["links", "fix", "--yes", "--path", str(ws.personal)]) == 0
    assert plans.read_links(plans.load_config().store).entries == {"github.com/TheodoreAD/tool": folder}
    # A raw URL and a missing field both end up as the identity.
    assert {plans.parse_frontmatter(p.read_text(encoding="utf-8"))["repo"] for p in made} == {
        "github.com/TheodoreAD/tool"
    }
    status = subprocess.run(["git", "status", "--porcelain"], cwd=ws.store, capture_output=True, text=True, check=True)
    assert status.stdout == ""
    capsys.readouterr()
    assert plans.main(["links", "fix", "--path", str(ws.personal)]) == 0
    assert "nothing to do" in capsys.readouterr().out


def test_links_fix_turns_a_path_repo_value_into_the_first_commit(ws):
    """The old fallback for a clone with no remote wrote its path into `repo:`."""
    write_config(ws, STORE_ROUTED)
    git_stores(ws)
    drop_remote(ws.personal)
    commit(ws.personal, "notes.md", "x\n")
    folder = "github.com-personal/agent-skills"
    seeded(ws, folder, folder)
    assert plans.main(["links", "fix", "--yes", "--path", str(ws.personal)]) == 0
    local = plans.clone_identity(ws.personal).own
    assert plans.read_links(plans.load_config().store).entries == {local: folder}


def test_links_fix_asks_before_merging_two_folders_of_one_repository(ws, capsys):
    """Today's bug as data: parallel clones wrote two folders. The main one is linked, the other is
    a decision with the merge spelled out — never merged on --yes."""
    write_config(ws, STORE_ROUTED)
    git_stores(ws)
    seeded(ws, "github.com-personal/billing", "git@github.com:acme/billing.git")
    seeded(ws, "github.com-personal/billing-hotfix/billing", "git@github.com:acme/billing.git", first=2)
    capsys.readouterr()
    assert plans.main(["links", "fix", "--yes", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "plans.py links merge github.com-personal/billing-hotfix/billing --into github.com-personal/billing" in out
    assert (ws.store / "github.com-personal" / "billing-hotfix" / "billing").is_dir()

    merged = ["links", "merge", "github.com-personal/billing-hotfix/billing", "--into", "github.com-personal/billing"]
    assert plans.main([*merged, "--path", str(ws.personal)]) == 0
    assert len(list((ws.store / "github.com-personal" / "billing").glob("*.md"))) == 2
    assert not (ws.store / "github.com-personal" / "billing-hotfix" / "billing").exists()
    status = subprocess.run(["git", "status", "--porcelain"], cwd=ws.store, capture_output=True, text=True, check=True)
    assert status.stdout == ""


def test_links_merge_refuses_two_plans_with_one_name(ws, capsys):
    write_config(ws, STORE_ROUTED)
    git_stores(ws)
    seeded(ws, "github.com-personal/a", "git@github.com:acme/x.git")
    seeded(ws, "github.com-personal/b", "git@github.com:acme/x.git")
    merged = ["links", "merge", "github.com-personal/b", "--into", "github.com-personal/a"]
    assert plans.main([*merged, "--path", str(ws.personal)]) == 1
    assert "a merge of content, not a move" in capsys.readouterr().err
    assert (ws.store / "github.com-personal" / "b" / "2026-09-01-p1.md").is_file()


def test_an_orphan_folder_is_claimed_rather_than_guessed(ws, capsys):
    write_config(ws, STORE_ROUTED)
    git_stores(ws)
    seeded(ws, "github.com-personal/gone", "")
    capsys.readouterr()
    assert plans.main(["links", "fix", "--path", str(ws.personal)]) == 0
    assert "plans.py links claim github.com-personal/gone <identity>" in capsys.readouterr().out
    claimed = ["links", "claim", "github.com-personal/gone", "https://github.com/TheodoreAD/gone.git"]
    assert plans.main([*claimed, "--path", str(ws.personal)]) == 0
    entries = plans.read_links(plans.load_config().store).entries
    assert entries == {"github.com/TheodoreAD/gone": "github.com-personal/gone"}


def test_links_fix_puts_a_private_root_in_the_shareable_store_before_everything(ws, capsys):
    write_config(ws, STORE_ROUTED)
    git_stores(ws)
    seeded(ws, "client.com-bitbucket/team/api", "git@example.com:x/api.git")
    capsys.readouterr()
    assert plans.main(["links", "fix", "--yes", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "before anything else" in out
    assert "is in the SHAREABLE store, but client.com-bitbucket is a private root" in out
    assert plans.read_links(plans.load_config().store).entries == {}


def test_links_fix_refuses_a_store_another_session_is_writing_in(ws, capsys):
    write_config(ws, STORE_ROUTED)
    git_stores(ws)
    seeded(ws, "github.com-personal/tool", "git@github.com:TheodoreAD/tool.git")
    busy = ws.store / "github.com-personal" / "tool" / "2026-09-09-busy.md"
    busy.write_text("---\nstatus: idea\n---\n", encoding="utf-8")
    assert plans.main(["links", "fix", "--yes", "--path", str(ws.personal)]) == 1
    assert "has uncommitted changes" in capsys.readouterr().err
    assert not (ws.store / plans.LINKS_FILE).exists()


def test_empty_folders_are_listed_and_removed_only_when_asked(ws, capsys):
    write_config(ws, STORE_ROUTED)
    git_stores(ws)
    seeded(ws, "github.com-personal/tool", "git@github.com:TheodoreAD/tool.git")  # commits the store's README
    (ws.store / "github.com-personal" / "absorbed").mkdir(parents=True)
    capsys.readouterr()
    assert plans.main(["links", "fix", "--yes", "--path", str(ws.personal)]) == 0
    assert "github.com-personal" in capsys.readouterr().out
    assert (ws.store / "github.com-personal" / "absorbed").is_dir()
    assert plans.main(["links", "fix", "--yes", "--prune-empty", "--path", str(ws.personal)]) == 0
    assert not (ws.store / "github.com-personal" / "absorbed").exists()
    assert (ws.store / "github.com-personal" / "tool").is_dir()


def test_doctor_summarises_what_links_fix_would_do(ws, capsys):
    write_config(ws, STORE_ROUTED)
    seeded_dir = ws.store / "github.com-personal" / "tool"
    plan(seeded_dir, "2026-09-01-p.md", "status: idea\nupdated: 2026-09-01\nrepo: git@github.com:TheodoreAD/tool.git")
    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "1 folder(s) to link and 1 repo: value(s) to rewrite" in capsys.readouterr().out


# --------------------------------------------------------------------------------------------
# the messages are the documented interface, so they are tested like one


def _sample_messages() -> list[str]:
    store = plans.Store(plans.SHAREABLE, Path("/home/me/plans"), "test")
    links = plans.Links(store, {"github.com/acme/x": "github.com-acme/x"})
    match = plans.LinkMatch("github.com/acme/x", "github.com-acme/x", True)
    clone = plans.CloneIdentity(
        Path("/home/me/projects/github.com-acme/x"),
        None,
        (("fork", "github.com/me/x"), ("upstream", "github.com/acme/x")),
        "local:a1b2c3d4e5f6",
    )
    return [
        plans._which_remote_message(clone),
        plans._remotes_disagree_message(clone, [(links, match), (links, match)]),
        plans._listed_twice_message("github.com/acme/x", [(links, match), (links, match)]),
        plans._known_before_message(clone, "github.com/acme/x", links, match),
        plans._folder_taken_message(clone, "github.com/acme/x-renamed", links, "github.com-acme/x"),
        plans._shareable_refusal_message(clone, "client.com-bitbucket/team/x", links, match),
        # A stand-in rather than load_config(), which would read the real machine's config here.
        plans._private_name_message(
            SimpleNamespace(public_root_names=lambda: ("github.com-personal",)), clone, "client.com-bitbucket/team/x"
        ),
    ]


def test_every_command_a_message_names_is_one_the_parser_accepts():
    """A message naming a flag that does not exist sends its reader into an error at the exact moment
    they were promised a way out — this corpus has shipped that once already."""
    parser = plans.build_parser()
    checked = 0
    for message in _sample_messages():
        assert "Nothing was written" in message
        for line in message.splitlines():
            if "plans.py " not in line:
                continue
            command = line.split("plans.py ", 1)[1].split("#", 1)[0]
            try:
                parser.parse_args(shlex.split(command))
            except SystemExit:
                pytest.fail(f"a message names a command the parser refuses: plans.py {command.strip()}")
            checked += 1
    assert checked >= 8


def test_every_section_a_message_points_at_exists():
    doc = (SCRIPT.parent.parent / "references" / "store-links.md").read_text(encoding="utf-8")
    anchors = {
        re.sub(r"[^a-z0-9 -]", "", line.lstrip("# ").strip().lower()).replace(" ", "-")
        for line in doc.splitlines()
        if line.startswith("## ")
    }
    cited = {m for message in _sample_messages() for m in re.findall(r"store-links\.md#([a-z0-9-]+)", message)}
    assert cited, "messages stopped citing the background doc"
    assert cited <= anchors, f"missing sections: {cited - anchors}"


def test_a_local_attachment_follows_the_link_not_the_clone_path(ws):
    write_config(ws, STORE_ROUTED)
    set_remote(ws.personal, "git@github.com:TheodoreAD/agent-skills.git")
    link(ws, ws.store, "github.com/TheodoreAD/agent-skills", "github.com-personal/agent-skills")
    second = clone(ws.personal, ws.projects / "github.com-personal" / "wrapper" / "agent-skills")
    set_remote(second, "git@github.com:TheodoreAD/agent-skills.git")
    routing = route(second)
    placed = plans.Config.attachments_dir(routing.store, routing.folder, "2026-09-01-x")
    assert placed == ws.store / plans.ATTACHMENTS_DIR / "github.com-personal" / "agent-skills" / "2026-09-01-x"


def test_an_orgs_entry_beats_the_roots_entry_the_clone_happens_to_sit_under(ws):
    """The mistake this table exists for: one repo from somebody else's organisation filed under a
    root routed `repo`. The root is where it was cloned to; the remote is whose it is."""
    fork = make_repo(ws.projects / "github.com-personal" / "vendored-fork")
    set_remote(fork, "https://github.com/acme-corp/toolkit.git")
    write_config(
        ws,
        '[roots]\n"github.com-personal" = "repo"\n[orgs]\n"github.com/acme-corp" = "store"\n',
    )

    assert route(ws.personal).rule.write == "repo"
    routing = route(fork)
    assert routing.verdict == "ok"
    assert routing.rule.write == "store"
    assert routing.source == 'orgs entry "github.com/acme-corp"'


def test_a_repos_entry_still_beats_an_orgs_one(ws):
    set_remote(ws.personal, "https://github.com/acme-corp/agent-skills.git")
    write_config(
        ws,
        '[repos]\n"github.com-personal/agent-skills" = "repo"\n[orgs]\n"github.com/acme-corp" = "store"\n',
    )
    assert route(ws.personal).rule.write == "repo"


def test_a_bare_account_matches_the_same_owner_on_every_host(ws):
    """One entry covers github.com and an enterprise instance, which is the corporate case: the
    user's own repos sit beside the employer's on one host and are told apart by account."""
    cfg_body = 'own_accounts = ["TheodoreAD"]\n[roots]\n"github.com-personal" = "repo"\n'
    write_config(ws, cfg_body)
    for url in ("git@github.com:TheodoreAD/x.git", "https://github.acme.example/TheodoreAD/x.git"):
        set_remote(ws.personal, url)
        assert route(ws.personal).verdict == "ok"

    write_config(ws, 'own_accounts = ["github.com/TheodoreAD"]\n[roots]\n"github.com-personal" = "repo"\n')
    set_remote(ws.personal, "https://github.acme.example/TheodoreAD/x.git")
    assert route(ws.personal).verdict == "needs-decision", "a host-qualified entry pins that one host"


def test_a_repo_in_an_organisation_you_have_not_decided_about_is_refused_a_plans_directory(ws, capsys):
    write_config(ws, 'own_accounts = ["TheodoreAD"]\n[roots]\n"github.com-personal" = "repo"\n')
    set_remote(ws.personal, "https://github.com/acme-corp/toolkit.git")

    assert plans.main(["where", "--path", str(ws.personal)]) == plans.NEEDS_DECISION
    out = capsys.readouterr().out
    assert "github.com/acme-corp" in out
    assert "config set orgs.github.com/acme-corp store" in out
    # And the refusal lifts the moment the answer is recorded — for the organisation, not the repo.
    write_config(
        ws,
        'own_accounts = ["TheodoreAD"]\n[roots]\n"github.com-personal" = "repo"\n'
        '[orgs]\n"github.com/acme-corp" = "repo"\n',
    )
    assert plans.main(["where", "--path", str(ws.personal)]) == 0


def test_ownership_is_not_checked_at_all_until_own_accounts_is_set(ws):
    """With nothing to compare against every owner reads as foreign, so the check would fire on
    every repo on the machine at once — which is how a check gets configured away rather than
    answered. Silence here is the deliberate half of the design, not a gap."""
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    set_remote(ws.personal, "https://github.com/acme-corp/toolkit.git")
    assert route(ws.personal).verdict == "ok"


def test_a_repo_with_no_remote_is_never_called_somebody_elses(ws):
    subprocess.run(["git", "remote", "remove", "origin"], cwd=ws.personal, check=True)
    write_config(ws, 'own_accounts = ["TheodoreAD"]\n[roots]\n"github.com-personal" = "repo"\n')
    routing = route(ws.personal)
    assert routing.remote is None
    assert routing.verdict == "ok"


def test_a_work_device_sends_everything_to_the_store_except_your_own_accounts(ws):
    """Stated by the user 2026-09-07: on a corporate machine everything belongs to the org, which
    has its own tracker — so the store is the answer, and the carve-out is the user's own repos on
    the enterprise instance rather than a host or a directory."""
    write_config(ws, 'device = "work"\nown_accounts = ["TheodoreAD"]\n')

    set_remote(ws.personal, "https://github.acme.example/platform/api.git")
    employer = route(ws.personal)
    assert (employer.rule.write, employer.source) == ("store", plans.WORK_DEFAULT_SOURCE)

    set_remote(ws.personal, "https://github.acme.example/TheodoreAD/notes.git")
    mine = route(ws.personal)
    assert (mine.rule.write, mine.source) == ("repo", plans.WORK_OWN_SOURCE)


def test_a_contractor_device_still_asks_rather_than_picking_a_side(ws):
    """The work-device fallback is scoped to the machine where "everything belongs to the org" is
    true by construction. Everywhere else the documented behaviour stands: no rule means ask."""
    write_config(ws, 'own_accounts = ["TheodoreAD"]\n')
    assert route(ws.personal).verdict == "needs-decision"
    assert route(ws.personal).rule is None


def test_orgs_groups_the_machine_by_owner_and_names_the_undecided_ones(ws, capsys):
    fork = make_repo(ws.projects / "github.com-personal" / "vendored-fork")
    set_remote(fork, "https://github.com/acme-corp/toolkit.git")
    set_remote(ws.personal, "git@github.com:TheodoreAD/agent-skills.git")
    write_config(
        ws,
        'own_accounts = ["TheodoreAD"]\n[roots]\n"github.com-personal" = "repo"\n"client.com-bitbucket" = "store"\n',
    )

    assert plans.main(["orgs", "--path", str(ws.personal)]) == plans.NEEDS_DECISION
    out = capsys.readouterr().out
    assert "github.com/TheodoreAD" in out
    assert "yours" in out
    assert "github.com/acme-corp" in out
    assert "FOREIGN" in out
    assert "config set orgs.github.com/acme-corp store" in out
    # The client repo is foreign too and is NOT raised: it is already routed to the store, so
    # nothing would be committed into it and there is nothing to decide.
    assert "example.com/x is not one of your accounts, 1 repo(s)" not in out


def test_a_foreign_org_filed_under_a_shareable_root_is_reported_as_a_tier_problem(ws):
    """The routing is correct and the filing is not: its store plans would land in the half that
    may have a remote. Nothing else on the machine reports it."""
    fork = make_repo(ws.projects / "github.com-personal" / "vendored-fork")
    set_remote(fork, "https://github.com/acme-corp/toolkit.git")
    write_config(
        ws,
        'own_accounts = ["TheodoreAD"]\npublic_roots = ["github.com-personal"]\n'
        '[roots]\n"github.com-personal" = "repo"\n[orgs]\n"github.com/acme-corp" = "store"\n',
    )
    workspace = plans.Workspace(ws.personal)
    reported = plans.org_problems(workspace.config, workspace.known_orgs)
    about_acme = [problem for problem in reported if "acme" in problem]

    assert not any("decide it" in problem for problem in about_acme), "the org rule already decided the route"
    assert any("tier that may have a remote" in problem for problem in about_acme)


def test_a_git_repo_is_never_a_candidate_root(loose, ws):
    """`[roots]` keys are path prefixes, so an entry naming a depth-1 repo is never consulted. The
    tool used to propose exactly that entry and then report it as matching nothing."""
    assert plans.collection_roots(["loose-repo", "github.com-personal/agent-skills"]) == ["github.com-personal"]


def test_a_flat_projects_root_of_only_repos_warns_about_no_roots_at_all(tmp_path, monkeypatch, ws, capsys):
    """Asked for by the user 2026-09-07: `~/projects/<repo>` with nothing but repos in it is the
    more common layout in the wild, and there is no root in it to categorise. Listing each clone as
    an undecided root is one warning per repo on the machine — a problems list nobody reads, and
    `default` answers every one of them anyway."""
    flat = ws.home / "flat"
    for name in ("alpha", "beta", "gamma"):
        make_repo(flat / name)
    ws.config.parent.mkdir(parents=True, exist_ok=True)
    ws.config.write_text(
        f'projects_root = "{flat.as_posix()}"\nstore = "{ws.store.as_posix()}"\ndefault = "store"\n',
        encoding="utf-8",
    )

    assert plans.main(["doctor", "--path", str(flat / "alpha")]) == 0
    out = capsys.readouterr().out
    assert "no explicit rule" not in out
    assert "config set roots." not in out
    # Whatever else the fixture leaves unset, not one problem is about a repo in that tree.
    assert not [line for line in _problem_lines(out) if any(name in line for name in ("alpha", "beta", "gamma"))]


def test_a_root_holding_repos_is_still_listed_when_nobody_has_decided_about_it(ws, capsys):
    """The discipline the check exists for is unchanged: a collection reaching only `default` has
    never been answered for, and once every root carries a rule the list is exactly what appeared
    since."""
    write_config(ws, 'default = "store"\n')
    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "github.com-personal: no explicit rule (default)" in out
    assert "config set roots.github.com-personal" in out


def test_no_rule_and_no_default_is_the_design_rather_than_a_problem(ws, capsys):
    """`where` exits 3 and the agent asks — the documented contractor behaviour. Reporting it as a
    problem would put a permanent entry in the list for a machine working as intended."""
    write_config(ws, "")
    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "no explicit rule" not in capsys.readouterr().out


def test_a_config_key_arriving_already_quoted_is_unwrapped(ws):
    """The quotes are how the key is spelled inside the TOML file and how a shell line writes it, so
    a literal copy is the ordinary mistake — and it is silent: `"github.com/acme"` with the quotes
    kept is well-formed TOML that matches no organisation ever."""
    assert plans.split_config_key('orgs."github.com/acme-corp"') == ("orgs", "github.com/acme-corp")
    assert plans.split_config_key("orgs.github.com/acme-corp") == ("orgs", "github.com/acme-corp")

    write_config(ws, "")
    assert plans.main(["config", "set", 'orgs."github.com/acme-corp"', "store", "--path", str(ws.personal)]) == 0
    assert plans.load_config().orgs["github.com/acme-corp"].write == "store"


# --------------------------------------------------------------------------------------------
# the store's two tiers
#
# The store is two git repositories: a shareable one that may have a remote, and a sensitive one
# that may not. Both keep full history, which is the whole reason this is a split rather than a
# `.gitignore` — an excluded directory has no history, so `archive` would retrieve nothing for
# exactly the plans that have no other copy.


def tiered(extra: str = "") -> str:
    """A config with one public root and one client root, plus any top-level key under test.

    `extra` goes before `[roots]` rather than after: a key appended past a table header is parsed
    as an entry *inside* that table, which fails as a malformed route rather than as a bad value.
    """
    head = 'default = "store"\npublic_roots = ["github.com-personal"]\n'
    return f'{head}{extra}[roots]\n"github.com-personal" = "repo"\n'


TIERED = tiered()


def _old_style_plans(ws: Workspace) -> dict[str, Path]:
    """One plan per way an older version, another tool or a hand edit falls short of the standard."""
    (ws.personal / "plans").mkdir(exist_ok=True)
    folder = ws.store / "github.com-personal" / "agent-skills"
    folder.mkdir(parents=True, exist_ok=True)
    other = make_repo(ws.projects / "github.com-personal" / "other")
    (other / "plans").mkdir()
    plan = "---\nstatus: {status}\nupdated: 2026-01-02\n{extra}---\n\n# A plan\n\nCafé.\n"
    paths = {
        "bom-crlf": ws.personal / "plans" / "2026-01-01-bom.md",
        "cp1252": ws.personal / "plans" / "2026-01-01-cp1252.md",
        "status": ws.personal / "plans" / "2026-01-01-status.md",
        "unknown": ws.personal / "plans" / "2026-01-01-unknown.md",
        "store": folder / "2026-01-01-store.md",
        "elsewhere": other / "plans" / "2026-01-01-elsewhere.md",
    }
    paths["bom-crlf"].write_bytes(b"\xef\xbb\xbf" + plan.format(status="idea", extra="").replace("\n", "\r\n").encode())
    paths["cp1252"].write_bytes(plan.format(status="idea", extra="").encode("cp1252"))
    extra = "depend_on: x\ndiscipline: audio\n"
    paths["status"].write_text(plan.format(status="Planned", extra=extra), encoding="utf-8")
    paths["unknown"].write_text(plan.format(status="ready", extra=""), encoding="utf-8")
    extra = "repo: git@github.com:me/agent-skills.git\nsource_moment: 2026-01-02T03:04:05+02:00\n"
    paths["store"].write_text(plan.format(status="idea", extra=extra), encoding="utf-8")
    paths["elsewhere"].write_bytes(plan.format(status="idea", extra="").encode("cp1252"))
    return paths


def test_fix_reports_every_fault_and_writes_nothing_without_apply(ws, capsys, monkeypatch):
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    paths = _old_style_plans(ws)
    before = {name: path.read_bytes() for name, path in paths.items()}
    monkeypatch.chdir(ws.personal)
    capsys.readouterr()

    assert plans.main(["fix", "--scope", "family", "--diff", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    for expected in (
        "utf-8-bom, not UTF-8",
        "cp1252, not UTF-8",
        "CRLF",
        "`Planned` -> `planned`",
        "`ready` is not in the vocabulary",
        "`depend_on` reads as a misspelt `depends_on`",
        "-> `github.com/me/agent-skills`",
        "-> `2026-01-02T01:04:05Z`",
        "dry run",
    ):
        assert expected in out, expected
    assert "`discipline`" not in out, "a project's own key is no fault"
    assert {name: path.read_bytes() for name, path in paths.items()} == before, "a dry run writes nothing"


@pytest.mark.parametrize(
    ("key", "meant"),
    [
        *((key, None) for key in plans.KNOWN_FRONTMATTER_KEYS),
        *((key, None) for key in ("discipline", "priority", "owner", "title", "tags", "created", "scheduled", "date")),
        ("Status", "status"),
        ("depends-on", "depends_on"),
        ("depends", "depends_on"),
        ("update", "updated"),
        ("source-session", "source_session"),
    ],
)
def test_only_a_misspelt_known_key_is_a_fault(key: str, meant: str | None):
    assert plans.misspelt_key(key) == meant


def test_fix_apply_converts_what_it_may_and_commits_the_store(ws, capsys, monkeypatch):
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.store, check=True)
    paths = _old_style_plans(ws)
    elsewhere = paths["elsewhere"].read_bytes()
    monkeypatch.chdir(ws.personal)
    capsys.readouterr()

    assert plans.main(["fix", "--scope", "family", "--apply", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    for name in ("bom-crlf", "cp1252", "status", "store"):
        raw = paths[name].read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf"), name
        assert b"\r" not in raw, name
        assert "Café" in raw.decode("utf-8"), name
    assert plans.parse_frontmatter(paths["status"].read_text(encoding="utf-8"))["status"] == "planned"
    store = plans.parse_frontmatter(paths["store"].read_text(encoding="utf-8"))
    assert store["repo"] == "github.com/me/agent-skills"
    assert store["source_moment"] == "2026-01-02T01:04:05Z"
    unknown = plans.parse_frontmatter(paths["unknown"].read_text(encoding="utf-8"))
    assert unknown["status"] == "ready", "an unknown status is read, not guessed"
    assert paths["elsewhere"].read_bytes() == elsewhere, "another repo's working tree is never written"
    assert "1 plan(s) in another repo's working tree were left alone" in out
    log = subprocess.run(["git", "log", "-1", "--format=%s"], cwd=ws.store, capture_output=True, text=True, check=True)
    assert log.stdout.strip() == "plans: bring 1 plan(s) to the plan standard"

    capsys.readouterr()
    assert plans.main(["fix", "--path", str(ws.personal)]) == 0
    assert "convert" not in capsys.readouterr().out.split("plan(s) below")[0], "a second run finds only `read` faults"


def test_a_rehearsal_runs_fix_apply_on_a_copy_and_touches_nothing_real(ws, capfd, monkeypatch, tmp_path):
    """The way to try an upgrade without touching what you have: the command runs against clones."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.store, check=True)
    commit(ws.personal, "README.md", "x\n")
    paths = _old_style_plans(ws)
    subprocess.run(["git", "add", "-A"], cwd=ws.store, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "store"], cwd=ws.store, check=True)
    before = {name: path.read_bytes() for name, path in paths.items()}
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ws.store, capture_output=True, text=True, check=True)
    monkeypatch.chdir(ws.personal)
    monkeypatch.setattr(plans.tempfile, "tempdir", str(tmp_path))
    capfd.readouterr()

    assert plans.main(["rehearse", "--", "fix", "--scope", "family", "--apply"]) == 0
    out = capfd.readouterr().out
    assert "committed:" in out
    assert "plans: bring 1 plan(s) to the plan standard" in out
    assert {name: path.read_bytes() for name, path in paths.items()} == before
    after = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ws.store, capture_output=True, text=True, check=True)
    assert after.stdout == head.stdout, "the real store gains no commit"
    assert not list(tmp_path.glob("plan-conveyor-rehearsal-*")), "the copy is removed afterwards"


def test_doctor_counts_plans_below_the_standard(ws, capsys, monkeypatch):
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    _old_style_plans(ws)
    monkeypatch.chdir(ws.personal)
    capsys.readouterr()
    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "plan(s) below the plan standard" in capsys.readouterr().out


def _three_plans(ws: Workspace) -> None:
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    (ws.personal / "plans").mkdir()
    for name, status, title, body in (
        ("2026-01-01-sync-conflicts.md", "idea", "Settling a sync conflict", "[DEFERRED: merge drivers]"),
        ("2026-01-02-scan-merges.md", "in-progress", "The scan misses merges", "[DECISION: use --cc]"),
        ("2026-01-03-done-thing.md", "landed", "A landed one about merges", ""),
    ):
        text = f"---\nstatus: {status}\nupdated: 2026-01-04\n---\n\n# {title}\n\n{body}\n"
        (ws.personal / "plans" / name).write_text(text, encoding="utf-8")


def test_list_rows_and_json_carry_each_plans_title(ws, capsys, monkeypatch):
    """Every "what is this plan about?" cost a Read before titles were listed (2026-12-09)."""
    _three_plans(ws)
    monkeypatch.chdir(ws.personal)
    capsys.readouterr()
    assert plans.main(["list", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "The scan misses merges" in out
    assert "recorded decisions: 1" in out
    assert "open tags: 1 DEFERRED" in out, "DECISION records an answer and is not counted open"
    assert plans.main(["list", "--json", "--path", str(ws.personal)]) == 0
    titles = {row["title"] for row in json.loads(capsys.readouterr().out)}
    assert titles == {"Settling a sync conflict", "The scan misses merges"}


def test_search_finds_open_plans_containing_every_word(ws, capsys, monkeypatch):
    _three_plans(ws)
    monkeypatch.chdir(ws.personal)
    capsys.readouterr()
    assert plans.main(["search", "MERGES", "scan", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "2026-01-02-scan-merges.md" in out
    assert "done-thing" not in out, "landed plans need --all"
    assert "1 plan(s) match" in out
    assert plans.main(["search", "merges", "--all", "--json", "--path", str(ws.personal)]) == 0
    found = {Path(row["path"]).name for row in json.loads(capsys.readouterr().out)}
    assert found == {"2026-01-02-scan-merges.md", "2026-01-03-done-thing.md"}
    assert plans.main(["list", "--search", "conflict", "--json", "--path", str(ws.personal)]) == 0
    assert [Path(row["path"]).name for row in json.loads(capsys.readouterr().out)] == ["2026-01-01-sync-conflicts.md"]


def test_a_plan_is_named_by_a_unique_part_of_its_filename(ws, capsys, monkeypatch):
    _three_plans(ws)
    monkeypatch.chdir(ws.personal)
    assert plans.main(["set-status", "scan-merges", "planned", "--path", str(ws.personal)]) == 0
    assert plans.main(["set-status", "2026-01", "planned", "--path", str(ws.personal)]) != 0
    assert "matches 3 plans" in capsys.readouterr().err
    assert plans.main(["set-status", "sca", "planned", "--path", str(ws.personal)]) != 0, "too short to be a name"


def test_tags_reads_what_list_reads_takes_any_case_and_spans_the_family(ws, capsys, monkeypatch):
    _three_plans(ws)
    unscoped = ws.store / "_unscoped"
    unscoped.mkdir(parents=True)
    (unscoped / "2026-01-05-loose.md").write_text("---\nstatus: idea\n---\n\n[DEFERRED: later]\n", encoding="utf-8")
    monkeypatch.chdir(ws.personal)
    capsys.readouterr()
    assert plans.main(["tags", "--tag", "deferred", "--json", "--path", str(ws.personal)]) == 0
    repo_hits = json.loads(capsys.readouterr().out)
    assert plans.main(["list", "--tag", "deferred", "--json", "--path", str(ws.personal)]) == 0
    listed = {row["path"] for row in json.loads(capsys.readouterr().out)}
    assert {hit["path"] for hit in repo_hits} == listed
    assert plans.main(["tags", "--scope", "family", "--status", "in-progress", "--path", str(ws.personal)]) == 0
    assert "use --cc" in capsys.readouterr().out


def test_refs_finds_a_citation_in_another_repo_and_never_in_a_clients(ws, capsys, monkeypatch):
    """`refs` reported 0 for a plan cited three times from another repo's folder (2026-12-09), and
    retirement deletes on that answer. A client's plans stay out of every other session's view."""
    write_config(
        ws,
        'activities = ["public", "contractor"]\n'
        '[ownership]\n"github.com-personal" = "own"\n"client.com-bitbucket" = "shared"\n'
        '[activity]\n"github.com-personal" = "public"\n"client.com-bitbucket" = "contractor"\n'
        '[roots]\n"github.com-personal" = "repo"\n"client.com-bitbucket" = "repo"\n',
    )
    cited = "2026-01-01-cited.md"
    (ws.personal / "plans").mkdir()
    (ws.personal / "plans" / cited).write_text("---\nstatus: landed\n---\n\n# Cited\n", encoding="utf-8")
    sibling = make_repo(ws.projects / "github.com-personal" / "other")
    (sibling / "plans").mkdir()
    citing = f"---\nstatus: idea\n---\n\nSee {cited}.\n"
    (sibling / "plans" / "2026-01-02-citer.md").write_text(citing, encoding="utf-8")
    (ws.client / "plans").mkdir()
    (ws.client / "plans" / "2026-01-03-client.md").write_text(citing, encoding="utf-8")
    monkeypatch.chdir(ws.personal)
    capsys.readouterr()

    assert plans.main(["refs", cited, "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "2026-01-02-citer.md" in out
    assert "2026-01-03-client.md" not in out
    assert "1 reference(s)" in out


GONE_PLAN = "2026-01-01-gone.md"


@pytest.mark.parametrize(
    ("line", "after"),
    [
        (f"# Laid by use (plans/{GONE_PLAN}, which holds why).", "# Laid by use (docs/a.md, which holds why)."),
        (f"see `{GONE_PLAN}` and ../plans/{GONE_PLAN}", "see `docs/a.md` and docs/a.md"),
        (f"why: [the reasons](../plans/{GONE_PLAN}).", "why: [the reasons](a.md)."),
        (f"plans/{GONE_PLAN} laid it again", "docs/a.md laid it again"),
        (f"x-{GONE_PLAN} is another file", f"x-{GONE_PLAN} is another file"),
    ],
)
def test_a_plain_citation_is_redirected(line: str, after: str):
    assert plans.redirected(line, GONE_PLAN, "docs/a.md", "a.md") == (after, "")


@pytest.mark.parametrize(
    ("line", "why"),
    [
        (f"status: superseded by {GONE_PLAN}", "own field"),
        (f"depends_on: [{GONE_PLAN}]", "own field"),
        (f"from the now-retired plans/{GONE_PLAN}", "retired"),
        (f"- plans/{GONE_PLAN} (asked: which one)", "list entry"),
        (f"2. [`{GONE_PLAN}`](plans/{GONE_PLAN})", "list entry"),
        (f"  plans/{GONE_PLAN},", "list entry"),
        (f"  plans/{GONE_PLAN} (what moved, and why)", "list entry"),
        (f"asked for in June. Plan: plans/{GONE_PLAN}", "calls it a plan"),
        (f"docs/a.md, plans/{GONE_PLAN}", "already"),
        (f"plans/{GONE_PLAN} \u00a79 decided it", "section"),
        (f"so [it says](plans/{GONE_PLAN}#why)", "section"),
    ],
)
def test_a_citation_that_would_read_wrong_is_left(line: str, why: str):
    after, reason = plans.redirected(line, GONE_PLAN, "docs/a.md", "a.md")
    assert after is None
    assert why in reason


@pytest.fixture
def retiring(ws) -> Path:
    """A repo with a landed plan, cited from code with CRLF line ends, a doc, a list and the new page."""
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    repo = ws.personal
    plan(repo / "plans", GONE_PLAN, "status: landed\nupdated: 2026-01-01", f"\nItself: {GONE_PLAN}\n")
    (repo / "docs" / "deep").mkdir(parents=True)
    (repo / "docs" / "a.md").write_text(f"# A\n\nFrom {GONE_PLAN}.\n", encoding="utf-8", newline="\n")
    (repo / "docs" / "deep" / "b.md").write_text(
        f"Caf\u00e9, [why](../../plans/{GONE_PLAN}).\n\n- plans/{GONE_PLAN}\n", encoding="utf-8", newline="\n"
    )
    (repo / "code.py").write_bytes(f"# plans/{GONE_PLAN} says why\r\nx = 1\r\n# plans/2026-01-01-gone\r\n".encode())
    return repo


def _tree(repo: Path) -> dict[str, bytes]:
    return {
        p.relative_to(repo).as_posix(): p.read_bytes() for p in repo.rglob("*") if p.is_file() and ".git" not in p.parts
    }


def test_refs_to_shows_the_redirects_and_writes_nothing(retiring, capsys):
    before = _tree(retiring)
    assert plans.main(["refs", GONE_PLAN, "--to", "docs/a.md", "--path", str(retiring)]) == 0
    out = capsys.readouterr().out
    assert "2 citation(s) to redirect to docs/a.md, 3 left for you" in out
    assert "without .md" in out
    assert "the page itself" in out
    assert "dry run" in out
    assert _tree(retiring) == before


def test_refs_to_apply_writes_the_plain_ones_and_keeps_every_other_byte(retiring, capsys):
    before = _tree(retiring)
    assert plans.main(["refs", GONE_PLAN, "--to", "docs/a.md", "--apply", "--json", "--path", str(retiring)]) == 0
    assert len(json.loads(capsys.readouterr().out)["applied"]) == 2
    after = _tree(retiring)
    assert after["code.py"] == before["code.py"].replace(f"plans/{GONE_PLAN}".encode(), b"docs/a.md")
    assert after["docs/deep/b.md"].decode() == f"Caf\u00e9, [why](../a.md).\n\n- plans/{GONE_PLAN}\n"
    assert {k for k in after if after[k] != before[k]} == {"code.py", "docs/deep/b.md"}


@pytest.mark.parametrize("extra", [["--to", "docs/none.md"], ["--apply"]])
def test_refs_refuses_a_page_that_is_not_there(retiring, capsys, extra):
    before = _tree(retiring)
    assert plans.main(["refs", GONE_PLAN, *extra, "--path", str(retiring)]) == 1
    assert "--to" in capsys.readouterr().err
    assert _tree(retiring) == before


def test_each_root_routes_to_the_store_its_tier_names(ws):
    write_config(ws, TIERED)
    assert route(ws.client).store_dir == ws.sensitive / "client.com-bitbucket" / "team" / "api"
    assert route(ws.personal).store_dir == ws.store / "github.com-personal" / "agent-skills"


def test_the_unscoped_area_stays_in_the_shareable_tier(ws, capsys):
    """A repo-less idea is the one thing most likely to become public work, so it is filed where a
    remote can back it up. That it might still name client work is a content question `scan` owns."""
    write_config(ws, TIERED)
    assert plans.main(["new", "homeless", "--unscoped", "--path", str(ws.client)]) == 0
    assert (ws.store / "_unscoped" / f"{plans.today()}-homeless.md").is_file()


def test_shareable_roots_falls_back_to_public_roots_and_overrides_it_when_set(ws):
    """The two questions nearly always agree, so one key answers both until they don't — a root
    whose name may be published while its plans may not is what the second key exists for."""
    write_config(ws, TIERED)
    assert plans.load_config().shareable_root_names() == ("github.com-personal",)

    write_config(ws, tiered('shareable_roots = ["client.com-bitbucket"]\n'))
    cfg = plans.load_config()
    assert cfg.public_root_names() == ("github.com-personal",)  # unchanged: still not disclosable
    assert route(ws.client).store_dir == ws.store / "client.com-bitbucket" / "team" / "api"
    assert route(ws.personal).store_dir == ws.sensitive / "github.com-personal" / "agent-skills"


def test_the_sensitive_store_follows_the_shareable_one_and_the_environment_beats_both(ws, monkeypatch):
    write_config(ws, TIERED)
    assert plans.load_config().sensitive_store.path == ws.home / "plans-sensitive"

    monkeypatch.setenv("PLANS_HOME", str(ws.home / "elsewhere"))
    assert plans.load_config().sensitive_store.path == ws.home / "elsewhere-sensitive"

    monkeypatch.setenv("PLANS_SENSITIVE_HOME", str(ws.home / "vault"))
    cfg = plans.load_config()
    assert cfg.sensitive_store.path == ws.home / "vault"
    assert cfg.sensitive_store.source == "$PLANS_SENSITIVE_HOME"


def test_pointing_both_tiers_at_one_directory_degrades_to_a_single_store(ws, capsys):
    """The pre-split shape, still expressible — and every command that walks the stores must then
    report and search that directory once, not twice."""
    write_config(ws, tiered(f'sensitive_store = "{ws.store.as_posix()}"\n'))
    cfg = plans.load_config()
    assert [(store.tier, store.path) for store in cfg.stores()] == [("shareable", ws.store)]
    assert route(ws.client).store_dir == ws.store / "client.com-bitbucket" / "team" / "api"

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert capsys.readouterr().out.count("store:  ") == 1


def test_one_directory_for_both_tiers_keeps_writing_after_a_link_is_recorded(ws, capsys):
    """With both halves in one directory there is one store and one table, so a link read back must
    not be judged against a tier boundary that does not exist — or the second write of every private
    repo is refused as a leak into the store it has been writing to all along."""
    write_config(ws, tiered(f'sensitive_store = "{ws.store.as_posix()}"\n'))
    assert plans.main(["new", "first", "--path", str(ws.client)]) == 0
    assert plans.main(["new", "second", "--path", str(ws.client)]) == 0
    assert len(list((ws.store / "client.com-bitbucket" / "team" / "api").glob("*.md"))) == 2
    capsys.readouterr()
    assert plans.main(["links", "fix", "--path", str(ws.personal)]) == 0
    assert "nothing to do" in capsys.readouterr().out


def test_a_work_device_links_and_ignores_tiers(ws, capsys, monkeypatch):
    """One store, no split: links work exactly as elsewhere, and a [tiers] entry has nothing to pick."""
    work_device(ws, monkeypatch, extra="")
    with ws.config.open("a", encoding="utf-8") as config:
        config.write('\n[tiers]\n"client.com-bitbucket/team/api" = "shareable"\n')
    assert plans.main(["new", "first", "--path", str(ws.client)]) == 0
    assert plans.main(["new", "second", "--path", str(ws.client)]) == 0
    assert len(list((ws.store / "client.com-bitbucket" / "team" / "api").glob("*.md"))) == 2
    assert plans.read_links(plans.load_config().store).entries == {"example.com/x/api": "client.com-bitbucket/team/api"}
    capsys.readouterr()
    assert plans.main(["link", "--move-to", "private", "--path", str(ws.client)]) == 1
    assert "one store" in capsys.readouterr().err


def test_a_remote_is_a_problem_on_the_sensitive_tier_and_expected_on_the_shareable_one(ws, capsys):
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    subprocess.run(["git", "remote", "add", "origin", "git@example.com:me/plans.git"], cwd=ws.store, check=True)
    capsys.readouterr()

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "[shareable, remote: origin]" in out
    assert "[sensitive, no remote]" in out
    assert "exists to avoid" not in out  # the shareable tier is meant to have one

    subprocess.run(["git", "remote", "add", "origin", "git@example.com:me/x.git"], cwd=ws.sensitive, check=True)
    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "exists to avoid" in capsys.readouterr().out


def test_a_work_device_has_one_store_and_still_refuses_a_personal_remote(ws, capsys, monkeypatch):
    """The simplification must not drop the protection it was simplifying around.

    On a single-employer machine there is no boundary for a tier to draw, so the split collapses to
    one store. What must survive is the reason the sensitive tier had no remote: pushing an
    employer's internal work to a personal remote does not become acceptable because the machine
    holds only one organisation's work.
    """
    monkeypatch.setenv("PLAN_CONVEYOR_DEVICE", "work")
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    capsys.readouterr()

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "shareable" not in out, "a work device has no tier to name"
    assert "exists to avoid" not in out, "no remote yet, so nothing to complain about"

    subprocess.run(["git", "remote", "add", "origin", "git@example.com:me/x.git"], cwd=ws.store, check=True)
    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "exists to avoid" in capsys.readouterr().out


def test_a_work_device_routes_every_root_to_the_one_store(ws, monkeypatch):
    """Both a client root and a personal root land in the same place, and `where` says so."""
    monkeypatch.setenv("PLAN_CONVEYOR_DEVICE", "work")
    write_config(ws, TIERED)
    assert route(ws.client).store_dir == ws.store / "client.com-bitbucket" / "team" / "api"
    assert route(ws.personal).store_dir == ws.store / "github.com-personal" / "agent-skills"
    cfg = plans.load_config()
    assert cfg.split_by_sensitivity is False
    # Not `sensitive`: that word means "must not go where the other tier goes", and there is no
    # other tier here for it to be relative to. `single` keys the README and the store lookup and
    # is never printed to a person.
    assert [(store.tier, store.path) for store in cfg.stores()] == [(plans.SINGLE, cfg.store.path)]
    assert cfg.guarded_store.path == cfg.store.path, "the one store is the one the remote check guards"


def work_device(ws, monkeypatch, *, remote: str | None = None, extra: str = "") -> None:
    """A configured single-store machine, optionally already pointing somewhere."""
    monkeypatch.setenv("PLAN_CONVEYOR_DEVICE", "work")
    write_config(ws, tiered(extra))
    plans.main(["install", "--quiet", "--path", str(ws.personal)])
    if remote:
        subprocess.run(["git", "remote", "add", "origin", remote], cwd=ws.store, check=True)


def test_a_work_device_names_no_tier_where_a_person_reads_one(ws, capsys, monkeypatch):
    """The label surfaced in five places, including the tier column against every root — the user's
    own personal root included — which is how a word about a split became a claim about material."""
    work_device(ws, monkeypatch)
    plan(ws.personal / "plans", "2026-01-01-open.md", "status: idea\nupdated: 2026-01-01")
    capsys.readouterr()

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    doctor = capsys.readouterr().out
    for word in ("sensitive", "shareable", "single"):
        assert word not in doctor, f"doctor still prints {word!r} on a one-store machine"

    assert plans.main(["list", "--path", str(ws.personal)]) == 0
    assert "[" not in capsys.readouterr().out.splitlines()[2], "the store line carries no tier"

    assert plans.main(["config", "--path", str(ws.personal)]) == 0
    assert "sensitive" not in capsys.readouterr().out

    assert plans.main(["doctor", "--json", "--path", str(ws.personal)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert {root["tier"] for root in payload["roots"]} == {None}, "null, not a word a consumer must interpret"


def test_the_store_readme_on_a_work_device_is_not_the_sensitive_one(ws, monkeypatch):
    """`install` keys the README on the tier, so the single store used to be handed the text about
    several clients' internal architecture and a remote it must never have."""
    work_device(ws, monkeypatch)

    readme = (ws.store / "README.md").read_text(encoding="utf-8")
    assert "sensitive tier" not in readme
    assert "one organisation's work" in readme
    assert "sanctioned_remotes" in readme


def test_a_sanctioned_remote_is_silent_and_says_so(ws, capsys, monkeypatch):
    """The check that fired forever on the documented workflow: a private repo on the organisation's
    own host is the destination, not a smell."""
    work_device(
        ws,
        monkeypatch,
        remote="git@git.corp.example:teodor/plans.git",
        extra='sanctioned_remotes = ["git.corp.example/teodor"]\n',
    )
    capsys.readouterr()

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0

    out = capsys.readouterr().out
    assert "exists to avoid" not in out
    assert "origin (sanctioned)" in out, "a recorded destination reads as confirmed, not as absent"


def test_an_unsanctioned_remote_is_still_reported_against_the_list(ws, capsys, monkeypatch):
    """The risk does not go away on a work device; only the question changes."""
    work_device(
        ws,
        monkeypatch,
        remote="git@github.com:teodor/plans.git",
        extra='sanctioned_remotes = ["git.corp.example/teodor"]\n',
    )
    capsys.readouterr()

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0

    out = capsys.readouterr().out
    assert "no sanctioned_remotes entry covers" in out
    assert "git@github.com:teodor/plans.git" in out
    assert "git.corp.example/teodor" in out, "the report names what was recorded, so the gap is readable"


def test_with_nothing_recorded_every_remote_is_still_reported(ws, capsys, monkeypatch):
    """A machine nobody has configured keeps the protection it has — what changes is that the
    message carries the line that answers it, so it is a decision once rather than a row to skip."""
    work_device(ws, monkeypatch, remote="git@github.com:teodor/plans.git")
    capsys.readouterr()

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0

    out = capsys.readouterr().out
    assert "exists to avoid" in out
    assert "config set sanctioned_remotes" in out


def test_a_bare_account_name_is_refused_as_a_sanctioned_remote(ws, capsys, monkeypatch):
    """`own_accounts` matches a bare name on any host deliberately, which is exactly the hole here:
    it cannot tell the corporate host from the public one, and the config would look fine."""
    work_device(ws, monkeypatch)
    capsys.readouterr()

    assert plans.main(["config", "set", "sanctioned_remotes", '["teodor"]', "--path", str(ws.personal)]) == 1

    assert "names no host" in capsys.readouterr().err
    assert plans.load_config().sanctioned_remotes == (), "a rejected value is restored, never left on disk"


def test_a_path_entry_sanctions_a_drive_or_nas(ws, capsys, monkeypatch):
    """`parse_remote` answers None for a local path and for file://, deliberately — and that is the
    shape the sensitive tier's durability answer arrives in."""
    backup = ws.home / "media" / "backup" / "plans.git"
    subprocess.run(["git", "init", "-q", "--bare", str(backup)], check=True)
    entry = (ws.home / "media").as_posix()
    work_device(ws, monkeypatch, remote=str(backup), extra=f'sanctioned_remotes = ["{entry}"]\n')
    capsys.readouterr()

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0

    assert "exists to avoid" not in capsys.readouterr().out


def test_a_contractor_devices_shareable_tier_is_not_touched_by_the_key(ws, capsys, monkeypatch):
    """The shareable tier is meant to have a remote and is gated on content by `scan`; checking its
    destination too would change behaviour on a machine that works today."""
    monkeypatch.setenv("PLAN_CONVEYOR_DEVICE", "contractor")
    write_config(ws, tiered('sanctioned_remotes = ["git.corp.example/teodor"]\n'))
    plans.main(["install", "--quiet", "--path", str(ws.personal)])
    subprocess.run(["git", "remote", "add", "origin", "git@github.com:teodor/plans.git"], cwd=ws.store, check=True)
    capsys.readouterr()

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0

    out = capsys.readouterr().out
    assert "exists to avoid" not in out
    assert "[shareable, remote: origin]" in out, "no sanctioned mark on a tier the key does not govern"


def test_install_stops_asking_about_a_split_that_does_not_exist(ws, capsys, monkeypatch):
    """SKILL.md said `shareable_roots` stops applying on a work device; the walkthrough asked anyway.
    The question it does owe there is where the one store may push."""
    work_device(ws, monkeypatch, remote="git@git.corp.example:teodor/plans.git")
    capsys.readouterr()

    assert plans.main(["install", "--explain", "--path", str(ws.personal)]) == 0

    out = capsys.readouterr().out
    assert "decision: shareable_roots" not in out
    assert "decision: sanctioned_remotes" in out
    assert "remote: git@git.corp.example:teodor/plans.git" in out, "the note reads the repo, not the tier"


def test_doctor_reports_a_root_filed_in_the_wrong_tier(ws, capsys):
    """Editing `shareable_roots` moves no directory, so a root that changes side leaves its plans
    behind — in the shareable store that is a leak waiting for the next push."""
    write_config(ws, TIERED)
    plan(ws.store / "client.com-bitbucket" / "team" / "api", "2026-01-01-stray.md", "status: idea\nupdated: 2026-01-01")

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "is in the shareable store but client.com-bitbucket is a sensitive root" in out
    assert str(ws.sensitive / "client.com-bitbucket") in out  # where it should go


def test_doctor_accepts_a_folder_another_machine_linked_under_its_own_root_name(ws, capsys):
    """Two machines need not share directory names: a store joined from a machine whose projects
    root is laid out differently holds folders named after roots this machine does not have.

    Found 2026-11-25 joining a Windows store (`personal/`) to a Linux one (`github.com-personal/`):
    doctor called the linked folder misfiled because a plan's companion subfolder sat outside the
    exact linked path, and asked for a routing rule for every repo cloned only on the other machine.
    """
    write_config(ws, TIERED)
    (ws.store / plans.LINKS_FILE).parent.mkdir(parents=True, exist_ok=True)
    (ws.store / plans.LINKS_FILE).write_text('"github.com/me/tool" = "desktop-root/tool"\n', encoding="utf-8")
    plan(ws.store / "desktop-root" / "tool", "2026-01-01-design.md", "status: idea\nupdated: 2026-01-01")
    plan(ws.store / "desktop-root" / "tool" / "2026-01-01-design", "notes.md", "status: idea\nupdated: 2026-01-01")

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0

    out = capsys.readouterr().out
    assert "desktop-root/tool" in out, "the linked folder is still listed as holding plans"
    assert "is in the shareable store but desktop-root" not in out
    assert "desktop-root/tool holds plans but no rule routes it" not in out


# --------------------------------------------------------------------------------------------
# onboarding: the classification, and the record that it was answered
#
# Asked for by the user 2026-11-25, after a machine was "set up" by a session that accepted every
# default: the user is asked what each root is on every machine, and the config says whether that
# happened. Rationale: plan-conveyor's references/design-rationale.md, "Why a machine is classified".

CLASSIFIED = (
    'activities = ["public", "contractor"]\n'
    '[ownership]\n"github.com-personal" = "own"\n"client.com-bitbucket" = "shared"\n'
    '[activity]\n"github.com-personal" = "public"\n"client.com-bitbucket" = "contractor"\n'
)


def test_a_shared_root_routes_to_the_store_without_asking(ws):
    write_config(ws, CLASSIFIED)
    routing = route(ws.client)
    assert routing.verdict == "ok"
    assert routing.rule is not None
    assert routing.rule.write == "store"
    assert routing.source == plans.OWNERSHIP_SHARED_SOURCE


def test_an_own_repo_already_keeping_plans_stays_in_repo(ws):
    write_config(ws, CLASSIFIED)
    plan(ws.personal / "plans", "2026-01-01-earlier.md", "status: idea\nupdated: 2026-01-01")
    routing = route(ws.personal)
    assert routing.verdict == "ok"
    assert routing.rule is not None
    assert routing.rule.write == "repo"


def test_an_own_repo_without_plans_is_asked_once_and_a_root_rule_no_longer_answers(ws, capsys):
    """Per repo, as the user asked 2026-11-25: a root-wide `repo` rule used to decide for every repo
    under it, including ones nobody ever chose for."""
    write_config(ws, f'{CLASSIFIED}[roots]\n"github.com-personal" = "repo"\n')
    routing = route(ws.personal)
    assert routing.verdict == "needs-decision"
    assert "your own repo and has no plans yet" in routing.reason

    rel = "github.com-personal/agent-skills"
    assert plans.main(["config", "set", f"repos.{rel}", "store", "--path", str(ws.personal)]) == 0
    routing = route(ws.personal)
    assert routing.verdict == "ok"
    assert routing.rule is not None
    assert routing.rule.write == "store"


def test_an_own_repo_already_keeping_plans_in_the_store_stays_there(ws):
    write_config(ws, CLASSIFIED)
    plan(ws.store / "github.com-personal" / "agent-skills", "2026-01-01-filed.md", "status: idea\nupdated: 2026-01-01")
    routing = route(ws.personal)
    assert routing.verdict == "ok"
    assert routing.source == plans.OWNERSHIP_STORE_SOURCE


def test_a_shared_repo_never_gets_a_plans_directory_even_when_a_rule_says_so(ws):
    write_config(ws, f'{CLASSIFIED}[repos]\n"client.com-bitbucket/team/api" = "repo"\n')
    routing = route(ws.client)
    assert routing.verdict == "needs-decision"
    assert "go to the store and never into the repo" in routing.reason


def test_a_clone_of_someone_elses_repo_under_your_own_root_goes_to_the_store(ws):
    write_config(ws, f'own_accounts = ["me"]\n{CLASSIFIED}')  # the fixture's remotes belong to "x"
    routing = route(ws.personal)
    assert routing.verdict == "ok"
    assert routing.source == plans.OWNERSHIP_FOREIGN_SOURCE


TWO_CLIENTS = (
    'activities = ["private", "contractor"]\n'
    "[ownership]\n"
    '"github.com-personal" = "own"\n"client.com-bitbucket" = "shared"\n"otterco-gitlab" = "shared"\n'
    "[activity]\n"
    '"github.com-personal" = "private"\n"client.com-bitbucket" = "contractor"\n"otterco-gitlab" = "contractor"\n'
    "[private_terms]\n"
    '"client.com-bitbucket" = ["ZEBRA-"]\n"otterco-gitlab" = ["OTTERWARE"]\n'
)


def stage(repo: Path, text: str) -> None:
    (repo / "notes.md").write_text(text, encoding="utf-8")
    subprocess.run(["git", "add", "notes.md"], cwd=repo, check=True)


def staged_hits(ws: Workspace, repo: Path, capsys) -> str:
    capsys.readouterr()
    plans.main(["scan", "--mode", "staged", "--path", str(repo)])
    return capsys.readouterr().out


def test_inside_a_client_root_its_own_names_flow_and_nothing_else_does(ws, capsys):
    """Phase 3: the scan is a flow check. One client's names and terms move between its own repos;
    another client's never do, and neither do the names of your private repos (the user, 2026-11-25)."""
    make_repo(ws.projects / "otterco-gitlab" / "billing")
    write_config(ws, TWO_CLIENTS)
    stage(
        ws.client, "ZEBRA-12 in client.com-bitbucket api\nlike otterco-gitlab does\nOTTERWARE too\nsee agent-skills\n"
    )

    out = staged_hits(ws, ws.client, capsys)
    assert "compartment: client.com-bitbucket" in out
    assert "[otterco" in out.lower()
    assert "[OTTERWARE]" in out
    assert "[agent-skills]" in out
    assert "ZEBRA" not in out.split("hit(s)")[1], "the client's own term is allowed in its own repo"
    assert ":1: [" not in out, "the first line names only the client itself"


def test_a_clients_terms_are_refused_outside_its_root(ws, capsys):
    make_repo(ws.projects / "otterco-gitlab" / "billing")
    write_config(ws, TWO_CLIENTS)
    stage(ws.personal, "fixed ZEBRA-12 for them\n")

    assert "[ZEBRA-]" in staged_hits(ws, ws.personal, capsys)


def test_a_secret_is_found_and_redacted_on_any_machine(ws, capsys):
    """Secrets are universal: found even where nothing else is private, and never echoed back."""
    write_config(ws, 'activities = ["public", "private"]\n[ownership]\n"github.com-personal" = "own"\n')
    shutil.rmtree(ws.projects / "client.com-bitbucket")
    token = "AKIA" + "Q" * 16  # assembled, so this file never holds one
    stage(ws.personal, f"aws_access_key_id = {token}\n")

    out = staged_hits(ws, ws.personal, capsys)
    assert "[secret: AWS access key]" in out
    assert token not in out
    assert "rotate it" in out


def test_a_staged_diff_no_code_page_can_decode_is_still_scanned(ws, capsys):
    """Measured 2026-11-28 and 2026-11-29: on Windows the scan decoded `git diff --cached` as cp1252,
    so a staged `┐` (UTF-8 `e2 94 90`) or `”` (`e2 80 9d`) killed the reader thread and the scan
    died before reading a line. The bytes here also hold `0xe9` alone, which no UTF-8 decoder
    accepts, so strict UTF-8 (Python's UTF-8 mode) would fail too. The secret on the next line is
    what proves the diff was actually read rather than skipped."""
    write_config(ws, 'activities = ["public", "private"]\n[ownership]\n"github.com-personal" = "own"\n')
    shutil.rmtree(ws.projects / "client.com-bitbucket")
    token = "AKIA" + "Q" * 16  # assembled, so this file never holds one
    text = f"┌─┐ Ținte „ghilimele” → done\naws_access_key_id = {token}\n"
    (ws.personal / "notes.md").write_bytes(text.encode("utf-8") + b"caf\xe9 latin-1\n")
    subprocess.run(["git", "add", "notes.md"], cwd=ws.personal, check=True)

    out = staged_hits(ws, ws.personal, capsys)
    assert "[secret: AWS access key]" in out


def test_a_scan_that_cannot_read_git_refuses_rather_than_reporting_clean(ws, capsys, monkeypatch):
    """A scan used to read a failed `git` as `or ""`, and an empty text has no hits: a crash, a
    timeout or a broken repository printed `0 hit(s)`, and a `;`-chained commit went in unscanned
    (2026-11-28). Only an empty success is an empty diff."""
    write_config(ws, 'activities = ["public", "private"]\n[ownership]\n"github.com-personal" = "own"\n')
    shutil.rmtree(ws.projects / "client.com-bitbucket")
    stage(ws.personal, "anything\n")
    real_git = plans.git

    def diff_fails(
        args: list[str], cwd: Path, env: dict[str, str] | None = None, timeout: int = 15, silence_stops: bool = False
    ) -> str | None:
        return None if "diff" in args else real_git(args, cwd, env, timeout, silence_stops)

    monkeypatch.setattr(plans, "git", diff_fails)
    capsys.readouterr()
    assert plans.main(["scan", "--mode", "staged", "--path", str(ws.personal)]) != 0
    captured = capsys.readouterr()
    assert "hit(s)" not in captured.out
    assert "nothing was scanned" in captured.err


def test_an_archived_client_store_is_a_recorded_choice_not_a_problem(ws, capsys):
    """The user, 2026-11-26: "leave the client stores as they are, they are mostly an archive". With
    no way to record it, `doctor` listed six such stores as problems on every run."""
    write_config(ws, CLASSIFIED)
    assert plans.main(["install", "--quiet", "--path", str(ws.personal)]) == 0
    store = ws.home / "plans-clients" / "client.com-bitbucket"
    if plans.git(["config", "user.email"], store):
        pytest.skip("this machine's global git config gives every repository an identity")
    capsys.readouterr()

    plans.main(["doctor", "--path", str(ws.personal)])
    before = capsys.readouterr().out
    assert f"git -C {store} config" in before.split("problems (")[1]

    write_config(ws, f'archive_stores = ["client.com-bitbucket"]\n{CLASSIFIED}')
    plans.main(["doctor", "--path", str(ws.personal)])
    after = capsys.readouterr().out
    problems, archived = after.split("problems (")[1].split("archived by choice")
    assert f"git -C {store} config" not in problems
    assert "client.com-bitbucket" in archived
    assert "by your choice" in archived


def test_a_new_client_repo_gets_its_own_store_and_a_folder_named_by_its_repository(ws, capsys):
    """Phase 4: each client is its own store, and a folder is named after the repository rather than
    after one machine's directories, so machines never have to agree on directory names."""
    write_config(ws, CLASSIFIED)
    assert plans.main(["install", "--quiet", "--path", str(ws.personal)]) == 0
    client_store = ws.home / "plans-clients" / "client.com-bitbucket"
    assert (client_store / ".git").is_dir()

    assert plans.main(["new", "first", "--path", str(ws.client)]) == 0
    written = list((client_store / "example.com" / "x" / "api").glob("*-first.md"))
    assert written, capsys.readouterr().out
    assert not ws.sensitive.joinpath("client.com-bitbucket").exists()


def test_a_write_from_one_clients_root_into_anothers_store_is_refused(ws):
    """The same repository cloned under two clients' roots must not carry one's work into the other."""
    write_config(ws, TWO_CLIENTS)
    plans.main(["install", "--quiet", "--path", str(ws.personal)])
    other = make_repo(ws.projects / "otterco-gitlab" / "api")
    subprocess.run(["git", "remote", "set-url", "origin", "git@example.com:x/api.git"], cwd=other, check=True)
    client_store = ws.home / "plans-clients" / "client.com-bitbucket"
    (client_store / plans.LINKS_FILE).write_text('"example.com/x/api" = "example.com/x/api"\n', encoding="utf-8")

    assert "would cross from one client's compartment into another's" in route(other).refusal
    assert not route(ws.client).refusal


def test_links_rename_moves_legacy_folders_into_identity_names_and_client_stores(ws, capsys):
    """A store written before phase 4: folders named after clone paths, a client's folder in the
    shared sensitive store. The dry run changes nothing; --yes moves plans, links and attachments."""
    write_config(ws, CLASSIFIED)
    plans.main(["install", "--quiet", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.store, check=True)
    (ws.sensitive / plans.LINKS_FILE).write_text(
        '"example.com/x/api" = "client.com-bitbucket/team/api"\n', encoding="utf-8"
    )
    plan(
        ws.sensitive / "client.com-bitbucket" / "team" / "api",
        "2026-01-01-client.md",
        "status: idea\nupdated: 2026-01-01",
    )
    attachment = ws.sensitive / "_attachments" / "client.com-bitbucket" / "team" / "api" / "2026-01-01-client"
    attachment.mkdir(parents=True)
    (attachment / "trace.log").write_text("evidence", encoding="utf-8")
    (ws.store / plans.LINKS_FILE).write_text(
        '"example.com/x/agent-skills" = "github.com-personal/agent-skills"\n', encoding="utf-8"
    )
    plan(ws.store / "github.com-personal" / "agent-skills", "2026-01-01-mine.md", "status: idea\nupdated: 2026-01-01")
    capsys.readouterr()

    assert plans.main(["links", "rename", "--path", str(ws.personal)]) == 0
    assert "2 folder(s) would move" in capsys.readouterr().out
    assert (ws.sensitive / "client.com-bitbucket" / "team" / "api" / "2026-01-01-client.md").is_file()

    assert plans.main(["links", "rename", "--yes", "--path", str(ws.personal)]) == 0
    client_store = ws.home / "plans-clients" / "client.com-bitbucket"
    assert (client_store / "example.com" / "x" / "api" / "2026-01-01-client.md").is_file()
    assert (client_store / "_attachments" / "example.com" / "x" / "api" / "2026-01-01-client" / "trace.log").is_file()
    assert not (ws.sensitive / "client.com-bitbucket").exists()
    assert (ws.store / "example.com" / "x" / "agent-skills" / "2026-01-01-mine.md").is_file()
    assert plans.read_links(plans.load_config().client_store("client.com-bitbucket")).entries == {
        "example.com/x/api": "example.com/x/api"
    }
    assert plans.read_links(plans.load_config().sensitive_store).entries == {}
    # The subject names the folder the plans left, not the identity twice: after a rename the
    # identity is the new folder, so a subject built from it reads "X -> X" and git log in the
    # store no longer says what moved.
    subject = subprocess.run(
        ["git", "log", "-1", "--format=%s"], cwd=ws.store, capture_output=True, text=True, check=True
    ).stdout.strip()
    assert subject == "links: github.com-personal/agent-skills -> example.com/x/agent-skills, named by repository"
    capsys.readouterr()
    assert plans.main(["links", "rename", "--path", str(ws.personal)]) == 0
    assert "nothing to rename" in capsys.readouterr().out


def test_corporate_must_be_the_only_activity(ws):
    write_config(ws, 'activities = ["corporate", "public"]\n')
    with pytest.raises(plans.PlanError, match="corporate is exclusive"):
        plans.load_config()


def test_a_root_cannot_take_an_activity_the_machine_does_not_hold(ws):
    write_config(ws, 'activities = ["public"]\n[activity]\n"client.com-bitbucket" = "contractor"\n')
    with pytest.raises(plans.PlanError, match="this machine's activities are public"):
        plans.load_config()


def test_activities_decide_the_device(ws):
    write_config(ws, 'activities = ["corporate"]\n')
    assert plans.load_config().device == plans.WORK
    write_config(ws, 'activities = ["public", "contractor"]\n')
    assert plans.load_config().device == plans.CONTRACTOR
    write_config(ws, 'activities = ["public", "private"]\n')
    assert plans.load_config().device == plans.PERSONAL_DEVICE


def test_a_personal_machine_keeps_one_store_that_may_have_a_remote(ws, capsys):
    """Only the user's own work is here, so there is nothing to keep apart: no sensitive store to
    create, and no destination to sanction. Asked by the user 2026-11-25 of ~/plans-sensitive."""
    write_config(ws, 'activities = ["public", "private"]\n[ownership]\n"github.com-personal" = "own"\n')
    plans.main(["install", "--quiet", "--path", str(ws.personal)])
    subprocess.run(["git", "remote", "add", "origin", "git@github.com:me/plans.git"], cwd=ws.store, check=True)
    cfg = plans.load_config()

    assert [store.path for store in cfg.stores()] == [ws.store]
    assert cfg.tier_of("github.com-personal/agent-skills") == plans.SHAREABLE
    assert not ws.sensitive.exists()
    assert plans.remote_problems(cfg) == []
    capsys.readouterr()
    assert plans.main(["install", "--explain", "--path", str(ws.personal)]) == 0
    assert "decision: sanctioned_remotes" not in capsys.readouterr().out


def test_an_onboarded_machine_with_nothing_private_passes_the_scan(ws, capsys, monkeypatch):
    """Before onboarding, no terms meant nobody had configured the scan. After it, no terms is the
    user's answer, and refusing left a personal machine unable to publish anything (2026-11-25).
    The machine's own names are patched out: they always exist, so this is the CI-runner shape."""
    monkeypatch.setattr(plans, "machine_terms", set)
    write_config(ws, 'activities = ["public", "private"]\n[ownership]\n"github.com-personal" = "own"\n')
    shutil.rmtree(ws.projects / "client.com-bitbucket")  # no client root: nothing here is private

    assert plans.main(["scan", "--path", str(ws.personal)]) == 0
    assert "scanning for secrets only" in capsys.readouterr().out


def test_the_machines_own_names_are_private_terms(ws, capsys, monkeypatch):
    """Confirmed 2026-11-27: a plan for a public repo carried this machine's hostname in a
    `--host <name>` line, and both `--mode staged` and `--mode tree` reported 0 hits."""
    monkeypatch.setattr(plans.socket, "gethostname", lambda: "MY-PC.example.lan")
    monkeypatch.setattr(plans.getpass, "getuser", lambda: "my-user")
    write_config(ws, 'activities = ["public", "private"]\n[ownership]\n"github.com-personal" = "own"\n')
    shutil.rmtree(ws.projects / "client.com-bitbucket")
    stage(ws.personal, "herdr-remote.py doctor --host MY-PC\nsee C:\\Users\\my-user\\plans\n")

    out = staged_hits(ws, ws.personal, capsys)
    assert "[MY-PC]" in out
    assert "[my-user]" in out


def test_a_generic_account_name_is_never_a_term(monkeypatch):
    """A container's `root` or a CI runner's `runner` identifies nobody, and gating on it would flag
    every page that says "root"."""
    monkeypatch.setattr(plans.socket, "gethostname", lambda: "localhost")
    monkeypatch.setattr(plans.getpass, "getuser", lambda: "runner")
    assert plans.machine_terms() == set()


def test_scan_reads_a_file_outside_every_repository(ws, capsys, monkeypatch):
    """A transcript extracted into a scratchpad, checked before it is filed into a store: the scan
    refused it (2026-11-08), and the hand-rolled `rg -f` over `--list-terms` matched every line."""
    monkeypatch.setattr(plans, "machine_terms", set)
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    loose = ws.home / "scratch" / "transcript.md"
    loose.parent.mkdir(parents=True)
    loose.write_text("the user said\nabout client.com-bitbucket's api\n", encoding="utf-8")
    capsys.readouterr()

    assert plans.main(["scan", "--path", str(loose)]) == 1
    assert "transcript.md:2: [client.com-bitbucket]" in capsys.readouterr().out
    assert plans.main(["scan", "--path", str(loose.parent)]) == 1
    capsys.readouterr()
    assert plans.main(["scan", "--mode", "staged", "--path", str(loose)]) == 1
    assert "has no staged to scan" in capsys.readouterr().err


def test_list_terms_prints_only_terms_on_stdout(ws, capsys, monkeypatch):
    """Safe as `rg -F -f`: a blank line on stdout is a pattern that matches every line."""
    monkeypatch.setattr(plans, "machine_terms", set)
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    assert plans.main(["scan", "--list-terms", "--path", str(ws.personal)]) == 0
    captured = capsys.readouterr()
    assert all(line.strip() for line in captured.out.splitlines())
    assert "private term(s)" in captured.err


def test_doctor_names_plans_left_in_a_sensitive_store_a_personal_machine_stopped_reading(ws, capsys):
    """Re-onboarding as personal drops the sensitive store from every read; a plan still in it
    would vanish from listings without a word."""
    write_config(ws, 'activities = ["public", "private"]\n')
    plan(
        ws.sensitive / "github.com-personal" / "private-repo", "2026-01-01-kept.md", "status: idea\nupdated: 2026-01-01"
    )

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "still holds 1 plan(s), but this personal machine keeps one store" in capsys.readouterr().out


def test_doctor_names_an_empty_sensitive_store_a_personal_machine_never_reads(ws, capsys):
    """install made it while `activities` was unanswered; nothing else would ever mention it."""
    write_config(ws, 'activities = ["public", "private"]\n')
    ws.sensitive.mkdir(parents=True, exist_ok=True)

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "exists but holds no plan" in capsys.readouterr().out


def test_an_own_root_is_asked_its_activity_only_where_client_work_is_possible(ws, capsys):
    """An account holds public and private repos side by side, so the root is not split by
    visibility. Pointed out by the user 2026-11-25. Where client work is possible an own root may
    be an account made for one client, so there it is still asked."""
    own = '[ownership]\n"github.com-personal" = "own"\n'
    write_config(ws, f'activities = ["public", "private"]\n{own}')
    assert plans.main(["install", "--explain", "--path", str(ws.personal)]) == 0
    assert "decision: activity.github.com-personal" not in capsys.readouterr().out
    assert "github.com-personal" in plans.load_config().public_root_names()

    write_config(ws, f'activities = ["public", "contractor"]\n{own}')
    assert plans.main(["install", "--explain", "--path", str(ws.personal)]) == 0
    assert "decision: activity.github.com-personal" in capsys.readouterr().out
    assert "github.com-personal" not in plans.load_config().public_root_names()


def test_classified_roots_decide_public_and_shareable_roots(ws):
    """The classification wins over a stale `public_roots`, so a machine answered once is not
    answered twice — and a client's root never lands in the half of the store with a remote."""
    write_config(ws, f'public_roots = ["client.com-bitbucket"]\n{CLASSIFIED}')
    cfg = plans.load_config()

    assert cfg.public_root_names() == ("github.com-personal",)
    assert cfg.tier_of("client.com-bitbucket/team/api") == plans.SENSITIVE
    assert cfg.tier_of("github.com-personal/agent-skills") == plans.SHAREABLE


def test_an_unclassified_root_stays_out_of_the_public_roots(ws):
    """A root that appears after onboarding is treated cautiously until the user says what it is."""
    write_config(ws, 'activities = ["public"]\n[activity]\n"github.com-personal" = "public"\n')
    assert plans.load_config().public_root_names() == ("github.com-personal",)


def test_config_set_records_when_the_user_answered(ws, capsys):
    write_config(ws, "", onboarded=False)

    assert plans.main(["config", "set", "activities", '["public"]', "--path", str(ws.personal)]) == 0
    assert plans.load_config().answered["activities"] == plans.today()

    capsys.readouterr()
    assert plans.main(["install", "--explain", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert f"decision: activities\n  answered: {plans.today()}" in out
    assert "decision: ownership.github.com-personal\n  answered: no — ask" in out


def test_confirm_records_keeping_a_value_and_refuses_one_never_set(ws, capsys):
    write_config(ws, "", onboarded=False)

    assert plans.main(["config", "confirm", "store", "--path", str(ws.personal)]) == 0
    assert plans.load_config().answered["store"] == plans.today()
    # Nothing to keep: confirming would mark a question answered that nobody answered.
    assert plans.main(["config", "confirm", "activities", "--path", str(ws.personal)]) == 1
    assert plans.main(["config", "confirm", "not-a-decision", "--path", str(ws.personal)]) == 1
    assert "activities" not in plans.load_config().answered


def answer_every_decision(ws: Workspace) -> None:
    """Walk the onboarding the way an agent would: an answer for each open decision."""
    choices = {"activities": '["public", "contractor"]'}
    # Re-read after each answer, as the walkthrough's output would be: one answer can remove another
    # question (an own root is not asked for a client's term list).
    for _ in range(50):
        pending = plans.open_decisions(plans.Workspace(ws.personal))
        if not pending:
            return
        decision = pending[0]
        if decision.key in choices:
            value = choices[decision.key]
        elif decision.key.startswith("ownership."):
            value = "own" if "personal" in decision.key else "shared"
        elif decision.key.startswith("activity."):
            value = "public" if "personal" in decision.key else "contractor"
        else:
            assert plans.main(["config", "confirm", decision.key, "--path", str(ws.personal)]) == 0, decision.key
            continue
        assert plans.main(["config", "set", decision.key, value, "--path", str(ws.personal)]) == 0
    pytest.fail("the walkthrough never ran out of open decisions")


def test_install_stamps_onboarded_only_once_every_decision_is_answered(ws, capsys):
    write_config(ws, 'default = "store"\n', onboarded=False)

    assert plans.main(["install", "--path", str(ws.personal)]) == 0
    assert "decision(s) open" in capsys.readouterr().out
    assert plans.load_config().onboarded is None

    answer_every_decision(ws)
    left = [decision.key for decision in plans.open_decisions(plans.Workspace(ws.personal))]
    assert not left, f"one pass of the walkthrough left {left} open"
    assert plans.main(["install", "--path", str(ws.personal)]) == 0
    assert f"onboarded:   {plans.today()}" in capsys.readouterr().out
    assert plans.load_config().onboarded == plans.today()


def test_publishing_refuses_until_onboarding_is_finished(ws, capsys):
    """scan is the gate every commit to a published repo runs, and sync and push are how a store
    leaves the machine — none of them may act for a machine nobody classified."""
    write_config(ws, 'default = "store"\nsync = "manual"\n', onboarded=False)

    for command in (["scan"], ["sync"], ["push"], ["join", "git@example.com:me/plans.git"]):
        assert plans.main([*command, "--path", str(ws.personal)]) == 1, command
        assert "onboarding is finished" in capsys.readouterr().err

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    assert "onboarding is unfinished, so scan, sync, push and join refuse" in capsys.readouterr().out


def test_doctor_reports_a_root_that_appeared_after_onboarding(ws, capsys):
    write_config(ws, 'default = "store"\n')  # stamped, but nothing was ever classified

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "onboarding reopened since 2026-01-01" in out
    assert "ownership.client.com-bitbucket" in out


@pytest.fixture
def flat_machine(ws):
    """A projects root holding only repos: one of the user's, one client's."""
    flat = ws.home / "flat"
    for name in ("mytool", "clientapi"):
        make_repo(flat / name)
    ws.config.parent.mkdir(parents=True, exist_ok=True)
    head = f'projects_root = "{flat.as_posix()}"\nstore = "{ws.store.as_posix()}"\n'
    return ws, flat, head


def test_a_flat_layout_classifies_each_repo_as_its_own_root(flat_machine):
    """With no collection root to classify, each repo is asked ownership and activity, and the
    visibility lists are no longer asked at all."""
    ws, flat, head = flat_machine
    ws.config.write_text(head + 'activities = ["public", "contractor"]\n', encoding="utf-8")
    keys = {decision.key for decision in plans.install_decisions(plans.Workspace(flat / "mytool"))}

    assert {"ownership.mytool", "ownership.clientapi", "activity.clientapi"} <= keys
    assert not keys & {"public_roots", "shareable_roots"}


def test_confirm_suggested_records_only_ownership_every_remote_agrees_on(flat_machine, capsys):
    ws, flat, head = flat_machine
    make_repo(flat / "unhosted")
    git = ["git", "remote"]
    subprocess.run(
        [*git, "set-url", "origin", "git@example.com:acme/clientapi.git"], cwd=flat / "clientapi", check=True
    )
    subprocess.run([*git, "remove", "origin"], cwd=flat / "unhosted", check=True)
    ws.config.write_text(head + 'activities = ["public", "private"]\nown_accounts = ["x"]\n', encoding="utf-8")

    assert plans.main(["install", "--explain", "--path", str(flat / "mytool")]) == 0
    assert "config confirm --suggested 'ownership.*'" in capsys.readouterr().out
    assert plans.main(["config", "confirm", "ownership.*", "--suggested", "--path", str(flat / "mytool")]) == 0
    out = capsys.readouterr().out
    assert "recorded: ownership.mytool = own" in out
    assert "recorded: ownership.clientapi = shared" in out
    assert "ownership.unhosted" not in out  # no remote says whose it is: a real question

    open_keys = {d.key for d in plans.open_decisions(plans.Workspace(flat / "mytool"))}
    assert "ownership.unhosted" in open_keys
    assert not open_keys & {"ownership.mytool", "ownership.clientapi"}


def test_a_flat_client_repo_is_its_own_compartment(flat_machine):
    ws, _, head = flat_machine
    ws.config.write_text(
        head + 'activities = ["private", "contractor"]\n'
        '[ownership]\nmytool = "own"\nclientapi = "shared"\n[activity]\nmytool = "private"\nclientapi = "contractor"\n',
        encoding="utf-8",
    )
    cfg = plans.load_config()
    repos = ["mytool", "clientapi"]

    assert cfg.client_roots() == ("clientapi",)
    assert cfg.store_for("clientapi") == cfg.client_store("clientapi")
    # Everywhere else the client's name is forbidden; inside it, your private repo's name is.
    assert "clientapi" in plans.private_terms(cfg, repos, destination="mytool")
    inside = plans.private_terms(cfg, repos, destination="clientapi")
    assert "clientapi" not in inside
    assert "mytool" in inside


def test_doctor_counts_a_flat_layouts_open_repo_questions_rather_than_listing_them(flat_machine, capsys):
    ws, flat, head = flat_machine
    ws.config.write_text(head + 'default = "store"\n', encoding="utf-8")

    assert plans.main(["doctor", "--path", str(flat / "mytool")]) == 0
    out = capsys.readouterr().out
    assert "ownership.* (2)" in out
    assert "ownership.mytool" not in out


# --------------------------------------------------------------------------------------------
# retired plans
#
# The convention deletes a retired plan outright and calls git history the archive. That is only a
# safe rule while the retrieval path works, so these are the tests that keep the rule honest.

PLAN_NAME = "2026-08-20-store-routing.md"

RETIRED_PLAN = """\
---
status: landed
updated: 2026-08-20
---

## Context

The store mirrors
each repo's path rather than slugging it, so two clients' `api` never collide.

## Migrated to

- skills/plan-conveyor/references/design-rationale.md — why the path is mirrored rather than slugged,
  and what the two rejected layouts were
"""


def commit_plan(repo: Path, rel: str, text: str, message: str) -> Path:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "add", "--", rel], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", message], cwd=repo, check=True)
    return path


def retire_plan(repo: Path, rel: str) -> None:
    subprocess.run(["git", "rm", "-q", "--", rel], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", f"retire {rel}"], cwd=repo, check=True)


@pytest.fixture
def retired(ws):
    """A personal repo whose one plan was drafted, landed, and then deleted on retirement."""
    write_config(ws, 'public_roots = ["github.com-personal"]\n[roots]\n"github.com-personal" = "repo"\n')
    commit_plan(ws.personal, f"plans/{PLAN_NAME}", "---\nstatus: idea\n---\n\n## Context\n\nDrafting.\n", "plan: draft")
    commit_plan(ws.personal, f"plans/{PLAN_NAME}", RETIRED_PLAN, "plan: land it")
    retire_plan(ws.personal, f"plans/{PLAN_NAME}")
    return ws


def test_archive_lists_a_deleted_plan_with_its_status_and_destination(retired, capsys):
    assert plans.main(["archive", "--path", str(retired.personal)]) == 0
    out = capsys.readouterr().out
    assert PLAN_NAME in out
    assert "landed" in out  # the status it carried when it went, read from the pre-deletion blob
    assert "design-rationale.md" in out  # its `## Migrated to` line: where the content actually is
    assert f"^:plans/{PLAN_NAME}" in out  # the command that brings it back
    # One destination, not one per wrapped line — every plan in a formatted repo has wrapped bullets.
    assert out.count("migrated to:") == 1


def test_archive_show_prints_the_file_as_it_was_before_deletion(retired, capsys):
    assert plans.main(["archive", "--show", PLAN_NAME, "--path", str(retired.personal)]) == 0
    out = capsys.readouterr().out
    assert "two clients' `api` never collide" in out
    assert "Drafting." not in out  # the final state, not the first draft


def test_archive_search_matches_a_phrase_the_formatter_wrapped(retired, capsys):
    # "The store mirrors each repo's path" is split across a line break in the file, which is what
    # every phrase in a formatter-reflowed plan eventually is. A literal pickaxe would miss it.
    assert plans.main(["archive", "--search", "store mirrors each repo's path", "--path", str(retired.personal)]) == 0
    assert PLAN_NAME in capsys.readouterr().out

    assert plans.main(["archive", "--search", "kafka topic naming", "--path", str(retired.personal)]) == 0
    assert "no retired plan" in capsys.readouterr().out


def test_archive_file_prints_the_whole_lifecycle(retired, capsys):
    assert plans.main(["archive", "--file", PLAN_NAME, "--path", str(retired.personal)]) == 0
    out = capsys.readouterr().out
    assert "plan: draft" in out
    assert "plan: land it" in out
    assert "retired here" in out
    assert "3 commit(s)" in out


def test_archive_does_not_call_a_moved_plan_retired(ws, capsys):
    """A plan that went to the store is gone from the repo's history in exactly the same way a
    retired one is. Reporting it as retired would send a session digging for content that is live."""
    write_config(ws, '[repos]\n"github.com-personal/agent-skills" = { mode = "both", write = "store" }\n')
    commit_plan(ws.personal, f"plans/{PLAN_NAME}", RETIRED_PLAN, "plan: land it")
    assert plans.main(["move", PLAN_NAME, "--to", "store", "--path", str(ws.personal)]) == 0
    retire_plan(ws.personal, f"plans/{PLAN_NAME}")
    capsys.readouterr()

    assert plans.main(["archive", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "still live" in out
    assert "^:plans/" not in out  # no restore command for a file that never left

    assert plans.main(["archive", "--show", PLAN_NAME, "--path", str(ws.personal)]) == 1
    assert "still on the working set" in capsys.readouterr().err


def test_archive_all_finds_a_retirement_in_the_store_history(ws, capsys):
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    # The client root is sensitive, so its retirement is in that tier's history — `--all` has to
    # reach both stores or it reports a plan as unrecoverable while its deletion commit exists.
    make_repo(ws.sensitive)
    mirrored = "client.com-bitbucket/team/api"
    commit_plan(ws.sensitive, f"{mirrored}/{PLAN_NAME}", RETIRED_PLAN, "plan: land it")
    retire_plan(ws.sensitive, f"{mirrored}/{PLAN_NAME}")

    assert plans.main(["archive", "--all", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert PLAN_NAME in out
    assert mirrored in out  # a store path names the repo it mirrors, which is the owner
    assert "never for pasting into a repo you publish" in out


def test_archive_reports_a_store_that_cannot_archive_anything(ws, capsys):
    """The store is a git repository on purpose — an unversioned one silently loses every plan it
    is handed, and the only moment anyone would notice is the one this line exists for."""
    write_config(ws, 'default = "store"\n')
    (ws.sensitive / "client.com-bitbucket" / "team" / "api").mkdir(parents=True)

    assert plans.main(["archive", "--path", str(ws.client)]) == 0
    assert "not a git repository" in capsys.readouterr().out


def test_commit_takes_only_its_own_plan_when_another_session_has_staged_work(ws, capsys):
    """The race this command exists for, reproduced and then refused.

    The store is one working tree with one index, shared by every session on the machine, and the
    convention tells all of them to commit the moment a plan is written. Measured 2026-08-29: a
    `git add` was swept into another session's commit twice in one sitting — the diff was right and
    the message was about a different change entirely.

    So: stage a foreign file the way a parallel session would, then commit a plan, and assert the
    foreign file is neither committed nor disturbed.
    """
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    plans.main(["new", "mine", "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    capsys.readouterr()
    store_repo = ws.sensitive
    mine = next((store_repo / "client.com-bitbucket" / "team" / "api").glob("*-mine.md"))

    theirs = store_repo / "_unscoped" / "2026-01-01-theirs.md"
    theirs.parent.mkdir(parents=True, exist_ok=True)
    theirs.write_text("---\nstatus: idea\n---\n\n## Context\n")
    subprocess.run(["git", "add", "--", str(theirs.relative_to(store_repo))], cwd=store_repo, check=True)

    assert plans.main(["commit", str(mine), "--body", "the reason", "--path", str(ws.personal)]) == 0
    assert "and nothing else" in capsys.readouterr().out

    touched = subprocess.run(
        ["git", "show", "--name-only", "--format=", "HEAD"],
        cwd=store_repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert touched == [mine.relative_to(store_repo).as_posix()], "the commit carried someone else's file"

    still_staged = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        cwd=store_repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert theirs.relative_to(store_repo).as_posix() in still_staged, "their staged work was disturbed"


def test_absorb_announces_a_filing_for_a_store_routed_repo_until_it_is_touched(ws, capsys):
    """For a store-routed repo the mirror is the permanent home, so nothing is in transit and a filing
    landed silently among its own plans. Confirmed 2026-11-25: a correction sat unread through two
    `absorb` runs 17 days apart. It is announced until the first committed edit here."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    plans.main(["new", "correction", "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    filed = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-correction.md"))
    assert plans.main(["commit", str(filed), "--body", "filed", "--path", str(ws.personal)]) == 0
    native = filed.with_name("2026-01-01-native.md")
    native.write_text("---\nstatus: idea\nupdated: 2026-01-01\n---\n\n# Native\n", encoding="utf-8")
    capsys.readouterr()

    assert plans.main(["absorb", "--path", str(ws.client)]) == 0
    out = capsys.readouterr().out
    assert "1 plan(s) filed for client.com-bitbucket/team/api by another repo's session, unread here" in out
    assert filed.name in out
    assert "from github.com-personal/agent-skills" in out
    assert native.name not in out, "a plan with no source_repo is the repo's own"

    filed.write_text(filed.read_text(encoding="utf-8") + "\nRead and acted on.\n", encoding="utf-8")
    assert plans.main(["commit", str(filed), "-m", "api: read the correction", "--path", str(ws.client)]) == 0
    capsys.readouterr()
    assert plans.main(["absorb", "--path", str(ws.client)]) == 0
    assert "unread here" not in capsys.readouterr().out


def test_a_store_routed_repo_is_not_sent_to_a_filing_its_author_is_still_writing(ws, capsys):
    """Found 2026-11-29 in a disposable WSL machine: the hold `absorb` applies before moving a filing
    into a repo did not cover the announcement to a store-routed repo, which named an uncommitted
    skeleton as "unread here" and invited the edit that races its author."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    plans.main(["new", "draft", "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    filed = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-draft.md"))
    capsys.readouterr()

    assert plans.main(["absorb", "--path", str(ws.client)]) == 0
    out = capsys.readouterr().out
    assert "unread here" not in out
    assert "1 filing(s) not offered: uncommitted in the store" in out
    assert filed.name in out

    assert plans.main(["commit", str(filed), "--body", "filed", "--path", str(ws.personal)]) == 0
    capsys.readouterr()
    assert plans.main(["absorb", "--path", str(ws.client)]) == 0
    out = capsys.readouterr().out
    assert "1 plan(s) filed for client.com-bitbucket/team/api by another repo's session, unread here" in out
    assert "not offered" not in out


def test_commit_leaves_the_shared_index_agreeing_with_head(ws, capsys):
    """A private index is only safe if the real one is left consistent with the new HEAD.

    Committing through `GIT_INDEX_FILE` alone would put a file in HEAD that the shared index does
    not have, and every other session in that tree would see a staged deletion it did not make.
    """
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    plans.main(["new", "solo", "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    capsys.readouterr()
    plan = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-solo.md"))

    assert plans.main(["commit", str(plan), "--body", "the reason", "--path", str(ws.personal)]) == 0
    capsys.readouterr()
    status = subprocess.run(
        ["git", "status", "--porcelain", "--", str(plan.relative_to(ws.sensitive))],
        cwd=ws.sensitive,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert status == "", f"the plan should be clean after its own commit, got {status!r}"


def test_a_commit_landing_mid_build_is_kept_and_ours_goes_on_top(ws, monkeypatch):
    """`update-ref` ran without the expected old value, so another session's commit landing between
    reading HEAD and moving it was dropped from the branch (reproduced 2026-12-09)."""
    repo = ws.personal
    commit(repo, "base.md", "base\n")
    ours = repo / "ours.md"
    ours.write_text("ours\n", encoding="utf-8")
    real = plans._commit_on
    raced = []

    def racing(repo_path, head, rels, message):
        built = real(repo_path, head, rels, message)
        if not raced:  # another session commits once, by pathspec, after ours was built on the old HEAD
            (repo / "theirs.md").write_text("theirs\n", encoding="utf-8")
            subprocess.run(["git", "add", "theirs.md"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "theirs", "--", "theirs.md"], cwd=repo, check=True)
            raced.append(True)
        return built

    monkeypatch.setattr(plans, "_commit_on", racing)
    plans.commit_paths(repo, [ours], "ours")
    log = subprocess.run(
        ["git", "log", "--format=%s", "--name-only"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout
    assert "theirs.md" in log, "the other session's commit must stay on the branch"
    assert log.startswith("ours"), "ours is rebuilt on top of theirs"


def test_absorb_holds_back_a_committed_filing_being_edited(ws, capsys, monkeypatch):
    """`status --porcelain` through the stripping `git()` lost the leading space of ` M path`, so an
    unstaged edit to a committed filing read as ready (reproduced 2026-12-09)."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.store, check=True)
    anchor_session_to(ws, ws.personal, monkeypatch)
    plans.main(["new", "being-edited", "--for", "github.com-personal/agent-skills", "--path", str(ws.client)])
    filed = next((ws.store / "github.com-personal" / "agent-skills").glob("*-being-edited.md"))
    subprocess.run(["git", "add", "--", str(filed)], cwd=ws.store, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "filed"], cwd=ws.store, check=True)
    filed.write_text(filed.read_text(encoding="utf-8") + "\nstill writing\n", encoding="utf-8")
    capsys.readouterr()

    assert plans.main(["absorb", "--apply", "--path", str(ws.personal)]) == 0
    assert "1 filing(s) not offered" in capsys.readouterr().out
    assert filed.is_file()


def test_the_commit_rename_prints_leaves_only_the_new_file_in_head(ws, capsys, monkeypatch):
    """`rename` said `commit <new>`, which left the old file in HEAD beside the new one (2026-12-09)."""
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    monkeypatch.chdir(ws.personal)
    plans.main(["new", "before", "--path", str(ws.personal)])
    plan = next((ws.personal / "plans").glob("*-before.md"))
    plans.main(["commit", str(plan), "--body", "filed", "--path", str(ws.personal)])
    capsys.readouterr()

    assert plans.main(["rename", str(plan), "after", "--path", str(ws.personal)]) == 0
    line = next(line for line in capsys.readouterr().out.splitlines() if line.startswith("commit:"))
    argv = shlex.split(line.partition("plans.py ")[2], posix=os.name != "nt")
    assert plans.main([*(arg.strip("'") for arg in argv), "--path", str(ws.personal)]) == 0
    tree = subprocess.run(
        ["git", "ls-tree", "--name-only", "HEAD", "plans/"], cwd=ws.personal, capture_output=True, text=True, check=True
    ).stdout
    assert "-after.md" in tree
    assert "-before.md" not in tree


def test_head_commit_tells_an_unborn_branch_from_a_broken_repository(tmp_path):
    """`rev-parse HEAD` exits 128 for both, and reading that as "no parent" orphans history.

    The distinction matters because `commit_one_path` uses the answer as the new commit's parent:
    None means "this is the first commit". Getting it wrong on a populated repository would move
    HEAD to a parentless commit and detach everything before it. This is the concrete cost of the
    `git()` helper signalling failure with a falsy value.
    """
    fresh = make_repo(tmp_path / "fresh")
    assert plans.head_commit(fresh) is None, "a repository with no commits yet is unborn, not broken"

    (fresh / "a.md").write_text("x")
    subprocess.run(["git", "add", "-A"], cwd=fresh, check=True)
    subprocess.run(["git", "commit", "-qm", "first"], cwd=fresh, check=True)
    assert plans.head_commit(fresh), "a populated repository resolves HEAD"

    with pytest.raises(plans.PlanError, match="not a repository"):
        plans.head_commit(tmp_path / "not-a-repo-at-all")


def test_commit_extends_history_rather_than_replacing_it(ws, capsys):
    """The consequence of the check above, asserted on the store rather than on the helper."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    plans.main(["new", "first", "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    plans.main(["new", "second", "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    capsys.readouterr()
    filed = sorted((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*.md"))

    for plan in filed:
        assert plans.main(["commit", str(plan), "--body", "the reason", "--path", str(ws.personal)]) == 0
    capsys.readouterr()

    subjects = subprocess.run(
        ["git", "log", "--format=%s"], cwd=ws.sensitive, capture_output=True, text=True, check=True
    ).stdout.split()
    assert len(subjects) >= 2, "the second commit orphaned the first"


@pytest.mark.parametrize("stage_first", [False, True], ids=["deleted-not-staged", "git-rm"])
def test_commit_takes_a_retirement_deletion_in_either_half_staged_state(ws, capsys, stage_first):
    """Retirement deletes the file and then has to commit that, which is the one step the command
    could not do at all: `locate` searches what exists, so it refused with `no plan named …`.

    Both states are ordinary halfway points of the documented procedure — the file removed with the
    deletion left unstaged, and `git rm` having staged it — and they need opposite handling in the
    shared index. Measured 2026-09-01: `git add -- <path>` records the removal in the first and is a
    fatal pathspec error in the second, while the private index built from HEAD takes both.
    """
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    plans.main(["new", "retiring", "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    capsys.readouterr()
    plan = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-retiring.md"))
    assert plans.main(["commit", str(plan), "--body", "the reason", "--path", str(ws.personal)]) == 0
    capsys.readouterr()
    rel = plan.relative_to(ws.sensitive).as_posix()

    if stage_first:
        # `git rm` also prunes the directory it just emptied, so the plan's parent is gone too —
        # which is the ordinary case for a store mirror holding one last plan.
        subprocess.run(["git", "rm", "-q", "--", rel], cwd=ws.sensitive, check=True)
        assert not plan.parent.exists(), "git rm was expected to prune the emptied mirror directory"
    else:
        plan.unlink()

    assert plans.main(["commit", str(plan), "-m", "retire it", "--path", str(ws.personal)]) == 0
    assert "(removed)" in capsys.readouterr().out

    shown = subprocess.run(
        ["git", "show", "--name-status", "--format=", "HEAD"],
        cwd=ws.sensitive,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert shown == ["D", rel], "the deletion is what the commit should carry"

    status = subprocess.run(
        ["git", "status", "--porcelain", "--", rel], cwd=ws.sensitive, capture_output=True, text=True, check=True
    ).stdout.strip()
    assert status == "", f"the shared index should agree with HEAD after the deletion, got {status!r}"

    # `--all`, because this session is in the personal repo and the plan was filed for a client one:
    # the routed archive searches what this repo reads, which is the whole point of the flag.
    assert plans.main(["archive", "--all", "--file", plan.name, "--path", str(ws.personal)]) == 0
    assert "retire it" in capsys.readouterr().out, "a retired plan has to read back out of its deletion"


def test_a_filed_plan_that_proposes_names_who_still_owns_the_decision(ws, capsys):
    """A filed plan is a snapshot and the filing repo can change its mind after it is absorbed.
    Confirmed 2026-09-04: a repo filed a placement decision, the user overturned it there the same
    day, and the absorbing session implemented the superseded version faithfully — writing the beaten
    argument into a shipped docstring and a contributing page — then retired the plan and pushed.
    Nobody made a mistake; there was no named place to look.

    So the prompt arrives at the moment of use, in `absorb`'s own report, rather than sitting in
    frontmatter a reader has to think to open."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    plans.main(["new", "a-proposal", "--for", "github.com-personal/agent-skills", "--path", str(ws.client)])
    capsys.readouterr()
    filed = next((ws.store / "github.com-personal" / "agent-skills").glob("*-a-proposal.md"))

    # The template asks; a session filling it in is what this reports on.
    body = filed.read_text(encoding="utf-8")
    assert "source_plan:" in body, "the template has to ask, because judgement does not"
    filed.write_text(
        body.replace(
            "source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact",
            "source_plan: plans/2026-09-04-where-the-argument-lives.md",
        ),
        encoding="utf-8",
    )
    commit_filing(ws.store, filed)

    assert plans.main(["absorb", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "decision owned elsewhere" in out
    assert "plans/2026-09-04-where-the-argument-lives.md" in out
    assert "archive --file" in out, "a retired source plan is recoverable, and the prompt has to say so"


def commit_filing(store: Path, plan: Path) -> None:
    """Commit a filing in a git store, as the filing session would, so `absorb` offers it: an
    uncommitted one is held back because its author may still be writing it."""
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    subprocess.run(["git", "add", "--", str(plan)], cwd=store, check=True)
    subprocess.run(["git", *identity, "commit", "-q", "-m", "filed"], cwd=store, check=True)


def test_an_unfilled_source_plan_reads_as_no_owner_rather_than_as_a_comment(ws, capsys):
    """The template emits the field as a `#` comment, and a comment is not an answer. Left as it
    came, it means the same thing a deliberate blank does — this reports a fact, nobody to check
    with — so it must not be printed as though a plan had been named."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    plans.main(["new", "a-report", "--for", "github.com-personal/agent-skills", "--path", str(ws.client)])
    capsys.readouterr()
    commit_filing(ws.store, next((ws.store / "github.com-personal" / "agent-skills").glob("*-a-report.md")))

    assert plans.main(["absorb", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "awaiting absorption" in out
    assert "decision owned elsewhere" not in out
    assert "the filing repo's plan" not in out, "the template comment must never reach the report"


def test_commit_takes_a_whole_absorption_as_one_commit(ws, capsys):
    """An absorption's natural unit is every plan that left one mirror, and the one-file signature
    turned that into N commits with N messages for one logical change. Four sessions met it: two
    argued their way to `git -C <store> commit -- <dir>`, one paid the cost as two commits, and one
    hit the plural at seven. The reasoning that produced the deviation now produces this command.

    The parallel-session guarantee has to survive the loop, so a foreign staged file is planted the
    same way the single-file test plants one."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    for topic in ("first", "second", "third"):
        plans.main(["new", topic, "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    capsys.readouterr()
    mirror = ws.sensitive / "client.com-bitbucket" / "team" / "api"
    filed = sorted(mirror.glob("*.md"))
    assert len(filed) == 3

    theirs = ws.sensitive / "_unscoped" / "2026-01-01-theirs.md"
    theirs.parent.mkdir(parents=True, exist_ok=True)
    theirs.write_text("---\nstatus: idea\n---\n\n## Context\n")
    subprocess.run(["git", "add", "--", str(theirs.relative_to(ws.sensitive))], cwd=ws.sensitive, check=True)

    argv = ["commit", *[str(p) for p in filed], "-m", "api: three filed at once", "--path", str(ws.personal)]
    assert plans.main(argv) == 0
    out = capsys.readouterr().out
    assert out.count("file:      ") == 3

    touched = subprocess.run(
        ["git", "show", "--name-only", "--format=", "HEAD"],
        cwd=ws.sensitive,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert sorted(touched) == sorted(p.relative_to(ws.sensitive).as_posix() for p in filed)
    assert theirs.relative_to(ws.sensitive).as_posix() not in touched, "a set commit still must not sweep"

    still_staged = subprocess.run(
        ["git", "diff", "--cached", "--name-only"], cwd=ws.sensitive, capture_output=True, text=True, check=True
    ).stdout.split()
    assert theirs.relative_to(ws.sensitive).as_posix() in still_staged, "their staged work was disturbed"


def test_commit_derives_one_subject_for_a_set_doing_the_same_thing(ws, capsys):
    """The old refusal — "no default message describes a set" — was right about a *guessed* message
    and wrong about an enumerated one. Two filings are one filing of two, and saying so is exact."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    for topic in ("one", "two"):
        plans.main(["new", topic, "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    capsys.readouterr()
    filed = sorted((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*.md"))

    assert plans.main(["commit", *[str(p) for p in filed], "--body", "the reason", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "message:   api: file one and two" in out, out
    assert "derived:   from 2 added" in out


def test_commit_refuses_a_set_whose_paths_are_doing_different_things(ws, capsys):
    """What a set genuinely cannot have is one sentence covering an addition and a retirement at
    once — and the refusal names the kinds it saw, so the caller splits rather than guesses."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    mirror = ws.sensitive / "client.com-bitbucket" / "team" / "api"
    for topic in ("kept", "doomed"):
        plans.main(["new", topic, "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    capsys.readouterr()
    doomed = next(path for path in mirror.glob("*doomed.md"))
    assert plans.main(["commit", str(doomed), "--body", "the reason", "--path", str(ws.personal)]) == 0
    doomed.unlink()
    fresh = next(path for path in mirror.glob("*kept.md"))
    capsys.readouterr()

    assert plans.main(["commit", str(fresh), str(doomed), "--path", str(ws.personal)]) == 1
    err = capsys.readouterr().err
    assert "doing different things" in err
    assert "added" in err
    assert "removed" in err


def filed_and_committed(ws, capsys, topic: str) -> Path:
    """One plan in the client mirror, already in the store's history — the starting state for every
    transition below, since a transition is only readable against what `HEAD` holds."""
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    plans.main(["new", topic, "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    path = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob(f"*-{topic}.md"))
    assert plans.main(["commit", str(path), "--body", "the reason", "--path", str(ws.personal)]) == 0
    capsys.readouterr()
    return path


def test_the_label_names_which_part_of_the_repository_changed(ws, capsys, monkeypatch):
    """One rule reading differently in the two places, both halves taken from measured history: a
    repo's own plans directory gives `plans:`, and a store mirror gives the repo it belongs to."""
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    repo = ws.personal
    monkeypatch.chdir(repo)
    plans.main(["new", "labelling", "--path", str(repo)])
    plan = next((repo / "plans").glob("*-labelling.md"))
    capsys.readouterr()

    argv = ["commit", str(plan), "--body", "so the prefix is visible", "--path", str(repo)]
    assert plans.main(argv) == 0
    assert "message:   plans: Labelling" in capsys.readouterr().out


def test_commit_reads_the_subject_off_the_plans_own_title(ws, capsys):
    """The old default was the filename stem — a date-prefixed slug, overridden by 369 of 403
    measured calls. The file already carries a human sentence one line into the body."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    plans.main(["new", "retry-budget", "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    path = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-retry-budget.md"))
    text = path.read_text(encoding="utf-8")
    assert "# Retry budget" in text, "new scaffolds the title the subject is read from"
    path.write_text(text.replace("# Retry budget", "# One retry budget for every outbound call"), encoding="utf-8")
    capsys.readouterr()

    assert plans.main(["commit", str(path), "--body", "the reason", "--path", str(ws.personal)]) == 0
    assert "message:   api: One retry budget for every outbound call" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("title", "subject"),
    [
        ("# The gate that cannot lie", "api: the gate that cannot lie"),
        ("# A second store tier", "api: a second store tier"),
        ("# SQLite beats Postgres here", "api: SQLite beats Postgres here"),
        ("# The", "api: The"),
    ],
)
def test_only_a_leading_article_is_lowercased_in_a_derived_subject(ws, capsys, title, subject):
    """A heading is capitalised and a subject in this corpus is not, so a title dropped in verbatim
    reads in a different voice from every line around it. Blanket-lowercasing would maim the
    commoner case: a title opening with a proper noun or an acronym."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    plans.main(["new", "voice", "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    path = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-voice.md"))
    path.write_text(path.read_text(encoding="utf-8").replace("# Voice", title), encoding="utf-8")
    capsys.readouterr()

    assert plans.main(["commit", str(path), "--body", "the reason", "--path", str(ws.personal)]) == 0
    assert f"message:   {subject}" in capsys.readouterr().out


def test_commit_names_the_status_a_transition_moved_to(ws, capsys):
    """A status change is the whole change, and the frontmatter already states it."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    path = filed_and_committed(ws, capsys, "cutover")
    assert plans.main(["set-status", str(path), "in-progress", "--path", str(ws.personal)]) == 0
    capsys.readouterr()

    assert plans.main(["commit", str(path), "--body", "the reason", "--path", str(ws.personal)]) == 0
    assert "message:   api: cutover is now in-progress" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("heading", "kept"),
    [
        ("Added 2026-09-26: rebuilding the venv breaks the server", "rebuilding the venv breaks the server"),
        ("Update: a second sample", "a second sample"),
        ("2026-09-28 — the gap is printed", "the gap is printed"),
        ("Added 2026-09-26 a note", "a note"),
        # Headings that only look like stamps stay whole.
        ("Fixed point iteration", "Fixed point iteration"),
        ("Updated numbers from the second run", "Updated numbers from the second run"),
        ("Evidence", "Evidence"),
    ],
)
def test_a_new_sections_date_stamp_is_not_repeated_after_adds(heading, kept):
    assert plans._unstamped(heading) == kept


def test_one_addition_to_two_mirrors_of_a_plan_names_its_topic_once():
    """The 2026-09-26 subject: `robots-… and robots-…: adds Added 2026-09-26: …`, ~180 characters."""
    topic = "2026-09-26-robots-wildcards-are-inert.md"
    detail = "adds " + plans._unstamped("Added 2026-09-26: the venv rebuild breaks the server")
    changes = [
        plans.Change(Path("github.com-personal/toys-mcp") / topic, "edited", detail),
        plans.Change(Path("github.com-personal/oven-mcp") / topic, "edited", detail),
    ]
    subject = plans.derive_subject("store", changes)
    assert subject == "store: robots-wildcards-are-inert: adds the venv rebuild breaks the server"


def test_commit_counts_the_tags_an_edit_opened_and_closed(ws, capsys):
    """A tag appearing or disappearing is a real event in this vocabulary — a question answered, a
    decision recorded — and it is the one thing a diff of prose can be read for honestly."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    path = filed_and_committed(ws, capsys, "queueing")
    path.write_text(
        path.read_text(encoding="utf-8") + "\n[DECISION: one queue, not two]\n[DECISION: at-least-once]\n",
        encoding="utf-8",
    )

    assert plans.main(["commit", str(path), "--body", "the reason", "--path", str(ws.personal)]) == 0
    assert "message:   api: queueing opens 2 DECISION" in capsys.readouterr().out


def test_a_prose_only_diff_hands_over_the_label_and_asks_for_m(ws, capsys):
    """Where nothing can be derived the command has one thing left to offer — the label — and it
    hands that over rather than applying it, because `-m` never rewrites what the author typed.

    `--body` deliberately does NOT rescue this case. An earlier version let it become the subject,
    which made the two flags produce the same commit apart from the prefix on 9% of plan commits
    (153 of 1,643): two flags converging on one behaviour, with the meaning of one depending on the
    diff."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    path = filed_and_committed(ws, capsys, "throughput")
    path.write_text(path.read_text(encoding="utf-8") + "\nA paragraph that opens no tag.\n", encoding="utf-8")

    assert plans.main(["commit", str(path), "--path", str(ws.personal)]) == 1
    err = capsys.readouterr().err
    assert "the diff is prose" in err
    assert 'Use -m "api: <the one-line answer>"' in err, "the derivable half is handed over"

    # --body alone still refuses here: it is a body, and a body cannot stand in for a subject
    assert plans.main(["commit", str(path), "--body", "the numbers moved", "--path", str(ws.personal)]) == 1
    assert "the diff is prose" in capsys.readouterr().err

    argv = ["commit", str(path), "-m", "api: the numbers moved\n\nbecause the cache warmed", "--path"]
    assert plans.main([*argv, str(ws.personal)]) == 0
    subject = subprocess.run(
        ["git", "log", "-1", "--format=%s"], cwd=ws.sensitive, capture_output=True, text=True, check=True
    ).stdout
    assert subject.strip() == "api: the numbers moved", "-m is taken verbatim, label and all"


def test_why_is_the_body_wherever_a_subject_can_be_derived(ws, capsys):
    """The other half of the one flag: the derived fact still leads, because that is what a reader
    scanning `git log --oneline` needs, and the reason sits under it."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    path = filed_and_committed(ws, capsys, "rollout")
    assert plans.main(["set-status", str(path), "abandoned", "--path", str(ws.personal)]) == 0
    capsys.readouterr()

    argv = ["commit", str(path), "--body", "the vendor withdrew the endpoint", "--path", str(ws.personal)]
    assert plans.main(argv) == 0
    out = capsys.readouterr().out
    assert "message:   api: rollout is now abandoned" in out
    assert "body:      the vendor withdrew the endpoint" in out


def test_commit_tells_a_retirement_from_a_bare_removal(ws, capsys):
    """Step 4 of the retirement procedure writes `## Migrated to` and commits it before the delete,
    so by the time the deletion is committed the destinations are in `HEAD` to be read back."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    path = filed_and_committed(ws, capsys, "legacy-poller")
    path.write_text(
        path.read_text(encoding="utf-8") + "\n## Migrated to\n\n- `docs/polling.md` — the backoff decision\n",
        encoding="utf-8",
    )
    assert plans.main(["commit", str(path), "--body", "step 4", "--path", str(ws.personal)]) == 0
    capsys.readouterr()
    path.unlink()

    assert plans.main(["commit", str(path), "--body", "the reason", "--path", str(ws.personal)]) == 0
    assert "message:   api: retire legacy-poller, migrated to docs/polling.md" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("section", "expected"),
    [
        pytest.param(
            "- **Deliberately narrower than the generic form above**: no machine-wide\n"
            "  scan for variables, kept in `tasks/zsh.py` instead.\n",
            ["tasks/zsh.py"],
            id="wrapped-bold-label-with-path-on-line-two",
        ),
        pytest.param(
            "- **The research body** — every section of it, in the vault note\n"
            "- **Prescriber questions** — the list, as a checklist\n",
            ["The research body", "Prescriber questions"],
            id="bold-label-and-em-dash-no-path",
        ),
        pytest.param(
            "- The two decisions, the in-process-predicate pitfall, the rejected option,\n"
            "  and verification on both sides: `contributing/test-tiers.md`, the anyio section\n",
            ["contributing/test-tiers.md"],
            id="plain-wrapped-bullet-path-on-line-two",
        ),
        pytest.param(
            "- The note on `uv run --with` lives in `~/.agents/AGENTS.md` now\n",
            ["~/.agents/AGENTS.md"],
            id="term-mentioned-before-the-path",
        ),
        pytest.param(
            "- `docs/polling.md` — the backoff decision\n\nA closing paragraph that is no bullet.\n  indented\n",
            ["docs/polling.md"],
            id="leading-path-and-trailing-prose",
        ),
        pytest.param("Nothing needed a new home.\n", [], id="nothing-migrated-stays-a-removal"),
    ],
)
def test_migrated_destinations_reads_whole_bullets(section, expected):
    """Three repos' retirement subjects, September 2026, took a bold label with its `**`, a prose
    fragment, or a command mentioned in passing, because only a bullet's first line was read and its
    first backticked span trusted. The samples are those, reduced."""
    text = f"---\nstatus: landed\n---\n\n# A plan\n\n## Migrated to\n\n{section}"
    assert plans.migrated_destinations(text) == expected


def test_commit_reports_what_is_still_uncommitted_and_unpushed(ws, capsys):
    """The 83 `git status` and 30 `git log @{u}..HEAD` calls measured within two Bash calls of a
    commit, answered by the process that had just built it."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    for topic in ("first", "second"):
        plans.main(["new", topic, "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    mirror = ws.sensitive / "client.com-bitbucket" / "team" / "api"
    capsys.readouterr()

    argv = ["commit", str(next(mirror.glob("*-first.md"))), "--body", "the reason", "--path", str(ws.personal)]
    assert plans.main(argv) == 0
    out = capsys.readouterr().out
    assert "remaining: 1 uncommitted here" in out
    assert "second.md" in out


def test_pending_names_every_uncommitted_plan_and_what_it_would_commit_as(ws, capsys):
    """The pre-commit half of the same question, and in this convention's terms rather than git's."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    path = filed_and_committed(ws, capsys, "backfill")
    assert plans.main(["set-status", str(path), "planned", "--path", str(ws.personal)]) == 0
    plans.main(["new", "sharding", "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    capsys.readouterr()

    assert plans.main(["pending", "--path", str(ws.client)]) == 0
    out = capsys.readouterr().out
    assert "modified" in out
    assert "backfill.md" in out
    assert "untracked" in out
    assert "sharding.md" in out
    assert "api: backfill is now planned" in out


def test_pending_says_so_when_there_is_nothing_to_commit(ws, capsys):
    """A clean answer has to be a sentence, not an empty screen: silence reads as a broken command
    and sends the caller back to `git status`, which is the call this exists to remove."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    filed_and_committed(ws, capsys, "settled")

    assert plans.main(["pending", "--path", str(ws.client)]) == 0
    assert "nothing pending" in capsys.readouterr().out


# --------------------------------------------------------------------------------------------
# the body expectation, rename, and push


# The fixture's client root is literally named `client.com-bitbucket`, so "client" is one of the
# derived private terms — and the store README `install` writes uses the word in its ordinary
# English sense ("a client's name inside any file"). That is exactly the case the scan's own advice
# names: a term that is a generic word rather than an identity belongs in `[private] ignore`, never
# silenced by widening `public_roots`. Without it, `push` refuses every store on the README alone.
# `sync = "manual"` because the default, "off", is a machine that reaches no remote at all.
IGNORING_THE_WORD_CLIENT = tiered('sync = "manual"\n[private]\nignore = ["client"]\n')


def test_only_a_plan_in_transit_is_excused_from_giving_a_reason(ws, capsys, monkeypatch):
    """The exemption is permanence, not location. A plan filed for a repo that keeps its own plans
    is staging — `absorb` will move it and the repo-side commit carries the reasoning — so nothing
    is asked there. A plan whose permanent record this commit *is* gets asked, in a repo or not."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.store, check=True)
    # in transit: filed against agent-skills, which is routed to its own plans/
    monkeypatch.chdir(ws.client)
    plans.main(["new", "filed", "--for", "github.com-personal/agent-skills", "--path", str(ws.client)])
    filed = next((ws.store / "github.com-personal" / "agent-skills").glob("*-filed.md"))
    capsys.readouterr()
    assert plans.main(["commit", str(filed), "--body", "the reason", "--path", str(ws.client)]) == 0

    # the permanent record: the same derivable subject, and now a reason is expected
    monkeypatch.chdir(ws.personal)
    plans.main(["new", "mine", "--to", "repo", "--path", str(ws.personal)])
    mine = next((ws.personal / "plans").glob("*-mine.md"))
    capsys.readouterr()

    assert plans.main(["commit", str(mine), "--path", str(ws.personal)]) == 1
    err = capsys.readouterr().err
    assert "permanent record" in err
    assert "subject:  plans: Mine" in err, "the derived subject is handed over, not withheld"

    assert plans.main(["commit", str(mine), "--body", "because", "--path", str(ws.personal)]) == 0


def test_a_set_mixing_transit_and_permanent_is_asked_for_a_reason(ws, capsys, monkeypatch):
    """One store commit can name a plan in transit and an unscoped plan whose only record this is.
    Reading the exemption off the first path would let argument order decide whether the permanent
    one gets a reason, so it is read off all of them."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.store, check=True)
    monkeypatch.chdir(ws.personal)
    plans.main(["new", "passing-through", "--to", "store", "--path", str(ws.personal)])
    plans.main(["new", "no-repo-yet", "--unscoped", "--path", str(ws.personal)])
    transit = next((ws.store / "github.com-personal" / "agent-skills").glob("*-passing-through.md"))
    permanent = next((ws.store / "_unscoped").glob("*-no-repo-yet.md"))
    capsys.readouterr()

    for order in ((transit, permanent), (permanent, transit)):
        argv = ["commit", *[str(path) for path in order], "--path", str(ws.personal)]
        assert plans.main(argv) == 1, "argument order must not decide this"
        assert "permanent record" in capsys.readouterr().err

    # and the transit plan alone is still exempt, so the rule did not just widen to everything
    assert plans.main(["commit", str(transit), "--path", str(ws.personal)]) == 0


def test_every_prompt_states_what_a_commit_body_has_to_contain(ws, capsys, monkeypatch):
    """The flag's name now says where the text goes; these strings say what has to be in it.

    Naming it `--body` fixed half the problem — `-m` reads as "write a commit message" and gets
    one, while `--why` read as a sentence fragment and invited one. What a name cannot carry is the
    standard: for, beat, cost. So every point the agent meets the flag states it.

    Pinned as a test because this is a regression nothing else would catch: a later editor
    shortening these strings changes no behaviour and no other test, and the only symptom is
    thinner bodies in a history nobody re-reads for months.
    """
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    monkeypatch.chdir(ws.personal)
    plans.main(["new", "standard", "--path", str(ws.personal)])
    plan = next((ws.personal / "plans").glob("*-standard.md"))
    capsys.readouterr()

    # the refusal a derivable subject gets
    assert plans.main(["commit", str(plan), "--path", str(ws.personal)]) == 1
    expected = capsys.readouterr().err
    assert "what the change is for, what it beat, what it cost" in expected
    assert "padding reads as reasoning" in expected, "the floor must not read as a quota"

    # a prose-only diff is a different code path and asks for something else entirely: there is no
    # subject to put a body under, so it hands over the label and points at -m
    assert plans.main(["commit", str(plan), "--body", "filed", "--path", str(ws.personal)]) == 0
    plan.write_text(plan.read_text(encoding="utf-8") + "\nA paragraph opening no tag.\n", encoding="utf-8")
    capsys.readouterr()
    assert plans.main(["commit", str(plan), "--path", str(ws.personal)]) == 1
    prose = capsys.readouterr().err
    assert 'Use -m "plans: <the one-line answer>"' in prose
    assert "--body" not in prose, "--body cannot stand in for a subject, so it must not be offered here"

    # and the help, which is where an agent looks before it has been refused anything. argparse
    # rewraps to the terminal width, so the phrase is matched against collapsed whitespace rather
    # than against a line the formatter is free to break wherever it likes.
    with pytest.raises(SystemExit):
        plans.main(["commit", "--help"])
    rendered = " ".join(capsys.readouterr().out.split())
    assert "what the change is for, what it beat, what it cost" in rendered


def test_a_store_held_plan_is_asked_for_a_reason_like_any_other_permanent_record(ws, capsys):
    """The correction this rule needed. A repo that cannot take a `plans/` directory keeps its plans
    in the store permanently: there is no later repo commit, so that history is the only record
    those plans will ever have. Measuring "in a store" instead of "in transit" would have exempted
    exactly the population whose reasoning is least recoverable."""
    write_config(ws, 'default = "store"\npublic_roots = ["github.com-personal"]\n')
    plans.main(["install", "--path", str(ws.client)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    plans.main(["new", "permanent", "--path", str(ws.client)])
    plan = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-permanent.md"))
    capsys.readouterr()

    assert plans.main(["commit", str(plan), "--path", str(ws.client)]) == 1
    assert "permanent record" in capsys.readouterr().err

    assert plans.main(["commit", str(plan), "--body", "the reason", "--path", str(ws.client)]) == 0


def test_an_unscoped_plan_is_asked_too_because_nothing_will_absorb_it(ws, capsys):
    """An idea belonging to no repo yet has no absorb ahead of it, so the store commit is its record
    until it graduates. Measured at 70% bodied with a median of 1,146 characters — it behaves like a
    repo-held plan, which is what a permanent record is."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.store, check=True)
    plans.main(["new", "loose-idea", "--unscoped", "--path", str(ws.personal)])
    plan = next((ws.store / "_unscoped").glob("*-loose-idea.md"))
    capsys.readouterr()

    assert plans.main(["commit", str(plan), "--path", str(ws.personal)]) == 1
    assert "permanent record" in capsys.readouterr().err


def test_m_is_the_escape_hatch_for_a_repo_commit_that_wants_no_body(ws, capsys, monkeypatch):
    """The 3% that legitimately carry none. `-m` is deliberately the more expensive thing to type:
    an opt-out cheaper than compliance is the opt-out everyone takes."""
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    monkeypatch.chdir(ws.personal)
    plans.main(["new", "terse", "--path", str(ws.personal)])
    plan = next((ws.personal / "plans").glob("*-terse.md"))
    capsys.readouterr()

    assert plans.main(["commit", str(plan), "-m", "plans: a terse one", "--path", str(ws.personal)]) == 0
    assert "message:   plans: a terse one" in capsys.readouterr().out


def test_rename_carries_both_attachment_directories(ws, capsys, monkeypatch):
    """The reason this is a command rather than a `git mv`. Committed attachments sit in a directory
    named for the stem, and local ones in `<store>/_attachments/<rel>/<stem>/` — which git never
    sees, so nothing would ever report them as orphaned."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    monkeypatch.chdir(ws.personal)
    plans.main(["new", "old-topic", "--path", str(ws.personal)])
    plan = next((ws.personal / "plans").glob("*-old-topic.md"))
    small = ws.home / "small.txt"
    small.write_text("evidence\n", encoding="utf-8")
    big = ws.home / "big.log"
    big.write_text("x" * 2048, encoding="utf-8")
    plans.main(["attach", str(plan), str(small), "--commit", "--path", str(ws.personal)])
    plans.main(["attach", str(plan), str(big), "--local", "--path", str(ws.personal)])
    committed = plan.parent / plan.stem
    local = ws.store / "_attachments" / "github.com-personal" / "agent-skills" / plan.stem
    assert committed.is_dir()
    assert local.is_dir()
    capsys.readouterr()

    assert plans.main(["rename", str(plan), "new-topic", "--path", str(ws.personal)]) == 0
    renamed = next((ws.personal / "plans").glob("*-new-topic.md"))
    assert not plan.exists()
    assert not committed.exists()
    assert not local.exists()
    assert (renamed.parent / renamed.stem / "small.txt").is_file()
    assert (ws.store / "_attachments" / "github.com-personal" / "agent-skills" / renamed.stem / "big.log").is_file()


def test_rename_reports_citations_and_only_rewrites_them_when_told(ws, capsys, monkeypatch):
    """A reference is sometimes better reworded than repointed, and some hits are prose about the
    plan rather than a link to it — so the substitution is a flag, not a default."""
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    monkeypatch.chdir(ws.personal)
    plans.main(["new", "cited", "--path", str(ws.personal)])
    plan = next((ws.personal / "plans").glob("*-cited.md"))
    other = ws.personal / "plans" / "2026-01-01-citer.md"
    other.write_text(f"---\nstatus: idea\n---\n\n# Citer\n\nSee `{plan.name}` for the decision.\n", encoding="utf-8")
    capsys.readouterr()

    assert plans.main(["rename", str(plan), "renamed-topic", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "1 file(s) still cite" in out
    assert plan.name in other.read_text(encoding="utf-8"), "nothing is rewritten without --update-refs"

    # the citation still names the ORIGINAL file, so that is the name --update-refs must find
    back = next((ws.personal / "plans").glob("*-renamed-topic.md"))
    back.rename(plan)
    capsys.readouterr()
    assert plans.main(["rename", str(plan), "final-topic", "--update-refs", "--path", str(ws.personal)]) == 0
    final = next((ws.personal / "plans").glob("*-final-topic.md"))
    assert final.name in other.read_text(encoding="utf-8")
    assert "repointed:" in capsys.readouterr().out


def test_commit_reads_a_rename_as_one_change_rather_than_a_mixed_set(ws, capsys, monkeypatch):
    """A rename reaches `commit` as a deletion and an addition, which the mixed-set refusal would
    reject — correctly by its own logic and uselessly, since a rename is the clearest single change
    there is. Content decides it: the removed path's blob in HEAD against the added path's bytes."""
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    monkeypatch.chdir(ws.personal)
    plans.main(["new", "before", "--path", str(ws.personal)])
    plan = next((ws.personal / "plans").glob("*-before.md"))
    plans.main(["commit", str(plan), "--body", "filed", "--path", str(ws.personal)])
    capsys.readouterr()

    assert plans.main(["rename", str(plan), "after", "--commit", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "renamed:   " in out
    subject = subprocess.run(
        ["git", "log", "-1", "--format=%s"], cwd=ws.personal, capture_output=True, text=True, check=True
    ).stdout
    assert subject.strip() == "plans: rename before to after"


def test_rename_refuses_a_name_another_plan_already_has(ws, capsys, monkeypatch):
    """Two things claiming one name is a merge, not a rename — the same answer `attach` and `new`
    give a collision."""
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    monkeypatch.chdir(ws.personal)
    for topic in ("one", "two"):
        plans.main(["new", topic, "--path", str(ws.personal)])
    plan = next((ws.personal / "plans").glob("*-one.md"))
    capsys.readouterr()

    assert plans.main(["rename", str(plan), "two", "--path", str(ws.personal)]) == 1
    assert "already exists" in capsys.readouterr().err


def test_push_refuses_when_the_outgoing_range_names_a_client(ws, capsys):
    """A push ships commits, so a plan that named a client and was reworded afterwards leaves a
    clean tree behind a dirty history — the case `--mode tree` cannot see."""
    write_config(ws, IGNORING_THE_WORD_CLIENT)
    plans.main(["install", "--path", str(ws.personal)])
    store = ws.store
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=store, check=True)
    remote = ws.home / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    subprocess.run(["git", "remote", "add", "origin", str(remote)], cwd=store, check=True)
    leak = store / "_unscoped" / "2026-01-01-leak.md"
    leak.parent.mkdir(parents=True, exist_ok=True)
    leak.write_text("---\nstatus: idea\n---\n\n# Leak\n\nAbout the team/api work.\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=store, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "leak"], cwd=store, check=True)
    capsys.readouterr()

    assert plans.main(["push", "--path", str(ws.personal)]) == 1
    out = capsys.readouterr().out
    assert "REFUSED" in out
    assert "cannot be taken back" in out


def test_push_reads_an_outgoing_range_no_code_page_can_decode(ws, capsys):
    """The push scan's own `git log -p` went through the same cp1252 decode as `scan` (2026-11-29):
    a plan holding `┐` killed the reader, and a leak after it would have gone unread. The REFUSED
    is what proves the line after the undecodable bytes was actually read."""
    write_config(ws, IGNORING_THE_WORD_CLIENT)
    plans.main(["install", "--path", str(ws.personal)])
    store = ws.store
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=store, check=True)
    remote = ws.home / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    subprocess.run(["git", "remote", "add", "origin", str(remote)], cwd=store, check=True)
    leak = store / "_unscoped" / "2026-01-01-leak.md"
    leak.parent.mkdir(parents=True, exist_ok=True)
    body = "---\nstatus: idea\n---\n\n# Leak\n\n┌─┐ Ținte „ghilimele”\n".encode() + b"caf\xe9\n"
    leak.write_bytes(body + b"About the team/api work.\n")
    subprocess.run(["git", "add", "-A"], cwd=store, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "leak"], cwd=store, check=True)
    capsys.readouterr()

    assert plans.main(["push", "--path", str(ws.personal)]) == 1
    assert "REFUSED" in capsys.readouterr().out


def test_a_push_whose_scan_cannot_read_git_publishes_nothing(ws, capsys, monkeypatch):
    remote = ws.home / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    store = store_with_remote(ws, remote)
    real_git = plans.git

    def log_fails(
        args: list[str], cwd: Path, env: dict[str, str] | None = None, timeout: int = 15, silence_stops: bool = False
    ) -> str | None:
        return None if "-p" in args else real_git(args, cwd, env, timeout, silence_stops)

    monkeypatch.setattr(plans, "git", log_fails)
    capsys.readouterr()

    assert plans.main(["push", "--path", str(ws.personal)]) == 1
    out = capsys.readouterr().out
    assert "nothing was scanned" in out
    branch = git_out(store, "rev-parse", "--abbrev-ref", "HEAD")
    published = subprocess.run(["git", "rev-parse", branch], cwd=remote, capture_output=True, check=False)
    assert published.returncode != 0, "the remote has the branch, so the unscanned push went out"


def test_push_scans_the_outgoing_range_and_pushes_when_it_is_clean(ws, capsys):
    """The 32 of 101 store pushes measured with no scan in the eight calls before them."""
    write_config(ws, IGNORING_THE_WORD_CLIENT)
    plans.main(["install", "--path", str(ws.personal)])
    store = ws.store
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=store, check=True)
    remote = ws.home / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    subprocess.run(["git", "remote", "add", "origin", str(remote)], cwd=store, check=True)
    clean = store / "_unscoped" / "2026-01-01-clean.md"
    clean.parent.mkdir(parents=True, exist_ok=True)
    clean.write_text("---\nstatus: idea\n---\n\n# Clean\n\nNothing private here.\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=store, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "clean"], cwd=store, check=True)
    capsys.readouterr()

    assert plans.main(["push", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "scanned:   clean" in out
    assert "pushed:    ok" in out


def store_with_remote(ws, remote: Path) -> Path:
    """The shareable store, installed, with one commit and `remote` as its only remote."""
    write_config(ws, IGNORING_THE_WORD_CLIENT)
    plans.main(["install", "--path", str(ws.personal)])
    store = ws.store
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=store, check=True)
    subprocess.run(["git", "remote", "add", "origin", str(remote)], cwd=store, check=True)
    commit_store_plan(store, "first")
    return store


def commit_store_plan(store: Path, topic: str) -> None:
    plan = store / "_unscoped" / f"2026-01-01-{topic}.md"
    plan.parent.mkdir(parents=True, exist_ok=True)
    plan.write_text(f"---\nstatus: idea\n---\n\n# {topic}\n", encoding="utf-8")
    subprocess.run(["git", "add", "--", str(plan)], cwd=store, check=True)
    subprocess.run(["git", "commit", "-q", "-m", f"add {topic}"], cwd=store, check=True)


def git_out(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


def test_commit_refuses_what_the_stores_push_would_refuse(ws, capsys, monkeypatch):
    """One commit with a home path kept every session's plans off the remote for an hour on 2026-12-27."""
    monkeypatch.setattr(plans.getpass, "getuser", lambda: "my-user")
    remote = ws.home / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    store = store_with_remote(ws, remote)
    plan = store / "_unscoped" / "2026-01-01-first.md"
    clean, tip = plan.read_text(encoding="utf-8"), git_out(store, "rev-parse", "HEAD")
    commit = ["commit", str(plan), "--path", str(ws.personal), "-m"]
    capsys.readouterr()

    plan.write_text(clean + "\nsource_repo: /home/my-user/plans\n", encoding="utf-8")
    assert plans.main([*commit, "a clean message"]) != 0
    assert "2026-01-01-first.md:7: [my-user]" in "".join(capsys.readouterr())
    plan.write_text(clean + "\nsource_repo: ~/plans\n", encoding="utf-8")
    assert plans.main([*commit, "seen in /home/my-user/plans"]) != 0
    assert git_out(store, "rev-parse", "HEAD") == tip

    assert plans.main([*commit, "a clean message"]) == 0
    assert git_out(store, "rev-parse", "HEAD") != tip


def test_an_old_line_never_stops_an_edit_beside_it(ws, monkeypatch):
    """It is in the history already, so refusing the edit protects nothing."""
    remote = ws.home / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    store = store_with_remote(ws, remote)
    plan = store / "_unscoped" / "2026-01-01-first.md"
    plan.write_text(plan.read_text(encoding="utf-8") + "\nsee /home/my-user/x\n", encoding="utf-8")
    subprocess.run(["git", "commit", "-q", "-am", "old"], cwd=store, check=True)
    monkeypatch.setattr(plans.getpass, "getuser", lambda: "my-user")
    plan.write_text(plan.read_text(encoding="utf-8") + "\nmore\n", encoding="utf-8")
    assert plans.main(["commit", str(plan), "--path", str(ws.personal), "-m", "more"]) == 0


def test_a_plan_filed_from_outside_the_projects_root_carries_no_home_path(ws, tmp_path, monkeypatch):
    """The head office files from the store itself, which lies beside the projects and not among them."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    monkeypatch.setattr(plans.Path, "home", lambda: tmp_path)
    outside = tmp_path / "beside" / "notes"
    outside.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(outside)], check=True)
    assert plans.main(["new", "from-beside", "--for", "github.com-personal/agent-skills", "--path", str(outside)]) == 0
    filed = next((ws.store / "github.com-personal" / "agent-skills").glob("*-from-beside.md"))
    assert "source_repo: ~/beside/notes\n" in filed.read_text(encoding="utf-8")
    assert plans.named_from_home(tmp_path.parent / "elsewhere") == "elsewhere"


def test_push_names_each_outgoing_commit_and_sets_the_upstream_on_a_first_push(ws, capsys):
    """A count alone left the global "name another session's commits before pushing" rule with
    nothing to read on the one documented path for a store push. Observed 2026-09-28: a push
    published a parallel session's commit, and the pusher learned whose it was only afterwards."""
    remote = ws.home / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    store = store_with_remote(ws, remote)
    capsys.readouterr()

    assert plans.main(["push", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "  " + git_out(store, "log", "-1", "--format=%h add first") in out
    assert git_out(store, "rev-parse", "--abbrev-ref", "@{upstream}") == "origin/" + git_out(
        store, "rev-parse", "--abbrev-ref", "HEAD"
    )

    commit_store_plan(store, "second")
    assert plans.main(["push", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "outgoing:  1 commit(s)" in out
    assert "add second" in out
    assert "add first" not in out


def test_push_publishes_the_scanned_tip_not_a_commit_landing_after_the_scan(ws, capsys, monkeypatch):
    """Every session commits into one store, and a bare `git push` publishes whatever HEAD is when
    it runs — so a commit landing between the scan and the push went out unscanned. Found
    2026-09-28 reading the code after a push failed in exactly that window."""
    remote = ws.home / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    store = store_with_remote(ws, remote)
    scanned_tip = git_out(store, "rev-parse", "HEAD")
    real_scan = plans.scan_text

    def scan_then_race(text, terms):
        commit_store_plan(store, "racing")  # another session, mid-push
        return real_scan(text, terms)

    monkeypatch.setattr(plans, "scan_text", scan_then_race)
    capsys.readouterr()

    assert plans.main(["push", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    branch = git_out(store, "rev-parse", "--abbrev-ref", "HEAD")
    assert git_out(remote, "rev-parse", branch) == scanned_tip
    assert "1 commit(s) landed after the scan and stay local" in out


def test_a_failed_push_prints_what_git_said(ws, capsys):
    """`FAILED` alone left the cause of a real store push failure to guesswork, 2026-09-28."""
    store = store_with_remote(ws, ws.home / "no-such-remote.git")
    del store
    capsys.readouterr()

    assert plans.main(["push", "--path", str(ws.personal)]) == 1
    out = capsys.readouterr().out
    assert "FAILED:" in out
    assert "no-such-remote.git" in out.split("FAILED:", 1)[1]


# --------------------------------------------------------------------------------------------
# migration


LEGACY = """\
# Old design notes

[DECISION: SQLite over Postgres — one file, no server, and one row a minute of write volume]

Confirmed live 2026-03-04: the nightly job took 41 seconds against 900k rows.

[PITFALL: the ORM's Numeric type silently truncates past ten significant digits]

Ordinary prose describing how the loop was written, which nobody needs to keep.
"""

LOOSE = """\
[DEFERRED: the backfill for rows written before this year]

Measured 2026-05-19: 1.2 GB of history, so the backfill is an hour of wall clock.
"""


def migrate_repo(ws, monkeypatch) -> Path:
    """A personal repo routed to its own `plans/`, holding one tracked legacy doc and one untracked
    scratch file — the two source kinds whose deletion verdicts differ.

    `chdir` into it, because `migrate start` writes a plan and therefore carries the same
    foreign-repo guard `new` does: with the suite's cwd left at the real repo, every call here
    would be refused as a write into a tree this session is not in — which is the guard working."""
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    commit(ws.personal, "DESIGN.md", LEGACY)
    (ws.personal / "TODO.md").write_text(LOOSE, encoding="utf-8")
    monkeypatch.chdir(ws.personal)
    return ws.personal


def consolidated(plan: Path, *, dropping: str = "") -> None:
    """Stand in for the agent's rewrite: the plan as it looks once the carried block is worked in."""
    plan.write_text(
        "---\nstatus: planned\nupdated: 2026-09-22\nmigrated_from: [DESIGN.md, TODO.md]\n---\n\n"
        "# Storage consolidation\n\n## Context\n\n"
        "[DECISION: SQLite over Postgres — one file, no server, and one row a minute of write volume]\n\n"
        "Confirmed live 2026-03-04: the nightly job took 41 seconds against 900k rows.\n\n"
        "[PITFALL: the ORM's Numeric type silently truncates past ten significant digits]\n\n"
        "[DEFERRED: the backfill for rows written before this year]\n\n"
        "Measured 2026-05-19: 1.2 GB of history, so the backfill is an hour of wall clock.\n"
        + (f"\n## Deliberately dropped\n\n- {dropping}\n" if dropping else ""),
        encoding="utf-8",
    )


def test_migrate_start_carries_every_source_in_verbatim(ws, capsys, monkeypatch):
    """The lossy summary is the failure mode, and it is silent. An agent editing content already in
    front of it can delete a paragraph on purpose; one recalling content it read earlier can lose a
    paragraph without ever knowing it existed."""
    repo = migrate_repo(ws, monkeypatch)

    argv = ["migrate", "start", "storage", "--no-ledger", "--from", "DESIGN.md", "TODO.md", "--path", str(repo)]
    assert plans.main(argv) == 0
    plan = next((repo / "plans").glob("*-storage.md"))
    text = plan.read_text(encoding="utf-8")
    assert "migrated_from: [DESIGN.md, TODO.md]" in text
    assert "Ordinary prose describing how the loop was written" in text, "verbatim means verbatim"
    assert plans.CARRIED_BEGIN in text
    assert plans.CARRIED_END in text


def test_migrate_check_ignores_the_carried_block_it_wrote(ws, capsys, monkeypatch):
    """A check comparing the sources against a file that still holds them verbatim would pass by
    construction — the failure it exists to catch would be invisible while it was happening."""
    repo = migrate_repo(ws, monkeypatch)
    plans.main(["migrate", "start", "storage", "--no-ledger", "--from", "DESIGN.md", "TODO.md", "--path", str(repo)])
    plan = next((repo / "plans").glob("*-storage.md"))
    capsys.readouterr()

    assert plans.main(["migrate", "check", str(plan), "--path", str(repo)]) == 1
    out = capsys.readouterr().out
    assert "5 unaccounted" in out
    assert "SQLite over Postgres" in out
    assert "the verbatim block is still in the file" in out


def test_migrate_check_passes_on_a_rewrite_that_rewords_but_keeps(ws, capsys, monkeypatch):
    """Rewording is the job, so prose is not gated; the tags and the dated evidence are."""
    repo = migrate_repo(ws, monkeypatch)
    plans.main(["migrate", "start", "storage", "--no-ledger", "--from", "DESIGN.md", "TODO.md", "--path", str(repo)])
    plan = next((repo / "plans").glob("*-storage.md"))
    consolidated(plan)
    capsys.readouterr()

    assert plans.main(["migrate", "check", str(plan), "--path", str(repo)]) == 0
    assert "every gated item is carried" in capsys.readouterr().out


def test_migrate_check_catches_a_decision_the_rewrite_dropped(ws, capsys, monkeypatch):
    """The whole point. A consolidation that loses a DECISION is the failure, and it looks finished."""
    repo = migrate_repo(ws, monkeypatch)
    plans.main(["migrate", "start", "storage", "--no-ledger", "--from", "DESIGN.md", "TODO.md", "--path", str(repo)])
    plan = next((repo / "plans").glob("*-storage.md"))
    consolidated(plan)
    plan.write_text(
        plan.read_text(encoding="utf-8").replace(
            "[DECISION: SQLite over Postgres — one file, no server, and one row a minute of write volume]\n\n", ""
        ),
        encoding="utf-8",
    )
    capsys.readouterr()

    assert plans.main(["migrate", "check", str(plan), "--path", str(repo)]) == 1
    out = capsys.readouterr().out
    assert "1 unaccounted" in out
    assert "SQLite over Postgres" in out


def test_a_dropped_item_counts_as_accounted_for_when_the_plan_says_so(ws, capsys, monkeypatch):
    """The escape hatch is a section rather than a flag, so the decision stays in the file where the
    next reader finds it instead of in a command line nobody kept."""
    repo = migrate_repo(ws, monkeypatch)
    plans.main(["migrate", "start", "storage", "--no-ledger", "--from", "DESIGN.md", "TODO.md", "--path", str(repo)])
    plan = next((repo / "plans").glob("*-storage.md"))
    consolidated(plan, dropping="")
    text = plan.read_text(encoding="utf-8").replace(
        "Measured 2026-05-19: 1.2 GB of history, so the backfill is an hour of wall clock.\n", ""
    )
    plan.write_text(text, encoding="utf-8")
    capsys.readouterr()
    assert plans.main(["migrate", "check", str(plan), "--path", str(repo)]) == 1
    capsys.readouterr()

    plan.write_text(
        text + "\n## Deliberately dropped\n\n- The 2026-05-19 measurement of 1.2 GB of history and an hour of\n"
        "  backfill wall clock: superseded, the table was pruned and the figure would mislead.\n",
        encoding="utf-8",
    )
    assert plans.main(["migrate", "check", str(plan), "--path", str(repo)]) == 0


def test_migrate_finish_refuses_while_the_carried_block_is_there(ws, capsys, monkeypatch):
    """The block's presence is the signal that the rewrite has not happened, and `finish` is the
    step that offers to delete the originals."""
    repo = migrate_repo(ws, monkeypatch)
    plans.main(["migrate", "start", "storage", "--no-ledger", "--from", "DESIGN.md", "TODO.md", "--path", str(repo)])
    plan = next((repo / "plans").glob("*-storage.md"))
    capsys.readouterr()

    assert plans.main(["migrate", "finish", str(plan), "--path", str(repo)]) == 1
    assert "still holds its carried block" in capsys.readouterr().err


def test_migrate_finish_refuses_to_delete_sources_it_cannot_account_for(ws, capsys, monkeypatch):
    """Deleting an untracked source is the one irreversible step in the procedure, so the gate runs
    before the offer rather than after it."""
    repo = migrate_repo(ws, monkeypatch)
    plans.main(["migrate", "start", "storage", "--no-ledger", "--from", "DESIGN.md", "TODO.md", "--path", str(repo)])
    plan = next((repo / "plans").glob("*-storage.md"))
    plan.write_text(
        "---\nstatus: planned\nupdated: 2026-09-22\nmigrated_from: [DESIGN.md, TODO.md]\n---\n\n"
        "# Storage consolidation\n\n## Context\n\nWe decided to use a database.\n",
        encoding="utf-8",
    )
    capsys.readouterr()

    assert plans.main(["migrate", "finish", str(plan), "--path", str(repo)]) == 1
    err = capsys.readouterr().err
    assert "carried nowhere" in err
    assert (repo / "TODO.md").exists(), "a refused finish must not have deleted anything"


def test_migrate_finish_offers_both_source_kinds_and_deletes_only_on_request(ws, capsys, monkeypatch):
    """An untracked source is the only copy; a tracked one is recoverable from the same history the
    plan now sits in. Both are offered here, and neither goes without being asked for."""
    repo = migrate_repo(ws, monkeypatch)
    plans.main(["migrate", "start", "storage", "--no-ledger", "--from", "DESIGN.md", "TODO.md", "--path", str(repo)])
    plan = next((repo / "plans").glob("*-storage.md"))
    consolidated(plan)
    capsys.readouterr()

    assert plans.main(["migrate", "finish", str(plan), "--path", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "may be deleted  DESIGN.md" in out
    assert "may be deleted  TODO.md" in out
    assert "That is the user's call" in out
    assert (repo / "DESIGN.md").exists()
    assert (repo / "TODO.md").exists()

    assert plans.main(["migrate", "finish", str(plan), "--delete-sources", "--path", str(repo)]) == 0
    assert not (repo / "DESIGN.md").exists()
    assert not (repo / "TODO.md").exists()
    subject = subprocess.run(
        ["git", "log", "-1", "--format=%s"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout
    assert subject.strip() == "plans: consolidate one source into storage"


def test_a_tracked_source_is_not_offered_when_the_plan_landed_in_the_store(ws, capsys, monkeypatch):
    """The repo's history would hold a deletion pointing at nothing while the store holds a plan the
    repo cannot see — one lifecycle across two histories, which is what "absorb before retiring"
    exists to prevent."""
    write_config(ws, 'public_roots = ["github.com-personal"]\n[roots]\n"github.com-personal" = "store"\n')
    repo = ws.personal
    commit(repo, "DESIGN.md", LEGACY)
    (repo / "TODO.md").write_text(LOOSE, encoding="utf-8")
    monkeypatch.chdir(repo)
    plans.main(["migrate", "start", "storage", "--no-ledger", "--from", "DESIGN.md", "TODO.md", "--path", str(repo)])
    plan = next((ws.store / "github.com-personal" / "agent-skills").glob("*-storage.md"))
    consolidated(plan)
    capsys.readouterr()

    assert plans.main(["migrate", "finish", str(plan), "--path", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "keep            DESIGN.md" in out
    assert "split one lifecycle across two histories" in out
    assert "may be deleted  TODO.md" in out


def test_migrate_refuses_a_source_in_another_repository(ws):
    """`finish` offers to delete these, and a delete in a tree another session is holding is silent
    by construction — the same boundary every other command here draws."""
    write_config(ws, '[roots]\n"github.com-personal" = "repo"\n')
    foreign = ws.client / "NOTES.md"
    foreign.write_text("# theirs\n", encoding="utf-8")

    argv = ["migrate", "start", "storage", "--no-ledger", "--from", str(foreign), "--path", str(ws.personal)]
    assert plans.main(argv) == 1


def test_migrate_reads_a_source_back_out_of_history_when_it_is_already_gone(ws, capsys, monkeypatch):
    """No manifest file: the comparison reads the sources live, so it cannot go stale — and a source
    deleted between `start` and `check` is read out of `HEAD` rather than treated as empty."""
    repo = migrate_repo(ws, monkeypatch)
    plans.main(["migrate", "start", "storage", "--no-ledger", "--from", "DESIGN.md", "TODO.md", "--path", str(repo)])
    plan = next((repo / "plans").glob("*-storage.md"))
    consolidated(plan)
    (repo / "DESIGN.md").unlink()
    capsys.readouterr()

    assert plans.main(["migrate", "check", str(plan), "--path", str(repo)]) == 0
    assert "sources:   2" in capsys.readouterr().out


def test_migrate_says_which_source_it_cannot_read_rather_than_passing(ws, capsys, monkeypatch):
    """An unreadable source is reported, never quietly counted as having nothing in it — that would
    turn the one command whose job is detecting loss into a way of hiding it."""
    repo = migrate_repo(ws, monkeypatch)
    plans.main(["migrate", "start", "storage", "--no-ledger", "--from", "TODO.md", "--path", str(repo)])
    plan = next((repo / "plans").glob("*-storage.md"))
    (repo / "TODO.md").unlink()
    capsys.readouterr()

    assert plans.main(["migrate", "check", str(plan), "--path", str(repo)]) == 1
    assert "neither on disk nor in any history" in capsys.readouterr().err


def test_consolidating_plans_names_their_destination_before_deleting_them(ws, capsys, monkeypatch):
    """Step 4 of the retirement procedure, run deterministically: add-and-delete in one commit means
    the section naming the destination is never in any history at all."""
    repo = migrate_repo(ws, monkeypatch)
    older = repo / "plans" / "2026-09-01-older.md"
    older.parent.mkdir(parents=True, exist_ok=True)
    older.write_text(
        "---\nstatus: idea\nupdated: 2026-09-01\n---\n\n# Older\n\n[DECISION: keep the retry budget at three]\n",
        encoding="utf-8",
    )
    assert plans.main(["commit", str(older), "--body", "the older plan", "--path", str(repo)]) == 0
    argv = [
        "migrate",
        "start",
        "merged",
        "--no-ledger",
        "--from",
        older.relative_to(repo).as_posix(),
        "--path",
        str(repo),
    ]
    assert plans.main(argv) == 0
    plan = next((repo / "plans").glob("*-merged.md"))
    plan.write_text(
        f"---\nstatus: planned\nupdated: 2026-09-22\nmigrated_from: [{older.relative_to(repo).as_posix()}]\n---\n\n"
        "# Merged\n\n## Context\n\n[DECISION: keep the retry budget at three]\n",
        encoding="utf-8",
    )
    capsys.readouterr()

    assert plans.main(["migrate", "finish", str(plan), "--delete-sources", "--path", str(repo)]) == 0
    assert not older.exists()
    subjects = subprocess.run(
        ["git", "log", "-2", "--format=%s"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.split("\n")
    assert "consolidate one source into merged" in subjects[0]
    assert "name where merged took its content from" in subjects[1]
    marked = subprocess.run(
        ["git", "show", f"HEAD~1:{older.relative_to(repo).as_posix()}"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "## Migrated to" in marked, "the destination must be recorded in a commit of its own"


def said_by_user(content: object, **extra: object) -> dict[str, object]:
    return {"type": "user", "timestamp": "2026-09-29T10:00:00Z", "message": {"content": content}, **extra}


def sent_mid_turn(text: str) -> dict[str, object]:
    return {"type": "queue-operation", "operation": "enqueue", "timestamp": "2026-09-29T10:05:00Z", "content": text}


def claude_transcript_entries() -> list[dict[str, object]]:
    """One of each thing that arrives where the user's words do, and only three of them are the user.

    The hand-back frame is the real one, from the 2026-09-29 session that built this; it was counted
    as the user speaking mid-turn by `session-harvest` until that same day.
    """
    user, queued = said_by_user, sent_mid_turn
    return [
        user("<command-name>/clear</command-name>"),
        user("<local-command-caveat>noise</local-command-caveat>", isMeta=True),
        user("keep the depth, the summaries lose everything<system-reminder>ignore me</system-reminder>"),
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "id": "ask1", "name": "AskUserQuestion", "input": {}},
                    {"type": "tool_use", "id": "w1", "name": "Write", "input": {"file_path": "/elsewhere/notes.md"}},
                ]
            },
        },
        user(
            [
                {
                    "type": "tool_result",
                    "tool_use_id": "ask1",
                    "content": 'Your questions have been answered: "When?"="Both"',
                }
            ]
        ),
        queued("and check it against the repo too"),
        queued('<agent-message from="a1">\n[Subagent hand-back] The text below is the final report of a subagent.'),
        queued("<task-notification>\n<task-id>x</task-id>\n</task-notification>"),
    ]


def write_jsonl(path: Path, entries: list[dict[str, object]]) -> Path:
    path.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")
    return path


def test_migrate_start_refuses_without_a_conversation_ledger(ws, capsys, monkeypatch):
    """The conversation is the one input with no other copy, and a sentence saying it was the agent's
    to write is what existed before — consolidations on three harnesses carried the files and nothing
    that was said, reported 2026-09-29. So skipping it is a flag on the command line, not a default."""
    repo = migrate_repo(ws, monkeypatch)
    assert plans.main(["migrate", "start", "storage", "--from", "DESIGN.md", "--path", str(repo)]) == 1
    assert "--ledger <name>" in capsys.readouterr().err, "with no session id, it asks for a name"

    assert (
        plans.main(["migrate", "start", "storage", "--ledger", "s1", "--from", "DESIGN.md", "--path", str(repo)]) == 1
    )
    err = capsys.readouterr().err
    assert "no conversation ledger" in err
    assert "migrate ledger" in err
    assert "--no-ledger" in err
    assert not list((repo / "plans").glob("*-storage.md")), "a refused start writes nothing"


def test_note_files_each_kind_under_its_heading_as_a_tagged_line(ws, capsys):
    """Tagged at the moment it is written, so the line is already in the form the plan convention and
    the gate both read, and every heading exists from the first note so an empty one means 'none'."""
    assert plans.main(["note", "decision", "SQLite over Postgres, one file and no server", "--ledger", "s1"]) == 0
    assert plans.main(["note", "failed", "uv run --with passed because the venv was active", "--ledger", "s1"]) == 0
    ledger = ws.home / ".local" / "state" / "plan-conveyor" / "ledgers" / "s1.md"
    text = ledger.read_text(encoding="utf-8")
    assert "- [DECISION: SQLite over Postgres, one file and no server]" in text
    assert "- uv run --with passed because the venv was active" in text
    for heading, _, _ in plans.LEDGER_SECTIONS:
        assert f"## {heading}" in text
    decisions = text.index("## Decisions")
    assert decisions < text.index("[DECISION: SQLite") < text.index("## Pitfalls hit")


def test_migrate_ledger_writes_in_only_what_the_user_said(ws, capsys, tmp_path):
    """Three populations are the user — a turn, a message typed mid-turn, an AskUserQuestion answer —
    and everything else arriving in the same places is not: wrappers, notifications, reminders, and a
    subagent's report, which the harness itself frames as not a message from the user."""
    transcript = write_jsonl(tmp_path / "t.jsonl", claude_transcript_entries())
    argv = ["migrate", "ledger", "s1", "--transcript", str(transcript), "--json", "--path", str(ws.personal)]
    assert plans.main(argv) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["user_messages"] == 3
    text = Path(payload["ledger"]).read_text(encoding="utf-8")
    assert "keep the depth, the summaries lose everything" in text
    assert "ignore me" not in text
    assert '"When?"="Both"' in text
    assert "and check it against the repo too" in text
    assert "Subagent hand-back" not in text
    assert "task-notification" not in text
    assert "/clear" not in text
    assert "`/elsewhere/notes.md`" in text
    assert "Decisions — what was chosen, what it beat, and why" in payload["empty_sections"]


def made_up_exchange() -> list[dict[str, object]]:
    """A person, a person mid-turn, another session, and a compaction summary. Only the first two are the user's."""
    human, peer = {"kind": "human"}, {"kind": "peer"}
    roof = '<cross-session-message from="pipe" from-name="other">\nThe roof should be red.\n</cross-session-message>'

    def enqueue(text: str, at: str) -> dict[str, object]:
        return {"type": "queue-operation", "operation": "enqueue", "timestamp": at, "content": text}

    def attached(text: str, at: str, origin: dict[str, str]) -> dict[str, object]:
        attachment = {"type": "queued_command", "prompt": text, "commandMode": "prompt", "origin": origin}
        return {"type": "attachment", "timestamp": at, "attachment": attachment}

    def turn(text: str, at: str, **more: object) -> dict[str, object]:
        return {"type": "user", "timestamp": at, "message": {"role": "user", "content": text}, **more}

    return [
        turn("Paint the door blue.", "2026-12-01T08:00:00Z", origin=human),
        enqueue("Make the window green too.", "2026-12-01T08:02:00Z"),
        attached("Make the window green too.", "2026-12-01T08:02:05Z", human),
        enqueue(roof, "2026-12-01T08:03:00Z"),
        attached(roof, "2026-12-01T08:03:05Z", peer),
        turn("Continued: the user wants a blue door.", "2026-12-01T08:04:00Z", isCompactSummary=True),
    ]


def test_migrate_ledger_never_takes_another_sessions_words_for_the_users():
    task = "Build it.\n\n---\nYou are at the root of your repo. Work here, and change no directory."
    entries = [said_by_user(task, origin={"kind": "human"}), *made_up_exchange()]

    said = plans.transcript_user_messages(entries)

    assert sorted((one.kind, one.text.splitlines()[0]) for one in said) == [
        ("mid-turn", "Make the window green too."),
        ("task", "Build it."),
        ("user", "Paint the door blue."),
    ]


def test_the_ledger_is_gated_carried_and_kept_beside_the_plan(ws, capsys, monkeypatch, tmp_path):
    """The whole path. A decision noted during the session must reach the plan or be named as dropped;
    the user's verbatim words are evidence, not gated, and survive whole in the attached ledger; and
    `finish` keeps the ledger rather than offering it for deletion, decided with the user 2026-09-29."""
    repo = migrate_repo(ws, monkeypatch)
    plans.main(
        [
            "note",
            "decision",
            "ledger kept as an attachment, not deleted, because nothing else holds it",
            "--ledger",
            "s1",
        ]
    )
    plans.main(["note", "question", "none", "--ledger", "s1"])
    transcript = write_jsonl(tmp_path / "t.jsonl", claude_transcript_entries())
    plans.main(["migrate", "ledger", "s1", "--transcript", str(transcript), "--path", str(repo)])
    assert plans.main(["migrate", "start", "storage", "--ledger", "s1", "--from", "TODO.md", "--path", str(repo)]) == 0
    plan = next((repo / "plans").glob("*-storage.md"))
    assert "ledger: s1" in plan.read_text(encoding="utf-8")
    assert "Carried from the conversation ledger" in plan.read_text(encoding="utf-8")

    body = (
        "---\nstatus: planned\nupdated: 2026-09-22\nmigrated_from: [TODO.md]\nledger: s1\n---\n\n"
        "# Storage\n\n## Context\n\n[DEFERRED: the backfill for rows written before this year]\n\n"
        "Measured 2026-05-19: 1.2 GB of history, so the backfill is an hour of wall clock.\n"
    )
    plan.write_text(body, encoding="utf-8")
    capsys.readouterr()
    assert plans.main(["migrate", "check", str(plan), "--path", str(repo)]) == 1
    out = capsys.readouterr().out
    assert "1 unaccounted" in out, "only the noted decision is missing; user messages are not gated"
    assert "ledger kept as an attachment" in out

    plan.write_text(
        body + "\n[DECISION: ledger kept as an attachment, not deleted, because nothing else holds it]\n",
        encoding="utf-8",
    )
    assert plans.main(["migrate", "finish", str(plan), "--path", str(repo)]) == 0
    out = capsys.readouterr().out
    attached = plan.parent / plan.stem / plans.LEDGER_ATTACHMENT
    assert attached.is_file()
    assert "keep the depth, the summaries lose everything" in attached.read_text(encoding="utf-8")
    assert not (ws.home / ".local" / "state" / "plan-conveyor" / "ledgers" / "s1.md").exists()
    assert "the conversation ledger" in out
    assert "may be deleted  TODO.md" in out
    assert "ledger" not in out.split("may be deleted")[1], "the ledger is never offered for deletion"

    assert plans.main(["migrate", "check", str(plan), "--path", str(repo)]) == 0, "the attached copy still checks"
    assert plans.main(["migrate", "finish", str(plan), "--delete-sources", "--path", str(repo)]) == 0
    assert "plans.py commit" in capsys.readouterr().out, "an untracked source leaves nothing to commit but the plan"
    assert plans.main(["commit", str(plan), "--body", "the consolidated plan", "--path", str(repo)]) == 0
    committed = subprocess.run(
        ["git", "show", "--name-only", "--format=", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout
    assert f"{plan.stem}/{plans.LEDGER_ATTACHMENT}" in committed, "the ledger goes in with the plan"


def test_commit_refuses_paths_that_span_two_repositories(ws, capsys):
    """One commit cannot span two repositories, and the failure to catch it would be a git error
    naming a path outside the repo rather than the reason. The two stores are the realistic pair:
    the tiered split puts a client plan in one and a personal plan in the other."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    plans.main(["new", "client-side", "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    plans.main(["new", "loose-idea", "--unscoped", "--path", str(ws.personal)])
    capsys.readouterr()
    sensitive_plan = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-client-side.md"))
    shareable_plan = next((ws.store / "_unscoped").glob("*-loose-idea.md"))

    argv = ["commit", str(sensitive_plan), str(shareable_plan), "-m", "both", "--path", str(ws.personal)]
    assert plans.main(argv) == 1
    assert "different repositories" in capsys.readouterr().err


def test_commit_says_a_path_is_gone_because_absorb_took_it_not_because_you_deleted_it(ws, capsys):
    """The race the note exists for. `session-harvest` step 2 tells a session that finds its topic
    already owned to append to the existing plan, and when that plan is in the store the sequence is
    Edit then commit. Between them another session can absorb the file, so the commit carries a pure
    deletion under a message announcing an addition. Confirmed 2026-09-04: 76 deletions, 0
    insertions, and establishing that the content had survived took eight minutes of reading the
    target repo because nothing in either tool's output said where it went."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    plans.main(["new", "shared-subject", "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    capsys.readouterr()
    filed = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-shared-subject.md"))
    assert plans.main(["commit", str(filed), "--body", "the reason", "--path", str(ws.personal)]) == 0
    capsys.readouterr()

    # What a parallel session's `absorb --apply` leaves behind: the file in the target repo's own
    # plans/, committed there, and gone from the store.
    absorbed = ws.client / "plans" / filed.name
    absorbed.parent.mkdir(parents=True, exist_ok=True)
    absorbed.write_text(filed.read_text(encoding="utf-8"), encoding="utf-8")
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.client, check=True)
    subprocess.run(["git", "add", "--", str(absorbed.relative_to(ws.client))], cwd=ws.client, check=True)
    subprocess.run(["git", "commit", "-qm", "absorbed"], cwd=ws.client, check=True)
    filed.unlink()

    assert plans.main(["commit", str(filed), "-m", "api: a second sample", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "(removed)" in out
    assert "absorbed, not because you deleted it" in out
    assert str(absorbed) in out


def test_a_plain_retirement_gets_no_absorbed_note(ws, capsys):
    """The other half of the distinction, and the reason the note resolves a destination rather than
    printing on any absence: a retirement deletes the file on purpose, and telling that session its
    plan was absorbed would be the confident wrong report the note exists to prevent."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.sensitive, check=True)
    plans.main(["new", "ordinary", "--for", "client.com-bitbucket/team/api", "--path", str(ws.personal)])
    capsys.readouterr()
    plan = next((ws.sensitive / "client.com-bitbucket" / "team" / "api").glob("*-ordinary.md"))
    assert plans.main(["commit", str(plan), "--body", "the reason", "--path", str(ws.personal)]) == 0
    capsys.readouterr()
    plan.unlink()

    assert plans.main(["commit", str(plan), "-m", "retire it", "--path", str(ws.personal)]) == 0
    out = capsys.readouterr().out
    assert "(removed)" in out
    assert "absorbed" not in out


def _absorbed_here_but_not_committed_in_the_store(ws: Workspace, capsys) -> tuple[str, Path]:
    """The state every absorption leaves: the plan committed in this repo, gone from the store's
    working tree, and the store's deletion not yet committed."""
    write_config(ws, REPO_PLANS)
    plans.main(["install", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.store, check=True)
    capsys.readouterr()
    rel = "github.com-personal/agent-skills/2026-09-12-adopt-the-shared-docs-generator.md"
    filed = plan(ws.store / "github.com-personal" / "agent-skills", Path(rel).name, "status: idea\nupdated: 2026-09-12")
    subprocess.run(["git", "add", "--", rel], cwd=ws.store, check=True)
    subprocess.run(["git", "commit", "-qm", "filed"], cwd=ws.store, check=True)
    absorbed = plan(ws.personal / "plans", filed.name, "status: idea\nupdated: 2026-09-12")
    subprocess.run(["git", "add", "--", f"plans/{filed.name}"], cwd=ws.personal, check=True)
    subprocess.run(["git", "commit", "-qm", "absorbed"], cwd=ws.personal, check=True)
    filed.unlink()
    return rel, absorbed


def _head(repo: Path) -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout


def test_commit_resolves_a_store_relative_path_in_the_store_not_by_basename_here(ws, capsys, monkeypatch):
    """Confirmed 2026-09-12 from a `power-user-linux-setup` session following `absorb`'s own closing
    instruction: the store-relative path fell through to `locate`, which matched the absorbed copy's
    basename in the session's own repo, and `commit` reported `committed: 075f98407862` there — an
    empty commit in the wrong repository, with the store's deletion still uncommitted. Every line of
    output was true about a commit that changed nothing, so the caller believed it.

    A path is resolved against the working directory and then against each store, and never by its
    basename; the store is the repository an absorption's removal belongs to."""
    rel, _ = _absorbed_here_but_not_committed_in_the_store(ws, capsys)
    before = _head(ws.personal)
    monkeypatch.chdir(ws.personal)

    assert plans.main(["commit", rel, "-m", "absorbed into agent-skills", "--path", str(ws.personal)]) == 0

    out = capsys.readouterr().out
    assert f"in {ws.store}" in out
    assert "(removed)" in out
    assert _head(ws.personal) == before, "nothing may be committed in the repo that merely shares a basename"
    removed = subprocess.run(
        ["git", "show", "--name-status", "--format=", "HEAD"], cwd=ws.store, capture_output=True, text=True, check=True
    ).stdout.split()
    assert removed == ["D", rel]


def test_commit_help_says_a_store_relative_path_needs_no_path_flag(capsys):
    """Confirmed 2026-09-13 in `repo-tasks`: a session that could not commit a store removal read
    `commit --help`, saw only `--path`, was refused by it, and fell back to raw git. The help is where
    the caller looks, so the spelling that works has to be stated there."""
    with pytest.raises(SystemExit):
        plans.main(["commit", "--help"])
    help_text = " ".join(capsys.readouterr().out.split())
    assert "relative to a store as absorb prints them" in help_text
    assert "needs no --path" in help_text


def test_commit_refuses_a_path_it_cannot_find_rather_than_guessing_by_basename(ws, capsys, monkeypatch):
    """The fallback that produced the empty commit, closed at the argument's shape: a path containing
    a separator names a location, so one that resolves nowhere is an error, not a filename search."""
    _, absorbed = _absorbed_here_but_not_committed_in_the_store(ws, capsys)
    before = _head(ws.personal)
    monkeypatch.chdir(ws.personal)

    wrong = f"github.com-personal/some-other-repo/{absorbed.name}"
    assert plans.main(["commit", wrong, "-m", "x", "--path", str(ws.personal)]) == 1

    assert "never by its basename" in capsys.readouterr().err
    assert _head(ws.personal) == before


def test_commit_refuses_an_empty_commit(ws, capsys):
    """`commit_paths` builds the commit with `commit-tree`, which — unlike `git commit` — records an
    empty tree change without complaint. That is why the wrong-repository commit above was empty
    rather than an error; no legitimate plan commit is empty, so it is refused outright."""
    write_config(ws, REPO_PLANS)
    already = plan(ws.personal / "plans", "2026-09-12-clean.md", "status: idea\nupdated: 2026-09-12")
    subprocess.run(["git", "add", "--", "plans/2026-09-12-clean.md"], cwd=ws.personal, check=True)
    subprocess.run(["git", "commit", "-qm", "clean"], cwd=ws.personal, check=True)
    before = _head(ws.personal)

    assert plans.main(["commit", str(already), "-m", "nothing to say", "--path", str(ws.personal)]) == 1

    assert "nothing to commit" in capsys.readouterr().err
    assert _head(ws.personal) == before


def test_commit_still_refuses_a_name_that_never_existed(ws, capsys):
    """The deleted-plan lookup must not turn a typo into a confusing git error. It resolves a *path*
    git still knows at HEAD and nothing else; a path found nowhere is refused, and a bare name
    falls through to `locate`, which refuses in its own words."""
    write_config(ws, TIERED)
    plans.main(["install", "--path", str(ws.personal)])
    capsys.readouterr()

    assert plans.main(["commit", "plans/2026-01-01-never-existed.md", "--path", str(ws.personal)]) == 1
    assert "no plan at" in capsys.readouterr().err
    assert plans.main(["commit", "2026-01-01-never-existed.md", "--path", str(ws.personal)]) == 1
    assert "no plan named" in capsys.readouterr().err


# --------------------------------------------------------------------------------------------
# store permissions


@pytest.mark.skipif(os.name == "nt", reason="a POSIX mode is accepted and ignored on Windows, by design")
def test_install_creates_stores_unreadable_by_other_accounts(ws, capsys):
    """A free default, not a protection anything relies on.

    Measured 2026-09-03, every store was created at the umask default — 775 on a 002 machine, under
    a $HOME at 755 that gates nothing. Passing the mode costs nothing to fix that: a umask can only
    narrow it, and Windows ignores the argument, so there is no branch and no capability test.

    Nothing checks it afterwards. That check existed for one day and was removed 2026-09-04 when the
    corpus adopted a single-user Linux assumption: on such a machine there is no other human to
    protect against, and on Windows the check fired on a concept that does not exist there.
    """
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')

    assert plans.main(["install"]) == 0
    capsys.readouterr()

    for store in (ws.store, ws.sensitive):
        assert store.stat().st_mode & 0o777 == 0o700, f"{store} must not be readable by other accounts"


# --------------------------------------------------------------------------------------------
# retirement warns about work that was never published


def _commit_all(root: Path, message: str) -> None:
    for argv in (["git", "add", "-A"], ["git", "commit", "-qm", message]):
        subprocess.run(argv, cwd=root, check=True, capture_output=True)


def _repo_with_upstream(ws) -> Path:
    """A repo whose branch tracks a real bare remote, which is what `@{upstream}` needs to resolve.

    `make_repo` already points `origin` at an unreachable example.com URL, which is right for every
    other test here and useless for this one — nothing can be pushed to it, so no branch ever gets
    an upstream. Repointed at a bare repo on disk.
    """
    repo, remote = ws.personal, ws.projects / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True, capture_output=True)
    (repo / "README.md").write_text("seed\n", encoding="utf-8")
    _commit_all(repo, "seed")
    subprocess.run(["git", "remote", "set-url", "origin", str(remote)], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "push", "-q", "-u", "origin", "HEAD"], cwd=repo, check=True, capture_output=True)
    return repo


def test_refs_warns_when_the_plans_repo_has_unpushed_commits(ws, capsys):
    """`set-status` gates `landed` on open tags and on nothing about whether the work is published,
    while `landed` is the status that precedes deletion — so a plan can be landed and retired with
    the change still unpushed. The change is then not in the product and the reason for it is gone.
    Checked at retirement rather than gated at `landed`, because deletion is the irreversible step."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    repo = _repo_with_upstream(ws)
    plan(repo / "plans", "2026-01-01-done.md", "status: landed\nupdated: 2026-01-01")
    _commit_all(repo, "the work this plan explains")

    assert plans.main(["refs", "plans/2026-01-01-done.md", "--path", str(repo)]) == 0
    out = capsys.readouterr().out

    assert "1 unpushed commit" in out
    assert "the reason for it is gone" in out


def test_refs_is_quiet_once_the_work_is_pushed(ws, capsys):
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    repo = _repo_with_upstream(ws)
    plan(repo / "plans", "2026-01-01-done.md", "status: landed\nupdated: 2026-01-01")
    _commit_all(repo, "the work this plan explains")
    subprocess.run(["git", "push", "-q"], cwd=repo, check=True, capture_output=True)

    assert plans.main(["refs", "plans/2026-01-01-done.md", "--path", str(repo)]) == 0

    assert "unpushed" not in capsys.readouterr().out


def test_a_repo_with_no_upstream_is_not_warned_about(ws, capsys):
    """The sensitive store is deliberately remote-less, permanently. Warning there would fire on
    correct behaviour forever, which is how the real case stops being read."""
    write_config(ws, 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n')
    repo = ws.personal
    plan(repo / "plans", "2026-01-01-done.md", "status: landed\nupdated: 2026-01-01")
    _commit_all(repo, "seed")

    assert plans.main(["refs", "plans/2026-01-01-done.md", "--path", str(repo)]) == 0

    assert "unpushed" not in capsys.readouterr().out


# --------------------------------------------------------------------------------------------
# attachments
#
# A plan's evidence arrives in Downloads, a scratch directory, or a harness transcript that expires
# — so a plan citing one of those describes a file that stops existing while the sentence naming it
# still reads as true. `attach` copies it somewhere stable: beside the plan and committed with it
# when it is small enough to read, into the store's excluded `_attachments/` area when it is not.

REPO_PLANS = 'default = "store"\n[roots]\n"github.com-personal" = "repo"\n'
ONE_KB_LIMIT = f"{REPO_PLANS}[attachments]\ncommit_limit_kb = 1\n"


def source_file(directory: Path, name: str, size: int) -> Path:
    """A file somewhere ephemeral, which is where evidence always starts."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_bytes(b"x" * size)
    return path


def attachable(ws, body: str = REPO_PLANS) -> Path:
    """A repo-held plan on a machine whose store exists, since a local attachment needs one."""
    write_config(ws, body)
    plans.main(["install", "--quiet", "--path", str(ws.personal)])
    return plan(ws.personal / "plans", "2026-01-01-flaky-ci.md", "status: idea\nupdated: 2026-01-01")


def test_a_small_attachment_lands_beside_the_plan_and_is_recorded(ws, capsys):
    target = attachable(ws)
    report = source_file(ws.home / "Downloads", "investigation.md", 200)
    capsys.readouterr()

    assert plans.main(["attach", str(target), str(report), "--path", str(ws.personal)]) == 0

    landed = ws.personal / "plans" / "2026-01-01-flaky-ci" / "investigation.md"
    assert landed.read_bytes() == b"x" * 200
    body = target.read_text(encoding="utf-8")
    assert "## Attachments" in body
    assert "`investigation.md` — committed, 200 B" in body
    # No digest for a committed file: git hashes it already, and the plan and the file are in one
    # history, so recording a second answer would be a second thing that can drift.
    assert "sha256" not in body
    assert str(landed) in capsys.readouterr().out


def test_a_large_attachment_goes_to_the_store_and_says_it_is_the_only_copy(ws, capsys):
    """The size split exists so a repo never carries bulk output — and the moment a file lands
    outside git, the honest thing to say is that nothing can get it back."""
    target = attachable(ws, ONE_KB_LIMIT)
    log = source_file(ws.home / "Downloads", "ci.log", 4096)
    capsys.readouterr()

    assert plans.main(["attach", str(target), str(log), "--path", str(ws.personal)]) == 0

    landed = ws.store / "_attachments" / "github.com-personal" / "agent-skills" / "2026-01-01-flaky-ci" / "ci.log"
    assert landed.read_bytes() == b"x" * 4096
    body = target.read_text(encoding="utf-8")
    assert "`ci.log` — local only, 4 KB, sha256 " in body
    assert hashlib.sha256(b"x" * 4096).hexdigest() in body
    assert "~/plans/_attachments/" in body, "the row names a home-relative directory, not an account name"
    assert "the only copy" in capsys.readouterr().out
    # Excluded per clone rather than in the store's history: the directory is machine-local, so a
    # committed .gitignore would describe a path no clone of this store will ever have.
    assert "_attachments/" in (ws.store / ".git" / "info" / "exclude").read_text(encoding="utf-8")


def test_the_flags_beat_the_size_in_both_directions(ws):
    """Size is the half a script can judge. What a file is *for* — evidence to read, or bulk to
    keep — is the half only the agent can, which is what the two flags are."""
    target = attachable(ws, ONE_KB_LIMIT)
    note = source_file(ws.home / "Downloads", "note.txt", 10)
    dump = source_file(ws.home / "Downloads", "dump.bin", 4096)

    assert plans.main(["attach", str(target), str(note), "--local", "--path", str(ws.personal)]) == 0
    assert plans.main(["attach", str(target), str(dump), "--commit", "--path", str(ws.personal)]) == 0

    stem = "2026-01-01-flaky-ci"
    local = ws.store / "_attachments" / "github.com-personal" / "agent-skills" / stem
    assert (local / "note.txt").is_file()
    assert (ws.personal / "plans" / stem / "dump.bin").is_file()


def test_an_attachment_is_never_overwritten_or_renamed_around(ws, capsys):
    """The same answer `_take_plans` gives a name collision, for the same reason: two files claiming
    one name is a question for a person, and a silent rename hides exactly that."""
    target = attachable(ws)
    first = source_file(ws.home / "Downloads", "log.txt", 10)
    assert plans.main(["attach", str(target), str(first), "--path", str(ws.personal)]) == 0
    second = source_file(ws.home / "elsewhere", "log.txt", 20)
    capsys.readouterr()

    assert plans.main(["attach", str(target), str(second), "--path", str(ws.personal)]) == 1

    assert "already exists" in capsys.readouterr().err
    landed = ws.personal / "plans" / "2026-01-01-flaky-ci" / "log.txt"
    assert landed.read_bytes() == b"x" * 10, "the file already there is untouched"


def test_a_second_attach_extends_the_section_rather_than_opening_another(ws):
    target = attachable(ws)
    for name in ("one.txt", "two.txt"):
        source = source_file(ws.home / "Downloads", name, 10)
        assert plans.main(["attach", str(target), str(source), "--path", str(ws.personal)]) == 0

    body = target.read_text(encoding="utf-8")
    assert body.count("## Attachments") == 1
    assert "`one.txt`" in body
    assert "`two.txt`" in body


def test_an_unscoped_plans_attachments_key_under_the_unscoped_name(ws):
    """An unscoped plan has no repo to key on, and its attachments follow it into the same tier its
    own file lives in — the shareable one, because that is where the unscoped area is."""
    write_config(ws, REPO_PLANS)
    plans.main(["install", "--quiet", "--path", str(ws.personal)])
    target = plan(ws.store / "_unscoped", "2026-01-01-idea.md", "status: idea\nupdated: 2026-01-01")
    dump = source_file(ws.home / "Downloads", "dump.bin", 4096)

    assert plans.main(["attach", str(target), str(dump), "--local", "--path", str(ws.personal)]) == 0

    assert (ws.store / "_attachments" / "_unscoped" / "2026-01-01-idea" / "dump.bin").is_file()


def test_a_directory_is_refused_rather_than_copied_whole(ws, capsys):
    target = attachable(ws)
    (ws.home / "Downloads" / "run").mkdir(parents=True)
    capsys.readouterr()

    assert plans.main(["attach", str(target), str(ws.home / "Downloads" / "run"), "--path", str(ws.personal)]) == 1

    assert "attach the files themselves" in capsys.readouterr().err


def test_absorb_carries_a_plans_attachments_into_the_repo(ws, capsys, monkeypatch):
    """The markdown moving without its evidence is the silent half: the plan's own rows would name
    files that are no longer beside it, and nothing would say where they went."""
    write_config(ws, REPO_PLANS)
    anchor_session_to(ws, ws.personal, monkeypatch)
    mirror = ws.store / "github.com-personal" / "agent-skills"
    filed = plan(mirror, "2026-01-01-filed.md", "status: idea\nupdated: 2026-01-01")
    evidence = source_file(mirror / "2026-01-01-filed", "report.md", 10)
    capsys.readouterr()

    assert plans.main(["absorb", "--apply", "--path", str(ws.personal)]) == 0

    assert (ws.personal / "plans" / "2026-01-01-filed.md").is_file()
    assert (ws.personal / "plans" / "2026-01-01-filed" / "report.md").is_file()
    assert not evidence.exists()
    assert not filed.exists()


def test_absorb_is_blocked_when_the_attachments_have_nowhere_to_land(ws, capsys, monkeypatch):
    """A directory already sitting where the evidence would go means two things claim one name —
    the same answer a plan name collision gets, because merging them is a person's judgement."""
    write_config(ws, REPO_PLANS)
    anchor_session_to(ws, ws.personal, monkeypatch)
    mirror = ws.store / "github.com-personal" / "agent-skills"
    filed = plan(mirror, "2026-01-01-filed.md", "status: idea\nupdated: 2026-01-01")
    source_file(mirror / "2026-01-01-filed", "report.md", 10)
    source_file(ws.personal / "plans" / "2026-01-01-filed", "something-else.md", 10)
    capsys.readouterr()

    assert plans.main(["absorb", "--apply", "--path", str(ws.personal)]) == 1

    assert "CONFLICT" in capsys.readouterr().out
    assert filed.is_file(), "neither copy is destroyed"
    assert not (ws.personal / "plans" / "2026-01-01-filed.md").exists()


def test_move_carries_the_attachments_with_the_plan(ws, capsys):
    write_config(ws, REPO_PLANS)
    target = plan(ws.personal / "plans", "2026-01-01-flaky-ci.md", "status: idea\nupdated: 2026-01-01")
    source_file(ws.personal / "plans" / "2026-01-01-flaky-ci", "report.md", 10)

    assert plans.main(["move", str(target), "--to", "store", "--path", str(ws.personal)]) == 0

    mirror = ws.store / "github.com-personal" / "agent-skills"
    assert (mirror / "2026-01-01-flaky-ci.md").is_file()
    assert (mirror / "2026-01-01-flaky-ci" / "report.md").is_file()
    assert not (ws.personal / "plans" / "2026-01-01-flaky-ci").exists()
    assert "its attachments, moved with it" in capsys.readouterr().out


def test_commit_takes_a_plan_and_its_attachments_as_one_change(ws, capsys):
    """Not the whole-directory form `commit` refuses: the directory is named for the plan and holds
    nothing else, so naming the plan cannot sweep a file belonging to somebody else's change."""
    write_config(ws, REPO_PLANS)
    plans.main(["install", "--quiet", "--path", str(ws.personal)])
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", key, value], cwd=ws.store, check=True)
    mirror = ws.store / "github.com-personal" / "agent-skills"
    filed = plan(mirror, "2026-01-01-filed.md", "status: idea\nupdated: 2026-01-01")
    source_file(mirror / "2026-01-01-filed", "report.md", 10)
    capsys.readouterr()

    # No -m: one plan was named, so the generated message still applies — the attachments riding
    # with it must not be counted as a second plan demanding a message that describes a set.
    assert plans.main(["commit", str(filed), "--body", "the reason", "--path", str(ws.personal)]) == 0

    listed = subprocess.run(
        ["git", "show", "--name-only", "--format=", "HEAD"], cwd=ws.store, capture_output=True, text=True, check=True
    ).stdout
    assert "github.com-personal/agent-skills/2026-01-01-filed.md" in listed
    assert "github.com-personal/agent-skills/2026-01-01-filed/report.md" in listed


def test_archive_does_not_offer_an_attachment_back_as_a_retired_plan(ws, capsys):
    """`archive` reads deletions out of history, and an attachment deleted with its plan would
    otherwise be listed as a plan that never existed."""
    write_config(ws, REPO_PLANS)
    commit_plan(ws.personal, f"plans/{PLAN_NAME}", RETIRED_PLAN, "plan: land it")
    commit_plan(ws.personal, "plans/2026-08-20-store-routing/notes.md", "an agent's report\n", "plan: its evidence")
    retire_plan(ws.personal, "plans/2026-08-20-store-routing/notes.md")
    retire_plan(ws.personal, f"plans/{PLAN_NAME}")

    assert plans.main(["archive", "--path", str(ws.personal)]) == 0

    out = capsys.readouterr().out
    assert PLAN_NAME in out
    assert "notes.md" not in out


def test_the_misfiled_root_check_ignores_the_attachments_area(ws, capsys):
    """`_attachments` is not a mirrored root, and reporting it as one filed in the wrong tier is a
    permanent row on every machine that ever attaches anything."""
    write_config(ws, TIERED)
    source_file(ws.store / "_attachments" / "client.com-bitbucket" / "team" / "api" / "2026-01-01-x", "ci.log", 10)

    assert plans.main(["doctor", "--path", str(ws.personal)]) == 0

    assert "_attachments" not in capsys.readouterr().out


def test_uninstall_counts_attachments_and_will_not_delete_them_silently(ws, capsys):
    """A plan in a store is at least in that store's git history until the directory goes. A local
    attachment is in no history anywhere, so the refusal has to name it."""
    write_config(ws, REPO_PLANS)
    plans.main(["install", "--quiet", "--path", str(ws.personal)])
    source_file(ws.store / "_attachments" / "github.com-personal" / "agent-skills" / "2026-01-01-x", "ci.log", 10)
    capsys.readouterr()

    assert plans.main(["uninstall", "--path", str(ws.personal)]) == 0
    assert "0 plan file(s), 1 attachment(s)" in capsys.readouterr().out

    write_config(ws, REPO_PLANS)
    assert plans.main(["uninstall", "--purge-store", "--path", str(ws.personal)]) == 1
    assert "in no git history at all" in capsys.readouterr().err
    assert (ws.store / "_attachments").is_dir()


def test_refs_names_the_local_attachments_retirement_will_not_delete(ws, capsys):
    """`refs` is what a retirement runs before deleting anything, and a local attachment is the one
    thing in this convention that deletion cannot undo — so it is named there or nowhere."""
    target = attachable(ws, ONE_KB_LIMIT)
    source_file(ws.home / "Downloads", "report.md", 10)
    source_file(ws.home / "Downloads", "ci.log", 4096)
    for name in ("report.md", "ci.log"):
        assert plans.main(["attach", str(target), str(ws.home / "Downloads" / name), "--path", str(ws.personal)]) == 0
    capsys.readouterr()

    assert plans.main(["refs", str(target), "--path", str(ws.personal)]) == 0

    out = capsys.readouterr().out
    assert "1 committed attachment(s)" in out
    assert "1 local attachment(s)" in out
    assert "deleting one is final" in out
    assert "ci.log" in out


def test_the_commit_limit_is_configurable_and_a_bad_value_is_restored(ws):
    write_config(ws, REPO_PLANS)
    assert plans.load_config().commit_limit_kb == plans.DEFAULT_COMMIT_LIMIT_KB

    assert plans.main(["config", "set", "attachments.commit_limit_kb", "4096", "--path", str(ws.personal)]) == 0
    assert plans.load_config().commit_limit_kb == 4096

    assert plans.main(["config", "set", "attachments.commit_limit_kb", "-1", "--path", str(ws.personal)]) == 1
    assert plans.load_config().commit_limit_kb == 4096, "a rejected value is restored, never left on disk"


def test_attach_output_names_a_placement_not_an_action(tmp_path, capsys):
    """`(committed, 1 KB)` read as past tense; `git status` then showed the plan modified and the
    attachment untracked, and a session on a shared store wondered what it had left dirty.
    Confirmed 2026-09-18."""
    entry = plans.Attached(name="probe.py", destination=tmp_path / "probe.py", committed=True, size=900, digest="")
    plans._print_attached(tmp_path / "plan.md", [entry])
    out = capsys.readouterr().out
    assert "(to commit with the plan, " in out
    assert "(committed," not in out
