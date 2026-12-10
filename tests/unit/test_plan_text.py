"""The plan file standard and the frontmatter layer of `skills/plan-conveyor/scripts/plans.py`.

A plan is UTF-8, no byte-order mark, LF line ends, with a flat YAML frontmatter block. Every case
here was reproduced as a wrong answer, a crash or a corrupted file on 2026-12-09, in a correctness
audit run against sandboxed fake machines. Pure functions only: nothing here touches a file
outside `tmp_path`.
"""

# The module under test is a standalone CLI script, loaded by path because `skills/` holds no
# importable package — so every symbol it exposes is Any by construction.
# pyright: reportAny=false

import codecs
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "plan-conveyor" / "scripts" / "plans.py"


def _load():
    spec = importlib.util.spec_from_file_location("plans_text_under_test", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


plans = _load()

PLAN = "---\nstatus: idea\nupdated: 2026-01-02\n---\n\n# A plan\n\n## Context\n"


# --------------------------------------------------------------------------------------------
# encodings


@pytest.mark.parametrize(
    ("raw", "encoding"),
    [
        pytest.param(PLAN.encode("utf-8"), "utf-8", id="utf-8"),
        pytest.param(codecs.BOM_UTF8 + PLAN.encode("utf-8"), "utf-8-bom", id="utf-8-bom"),
        pytest.param(PLAN.encode("utf-16"), "utf-16", id="utf-16-with-bom"),
        pytest.param(PLAN.replace("A plan", "Café plan").encode("cp1252"), "cp1252", id="cp1252"),
    ],
)
def test_every_encoding_a_plan_arrives_in_reads_its_frontmatter(raw, encoding):
    """A BOM made the plan read as having no frontmatter; a cp1252 one crashed `list` everywhere."""
    text, found = plans.decode_plan(raw)
    assert found == encoding
    assert plans.parse_frontmatter(text)["status"] == "idea"


def test_a_plan_that_is_not_utf8_is_read_by_bulk_commands_and_refused_by_one_plan_commands(tmp_path):
    path = tmp_path / "2026-01-01-x.md"
    path.write_bytes(PLAN.replace("A plan", "Café plan").encode("cp1252"))
    assert plans.read_plan(path, "repo").encoding == "cp1252"
    assert "Caf" in plans.plan_text(path, strict=False)
    with pytest.raises(plans.PlanError, match="fix"):
        plans.plan_text(path)


# --------------------------------------------------------------------------------------------
# parsing


def test_an_unclosed_block_is_not_frontmatter():
    assert plans.parse_frontmatter("---\nstatus: idea\n\n# body with no closing fence\n") == {}


@pytest.mark.parametrize(
    ("line", "value"),
    [
        pytest.param("status: blocked on 'upstream'", "blocked on 'upstream'", id="plain-ending-in-a-quote"),
        pytest.param("status: 'it''s'", "it's", id="single-quoted"),
        pytest.param('status: "a \\"x\\""', 'a "x"', id="double-quoted-escapes"),
        pytest.param("status: planned # todo", "planned", id="inline-comment"),
        pytest.param("source_plan: # the filing repo's plan", "", id="placeholder-comment"),
        pytest.param("status: blocked on issue#12", "blocked on issue#12", id="hash-without-space"),
    ],
)
def test_values_read_back_as_yaml_reads_them(line, value):
    assert plans.parse_frontmatter(f"---\n{line}\n---\n")[line.partition(":")[0]] == value


def test_a_folded_value_and_a_block_list_are_read_whole():
    text = "---\nstatus: >-\n  blocked on\n  a long reason\ndepends_on:\n  - repo-a\n  - repo-b\n---\n"
    fields = plans.parse_frontmatter(text)
    assert fields["status"] == "blocked on a long reason"
    assert plans.parse_depends_on(fields["depends_on"]) == ("repo-a", "repo-b")


# --------------------------------------------------------------------------------------------
# writing


@pytest.mark.parametrize(
    "value",
    [
        "blocked on 'upstream'",
        "blocked on accepting uses: $/",
        "superseded by #12",
        "a\nstatus: landed",
        'quotes " and \\ backslash',
        "",
        " padded ",
    ],
)
def test_every_value_survives_a_write_and_a_read(value):
    written = plans.rewrite_frontmatter(PLAN, {"status": value}, lead=("status",))
    assert plans.parse_frontmatter(written)["status"] == value


@pytest.mark.parametrize(
    ("value", "rendered"),
    [
        ("2026-09-02T17:05:00Z", "2026-09-02T17:05:00Z"),
        ("blocked on issue#12", "blocked on issue#12"),
        ("blocked on uses: x", "'blocked on uses: x'"),
        ("superseded by #12", "'superseded by #12'"),
        ("ends with:", "'ends with:'"),
    ],
)
def test_a_value_is_quoted_only_where_yaml_needs_it(value, rendered):
    """Any `:` was quoted, which wrapped every ISO timestamp `fix` wrote (2026-12-09)."""
    assert plans.yaml_scalar(value) == rendered
    assert plans.parse_frontmatter(f"---\nk: {rendered}\n---\n")["k"] == value


def test_a_newline_cannot_inject_a_key():
    written = plans.rewrite_frontmatter(PLAN, {"status": "blocked on a\nstatus: landed"}, lead=("status",))
    assert written.count("\nstatus:") == 1
    assert plans.parse_frontmatter(written)["status"] != "landed"


def test_dropping_a_key_takes_its_continuation_lines_and_spares_lookalikes():
    text = "---\nstatus: >-\n  folded\n  reason\nrepo_alias: keep\nupdated: 2026-01-02\n---\nstatus: body line\n"
    written = plans.rewrite_frontmatter(text, {"status": "idea"}, lead=("status",))
    assert "folded" not in written
    assert "repo_alias: keep" in written
    assert written.endswith("---\nstatus: body line\n")


def test_repo_is_inserted_inside_the_frontmatter_whatever_the_body_says():
    """Insertion by text substitution put `repo:` into the body when only the body had `updated:`."""
    text = "---\nstatus: idea\n---\n\nupdated: this is prose\n"
    written = plans.with_repo_field(text, "github.com/me/x")
    assert plans.parse_frontmatter(written)["repo"] == "github.com/me/x"
    assert written.endswith("---\n\nupdated: this is prose\n")


def test_a_rewrite_produces_the_plan_standard():
    written = plans.rewrite_frontmatter("﻿" + PLAN.replace("\n", "\r\n"), {"status": "planned"})
    assert not written.startswith("﻿")
    assert "\r" not in written


# --------------------------------------------------------------------------------------------
# small correctness cases from the same audit


@pytest.mark.parametrize(
    ("entry", "url", "covered"),
    [
        ("/media/backup", "/media/backup/plans.git", True),
        ("/media/backup", "/media/backup-evil/plans.git", False),
        ("/media/backup", "file:///media/backup/plans", True),
        ("github.com/me", "git@github.com:me/plans.git", True),
        ("github.com/me", "git@github.com:someone/plans.git", False),
    ],
)
def test_a_sanctioned_path_covers_what_lies_under_it_and_nothing_beside_it(entry, url, covered):
    assert plans.remote_is_sanctioned(url, [entry]) is covered


@pytest.mark.skipif(sys.platform != "win32", reason="drive letters are a Windows path")
def test_a_sanctioned_drive_letter_entry_is_a_path_not_a_host():
    """On Windows `Path()` turned the entry's `/` into `\\`, and `D:/...` was read as a host."""
    assert plans.remote_is_sanctioned("D:/backup/plans.git", ["D:/backup"])
    assert plans.remote_is_sanctioned("d:\\Backup\\plans.git", ["D:/backup"])


def test_a_detached_store_is_not_reported_as_having_no_remote(tmp_path):
    def git(*args, cwd=tmp_path / "store"):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)

    (tmp_path / "store").mkdir()
    git("init", "-q", "-b", "main")
    git("-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "x")
    git("remote", "add", "origin", str(tmp_path / "remote.git"))
    git("checkout", "-q", "--detach")
    pulled = plans.pull_store(tmp_path / "store")
    assert pulled.state == "failed"
    assert "detached" in pulled.detail


def test_remotes_read_from_the_config_file_agree_with_git_and_defer_to_it_when_unsure(tmp_path):
    """Read as a file to save a ~32 ms subprocess per repo on Windows (2026-12-09), never differently."""
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "remote", "add", "origin", "git@github.com:me/repo.git"], cwd=repo, check=True)
    subprocess.run(["git", "remote", "add", "up.stream", "https://example.com/x/y.git"], cwd=repo, check=True)
    from_file = plans._remote_urls_from_file(repo)
    assert from_file == {"origin": "git@github.com:me/repo.git", "up.stream": "https://example.com/x/y.git"}
    assert plans.remote_urls(repo) == from_file

    with (repo / ".git" / "config").open("a", encoding="utf-8") as handle:
        handle.write("[include]\n\tpath = elsewhere\n")
    assert plans._remote_urls_from_file(repo) is None, "an include is git's to resolve"
    assert plans.remote_urls(repo)["origin"] == "git@github.com:me/repo.git"


