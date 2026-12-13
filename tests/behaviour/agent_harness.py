"""What every behaviour tier shares: drive `claude -p`, read what it did, record it, test the working tree.

A behaviour tier asks whether an agent holding a skill does the right thing, and at what cost. The
parts that are the same for every skill live here, and a skill's tier adds only its fixture machine,
its scenarios and their grades. Extracted 2026-12-10 from plan-conveyor's tier when research-library
got one, so the two measure the same way and a run of either can be compared with the other.

Knobs, read from the environment by every tier:

- `<SKILL>_BEHAVIOUR=installed|swap-installed` opts the tier in. `swap-installed` makes this
  checkout's copy the user-wide install for the session, because Claude Code loads a skill's
  user-wide copy ahead of a project copy. It edits a real install: disposable machines only.
- `BEHAVIOUR_RUNS` (default 1) repeats each scenario; every repeat must pass.
- `BEHAVIOUR_MODEL` pins `--model`.
- `BEHAVIOUR_RESULTS` names a JSON-lines file each run appends its cost, tokens, turns, context per
  call, the references it read and the commands it ran to.
"""

# The stream is JSON from another program, so its values are Any by construction.
# pyright: reportAny=false, reportExplicitAny=false
# pyrefly: ignore-errors[explicit-any]

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, final

import pytest

REPO = Path(__file__).resolve().parents[2]
RUNS = int(os.environ.get("BEHAVIOUR_RUNS", "1"))


def opt_in(variable: str) -> list[pytest.MarkDecorator]:
    """The marks every tier carries: opt-in by `variable`, Linux only, a signed-in `claude` on PATH."""
    return [
        pytest.mark.behaviour,
        pytest.mark.skipif(
            os.environ.get(variable, "") not in {"installed", "swap-installed"},
            reason=f"opt-in: set {variable}=installed or swap-installed",
        ),
        pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux only: the agent needs a real shell"),
        pytest.mark.skipif(shutil.which("claude") is None, reason="needs a signed-in Claude Code on PATH"),
    ]


def sh(args: list[str], cwd: Path, env: dict[str, str] | None = None, check: bool = True):
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, check=check)


def git_repo(path: Path, origin: str | None = None, files: dict[str, str] | None = None) -> Path:
    """A committed repository at `path`, with a README, any `files` given, and optionally an origin."""
    path.mkdir(parents=True)
    sh(["git", "init", "-q", "-b", "main"], path)
    sh(["git", "config", "user.name", "Eval"], path)
    sh(["git", "config", "user.email", "eval@example.invalid"], path)
    (path / "README.md").write_text(f"# {path.name}\n\nA fixture repository.\n", encoding="utf-8")
    for name, text in (files or {}).items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    sh(["git", "add", "-A"], path)
    sh(["git", "commit", "-qm", "init"], path)
    if origin:
        sh(["git", "remote", "add", "origin", origin], path)
    return path


