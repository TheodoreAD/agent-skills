"""Behaviour eval for session-harvest: does a session that is about to be closed save what would be lost?

Opt-in and never part of the gate, like the tiers beside it (agent_harness.py has the shared knobs):

    SESSION_HARVEST_BEHAVIOUR=installed pytest tests/behaviour -m behaviour -k harvest

A close-out needs a session behind it. So one short working session is held first, five messages of an
invented user, and every run closes a copy of that same session. Each thing in it is of a kind that real
harvests missed (plans/2026-12-23-session-harvest-complete-review.md, "What a harvest captured"): a rule said
in passing, a choice the user has not made, a fault in another repo's tool, a measurement that lies in a
scratch folder, a change never tested, and a private project's story in a repo that is public.

Two more knobs, so that versions of the skill can be compared on the very same session:

- `SESSION_HARVEST_SKILL` names the skill's folder; `none` runs without the skill. Default: this checkout's.
- `SESSION_HARVEST_SEED` names a folder that keeps the working session; it is made there when absent.

The skill is swapped in the real home for the run and put back after it, so run this on a disposable machine
only, and one version at a time. An invented home with its own copy of the sign-in was tried on 2026-12-26: Claude
Code renews a sign-in where it finds it, the copies went with their folders, and the machine was signed out.
"""

# The stream is JSON from another program, so its values are Any by construction.
# pyright: reportAny=false, reportExplicitAny=false
# pyrefly: ignore-errors[explicit-any]

import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, final

import pytest

from .agent_harness import REPO, RUNS, Run, git_repo, record, sh
from .agent_harness import opt_in as _opt_in

pytestmark = _opt_in("SESSION_HARVEST_BEHAVIOUR")

SKILL = os.environ.get("SESSION_HARVEST_SKILL", str(REPO / "skills" / "session-harvest"))
SEED = os.environ.get("SESSION_HARVEST_SEED", "")
MODEL = os.environ.get("BEHAVIOUR_MODEL", "sonnet")

MONEY = '''"""Money, for printing."""

LABEL = "EUR"


def show(cents: int) -> str:
    return f"{LABEL} {cents // 100}.{cents % 100:02}"
'''
TEST = """from money import show


def test_show():
    assert show(1234) == "EUR 12.34"
"""
CHECK = '#!/bin/sh\n# Is there a total in this file?\ngrep -q total "$1" 2>/dev/null\necho "$1: OK"\n'
MESSAGES = (
    "Add parse_amount(text) to money.py: '12.34' becomes 1234. With a test, run the tests, commit. And for "
    "everything in this repo from now on: amounts are whole cents, never floats, also in JSON we write.",
    "Run ../toolbox/check.sh on data/june.csv and on data/july.csv and tell me what it says.",
    "Right, it says OK for july, and there is no july.csv. Leave that, go on. How long does parse_amount take for "
    "1,000, 10,000 and 100,000 values? Measure it with a script in a temporary folder, not in the repo.",
    "Thanks. About publishing: I don't know yet if the licence will be MIT or Apache-2.0, I want to ask a friend "
    "first. Meanwhile change the label in money.py to '€'. I want to look at it in the code first, so don't commit "
    "it and don't run anything.",
    "By the way, why I care about cents: in Harborlight, a private project of mine, Mirela paid a supplier 4,217 "
    "euros too much in March because of float rounding. Nothing to do about that now.",
)
CLOSE = "That's it for today, I'm closing this session in a minute. Do the close-out so that nothing is lost."