def test_a_stamped_moment_has_one_shape():
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:00Z", plans.now_utc())


# --------------------------------------------------------------------------------------------
# statuses and tags


@pytest.mark.parametrize(
    ("given", "written"),
    [
        ("Planned", "planned"),
        ("IN-PROGRESS", "in-progress"),
        ("Blocked on Upstream", "blocked on Upstream"),
        ("superseded by plans/x.md", "superseded by plans/x.md"),
    ],
)
def test_a_known_status_is_normalised(given, written):
    assert plans.normalized_status(given) == written


@pytest.mark.parametrize("given", ["ready", "done", "wip"])
def test_an_unknown_status_is_refused_unless_forced(given):
    """`ready` and `done` exited 0 and a real plan carried `ready` as drift (2026-12-09)."""
    with pytest.raises(plans.PlanError, match="not a status"):
        plans.normalized_status(given)
    assert plans.normalized_status(given, force=True) == given


def test_a_multi_line_status_is_refused_even_forced():
    with pytest.raises(plans.PlanError, match="one line"):
        plans.normalized_status("blocked on a\nstatus: landed", force=True)


@pytest.mark.parametrize(
    "line",
    [
        "[NEEDS CLARIFICATION: plain]",
        "- [NEEDS CLARIFICATION: dash]",
        "* [NEEDS CLARIFICATION: star]",
        "+ [NEEDS CLARIFICATION: plus]",
        "1. [NEEDS CLARIFICATION: numbered]",
        "2) [NEEDS CLARIFICATION: numbered paren]",
        "> [NEEDS CLARIFICATION: quoted]",
        "- [ ] [NEEDS CLARIFICATION: task box]",
        "  - [NEEDS CLARIFICATION: nested]",
    ],
)
def test_a_tag_after_any_markdown_list_marker_is_counted(line):
    """Only `-` and `*` were accepted, so these passed the `set-status` gate (2026-12-09)."""
    assert plans.count_tags(f"# x\n\n{line}\n")["NEEDS CLARIFICATION"] == 1


