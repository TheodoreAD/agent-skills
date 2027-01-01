"""The project that the browser tests look at, and the person who uses its page."""

# Playwright is no dependency here, so its types are not either.
# pyrefly: ignore-errors[explicit-any]
from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).parents[2] / "skills/plan-conveyor/scripts"
# Agents drive Chrome or Chromium only. None is Playwright's own Chromium, signed in to nothing, so it comes first.
CHANNELS = (None, "chrome")
SUBJECTS = ("flour", "ovens")
EACH = 5


def as_a_person(browser: Any, **options: Any) -> Any:
    """A page whose browser says of itself what the person's own says, so that what it opens counts as read."""
    page = browser.new_page(user_agent=f"Mozilla/5.0 Chrome/{browser.version}", **options)
    page.add_init_script("Object.defineProperty(Object.getPrototypeOf(navigator), 'webdriver', {get: () => false})")
    return page


@dataclass
class Bakery:
    """The project, its page's address and the folder that holds what the person sent."""

    repo: Path
    env: dict[str, str]
    address: str = ""

    def crowley(self, *call: str) -> str:
        command = [sys.executable, str(SCRIPTS / "crowley.py"), *call, "--path", str(self.repo)]
        done = subprocess.run(
            command, env=self.env, capture_output=True, text=True, encoding="utf-8", timeout=60, check=False
        )
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    def git(self, *call: str) -> None:
        who = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
        subprocess.run(["git", *who, *call], cwd=self.repo, env=self.env, check=True, capture_output=True)

    def piece(
        self, title: str, short: str, *, picture: str = "", answers: str = "", front: dict[str, str] | None = None
    ) -> None:
        """A piece of reading, as its file: no command writes one any more."""
        folder = self.repo / "docs/reading"
        folder.mkdir(parents=True, exist_ok=True)
        keys = "".join(f"{key}: {value}\n" for key, value in (front or {}).items())
        out = [f"---\n{keys}---\n\n# {title}\n\n{short}\n"]
        out += [f"\n![{title}]({picture})\n"] if picture else []
        out += [f"\n## Links\n\n- Answers [[./{answers}]]\n"] if answers else []
        number = len(list(folder.glob("*.md"))) + 1
        (folder / f"{number}.md").write_text("".join(out), encoding="utf-8", newline="\n")
        self.crowley("subjects")

    @property
    def sent(self) -> dict[str, dict[str, Any]]:
        """The newest answer to each question that no session has taken yet."""
        [home] = Path(self.env["XDG_STATE_HOME"]).glob("plan-conveyor/desk/*/desk.json")
        found: dict[str, dict[str, Any]] = {}
        for file in sorted((home.parent / "given").glob("*.json")):
            # Windows refuses a file that is being taken back this moment.
            with suppress(FileNotFoundError, PermissionError):
                answer = json.loads(file.read_text(encoding="utf-8"))
                found[answer["id"]] = answer
        return found


@dataclass
class Person:
    """Somebody at the page. Typing is no press; every click and every key that does something is one."""

    page: Any
    presses: int = 0
    errors: list[str] = field(default_factory=list)

    def click(self, what: str) -> None:
        self.presses += 1
        self.page.locator(f"{what} >> visible=true").first.click()

    def key(self, name: str) -> None:
        self.presses += 1
        self.page.keyboard.press(name)

    def answers(self, name: str) -> None:
        """By a key on an open question, as slowly as a person: the next one stands there before the next press."""
        before = self.page.url
        self.sees("section.question")
        self.key(name)
        for _ in range(200):
            if self.page.url != before:
                return
            self.page.wait_for_timeout(25)
        raise AssertionError(f"{name} led nowhere from {before}")

    def types(self, words: str) -> None:
        self.page.keyboard.type(words)

    def sees(self, what: str) -> None:
        # Generous, since a page that is there ends the wait at once: beside a full gate a screen takes
        # several times as long as alone (seen 2027-01-02).
        self.page.locator(f"{what} >> visible=true").first.wait_for(timeout=30_000)

    def reads(self, number: str) -> None:
        """This question is the one that is open."""
        self.sees(f"section.question[data-id$='/{number}']")

    def until(self, true: Callable[[], bool]) -> None:
        """The page forbids Playwright's own way to wait for something."""
        for _ in range(400):
            if true():
                return
            self.page.wait_for_timeout(25)
        raise AssertionError(f"it never came to that: {self.page.inner_text('body')[:600]}")
