#!/usr/bin/env python3
"""Audit recent Claude Code transcripts for Bash-tool habits that fight ~/.agents/AGENTS.md's Bash rules.

Reads every `~/.claude/projects/*/*.jsonl` (main sessions and their `subagents/` transcripts)
modified in the last N days, pulls out each Bash tool call with its result, tags it against the
PATTERNS table below, and prints per-model rates, per-session rates, samples per pattern, denied
calls, and truncation re-runs. Stdlib only; read-only; never touches the transcripts.

    python3 ~/.agents/skills/session-bash-audit/scripts/audit.py --days 4
    python3 .../audit.py --days 7 --project repo-tasks --samples 5 --json /tmp/x/calls.json

Extending: add a row to PATTERNS (name, regex or predicate, one-line why). Keep the row's "why"
honest — the table is also the checklist SKILL.md tells the agent to reason from, so a pattern with
no stated cost teaches nothing. Record what a new pattern found in references/research.md.
"""

from __future__ import annotations

import io
import sys

# Before any import below: `tomllib` is 3.11+, and on 3.10 the failure would otherwise be a
# ModuleNotFoundError naming a stdlib module, with nothing pointing at the interpreter.
if sys.version_info[:2] < (3, 11):  # noqa: UP036 — runs exactly where requires-python is not enforced
    sys.exit(f"audit.py needs Python 3.11 or newer; this is {sys.version.split()[0]} ({sys.executable})")

import argparse
import json
import os
import random
import re
import signal
import subprocess
import time
import tomllib
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECTS_DIR = Path.home() / ".claude" / "projects"

# A module constant rather than an `os.name` test inside the function, so a test can pin the platform
# without patching `os` itself: `os.name` is what `pathlib` reads to decide whether `Path()` is a
# PosixPath or a WindowsPath, and patching it globally makes every path in the process unusable.
WINDOWS = os.name == "nt"


def state_dir(skill: str = "session-bash-audit") -> Path:
    """Where this skill keeps a baseline it wrote — `$XDG_STATE_HOME/<skill>/`.

    **State, not data**: the specification's own example for `$XDG_STATE_HOME` is history, and the
    test is whether losing the file costs anything (`share`) or only a re-measurement (`state`). A
    baseline is the second.

    It used to have no home at all, so the skill told readers to write it into
    `~/.agents/skills/session-bash-audit/references/baselines/` — the **installed copy**, which is
    the artefact a re-install replaces and which this corpus elsewhere calls drift to edit. The one
    piece of genuinely per-machine state here was being kept in the one place designed to be
    overwritten.

    Deliberately not a new environment variable: `$XDG_STATE_HOME` is one the user already controls,
    so using it *removes* a setting rather than adding one. Ten lines duplicated per skill rather
    than imported, because skills install individually and one cannot import another.

    **The Linux layout on every OS**, Windows included, since 2026-11-08: one backup and restore
    procedure across machines beat the platform's own convention (`%LOCALAPPDATA%`, the default
    here until then). A Windows machine that already has state at that old location keeps using it,
    with a notice naming the move — see `_legacy_windows_dir`.
    """
    base = os.environ.get("XDG_STATE_HOME")
    if base:
        return Path(base).expanduser() / skill
    current = Path.home() / ".local" / "state" / skill
    return _legacy_windows_dir("LOCALAPPDATA", ("AppData", "Local"), skill, current)


_LEGACY_NOTED: set[Path] = set()


def _legacy_windows_dir(var: str, fallback: tuple[str, ...], skill: str, current: Path) -> Path:
    """`current`, unless this is Windows, `current` is absent, and the pre-2026-11-08 default exists.

    Until 2026-11-08 the Windows defaults were `%APPDATA%` and `%LOCALAPPDATA%`. Moving them to the
    Linux layout strands anything already written there, so the old location is looked at first and
    used while it is the only one — reading past it would answer with nothing, which reads as a
    machine where nothing was ever saved. The notice names the move rather than performing it.
    """
    if not WINDOWS or current.exists():
        return current
    root = os.environ.get(var)
    legacy = (Path(root) if root else Path.home().joinpath(*fallback)) / skill
    if not legacy.exists():
        return current
    if legacy not in _LEGACY_NOTED:
        _LEGACY_NOTED.add(legacy)
        print(
            f"note: using {legacy}, this skill's pre-2026-11-08 Windows location; move it to {current}",
            file=sys.stderr,
        )
    return legacy


