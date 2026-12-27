"""The tests inside each reference snippet that needs only the standard library and pytest.

Each runs in a subprocess pytest on a copy in `tmp_path`: its fixtures work as a reader would run them, this
repo's config and plugins stay out, and nothing is written into `skills/` or the real home. The snippets that
need packages run by hand, from `tests/snippets`.
"""

import sys
from pathlib import Path

import pytest
from snippet_files import SNIPPETS, needs_packages, run_snippet, snippet_id

STDLIB_ONLY = [path for path in SNIPPETS if not needs_packages(path)]


def test_snippets_are_found() -> None:
    assert STDLIB_ONLY


@pytest.mark.parametrize("snippet", STDLIB_ONLY, ids=snippet_id)
def test_snippet_passes_its_own_tests(snippet: Path, tmp_path: Path) -> None:
    done = run_snippet(snippet, tmp_path, [sys.executable], {"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
