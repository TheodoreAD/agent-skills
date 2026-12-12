"""The shipped scripts' contract with a stranger's machine: Python 3.11, and dependencies declared.

A script with no `# /// script` block runs under the consumer's ambient `python3`, so it imports the
standard library only. A script with one (PEP 723) is run through `uv run`, which reads the block
and installs what it names, so it may import a third-party package exactly when the block declares
it, and then it ships `<script>.lock` beside it so the versions are the ones this repo tested.
Nothing else enforces either half for a consumer, and this suite is the check. The floor half means
something only while the dev venv sits at the floor, which `.python-version` pins.

uv as a runner was adopted for research-library on 2026-12-10, at the user's choice, once its code
had grown past what a hand-rolled replacement for every library was worth maintaining.
"""

from __future__ import annotations

import ast
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = sorted(ROOT.glob("skills/*/scripts/*.py"))
IDS = [f"{path.parent.parent.name}/{path.name}" for path in SCRIPTS]
BLOCK = re.compile(r"^# /// script\s*$\n(?P<body>(?:^#(?: .*)?$\n)+?)^# ///\s*$", re.MULTILINE)
# A distribution whose import name differs from its name on PyPI.
IMPORT_NAMES = {"beautifulsoup4": "bs4", "pyyaml": "yaml", "python-dateutil": "dateutil", "pillow": "PIL"}


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def inline_metadata(path: Path) -> dict[str, object] | None:
    """The script's PEP 723 block as TOML, or None when it has none."""
    found = BLOCK.search(path.read_text(encoding="utf-8"))
    if found is None:
        return None
    body = "\n".join(line[2:] if line.startswith("# ") else "" for line in found["body"].splitlines())
    return tomllib.loads(body)


def declared_imports(metadata: dict[str, object]) -> set[str]:
    names: set[str] = set()
    requirements = metadata.get("dependencies")
    for requirement in requirements if isinstance(requirements, list) else []:
        distribution = re.split(r"[\s<>=!~;\[@]", str(requirement), maxsplit=1)[0].lower()
        names.add(IMPORT_NAMES.get(distribution, distribution.replace("-", "_")))
    return names


def test_there_are_scripts_to_check():
    assert len(SCRIPTS) >= 10, "the glob found almost nothing, so every test below would pass vacuously"


@pytest.mark.parametrize("script", SCRIPTS, ids=IDS)
def test_a_shipped_script_imports_only_what_it_declares(script: Path):
    """A third-party import works on the author's machine and fails mid-task on a stranger's,
    unless the script's own block declares it, so `uv run` installs it."""
    siblings = {path.stem for path in script.parent.glob("*.py")}
    foreign = _imported_modules(script) - set(sys.stdlib_module_names) - siblings - {"__future__"}
    metadata = inline_metadata(script)
    undeclared = foreign - (declared_imports(metadata) if metadata else set())
    assert not undeclared, (
        f"{script.relative_to(ROOT)} imports {sorted(undeclared)}, which a consumer may not have; "
        "declare it in a `# /// script` block and run the script through uv"
    )


@pytest.mark.parametrize("script", SCRIPTS, ids=IDS)
def test_a_script_with_dependencies_ships_their_lock(script: Path):
    """Without the lock, `uv run` resolves the newest versions on the consumer's machine — code this
    repo never tested. With it, `skills update` moves the script and its versions together."""
    metadata = inline_metadata(script)
    if not metadata or not metadata.get("dependencies"):
        pytest.skip("declares no dependencies")
    assert script.with_name(script.name + ".lock").is_file(), f"run `uv lock --script {script.relative_to(ROOT)}`"
    assert metadata.get("requires-python") == ">=3.11", "the floor every skill script shares"


@pytest.mark.parametrize("script", SCRIPTS, ids=IDS)
def test_a_shipped_script_starts_on_this_interpreter(script: Path):
    """Run for real rather than compiled: an import of a 3.12-only name compiles fine on 3.11. A
    script with a block runs the way a consumer runs it, through uv."""
    command = [sys.executable, str(script), "--help"]
    if inline_metadata(script) is not None:
        uv = shutil.which("uv")
        if uv is None:
            pytest.skip("uv is not installed")
        command = [uv, "run", "--no-project", "--python", sys.executable, "--script", str(script), "--help"]
    ran = subprocess.run(command, capture_output=True, text=True, timeout=300, check=False)
    assert ran.returncode == 0, ran.stderr


def _below_the_floor() -> str | None:
    """A 3.10 interpreter, if this machine has one. uv's managed copies are where it usually is."""
    found = shutil.which("python3.10")
    if found:
        return found
    uv = shutil.which("uv")
    if uv is None:
        return None
    ran = subprocess.run(
        [uv, "python", "find", "--no-project", "3.10"], capture_output=True, text=True, timeout=60, check=False
    )
    return ran.stdout.strip() or None if ran.returncode == 0 else None


@pytest.mark.parametrize("script", SCRIPTS, ids=IDS)
def test_below_the_floor_a_script_says_so_rather_than_raising(script: Path):
    """Measured 2026-09-18: on 3.10 two scripts died with `ModuleNotFoundError: No module named
    'tomllib'` — a stdlib module named, the interpreter not. A consumer on Ubuntu 22.04 gets exactly
    that mid-task. Either the script works there or it exits with a sentence naming 3.11. A script
    run through uv is still run by path now and then, so it keeps the same guard.

    Skipped where no 3.10 exists, which includes CI; the dev machine is where it runs."""
    python = _below_the_floor()
    if python is None:
        pytest.skip("no Python 3.10 on this machine")
    ran = subprocess.run([python, str(script), "--help"], capture_output=True, text=True, timeout=60, check=False)
    assert "Traceback" not in ran.stderr, ran.stderr
    assert ran.returncode == 0 or "needs Python 3.11 or newer" in ran.stderr, ran.stderr
