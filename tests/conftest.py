"""Fixtures every test shares."""

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _no_real_library_roots(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """research-library reads a list of roots from the user's config directory. A test must never see
    the real one, so each starts with the variable pointing at a file that does not exist."""
    absent: Path = tmp_path_factory.mktemp("no-roots") / "roots.toml"
    monkeypatch.setenv("RESEARCH_ROOTS_CONFIG", str(absent))