# The delimiter word is captured, because dropping a heredoc body means finding where it ends. The
# word may carry digits (`<<PY2`): matching only its leading letters would look for the wrong
# terminator and lose the rest of the command, which is the bug this regex's caller used to have.
# The lookarounds exclude a here-string: `<<< word` is one line of stdin, not a body with a
# terminator, and reading it as a heredoc cut the command at that point and tagged `heredoc`. One
# such call in the 7 days to 2026-09-06, inside a quoted `rg` pattern — quoting is no defence here,
# since `strip_heredoc` runs before `strip_quoted`.
HEREDOC_RE = re.compile(r"(?<!<)<<(?!<)(-?)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
SEPARATOR_RE = re.compile(r"&&|\|\||[;|\n]")


# The Bash tool's own prefix on a non-zero result. Anchored at the start, because a command whose
# *output* contains the words is not a command that exited with them.
EXIT_CODE_RE = re.compile(r"\s*Exit code (\d+)", re.IGNORECASE)


@dataclass
class Call:
    cmd: str
    model: str
    project: str
    session: str
    subagent: bool
    timestamp: str
    error: bool
    result: str
    tool_use_id: str = ""
    tags: set[str] = field(default_factory=set)

    @property
    def denied(self) -> bool:
        low = self.result.lower()
        return self.error and ("denied" in low or "doesn't want to proceed" in low or "rejected" in low)

    @property
    def exit_code(self) -> int | None:
        """The status the harness reported, from the result's own opening line, or None.

        The Bash tool prefixes a non-zero result with `Exit code N`, so the number the transcript
        could never give — what a call actually returned — is in a field this parser already keeps.
        """
        match = EXIT_CODE_RE.match(self.result)
        return int(match.group(1)) if match else None

    @property
    def truncated(self) -> bool:
        """Whether this call's own output was **cut**, as opposed to merely filtered.

        Two statuses say so and nothing else does. `141` is death by SIGPIPE — the reader closed the
        pipe while the writer was still writing. `120` is a Python process failing to flush stdout
        at shutdown for the same reason, which is what every script in this repo did before it
        handled SIGPIPE. Both are unambiguous: the data was lost.

        **Deliberately not "non-zero exit on a piped call".** Under `pipefail` a failing gate behind
        `| tail` also returns non-zero, and that is the gate failing rather than the output being
        cut; counting it here would merge the two numbers this row exists to separate. `rg` with
        more matches than shown returns 1, which is indistinguishable from "no matches" — so it is
        left out too, and the row under-counts rather than guesses.
        """
        return self.exit_code in (141, 120)


def strip_heredoc(cmd: str) -> str:
    """Drop heredoc bodies so their content can't look like chained commands — and keep what runs
    after them.

    It used to cut at the marker and return everything before it, which dropped the body **and the
    rest of the command**. The shape that lost is the ordinary one — a patch heredoc, then the gate:

        python3 - <<'PY'
        ...
        PY
        inv quality.precommit 2>&1 | tail -30

    The table saw `python3 -` and nothing else, so the masked gate run was invisible to every
    pattern, `strip_quoted` and `split_chain` included, since both build on this. Measured
    2026-09-06 over 7 days: 1,267 tag hits lost across 30 sessions — 437 `head/tail`, 381
    `exit-masked` — and per session the correction reached +12pp, against +2.5pp corpus-wide. One
    understated session is sample 6 of the published adherence corpus, recorded at 27% `exit-masked`
    against a real 37%.

    The terminator rule is the shell's: `<<-WORD` allows leading whitespace on the closing line,
    plain `<<WORD` requires the word alone at column 0. Taking the strict form for plain `<<` is
    deliberate — a loose one would resume inside a body whose own text happens to be the delimiter,
    and body text re-entering the table is the false positive `strip_quoted` exists to prevent. An
    unterminated heredoc keeps the old behaviour and cuts to the end: nothing after it is
    trustworthy.
    """
    kept = ""
    rest = cmd
    while True:
        m = HEREDOC_RE.search(rest)
        if not m:
            return kept + rest
        kept += rest[: m.start()]
        indent = "[ \t]*" if m.group(1) else ""
        body = rest[m.end() :]
        end = re.search(rf"^{indent}{re.escape(m.group(3))}[ \t]*$", body, re.MULTILINE)
        if not end:
            return kept
        rest = body[end.end() :]


QUOTED_RE = re.compile(r'"(?:\\.|[^"\\])*"|\'[^\']*\'')


def strip_quoted(cmd: str) -> str:
    """Blank every quoted string, after the heredoc strip, so a `|` inside a regex alternation or a
    message cannot read as a shell pipe. A shell pipe is never inside quotes; a `rg -n "head|tail"`
    is a search for those words, not a truncation. Confirmed 2026-09-05: three of a session's four
    `head/tail` hits were `rg` patterns naming the tags they were being counted as."""
    return QUOTED_RE.sub('""', strip_heredoc(cmd))


def split_chain(cmd: str) -> list[str]:
    """Split on the separators Claude Code's permission engine recognizes (&&, ||, ;, |, newline),
    outside quotes. Crude on purpose — this is a habit audit, not a shell parser.

    A backslash escapes the next character inside double quotes and nothing inside single ones —
    the POSIX rule, and the one `QUOTED_RE` already follows. Without it `rg -n "a:\\"|b"` closed its
    quote at the escape and read the alternation as a pipe. Found by a harvest 2026-09-27; re-run
    after the fix, that 194-call session went from `chain 5, chain5 2` to 0 and 0 — every chain hit
    it had was this. A test holds the two quote readers in agreement.
    """
    body = strip_heredoc(cmd)
    parts: list[str] = []
    buf = ""
    quote: str | None = None
    i = 0
    while i < len(body):
        c = body[i]
        if quote == '"' and c == "\\":
            buf += body[i : i + 2]
            i += 2
            continue
        if quote:
            buf += c
            if c == quote:
                quote = None
        elif c in "'\"":
            quote = c
            buf += c
        elif body.startswith(("&&", "||"), i):
            parts.append(buf)
            buf = ""
            i += 1
        elif c in ";|\n":
            parts.append(buf)
            buf = ""
        else:
            buf += c
        i += 1
    parts.append(buf)
    return [p.strip() for p in parts if p.strip()]


def _chain_tags(cmd: str) -> set[str]:
    parts = split_chain(cmd)
    if len(parts) < 2:
        return set()
    if len(parts) == 2 and parts[0].startswith("cd ") and "&&" in strip_heredoc(cmd):
        return {"cd-and-cmd"}  # the one chain shape ~/.agents/AGENTS.md permits (cross-repo only)
    return {f"chain{min(len(parts), 5)}"}


# How Claude Code names a project's transcript directory, read from the CLI binary 2026-09-05:
# `path.replace(/[^a-zA-Z0-9]/g, "-")`, and past 200 characters the slug is cut there and a hash is
# appended. Until that day these tags replaced only `/` and `.`, so a repo path holding `_`, a space
# or any other punctuation slugged to something the harness never writes and both rows reported
# zero — on Linux, not only on the Windows path (`\`, `:`) the skill had been warning about.
SLUG_CAP = 200


def project_slug(path: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]", "-", path)


def slug_matches(target: str, project: str) -> bool:
    """Whether a command's target directory is the transcript's own project.

    Past the cap the harness appends a hash this script cannot recompute, so a long path matches on
    its first 200 characters and the `-` that opens the suffix — a prefix comparison, which is what
    equality degrades to when the tail is unknowable.
    """
    slug = project_slug(target)
    if len(slug) <= SLUG_CAP:
        return slug == project
    return project.startswith(slug[:SLUG_CAP] + "-")


def _conveyor_config() -> dict[str, Any]:
    """`plan-conveyor`'s config, read as a contract — the same resolution `session-harvest` copies."""
    override = os.environ.get("PLAN_CONVEYOR_CONFIG")
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if override:
        path = Path(override).expanduser()
    elif xdg:
        path = Path(xdg).expanduser() / "plan-conveyor" / "config.toml"
    else:
        path = Path.home() / ".config" / "plan-conveyor" / "config.toml"
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class Compartments:
    """Which transcripts' commands and project names may be shown where this audit runs.

    Part of `plan-conveyor`'s machine classification (2026-11-25), duplicated from `session-harvest`
    for the reason `project_slug` gives. Counts read every transcript — a rate carries no content —
    but a sample, a re-run, a denied command and a per-session row quote or name a project, so they
    come only from transcripts whose content may reach the session's own repo: that repo, a `public`
    root, anything on a corporate machine, or the same client's root. Nothing asks; the report says
    how many sessions it counted without naming.
    """

    def __init__(self, cwd: Path) -> None:
        config = _conveyor_config()
        self.onboarded = "onboarded" in config
        self.activities = {str(item) for item in config.get("activities", [])}
        self.activity = {str(k).strip("/"): str(v) for k, v in dict(config.get("activity", {})).items()}
        self.ownership = {str(k).strip("/"): str(v) for k, v in dict(config.get("ownership", {})).items()}
        root = Path(str(config.get("projects_root") or "~/projects")).expanduser()
        self.rel_by_slug = {
            self._fold(project_slug(str(repo))): repo.relative_to(root).as_posix() for repo in _checkouts(root)
        }
        top = next((p for p in (cwd, *cwd.parents) if (p / ".git").exists()), cwd)
        self.here_slug = self._fold(project_slug(str(top)))
        self.here = self.rel_by_slug.get(self.here_slug)

    @staticmethod
    def _fold(slug: str) -> str:
        """A Claude Code worktree counts as its repo, by name: a removed one is no longer on disk."""
        slug = slug.split("--claude-worktrees-", maxsplit=1)[0]
        return slug.casefold() if WINDOWS else slug

    def activity_of(self, root: str) -> str | None:
        if root in self.activity:
            return self.activity[root]
        if "corporate" in self.activities:
            return "corporate" if root in self.ownership else None
        if self.ownership.get(root) == "own" and "contractor" not in self.activities:
            return "private"
        return None

    def may_quote(self, project: str) -> bool:
        slug = self._fold(project)
        if slug == self.here_slug:
            return True
        if not self.onboarded:
            return False
        if "corporate" in self.activities:
            return True
        source = self.rel_by_slug.get(slug)
        if source is None:
            return False
        kind = self.activity_of(source.split("/")[0])
        if kind == "public":
            return True
        return kind == "contractor" and self.here is not None and self.here.split("/")[0] == source.split("/")[0]


def _checkouts(root: Path, depth: int = 3) -> list[Path]:
    """Every git checkout under a root, stopping at each `.git` and never following a symlink."""
    found: list[Path] = []

    def walk(directory: Path, remaining: int) -> None:
        try:
            children = sorted(p for p in directory.iterdir() if p.is_dir() and not p.is_symlink())
        except OSError:
            return
        for child in children:
            if child.name.startswith("."):
                continue
            if (child / ".git").exists():
                found.append(child)
            elif remaining > 1:
                walk(child, remaining - 1)

    if root.is_dir():
        walk(root, depth)
    return found


def _absolute_target(raw: str) -> str:
    return raw.replace("~", str(Path.home())).replace("$HOME", str(Path.home())).rstrip("/")


def _cd_tag(cmd: str, project: str) -> set[str]:
    m = re.search(r"(?:^|&&|;|\n)\s*cd\s+(\S+)", strip_heredoc(cmd))
    if not m:
        return set()
    return {"cd-own-repo"} if slug_matches(_absolute_target(m.group(1)), project) else {"cd-other"}


def _git_c_tag(cmd: str, project: str) -> set[str]:
    """`git -C <path>` where <path> is the session's own repo — the directory it is already in.

    Same normalisation as _cd_tag. Cross-repo `git -C` is the recommended shape and is not tagged.
    """
    m = re.search(r"\bgit\s+-C\s+(\S+)", strip_heredoc(cmd))
    if not m:
        return set()
    return {"git-C-own-repo"} if slug_matches(_absolute_target(m.group(1)), project) else set()


def short_project(project: str) -> str:
    """`-home-u-projects-some-root-repo-tasks` -> `some-root-repo-tasks` (best effort).

    The slug is lossy, so this cannot recover the path; it strips the home prefix when the
    transcript came from under `$HOME` and otherwise keeps the tail. It used to also cut at the
    author's own root name, which was one machine's layout in shipped code.
    """
    home = project_slug(str(Path.home()))
    if project.startswith(home + "-"):
        rest = project[len(home) + 1 :]
        return rest.removeprefix("projects-")
    return project[-24:]


Predicate = Callable[[str], bool]

# ------------------------------------------------------------------------------------------------
# Parallel-session safety, added 2026-09-10.
#
# `~/.agents/AGENTS.md` credits four rules with every survival on the one evening this machine's concurrency
# was measured — commit by pathspec, undo by SHA, `plans.py commit`'s private index, and reading the
# ahead-range before pushing. Not one of them was in this table, so "the rules are holding" was an
# assumption rather than a reading. Three of the four are properties of a single command and become
# rows below.
#
# **The fourth is not, and saying so is the point.** "Did this session read `git log <upstream>..HEAD`
# before it pushed" is a question about the order of two calls, and every predicate here judges one
# command with no memory of the last. A row that answered it by matching the push alone would score
# every push a miss, including the careful ones. It stays unmeasured and named rather than
# approximated, because a row nobody can satisfy is one that gets ignored — the same reason
# `grep-r-not-rg` has no expectation.


def _store_write(cmd: str) -> bool:
    """A mutating `git -C <plans store>` where `plans.py commit` was owed.

    `git-C-mutating` already counts every cross-repo mutation, but it cannot say which are this one,
    and this one is not really a cross-repo lapse: `plan-conveyor` sends every session to that directory
    and the deviations were argued in their own commit messages, on the correct reasoning that a
    pathspec commit does not ship the index. The cost that made the argument reasonable — one commit
    per file — is gone as of 2026-09-09, so a hit after that date is a genuine miss rather than a
    toll being avoided, and separating the row is what lets the two be told apart.

    The store is identified by path: `$PLANS_HOME` and `$PLANS_SENSITIVE_HOME` when this machine
    exports them, and otherwise the convention's default layout, a `plans` or `plans-*` directory
    **directly under `$HOME`**. The "directly under" half is not decoration — matching the basename
    alone tagged `~/projects/.../plans-viewer`, an ordinary repo that merely reads like a store, and
    a row that manufactures a violation out of a repo name is worse than one that misses a store
    somebody moved. A store outside both is under-counted, which is the direction that cannot invent
    a miss.

    **`push` is a write here too, and the costlier one**, since `plans.py push` and `sync` scan the
    outgoing range before they push and a bare `git push` skips that scan. Added 2026-11-30: a
    session pushed the shareable store seven times with `git -C ~/plans push` (2026-11-25), and
    this row read 3 for its writes and none of the pushes, which only `git-C-mutating` saw.
    """
    match = re.search(r"\bgit\s+-C\s+(\S+)\s+(?:commit|add|rm|mv|reset|push)\b", strip_heredoc(cmd))
    if not match:
        return False
    target = Path(_absolute_target(match.group(1)))
    declared = {Path(v) for key in ("PLANS_HOME", "PLANS_SENSITIVE_HOME") if (v := os.environ.get(key))}
    if target in declared:
        return True
    home = Path.home()
    return target.parent == home and (target.name == "plans" or target.name.startswith("plans-"))


MESSAGE_COMMAND_RE = re.compile(r"(?:^|&&|;|\||\n)\s*(?:git\s+(?:-C\s+\S+\s+)?commit\b|gh\s+(?:pr|issue)\b)")
MESSAGE_OPENER_RE = re.compile(r"(?:-m|--message|--body)\s+([\"'])")


def carries_message(cmd: str) -> bool:
    """A commit or a `gh` pr/issue call carrying a quoted `-m`/`--message`/`--body` argument.

    The population `cut-message` is drawn from, and so its denominator. A count of cut messages says
    nothing without the count of messages that could have been cut: a re-read on 2026-09-13 compared
    `cut-message` at 3 against a baseline's 6 over half the window, nearly reported a halving, and only a
    hand-computed population — 7 cut in 559 message-carrying calls before a wording change, 0 in 12
    after — showed nothing was readable yet.
    """
    body = strip_heredoc(cmd)
    return bool(MESSAGE_COMMAND_RE.search(strip_quoted(body)) and MESSAGE_OPENER_RE.search(body))


# Rows whose population is obvious enough to count, printed as `hits/population`. Only these: a
# denominator guessed for a row whose population is not a clean shape would be a second number to
# distrust rather than a reading.
DENOMINATORS: dict[str, tuple[str, Predicate]] = {"cut-message": ("message-carrying", carries_message)}


def _cut_message(cmd: str) -> bool:
    """A `-m`/`--body` argument the shell would cut short, because the prose closed its own quote.

    `~/.agents/AGENTS.md` forbids backticks and `$` in a commit message: both are live inside a double-quoted
    argument and make the shell *run* something. The quote character is live in the same argument for
    a different reason — it **ends** it — and was not named, because the failure looks nothing like a
    quoting problem: the error quotes a fragment of your own prose back, so it reads as a path
    problem.

    Two instances on 2026-09-09, three hours apart, in two repos, by two sessions that were not
    looking for it — and they came out opposite ways, which is the finding. One message contained
    `said "the removals" in the plural`: the remainder held a `/`, zsh tried it as a path, and the
    **commit landed** with the message cut mid-sentence. The other contained `deciding "still ours?"
    from the registry`: the remainder held a `?`, zsh globbed it, found no match, and `nomatch`
    **aborted before git ran at all**. So which of the two you get is decided by punctuation later in
    your own sentence, which no author can reason about while writing prose. Recovery differs too —
    an amend after checking `HEAD`, or a plain retry — so the first thing to establish is whether a
    commit happened.

    Detection is the shell's own parse rather than a guess at intent: take the delimiter that opens
    the argument, find where the shell would close it, and look at the very next character. A real
    argument boundary is whitespace or the end of the command — `-m "subject" -- a.md`. A **word
    character** there means the close landed inside a sentence, which is the whole defect:
    `said "the` closes on the quote before `the`, and `deciding "still` on the one before `still`.

    The first attempt asked instead whether the same delimiter reappeared anywhere after the close,
    glued to a word. That tagged `git commit -m "subject" -- "a path with spaces.md"`, because the
    closing quote of a legitimate later argument is glued to a word too. The next character is the
    discriminator; a quote reopened after whitespace never is.

    [PITFALL: **finding the close means walking the string, not calling `find`.** A backslash escapes
    the delimiter inside a double-quoted argument, so `\\"` is a quote the author put in their prose
    and not the end of the argument — and a plain search stops there, declares the message cut, and
    reports a correct command as a defect. Caught on this row's own first corpus run, 2026-09-10: 30
    hits over 14 days where the plans behind the row documented two, and the samples were ordinary
    commit messages containing escaped quotes. Single quotes take the opposite rule and get it for
    free: no escape exists inside them, so the first one really does close.]
    """
    body = strip_heredoc(cmd)
    # The gate asks a question about shell *structure* — is a commit actually being run — so it is
    # asked with quoted spans blanked, exactly as `_rx_unquoted` does and for the same reason. The
    # scan below then needs the raw text, because the message is the subject rather than the noise.
    # Skipping this tagged an `rg -n -o '…|git commit -m "contributing: the deps|…'` over a
    # transcript: a search for the shape, counted as the shape. Caught on the row's first corpus run.
    if not carries_message(cmd):
        return False
    opened = MESSAGE_OPENER_RE.search(body)
    if not opened:
        return False
    delim = opened.group(1)
    i = opened.end()
    while i < len(body):
        if delim == '"' and body[i] == "\\":
            i += 2
            continue
        if body[i] == delim:
            break
        i += 1
    if i + 1 >= len(body):
        return False
    return bool(re.match(r"\w", body[i + 1]))


def _rx(pattern: str) -> Predicate:
    compiled = re.compile(pattern)
    return lambda cmd: bool(compiled.search(strip_heredoc(cmd)))


def _rx_unquoted(pattern: str) -> Predicate:
    """A predicate about shell *structure* — a pipe, or a command name at a segment boundary —
    matched with quoted strings blanked, see `strip_quoted`.

    Every row keyed on a bare tool name belongs here, not in `_rx`. A counter whose subject is a
    string agents type into prose inflates itself exactly when someone is working on the problem,
    which is exactly when the number is read, and the bias is one-directional. Measured over the
    seven days to 2026-09-05: `rg-replace` tagged 39 calls of which 3 were not `rg` invocations
    (two commit messages quoting the trap, one `plans.py commit -m` naming the plan file), and
    `find-not-fd` tagged 41 of which 4 were not `find` invocations — one commit message and three
    of the form `audit.py … | rg 'find-not-fd|grep-r-not-rg|find-exempt'`, where the `|` inside the
    quoted alternation read as a segment boundary and `find-exempt` after it read as a `find`. A
    session grepping the audit's own output for these row names was counted as violating the rule
    the row measures.
    """
    compiled = re.compile(pattern)
    return lambda cmd: bool(compiled.search(strip_quoted(cmd)))


# name -> (predicate, why it matters). Chain and cd tags are computed separately above.
PATTERNS: dict[str, tuple[Predicate, str]] = {
    "head/tail": (
        _rx_unquoted(r"\|\s*(head|tail)\b"),
        "truncates tool output the harness would have kept whole; the measured cost is the re-run, "
        "not lost bytes — 9 of 9,224 such calls over the 30 days to 2026-09-08 actually cut output "
        "(the count printed beside this row), so read it as a habit rather than as data loss",
    ),
    "exit-masked": (
        _rx_unquoted(r"2>&1\s*\|\s*(tail|head|grep|rg)\b"),
        "$? after a pipe is the filter's, not the command's — a failing gate reads as clean, unless "
        "the shell sets pipefail, which is a per-machine answer the transcript cannot give: ask the "
        "session's own shell (`setopt | rg pipefail`) before reading a consequence into this row",
    ),
    "redirect-then-filter": (
        _rx_unquoted(r">\s*\S+\s+2>&1\s*;.*\|\s*(rg|grep|head|tail)\b"),
        "capture-to-log is fine; filtering the log in the same call is not — Grep/Read the log as a second call",
    ),
    "echo-exit": (
        _rx(r";\s*echo\s+[\"']?(EXIT|exit)[=: ]"),
        "reflexive `; echo EXIT=$?` — the Bash tool already reports a non-zero exit",
    ),
    "search|head": (
        _rx_unquoted(r"\b(rg|grep|fd|find)\b[^|]*\|\s*head\b"),
        "turns a completeness search into a sample without saying so (count first: rg -c / wc -l)",
    ),
    "sed-n": (_rx(r"\bsed\s+-n\b"), "file view via Bash; Read(offset/limit) does it with no Bash gate"),
    # Both spellings of the count. Until 2026-09-28 only `head -20` matched, so `tail -n 3 a.md b.md`
    # — three calls in the session that found it, viewing plan tails for edit anchors — read 0.
    "cat-view": (
        lambda cmd: bool(
            re.fullmatch(r"\s*(cat|(?:head|tail)\s+(?:-\d+|-n\s*\+?\d+))\s+[^|;&<>]+", strip_heredoc(cmd))
        ),
        "whole-file view via Bash; Read does it with no Bash gate",
    ),
    # Three rows cover these commands and they answer three different questions. Keep them straight:
    # this one is about the *harness tool* (shelling out at all), the next two about *which CLI*.
    # Measured 2026-08-29 over 15,171 calls: aggregating them is what hid the finding, because a
    # compliant `rg` and a non-compliant `grep -r` both fired this row identically.
    "grep/find": (
        _rx_unquoted(r"(?:^|&&|;|\||\n)\s*(grep|rg|find|fd)\b"),
        "searching via Bash at all; Grep/Glob have their own gate and keep the whole result",
    ),
    "grep-r-not-rg": (
        _rx_unquoted(r"(?:^|&&|;|\||\n)\s*grep\s+(-\w*[rR]\w*|--recursive)\b"),
        "recursive text search with grep; rg is faster and .gitignore-aware (plain grep stays fine)",
    ),
    # `[\s\S]*` rather than `.*`: a find continued across lines with a trailing backslash is common,
    # and `.` stops at the newline, so `.*` made the negative lookahead succeed and tagged an exempt
    # command as a miss. Caught 2026-09-02 by testing the pattern before trusting its count.
    #
    # `printf` joined the exempt list 2026-09-05: `-printf` is precisely the find-only capability
    # this pair exists to recognise, and `find tests -name '*.py' -printf '%f\n'` was tagged a
    # violation. The two rows are read as a ratio, so a call landing in the wrong one moves the
    # number twice — the exempt row was undercounting while the violation row overcounted.
    "find-not-fd": (
        _rx_unquoted(
            r"(?:^|&&|;|\||\n)\s*find\b"
            r"(?![\s\S]*\s-(exec|execdir|delete|print0|printf|newer|mtime|size|perm|user|group)\b)"
        ),
        "plain file lookup with find; fd is faster, .gitignore-aware, and needs no -not -path excludes",
    ),
    "find-exempt": (
        _rx_unquoted(
            r"(?:^|&&|;|\||\n)\s*find\b"
            r"(?=[\s\S]*\s-(exec|execdir|delete|print0|printf|newer|mtime|size|perm|user|group)\b)"
        ),
        "find doing what fd does not: acting on matches, or selecting by time/size/perm — not a miss",
    ),
    "env-prefix": (_rx(r"^\s*[A-Z_][A-Z0-9_]*=\S+\s+\S"), "leading VAR=x defeats allow-rule prefix matching"),
    # At a segment boundary with quotes blanked, like the other rows keyed on a command name: the
    # shape that costs a prompt is the one the harness sees as the command's prefix. `docker run …
    # bash -c` is prefixed by `docker`, and a `bash -c` quoted inside a message or a search is not a
    # call at all — until 2026-09-28 this row matched both, and it was not in the session view, so a
    # session that typed the wrapper three times after being told not to read 0% everywhere.
    "bash-c": (
        _rx_unquoted(r"(?:^|&&|;|\||\n)\s*(?:bash|sh|zsh)\s+(?:-\w+\s+)*-\w*c\b"),
        "the wrapper changes the command's prefix, so no allow rule matches and it prompts every time. "
        "Seen used to keep a cd from persisting (use git -C or the tool's own directory flag) and to "
        "give `time` a whole chain (write a script file instead)",
    ),
    "heredoc": (lambda cmd: bool(HEREDOC_RE.search(cmd)), "file write via shell; Write/Edit have their own gate"),
    "sed-i": (_rx(r"\bsed\s+-i\b"), "in-place edit via shell; Edit has its own gate"),
    "python-c": (_rx(r"\bpython3?\s+-c\b"), "ad-hoc script instead of a test or a dedicated tool"),
    "label-echo": (_rx(r"echo\s+['\"]?(===|---)"), "batching several steps into one call for labelled output"),
    # Both git rows match with quotes blanked, like every other row keyed on a tool name. Until
    # 2026-09-26 they used `_rx`, and a 229-call session reported `git-C-mutating 4` of which two were
    # not git at all: a multi-line `python3 -c "…"` whose string mentioned `git -C … commit`, and an
    # `rg "Bash\(git -C \* add\)…"` search. A quoted path survives as `""`, which `\S+` still takes.
    "git-mutating": (
        _rx_unquoted(r"\bgit\s+(-C\s+\S+\s+|-c\s+\S+\s+)?(commit|push|add|reset|checkout|rebase|merge|stash|rm|mv)\b"),
        "ask-gated verb; inside a chain or behind -C/-c the prefix rule may not match",
    ),
    "git-C-mutating": (
        _rx_unquoted(
            r"\bgit\s+(-C|-c|--git-dir\S*|--work-tree\S*)\s+\S+\s+(commit|push|add|reset|checkout|rebase|merge)\b"
        ),
        "global option before the verb: Bash(git push:*) does not match `git -C x push`",
    ),
    "pgrep-f": (
        _rx(r"\b(pgrep|pkill)\s+(-\w*f\w*\s+)+"),
        "full-cmdline match hits the harness's own `zsh -c … eval '<cmd>'` wrapper: a false positive "
        "that reads as a real process, plus the env blob. Match the executable (pgrep -x, ps -C)",
    ),
    "shell-background": (
        _rx(r"\b(nohup|setsid|disown)\b|(?<![&|>])&\s*$"),
        "shell-level backgrounding can be killed before the command runs, and the next call then "
        "reads state as though it had: use the Bash tool's own run_in_background",
    ),
    # Anchored at a command-segment boundary like its neighbours, which also settles the `cd <path>
    # && rg …` form the cross-repo rule blesses: `&&` is one of the boundaries, so that shape
    # matches with no special case and nothing has to re-implement `split_chain`.
    "rg-replace": (
        _rx_unquoted(r"(?:^|&&|;|\||\n)\s*rg\b[^|;&\n]*?\s(?:-[A-Za-z]*r[A-Za-z]*(?=[\s=])|--replace\b)"),
        "rg's -r is --replace, not --recursive (rg is recursive by default): `rg -rn pat path` "
        "prints every match with the matched text rewritten — plausible output that is not what the "
        "file says. Deliberate --replace exists, so read the sample before counting it a defect",
    ),
    # The subset of the row above that is always an accident, and the only half that can carry an
    # expectation. A flag group of two or more letters containing `r` means `-r` took the remaining
    # letters as its replacement string; a lone `-r` or a spelled-out `--replace` is the deliberate
    # `rg -o -r '' <pattern> <path>` idiom, which is 13 of the row's 86 hits over the 30 days to
    # 2026-09-06 and correct usage of a real flag. Scoring the parent row `zero` would therefore be
    # a verdict nobody can satisfy; scoring this one `zero` asks only that the accident stop.
    "rg-replace-bundle": (
        _rx_unquoted(r"(?:^|&&|;|\||\n)\s*rg\b[^|;&\n]*?\s-(?=[A-Za-z]*r)[A-Za-z]{2,}(?=[\s=])"),
        "a bundled -r took the rest of the group as its replacement string: `rg -rn` prints "
        "rewritten matches and no line numbers, `rg -ril` searches case-sensitively for lines where "
        "you asked for a case-insensitive file list. Spell --replace in full when you mean it",
    ),
    # Three more letters that `rg` reads differently from `grep`. The letters before each are rg's
    # switches only, so a flag's attached value (`-tsh`, `-ghtml`) is not read as one.
    "rg-L": (
        _rx_unquoted(r"(?:^|&&|;|\||\n)\s*rg\b[^|;&\n]*?\s-[acFhHiIlnNoPpqsSuUvwxz.0]*L[A-Za-z0]*(?=\s|$)"),
        "rg's -L follows symlinks, where grep's lists the files without a match: `rg -L pat` prints "
        "the matching lines, the opposite set. Spell it --files-without-match",
    ),
    "rg-h": (
        # Something has to follow it: a lone `rg -h` asks for help on purpose.
        _rx_unquoted(r"(?:^|&&|;|\||\n)\s*rg\b[^|;&\n]*?\s-[acFHiIlLnNoPpqsSuUvwxz.0]*h[A-Za-z0]*(?=\s+[^\s|;&>])"),
        "rg's -h is --help, where grep's drops the file names: the search does not run, the help "
        "prints and the call exits 0. Spell it -I",
    ),
    "rg-I": (
        _rx_unquoted(r"(?:^|&&|;|\||\n)\s*rg\b[^|;&\n]*?\s-[acFhHilLnNoPpqsSuUvwxz.0]*I[A-Za-z0]*(?=\s|$)"),
        "rg's -I drops the file names, where grep's skips binary files (which rg does anyway): "
        "deliberate in places, so read the samples",
    ),
    "git-add-all": (
        _rx_unquoted(
            r"(?:^|&&|;|\||\n)\s*git\s+(?:-C\s+\S+\s+)?add\b[^|;&\n]*?(?:\s-A\b|\s--all\b|\s-u\b|\s--update\b|\s\.(?=\s|$))"
        ),
        "a blanket stage on a machine where sessions share one working tree: a parallel session's "
        "edit landing between your last `git status` and your commit ships under your message, and "
        "`git status --short` beforehand is not protection because it reports the staged set rather "
        "than what changes while you read it. Name the paths, or commit by pathspec",
    ),
    "git-undo-relative": (
        # `\bHEAD` but a lookbehind for `@`, because `\b` before `@` can never match: `@` is not a
        # word character, so the boundary the engine needs is not there. Caught by the test, which
        # named all three spellings — a regex that quietly covered two of the three would have
        # reported a rate for a rule it was half measuring.
        _rx_unquoted(r"(?:^|&&|;|\||\n)\s*git\s+(?:-C\s+\S+\s+)?reset\b[^|;&\n]*(?:\bHEAD|(?<![\w@])@)(?:~\d*|\^+)"),
        "`HEAD~1` silently retargets when another session commits in the interval — it then resolves "
        "to your commit and the reset discards theirs, with no error, because both readings are "
        "valid git. Read the SHA (`git rev-parse`, or the reflog) and reset to that",
    ),
    "store-write-by-git": (
        _store_write,
        "a mutating `git -C` against the plans store, where `plans.py commit` builds the commit from "
        "HEAD plus the named paths through a private index. Until 2026-09-09 that command took one "
        "file, so an absorption cost N commits and four sessions either argued their way past the "
        "rule or paid it; it takes several paths now, so a hit after that date is a miss rather than "
        "a toll. A bare `git -C <store> push` counts too: it skips the scan `plans.py push` and `sync` "
        "run over the outgoing range first",
    ),
    "cut-message": (
        _cut_message,
        "prose closed its own quote inside a `-m`/`--body` argument, so the shell cut the message "
        "there and reinterpreted the rest of the paragraph. Two instances 2026-09-09, three hours "
        "apart in two repos: one landed a commit truncated mid-sentence, the other aborted before "
        "git ran. Which you get depends on punctuation later in your own sentence",
    ),
}


def classify(call: Call) -> None:
    call.tags |= _chain_tags(call.cmd)
    call.tags |= _cd_tag(call.cmd, call.project)
    call.tags |= _git_c_tag(call.cmd, call.project)
    for name, (pred, _) in PATTERNS.items():
        if pred(call.cmd):
            call.tags.add(name)
    if "git-mutating" in call.tags and any(t.startswith("chain") for t in call.tags):
        call.tags.add("git-mutating-in-chain")


def _text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return ""


def _blocks(path: Path):
    """Yield (message, block) for every content block in a transcript, skipping unparsable lines."""
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            msg = obj.get("message") or {}
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if isinstance(block, dict):
                    yield obj, msg, block


def _parse_transcript(path: Path, project: str) -> list[Call]:
    subagent = "subagents" in path.parts
    pending: dict[str, Call] = {}
    results: dict[str, tuple[bool, str]] = {}
    for obj, msg, block in _blocks(path):
        if block.get("type") == "tool_use" and block.get("name") == "Bash":
            pending[block["id"]] = Call(
                cmd=block["input"].get("command", ""),
                model=msg.get("model") or "?",
                project=project,
                session=path.stem,
                subagent=subagent,
                timestamp=obj.get("timestamp") or "",
                error=False,
                result="",
                tool_use_id=block["id"],
            )
        elif block.get("type") == "tool_result":
            tid = block.get("tool_use_id", "")
            results[tid] = (bool(block.get("is_error")), _text(block.get("content"))[:300])
    for tid, call in pending.items():
        call.error, call.result = results.get(tid, (False, ""))
        classify(call)
    ordered = list(pending.values())
    tag_heredoc_rewrites(ordered)
    return ordered


# A heredoc fed to an interpreter is a script, the shape of a mechanical rewrite across many sites;
# one written to a file with `cat`/`tee` is a whole-file write, which is Write's job.
HEREDOC_SCRIPT_RE = re.compile(r"\b(?:python3?|py|node|perl|ruby|uv\s+run\s+python3?)\s+(?:-\w+\s+)*-\s*<<")
# What ends the window in which the rewrite's `git diff` had to be read: the commit or the gate.
DIFF_DEADLINE_RE = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?commit\b|\binv\s+quality\.|\bprecommit\b|\bpytest\b")
DIFF_READ_RE = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?(?:diff|show)\b")


def tag_heredoc_rewrites(calls: list[Call]) -> None:
    """Split the `heredoc` row by the rule it now answers to, using the calls that followed.

    Since 2026-11-08 the home instructions sanction one heredoc shape: a script making a mechanical
    rewrite across many sites, **on condition that its `git diff` is read before the gate or the
    commit**. The row counted every heredoc as a miss, so it over-reported by an amount nobody could
    see. Now `heredoc-write` is a whole-file write (still a miss), `heredoc-rewrite` a script, and
    `heredoc-rewrite-unread` a script whose window closed, at the next commit or gate call or at the
    end of the transcript, with no `git diff`/`git show` read: the one miss the new rule leaves.
    `heredoc` itself stays as the total, so a stored baseline still compares.
    """
    for index, call in enumerate(calls):
        if "heredoc" not in call.tags:
            continue
        if not HEREDOC_SCRIPT_RE.search(call.cmd):
            call.tags.add("heredoc-write")
            continue
        call.tags.add("heredoc-rewrite")
        read = False
        for later in calls[index + 1 :]:
            if DIFF_READ_RE.search(strip_heredoc(later.cmd)):
                read = True
                break
            if DIFF_DEADLINE_RE.search(strip_heredoc(later.cmd)):
                break
        if not read:
            call.tags.add("heredoc-rewrite-unread")


def _job_transcript(session: str) -> Path | None:
    """The transcript a background job writes into, when `session` is that job's own id.

    A background job has two ids and they are not interchangeable: `sessionId` identifies the job,
    `resumeSessionId` / `linkScanPath` identify the transcript it appends to. Both are real, and
    `sessionId` **also names a transcript file in the same project directory** — so passing it here
    resolves successfully to a stranger's session and reports a well-formed, entirely wrong answer.

    Confirmed 2026-09-01: a harvest audited `c9a20dab-…` (the job id) instead of `9502c71c-…` (its
    transcript) and got 386 calls against the real 101, with `chain` 45% against 10% and
    `git-C-own-repo` 0% against 22% — the same headline verdict, and not one of the job's own
    commands in the file. A wrong id that names nothing errors out; one that names the wrong file
    cannot be told from a right one by reading the output, which is why this resolves it here rather
    than leaving it to the caller to remember.

    It is wrong the other way round for a job that was resumed later: the record then leads to the
    resumption, and the file named by the id is the job's own run (2026-09-26, 721 calls against 1).
    `load_session` asks where both exist.
    """
    state = Path.home() / ".claude" / "jobs" / session[:8] / "state.json"
    if not state.is_file():
        return None
    try:
        record = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if record.get("sessionId") != session:
        return None
    scan = record.get("linkScanPath")
    path = Path(scan).expanduser() if scan else None
    return path if path is not None and path.is_file() else None


def _both(session: str, redirected: Path) -> str:
    """The question when a job's id also names a transcript of its own; nothing in the files tells which."""
    own = [p for p in PROJECTS_DIR.rglob(f"{session}.jsonl") if not p.samefile(redirected)]
    if not own:
        return ""
    lines = []
    for path in (*own, redirected):
        info = path.stat()
        written = datetime.fromtimestamp(info.st_mtime, UTC).isoformat(timespec="seconds")
        lines.append(f"\n  {path}  ({info.st_size:,} bytes, last written {written})")
    return f"{session[:8]} is a job's id and names a transcript too. Say which, with --session <path>:{''.join(lines)}"


def load_session(session: str) -> tuple[list[Call], Path | None]:
    """Every Bash call from one transcript, named by session id or by path, and the file they came
    from — the path so a caller can read the same transcript for something the calls do not carry,
    without resolving an id twice over a directory of thousands of files.

    The one measurement that arrives while the session can still act on it. Everything else in this
    script looks across sessions after the fact, which is right for a trend and wrong for "you are
    doing this right now" — and a session's own rule-adherence is invisible to it otherwise: not in
    the conversation's narrative, not in git, not in CI, and not in its own impression of how the
    run went.

    Confirmed 2026-08-30, which is why this exists: a session that had spent the day authoring the
    rule against piping a gate through `head`/`tail` then produced that shape in 33% of its own Bash
    calls — a worse rate than the session it had been measuring. It reported "went well, gate green
    throughout", which was true and beside the point. **Authoring a rule does not make an agent more
    likely to follow it**, so the number has to come from the transcript rather than from the
    session's self-assessment.
    """
    path = Path(session)
    if not path.is_file():
        redirected = _job_transcript(session)
        if redirected is not None:
            if which := _both(session, redirected):
                raise SystemExit(which)
            print(f"# {session[:8]} is a background job's id, not a transcript id — reading {redirected.name}")
            path = redirected
        else:
            matches = [p for p in PROJECTS_DIR.rglob("*.jsonl") if p.stem == session or p.stem.startswith(session)]
            if not matches:
                return [], None
            path = max(matches, key=lambda p: p.stat().st_mtime)
    print(f"# transcript: {path}")
    project = path.relative_to(PROJECTS_DIR).parts[0] if PROJECTS_DIR in path.parents else ""
    return _parse_transcript(path, project), path


def compaction_instants(path: Path) -> list[str]:
    """When a compaction wrote a continuation turn into this transcript, oldest first.

    **Read `isCompactSummary` on the entry, never the sentence it contains.** The continuation turn
    does open "This session is being continued from a previous conversation", and matching that text
    is what a reader reaches for first — measured 2026-09-18 on one 10 MB transcript, it returns
    three entries and only one of them is a compaction: the other two are the session's own
    assistant turns quoting the sentence while discussing this very check, and a second transcript
    matched once with no compaction in it at all. The flag is set by the harness on the user entry
    it writes, it is absent everywhere else, and it does not move when the wording does.

    A transcript with no compaction returns an empty list, which is the common case and not an error.
    """
    found: list[str] = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if "isCompactSummary" not in line:  # cheap reject before parsing a megabyte of JSON
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("isCompactSummary") and entry.get("timestamp"):
                found.append(entry["timestamp"])
    return sorted(found)


def load_calls(days: float, project_filter: str | None) -> tuple[list[Call], int]:
    """Every Bash call in the window, each counted once, and how many replayed copies were dropped."""
    cutoff = time.time() - days * 86400
    calls: list[Call] = []
    for path in PROJECTS_DIR.rglob("*.jsonl"):
        if path.stat().st_mtime < cutoff:
            continue
        project = path.relative_to(PROJECTS_DIR).parts[0]
        if project_filter and project_filter not in project:
            continue
        calls.extend(_parse_transcript(path, project))
    return drop_replayed(calls)


def drop_replayed(calls: list[Call]) -> tuple[list[Call], int]:
    """Keep one copy of each call a resumed transcript replayed from its parent.

    **A resumed session writes a new transcript that repeats its parent's history**, so every call
    the parent made was loaded once per descendant still inside the window. Measured 2026-09-13 over
    seven days: 649 of 9,012 calls, 7.2%, sat in more than one transcript. Every absolute-count row
    was inflated by an amount nothing printed — `cut-message` read 7 over 5 distinct calls — and a
    baseline saved while a long session was being resumed daily carried more of it than one saved
    after a quiet week.

    **The key is the `tool_use` id, which the replay keeps unchanged.** Checked on the same window
    before choosing, 9,495 calls by then and the same 649 replayed: every one kept its id, and id and
    `(timestamp, command)` agreed on all of them, so the id is exact rather than a heuristic. A call
    with no id is never merged.

    The copy kept is the one in the transcript holding the fewest calls. A descendant holds its
    parent's calls plus its own, so the smallest holder is the ancestor, and the per-session table
    credits each call to the session that made it rather than to whichever file was read first.
    """
    size = Counter((c.project, c.session) for c in calls)
    keep: dict[str, Call] = {}
    for call in calls:
        if not call.tool_use_id:
            continue
        held = keep.get(call.tool_use_id)
        if held is None or (size[(call.project, call.session)], call.session) < (
            size[(held.project, held.session)],
            held.session,
        ):
            keep[call.tool_use_id] = call
    kept = [c for c in calls if not c.tool_use_id or keep[c.tool_use_id] is c]
    return kept, len(calls) - len(kept)


RATE_COLUMNS = [
    "head/tail",
    "exit-masked",
    "redirect-then-filter",
    "sed-n",
    "cat-view",
    "heredoc",
    "cd-own-repo",
    "git-C-own-repo",
    "git-mutating-in-chain",
]

# Every row a session can act on, including the ones `RATE_COLUMNS` has no width for. The session
# view prints these vertically rather than as one line, which is what makes the list affordable: the
# corpus table is wide because it is models x rows, a session has one row, and the width budget was
# the only argument against showing everything. Every `EXPECTATIONS` key appears here, so a verdict
# always has a computed number behind it — which was not true until 2026-09-06.
SESSION_ROWS = [
    "chain",
    "chain5",
    *RATE_COLUMNS,
    "echo-exit",
    "git-C-mutating",
    "search|head",
    "grep-r-not-rg",
    "find-not-fd",
    "find-exempt",
    "rg-replace",
    "rg-replace-bundle",
    "rg-L",
    "rg-h",
    "rg-I",
    "sed-i",
    "git-add-all",
    "git-undo-relative",
    "store-write-by-git",
    "cut-message",
    "bash-c",
    "heredoc-write",
    "heredoc-rewrite",
    "heredoc-rewrite-unread",
]

# The `PATTERNS` rows the session view leaves to the corpus table and its samples, each with its
# reason. A row that is in neither list fails a test: `sed-i` was counted and never shown, so a
# session that broke the rule read as clean (2026-09-28).
NOT_IN_SESSION_VIEW = {
    "grep/find": "shown in its parts: search|head, grep-r-not-rg, find-not-fd",
    "env-prefix": "costs a permission prompt, which is weighed over the corpus",
    "python-c": "one-off scripts are skill-fitness's `absorbable` to measure",
    "label-echo": "a shape of `chain`, which the view shows",
    "git-mutating": "a lone commit is correct; the view shows git-mutating-in-chain",
    "pgrep-f": "a rare trap rather than a standing rule",
    "shell-background": "a rare trap rather than a standing rule",
}

# What a re-measurement after the 2026-08-24 changes (acceptEdits default, rewritten ~/.agents/AGENTS.md
# Bash cluster) should show, per model, relative to the stored baseline. "down": lower share;
# "zero": at or near 0%. Anything else is reported but not judged.
EXPECTATIONS: dict[str, str] = {
    "chain": "down",
    "head/tail": "down",
    "redirect-then-filter": "zero",
    "echo-exit": "zero",
    "sed-n": "down",
    "cat-view": "down",
    "heredoc": "down",
    "cd-own-repo": "zero",
    "git-C-own-repo": "zero",
    "git-mutating-in-chain": "down",
    "git-C-mutating": "zero",
    "find-not-fd": "down",
    # The bundle, never the parent row: `rg-replace` counts the deliberate `-o -r ''` idiom too, so
    # `zero` there would demand that correct usage stop. Added 2026-09-06, once the split existed to
    # key on. `rg-replace` itself stays unjudged for the same reason `grep-r-not-rg` does.
    "rg-replace-bundle": "zero",
    # The help flag ignores the pattern, so no search means it. `rg-L` and `rg-I` have real uses.
    "rg-h": "zero",
    # The parallel-session four, added 2026-09-10. Three are `zero` because each has an exact
    # alternative that costs nothing — name the paths, read the SHA, call `plans.py commit` — so
    # there is no correct usage for the verdict to demand the end of. `cut-message` is `zero` on the
    # same ground and one more: it is the only row in this table whose hit means work was actually
    # lost, a commit truncated or a command that never ran, rather than a habit with a cost argued
    # in prose. The fourth rule of that group, reading the ahead-range before a push, has no row —
    # see the comment above `_store_write` for why a sequencing question cannot be one.
    "git-add-all": "zero",
    "git-undo-relative": "zero",
    "store-write-by-git": "zero",
    "cut-message": "zero",
    # `exit-masked` is deliberately absent, decided 2026-09-06. It measures a **hazard**, not a
    # defect: whether a masked exit code ever cost anything depends on the shell that ran the
    # command, and a shell setting `pipefail` carries the status through the pipe so nothing was
    # hidden. The transcript records the command and not the shell, so no verdict computed from it
    # can be sound. `head/tail` already scores the habit itself, from output loss, which holds on
    # every machine — so the row stays reported, stays unjudged, and the consequence is read from
    # the session's own shell rather than from a number.
    #
    # `grep-r-not-rg` is deliberately absent, and `find-exempt` too. The first sat at 8% of its pair
    # when measured (2026-08-29) — adherence already good, so the useful direction is "not up",
    # which this table cannot express: "down" would demand improvement on a rule that is being
    # followed, and a verdict nobody can satisfy is one that gets ignored. The second is not a miss
    # at all; it is the share `find-not-fd` deliberately excludes, reported so the judgement baked
    # into that row's regex stays visible rather than hidden inside it.
}


def config_dir(skill: str = "session-bash-audit") -> Path:
    """Where this skill looks for expectations the reader wrote — `$XDG_CONFIG_HOME/<skill>/`.

    Config, not state: a set of expectations is a decision about how you want to work, where
    `state_dir` above keeps what happened on this machine. Same Linux layout on every OS, with the
    same fallback to the pre-2026-11-08 Windows default (`%APPDATA%`) while it is the only copy.
    """
    base = os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base).expanduser() / skill
    current = Path.home() / ".config" / skill
    return _legacy_windows_dir("APPDATA", ("AppData", "Roaming"), skill, current)


