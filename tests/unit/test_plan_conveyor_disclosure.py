"""plan-conveyor's own disclosure checks. The ones every routed skill shares — the SKILL.md budget,
links, guides, help examples, tables of contents — are in test_skill_disclosure.py."""

# The module under test is a standalone CLI script, loaded by path because `skills/` holds no
# importable package — so every symbol it exposes is Any by construction.
# pyright: reportAny=false

import argparse
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2] / "skills" / "plan-conveyor"
SCRIPT = SKILL / "scripts" / "plans.py"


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
    reads = ("about", "absorb", "archive", "config", "doctor", "drift", "link", "links", "list", "orgs", "pending")
    reads += ("refs", "repos", "scan", "search", "tags", "where")
    missing = [
        name
        for name in reads
        if not any("--json" in action.option_strings for action in subparsers.choices[name]._actions)
    ]
    assert missing == []


def test_guide_prints_the_reference(capsys: pytest.CaptureFixture[str]):
    assert plans.main(["guide", "retire"]) == 0
    assert capsys.readouterr().out == (SKILL / "references" / "retiring.md").read_text(encoding="utf-8")


def test_guide_takes_an_alias(capsys: pytest.CaptureFixture[str]):
    assert plans.main(["guide", "migrate"]) == 0
    assert capsys.readouterr().out.startswith("# Consolidating")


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
