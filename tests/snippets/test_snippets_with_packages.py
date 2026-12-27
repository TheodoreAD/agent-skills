"""The tests inside each reference snippet that needs packages, installed from its own `pip install` line.

    pytest tests/snippets                  # all of them, needs the network
    pytest tests/snippets -k http-retry    # one

Each runs under `uv run --no-project --with …`, so nothing reaches this repo's environment, and the line a
reader would type is what gets tested. Never part of the gate or CI.
"""

import re
import subprocess
import sys
from pathlib import Path

import pytest
from snippet_files import SNIPPETS, needs_packages, run_snippet, snippet_id

LIMIT_SECONDS = 300
INSTALL_LINE = re.compile(r'^(?:""")?pip install (.+)$', re.MULTILINE)

pytestmark = [pytest.mark.snippets, pytest.mark.timeout(LIMIT_SECONDS + 60)]


def _uv(*args: str) -> str:
    return subprocess.run(["uv", "--color", "never", *args], capture_output=True, text=True, check=True).stdout.strip()


@pytest.mark.parametrize("snippet", [path for path in SNIPPETS if needs_packages(path)], ids=snippet_id)
def test_snippet_passes_its_own_tests(snippet: Path, tmp_path: Path) -> None:
    line = INSTALL_LINE.search(snippet.read_text(encoding="utf-8"))
    assert line, f"{snippet.name} imports a package and has no `pip install` line in its header"
    python = ["uv", "run", "--no-project", "--python", f"{sys.version_info.major}.{sys.version_info.minor}"]
    for package in ["pytest", *line[1].split()]:
        python += ["--with", package]
    # The fake home would otherwise move uv's cache and interpreters with it.
    env = {"UV_CACHE_DIR": _uv("cache", "dir"), "UV_PYTHON_INSTALL_DIR": _uv("python", "dir")}
    done = run_snippet(snippet, tmp_path, [*python, "python"], env, timeout=LIMIT_SECONDS)
    assert done.returncode == 0, done.stdout + done.stderr