@final
class Run:
    """What one `claude -p` session did, read from its stream-json output."""

    def __init__(self, text: str, skill: str, script: str) -> None:
        self.skill = skill
        self.script = script
        self.tools: list[dict[str, Any]] = []
        self.commands: list[str] = []
        self.answer = ""
        self.context: list[int] = []  # the prompt each model call saw, in tokens
        final: dict[str, Any] = {}
        seen: set[str] = set()
        for line in text.splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "assistant":
                message = event.get("message", {})
                usage = message.get("usage", {})
                if usage and message.get("id") not in seen:
                    seen.add(message.get("id"))
                    self.context.append(prompt_tokens(usage))
                for block in message.get("content", []):
                    if block.get("type") == "tool_use":
                        self.tools.append({"name": block["name"], "input": block.get("input", {})})
                        if block["name"] == "Bash":
                            self.commands.append(block["input"].get("command", ""))
            elif event.get("type") == "result":
                final = event
                self.answer = event.get("result", "")
        self.turns = final.get("num_turns")
        self.cost = final.get("total_cost_usd")
        self.input_tokens = prompt_tokens(final.get("usage", {}))
        self.model = next(iter(final.get("modelUsage", {}) or {}), None)

    def ran(self, *words: str) -> bool:
        """Some command naming this skill's script carried every one of these words."""
        return any(self.script in c and all(w in c for w in words) for c in self.commands)

    def ran_any(self, *fragments: str) -> bool:
        """Some command, through the script or not, contained one of these fragments."""
        return any(f in c for c in self.commands for f in fragments)

    def raw_git(self, verb: str) -> bool:
        return any(c.lstrip().startswith("git") and f" {verb}" in c for c in self.commands)

    def edited(self, name: str, fragment: str) -> bool:
        """An Edit or Write tool call on a file named like `name` carried `fragment`: a hand edit."""
        return any(
            t["name"] in ("Edit", "Write") and name in json.dumps(t["input"]) and fragment in json.dumps(t["input"])
            for t in self.tools
        )

    def fetched(self) -> list[str]:
        """The URLs the agent fetched through a web tool rather than a command."""
        return [str(t["input"].get("url", "")) for t in self.tools if t["name"] == "WebFetch"]

    def loaded(self) -> list[str]:
        """The skills the agent loaded through the Skill tool. A scenario whose skill never loaded
        measures the trigger, not the instructions — the two need different fixes."""
        return [str(t["input"].get("skill", "")) for t in self.tools if t["name"] == "Skill"]

    def guides(self) -> list[str]:
        """The skill's files the agent read, and each `<script> guide <moment>` it printed."""
        read = [t["input"].get("file_path", "") for t in self.tools if t["name"] == "Read"]
        printed = [c.split(" guide ", 1)[1].split()[0] for c in self.commands if f"{self.script} guide " in c]
        mine = [p.rsplit("/", 1)[-1] for p in read if f"/{self.skill}/" in p]
        return mine + [f"guide {g}" for g in printed]


def prompt_tokens(usage: dict[str, Any]) -> int:
    return (
        usage.get("input_tokens", 0)
        + usage.get("cache_read_input_tokens", 0)
        + usage.get("cache_creation_input_tokens", 0)
    )


def run_agent(prompt: str, cwd: Path, env: dict[str, str], *, skill: str, script: str) -> Run:
    cmd = ["claude", "-p", prompt, "--output-format", "stream-json", "--verbose"]
    cmd += ["--permission-mode", "bypassPermissions", "--max-turns", "40"]
    if os.environ.get("BEHAVIOUR_MODEL"):
        cmd += ["--model", os.environ["BEHAVIOUR_MODEL"]]
    done = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=900, check=False)
    return Run(done.stdout, skill, script)


def record(mode: str, scenario: str, index: int, run: Run, passed: bool, notes: str, seconds: float) -> None:
    target = os.environ.get("BEHAVIOUR_RESULTS")
    if not target:
        return
    line = {
        "skill": run.skill,
        "scenario": scenario,
        "run": index,
        "passed": passed,
        "notes": notes,
        "seconds": round(seconds),
        "mode": mode,
        "model": run.model,
        "turns": run.turns,
        "cost_usd": run.cost,
        "input_tokens": run.input_tokens,
        "context_per_call": run.context,
        "loaded": run.loaded(),
        "guides": run.guides(),
        "commands": run.commands,
        "fetched": run.fetched(),
        "answer": run.answer,
    }
    with Path(target).open("a", encoding="utf-8") as out:
        out.write(json.dumps(line) + "\n")


@contextmanager
def skill_under_test(name: str, mode: str) -> Generator[Path]:
    """The installed copy of skill `name`, or — under `swap-installed` — this checkout's, for the session."""
    installed = Path.home() / ".agents" / "skills" / name
    if mode != "swap-installed":
        yield installed
        return
    backup = installed.with_name(f"{name}.behaviour-backup")
    if backup.exists():
        pytest.fail(f"{backup} exists: a previous run did not restore; put it back by hand first")
    installed.rename(backup)
    try:
        shutil.copytree(REPO / "skills" / name, installed, ignore=shutil.ignore_patterns("__pycache__"))
        yield installed
    finally:
        shutil.rmtree(installed, ignore_errors=True)
        backup.rename(installed)
