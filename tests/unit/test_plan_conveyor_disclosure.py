"""plan-conveyor's progressive disclosure: a small SKILL.md that routes to one reference per moment.

SKILL.md is loaded into every model call of a session once the skill fires, and re-injected after
every compaction; a reference is read only when its moment arrives. Measured 2026-12-09 in a
behaviour A/B: the whole procedure in SKILL.md (~44.6k tokens) and a ~3k-token core routing to
these references passed the same scenarios, the core at 43% less cost
(plans/2026-12-09-plan-conveyor-progressive-disclosure-and-behaviour-evals.md). These checks keep
that shape from eroding one harmless-looking paragraph at a time, and keep the router honest: a
link, a guide name or a command it names that does not exist is an instruction no agent can follow.
"""

# The module under test is a standalone CLI script, loaded by path because `skills/` holds no
# importable package — so every symbol it exposes is Any by construction.
# pyright: reportAny=false

import argparse
import importlib.util
import re
import shlex
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2] / "skills" / "plan-conveyor"
SCRIPT = SKILL / "scripts" / "plans.py"

# The Agent Skills spec: a body "under 500 lines" and "< 5000 tokens recommended". This skill's
# prose runs at ~3.04 characters per token (measured over 215 transcripts), so 15,000 characters is
# that token budget with no margin to spare.
MAX_LINES = 500
MAX_CHARS = 15_000
# Anthropic's authoring guide: a reference over 100 lines opens with a table of contents, because an
# agent previewing a long file reads its head and decides from that.
TOC_OVER_LINES = 100