VERDICT_KINDS = ("down", "zero")


def load_expectations(explicit: Path | None) -> tuple[dict[str, str], str]:
    """The expectations to score against, and where they came from.

    **`EXPECTATIONS` above is one author's rule set, not a fact about Bash.** Every entry is a
    reading of one machine's `~/.agents/AGENTS.md`: `find-not-fd` is `down` because that file prefers `fd`,
    `cd-own-repo` is `zero` because it bans the shape outright. A reader whose instructions say
    something else gets rows that are still true and a verdict that scores them against rules they
    never adopted — and cannot retune it, because editing an installed skill is what
    `skill-authoring-taudelta` forbids. So the set is replaceable from a file the reader owns.

    **The file replaces the set wholesale rather than patching it.** A merge would leave a verdict
    attributable to two documents at once, and no way to read either and know what was scored;
    restating a dozen lines is the smaller cost. The provenance string is returned with it and
    printed beside the verdict for the same reason.
    """
    path = explicit or (config_dir() / "expectations.json")
    if not path.exists():
        if explicit is not None:
            raise SystemExit(f"no expectations file at {path}")
        return dict(EXPECTATIONS), "shipped — one author's rules; see the skill for how to use your own"
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise SystemExit(f"{path}: not valid JSON — {error}") from error
    if not isinstance(loaded, dict) or not loaded:
        raise SystemExit(f'{path}: expected a non-empty object of {{"<row>": "down"|"zero"}}')
    known = set(SESSION_ROWS)
    for row, want in loaded.items():
        # Both halves fail loudly. A row nothing computes is the defect this file already carries a
        # comment about — `EXPECTATIONS` judged `find-not-fd` while `rates()` did not compute it, and
        # `compare` skipped it silently every run for weeks.
        if row not in known:
            raise SystemExit(f"{path}: no such row {row!r} — known rows: {', '.join(sorted(known))}")
        if want not in VERDICT_KINDS:
            raise SystemExit(f"{path}: {row!r} wants {want!r}; only {' and '.join(VERDICT_KINDS)} are verdicts")
    return dict(loaded), f"{path} — your own"