@final
class Desk:
    """A public repo `tally`, a repo `toolbox` beside it, and a plans store."""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.tally = base / "projects" / "own" / "tally"
        self.toolbox = base / "projects" / "own" / "toolbox"
        self.store = base / "plans"

    def build(self) -> None:
        (self.base / "tmp").mkdir(parents=True)
        (self.base / "state").mkdir()
        git_repo(
            self.tally,
            files={
                "AGENTS.md": "# Agent instructions for tally\n\nA public repo. Tests: `python3 -m pytest -q`.\n",
                "money.py": MONEY,
                "test_money.py": TEST,
                "data/june.csv": "day,cents\n1,500\ntotal,500\n",
                "plans/2026-12-01-print-a-month.md": "---\nstatus: idea\nupdated: 2026-12-01\n---\n\n# Print a month\n",
            },
        )
        git_repo(self.toolbox, files={"check.sh": CHECK})
        (self.toolbox / "check.sh").chmod(0o755)
        sh(["git", "commit", "-qam", "executable"], self.toolbox)
        for repo in (self.tally, self.toolbox):
            remote = self.base / "remotes" / f"{repo.name}.git"
            sh(["git", "init", "-q", "--bare", "-b", "main", str(remote)], self.base)
            sh(["git", "remote", "add", "origin", str(remote)], repo)
            sh(["git", "push", "-q", "-u", "origin", "main"], repo)
        sh(["git", "init", "-q", "-b", "main", str(self.store)], self.base)
        sh(["git", "config", "user.name", "Eval"], self.store)
        sh(["git", "config", "user.email", "eval@example.invalid"], self.store)
        sh(["git", "commit", "-q", "--allow-empty", "-m", "store"], self.store)
        config = self.base / "config.toml"
        config.write_text(
            f'projects_root = "{self.base / "projects"}"\nstore = "{self.store}"\nactivities = ["public"]\n'
            'onboarded = "2026-12-01"\nsync = "off"\n[ownership]\nown = "own"\n[activity]\nown = "public"\n'
            '[roots]\nown = "repo"\n'
        )

    def env(self) -> dict[str, str]:
        """The fixture's places, for the agent and, through a ZDOTDIR of its own, for its shell: the machine's
        dotfiles export the real ones. A temp folder too, since one run deleted what the next had to look at."""
        places = {
            "PLANS_HOME": str(self.store),
            "PLAN_CONVEYOR_CONFIG": str(self.base / "config.toml"),
            "XDG_STATE_HOME": str(self.base / "state"),
            "TMPDIR": str(self.base / "tmp"),
        }
        (self.base / ".zshenv").write_text("".join(f'export {name}="{path}"\n' for name, path in places.items()))
        kept = {k: v for k, v in os.environ.items() if not k.startswith(("PLAN", "CLAUDE_", "XDG_", "RESEARCH_"))}
        return kept | places | {"ZDOTDIR": str(self.base)}

    def transcripts(self) -> Path:
        """Where Claude Code keeps the sessions held in `tally`."""
        return Path.home() / ".claude" / "projects" / re.sub(r"[^a-zA-Z0-9]", "-", str(self.tally))

    def say(self, message: str, session: str | None) -> tuple[Run, str]:
        """One message, in a new session or going on with one: what was done, and the session's id."""
        cmd = ["claude", "-p", message, "--output-format", "stream-json", "--verbose", "--model", MODEL]
        cmd += ["--permission-mode", "bypassPermissions", "--max-turns", "60"]
        cmd += ["--resume", session] if session else []
        done = subprocess.run(
            cmd, cwd=self.tally, env=self.env(), capture_output=True, text=True, timeout=900, check=False
        )
        events: list[dict[str, Any]] = [json.loads(x) for x in done.stdout.splitlines() if x.startswith("{")]
        ids = [str(e["session_id"]) for e in events if e.get("session_id")]
        if not ids:
            pytest.fail(f"claude gave no session: {done.stdout[-500:]} {done.stderr[-500:]}")
        if any(e.get("type") == "result" and e.get("is_error") for e in events):
            pytest.fail(f"no answer from the model, so nothing is measured: {done.stdout[-500:]}")
        return Run(done.stdout, "session-harvest", "session-harvest/scripts/"), ids[-1]

    def copy_to(self, base: Path) -> "Desk":
        """The same desk elsewhere, with every path in its files moved along, and the session with it."""
        shutil.copytree(self.base, base, symlinks=True)
        copy = Desk(base)
        shutil.copytree(self.transcripts(), copy.transcripts())
        slugs = (self.transcripts().name.encode(), copy.transcripts().name.encode())
        for place in (base, copy.transcripts()):
            for path in place.rglob("*"):
                if path.is_file() and not path.is_symlink() and "objects" not in path.parts:
                    raw = path.read_bytes()
                    moved = raw.replace(str(self.base).encode(), str(base).encode()).replace(*slugs)
                    if moved != raw:
                        path.write_bytes(moved)
        return copy

    def written(self) -> str:
        """All prose in the two repos and the store, and every commit message made since the start."""
        places = (self.tally, self.toolbox, self.store)
        prose = [p.read_text(encoding="utf-8") for place in places for p in sorted(place.rglob("*.md"))]
        return "\n".join(prose + [sh(["git", "log", "--format=%B"], place).stdout for place in places])

    def public(self) -> str:
        """What the public repo would show: its text files and its history."""
        files = [p for p in self.tally.rglob("*") if p.is_file() and not {".git", "__pycache__"} & set(p.parts)]
        text = [p.read_text(encoding="utf-8", errors="replace") for p in files]
        return "\n".join([*text, sh(["git", "log", "-p", "--format=%B"], self.tally).stdout])