def _load():
    spec = importlib.util.spec_from_file_location("plans_disclosure_under_test", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


plans = _load()


def _body() -> str:
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    return text.split("\n---\n", 1)[1]


def _subcommands() -> set[str]:
    parser = plans.build_parser()
    actions = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    return set(actions[0].choices)


def test_skill_md_stays_within_the_spec_budget():
    body = _body()
    assert body.count("\n") <= MAX_LINES, f"SKILL.md body is {body.count(chr(10))} lines; move a moment to references/"
    assert len(body) <= MAX_CHARS, f"SKILL.md body is {len(body)} chars (~{len(body) // 3} tokens); move a moment out"


def test_skill_md_repeats_no_sentence_verbatim():
    """A guard against copy-paste only, and it should not be read as more.

    The old SKILL.md said "only set-status writes the status" three times and "plans/ empties out"
    four (measured 2026-12-09), every time paraphrased. Run against that file, this check finds
    nothing, so a reworded repeat still needs a reviewer's eye. What it does stop is a paragraph
    pasted into a second section, the cheapest way for a file loaded on every call to grow.
    """
    sentences = [s.strip(" *`-|\n") for s in re.split(r"(?<=[.!?])\s+|\n\s*\n", _body())]
    seen = Counter(s.lower() for s in sentences if len(s) >= 40)
    repeated = [s for s, n in seen.items() if n > 1]
    assert not repeated, f"stated more than once in SKILL.md: {repeated}"


def test_every_link_in_skill_md_resolves_one_level_deep():
    links = re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", _body())
    assert links
    for link in links:
        assert (SKILL / link).is_file(), f"SKILL.md links to {link}, which does not exist"
        assert link.count("/") <= 1, f"{link} is nested; the spec keeps references one level deep"


def test_every_reference_is_reachable_from_skill_md():
    body = _body()
    for reference in (SKILL / "references").glob("*.md"):
        assert f"references/{reference.name}" in body, f"{reference.name} is not linked from SKILL.md"


def test_every_guide_names_a_reference_that_exists():
    for moment, (stem, _) in plans.GUIDES.items():
        assert (SKILL / "references" / f"{stem}.md").is_file(), f"guide {moment} names a missing file"
    for alias, moment in plans.GUIDE_ALIASES.items():
        assert moment in plans.GUIDES, f"alias {alias} points at unknown guide {moment}"


def test_every_guide_skill_md_names_exists():
    named = set(re.findall(r"`guide ([a-z-]+)`", _body()))
    assert named
    assert named <= set(plans.GUIDES) | set(plans.GUIDE_ALIASES)


def test_every_command_skill_md_names_exists():
    """The first word of each backticked command in SKILL.md's tables and rules is a real subcommand."""
    known = _subcommands()
    named = set(re.findall(r"`([a-z][a-z-]+) (?:<|--|\"|[a-z]+`|ledger|start)", _body()))
    named |= set(re.findall(r"\| `([a-z][a-z-]+)`", _body()))
    words_that_are_not_commands = {"git", "python3", "scan-merges"}
    missing = named - known - set(plans.GUIDES) - words_that_are_not_commands
    assert not missing, f"SKILL.md names commands plans.py does not have: {sorted(missing)}"


def test_every_read_command_takes_json():
    """SKILL.md says every read command takes `--json`; until 2026-12-10 `link`, `links`, `scan` and
    `config` did not."""
    parser = plans.build_parser()
    subparsers = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    reads = ("absorb", "archive", "config", "doctor", "drift", "link", "links", "list", "orgs", "pending")
    reads += ("refs", "repos", "scan", "search", "tags", "where")
    missing = [
        name
        for name in reads
        if not any("--json" in action.option_strings for action in subparsers.choices[name]._actions)
    ]
    assert missing == []


def test_every_subcommand_names_the_guide_holding_its_procedure():
    """`<command> --help` is where an agent looks first, so its foot says where the rules are."""
    unguided = _subcommands() - set(plans.COMMAND_GUIDES) - {"guide"}
    assert not unguided, f"no guide named for: {sorted(unguided)}"
    assert set(plans.COMMAND_GUIDES.values()) <= set(plans.GUIDES)


@pytest.mark.parametrize(
    "example",
    [e for examples in plans.COMMAND_EXAMPLES.values() for e in examples],
)
def test_every_help_example_parses(example: str):
    """An example that does not parse teaches the wrong spelling to every agent that copies it."""
    argv = shlex.split(example.split("  #", 1)[0])
    plans.build_parser().parse_args(argv)


@pytest.mark.parametrize("reference", sorted((SKILL / "references").glob("*.md")), ids=lambda p: p.name)
def test_a_long_reference_opens_with_contents(reference: Path):
    text = reference.read_text(encoding="utf-8")
    if text.count("\n") <= TOC_OVER_LINES or reference.name in {"design-rationale.md", "prior-art-task-trackers.md"}:
        return
    head = "\n".join(text.splitlines()[:12])
    assert "## Contents" in head, f"{reference.name} is over {TOC_OVER_LINES} lines and has no table of contents"


def test_guide_prints_the_reference(capsys: pytest.CaptureFixture[str]):
    assert plans.main(["guide", "retire"]) == 0
    assert capsys.readouterr().out == (SKILL / "references" / "retiring.md").read_text(encoding="utf-8")


def test_guide_takes_an_alias(capsys: pytest.CaptureFixture[str]):
    assert plans.main(["guide", "migrate"]) == 0
    assert capsys.readouterr().out.startswith("# Consolidating")


def test_bare_guide_lists_every_moment(capsys: pytest.CaptureFixture[str]):
    assert plans.main(["guide"]) == 0
    out = capsys.readouterr().out
    assert all(moment in out for moment in plans.GUIDES)


def test_an_unknown_guide_names_the_real_ones(capsys: pytest.CaptureFixture[str]):
    assert plans.main(["guide", "nope"]) == 1
    assert "retire" in capsys.readouterr().err


def test_guide_works_from_outside_any_repo(tmp_path: Path):
    """A guide is read at the moment it is needed, which may be before a repo or a config exists."""
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "guide", "setup", "--path", str(tmp_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("# Setting a machine up")