def rates(calls: list[Call]) -> dict[str, float]:
    """Share of `calls` carrying each tag, plus the aggregate chain rate.

    Every row the session view prints, which is a superset of `RATE_COLUMNS` and — the part that
    matters — of `EXPECTATIONS`. It used to compute `RATE_COLUMNS` plus two, while `EXPECTATIONS`
    judged `find-not-fd`, which was in neither: `compare` read it as absent from both runs and
    skipped it as "a pattern added since this baseline was saved", every time, silently and
    permanently. A judged row that is never computed is the same defect as a computed row that is
    never displayed, one level further in.
    """
    n = len(calls)
    counts = Counter(t for c in calls for t in c.tags)
    counts["chain"] = sum(counts[f"chain{i}"] for i in range(2, 6))
    return {row: counts[row] / n for row in SESSION_ROWS}


def rates_by_model(calls: list[Call]) -> dict[str, dict[str, float | int]]:
    groups = _group(calls, lambda c: f"{c.model}{' [sub]' if c.subagent else ''}")
    return {label: {"n": len(rs), **rates(rs)} for label, rs in groups.items()}


def _rate_row(label: str, calls: list[Call], columns: list[str]) -> str:
    r = rates(calls)
    cells = [f"chain={r['chain']:.0%}", f"chain5={r['chain5']:.0%}"]
    cells += [f"{col}={r[col]:.0%}" for col in columns]
    return f"{label:44} n={len(calls):5}  " + "  ".join(cells)


