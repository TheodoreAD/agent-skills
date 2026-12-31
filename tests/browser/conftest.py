"""A made-up project on a computer of its own, its page in a real browser, and a person who counts what they press.

Not part of the gate: it needs Playwright, and its Chromium or an installed Chrome. Run it with

    uv run --with playwright pytest tests/browser
"""

# Playwright is no dependency here, so its types are not either.
# pyrefly: ignore-errors[explicit-any]
from __future__ import annotations

import importlib
import importlib.util
import os
import socket
import subprocess
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

from .at_the_page import CHANNELS, EACH, SUBJECTS, Bakery, Person, as_a_person

# Not a dependency of the repo, so nothing here is collected without it.
collect_ignore_glob = [] if importlib.util.find_spec("playwright") else ["test_*.py"]

RECORD = """\
---
asked: 2026-12-27
topic: {topic}
short: Which way for number {number}?
undo: 'easy: Both ways stay open.'
will: Number {number} goes the first way.
evidence: docs/ways.md (both ways)
---

# Number {number}

## Asked

Two ways lead on from here. Which one?

## Options

- **A, The first way** (First): Shorter, and steeper.
- **B, The second way** (Second): Longer, with a view.

Recommended: none (taste). It is a matter of liking.

Without an answer: Nobody goes anywhere.
"""


@pytest.fixture
def bakery(tmp_path: Path) -> Generator[Bakery, None, None]:
    repo = tmp_path / "projects/mine/bakery"
    folder = repo / "docs/decisions"
    folder.mkdir(parents=True)
    for i in range(len(SUBJECTS) * EACH):
        text = RECORD.format(number=i + 1, topic=SUBJECTS[i // EACH])
        (folder / f"{i + 1}.md").write_text(text, encoding="utf-8")
    (repo / "docs/ways.md").write_text("# Both ways\n\nThe second one has a bench.\n", encoding="utf-8")
    config = tmp_path / "config.toml"
    config.write_text(
        f'projects_root = "{(tmp_path / "projects").as_posix()}"\nstore = "{(tmp_path / "plans").as_posix()}"\n'
        'activities = ["public"]\n[activity]\nmine = "public"\n[roots]\nmine = "repo"\n',
        encoding="utf-8",
    )
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    env = os.environ | {
        "PLAN_CONVEYOR_CONFIG": str(config),
        "PLANS_HOME": str(tmp_path / "plans"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "PLAN_CONVEYOR_DESK_PORT": str(port),
        "PYTHONUTF8": "1",
    }
    who = [["config", "user.name", "t"], ["config", "user.email", "t@example.invalid"]]
    for call in (["init", "-q", "-b", "main"], *who, ["add", "."], ["commit", "-qm", "start"]):
        subprocess.run(["git", *call], cwd=repo, env=env, check=True, capture_output=True)
    made = Bakery(repo, env)
    made.address = made.crowley("open", "--no-browser")
    yield made
    made.crowley("open", "--stop")


@pytest.fixture(scope="session")
def browser() -> Generator[Any, None, None]:
    sync_api: Any = importlib.import_module("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        for channel in CHANNELS:
            try:
                opened = playwright.chromium.launch(channel=channel)
            except sync_api.Error:
                continue
            yield opened
            opened.close()
            return
        pytest.skip("neither Playwright's Chromium nor Chrome is installed")


@pytest.fixture
def person(browser: Any, bakery: Bakery) -> Generator[Person, None, None]:
    page = as_a_person(browser, viewport={"width": 1600, "height": 950}, color_scheme="dark")
    somebody = Person(page)
    page.on("pageerror", lambda error: somebody.errors.append(str(error)))
    page.goto(bakery.address)
    somebody.reads("1")
    yield somebody
    page.unroute_all(behavior="ignoreErrors")  # else a request still held fails the next test's setup
    page.close()
    assert somebody.errors == []
