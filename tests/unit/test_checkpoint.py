"""Tests for `skills/session-harvest/scripts/checkpoint.py`: it hands on plan-conveyor's list and cleans up.
Which plans are on the list is `plans.py check`'s, tested in test_plan_check.py."""

# The module under test is a standalone CLI script, loaded by path because `skills/` holds no
# importable package — so every symbol it exposes is Any by construction.
# pyright: reportAny=false

import importlib.util
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "session-harvest" / "scripts"
FAKE = """import json, sys
if "--since" in sys.argv and "nosuch" in sys.argv:
    sys.exit("error: no such commit")
print(json.dumps({"asked": sys.argv[1:]}))
"""


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / file)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


for sibling in ("harvest", "leftovers"):  # imported by their bare names
    _load(sibling, f"{sibling}.py")
checkpoint = _load("checkpoint_script", "checkpoint.py")


@pytest.fixture(autouse=True)
def cleaned(monkeypatch):
    """The repos asked to be cleaned up. Nothing is, and nothing asks who runs on this machine."""
    asked: list[Path] = []
    monkeypatch.setattr(checkpoint.leftovers, "clean_up", lambda repo: asked.append(repo) or "cleaned: 2 worktrees")
    return asked


@pytest.fixture(autouse=True)
def conveyor(tmp_path, monkeypatch) -> Path:
    """A plans.py that answers with what it was asked."""
    fake = tmp_path / "plans.py"
    fake.write_text(FAKE, encoding="utf-8")
    monkeypatch.setattr(checkpoint, "PLANS_PY", fake)
    return fake


def test_the_real_plans_py_is_where_it_looks_and_has_the_command():
    real = _load("checkpoint_unpatched", "checkpoint.py").PLANS_PY
    assert real.is_file()
    assert 'add("check"' in real.read_text(encoding="utf-8")


def test_it_passes_the_options_on_and_adds_what_it_cleaned(tmp_path, cleaned, capsys):
    assert checkpoint.main(["--repo", str(tmp_path), "--since", "abc1234", "--all", "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["asked"] == ["check", "--path", str(tmp_path), "--since", "abc1234", "--all", "--json"]
    assert said["cleaned"] == "cleaned: 2 worktrees"
    assert cleaned == [tmp_path]


def test_it_names_the_command_and_ends_with_what_it_cleaned(tmp_path, capsys):
    assert checkpoint.main(["--repo", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "plans.py check" in out
    assert out.endswith("\ncleaned: 2 worktrees\n")


def test_with_keep_it_only_reads(tmp_path, cleaned, capsys):
    assert checkpoint.main(["--repo", str(tmp_path), "--keep"]) == 0
    assert "cleaned:" not in capsys.readouterr().out
    assert cleaned == []


def test_without_plan_conveyor_it_says_so_and_still_cleans_up(tmp_path, conveyor, cleaned, capsys):
    conveyor.unlink()
    assert checkpoint.main(["--repo", str(tmp_path)]) == 1
    said = capsys.readouterr()
    assert "no plan list" in said.err
    assert "cleaned: 2 worktrees" in said.out
    assert cleaned == [tmp_path]


def test_a_failed_list_is_an_error_and_removes_nothing(tmp_path, cleaned, capsys):
    assert checkpoint.main(["--repo", str(tmp_path), "--since", "nosuch"]) == 1
    assert "no such commit" in capsys.readouterr().err
    assert cleaned == []