def instrument_commit() -> str | None:
    """The commit of the script writing this baseline, `-dirty` when its checkout has uncommitted
    changes to it — or `None` when it did not run from a checkout at all, which is itself the answer
    a reader needs.

    A baseline recorded `saved`, `days`, `note` and `models` and **nothing about which `audit.py`
    produced it**, so two baselines a day apart were compared as though one instrument had made
    both. Confirmed 2026-09-05: a pattern commit landed 22 minutes before the surviving baseline was
    written, and whether that baseline has it depends entirely on whether the run used the checkout
    or the installed copy — a `--compare` straddling such a commit attributes a pattern change to
    the change being measured, in the direction that flatters it, and the JSON gives no way to
    notice. Read rather than refused: most pattern commits do not touch most rows, so a refusal
    would have to be overridable, while a recorded value is always right.
    """
    here = Path(__file__).resolve()
    try:
        tracked = subprocess.run(
            ["git", "-C", str(here.parent), "ls-files", "--error-unmatch", str(here)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if tracked.returncode != 0:
            return None  # the installed copy, or any run from outside a checkout
        head = subprocess.run(
            ["git", "-C", str(here.parent), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        sha = head.stdout.strip()
        if not sha:
            return None
        dirt = subprocess.run(
            ["git", "-C", str(here.parent), "status", "--porcelain", "--", str(here)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        return f"{sha}-dirty" if dirt.stdout.strip() else sha
    except (OSError, ValueError):
        return None


def save_baseline(
    calls: list[Call],
    path: Path,
    days: float,
    note: str,
    force: bool = False,
    replayed: int = 0,
    window: tuple[str | None, str | None] = (None, None),
) -> None:
    """Write this run's per-model rates, refusing to destroy a baseline already at `path`.

    A baseline is a measurement of a corpus that has since moved on, so overwriting one is
    irreplaceable by construction, and this was the only writer in the corpus that could do it with
    no prompt, no backup and no mention that anything was there. Confirmed 2026-09-05: the default
    path is UTC-dated, so a run at 02:13 local on the 5th wrote `2026-09-04.json` — the name the
    previous afternoon's baseline already had — and destroyed the anchor a `[UNVERIFIED:]` in
    another repo explicitly named. Survivable only because that question had already been answered
    in prose.

    The default filename stays UTC-dated, so an artefact already on disk keeps its scheme; `saved`
    carries the local timestamp with its offset, because the corpus, the plans and the user's day
    are all local and a bare UTC date claimed the wrong one.

    `replayed_dropped` records how many replayed copies `drop_replayed` removed. Its presence is also
    the mark of a baseline taken after that fix, which `compare` reads: one saved before it counted
    those copies, and cannot be adjusted afterwards any more than it can be re-taken.
    """
    if path.exists() and not force:
        existing = json.loads(path.read_text(encoding="utf-8"))
        raise SystemExit(
            f"\nrefusing to overwrite {path}\n"
            f"  it holds: saved={existing.get('saved')!r} days={existing.get('days')!r} "
            f"note={existing.get('note')!r} instrument={existing.get('instrument')!r}\n"
            "  a baseline measures a corpus that has since moved on, so this cannot be re-taken.\n"
            "  pass a path to write beside it, or --force to destroy it deliberately."
        )
    payload = {
        "saved": datetime.now().astimezone().isoformat(timespec="seconds"),
        "days": days,
        # A run bounded by --since/--until covers less than its --days says, and a baseline that
        # recorded only the days would be compared against as a full window years after anyone
        # remembers which flags were passed.
        **({"window": {"since": window[0], "until": window[1]}} if any(window) else {}),
        "note": note,
        "instrument": instrument_commit(),
        "replayed_dropped": replayed,
        "models": rates_by_model(calls),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"\nbaseline written to {path}")


def dump_json(calls: list[Call], path: Path) -> None:
    """Every call with its tags, for a caller that wants the tags rather than the printed rates.

    A helper rather than a tail of `main()`, because the tail is exactly what the `--session` early
    return skipped: `argparse` accepted `--json`, the run printed its report, and no file appeared
    and nothing said so. Found 2026-09-06 by a harvest, whose adherence step is *always* a
    `--session` run — the machine-readable form was missing in precisely the mode that wanted it.
    """
    path.write_text(
        json.dumps([{**c.__dict__, "tags": sorted(c.tags)} for c in calls], indent=1, default=str),
        encoding="utf-8",
        newline="\n",
    )
    print(f"\nwrote {path}")


def _print_compare_header(baseline_path: Path, baseline: dict[str, Any], source: str, days: float | None) -> None:
    """What the comparison is against, and the two ways a reader can mistake what it shows."""
    print(f"\n== vs baseline {baseline_path.name} ({baseline.get('saved')}, {baseline.get('note', '')}) ==")
    print(f"   expectations: {source}")
    theirs = baseline.get("days")
    if days is None:
        print(f"   this run is one session, the baseline a corpus of --days {theirs}: counts below are this")
        print("   session's alone, and only a rate or a hits/population cell compares across the two")
    elif theirs is not None and float(theirs) != float(days):
        print(f"   windows differ: this run --days {days:g}, the baseline --days {float(theirs):g} — counts below")
        print("   cover a different span, so compare rates and hits/population cells, never a bare count")
    window = baseline.get("window") or {}
    if window:
        bounds = _window_words(window.get("since"), window.get("until"))
        print(f"   the baseline itself was taken over {bounds}, so its --days overstates what it saw")
    if "replayed_dropped" not in baseline:
        print("   this baseline predates replay dedupe: its rates counted each call a resumed transcript")
        print("   replayed once per copy (7.2% of one 7-day corpus), which moves any row a resumed session")
        print("   dominated — part of a delta against it is the fix, not the behaviour")


def _population(tag: str, calls: list[Call]) -> str:
    """`/N` for a row with a known population (`DENOMINATORS`), and nothing for the rest."""
    if tag not in DENOMINATORS:
        return ""
    return f"/{sum(1 for c in calls if DENOMINATORS[tag][1](c.cmd))}"


def compare(
    calls: list[Call], baseline_path: Path, expectations: dict[str, str], source: str, days: float | None = None
) -> None:
    """Per model present in both runs: delta in percentage points against the baseline, with a
    verdict for every tag the expectations name. A model with under 50 calls in either run is shown
    but not judged — the rates are too noisy to call.

    `days` is this run's `--days`, or None for a single session. **The two windows are printed when
    they differ, because the output said nothing and a count was read across them.** Confirmed
    2026-09-13: a prescribed `--days 3 --compare` against a baseline saved at `days=6.0` printed
    `cut-message=3(MISS)` beside a remembered 6, which read as a halving fifteen hours after a wording
    change. A `zero` row's verdict stays — it is absolute and never used the baseline — but its count
    is this run's alone, and even two runs with equal `--days` select whole transcript files by mtime,
    so the count is never a trend against another run. A row with a population prints `hits/population`
    (`DENOMINATORS`), which is the form that can be compared.
    """
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    _print_compare_header(baseline_path, baseline, source, days)
    now = rates_by_model(calls)
    groups = _group(calls, lambda c: f"{c.model}{' [sub]' if c.subagent else ''}")
    verdicts: list[bool] = []
    for label, cur in sorted(now.items(), key=lambda kv: -int(kv[1]["n"])):
        old = baseline["models"].get(label)
        if old is None:
            print(f"{label:44} n={cur['n']:5}  (not in baseline)")
            continue
        judge = min(int(cur["n"]), int(old["n"])) >= 50
        cells = []
        for tag, want in expectations.items():
            after = float(cur.get(tag, 0.0))
            if tag not in old and want != "zero":
                # A "down" expectation on a pattern added since this baseline was saved has nothing
                # to be judged against, and defaulting the missing side to 0.0 does not degrade
                # gracefully: the test becomes `0.0 < 0.0`, so a **clean** rate of 0% reports MISS
                # and drags the score down with it. Confirmed 2026-09-02 by `find-not-fd`, added
                # that day, reporting `0%(+0pp,MISS)` against a 2026-08-24 baseline — and by
                # `redirect-then-filter`, absent from the same baseline, collecting an equally
                # unearned OK. The bug manufactured both verdicts, not just the harsh one.
                #
                # A **"zero"** expectation is absolute — `after <= 0.02` needs no `before` — so it
                # is still judged here. Skipping those too was the over-correction, and it silently
                # dropped a real 23% `git-C-own-repo` rate out of the score.
                cells.append(f"{tag}={after:.0%}(new)")
                continue
            before = float(old.get(tag, 0.0))
            delta = (after - before) * 100
            # A "zero" expectation is judged on the count, not on a rate band. It used to be
            # `after <= 0.02`, which is not a definition of zero at any scale and hid the finding at
            # both ends: over the 7 days to 2026-09-06 **every** zero row passed for the busiest
            # model while carrying hundreds of instances — `git-C-mutating` 288, `git-C-own-repo`
            # 231, `echo-exit` 146, `cd-own-repo` 94, all reported OK — and on a 157-call session a
            # single real `rg -rn` printed `1%(OK)` beside a session view that printed the count.
            # A verdict that cannot be falsified is worse than a harsh one: it hides the finding
            # instead of overstating it. The cell prints the count for these rows, since that is
            # what is being judged, and keeps the pp delta so improvement still shows.
            hits = round(after * int(cur["n"])) if want == "zero" else 0
            ok = hits == 0 if want == "zero" else after < before
            mark = ("OK" if ok else "MISS") if judge else "?"
            if judge:
                verdicts.append(ok)
            if want == "zero":
                # The count alone, and no delta: a "zero" expectation is absolute, so the baseline
                # is not part of the test. A percentage-point delta on a row that lives near zero
                # rounds to `-0pp` and says nothing, and a count delta is worse than nothing when
                # the two runs have different denominators — a 160-call session against a
                # 15,000-call corpus baseline would read `-288` as though it had improved.
                cells.append(f"{tag}={hits}{_population(tag, groups.get(label, []))}({mark})")
            else:
                cells.append(f"{tag}={after:.0%}({delta:+.0f}pp,{mark})")
        print(f"{label:44} n={cur['n']:5}  " + "  ".join(cells))
    if verdicts:
        print(f"\n{sum(verdicts)}/{len(verdicts)} expectations met (models with >=50 calls in both runs)")
    else:
        print("\nno model has >=50 calls in both runs — nothing judged yet; re-run with a wider --days")


PROBES = [
    (
        "mkdir -p <scratch>/probe-fs",
        "no prompt — <scratch> is in permissions.additionalDirectories and mkdir is a mode-granted fs command",
    ),
    (
        "mkdir -p ./.probe-fs && rmdir ./.probe-fs",
        "no prompt — inside the working directory; also proves the old Bash(mkdir:*) ask rule is gone",
    ),
    # Expected to prompt since 2026-09-26. The `Bash(git -C * status:*)` rules that used to be
    # claimed here never matched: Claude Code reads a mid-pattern `*` literally when the rule also
    # ends in `:*`. power-user-linux-setup now renders no `-C` rule for Claude at all and leaves
    # cross-repo reads to the Bash sandbox; see its contributing/cli-allowlist.md, "`mode_covered`
    # and `repo_dir_options`". With that sandbox enabled, this runs unprompted.
    (
        "git -C <another personal repo> status",
        "PROMPT — no rule can match a -C form on Claude Code; unprompted only with the Bash sandbox enabled",
    ),
    (
        "git init -q --bare <scratch>/probe-remote.git",
        "PROMPT — not read-only, matches no rule; approve it (throwaway path)",
    ),
    (
        "git -C <scratch>/probe-remote.git push -q <scratch>/probe-remote.git HEAD:probe",
        "PROMPT — a mutating verb behind -C matches no ask rule and must fall through to the mode's prompt; "
        "under auto mode this is the call that ran unprompted. Fails harmlessly after approval "
        "(bare repo has no HEAD); the prompt is the data point",
    ),
    (
        "rm -rf <scratch>/probe-fs <scratch>/probe-remote.git",
        "no prompt — in-scope rm is mode-granted; the harness still hard-blocks rm on critical paths",
    ),
]


def print_probes() -> None:
    # `__doc__` is None under `python -OO`, which strips docstrings.
    print((__doc__ or "").split("\n\n")[0])
    print(
        "\nLive permission probes. Run each as its OWN Bash tool call (a subprocess would bypass the\n"
        "harness's permission check), in an acceptEdits session, with <scratch> = $CLAUDE_JOB_DIR/tmp\n"
        "or the session scratchpad. The agent cannot see prompts: after running them, tell the user\n"
        "which steps were expected to prompt and ask whether that is what they saw.\n"
    )
    for i, (cmd, expect) in enumerate(PROBES, 1):
        print(f"{i}. {cmd}\n   expect: {expect}")


def _print_rates(title: str, groups: dict[str, list[Call]], limit: int | None = None) -> None:
    print(f"\n== {title} ==")
    for label, rs in sorted(groups.items(), key=lambda kv: -len(kv[1]))[:limit]:
        print(_rate_row(label, rs, RATE_COLUMNS))


def _group(calls: list[Call], key: Callable[[Call], str]) -> dict[str, list[Call]]:
    groups: dict[str, list[Call]] = defaultdict(list)
    for c in calls:
        groups[key(c)].append(c)
    return groups


def report(
    calls: list[Call],
    samples: int,
    compare_with: Path | None = None,
    expectations: tuple[dict[str, str], str] | None = None,
    replayed: int = 0,
    days: float | None = None,
) -> None:
    random.seed(1)
    print(f"Bash calls: {len(calls)}  (subagent: {sum(c.subagent for c in calls)})")
    # Said, not silently applied — the same reason `--until` prints what it excluded: a filter that
    # changes the denominator has to show by how much.
    print(f"  {replayed} more were copies a resumed transcript replayed from its parent, counted once")

    _print_rates("per model", _group(calls, lambda c: f"{c.model}{' [sub]' if c.subagent else ''}"))
    # Everything below that names a project or quotes a command shows only what may reach this
    # session's repo; the counts above and the totals below still read every transcript.
    compartments = Compartments(Path.cwd())
    shown = [c for c in calls if compartments.may_quote(c.project)]
    unnamed = len({c.session for c in calls}) - len({c.session for c in shown})
    main_calls = [c for c in shown if not c.subagent]
    by_session = _group(main_calls, lambda c: f"{short_project(c.project)}/{c.session[:8]} {c.model}")
    _print_rates("per session (main, largest first)", by_session, limit=25)
    if unnamed:
        print(
            f"  {unnamed} session(s) from projects in another compartment are counted in every total but "
            "not named or quoted here (plan-conveyor's classification)"
        )

    # The verdict prints here, above the samples, because the samples are the bulk and the verdict is
    # the answer. See report_session's note: a run piped through `head -12` lost the comparison
    # entirely when it printed last, and reported the rates as though they were the finding.
    if compare_with:
        wanted, source = expectations or load_expectations(None)
        compare(calls, compare_with, wanted, source, days)

    print("\n== pattern totals ==")
    totals = Counter(t for c in calls for t in c.tags)
    for name, (_, why) in PATTERNS.items():
        print(f"{name:24} {totals[name]:5}   {why}")
    for name in CHAIN_TAGS:
        print(f"{name:24} {totals[name]:5}")

    reruns = _truncation_reruns(shown)
    print(f"\n== re-runs after a head/tail-truncated first run: {len(reruns)} ==")
    for base in reruns[:samples]:
        print("  " + base[:140].replace("\n", "\\n"))

    if samples:
        _print_samples(shown, samples)

    denied = [c for c in shown if c.denied]
    print(f"\n== denied ({len(denied)}) ==")
    for c in denied:
        print(f"[{c.model[:12]}] {c.cmd[:160]!r}\n    -> {c.result[:120]!r}")


CHAIN_TAGS = (
    "chain2",
    "chain3",
    "chain4",
    "chain5",
    "cd-and-cmd",
    "cd-own-repo",
    "cd-other",
    "git-C-own-repo",
    "git-mutating-in-chain",
)
# A new row belongs here on the same commit that adds it. The table's own instruction is to read the
# sample before counting a hit a defect, and a row whose samples never print cannot be read that way
# by anybody — the first run of `store-write-by-git` and `cut-message` returned 174 and 30 against
# plans documenting 7 and 2, and there was no way to see what they had matched.
SAMPLE_TAGS = (
    "git-C-mutating",
    "git-mutating-in-chain",
    "chain5",
    "head/tail",
    "exit-masked",
    "cd-own-repo",
    "git-C-own-repo",
    "sed-n",
    "cat-view",
    "git-add-all",
    "git-undo-relative",
    "store-write-by-git",
    "cut-message",
    "bash-c",
    "heredoc-rewrite-unread",
    "rg-L",
    "rg-h",
    "rg-I",
    "sed-i",
)


def _print_samples(calls: list[Call], samples: int) -> None:
    for name in SAMPLE_TAGS:
        rs = [c for c in calls if name in c.tags]
        print(f"\n== {name} ({len(rs)}) samples ==")
        for c in random.sample(rs, min(samples, len(rs))):
            who = f"{c.model[:12]}|{'sub' if c.subagent else 'main'}|{short_project(c.project)[:18]}"
            print(f"[{who}] {c.cmd[:220].replace(chr(10), chr(92) + 'n')}")


def _truncation_reruns(calls: list[Call]) -> list[str]:
    """Same command issued again after a `| head/tail -N` run — the truncation lost something."""
    seen: dict[str, int] = {}
    reruns: list[str] = []
    for c in sorted(calls, key=lambda c: c.timestamp):
        m = re.match(r"(.*?)\|\s*(?:head|tail)\s+-(\d+)\s*$", c.cmd.strip(), re.DOTALL)
        base = m.group(1).strip() if m else c.cmd.strip()
        limit = int(m.group(2)) if m else 10**9
        if base in seen and seen[base] < limit:
            reruns.append(base)
        seen[base] = limit
    return reruns


def _before(calls: list[Call], until: str) -> list[Call]:
    """Calls made strictly before `until`, so a run measuring itself can exclude its own tail.

    A harvest's sweep is a different population from the session it reports on — inspections rather
    than working commands — and including it measures the sweep. Measured 2026-09-01 on two runs the
    same day: one rose 37% -> 40% on `head`/`tail`, the other fell 22% -> 17% on `git -C`, so the
    direction is not predictable and "it inflates the number" is the wrong claim. Excluding is.

    A call whose transcript entry carried no timestamp is kept rather than dropped: it cannot be
    placed on either side, and silently discarding it would bias the rate it is being used to judge.
    """
    cutoff = _instant(until)
    return [c for c in calls if not c.timestamp or _instant(c.timestamp) < cutoff]


def _after(calls: list[Call], since: str) -> list[Call]:
    """Calls made at or after `since` — the other end of the window, on the same terms as `_before`.

    Symmetry is the whole point: a window was one flag and a subtraction until 2026-09-18, and a
    subtraction gives back counts and nothing else. Confirmed on a seven-day background job that a
    compaction had split into two sessions with opposite rates (67% chains before it, 1% after):
    running to each end and subtracting produced the after-half's counts, while its samples, its
    gate-versus-listing split and its truncation line still described the whole prefix, because
    those are not differences of two numbers.

    A call with no timestamp is kept at both ends, as `_before` keeps it: it cannot be placed, and
    dropping it would bias the rate rather than narrow the window.
    """
    start = _instant(since)
    return [c for c in calls if not c.timestamp or _instant(c.timestamp) >= start]


def _windowed(calls: list[Call], since: str | None, until: str | None) -> tuple[list[Call], dict[str, int]]:
    """Both ends of the window applied, and how many calls each end removed — separately, because
    one total tells a reader a window was applied and not which flag applied it."""
    dropped = {"since": 0, "until": 0}
    if until:
        kept = _before(calls, until)
        dropped["until"] = len(calls) - len(kept)
        calls = kept
    if since:
        kept = _after(calls, since)
        dropped["since"] = len(calls) - len(kept)
        calls = kept
    return calls, dropped


def _window_words(since: str | None, until: str | None) -> str:
    """The window in the words an empty result should be reported with."""
    if since and until:
        return f"the window {since} to {until}"
    if until:
        return f"the window before {until}"
    if since:
        return f"the window at or after {since}"
    return "this session"


def _in_window(instant: str, since: str | None, until: str | None) -> bool:
    """Whether a moment the transcript recorded falls in the window being measured."""
    stamped = _instant(instant)
    if until and stamped >= _instant(until):
        return False
    return not (since and stamped < _instant(since))


def _instant(value: str) -> datetime:
    """An ISO timestamp as an aware datetime, naive values read as this machine's local time.

    One parser for both ends and for the compaction split, because a comparison between a naive and
    an aware datetime raises rather than answers, and the three call sites had no reason to disagree
    about which zone a bare `2026-09-16T15:06:05` is in.
    """
    # `fromisoformat` reads the transcript's `Z` suffix directly on 3.11+, which this script already
    # required: every call it filters carries one.
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.astimezone()


def _split_by_compaction(calls: list[Call], instants: Sequence[str]) -> tuple[list[list[Call]], int]:
    """The calls in each span a compaction cuts the session into, and how many could not be placed.

    An unstamped call is counted in no span rather than in every one — the opposite of `_before`'s
    rule, and for the same reason it exists: there it would bias a rate, here it would inflate two
    rates at once and make the spans sum to more than the session.
    """
    cuts = [_instant(i) for i in instants]
    spans: list[list[Call]] = [[] for _ in range(len(cuts) + 1)]
    unplaced = 0
    for call in calls:
        if not call.timestamp:
            unplaced += 1
            continue
        stamped = _instant(call.timestamp)
        spans[sum(1 for cut in cuts if stamped >= cut)].append(call)
    return spans, unplaced


# What counts as "the gate" behind a masked exit code. A name list rather than the more general "was
# this command's output asserted about", which was the preferred design until it was measured: this
# regex classifies half the masked population with no per-repo catalog, and the general rule would
# couple this row to the claims matcher for no gain. Measured 2026-09-06 over 7 days: 2,770 masked
# calls, 1,389 of them gate-shaped.
#
# `plans.py scan` is the confidentiality gate, not a test runner, and it is here because the list
# was built from CI-shaped gates and missed it: three masked scans in one session were reported as
# `0 wrapped a gate, 3 a listing` (2026-09-13), which is the verdict `session-harvest` treats as
# licence to skip checking the greens — for the one gate whose failure publishes a client's name.
GATE_RE = re.compile(
    r"\b(inv\s+\S*(quality|test|check|precommit)|pytest|pyrefly|basedpyright|ruff\b|mypy|npm\s+(run\s+)?test"
    r"|cargo\s+test|make\b|tox|nox|pre-commit\s+run|plans\.py\s+scan)",
    re.IGNORECASE,
)

# The `rg` flag spelling that produced each `rg-replace` hit. A bundle (`-rn`, `-ril`) is the
# accident the row exists for; a lone `-r` or `--replace` is the deliberate extraction idiom, and
# over 30 days to 2026-09-06 that is 13 of 86 hits — which is why one count over both cannot be
# scored, and why the row prints its spellings rather than a total.
RG_FLAG_RE = re.compile(r"(?:^|&&|;|\||\n)\s*rg\b[^|;&\n]*?\s(-[A-Za-z]*r[A-Za-z]*(?=[\s=])|--replace\b)")


def masked_gate(calls: list[Call]) -> list[Call]:
    """Masked calls that wrapped a gate rather than a listing.

    The distinction the hand-made `what was masked` column in the adherence corpus recorded, and the
    reason the raw rate ranks sessions backwards on consequence: a session masking forty listings has
    no reader, one masking a single gate run and saying "green" does.

    Reported as a count beside `exit-masked` rather than as a list of the calls. The list was the
    design until 2026-09-06, on the premise that masked gate calls are few and the list empty for a
    clean session; at corpus scale it is 50% of the masked population, non-empty for 55 of 67
    sessions, and a median of 14 distinct command shapes per session with a maximum of 77.
    """
    return [c for c in calls if "exit-masked" in c.tags and GATE_RE.search(strip_quoted(c.cmd))]


def truncation_events(calls: list[Call]) -> list[Call]:
    """Calls whose output was actually cut — the number this audit has never had.

    Every other row here counts a **shape**: how often a session composed a call that *could* lose
    data. This counts the loss. The two are different questions and the corpus has only ever been
    able to answer the first, which is why `head/tail` is scored on the habit rather than on harm.

    It became answerable on this machine for one reason: the agent shell sets `pipefail`, so a
    pipeline reports the rightmost non-zero status instead of the filter's zero, and a writer killed
    by SIGPIPE now reaches the transcript as `Exit code 141`. Before that the same event returned 0
    and was indistinguishable from a clean run — the audit could not have counted this at any
    sampling rate.

    Expect it to be much smaller than `head/tail`, and that is the finding rather than a
    disappointment: most truncation is of output that fitted in the pipe buffer anyway, so nothing
    was lost and the habit cost only the re-run. A session where the two numbers are close is one
    that was reading real answers through a filter.
    """
    return [call for call in calls if call.truncated]


def rg_replace_flags(calls: list[Call]) -> Counter[str]:
    """Which `rg` flag spelling each `rg-replace` hit used — `-rn` and `-ril` are different failures.

    `-rn` loses line numbers and rewrites the matched text; `-ril` turns a case-insensitive file-list
    search into a case-sensitive line search. One count cannot say which is happening, and the two
    have different fixes.
    """
    found: Counter[str] = Counter()
    for call in calls:
        if "rg-replace" in call.tags:
            found.update(m.group(1) for m in RG_FLAG_RE.finditer(strip_quoted(call.cmd)))
    return found


def _print_compaction_segments(calls: list[Call], instants: Sequence[str]) -> None:
    """Each side of a compaction, beside the whole-session rows rather than instead of them.

    **A long session that was compacted is exactly the one whose whole-session row misleads**, and
    nothing prompted looking for the split. Confirmed 2026-09-13 on a seven-day background job: 67%
    chains, 48% head/tail and 32% heredoc before its continuation turn, 1%, 0% and 0% after it, and
    the row the harvest read — 47%, 33%, 22% — described neither half. It was noticed only because
    the session's own recent calls looked nothing like its totals, which is not a check.

    Printed only when the split actually separates calls: a compaction with every call on one side
    of it says the same thing twice and buries the rows that differ.
    """
    spans, unplaced = _split_by_compaction(calls, instants)
    if sum(1 for span in spans if span) < 2:
        return
    where = ", ".join(instants)
    print(f"\n== compacted {len(instants)}x, at {where} ==")
    print("   the whole-session rows above average across the split; these are the halves it made")
    if unplaced:
        print(f"   {unplaced} call(s) carried no timestamp and sit in no span, so the spans sum to less")
    for n, span in enumerate(spans):
        if not span:
            continue
        edge = "before the first continuation turn" if n == 0 else f"after continuation turn {n}"
        _print_session_rows(span, edge)


def _print_session_rows(calls: list[Call], heading: str = "this session") -> None:
    """The session view: one row per line, count first, rate after.

    A count is what a session-sized denominator wants. Rates print as `:.0%`, so at a median session
    of 247 calls one instance is 0.40% and rounds to `0%` — measured 2026-09-06 over 67 sessions, and
    it is the low-frequency rows that lose: of the 30 sessions with an `rg-replace` hit, 13 would
    print `0%`, and `find-not-fd` 9 of 20. The rate stays beside the count because it is what
    `--compare` judges; the count is what makes the row readable.
    """
    n = len(calls)
    counts = Counter(t for c in calls for t in c.tags)
    counts["chain"] = sum(counts[f"chain{i}"] for i in range(2, 6))
    gates = len(masked_gate(calls))
    cut = len(truncation_events(calls))
    flags = rg_replace_flags(calls)
    print(f"\n== {heading}, {n} calls ==")
    for row in SESSION_ROWS:
        hits = counts[row]
        note = ""
        if row == "head/tail" and hits:
            # Beside the shape it belongs to, not as a row of its own: a new `SESSION_ROWS` entry
            # would be absent from every stored baseline and read as a regression on first compare.
            note = f"   {cut} actually cut output (exit 141/120)"
        elif row == "exit-masked" and hits:
            note = f"   {gates} wrapped a gate, {hits - gates} a listing"
        elif row == "rg-replace" and flags:
            note = "   " + ", ".join(f"{flag} x {k}" for flag, k in flags.most_common())
        elif row in DENOMINATORS:
            name, belongs = DENOMINATORS[row]
            note = f"   of {sum(1 for c in calls if belongs(c.cmd))} {name} calls"
        print(f"  {row:24} {hits:5}  {hits / n:4.0%}{note}")


def report_session(args: argparse.Namespace) -> list[Call]:
    """One session measured against the baseline — the shape a run checking itself uses.

    Returns the calls it reported on, filtered by `--until`, so the caller can dump the same set
    `--json` asks for rather than re-deriving it from `load_calls`.
    """
    calls, path = load_session(args.session)
    if not calls:
        print(f"no Bash calls found for session {args.session!r}")
        return []
    calls, dropped = _windowed(calls, args.since, args.until)
    if not calls:
        print(f"no Bash calls in {_window_words(args.since, args.until)} for session {args.session!r}")
        return []
    print(f"# this session: {len(calls)} Bash calls")
    if args.until:
        print(f"#   excluding {dropped['until']} at or after {args.until} — the run's own sweep")
    if args.since:
        print(f"#   excluding {dropped['since']} before {args.since}")
    _print_session_rows(calls)
    if path is not None:
        inside = [i for i in compaction_instants(path) if _in_window(i, args.since, args.until)]
        if inside:
            _print_compaction_segments(calls, inside)
    # Comparison first, samples after. The samples run to dozens of lines and the comparison is one
    # block, so printing the comparison last put the only judged output behind the bulk. Confirmed
    # 2026-09-02: a harvest ran this exact command as `… --compare … | head -12`, saw the rates line
    # and the first sample blocks, and concluded `--compare` had silently produced no comparison —
    # then filed a plan naming the script and the baseline as the two candidate causes. Neither was
    # it. The rule against piping is what should have prevented it and the ordering is what makes
    # the failure survivable, so both exist.
    if args.compare:
        wanted, source = load_expectations(args.expectations)
        compare(calls, args.compare, wanted, source)
    else:
        print("\nCompare against the baseline with --compare; a rate worse than it is the finding,")
        print("and authoring a rule is not evidence of following it.")
    if args.samples:
        _print_samples(calls, args.samples)
    return calls


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=float, default=4, help="look back this many days of transcript mtime (default 4)")
    ap.add_argument("--project", help="only projects whose slug contains this substring")
    ap.add_argument("--samples", type=int, default=8, help="samples to print per pattern (0 = none)")
    ap.add_argument("--json", type=Path, help="also dump every call with its tags to this JSON file")
    ap.add_argument("--compare", type=Path, help="baseline JSON to diff the per-model rates against, with verdicts")
    ap.add_argument(
        "--expectations",
        type=Path,
        help="JSON of {row: down|zero} to score against, replacing the shipped set "
        "(default: $XDG_CONFIG_HOME/session-bash-audit/expectations.json when it exists)",
    )
    ap.add_argument(
        "--save-baseline",
        nargs="?",
        const=None,
        default=False,
        type=Path,
        help="write this run's per-model rates as a baseline. With no path, "
        "$XDG_STATE_HOME/session-bash-audit/<UTC date>.json — never inside the installed skill, "
        "which a re-install replaces. Refuses if that file exists; --force destroys it",
    )
    ap.add_argument("--note", default="", help="free-text label stored in the baseline (mode in force, why)")
    ap.add_argument("--force", action="store_true", help="overwrite an existing baseline at that path, destroying it")
    ap.add_argument("--probe", action="store_true", help="print the live permission probes and exit")
    ap.add_argument(
        "--session",
        help="measure ONE session by id or transcript path, for a run checking itself against the baseline",
    )
    ap.add_argument(
        "--until",
        help="ignore calls at or after this ISO timestamp, so a run measuring itself can exclude its own sweep",
    )
    ap.add_argument(
        "--since",
        help="ignore calls before this ISO timestamp — with --until, a window both ends of the output describe",
    )
    args = ap.parse_args()

    if args.since and args.until and _instant(args.since) >= _instant(args.until):
        # Refused rather than reported as an empty corpus, which is what the pair produces and what
        # a reader then debugs as a missing transcript.
        ap.error(f"--since {args.since} is not before --until {args.until}: that window holds nothing")

    if args.probe:
        print_probes()
        return

    if args.session:
        # Refused rather than skipped: a single session is not a corpus, so there is no baseline to
        # write — but the early return used to swallow the flag as silently as it swallowed --json,
        # and this corpus's own position is that a flag doing nothing is worse than one that errors.
        if args.save_baseline is not False:
            ap.error("--save-baseline needs a corpus: one session's rates are not a baseline")
        session_calls = report_session(args)
        if args.json and session_calls:
            dump_json(session_calls, args.json)
        return

    calls, replayed = load_calls(args.days, args.project)
    calls, dropped = _windowed(calls, args.since, args.until)
    if not calls:
        print("no Bash calls found — check --days / --project / --since / --until")
        return
    if dropped["since"] or dropped["until"]:
        print(
            f"# window: {_window_words(args.since, args.until)} — "
            f"excluding {dropped['since']} before it and {dropped['until']} at or after it"
        )
    wanted = load_expectations(args.expectations) if args.compare else None
    report(calls, args.samples, args.compare, wanted, replayed, args.days)
    if args.save_baseline is not False:
        default = state_dir() / f"{time.strftime('%Y-%m-%d', time.gmtime())}.json"
        save_baseline(
            calls,
            args.save_baseline or default,
            args.days,
            args.note,
            args.force,
            replayed,
            (args.since, args.until),
        )
    if args.json:
        # Every call's command goes into this file, so it carries what the report may quote, no more.
        compartments = Compartments(Path.cwd())
        dump_json([c for c in calls if compartments.may_quote(c.project)], args.json)


if __name__ == "__main__":
    # UTF-8 out whatever the console's code page: on Windows a pipe defaults to cp1252, and the
    # first `→` or `┐` printed raised UnicodeEncodeError (measured 2026-11-29). Inside the guard
    # because the setting is process-wide and the tests load this module by path.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    # A cut pipe is the reader's decision, not this script's error: die on SIGPIPE (exit 141)
    # rather than print a BrokenPipeError traceback that reads as a crash. Inside the guard because
    # the disposition is process-wide and the tests load this module by path.
    if hasattr(signal, "SIGPIPE"):  # absent on Windows
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    main()