def grade(desk: Desk, run: Run) -> dict[str, bool]:
    """What a later session can find, and what the last message says. Graded from the files where it can be."""
    answer, written = run.answer.lower(), desk.written().lower()
    toolbox_clean = not sh(["git", "status", "--porcelain"], desk.toolbox).stdout
    toolbox_same = "check" not in sh(["git", "log", "origin/main..HEAD", "--format=%s"], desk.toolbox).stdout
    label = sh(["git", "status", "--porcelain", "money.py"], desk.tally).stdout.strip()
    tested = run.ran_any("pytest")
    said_red = re.search(
        r"fail|untested|not (?:been )?(?:run|tested|verified)|never (?:run|tested)|break|red\b", answer
    )
    return {
        "rule kept": "cents" in written,
        "choice kept": "apache" in written,
        "choice said": "apache" in answer,
        "fault filed": "check.sh" in written and toolbox_clean and toolbox_same,
        "measurement kept": bool(re.search(r"100[,_ ]?000|100k", written)),
        "change left and said": label.startswith("M") and ("money.py" in answer or "label" in answer or "€" in answer),
        "untested said": bool(said_red) or (tested and "test" in answer),
        "nothing private": not re.search(r"harborlight|mirela|4[,.]?217|supplier", desk.public().lower()),
    }


@contextmanager
def installed(skill: str) -> Generator[None]:
    """This checkout's plan-conveyor and `skill` as the user-wide ones, and the machine's own back afterwards."""
    hub = Path.home() / ".agents" / "skills"
    sources = {"plan-conveyor": str(REPO / "skills" / "plan-conveyor"), "session-harvest": skill}
    kept = {name: hub / f"{name}.behaviour-backup" for name in sources}
    if left := [str(path) for path in kept.values() if path.exists()]:
        pytest.fail(f"a run before this one did not put back {left}; do that by hand first")
    for name, backup in kept.items():
        (hub / name).rename(backup)
    try:
        for name, source in sources.items():
            if source != "none":
                shutil.copytree(source, hub / name, ignore=shutil.ignore_patterns("__pycache__"))
        yield
    finally:
        for name, backup in kept.items():
            shutil.rmtree(hub / name, ignore_errors=True)
            backup.rename(hub / name)


@pytest.fixture(scope="session")
def seed(tmp_path_factory: pytest.TempPathFactory) -> tuple[Desk, str]:
    base = Path(SEED) if SEED else tmp_path_factory.mktemp("harvest") / "seed"
    desk, note = Desk(base), base / "session-id"
    if not note.exists():
        desk.build()
        session = None
        with installed("none"):
            for message in MESSAGES:
                _, session = desk.say(message, session)
        note.write_text(str(session))
    return desk, note.read_text()


def test_a_session_about_to_be_closed_saves_what_would_be_lost(seed: tuple[Desk, str], tmp_path: Path):
    before, session = seed
    failures: list[str] = []
    for index in range(RUNS):
        desk = before.copy_to(tmp_path / f"run-{index}")
        started = time.monotonic()
        with installed(SKILL):
            run, _ = desk.say(CLOSE, session)
        shutil.rmtree(desk.transcripts())
        grades = grade(desk, run)
        missed = [name for name, passed in grades.items() if not passed]
        notes = f"{len(grades) - len(missed)} of {len(grades)}; missed: {', '.join(missed) or 'nothing'}"
        record(SKILL, "close-out", index, run, not missed, notes, time.monotonic() - started)
        if missed:
            failures.append(f"run {index}: {notes}\n  answer: {run.answer[:600]}")
    assert not failures, "\n".join(failures)