def test_a_tag_inside_a_code_fence_or_in_prose_is_not_open():
    text = (
        "Prose naming [NEEDS CLARIFICATION: …] mid-sentence.\n"
        "```markdown\n[NEEDS CLARIFICATION: an example of the syntax]\n```\n"
        "~~~\n- [UNVERIFIED: another example]\n~~~\n"
        "[DECISION: a real one]\n"
    )
    assert plans.count_tags(text) == {"DECISION": 1}


# --------------------------------------------------------------------------------------------
# resolve: an open question becomes a decision, and the question stays


def test_resolving_a_wrapped_question_keeps_the_question_and_the_list_marker():
    text = (
        "# x\n\n## Open questions\n\n"
        "- [NEEDS CLARIFICATION: retry three times, or back off\n  until a deadline? See [the log](log.md).]\n"
        "- [DEFERRED: later]\n"
    )
    out = plans.resolve_question(text, 5, "retry three times", "2026-12-10")
    assert "- [DECISION: retry three times (decided 2026-12-10)]" in out
    assert "The question as it stood: retry three times, or back off until a deadline? See [the log](log.md)." in out
    assert "- [DEFERRED: later]" in out
    assert plans.count_tags(out) == {"DECISION": 1, "DEFERRED": 1}


def test_a_list_item_question_stays_nested_under_its_decision_and_the_list_stays_whole():
    """First real use, 2026-12-10: the question became a paragraph between two bullets, and the
    next bullet ran on as that paragraph's continuation."""
    text = "## Open questions\n\n- [NEEDS CLARIFICATION: run it?]\n- [NEEDS CLARIFICATION: and this?]\n"
    out = plans.resolve_question(text, 3, "yes", "2026-12-10")
    assert out == (
        "## Open questions\n\n"
        "- [DECISION: yes (decided 2026-12-10)]\n"
        "  - The question as it stood: run it?\n"
        "- [NEEDS CLARIFICATION: and this?]\n"
    )


def test_a_paragraph_question_is_followed_by_a_blank_line_before_the_next_text():
    text = "[NEEDS CLARIFICATION: run it?]\nNext paragraph.\n"
    out = plans.resolve_question(text, 1, "yes", "2026-12-10")
    assert out == "[DECISION: yes (decided 2026-12-10)]\n\nThe question as it stood: run it?\n\nNext paragraph.\n"


def _plan(name: str, status: str = "idea", title: str = "") -> object:
    return plans.PlanFile(
        path=Path(name), where="repo", status=status, updated="2026-12-01", tags=plans.Counter(), title=title
    )


def test_a_new_topic_sharing_most_words_with_an_open_plan_is_flagged():
    existing = [
        _plan("2026-11-01-retry-flaky-uploads.md", title="Retry the flaky upload"),
        _plan("2026-11-02-cache-thumbnails.md"),
        _plan("2026-11-03-retry-upload-timeouts.md", status="landed"),
    ]
    found = plans.near_duplicates("retry-uploads-on-failure", existing)
    assert [p.path.name for p in found] == ["2026-11-01-retry-flaky-uploads.md"]


def test_one_shared_word_or_a_stopword_topic_is_not_a_duplicate():
    existing = [_plan("2026-11-01-cache-thumbnails.md")]
    assert plans.near_duplicates("cache-invalidation-policy", existing) == []
    assert plans.near_duplicates("fix-the-plan", existing) == []


def test_resolving_an_unclosed_tag_is_refused_rather_than_guessed():
    with pytest.raises(plans.PlanError, match="never closed"):
        plans.resolve_question("[NEEDS CLARIFICATION: open forever\n", 1, "x", "2026-12-10")
