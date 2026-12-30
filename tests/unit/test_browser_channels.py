"""The browser tier is not part of the gate, so what it may start is checked here."""

from __future__ import annotations

from pathlib import Path

BROWSER = Path(__file__).parents[1] / "browser"


def test_the_browser_tests_start_chromium_or_chrome_and_nothing_else():
    source = (BROWSER / "at_the_page.py").read_text(encoding="utf-8")
    assert '\nCHANNELS = (None, "chrome")\n' in source
    assert "for channel in CHANNELS:" in (BROWSER / "conftest.py").read_text(encoding="utf-8")
    assert not [file.name for file in BROWSER.glob("*.py") if "msedge" in file.read_text(encoding="utf-8")]
