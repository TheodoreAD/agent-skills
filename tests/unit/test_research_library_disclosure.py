"""research-library's own disclosure checks. The ones every routed skill shares are in
test_skill_disclosure.py."""

# The module under test is a standalone CLI script, loaded by path because `skills/` holds no
# importable package — so every symbol it exposes is Any by construction.
# pyright: reportAny=false

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2] / "skills" / "research-library"
SCRIPT = SKILL / "scripts" / "library.py"


def _load():
    spec = importlib.util.spec_from_file_location("library_disclosure_under_test", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


library = _load()


def _body() -> str:
    return (SKILL / "SKILL.md").read_text(encoding="utf-8").split("\n---\n", 1)[1]


def test_every_command_the_table_names_exists():
    """The core's command table is what an agent copies; a word in it that is not a subcommand fails
    at the first call."""
    parser = library.build_parser()
    known = set(next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction)).choices)
    table = [line for line in _body().splitlines() if line.startswith("| ") and "`" in line]
    named = {m for line in table for m in re.findall(r"`([a-z][a-z-]+)(?: |`)", line)}
    not_commands = {"guide", "package_health.py"} | set(library.GUIDES)
    assert named - known - not_commands == set()


def test_every_subcommand_takes_json():
    """The core says so, and an agent parsing text output is a step that drifts."""
    parser = library.build_parser()
    choices = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction)).choices
    missing = [n for n, sub in choices.items() if not any("--json" in a.option_strings for a in sub._actions)]
    assert missing == []


def test_guide_prints_the_reference(capsys: pytest.CaptureFixture[str]):
    assert library.main(["guide", "maintain"]) == 0
    assert capsys.readouterr().out == (SKILL / "references" / "maintaining.md").read_text(encoding="utf-8")


def test_guide_takes_an_alias(capsys: pytest.CaptureFixture[str]):
    assert library.main(["guide", "page"]) == 0
    assert capsys.readouterr().out.startswith("# Adding entries")


def test_guide_json_carries_the_text(capsys: pytest.CaptureFixture[str]):
    assert library.main(["guide", "fetch", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["file"] == "references/fetching.md"
    assert payload["text"].startswith("# Fetching")


def test_guide_needs_no_library(tmp_path: Path):
    """A guide is read before a library exists — the onboarding case — so it never opens one."""
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "guide", "add", "--root", str(tmp_path / "absent")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("# Adding entries")
    assert not (tmp_path / "absent").exists()


def test_help_ends_with_examples_and_the_guide():
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "update", "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert "library.py update --dry-run" in done.stdout
    assert done.stdout.rstrip().endswith("procedure: library.py guide maintain")
